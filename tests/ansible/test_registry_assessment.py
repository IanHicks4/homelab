"""Synthetic registry descriptors and disposable report trees. No network."""

from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ansible/roles/registry_assessment/files"))
sys.path.insert(0, str(ROOT / "scripts/ansible"))
import registry as reg
from linux_assessment import publish

REF = reg.APPROVED[0]
OLD, NEW, CHILD, CONFIG = ["sha256:" + c * 64 for c in "abcd"]
CID = "1" * 64
NOW = datetime(2026, 1, 2, tzinfo=timezone.utc)
INDEX = "application/vnd.oci.image.index.v1+json"
MEDIA = "application/vnd.oci.image.manifest.v1+json"
PLATFORM = {"os": "linux", "architecture": "amd64"}
DESC = dict(mediaType=MEDIA, platform=PLATFORM, digest=CHILD)
MANIFEST = dict(schemaVersion=2, mediaType=MEDIA, layers=[],
                config=dict(mediaType="application/vnd.oci.image.config.v1+json", digest=CONFIG))


def source():
    return dict(schema_version=1, host="codex-lab", status="COMPLETE", category="docker",
                timestamp_utc="2026-01-01T00:00:00Z", counts=dict(containers=1, images=1),
                containers=[dict(id=CID, image_id=OLD, reference="hello-world")],
                images=[dict(id=OLD, containers=[CID], digests=["hello-world@" + OLD], **PLATFORM)])


def responses(*descriptors):
    index = dict(schemaVersion=2, mediaType=INDEX, manifests=descriptors)
    return Mock(side_effect=[("Digest: " + NEW).encode(), json.dumps(index).encode(),
                             json.dumps(MANIFEST).encode()])


class RegistryTests(unittest.TestCase):
    def test_normalization(self):
        for ref in ("hello-world", "hello-world:latest", "docker.io/hello-world", REF):
            self.assertEqual(reg.normalize(ref), REF)
        nested = "registry.test:5000/a/b"
        self.assertEqual(reg.normalize(nested), nested + ":latest")
        for ref in (*reg.APPROVED, nested + "@" + OLD, nested + ":v1@" + OLD):
            self.assertEqual(reg.normalize(ref), ref)
        self.assertEqual(reg.compare(nested + "@" + OLD, [], None)[0], "DIGEST_PINNED")

    def test_exact_scope(self):
        for ref in ("", " hello-world", "a//b", "x:70000/a", "a@sha256:bad", "../hello-world"):
            with self.assertRaises(ValueError):
                reg.normalize(ref)
        inspect = Mock()
        for ref in ("other.test/" + REF, REF + "2", REF + "@" + OLD, "hello-world"):
            self.assertEqual(reg.query(ref, inspect)[0], "ERROR")
        inspect.assert_not_called()

    def test_inventory_validation(self):
        for change in (dict(schema_version=True), dict(status="FAILED"), dict(host="other"),
                       dict(timestamp_utc="2026-01-03T00:00:00Z"), dict(category="linux"),
                       dict(containers=[]), dict(timestamp_utc="yesterday")):
            with self.assertRaises(ValueError):
                reg.baselines(dict(source(), **change), NOW)
        bad = source()
        bad["images"][0]["digests"] = ["hello-world@invalid"]
        with self.assertRaises(ValueError):
            reg.baselines(bad, NOW)

    def test_private_input_and_separate_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            folder = publish(home, "localhost", dict(host="codex-lab", status="COMPLETE"), "linux")
            publish(home, "localhost", source(), "docker", "docker")
            saved = {p: p.read_bytes() for p in folder.iterdir()}
            report = reg.assess(reg.read_source(home), NOW, "v0.39.1")
            publish(home, "localhost", report, "registry", "registry")
            self.assertEqual(saved, {p: p.read_bytes() for p in saved})
            self.assertEqual((folder / "registry-latest.md").read_text(), "registry")
            self.assertEqual(json.loads((folder / "registry-latest.json").read_text()), report)
            with self.assertRaises(ValueError):
                publish(home, "automation-lab-01", dict(report, host="automation-lab-01"), "", "registry")
            path = folder / "docker-latest.json"
            path.chmod(0o644)
            with self.assertRaises(ValueError):
                reg.read_source(home)
            path.unlink()
            path.symlink_to(folder / "latest.json")
            with self.assertRaises(OSError):
                reg.read_source(home)

    def test_buildx_probe_is_isolated_and_offline(self):
        with patch.object(reg.subprocess, "run") as run:
            run.side_effect = [Mock(stdout="buildx v0.39.1"), Mock(stdout="--raw --format")]
            report = reg.assess(source(), NOW, reg.probe())
        self.assertEqual(run.call_count, 2)
        for call in run.call_args_list:
            self.assertIn(call.args[0][-1], ("version", "--help"))
            env = call.kwargs["env"]
            self.assertEqual(set(env), {"HOME", "PATH", "DOCKER_CONFIG", "BUILDX_CONFIG"})
            self.assertFalse(Path(env["HOME"]).exists())
        self.assertEqual(report["attempted"], 0)
        self.assertEqual(report["status"], "PARTIAL")
        self.assertTrue(all(r["observed_utc"] is None for r in report["findings"]))

    def test_repository_matching_and_partial_inventory(self):
        data = source()
        data["status"] = "PARTIAL"
        data["images"][0]["digests"] = ["another/hello-world@" + OLD]
        rows = reg.baselines(data, NOW)[0][REF]
        self.assertEqual(rows[0]["repository_digests"], [])
        self.assertEqual(reg.compare(REF, rows, {"root_digest": OLD})[0], "UNKNOWN")
        self.assertEqual(reg.compare(REF, [], {})[0], "NO_LOCAL_BASELINE")

    def test_descriptor_selection_and_bounded_requests(self):
        attest = dict(DESC, digest=OLD, annotations={"vnd.docker.reference.type": "attestation-manifest"})
        inspect = responses(attest, dict(DESC, platform={"os": "unknown"}), DESC)
        result = reg.resolve(REF, inspect)
        self.assertEqual(result["manifest_digest"], CHILD)
        self.assertEqual(result["config_digest"], CONFIG)
        self.assertEqual([c.args[-1] for c in inspect.call_args_list],
                         [REF, "docker.io/library/hello-world@" + NEW,
                          "docker.io/library/hello-world@" + CHILD])
        for descriptors in ([], [attest], [DESC, dict(DESC, digest=OLD)]):
            self.assertEqual(reg.query(REF, responses(*descriptors))[0], "PLATFORM_UNAVAILABLE")

    def test_identity_levels(self):
        local = reg.baselines(source(), NOW)[0][REF]
        upstream = reg.resolve(REF, responses(DESC))
        prior = dict(upstream, root_digest=OLD)
        self.assertEqual(reg.compare(REF, local, prior)[0], "MATCH")
        self.assertEqual(reg.compare(REF, local, upstream)[0], "UNKNOWN")
        self.assertEqual(reg.compare(REF, local, upstream, prior)[0], "INDEX_CHANGED_PLATFORM_MATCH")
        unknown = dict(prior, manifest_digest=None)
        self.assertEqual(reg.compare(REF, local, upstream, unknown)[0], "INDEX_CHANGED_PLATFORM_UNKNOWN")
        changed = dict(prior, manifest_digest="sha256:" + "e" * 64)
        self.assertEqual(reg.compare(REF, local, upstream, changed)[0], "CONTENT_CHANGED")

    def test_single_manifest(self):
        single = dict(MANIFEST, mediaType="application/vnd.docker.distribution.manifest.v2+json")
        inspect = Mock(side_effect=[("Digest: " + NEW).encode(), json.dumps(single).encode()])
        upstream = reg.resolve(REF, inspect)
        self.assertIsNone(upstream["platform"])
        self.assertEqual(upstream["manifest_digest"], NEW)
        self.assertEqual(reg.compare(REF, reg.baselines(source(), NOW)[0][REF], upstream)[0], "UNKNOWN")

    def test_errors(self):
        for error, outcome in ((b"429", "RATE_LIMITED"), (b"unauthorized", "AUTH_REQUIRED"),
                               (b"not found", "NOT_FOUND")):
            inspect = Mock(side_effect=subprocess.CalledProcessError(1, "test", stderr=error))
            self.assertEqual(reg.query(REF, inspect), (outcome, None))
            inspect.assert_called_once()
        timeout = Mock(side_effect=subprocess.TimeoutExpired("test", 1))
        self.assertEqual(reg.query(REF, timeout)[0], "UNREACHABLE")
        for raw in (b"{", b"x" * (reg.LIMIT + 1), b'{"schemaVersion":2,"mediaType":"other"}'):
            inspect = Mock(side_effect=[("Digest: " + NEW).encode(), raw])
            self.assertIn(reg.query(REF, inspect)[0], ("ERROR", "UNSUPPORTED"))

    def test_deduplicated_and_independent(self):
        data = source()
        data["containers"].append(dict(data["containers"][0], id="2"*64, reference=REF))
        data["images"][0]["containers"].append("2"*64)
        data["counts"]["containers"] += 1
        summary = ("Digest: " + OLD).encode()
        inspect = Mock(side_effect=[summary, json.dumps(MANIFEST).encode(),
                                    subprocess.TimeoutExpired("test", 1),
                                    summary, json.dumps(MANIFEST).encode()])
        report = reg.assess(data, NOW, "v0.39.1", inspect)
        self.assertEqual(report["attempted"], 3)
        self.assertEqual(report["successful"], 2)
        self.assertEqual(report["comparable"], 1)
        self.assertEqual(report["findings"][2]["comparison"], "NO_LOCAL_BASELINE")


if __name__ == "__main__":
    unittest.main()
