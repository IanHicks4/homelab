"""Run the real local audits against private, disposable deployments."""

import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / "ansible"
FIXTURES = ROOT / "tests/ansible/fixtures"
IDS = ("homepage", "it-tools", "jellyfin")
MULTI = "05-audit-resources.yml"
SINGLE = "04-audit-config.yml"
MATCH = ["MATCH"]
MISSING = ["MISSING"]
CONTENT = ["CONTENT_DRIFT"]
MODE = ["METADATA_DRIFT"]
BOTH = ["CONTENT_DRIFT", "METADATA_DRIFT"]
TYPE = ["UNEXPECTED_TYPE"]


def snapshot(directory):
    """Exclude access time. Never open links, FIFOs or unreadable files."""
    state = {}
    for path in [directory, *directory.iterdir()]:
        info = path.lstat()
        digest = None
        if stat.S_ISREG(info.st_mode) and os.access(path, os.R_OK):
            digest = hashlib.sha256(path.read_bytes()).digest()
        state[path.name] = (info.st_mode, info.st_uid, info.st_gid, info.st_ino,
                            info.st_size, info.st_mtime_ns, info.st_ctime_ns, digest)
    return state


def reports(output):
    """Decode the default callback's JSON payloads, independent of task titles."""
    decoder = json.JSONDecoder()
    for match in re.finditer(r"=>\s*(?=\{)", output):
        payload, _ = decoder.raw_decode(output, match.end())
        message = payload.get("msg")
        if isinstance(message, dict) and "compliant" in message:
            yield message


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.lab = Path("/tmp") / ("aut01-lab." + secrets.token_hex(4))
        self.lab.mkdir(mode=0o700)
        self.addCleanup(self.remove, self.lab)
        self.home = Path(tempfile.mkdtemp(dir="/tmp"))
        self.addCleanup(self.remove, self.home)
        self.project = PROJECT
        self.paths = [self.lab / f"{name}.compose.yml" for name in IDS]
        for path in self.paths:
            self.deploy(path)
        (self.lab / "unmanaged").write_text("leave this alone\n")

    def remove(self, path):
        shutil.rmtree(path)
        self.assertFalse(os.path.lexists(path))

    def deploy(self, path):
        source = FIXTURES / path.name
        self.assertFalse(source.is_symlink())
        self.assertTrue(source.is_file())
        shutil.copyfile(source, path)
        path.chmod(0o640)

    def audit(self, play=SINGLE, *, reject=False, definitions=None):
        env = {key: value for key, value in os.environ.items()
               if not key.startswith("ANSIBLE_")}
        env.update(AUT01_LAB_DIR=str(self.lab), HOME=str(self.home),
                   ANSIBLE_CONFIG=str(PROJECT / "ansible.cfg"),
                   ANSIBLE_NOCOLOR="1", PYTHONDONTWRITEBYTECODE="1")
        command = [str(ROOT / ".venv/bin/ansible-playbook"),
                   "-i", str(PROJECT / "inventories/lab/hosts.yml"),
                   "--limit", "localhost", str(self.project / "playbooks" / play)]
        if definitions is not None:
            command.extend(["-e", json.dumps({"resources": definitions})])
        before = snapshot(self.lab)
        run = subprocess.run(command, cwd=PROJECT, env=env, text=True,
                             stdout=subprocess.PIPE, timeout=60)
        self.assertTrue(before == snapshot(self.lab), "deployment changed")
        self.assertEqual(run.returncode, 2 if reject else 0, run.stdout[-1200:])
        self.assertRegex(run.stdout, r"localhost\s+:.*changed=0\s+unreachable=0")
        found = list(reports(run.stdout))
        if reject:
            self.assertEqual(found, [])
            return
        self.assertEqual(len(found), 1)
        return found[0]

    def check_multi(self, *expected):
        report = self.audit(MULTI)
        passed = expected.count(MATCH)
        self.assertIs(type(report["total"]), int)
        self.assertIs(type(report["compliant_count"]), int)
        self.assertIs(type(report["noncompliant_count"]), int)
        self.assertIs(report["compliant"], passed == len(IDS))
        rows = []
        for name, findings in zip(IDS, expected, strict=True):
            rows.append(dict(resource=name, findings=findings, compliant=findings == MATCH))
        for row in report["results"]:
            self.assertIs(type(row["compliant"]), bool)
        self.assertEqual(report, dict(total=len(IDS), compliant_count=passed,
                                      noncompliant_count=len(IDS) - passed,
                                      compliant=passed == len(IDS), results=rows))
        return report

    def test_two_deletions_and_recovery(self):
        baseline = self.check_multi(MATCH, MATCH, MATCH)
        for path in self.paths[:2]:
            path.unlink()
        incident = self.check_multi(MISSING, MISSING, MATCH)
        self.assertEqual(incident, self.check_multi(MISSING, MISSING, MATCH))
        for path in self.paths[:2]:
            self.assertFalse(os.path.lexists(path))
            self.deploy(path)
        self.assertEqual(baseline, self.check_multi(MATCH, MATCH, MATCH))

    def test_independent_drift(self):
        first, second, third = self.paths
        first.write_text("modified")
        second.chmod(0o600)
        third.write_text("modified")
        third.chmod(0o600)
        self.check_multi(CONTENT, MODE, BOTH)
        second.unlink()
        self.deploy(third)
        self.check_multi(CONTENT, MISSING, MATCH)

    def test_nonregular_objects(self):
        for path in self.paths:
            path.unlink()
        self.paths[0].symlink_to("unmanaged")
        self.paths[1].mkdir()
        os.mkfifo(self.paths[2])
        self.check_multi(TYPE, TYPE, TYPE)

    def test_unavailable_content(self):
        path = self.paths[1]
        path.chmod(0)
        if os.access(path, os.R_OK):
            self.skipTest("operator can read mode 0000")
        self.check_multi(MATCH, ["METADATA_DRIFT", "UNKNOWN"], MATCH)
        path.chmod(0o640)
        self.assertTrue(path.read_bytes() == (FIXTURES / path.name).read_bytes())

    def test_single_entry(self):
        path = self.lab / "application.conf"
        self.deploy(path)
        for findings in (MATCH, BOTH, MISSING):
            with self.subTest(findings=findings):
                if findings == BOTH:
                    path.write_text("modified")
                    path.chmod(0o600)
                elif findings == MISSING:
                    path.unlink()
                report = self.audit()
                self.assertIs(report["compliant"], findings == MATCH)
                self.assertEqual(report, dict(resource=path.name, findings=findings,
                                              compliant=findings == MATCH))

    def test_workspace_permissions(self):
        self.lab.chmod(0o755)
        self.audit(MULTI, reject=True)

    def test_bad_reference(self):
        self.project = self.home / "ansible"
        shutil.copytree(PROJECT / "playbooks", self.project / "playbooks")
        shutil.copytree(PROJECT / "vars", self.project / "vars")
        copies = self.home / "tests/ansible/fixtures"
        shutil.copytree(FIXTURES, copies, symlinks=True)
        self.check_multi(MATCH, MATCH, MATCH)
        last = copies / self.paths[-1].name
        last.unlink()
        self.audit(MULTI, reject=True)
        last.symlink_to(self.paths[0].name)
        self.audit(MULTI, reject=True)
        last.unlink()
        os.mkfifo(last)
        self.audit(MULTI, reject=True)

    def test_bad_definitions(self):
        name = self.paths[0].name
        item = dict(id="example", reference=name, destination=name,
                    mode="0640", ownership="operator")
        self.assertEqual(self.audit(MULTI, definitions=[item])["results"], [
            dict(resource="example", findings=MATCH, compliant=True)
        ])
        for case, definitions in {
            "empty": [],
            "unsafe id": [dict(item, id="../test")],
            "unknown policy": [dict(item, ownership="other")],
            "numeric mode": [dict(item, mode=640)],
            "duplicate id": [item, dict(item, destination="other")],
            "duplicate destination": [item, dict(item, id="other")],
            "absolute": [dict(item, destination=str(self.paths[0]))],
            "traversal": [dict(item, reference="../example")],
            "nested": [dict(item, destination="a/b")],
        }.items():
            with self.subTest(case=case):
                self.audit(MULTI, reject=True, definitions=definitions)


if __name__ == "__main__":
    unittest.main(verbosity=2)
