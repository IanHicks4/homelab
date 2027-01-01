"""Synthetic evidence and disposable report destinations. No live APT cache."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from ansible.plugins.loader import init_plugin_loader
from ansible.template import Templar, trust_as_template
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/ansible"))
sys.path.insert(0, str(ROOT / "ansible/roles/linux_assessment/files"))
import collect_linux as lab
from linux_assessment import account_home, publish


def sample(host="codex-lab", run=1):
    return {"host": host, "status": "PARTIAL", "run": run}


def compare(left, right):
    # Same Debian ordering, without requiring apt_pkg in the project venv.
    return int(subprocess.run(["dpkg", "--compare-versions", left, "gt", right]).returncode == 0)


class AssessmentTests(unittest.TestCase):
    def test_policy_overlap_and_architecture(self):
        a, b, c = ("demo", "amd64"), ("demo", "i386"), ("other", "amd64")
        security = dict(standard={a: "1:1-10"}, esm_apps={a: "1:1-11", c: "2"}, esm_infra={})
        result = lab.summarize({b: "9", a: "1:1-9", c: "1"},
                               {a: "1:1-12", b: "1:1", c: "1"}, security, compare)
        self.assertEqual(result["counts"], dict(candidates=2, standard=1, esm_apps=2, esm_infra=0))
        first, ordinary, esm = result["findings"]
        self.assertEqual(first["standard"], "1:1-10")
        self.assertEqual(first["candidate"], "1:1-12")
        self.assertEqual(ordinary["architecture"], "i386")
        self.assertTrue(ordinary["newer_candidate"])
        self.assertFalse(esm["newer_candidate"])

    def test_highest_security_revision_only(self):
        source = SimpleNamespace(id=1, origin="Ubuntu", archive="test-security")
        versions = [SimpleNamespace(ver_str=v, file_list=[(source, 0)])
                    for v in ("1-10", "1-9", "1-1")]
        pkg = SimpleNamespace(name="demo", architecture="amd64", version_list=versions)
        cache = SimpleNamespace(file_list=[source], packages=[pkg])
        key = ("demo", "amd64")
        self.assertEqual(lab.security_versions(cache, "Ubuntu", "test-security",
                                               {key: "1-2"}, compare), {key: "1-10"})
        self.assertIsNone(lab.security_versions(cache, "Ubuntu", "missing", {}, compare))

    def test_unknown_and_zero(self):
        security = dict(standard={}, esm_apps=None, esm_infra=None)
        result = lab.summarize({}, None, security, compare)
        self.assertEqual(result["counts"], dict(candidates=None, standard=0,
                                                esm_apps=None, esm_infra=None))
        self.assertEqual(result["findings"], [])

    def test_missing_apt_bindings(self):
        with patch.dict(sys.modules, {"apt_pkg": None}):
            result = lab.updates("noble")
        self.assertTrue(all(value is None for value in result["counts"].values()))
        self.assertFalse(any(result["coverage"].values()))
        self.assertEqual(result["findings"], [])

    def test_exact_freshness_boundary(self):
        self.assertTrue(lab.freshness(0.1, 86400)["fresh"])
        self.assertFalse(lab.freshness(0, 86400)["fresh"])
        self.assertIsNone(lab.freshness(None, 86400)["fresh"])
        self.assertIsNone(lab.freshness(86401, 86400)["fresh"])


class ControllerGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_plugin_loader()
        cls.play = yaml.safe_load(
            (ROOT / "ansible/playbooks/14-assess-controller-linux.yml").read_text())[0]

    def test_scope(self):
        play = self.play
        self.assertEqual(play["hosts"], "localhost")
        self.assertEqual(play["connection"], "local")
        self.assertFalse(play["become"] or play["gather_facts"])
        guard, probe, identity, role = play["tasks"]
        self.assertEqual(probe["register"], "linux_assessment_identity")
        self.assertEqual(role["ansible.builtin.import_role"]["name"], "linux_assessment")
        self.assertFalse(any(task.get("become") for task in play["tasks"]))
        inventory = ROOT / "ansible/inventories/lab"
        local, remote = str(inventory / "hosts.yml"), str(inventory / "remote.yml")
        python = str(ROOT / ".venv/bin/python")
        data = dict(playbook_dir=str(ROOT / "ansible/playbooks"), ansible_inventory_sources=(local,),
                    groups={"automation_lab": ["localhost"]}, ansible_play_hosts_all=["localhost"],
                    inventory_hostname="localhost", ansible_connection="local",
                    ansible_playbook_python=python, ansible_python_interpreter=python)

        def allowed(**changes):
            engine = Templar(variables=data | changes)
            return all(engine.evaluate_conditional(trust_as_template(condition))
                       for condition in guard["ansible.builtin.assert"]["that"])

        self.assertTrue(allowed())
        self.assertTrue(allowed(ansible_inventory_sources=[local]))
        for sources in [(), ("other",), (remote,), (local, remote)]:
            self.assertFalse(allowed(ansible_inventory_sources=sources), sources)
        self.assertFalse(allowed(ansible_inventory_sources=(remote,), groups={}))
        self.assertFalse(allowed(ansible_playbook_python="/usr/bin/python3",
                                 ansible_python_interpreter="/usr/bin/python3"))
        for key, value in dict(groups={}, ansible_connection="ssh", ansible_host="other",
                               inventory_hostname="other", ansible_play_hosts_all=["localhost", "other"],
                               ansible_python_interpreter="/usr/bin/python3", ansible_become=True).items():
            self.assertFalse(allowed(**{key: value}), key)

    def test_identity(self):
        condition, = self.play["tasks"][2]["ansible.builtin.assert"]["that"]
        valid = "automation-mgmt-01 ian 1001 ubuntu 24.04 x86_64"

        def accepted(stdout):
            engine = Templar(variables={"linux_assessment_identity": {"stdout": stdout}})
            return engine.evaluate_conditional(trust_as_template(condition))

        self.assertTrue(accepted(valid))
        for original, wrong in zip(valid.split(), ["codex-lab", "other", "0", "debian", "22.04", "arm64"]):
            self.assertFalse(accepted(valid.replace(original, wrong)), wrong)


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.runtime = SimpleNamespace(nodename="codex-lab")
        self.enterContext(patch("linux_assessment.os.uname", return_value=self.runtime))

    def test_controller_reports_and_rejected_replacements(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        controller = "automation-mgmt-01"
        self.runtime.nodename = controller
        account = SimpleNamespace(pw_name="ian", pw_dir=str(home))
        self.enterContext(patch("linux_assessment.pwd.getpwuid", return_value=account))
        directory = home / ".local/state/homelab/assessments" / controller
        for status in ("PARTIAL", "COMPLETE"):
            result = dict(sample(controller), status=status)
            self.assertEqual(publish(account_home(), "localhost", result, status), directory)
            self.assertEqual(json.loads((directory / "latest.json").read_text()), result)
            self.assertEqual((directory / "latest.md").read_text(), status)
        for path in (directory.parent, directory, directory / "latest.md", directory / "latest.json"):
            self.assertEqual(path.stat().st_uid, home.stat().st_uid)
            self.assertEqual(path.stat().st_mode & 0o777, 0o700 if path.is_dir() else 0o600)

        def snapshot():
            return {p.name: (p.stat().st_ino, p.read_bytes()) for p in directory.iterdir()}

        before = snapshot()
        guest = "automation-lab-01"
        for category in ("docker", "registry", "releases", "unknown"):
            with self.assertRaises(ValueError):
                publish(home, "localhost", dict(result, category=category), "", category)
        for target, report in [(guest, sample(guest)), ("localhost", sample()),
                               ("localhost", dict(result, status="FAILED")),
                               ("localhost", dict(result, category="docker"))]:
            with self.assertRaises(ValueError):
                publish(home, target, report, "invalid")
        with patch("linux_assessment.os.geteuid", return_value=0), self.assertRaises(PermissionError):
            publish(home, "localhost", result, "root")
        account.pw_name = "other"
        with self.assertRaises(PermissionError):
            publish(home, "localhost", result, "wrong account")
        self.runtime.nodename = "unknown"
        with self.assertRaises(ValueError):
            publish(home, "localhost", sample("unknown"), "unknown")
        self.assertEqual(snapshot(), before)
        self.assertEqual(list(directory.parent.iterdir()), [directory])

    def test_linked_home_and_hard_linked_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            link = home / "alias"
            link.symlink_to(home)
            with patch("linux_assessment.pwd.getpwuid", return_value=SimpleNamespace(pw_dir=str(link))):
                with self.assertRaises(PermissionError):
                    account_home()
            directory = publish(home, "localhost", sample(), "original")
            (home / "other").hardlink_to(directory / "latest.md")
            with self.assertRaises(PermissionError):
                publish(home, "localhost", sample(run=2), "replacement")
            self.assertEqual((home / "other").read_text(), "original")
            self.assertEqual(json.loads((directory / "latest.json").read_text()), sample())

    def test_private_replacement_and_unsafe_second_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            directory = publish(home, "localhost", sample(run=1), "first")
            publish(home, "localhost", sample(run=2), "second")
            report = directory / "latest.json"
            md = directory / "latest.md"
            self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
            for path in (report, md):
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            md.unlink()
            md.symlink_to(report)
            with self.assertRaises(PermissionError):
                publish(home, "localhost", sample(run=3), "third")
            self.assertEqual(json.loads(report.read_text()), sample(run=2))
            self.assertEqual(set(directory.iterdir()), {report, md})

    def test_separate_destinations_and_failed_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            guest = "automation-lab-01"
            local = publish(home, "localhost", sample(), "local")
            remote = publish(home, guest, sample(guest), "guest")
            base = home / ".local/state/homelab/assessments"
            self.assertEqual(local, base / "codex-lab")
            self.assertEqual(remote, base / guest)
            with self.assertRaises(ValueError):
                publish(home, guest, dict(sample(guest), status="FAILED"), "failed")
            for directory, host, text in ((local, "codex-lab", "local"), (remote, guest, "guest")):
                self.assertEqual(json.loads((directory / "latest.json").read_text()), sample(host))
                self.assertEqual((directory / "latest.md").read_text(), text)

    def test_reject_unknown_or_mismatched_target_before_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            for target in ("../codex-lab", "/tmp", "unknown", "codex-lab", "automation-lab-01"):
                with self.subTest(target=target), self.assertRaises(ValueError):
                    publish(home, target, sample(), "invalid")
            with self.assertRaises(ValueError):
                publish(home, "localhost", sample("automation-lab-01"), "invalid")
            self.assertEqual(list(home.iterdir()), [])

    def test_reject_linked_parent(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".local").symlink_to(home)
            with self.assertRaises(OSError):
                publish(home, "localhost", sample(), "test")
            self.assertFalse((home / "state").exists())


if __name__ == "__main__":
    unittest.main()
