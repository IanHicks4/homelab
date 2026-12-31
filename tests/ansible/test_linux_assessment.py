"""Synthetic evidence and disposable report destinations. No live APT cache."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/ansible"))
sys.path.insert(0, str(ROOT / "ansible/roles/linux_assessment/files"))
import collect_linux as lab
from linux_assessment import publish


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
