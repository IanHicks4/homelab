"""Synthetic registry descriptors and disposable report trees. No network."""

from datetime import datetime, timezone
import json
from pathlib import Path
import hashlib
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ansible/roles/registry_assessment/files"))
sys.path.insert(0, str(ROOT / "scripts/ansible"))
import registry as reg
from linux_assessment import publish

REF = reg.APPROVED[0]
CONFIG = "sha256:" + "d" * 64
CID = "1" * 64
NOW = datetime(2026, 1, 2, tzinfo=timezone.utc)
INDEX = "application/vnd.oci.image.index.v1+json"
MEDIA = "application/vnd.oci.image.manifest.v1+json"
PLATFORM = {"os": "linux", "architecture": "amd64"}
def raw(doc):
    return json.dumps(doc, indent=2).encode() + b"\n"


def digest(body):
    return "sha256:" + hashlib.sha256(body).hexdigest()


def manifest(config=CONFIG):
    return raw(dict(schemaVersion=2, mediaType=MEDIA, layers=[],
                    config=dict(mediaType="application/vnd.oci.image.config.v1+json", digest=config)))


def index(*descriptors, marker="old"):
    return raw(dict(schemaVersion=2, mediaType=INDEX, manifests=descriptors,
                    annotations={"marker": marker}))


def ok(body):
    return 200, {"Docker-Content-Digest": digest(body)}, body


CHILD = manifest()
DESC = dict(mediaType=MEDIA, platform=PLATFORM, digest=digest(CHILD))
ORIGINAL = index(DESC)
OLD = digest(ORIGINAL)
NEW = index(DESC, marker="new")
CHALLENGE = ('Bearer realm="https://auth.docker.io/token",service="registry.docker.io",'
             'scope="repository:library/hello-world:pull"')


def source():
    return dict(schema_version=1, host="codex-lab", status="COMPLETE", category="docker",
                timestamp_utc="2026-01-01T00:00:00Z", counts=dict(containers=1, images=1),
                containers=[dict(id=CID, image_id=OLD, reference="hello-world")],
                images=[dict(id=OLD, containers=[CID], digests=["hello-world@" + OLD], **PLATFORM)])


class RegistryTests(unittest.TestCase):
    def test_normalization(self):
        for ref in ("hello-world", "hello-world:latest", "docker.io/hello-world", REF):
            self.assertEqual(reg.normalize(ref), REF)
        nested = "registry.test:5000/a/b"
        self.assertEqual(reg.normalize(nested), nested + ":latest")
        for ref in (*reg.APPROVED, nested + "@" + OLD, nested + ":v1@" + OLD):
            self.assertEqual(reg.normalize(ref), ref)


    def test_exact_scope(self):
        for ref in ("", " hello-world", "a//b", "x:70000/a", "a@sha256:bad", "../hello-world"):
            with self.assertRaises(ValueError):
                reg.normalize(ref)

        for ref in ("other.test/" + REF, REF + "2", REF + "@" + OLD, "hello-world"):
            with self.assertRaises(ValueError):
                reg.Registry(ref)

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
            with patch.object(reg, "get", return_value=(404, {}, b"")):
                report = reg.assess(reg.read_source(home), NOW)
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

    def run_case(self, *responses, data=None):
        local = reg.baselines(data or source(), NOW)[0][REF]
        with patch.object(reg, "get", side_effect=responses) as get:
            result = reg.finding(REF, local)
        return result, get.call_args_list

    def test_anonymous_auth_and_matching_index(self):
        row, calls = self.run_case((401, {"WWW-Authenticate": CHALLENGE}, b""),
                                   ok(b'{"token":"fixture"}'), ok(ORIGINAL), ok(CHILD))
        self.assertEqual(row["comparison"], "MATCH")
        self.assertEqual(row["historical_query"], "NOT_NEEDED")
        self.assertEqual(len(calls), 4)
        self.assertEqual(calls[1].args[:2], ("auth.docker.io",
                         "/token?service=registry.docker.io&scope=repository%3Alibrary%2Fhello-world%3Apull"))
        for call in calls[:2]:
            self.assertNotIn("Authorization", call.args[2])
        self.assertEqual(calls[2].args[2]["Authorization"], "Bearer fixture")
        self.assertNotIn("fixture", json.dumps(row))

    def test_invalid_challenges_and_redirects(self):
        for bad in (CHALLENGE.replace("auth.docker.io", "example.invalid"),
                    CHALLENGE.replace("pull", "push"), CHALLENGE.replace("library", "other"),
                    CHALLENGE.replace("https:", "http:")):
            row, calls = self.run_case((401, {"WWW-Authenticate": bad}, b""))
            self.assertEqual(row["query"], "CHALLENGE_REJECTED")
            self.assertEqual(len(calls), 1)
        for location in ("https://ghcr.io/v2/other/manifests/latest", "https://example.invalid/"):
            with patch.object(reg, "get", return_value=(302, {"Location": location}, b"")) as get:
                row = reg.finding(reg.APPROVED[2], [])
                self.assertEqual(row["query"], "REDIRECT_REJECTED")
                get.assert_called_once()

    def test_sonarr_delegation(self):
        path = "/v2/linuxserver/sonarr/manifests/latest"
        challenge = CHALLENGE.replace("auth.docker.io", "ghcr.io").replace(
            "registry.docker.io", "ghcr.io").replace("library/hello-world", "linuxserver/sonarr")
        replies = [(307, {"Location": "https://ghcr.io" + path}, b""),
                   (401, {"WWW-Authenticate": challenge}, b""),
                   ok(b'{"access_token":"fixture"}'), ok(CHILD)]
        with patch.object(reg, "get", side_effect=replies) as get:
            row = reg.finding(reg.APPROVED[2], [])
        self.assertEqual(row["query"], "SUCCESS")
        self.assertEqual(row["comparison"], "NO_LOCAL_BASELINE")
        for call in get.call_args_list:
            if "Authorization" in call.args[2]:
                self.assertEqual(call.args[:2], ("ghcr.io", path))

    def test_raw_bytes_and_immutable_verification(self):
        row, _ = self.run_case((200, {"Docker-Content-Digest": OLD}, NEW))
        self.assertEqual(row["query"], "DIGEST_MISMATCH")
        row, _ = self.run_case(ok(NEW), ok(CHILD.rstrip()))
        self.assertEqual(row["query"], "DIGEST_MISMATCH")
        row, _ = self.run_case(ok(NEW), ok(CHILD), ok(NEW))
        self.assertEqual(row["historical_query"], "DIGEST_MISMATCH")
        self.assertEqual(row["comparison"], "UNKNOWN")

    def test_equivalent_and_changed_platforms(self):
        row, calls = self.run_case(ok(NEW), ok(CHILD), ok(ORIGINAL))
        self.assertEqual(row["comparison"], "INDEX_CHANGED_PLATFORM_MATCH")
        self.assertEqual(len(calls), 3)  # Identical child fetched once.
        self.assertEqual(calls[-1].args[1], "/v2/library/hello-world/manifests/" + OLD)
        changed = manifest("sha256:" + "b" * 64)
        root = index(dict(DESC, digest=digest(changed)))
        row, _ = self.run_case(ok(root), ok(changed), ok(ORIGINAL), ok(CHILD))
        self.assertEqual(row["comparison"], "CONTENT_CHANGED")
        self.assertEqual(row["historical"]["manifest_digest"], digest(CHILD))
        self.assertEqual(row["upstream"]["manifest_digest"], digest(changed))

    def test_history_unavailable(self):
        row, _ = self.run_case(ok(NEW), ok(CHILD), (404, {}, b""))
        self.assertEqual(row["query"], "SUCCESS")
        self.assertEqual(row["historical_query"], "NOT_FOUND")
        self.assertEqual(row["comparison"], "UNKNOWN")
        ambiguous = index()
        data = source()
        data["images"][0]["digests"] = ["hello-world@" + digest(ambiguous)]
        row, _ = self.run_case(ok(NEW), ok(CHILD), ok(ambiguous), data=data)
        self.assertEqual(row["comparison"], "INDEX_CHANGED_PLATFORM_UNKNOWN")

    def test_repository_and_platform_selection(self):
        data = source()
        data["status"] = "PARTIAL"
        data["images"][0]["digests"] = ["other/hello-world@" + OLD]
        attestation = dict(DESC, digest=OLD, annotations={"vnd.docker.reference.type": "attestation-manifest"})
        row, _ = self.run_case(ok(index(attestation, DESC)), ok(CHILD), data=data)
        self.assertEqual(row["query"], "SUCCESS")
        self.assertEqual(row["comparison"], "UNKNOWN")
        for bad in (index(), index(attestation), index(DESC, dict(DESC, digest=OLD))):
            row, _ = self.run_case(ok(bad))
            self.assertEqual(row["query"], "PLATFORM_UNAVAILABLE")

    def test_single_manifest(self):
        single = json.loads(CHILD)
        single["mediaType"] = "application/vnd.docker.distribution.manifest.v2+json"
        row, calls = self.run_case(ok(raw(single)))
        self.assertIsNone(row["upstream"]["platform"])
        self.assertEqual(row["comparison"], "UNKNOWN")
        self.assertEqual(len(calls), 1)

    def test_errors(self):
        for status, outcome in ((429, "RATE_LIMITED"), (403, "AUTH_REQUIRED"), (404, "NOT_FOUND")):
            row, calls = self.run_case((status, {}, b""))
            self.assertEqual(row["query"], outcome)
            self.assertEqual(len(calls), 1)
        for raw_body in (b"{", b"x" * (reg.LIMIT + 1), b'{"schemaVersion":2,"mediaType":"other"}'):
            row, _ = self.run_case(ok(raw_body))
            self.assertIn(row["query"], ("INVALID_RESPONSE", "UNSUPPORTED"))

    def test_deduplicated_and_independent(self):
        data = source()
        data["containers"].append(dict(data["containers"][0], id="2"*64, reference=REF))
        data["images"][0]["containers"].append("2"*64)
        data["counts"]["containers"] += 1
        with patch.object(reg, "get", side_effect=[ok(ORIGINAL), ok(CHILD), TimeoutError(), ok(CHILD)]):
            report = reg.assess(data, NOW)
        self.assertEqual(report["attempted"], 3)
        self.assertEqual(report["successful"], 2)
        self.assertEqual(report["comparable"], 1)
        self.assertEqual(report["findings"][1]["query"], "TIMEOUT")
        self.assertEqual(report["findings"][2]["comparison"], "NO_LOCAL_BASELINE")


if __name__ == "__main__":
    unittest.main()
