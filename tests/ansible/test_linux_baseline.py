"""Evaluate trusted repository conditions with synthetic data, without a play run."""

import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

from ansible.plugins.loader import init_plugin_loader
from ansible.template import Templar, trust_as_template
import yaml

init_plugin_loader()
ROOT = Path(__file__).resolve().parents[2] / "ansible"
ROLE = ROOT / "roles/linux_baseline"


sys.path.insert(0, str(ROLE / "files"))
from inspect_packages import missing_packages


def read(path):
    return yaml.safe_load(path.read_text())


PLAY = read(ROOT / "playbooks/12-manage-linux-baseline.yml")[0]
DEFAULTS = read(ROLE / "defaults/main.yml")
TASKS = [task for entry in read(ROLE / "tasks/main.yml")
         for task in read(ROLE / "tasks" / entry["ansible.builtin.import_tasks"])]
INPUT, PACKAGE, HOST = [t["ansible.builtin.assert"]["that"] for t in TASKS
                        if "ansible.builtin.assert" in t]


def passes(conditions, **data):
    engine = Templar(variables={**DEFAULTS, **PLAY["vars"], **data})
    return all(engine.evaluate_conditional(trust_as_template(c)) for c in conditions)


class PackageEvidenceTests(unittest.TestCase):
    states = SimpleNamespace(INSTSTATE_OK="ok", CURSTATE_INSTALLED="installed",
                             CURSTATE_NOT_INSTALLED="absent", SELSTATE_UNKNOWN="unknown",
                             SELSTATE_INSTALL="install", SELSTATE_HOLD="hold")

    def setUp(self):
        self.names = DEFAULTS["linux_baseline_packages"]
        self.cache = {name: self.package(True) for name in self.names}
        self.cache["curl"].is_auto_installed = True

    @staticmethod
    def package(installed):
        raw = SimpleNamespace(inst_state="ok", current_state="installed" if installed else "absent",
                              selected_state="install" if installed else "unknown")
        return SimpleNamespace(_pkg=raw, installed="1.0" if installed else None,
                               candidate=None if installed else SimpleNamespace(downloadable=True))

    def test_apt_selection_and_check_mode(self):
        apt = next(t for t in TASKS if "ansible.builtin.apt" in t)
        inspection = TASKS[TASKS.index(apt) - 1]
        self.assertIs(inspection["check_mode"], False)
        self.assertIs(inspection["changed_when"], False)
        for absent in [[], ["git"], ["git", "jq"]]:
            for name in absent:
                self.cache[name] = self.package(False)
            result = missing_packages(self.cache, self.names, self.states)
            self.assertEqual(result, absent)
            for check in [False, True]:
                variables = {inspection["register"]: {"stdout": json.dumps({"missing": result})},
                             "ansible_check_mode": check,
                             **{k: trust_as_template(v) for k, v in apt["vars"].items()}}
                self.assertEqual(passes([apt["when"]], **variables), bool(absent))
                if absent:
                    name_arg = trust_as_template(apt["ansible.builtin.apt"]["name"])
                    self.assertEqual(Templar(variables=variables).template(name_arg), absent)

    def test_unknown_and_unavailable(self):
        del self.cache["jq"]
        with self.assertRaisesRegex(SystemExit, "jq: unknown"):
            missing_packages(self.cache, self.names, self.states)
        self.cache["jq"] = self.package(False)
        for candidate in [None, SimpleNamespace(downloadable=False)]:
            self.cache["jq"].candidate = candidate
            with self.assertRaisesRegex(SystemExit, "jq: no downloadable"):
                missing_packages(self.cache, self.names, self.states)

    def test_unreliable_status(self):
        for installed, state in [(True, "unpacked"), (False, "half-installed"),
                                 (False, "config-files"), (True, "absent"),
                                 (False, "installed"), (False, None)]:
            self.cache["git"] = self.package(installed)
            self.cache["git"]._pkg.current_state = state
            with self.assertRaisesRegex(SystemExit, "git: incomplete"):
                missing_packages(self.cache, self.names, self.states)
        self.cache["git"] = self.package(True)
        self.cache["git"]._pkg.selected_state = "deinstall"
        with self.assertRaisesRegex(SystemExit, "git: unexpected installed"):
            missing_packages(self.cache, self.names, self.states)
        for field in ["inst_state", "selected_state"]:
            self.cache["git"] = self.package(False)
            setattr(self.cache["git"]._pkg, field, "unexpected")
            with self.assertRaisesRegex(SystemExit, "git:"):
                missing_packages(self.cache, self.names, self.states)


class BaselineTests(unittest.TestCase):
    def test_packages(self):
        names = DEFAULTS["linux_baseline_packages"]
        self.assertCountEqual(names, """
            nano vim htop tmux tree curl wget dnsutils iputils-ping traceroute
            git jq python3 python3-venv unzip rsync lsof ca-certificates
        """.split())
        self.assertTrue(passes(INPUT))
        for invalid in [[], "curl", {"curl": True}, None]:
            self.assertFalse(passes(INPUT, linux_baseline_packages=invalid))
        for name in names:
            self.assertTrue(passes(PACKAGE, item=name))
        for name in ["*", "git?", "git[1]", "git=1", "git-", "git+", "-y", "git\n",
                     "./a.deb", "/tmp/a", "https://host/a", "git/stable", 1, None]:
            self.assertFalse(passes(PACKAGE, item=name), name)

    def test_privileges_and_apt(self):
        self.assertFalse(PLAY["become"])
        apt = next(t for t in TASKS if "ansible.builtin.apt" in t)
        options = apt["ansible.builtin.apt"].copy()
        options.pop("name")
        self.assertEqual(options, {
            "state": "present",
            "update_cache": False, "auto_install_module_deps": False,
            "fail_on_autoremove": True,
        })
        self.assertNotIn("check_mode", apt)
        tasks = PLAY["pre_tasks"] + TASKS + TASKS[-1]["block"]
        self.assertEqual([t for t in tasks if t.get("become")], [apt, tasks[-1]])

    def test_timezone(self):
        self.assertEqual(DEFAULTS["linux_baseline_timezone"], "UTC")
        block = TASKS[-1]
        preview, apply = block["block"]
        self.assertIn("ansible.builtin.debug", preview)
        self.assertTrue(preview["changed_when"])
        self.assertIn("set-timezone", apply["ansible.builtin.command"]["argv"])
        self.assertNotIn("check_mode", apply)
        for zone in ["UTC", "Etc/UTC", "Europe/London"]:
            for check in [True, False]:
                data = dict(linux_baseline_zone={"stdout": zone}, ansible_check_mode=check)
                selected = [t for t in block["block"]
                            if passes([block["when"], t["when"]], **data)]
                self.assertEqual(selected, [preview if check else apply]
                                 if zone == "Europe/London" else [])

    def test_platform(self):
        facts = dict(distribution="Ubuntu", distribution_version="24.04",
                     architecture="x86_64", nodename="automation-lab-01",
                     user_id="ansible-runner", user_uid=1001, effective_user_id=1001)

        def valid(**changes):
            return passes(HOST, linux_baseline_host={
                "ansible_" + k: v for k, v in (facts | changes).items()})

        self.assertTrue(valid())
        for key, bad in zip(facts, ["Debian", "22.04", "arm64", "other", "root", 0, 0]):
            self.assertFalse(valid(**{key: bad}), key)
        self.assertFalse(valid(user_uid=0, effective_user_id=0))

    def test_scope(self):
        self.assertEqual(PLAY["hosts"], "automation_remote")
        self.assertFalse(PLAY["gather_facts"])
        guard = PLAY["pre_tasks"][0]["ansible.builtin.assert"]["that"]
        hosts = ["automation-lab-01"]
        remote = str(ROOT / "inventories/lab/remote.yml")
        data = dict(ansible_play_hosts_all=hosts, inventory_hostname=hosts[0],
                    groups={"automation_remote": hosts}, ansible_connection="ssh",
                    playbook_dir=str(ROOT / "playbooks"),
                    ansible_inventory_sources=[remote])
        self.assertTrue(passes(guard, **data))
        for sources, expected in [((remote,), True), (("other",), False),
                                  ((remote, "other"), False), ((), False)]:
            with self.subTest(sources=sources):
                self.assertEqual(passes(guard, **(data | {"ansible_inventory_sources": sources})),
                                 expected)
        for key, value in dict(ansible_play_hosts_all=hosts + ["other"],
                               ansible_inventory_sources=["other"], ansible_user="root",
                               ansible_host="other", ansible_connection="local",
                               ansible_become=True, ansible_host_key_checking=False,
                               ansible_ssh_host_key_checking=False).items():
            self.assertFalse(passes(guard, **(data | {key: value})), key)


if __name__ == "__main__":
    unittest.main()
