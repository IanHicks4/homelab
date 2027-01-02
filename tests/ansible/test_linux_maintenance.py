"""Offline planner contract. Never load an APT cache or run system commands."""

from contextlib import nullcontext
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import Mock, patch

from ansible.plugins.loader import init_plugin_loader
from ansible.template import Templar, trust_as_template
import yaml

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "ansible/roles/linux_maintenance"
sys.path.insert(0, str(ROLE / "files"))
sys.path.insert(0, str(ROOT / "scripts/ansible"))
import plan_packages as planner
import linux_assessment as publisher


def setUpModule():
    init_plugin_loader()


read_context = planner.readiness
NOOP = "0 upgraded, 0 newly installed, 0 to remove and 0 not upgraded."
SINGULAR = """The following package was automatically installed and is no longer required:
  example-package
Use 'apt autoremove' to remove it.
"""
PLURAL = """The following packages were automatically installed and are no longer required:
  example-package another-package
Use 'apt autoremove' to remove them.
"""
REMOVAL = ("The following packages will be REMOVED:\n  linux-demo:i386\n"
           + NOOP.replace("0 to remove", "1 to remove") + "\nRemv linux-demo:i386 [1:1-1]")
UPGRADE = """Reading package lists...
Building dependency tree...
Reading state information...
Calculating upgrade...
The following packages will be upgraded:
  linux-demo:i386
1 upgraded, 0 newly installed, 0 to remove and 0 not upgraded.
Inst linux-demo:i386 [1:1-1] (1:2-1 Ubuntu:24.04/noble-updates [i386])
Conf linux-demo:i386 (1:2-1 Ubuntu:24.04/noble-updates [i386])
"""


class Cache(list):
    broken_count = 0

    def __contains__(self, name):
        return any(pkg.name == name for pkg in self)

    def __getitem__(self, name):
        return next(pkg for pkg in self if pkg.name == name)


class Plans(unittest.TestCase):
    def setUp(self):
        self.origin = Obj(archive="noble-updates", trusted=True, label="Ubuntu",
                          origin="Ubuntu", site="mirror.example")
        self.pkg = Obj(name="linux-demo:i386", is_auto_installed=True,
                       installed=Obj(version="1:1-1", architecture="i386", origins=[]),
                       candidate=Obj(version="1:2-1", architecture="i386", downloadable=True,
                                     origins=[self.origin]),
                       _pkg=Obj(inst_state=0, selected_state=1, current_state=6))
        self.cache = Cache([self.pkg])
        self.sources = [(Obj(origin="Ubuntu", architecture=arch, component="main", archive=p), 0)
                        for arch in ("amd64", "i386") for p in sorted(planner.POCKETS)]
        anchor = Obj(inst_state=0, current_state=0, version_list=[Obj(file_list=self.sources)])
        self.cache._cache = Obj(packages=[anchor])
        self.config = Mock()
        self.config.find_dir.return_value = "/var/lib/apt/lists/"
        self.config.find_file.side_effect = lambda key: (
            "/var/lib/dpkg/status" if key.endswith("status") else "/var/lib/apt/extended_states")
        self.config.keys.return_value = []
        self.config.find.side_effect = lambda key, default: default
        self.config.value_list.return_value = []
        self.config.find_b.return_value = False
        apt = Obj(Cache=Mock(return_value=nullcontext(self.cache)))
        bindings = Obj(init=Mock(), VERSION="2.8.4", config=self.config, INSTSTATE_OK=0,
                       CURSTATE_NOT_INSTALLED=0, CURSTATE_CONFIG_FILES=5,
                       CURSTATE_INSTALLED=6, SELSTATE_INSTALL=1, SELSTATE_HOLD=2,
                       version_compare=lambda x, y: (x > y) - (x < y))
        self.enterContext(patch.dict(sys.modules, apt=apt, apt_pkg=bindings))
        self.run = self.enterContext(patch.object(planner.subprocess, "run"))
        self.run.return_value = Obj(stdout=UPGRADE, stderr="")
        self.state = dict(dpkg=1, marks=1, indexes=1, esm_indexes=None, stamp=1)
        self.sample = dict(record_lock=False, daily_service=None)
        self.observe = self.enterContext(patch.object(planner.assessment, "observe",
                                                    return_value=(self.sample, self.state)))
        self.ready = self.enterContext(patch.object(planner, "readiness"))
        self.ready.side_effect = lambda: (dict(fresh=True, age_seconds=30), None, {"/": 1024})

    def test_review_ready(self):
        report = planner.plan()
        self.assertEqual(report["outcome"], "REVIEW_READY")
        item, = report["operations"]
        self.assertEqual(item["review"], ["kernel"])
        self.assertTrue(item["automatic"])
        self.assertEqual((item["architecture"], item["proposed"]), ("i386", "1:2-1"))
        self.assertEqual(self.observe.call_count, 2)
        args, kwargs = self.run.call_args
        self.assertEqual(args[0][:3], ("/usr/bin/apt-get", "--simulate", "--no-remove"))
        self.assertEqual(args[0][-1], "upgrade")
        self.assertNotIn("update", args[0])
        self.assertIn("Dir::Log::Planner=", args[0])
        self.assertFalse(kwargs.get("shell"))
        self.assertEqual(kwargs["env"]["LC_ALL"], "C")
        self.assertGreater(kwargs["timeout"], 0)
        for name in ("pkgcache", "srcpkgcache"):
            self.config.set.assert_any_call("Dir::Cache::" + name, "")
            self.assertIn("Dir::Cache::" + name + "=", args[0])
        self.assertIn("1:2-1", self.render(report))

    def render(self, report):
        template = (ROLE / "templates/maintenance.md.j2").read_text()
        return Templar(variables=dict(linux_maintenance_result=report)).template(
            trust_as_template(template))

    def test_noop(self):
        self.pkg.candidate.version = self.pkg.installed.version
        self.run.return_value.stdout = NOOP
        result = planner.plan()
        self.assertEqual(result["transaction"], "NO_OP")
        self.assertEqual(result["operations"], [])
        self.assertIn("No changes", self.render(result))

    def test_native_notice_suppression(self):
        # Model APT's display switch at the subprocess boundary only.
        for notice in (SINGULAR, PLURAL):
            for transaction, expected in ((UPGRADE, "CHANGES"), (NOOP, "NO_OP"),
                                          (REMOVAL, "CHANGES")):
                with self.subTest(notice=notice, transaction=transaction):
                    def resolver(argv, **kwargs):
                        options = [argv[i + 1] for i, arg in enumerate(argv) if arg == "-o"]
                        self.assertIn("--no-remove", argv)
                        self.assertIn("APT::Get::AutomaticRemove=false", options)
                        prefix = "" if "APT::Get::HideAutoRemove=true" in options else notice
                        return Obj(stdout=prefix + transaction, stderr="")

                    self.run.side_effect = resolver
                    self.pkg.candidate.version = "1:1-1" if transaction == NOOP else "1:2-1"
                    report = planner.plan()
                    self.assertEqual(report["transaction"], expected)
                    self.assertNotIn("example-package", json.dumps(report))
                    if transaction == REMOVAL:
                        self.assertEqual(report["outcome"], "BLOCKED")
                        self.assertEqual(report["operations"][0]["action"], "remove")
                    else:
                        self.assertEqual(report["outcome"], "REVIEW_READY")

    def test_unsuppressed_or_malformed_notice_fails_closed(self):
        for notice in (SINGULAR, PLURAL, SINGULAR.split("Use")[0],
                       PLURAL.replace("  example-package", "Remv example-package"),
                       "Use 'apt autoremove' to remove it.\n"):
            for transaction in (UPGRADE, NOOP, REMOVAL):
                self.run.return_value.stdout = notice + transaction
                report = planner.plan()
                self.assertEqual(report["outcome"], "INSUFFICIENT_EVIDENCE")
                self.assertIsNone(report["operations"])

    def test_deferred(self):
        for heading, reason in [("packages have been kept back", "unknown"),
                                ("upgrades have been deferred due to phasing", "phased")]:
            self.run.return_value.stdout = (f"The following {heading}:\n  linux-demo:i386\n"
                                            + NOOP.replace("0 not", "1 not"))
            result = planner.plan()
            self.assertFalse(result["held"])
            self.assertEqual(result["deferred"][0]["reason"], reason)

    def test_hold(self):
        self.pkg._pkg.selected_state = 2
        self.pkg.is_auto_installed = False
        result = planner.plan()
        self.assertFalse(result["held"][0]["automatic"])
        self.assertEqual(result["outcome"], "BLOCKED")
        self.assertEqual(result["status"], "COMPLETE")

    def test_install_remove(self):
        self.cache.append(Obj(name="new:i386", installed=None, candidate=self.pkg.candidate,
                              _pkg=Obj(current_state=0)))
        for operation, output in [
                ("new_install", UPGRADE.replace("will be upgraded", "will be installed")
                 .replace("following packages", "following NEW packages")
                 .replace("linux-demo:i386", "new:i386").replace(" [1:1-1]", "")
                 .replace("1 upgraded, 0", "0 upgraded, 1")),
                ("removal", REMOVAL)]:
            self.run.return_value.stdout = output
            report = planner.plan()
            self.assertEqual(report["outcome"], "BLOCKED")
            self.assertIn(operation, report["operations"][0]["violations"])

    def test_downgrade_reinstall(self):
        for version in ("1:0-1", "1:1-1"):
            self.pkg.candidate.version = version
            self.run.return_value.stdout = UPGRADE.replace("1:2-1", version)
            self.assertEqual(planner.plan()["outcome"], "BLOCKED")

    def test_origins(self):
        for changes in [dict(origin="Other"), dict(trusted=False), dict(origin="UbuntuESMApps"),
                        dict(archive="noble-backports")]:
            self.pkg.candidate.origins = [Obj(**(vars(self.origin) | changes))]
            self.assertEqual(planner.plan()["outcome"], "BLOCKED")
        self.pkg.candidate.origins = [self.origin, Obj(**(vars(self.origin) | dict(site="other")))]
        self.assertEqual(planner.plan()["outcome"], "BLOCKED")
        self.pkg.candidate.origins = []
        self.assertEqual(planner.plan()["outcome"], "INSUFFICIENT_EVIDENCE")

    def test_metadata(self):
        for fresh in (False, None):
            self.ready.side_effect = lambda: (dict(fresh=fresh), False, {})
            self.assertEqual(planner.plan()["outcome"], "INSUFFICIENT_EVIDENCE")
        self.sources.pop()
        self.assertIn("missing_indexes", planner.plan()["gaps"])

    def test_unhealthy(self):
        self.cache.broken_count = 1
        self.assertIn("unhealthy_database", planner.plan()["gaps"])
        self.cache.broken_count = 0
        self.pkg._pkg.current_state = 3
        self.assertIn("unhealthy_database", planner.plan()["gaps"])
        self.run.assert_not_called()

    def test_configuration(self):
        self.config.keys.return_value = ["Binary::apt-get::APT::Get::Upgrade-Allow-New"]
        self.assertIn("unsupported_apt_configuration", planner.plan()["gaps"])
        self.config.keys.return_value = []
        self.config.find_b.side_effect = lambda key: "Always-Include-Phased" in key
        self.assertEqual(planner.plan()["outcome"], "INSUFFICIENT_EVIDENCE")
        self.run.assert_not_called()

    def test_instability(self):
        for last in [(self.sample | {"record_lock": True}, self.state),
                     (self.sample, self.state | {"dpkg": 2}),
                     (self.sample | {"record_lock": None}, self.state)]:
            self.observe.side_effect = [(self.sample, self.state), last]
            self.assertEqual(planner.plan()["outcome"], "INSUFFICIENT_EVIDENCE")

    def test_failure(self):
        for error in (subprocess.TimeoutExpired("PRIVATE", 90),
                      subprocess.CalledProcessError(1, "PRIVATE")):
            self.run.side_effect = error
            report = planner.plan()
            self.assertEqual(report["outcome"], "TECHNICAL_FAILURE")
            self.assertIsNone(report["operations"])
            self.assertNotIn("PRIVATE", json.dumps(report) + self.render(report))

    def test_diagnostics_are_private(self):
        self.run.return_value.stderr = "PRIVATE"
        result = planner.plan()
        self.assertEqual(result["outcome"], "INSUFFICIENT_EVIDENCE")
        self.assertNotIn("PRIVATE", json.dumps(result) + self.render(result))

    def test_readiness_and_freshness_boundary(self):
        # All filesystem observations are synthetic, including absent markers.
        self.ready.side_effect = None
        with patch.object(planner, "os") as fake, patch.object(planner.time, "time", return_value=86400):
            fake.stat.return_value.st_mtime = 0
            fake.statvfs.return_value = Obj(f_bavail=2, f_frsize=1024)
            fake.lstat.side_effect = FileNotFoundError
            self.ready.return_value = read_context()
            result = planner.plan()
        self.assertEqual(result["available_bytes"]["/boot"], 2048)
        self.assertFalse(result["reboot_required"])
        self.assertFalse(result["metadata"]["fresh"])
        self.assertEqual(result["outcome"], "INSUFFICIENT_EVIDENCE")

    def test_inconsistent(self):
        for output in ("", "garbage", "The following packages will be upgraded:\n" + NOOP, UPGRADE + "Purg demo\n", NOOP + "\nConf demo (2 x [amd64])",
                       UPGRADE.split("Conf")[0], UPGRADE.replace("1 upgraded", "0 upgraded"),
                       UPGRADE.replace("Inst ", "Conf "), UPGRADE.replace("1:2-1", "2"),
                       UPGRADE.replace("[i386]", "[amd64]"), UPGRADE.replace("1:1-1", "0"),
                       UPGRADE.replace("Ubuntu:", "other:"), UPGRADE + NOOP):
            self.run.return_value.stdout = output
            result = planner.plan()
            self.assertEqual(result["outcome"], "INSUFFICIENT_EVIDENCE", output)
            self.assertEqual(result["transaction"], "UNKNOWN")


class Scope(unittest.TestCase):
    def test_play(self):
        play = yaml.safe_load((ROOT / "ansible/playbooks/15-plan-linux-maintenance.yml").read_text())[0]
        guard, role = play["tasks"]
        self.assertEqual(play["hosts"], "localhost")
        self.assertFalse(play["become"] or play["gather_facts"])
        self.assertEqual(role["ansible.builtin.import_role"]["name"], "linux_maintenance")
        python = str(ROOT / ".venv/bin/python")
        variables = dict(ansible_inventory_sources=[str(ROOT / "ansible/inventories/lab/hosts.yml")],
                         playbook_dir=str(ROOT / "ansible/playbooks"), ansible_limit="localhost",
                         groups=dict(all=["localhost"], automation_lab=["localhost"]),
                         ansible_play_hosts_all=["localhost"], inventory_hostname="localhost",
                         ansible_connection="local", ansible_check_mode=False, ansible_diff_mode=False,
                         ansible_python_interpreter=python, ansible_playbook_python=python)

        def allowed(**changes):
            engine = Templar(variables=variables | changes)
            return all(engine.evaluate_conditional(trust_as_template(expr))
                       for expr in guard["ansible.builtin.assert"]["that"])

        self.assertTrue(allowed())
        for key, value in dict(ansible_inventory_sources=["remote"], ansible_limit="all",
                               ansible_user="other", ansible_host="other", ansible_become=True,
                               ansible_connection="ssh", ansible_python_interpreter="/other",
                               ansible_check_mode=True, ansible_diff_mode=True,
                               linux_maintenance_result={}, linux_maintenance_mode="selected",
                               linux_maintenance_apply=True).items():
            self.assertFalse(allowed(**{key: value}), key)

    def test_identity(self):
        system = self.enterContext(patch.object(planner, "os"))
        system.geteuid.return_value = system.getuid.return_value = 1000
        system.uname.return_value.nodename = "codex-lab"
        account = self.enterContext(patch.object(planner.pwd, "getpwuid", return_value=Obj(pw_name="ian")))
        release = dict(ID="ubuntu", VERSION_ID="24.04", VERSION_CODENAME="noble")
        self.enterContext(patch.object(planner.platform, "freedesktop_os_release", return_value=release))
        self.enterContext(patch.object(planner.platform, "machine", return_value="x86_64"))
        self.assertTrue(planner.supported())
        for obj, key, value in [(system.geteuid, "return_value", 0), (account.return_value, "pw_name", "other"),
                                (system.uname.return_value, "nodename", "automation-mgmt-01")]:
            with patch.object(obj, key, value):
                self.assertFalse(planner.supported())
        release["ID"] = "other"
        self.assertFalse(planner.supported())

    def test_publication(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        host = Obj(nodename="codex-lab")
        self.enterContext(patch.object(publisher.os, "uname", return_value=host))
        account = Obj(pw_name="ian")
        self.enterContext(patch.object(publisher.pwd, "getpwuid", return_value=account))
        linux = dict(host=host.nodename, status="COMPLETE")
        report = dict(linux, category="maintenance")
        directory = publisher.publish(home, "localhost", linux, "original")
        publisher.publish(home, "localhost", report, "preview", "maintenance")
        self.assertEqual((directory / "latest.md").read_text(), "original")
        md = directory / "maintenance-latest.md"
        for path in (md, directory / "maintenance-latest.json"):
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        md.unlink()
        md.symlink_to(directory / "latest.md")
        with self.assertRaises(PermissionError):
            publisher.publish(home, "localhost", report, "preview", "maintenance")
        self.assertEqual((directory / "latest.md").read_text(), "original")
        with self.assertRaises(ValueError):
            publisher.publish(home, "automation-lab-01", report, "preview", "maintenance")
        account.pw_name = "other"
        with self.assertRaises(PermissionError):
            publisher.publish(home, "localhost", report, "preview", "maintenance")


if __name__ == "__main__":
    unittest.main()
