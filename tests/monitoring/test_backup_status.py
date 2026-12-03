"""Synthetic publisher, local state, and collector regression tests."""

import argparse
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts/monitoring"
sys.path.insert(0, str(SCRIPTS))
import backup_evidence as evidence

module = importlib.util.spec_from_file_location("status", SCRIPTS / "backup-status.py")
status = importlib.util.module_from_spec(module)
module.loader.exec_module(status)

REPO = "a" * 64
SNAPSHOT = "b" * 64
RECOVERY_ID = "20261201T100000Z-Fixture001"
OTHER_ID = "20261201T100001Z-Fixture002"
PRIVATE = b"SENSITIVE-FIXTURE-UNCONTROLLED"


def utc(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def metadata(service, capture):
    if service == "vaultwarden":
        return {"format": "1", "captured_at_utc": utc(capture), "image_id": "sha256:" + SNAPSHOT,
                "image_ref": "synthetic/vaultwarden:fixture", "database_layout": "sqlite_with_matching_wal_if_present"}
    if service == "immich":
        return {"format": "1", "repository_id": REPO, "snapshot_id": SNAPSHOT,
                "run_id": "12345678-1234-1234-abcd-123456789abc",
                "database_captured_at_utc": utc(capture), "filesystem_started_at_utc": utc(capture + 1),
                "filesystem_ended_at_utc": utc(capture + 2), "publication_started_at_utc": utc(capture + 3),
                "scope": "verified_upload_root_database_and_configuration",
                "database_format": "pg_dump_plain_sql_gzip_no_owner_no_acl",
                "consistency": "online_database_first", "validation": "exact_snapshot_media_structure_and_capture_readback"}
    if service == "paperless":
        return {"format": 1, "capture_started_at_utc": utc(capture), "database_captured_at_utc": utc(capture + 1),
                "capture_ended_at_utc": utc(capture + 2), "consistency": "quiesced_application_and_broker",
                "database_format": "pg_dump_plain_sql_gzip_no_owner_no_acl",
                "database": "fixture_db", "restore_role": "fixture_role", "postgres_server_version_num": 180001,
                "extensions": ["plpgsql=1.0"], "persistence": {
                    "application": ["compose.yaml", ".env", "data", "media", "export", "consume"],
                    "broker": "valkey/dump.rdb (RDB-only)"},
                "images": {name: {"id": "sha256:" + SNAPSHOT, "reference": "fixture:tag", "repo_digest": None}
                           for name in ("app", "db", "broker")}}
    return {"schema_version": 1, "repository_id": REPO, "snapshot_id": SNAPSHOT,
            "capture_started_at_utc": utc(capture), "backup_completed_at_utc": utc(capture),
            "scope": "whole_source_tree", "consistency": "supplemental_live_filesystem",
            "validation": {"result": "validated", "method": "authenticated_snapshot_metadata"}}


def metrics(data):
    parsed, families, descriptions = {}, set(), set()
    pattern = rb'homelab_backup_v2_[a-z_]+(?:\{(?:[a-z]+="[a-z0-9_]+")(?:,[a-z]+="[a-z0-9_]+")*\})?'
    for line in data.splitlines():
        if line.startswith(b"# HELP "):
            _, _, name, description = line.split(maxsplit=3)
            assert description and name not in descriptions
            descriptions.add(name)
            continue
        if line.startswith(b"#"):
            directive, kind, name, metric_type = line.split()
            assert (directive, kind, metric_type) == (b"#", b"TYPE", b"gauge")
            assert name in descriptions and name not in families
            families.add(name)
            continue
        key, value = line.split()
        assert re.fullmatch(pattern, key) and re.fullmatch(rb"-?[0-9]+", value)
        assert key.split(b"{")[0] in families and key not in parsed
        parsed[key] = int(value)
    assert data.endswith(b"\n")
    return parsed


class BackupStatus(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="homelab-status-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.state = self.directory("state")
        self.output = self.directory("output")
        self.legacy = self.output / "backup_status.prom"
        self.legacy.write_text("legacy_status 17\n")
        self.config = {"schema_version": 1, "probe_seconds": 2, "workloads": {}}
        self.now = int(time.time())
        with evidence.opened(self.root, evidence.DIR_FLAGS) as fd:
            self.mount_id = evidence.mount_id(fd)
            real_mount, fs, source = evidence.mounts()[self.mount_id]
        for service in evidence.ARTIFACTS:
            repository = service in ("immich", "restic")
            spec = {"root": str(self.directory(service)), "mount": real_mount if service == "restic" else str(self.root),
                    "source": source if service == "restic" else "//synthetic/share",
                    "fstype": "ext4" if service == "restic" else "cifs"}
            if repository:
                spec["repository_id"] = REPO
            self.config["workloads"][service] = {"enabled": True, "destination": spec}
        self.fs = fs

    def directory(self, name):
        folder = self.root / name
        folder.mkdir(mode=0o700)
        return folder

    def spec(self, service):
        return self.config["workloads"][service]["destination"]

    def install_set(self, service, capture, recovery_id=RECOVERY_ID, change=None):
        point = Path(self.spec(service)["root"]) / recovery_id
        point.mkdir(exist_ok=True)
        (point / ".complete").mkdir(exist_ok=True)
        names = evidence.ARTIFACTS[service]
        item = metadata(service, capture)
        if change:
            item.update(change)
        for artifact in names[:-1]:
            (point / artifact).write_bytes(PRIVATE)
        document = (json.dumps(item) if names[-1].endswith(".json") else
                    "".join(f"{key}={value}\n" for key, value in item.items()))
        (point / names[-1]).write_text(document)
        manifest = "".join(f"{hashlib.sha256((point / name).read_bytes()).hexdigest()}  {name}\n" for name in names)
        (point / "SHA256SUMS").write_text(manifest)
        return point

    def fake_mounts(self, service):
        spec = self.spec(service)
        return {self.mount_id: (spec["mount"], spec["fstype"], spec["source"])}

    def probe(self, service, spec, recovery, now, *_unused):
        with patch.object(evidence, "mounts", return_value=self.fake_mounts(service)):
            return evidence.destination(service, spec, recovery, now)

    def writer(self, command, service, **options):
        args = argparse.Namespace(command=command, service=service, operation="backup")
        defaults = {"operation": "backup", "timeout_seconds": 60, "recovery_id": None,
                    "published_at": None, "attempt": None, "outcome": "success", "exit_code": 0,
                    "destination": "unknown", "counts": None, "service_recovery": "unknown"}
        vars(args).update(defaults, **options)
        result = io.StringIO()
        with evidence.opened(self.state, evidence.DIR_FLAGS) as folder:
            with patch.object(status, "now_seconds", return_value=self.now):
                with patch.object(status, "bounded_probe", side_effect=self.probe):
                    with patch.object(evidence, "mounts", return_value=self.fake_mounts(service)):
                        with redirect_stdout(result):
                            status.update(args, folder, self.config["workloads"][service], 2)
        return result.getvalue().strip()

    def collector(self, probe=None):
        with evidence.opened(self.state, evidence.DIR_FLAGS) as folder:
            with evidence.opened(self.output, evidence.DIR_FLAGS) as output:
                with patch.object(status, "now_seconds", return_value=self.now):
                    with patch.object(status, "bounded_probe", side_effect=probe or self.probe):
                        status.collect(folder, output, self.config)
        data = (self.output / status.METRIC_FILE).read_bytes()
        self.assertNotIn(PRIVATE, data)
        self.assertNotIn(REPO.encode(), data)
        self.assertNotIn(SNAPSHOT.encode(), data)
        self.assertNotIn(RECOVERY_ID.encode(), data)
        self.assertEqual(self.legacy.read_text(), "legacy_status 17\n")
        return metrics(data)

    def value(self, samples, name, service=None, **labels):
        if service:
            labels["service"] = service
        suffix = ",".join(f'{key}="{value}"' for key, value in sorted(labels.items()))
        key = status.METRIC_FILE[:-5] + "_" + name + ("{" + suffix + "}" if labels else "")
        return samples[key.encode()]

    def register(self, service, **args):
        token = self.writer("start", service)
        capture = self.now
        self.install_set(service, capture)
        self.now += 6
        self.writer("finish", service, attempt=token, recovery_id=RECOVERY_ID,
                    published_at=utc(self.now), destination="verified", **args)
        return capture

    def test_four_formats_and_metric_contract(self):
        captures = {service: self.register(service) for service in evidence.ARTIFACTS}
        data = self.collector()
        for service, capture in captures.items():
            with self.subTest(service=service):
                self.assertEqual(self.value(data, "capture_timestamp_seconds", service), capture)
                self.assertEqual(self.value(data, "publication_timestamp_seconds", service), capture + 6)
                self.assertEqual(self.value(data, "recovery_known", service), 1)
                self.assertEqual(self.value(data, "recovery_presence_state", service), 1)
                self.assertEqual(self.value(data, "attempt_state", service, operation="backup"), 2)
                self.assertEqual(self.value(data, "attempt_duration_seconds", service, operation="backup"), 6)
                self.assertEqual(self.value(data, "destination_state", service), 1)
        self.assertEqual(self.value(data, "collector_healthy"), 1)
        self.assertEqual(self.value(data, "collector_timestamp_seconds"), self.now)
        exe = shutil.which("promtool")
        if exe:
            subprocess.run([exe, "check", "metrics"], input=(self.output / status.METRIC_FILE).read_bytes(), check=True)

    def test_evidence_rejects_missing_malformed_times_paths_and_links(self):
        for change in ({"format": "2"}, {"captured_at_utc": utc(self.now + 3600)},
                       {"captured_at_utc": "not-a-time"}):
            self.install_set("vaultwarden", self.now, change=change)
            self.assertEqual(self.probe("vaultwarden", self.spec("vaultwarden"), RECOVERY_ID, self.now)[:2],
                             ("verified", "invalid"))
        self.install_set("immich", self.now - 10, change={"filesystem_ended_at_utc": utc(self.now - 30)})
        self.assertEqual(self.probe("immich", self.spec("immich"), RECOVERY_ID, self.now)[1], "invalid")
        self.install_set("restic", self.now, change={"schema_version": True})
        self.assertEqual(self.probe("restic", self.spec("restic"), RECOVERY_ID, self.now)[1], "invalid")

        point = self.install_set("paperless", self.now - 5)
        (point / ".complete").rmdir()
        self.assertEqual(self.probe("paperless", self.spec("paperless"), RECOVERY_ID, self.now)[1], "missing")
        (point / ".complete").mkdir()
        archive = point / "database.sql.gz"
        archive.unlink()
        self.assertEqual(self.probe("paperless", self.spec("paperless"), RECOVERY_ID, self.now)[1], "missing")
        archive.symlink_to(self.legacy)
        self.assertEqual(self.probe("paperless", self.spec("paperless"), RECOVERY_ID, self.now)[1], "invalid")
        archive.unlink()
        os.link(self.legacy, archive)
        self.assertEqual(self.probe("paperless", self.spec("paperless"), RECOVERY_ID, self.now)[1], "invalid")
        archive.unlink()
        self.install_set("paperless", self.now - 5)
        manifest = point / "SHA256SUMS"
        manifest.write_text(manifest.read_text().replace("database.sql.gz", "../other"))
        self.assertEqual(self.probe("paperless", self.spec("paperless"), RECOVERY_ID, self.now)[1], "invalid")
        self.assertEqual(self.probe("paperless", self.spec("paperless"), "../other", self.now)[1], "invalid")

    def test_disabled_missing_and_unavailable_destinations(self):
        self.config["workloads"]["immich"]["enabled"] = False
        self.config["workloads"]["immich"]["destination"] = None
        before = self.register("vaultwarden")
        point = Path(self.spec("vaultwarden")["root"]) / RECOVERY_ID
        (point / "capture.txt").unlink()
        data = self.collector()
        self.assertEqual(self.value(data, "recovery_presence_state", "vaultwarden"), 2)
        self.assertEqual(self.value(data, "enabled", "immich"), 0)
        self.assertEqual(self.value(data, "recovery_known", "paperless"), 0)
        self.assertEqual(self.value(data, "capture_timestamp_seconds", "paperless"), -1)
        token = self.writer("start", "vaultwarden")
        self.writer("finish", "vaultwarden", attempt=token, outcome="destination_unavailable",
                    exit_code=75, destination="unavailable")
        data = self.collector(lambda *_: ("unavailable", "unknown", None))
        self.assertEqual(self.value(data, "capture_timestamp_seconds", "vaultwarden"), before)
        self.assertEqual(self.value(data, "recovery_presence_state", "vaultwarden"), 0)
        self.assertEqual(self.value(data, "destination_state", "vaultwarden"), 2)
        self.assertEqual(self.value(data, "attempt_state", "vaultwarden", operation="backup"), 4)
        spec = self.spec("vaultwarden")
        for fs, expected in (("autofs", "unavailable"), ("tmpfs", "wrong_mount")):
            with patch.object(evidence, "mounts", return_value={self.mount_id: (spec["mount"], fs, "fixture")}):
                self.assertEqual(evidence.destination("vaultwarden", spec, RECOVERY_ID, self.now),
                                 (expected, "unknown", None))
        data = self.collector(lambda *_: ("wrong_mount", "unknown", None))
        self.assertEqual(self.value(data, "destination_state", "vaultwarden"), 3)

    def test_reviewed_reconciliation_clears_presence_only_for_exact_new_point(self):
        capture = self.register("vaultwarden")
        original = Path(self.spec("vaultwarden")["root"]) / RECOVERY_ID
        (original / ".complete").rmdir()
        data = self.collector()
        self.assertEqual(self.value(data, "destination_state", "vaultwarden"), 1)
        self.assertEqual(self.value(data, "recovery_presence_state", "vaultwarden"), 2)
        self.assertEqual(self.value(data, "capture_timestamp_seconds", "vaultwarden"), capture)
        before = self.value(data, "attempt_timestamp_seconds", "vaultwarden", operation="backup")

        new_capture = self.now
        self.install_set("vaultwarden", new_capture, OTHER_ID)
        data = self.collector()
        self.assertEqual(self.value(data, "recovery_presence_state", "vaultwarden"), 2)
        self.assertEqual(self.value(data, "capture_timestamp_seconds", "vaultwarden"), capture)
        self.writer("reconcile", "vaultwarden", recovery_id=OTHER_ID)
        data = self.collector()
        self.assertEqual(self.value(data, "recovery_presence_state", "vaultwarden"), 1)
        self.assertEqual(self.value(data, "capture_timestamp_seconds", "vaultwarden"), new_capture)
        self.assertEqual(self.value(data, "publication_timestamp_seconds", "vaultwarden"), -1)
        self.assertEqual(self.value(data, "attempt_timestamp_seconds", "vaultwarden", operation="backup"), before)

    def test_failure_contention_and_service_recovery_independent(self):
        prior = self.register("vaultwarden", outcome="failed", exit_code=70, service_recovery="failed")
        data = self.collector()
        self.assertEqual(self.value(data, "recovery_known", "vaultwarden"), 1)
        self.assertEqual(self.value(data, "attempt_state", "vaultwarden", operation="backup"), 3)
        self.assertEqual(self.value(data, "service_recovery_failed", "vaultwarden"), 1)
        for outcome, code, number in (("lock_contended", 73, 5), ("interrupted", 143, 6), ("failed", 74, 3)):
            token = self.writer("start", "vaultwarden")
            self.writer("finish", "vaultwarden", attempt=token, outcome=outcome, exit_code=code)
            data = self.collector()
            self.assertEqual(self.value(data, "capture_timestamp_seconds", "vaultwarden"), prior)
            self.assertEqual(self.value(data, "attempt_state", "vaultwarden", operation="backup"), number)
            self.assertEqual(self.value(data, "service_recovery_failed", "vaultwarden"), 1)

    def test_reviewed_service_assessment_preserves_independent_history(self):
        capture = self.register("paperless", outcome="failed", exit_code=70, service_recovery="failed")
        assessment = self.now
        self.now += 10
        with self.assertRaises(status.StaleUpdate):
            self.writer("assess-service", "paperless", observed_at=utc(assessment), result="success")
        self.writer("assess-service", "paperless", observed_at=utc(self.now), result="success")
        data = self.collector()
        self.assertEqual(self.value(data, "service_recovery_failed", "paperless"), 0)
        self.assertEqual(self.value(data, "capture_timestamp_seconds", "paperless"), capture)
        self.assertEqual(self.value(data, "attempt_exit_code", "paperless", operation="backup"), 70)

    def test_forced_attempt_reports_actual_exit_and_unresolved_recovery(self):
        capture = self.register("vaultwarden")
        token = self.writer("start", "vaultwarden")
        with self.assertRaises(ValueError):
            self.writer("finish", "vaultwarden", attempt=token, outcome="interrupted", exit_code=0,
                        termination="forced", service_recovery="unresolved", recovery_id=RECOVERY_ID,
                        published_at=utc(self.now))
        self.writer("finish", "vaultwarden", attempt=token, outcome="interrupted", exit_code=0,
                    termination="forced", service_recovery="unresolved")
        state = json.loads((self.state / "vaultwarden.json").read_text())
        self.assertEqual(state["attempts"]["backup"]["termination"], "forced")
        self.assertTrue(state["service_recovery"]["unresolved"])
        data = self.collector()
        self.assertEqual(self.value(data, "capture_timestamp_seconds", "vaultwarden"), capture)
        self.assertEqual(self.value(data, "attempt_exit_code", "vaultwarden", operation="backup"), 0)
        self.assertEqual(self.value(data, "attempt_state", "vaultwarden", operation="backup"), 6)
        self.assertEqual(self.value(data, "service_recovery_failed", "vaultwarden"), 1)

    def test_partial_restic_and_unregistered_history(self):
        prior = self.register("restic")
        token = self.writer("start", "restic")
        self.install_set("restic", self.now, OTHER_ID)
        with self.assertRaises(ValueError):
            self.writer("finish", "restic", attempt=token, recovery_id=OTHER_ID, published_at=utc(self.now),
                        outcome="failed", exit_code=3)
        self.writer("finish", "restic", attempt=token, outcome="failed", exit_code=3)
        data = self.collector()
        self.assertEqual(self.value(data, "capture_timestamp_seconds", "restic"), prior)
        self.assertEqual(self.value(data, "attempt_exit_code", "restic", operation="backup"), 3)
        # A trusted producer can also report a zero exit without a verified publication.
        token = self.writer("start", "restic")
        self.writer("finish", "restic", attempt=token)
        self.assertEqual(self.value(self.collector(), "capture_timestamp_seconds", "restic"), prior)

        point = self.install_set("vaultwarden", self.now - 100)
        (point / "vaultwarden.tar.gz").write_bytes(b"x" * len(PRIVATE))
        with self.assertRaises(ValueError):
            self.writer("reconcile", "vaultwarden", recovery_id=RECOVERY_ID)
        self.install_set("vaultwarden", self.now - 100)
        self.writer("reconcile", "vaultwarden", recovery_id=RECOVERY_ID)
        data = self.collector()
        self.assertEqual(self.value(data, "capture_timestamp_seconds", "vaultwarden"), self.now - 100)
        self.assertEqual(self.value(data, "publication_timestamp_seconds", "vaultwarden"), -1)
        self.assertEqual(self.value(data, "attempt_state", "vaultwarden", operation="backup"), 0)
        with self.assertRaises(status.StaleUpdate):
            self.writer("reconcile", "vaultwarden", recovery_id=RECOVERY_ID)

    def test_stale_attempt_malformed_state_and_restore(self):
        first = self.writer("start", "paperless", timeout_seconds=1)
        self.now += 2
        self.assertEqual(self.value(self.collector(), "attempt_state", "paperless", operation="backup"), 7)
        second = self.writer("start", "paperless")
        with self.assertRaises(status.StaleUpdate):
            self.writer("finish", "paperless", attempt=first, outcome="interrupted", exit_code=143)
        self.writer("finish", "paperless", attempt=second, outcome="interrupted", exit_code=143)
        self.writer("restore", "paperless", operation="restore", observed_at=utc(self.now - 20), result="success")
        with self.assertRaises(status.StaleUpdate):
            self.writer("restore", "paperless", operation="restore", observed_at=utc(self.now - 21), result="failed")
        self.assertEqual(self.value(self.collector(), "check_result", "paperless", operation="restore"), 1)
        (self.state / "paperless.json").write_bytes(PRIVATE)
        data = self.collector()
        self.assertEqual(self.value(data, "collector_healthy"), 0)
        self.assertEqual(self.value(data, "status_valid", "paperless"), 0)
        self.assertEqual(self.value(data, "recovery_known", "paperless"), 0)
        with self.assertRaises(ValueError):
            self.writer("start", "paperless")

    def test_maintenance_independent_results(self):
        for operation in status.OPERATIONS[1:]:
            token = self.writer("start", "restic", operation=operation)
            counts = [11, 2, 13, 0] if operation == "retention" else None
            self.writer("finish", "restic", operation=operation, attempt=token, counts=counts)
            self.now += 2
            token = self.writer("start", "restic", operation=operation)
            self.writer("finish", "restic", operation=operation, attempt=token, outcome="failed", exit_code=74)
        data = self.collector()
        for operation in status.OPERATIONS[1:]:
            self.assertEqual(self.value(data, "check_result", "restic", operation=operation), 2)
            self.assertGreater(self.value(data, "check_timestamp_seconds", "restic", operation=operation),
                               self.value(data, "check_last_success_timestamp_seconds", "restic", operation=operation))
        self.assertEqual(self.value(data, "retention_removal_candidates", "restic", policy="baseline"), 2)
        self.assertEqual(self.value(data, "retention_retained", "restic", policy="extended"), 13)

    def test_failure_preserves_atomic_metrics_and_collector_lock(self):
        self.collector()
        output = self.output / status.METRIC_FILE
        previous = output.read_bytes()
        inode = output.stat().st_ino
        with patch.object(os, "replace", side_effect=OSError("synthetic rename error")):
            with self.assertRaises(OSError):
                self.collector()
        self.assertEqual(output.read_bytes(), previous)
        with evidence.opened(self.output, evidence.DIR_FLAGS) as folder:
            with status.locked(folder, ".homelab-backup-v2.lock"):
                with self.assertRaises(BlockingIOError):
                    self.collector()
        self.now += 1
        self.collector()
        self.assertNotEqual(inode, output.stat().st_ino)
        self.assertEqual(sorted(p.name for p in self.output.iterdir()),
                         [".homelab-backup-v2.lock", "backup_status.prom", status.METRIC_FILE])
        output.unlink()
        output.symlink_to(self.legacy)
        with self.assertRaises(OSError):
            self.collector()
        self.assertEqual(self.legacy.read_text(), "legacy_status 17\n")

    def test_bound_probe(self):
        sleeper = self.root / "slow.py"
        sleeper.write_text("import time\ntime.sleep(20)\n")
        start = time.monotonic()
        with patch.object(status, "__file__", str(sleeper)):
            self.assertEqual(status.bounded_probe("immich", self.spec("immich"), RECOVERY_ID,
                                                   self.now, 1, None), ("unavailable", "unknown", None))
        self.assertLess(time.monotonic() - start, 4)

    def test_real_cli_concurrent_writer_and_restic_presence(self):
        if self.fs != "ext4":
            self.skipTest("real mount scenario needs an existing ext4 scratch filesystem")
        for service in ("vaultwarden", "immich", "paperless"):
            self.config["workloads"][service] = {"enabled": False, "destination": None}
        config_path = self.root / "config.json"
        config_path.write_text(json.dumps(self.config))

        def cli(*args):
            return subprocess.run(
                [sys.executable, "-B", str(SCRIPTS / "backup-status.py"),
                 "--config", str(config_path), "--state-dir", str(self.state), *args],
                capture_output=True, check=False)

        with ThreadPoolExecutor(max_workers=8) as pool:
            writes = list(pool.map(lambda _: cli("start", "restic", "--timeout-seconds", "60"), range(8)))
        self.assertEqual(sorted(result.returncode for result in writes), [0] + [73] * 7,
                         [result.stderr.decode() for result in writes])
        attempt = next(result.stdout.decode().strip() for result in writes if result.returncode == 0)
        captured = json.loads((self.state / "restic.json").read_text())["attempts"]["backup"]["start"]
        self.install_set("restic", captured)
        result = cli("finish", "restic", "--attempt", attempt, "--outcome", "success", "--exit-code", "0",
                     "--recovery-id", RECOVERY_ID, "--published-at", utc(captured))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(cli("finish", "restic", "--attempt", attempt,
                             "--outcome", "failed", "--exit-code", "74").returncode, 73)
        self.assertEqual(cli("start", "unknown", "--timeout-seconds", "60").returncode, 2)
        self.assertEqual(cli("start", "vaultwarden", "--timeout-seconds", "60").returncode, 74)
        result = cli("collect", "--output-dir", str(self.output))
        self.assertEqual(result.returncode, 0, result.stderr)
        samples = metrics((self.output / status.METRIC_FILE).read_bytes())
        self.assertEqual(self.value(samples, "recovery_presence_state", "restic"), 1)
        self.assertEqual(self.value(samples, "capture_timestamp_seconds", "restic"), captured)
        (self.state / "restic.json").write_bytes(PRIVATE)
        result = cli("collect", "--output-dir", str(self.output))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn(PRIVATE, result.stderr + result.stdout + (self.output / status.METRIC_FILE).read_bytes())


if __name__ == "__main__":
    os.umask(0o077)
    unittest.main(verbosity=2)
