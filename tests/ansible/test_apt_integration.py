"""Native APT on disposable metadata only. Never call the operational entry point."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

PYTHON = "/usr/bin/python3"
MACHINE = "0123456789abcdef0123456789abcdef"
PATHS = {
    "Dir": ".",
    "Dir::Etc": "etc",
    "Dir::Etc::parts": "etc/apt.conf.d",
    "Dir::Etc::main": "etc/apt.conf",
    "Dir::Etc::sourcelist": "etc/sources.list",
    "Dir::Etc::sourceparts": "etc/sources.list.d",
    "Dir::Etc::preferences": "etc/preferences",
    "Dir::Etc::preferencesparts": "etc/preferences.d",
    "Dir::Etc::netrc": "etc/auth.conf",
    "Dir::Etc::netrcparts": "etc/auth.conf.d",
    "Dir::Etc::trusted": "etc/trusted.gpg",
    "Dir::Etc::trustedparts": "etc/trusted.gpg.d",
    "Dir::State": "state",
    "Dir::State::lists": "state/lists",
    "Dir::State::status": "dpkg/status",
    "Dir::State::extended_states": "state/extended_states",
    "Dir::Cache": "cache",
    "Dir::Cache::archives": "cache/archives",
    "Dir::Log": "log",
    "Dir::Bin::Methods": "methods",
    "DPkg::Path": "disabled",
    "Dir::Bin::dpkg": "disabled/dpkg",
    "Dir::Bin::Solvers": "disabled",
    "Dir::Bin::Planners": "disabled",
}


def configuration(root):
    paths = "".join(f'{key} "{root / path}";\n' for key, path in PATHS.items())
    return f"""#clear Dir::Bin::Solvers;
#clear Dir::Bin::Planners;
{paths}
Dir::Cache::pkgcache "";
Dir::Cache::srcpkgcache "";
APT::Architecture "amd64";
APT::Architectures {{ "amd64"; "i386"; }};
APT::Machine-ID "{MACHINE}";
Acquire::Languages "none";
APT::Get::Simulate "true";
APT::Get::Remove "false";
"""


def prepare(root):
    for name in ("etc/apt.conf.d", "etc/auth.conf.d", "etc/sources.list.d", "etc/preferences.d", "etc/trusted.gpg.d",
                 "state/lists/partial", "dpkg", "cache/archives/partial", "log", "disabled", "repo"):
        (root / name).mkdir(parents=True)
    (root / "methods").mkdir()
    (root / "methods/file").symlink_to("/usr/lib/apt/methods/file")
    (root / "config").write_text(configuration(root))


def environment(root):
    return dict(PATH="/usr/bin:/bin", LC_ALL="C", HOME=str(root), TMPDIR=str(root),
                APT_CONFIG=str(root / "config"), DPKG_ADMINDIR=str(root / "dpkg"),
                DPKG_ROOT=str(root))


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def verify(config, root):
    for key, path in PATHS.items():
        check(config.find_file(key).rstrip("/") == str(root / path), f"wrong path for {key}")
    check(config.find_b("APT::Get::Simulate") and not config.find_b("APT::Get::Remove", True),
          "simulation safeguards missing")
    check(config.find("APT::Machine-ID") == MACHINE, "missing synthetic identity")
    check(not any(config.find("Dir::Cache::" + k) for k in ("pkgcache", "srcpkgcache")),
          "persistent cache enabled")
    check(not any("invoke" in k.lower() or "pre-install" in k.lower()
                  or k.lower().startswith("binary::apt-get::") for k in config.keys()), "hook")
    check(not any((root / "disabled").iterdir()), "dpkg directory must be empty")
    for directory in ("apt.conf.d", "sources.list.d", "preferences.d", "trusted.gpg.d", "auth.conf.d"):
        check(not any((root / "etc" / directory).iterdir()), "unexpected APT configuration")
    check(list((root / "methods").iterdir()) == [root / "methods/file"]
          and (root / "methods/file").readlink() == Path("/usr/lib/apt/methods/file"), "unexpected method")
    return True


def package(name="demo", version="1", arch="amd64", **extra):
    return dict(Package=name, Version=version, Architecture=arch, Description="Synthetic", **extra)


def stanza(fields):
    return "".join(f"{key}: {value}\n" for key, value in fields.items()) + "\n"


def metadata(root, apt_pkg, installed, updates, automatic=(), hold=(), extra=None, missing=None,
             site="localhost", omit=None, empty=None):
    status, marks = "", ""
    for pkg in installed:
        name = pkg["Package"]
        selection = "hold" if name in hold else "install"
        status += stanza(dict(pkg, Status=selection + " ok installed"))
        if name in automatic:
            marks += stanza({"Package": name, "Architecture": pkg["Architecture"], "Auto-Installed": 1})
    (root / "dpkg/status").write_text(status)
    (root / "state/extended_states").write_text(marks)
    check(site in ("localhost", ""), "only local file sources")
    uri = ("file://" + site if site else "file:") + str(root / "repo")
    sources = []
    for suite, records in {"noble": installed, "noble-updates": updates,
                           "noble-security": [], **(extra or {})}.items():
        origin = {"vendor": "Vendor", "esm": "UbuntuESMApps"}.get(suite, "Ubuntu")
        check(suite.isascii() and suite.replace("-", "").isalnum(), "invalid suite")
        sources.append(f"deb [trusted=yes] {uri} {suite} main\n")
        if suite == missing:
            continue
        base = f"{uri}/dists/{suite}/"

        def index(relative, content):
            (root / "state/lists" / apt_pkg.uri_to_filename(base + relative)).write_text(content)

        index("Release", stanza(dict(Origin=origin, Label=origin, Suite=suite, Version="24.04",
                                     Codename="noble", Components="main", Architectures="amd64 i386")))
        for arch in ("amd64", "i386"):
            if omit == [suite, arch]:
                continue
            # Seed otherwise empty pockets so a no-op still has index evidence.
            data = [] if empty == [suite, arch] else [package("fixture-anchor", arch=arch), *records]
            index(f"main/binary-{arch}/Packages", "".join(
                stanza(dict(pkg, Filename=f"pool/{i}.deb", Size=100, SHA256="a" * 64))
                for i, pkg in enumerate(data) if pkg["Architecture"] == arch
                or (pkg["Architecture"] == "all" and arch == "amd64")))
    (root / "etc/sources.list").write_text("".join(sources))
    return uri + "/"


def snapshot(root):
    # Compare synthetic inputs and catch new locks, logs or persistent caches.
    return {path: (path.lstat().st_mtime_ns, path.read_bytes() if path.is_file() else None)
            for path in root.rglob("*") if not path.is_symlink()}


def verify_command(command):
    # Never rely solely on the production command to establish test isolation.
    allowed = {"Dir::Log::Planner=", "Dir::Cache::pkgcache=", "Dir::Cache::srcpkgcache=", "quiet=1",
               "APT::Get::Show-User-Simulation-Note=false", "APT::Get::Show-Upgraded=true",
               "APT::Get::Upgrade-Allow-New=false", "APT::Get::AutomaticRemove=false",
               "APT::Get::HideAutoRemove=true", "APT::Get::HideAutoRemove=false",
               "APT::Get::Fix-Broken=false", "APT::Ignore-Hold=false"}
    check(command[:3] == ("/usr/bin/apt-get", "--simulate", "--no-remove")
          and command[-1] == "upgrade" and len(command) % 2 == 0
          and all(x == "-o" for x in command[3:-1:2])
          and set(command[4:-1:2]) <= allowed
          and {"Dir::Cache::pkgcache=", "Dir::Cache::srcpkgcache=", "Dir::Log::Planner=",
               "APT::Get::AutomaticRemove=false"} <= set(command[4:-1:2]),
          "unsupported resolver command")


def worker():
    # Start libapt only in a fresh system-Python child with a clean environment.
    root = Path.cwd()
    check(os.geteuid() == os.getuid() != 0 and root.stat().st_uid == os.getuid()
          and root.parent == Path("/tmp") and re.fullmatch(r"apt-fixture-[a-z0-9_]+", root.name)
          and root.stat().st_mode & 0o777 == 0o700 and not any(root.iterdir()),
          "empty private workspace required")
    prepare(root)
    os.environ.clear()
    os.environ.update(environment(root))
    import apt_pkg
    apt_pkg.init_config()
    verify(apt_pkg.config, root)
    apt_pkg.init_system()
    verify(apt_pkg.config, root)
    case = json.load(sys.stdin)
    advisory = case.pop("advisory", False)
    replay = case.pop("replay", None)
    uri = metadata(root, apt_pkg, **case)
    sources = apt_pkg.SourceList()
    sources.read_main_list()
    check(sources.list and all(s.uri == uri for s in sources.list), "nonlocal source")
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ansible/roles/linux_maintenance/files"))
    import plan_packages as planner
    evidence = {}

    def preview(command):
        verify_command(command)
        verify(apt_pkg.config, root)
        check((root / "config").read_text() == configuration(root), "configuration changed")
        result = subprocess.run(command, env=environment(root), cwd=root, stdin=subprocess.DEVNULL,
                                text=True, capture_output=True, timeout=5, check=True)
        check(not result.stderr, result.stderr)
        return result.stdout

    def native():
        if replay is not None:
            return replay
        command = planner.COMMAND
        evidence["output"] = preview(command)
        if advisory:
            visible = tuple("APT::Get::HideAutoRemove=false" if arg == "APT::Get::HideAutoRemove=true"
                            else arg for arg in command)
            evidence["visible"] = preview(visible)
        return evidence["output"]

    # Substitute only the operational boundary. Real libapt supplies database,
    # origins, policy candidates and marks. No host activity probes or publisher.
    observation = (dict(record_lock=False, daily_service=False),
                   dict(dpkg=1, marks=1, indexes=1, esm_indexes=None, stamp=1))
    before = snapshot(root)
    with (patch.object(planner, "configuration_ok", lambda c: verify(c, root)),
          patch.object(planner, "simulate", native),
          patch.object(planner.assessment, "observe", return_value=observation),
          patch.object(planner, "readiness", return_value=(dict(fresh=True), False, {}))):
        evidence["plan"] = planner.plan()
    check(snapshot(root) == before, "unexpected workspace changes")
    print(json.dumps(evidence))


class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.geteuid():
            raise RuntimeError("Run the native suite without privileges")
        for path in (PYTHON, "/usr/bin/apt-get", "/usr/lib/apt/methods/file"):
            if not os.access(path, os.X_OK):
                raise unittest.SkipTest(f"missing native test prerequisite {path}")
        probe = ("from importlib.util import find_spec; import sys; "
                 "sys.exit(not (find_spec('apt') and find_spec('apt_pkg')))")
        if subprocess.run([PYTHON, "-IB", "-c", probe], timeout=5).returncode:
            raise unittest.SkipTest("system python3-apt required")

    def run_case(self, installed, updates, **kwargs):
        with tempfile.TemporaryDirectory(dir="/tmp", prefix="apt-fixture-") as tmp:
            root = Path(tmp)
            result = subprocess.run([PYTHON, "-IB", str(Path(__file__).resolve()), "worker"],
                                    env=environment(root), cwd=root, capture_output=True,
                                    text=True, timeout=15, input=json.dumps(
                                        dict(installed=installed, updates=updates, **kwargs)))
        self.assertFalse(root.exists())
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.output = data.get("output")
        self.visible = data.get("visible")
        report = data["plan"]
        self.assertNotEqual(report["outcome"], "TECHNICAL_FAILURE", report["gaps"])
        return report

    def test_guards(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            root = Path(tmp)
            config = Mock()
            paths = PATHS | {"Dir::State::status": "wrong"}
            config.find_file.side_effect = lambda key: str(root / paths[key])
            with self.assertRaisesRegex(RuntimeError, "wrong path for Dir::State::status"):
                verify(config, root)
            with self.assertRaisesRegex(RuntimeError, "unsupported resolver command"):
                verify_command(("/usr/bin/apt-get", "upgrade"))

    def test_ignore_inherited_state_and_preserve_files(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as home:
            sentinel = Path(home) / "user.conf"
            sentinel.write_text("not a valid APT configuration")
            before = snapshot(Path(home))
            with patch.dict(os.environ, HOME=home, APT_CONFIG=str(sentinel), DPKG_ADMINDIR=home):
                plan = self.run_case([package()], [])
            self.assertEqual(plan["outcome"], "REVIEW_READY")
            self.assertEqual(snapshot(Path(home)), before)

    def test_noop(self):
        plan = self.run_case([package()], [])
        self.assertIn("0 upgraded", self.output)
        self.assertEqual((plan["outcome"], plan["transaction"]), ("REVIEW_READY", "NO_OP"))
        self.assertEqual(plan["operations"], [])

    def test_upgrade(self):
        plan = self.run_case([package()], [package(version="2")])
        self.assertEqual(plan["outcome"], "REVIEW_READY")
        op, = plan["operations"]
        self.assertEqual((op["name"], op["installed"], op["proposed"]), ("demo", "1", "2"))
        self.assertFalse(op["automatic"])

    def test_independent_upgrades_and_versions(self):
        plan = self.run_case([package(version="1:9-1"), package("second")],
                             [package(version=v) for v in ("1:9-2", "2:1-10", "2:1-9")]
                             + [package("second", "2")])
        self.assertEqual(plan["outcome"], "REVIEW_READY")
        self.assertEqual({op["name"]: op["proposed"] for op in plan["operations"]},
                         {"demo": "2:1-10", "second": "2"})

    def test_dependency_and_conflict(self):
        for name, rule in [("linux-generic", dict(Depends="new-image")),
                           ("demo", dict(Conflicts="keep"))]:
            with self.subTest(name=name):
                plan = self.run_case([package(name), package("keep")],
                                     [package(name, "2", **rule), package("new-image")])
                self.assertIn("kept back", self.output)
                self.assertEqual(plan["transaction"], "NO_OP")
                deferred, = plan["deferred"]
                self.assertEqual((deferred["name"], deferred["reason"]), (name, "unknown"))
                self.assertEqual(plan["held"], [])

    def test_upgrade_alongside_deferral(self):
        plan = self.run_case([package(), package("linux-generic")],
                             [package(version="2"), package("linux-generic", "2", Depends="new-image"),
                              package("new-image")])
        self.assertEqual(plan["outcome"], "REVIEW_READY")
        self.assertEqual([op["name"] for op in plan["operations"]], ["demo"])
        self.assertEqual([op["name"] for op in plan["deferred"]], ["linux-generic"])

    def test_held(self):
        plan = self.run_case([package()], [package(version="2")], hold=["demo"])
        self.assertEqual(plan["held"][0]["name"], "demo")
        self.assertEqual(plan["operations"], [])

    def test_orphans(self):
        for plural in (False, True):
            with self.subTest(plural=plural):
                installed = [package(), package("orphan")] if plural else [package()]
                plan = self.run_case(installed, [] if plural else [package(version="2")],
                                     automatic=[pkg["Package"] for pkg in installed], advisory=True)
                self.assertIn("were automatically installed" if plural else "was automatically installed",
                              self.visible)
                self.assertIn("Use 'apt autoremove'", self.visible)
                self.assertNotIn("automatically installed", self.output)
                self.assertNotIn("autoremove", self.output)
                self.assertEqual(plan["outcome"], "REVIEW_READY")
                self.assertEqual(plan["transaction"], "NO_OP" if plural else "CHANGES")
                if not plural:
                    self.assertTrue(plan["operations"][0]["automatic"])

    def test_architecture_independent(self):
        plan = self.run_case([package(arch="all")], [package(version="2", arch="all")])
        self.assertEqual(plan["outcome"], "REVIEW_READY", self.output)
        self.assertEqual(plan["operations"][0]["architecture"], "all")

    def test_foreign_architecture(self):
        plan = self.run_case([package(arch="i386")], [package(version="2", arch="i386")])
        op, = plan["operations"]
        self.assertEqual((op["name"], op["architecture"]), ("demo:i386", "i386"))

    def test_transient_multiarch_breaks_fail_closed(self):
        def pair(version):
            return [package("demo", version, arch, **{"Multi-Arch": "same"}) for arch in ("amd64", "i386")]

        plan = self.run_case(pair("1"), pair("2"))
        self.assertIn(" on demo:", self.output)
        self.assertEqual(plan["outcome"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(plan["transaction"], "UNKNOWN")

    def test_broken_dependency(self):
        plan = self.run_case([package(Depends="absent")], [])
        self.assertGreater(plan["database"]["broken_count"], 0)
        self.assertIn("unhealthy_database", plan["gaps"])
        self.assertIsNone(self.output)

    def test_incomplete_indexes(self):
        for arch, condition in (("amd64", "missing"), ("amd64", "empty"), ("i386", "omit")):
            with self.subTest(arch=arch, condition=condition):
                args = {condition: "noble-updates" if condition == "missing" else ["noble-updates", arch]}
                plan = self.run_case([package(arch=arch)], [package(version="2", arch=arch)], **args)
                self.assertEqual(plan["outcome"], "INSUFFICIENT_EVIDENCE")
                self.assertIn(arch + "/noble-updates", plan["metadata"]["missing_indexes"])
                self.assertEqual(plan["transaction"], "UNKNOWN")
                self.assertIsNone(self.output)

    def test_candidate_disagreement(self):
        self.run_case([package()], [package(version="2")])
        self.assertIn("Inst demo [1] (2 ", self.output)
        plan = self.run_case([package()], [package(version="3")], replay=self.output)
        self.assertEqual(plan["outcome"], "INSUFFICIENT_EVIDENCE")
        self.assertIn("inconsistent_resolver_evidence", plan["gaps"])

    def test_origins(self):
        newer = package(version="2")
        for suite, reason in (("noble-security", "ambiguous_origin"), ("vendor", "unapproved_origin"),
                              ("esm", "esm")):
            with self.subTest(suite=suite):
                plan = self.run_case([package()], [newer] if suite == "noble-security" else [],
                                     extra={suite: [newer]})
                self.assertEqual(plan["outcome"], "BLOCKED")
                self.assertIn(reason, plan["operations"][0]["violations"])
        plan = self.run_case([package()], [newer], site="")
        self.assertIn("unapproved_origin", plan["operations"][0]["violations"])

    def test_phasing(self):
        plan = self.run_case([package()], [package(version="2", **{"Phased-Update-Percentage": 0})])
        self.assertIn("deferred due to phasing", self.output)
        self.assertEqual(plan["deferred"][0]["reason"], "phased")
        self.assertEqual(plan["transaction"], "NO_OP")


if __name__ == "__main__":
    if sys.argv[1:] == ["worker"]:
        worker()
    else:
        unittest.main()
