"""Synthetic evidence and disposable report destinations. No live APT cache."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/ansible"))
import linux_assessment as lab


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

    def test_exact_freshness_boundary(self):
        self.assertTrue(lab.freshness(0.1, 86400)["fresh"])
        self.assertFalse(lab.freshness(0, 86400)["fresh"])
        self.assertIsNone(lab.freshness(None, 86400)["fresh"])
        self.assertIsNone(lab.freshness(86401, 86400)["fresh"])

    def test_private_replacement_and_unsafe_second_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            directory = lab.publish(home, {"run": 1}, "first")
            lab.publish(home, {"run": 2}, "second")
            report = directory / "latest.json"
            md = directory / "latest.md"
            self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
            for path in (report, md):
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            md.unlink()
            md.symlink_to(report)
            with self.assertRaises(PermissionError):
                lab.publish(home, {"run": 3}, "third")
            self.assertEqual(json.loads(report.read_text()), {"run": 2})
            self.assertEqual(set(directory.iterdir()), {report, md})

    def test_reject_linked_parent(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".local").symlink_to(home)
            with self.assertRaises(OSError):
                lab.publish(home, {}, "test")
            self.assertFalse((home / "state").exists())


if __name__ == "__main__":
    unittest.main()
