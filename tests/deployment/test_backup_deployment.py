"""Disposable Git releases, local process supervision and scheduler state."""

import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deployment"))
import release
import schedule

launcher_spec = importlib.util.spec_from_file_location("backup_launcher", ROOT / "scripts/deployment/backup-launcher.py")
launcher = importlib.util.module_from_spec(launcher_spec)
launcher_spec.loader.exec_module(launcher)

FIXTURE = """#!/usr/bin/env bash
set -eu
dir=$LR_SOURCE
mode=$(cat "$dir/mode")
printf '%s\\n' "$mode" >> "$dir/calls"
echo 'SENSITIVE_FIXTURE ignored child diagnostic' >&2
if [[ $mode == wait || $mode == hold ]]; then
    trap 'touch "$dir/stopping"; sleep 0.35; exit 143' TERM
    touch "$dir/ready"
    while [[ ! -e $dir/proceed ]]; do sleep 0.05; done
fi
if [[ $mode == empty ]]; then exit 0; fi
if [[ $mode == orphan ]]; then
    setsid /bin/bash -c '
        touch "$1/descendant-ready"
        while [[ -d $1 && ! -e $1/release-descendant ]]; do sleep 0.05; done
    ' bash "$dir" </dev/null >/dev/null 2>&1 &
    exit 0
fi
case ${1-} in
    check) printf 'job=restic operation=check event=completed\\n' >&2; exit 0 ;;
    check-data) printf 'job=restic operation=check-data event=completed\\n' >&2; exit 0 ;;
    retention)
        for n in 7 14; do
            printf 'job=restic operation=retention event=completed dry_run=yes weekly=4 monthly=6 daily=%s retained=1 removal_candidates=0\\n' "$n" >&2
        done
        exit 0 ;;
esac
utc=$(date -u +%FT%TZ)
printf -v suffix 'Fixture%03d' "$(wc -l < "$dir/calls")"
id=$(date -u +%Y%m%dT%H%M%SZ)-$suffix
point=$LR_STATUS_ROOT/$id
mkdir -p "$point/.complete"
printf '{"schema_version":1,"repository_id":"%s","snapshot_id":"%064d","capture_started_at_utc":"%s","backup_completed_at_utc":"%s","scope":"whole_source_tree","validation":{"result":"validated","method":"authenticated_snapshot_metadata"},"consistency":"supplemental_live_filesystem"}\\n' "$LR_REPOSITORY_ID" 2 "$utc" "$utc" > "$point/snapshot.json"
(cd "$point" && sha256sum snapshot.json > SHA256SUMS)
if [[ $mode == absent ]]; then rmdir "$point/.complete"; fi
printf 'job=restic outcome=validated recovery_id=%s retryable=no\\n' "$id" >&2
if [[ $mode == conflict ]]; then
    echo 'job=restic outcome=validated recovery_id=20261201T100001Z-Fixture002 retryable=no' >&2
fi
if [[ $mode == partial ]]; then
    echo 'job=restic operation=backup phase=backup restic_status=3' >&2
    exit 74
fi
if [[ $mode == failed ]]; then exit 74; fi
exit 0
"""


def epoch(text):
    return int(datetime.fromisoformat(text).timestamp())


class Scheduling(unittest.TestCase):
    def test_retry_bounds_duplicate_boot_disable_rollback_supersession(self):
        for job, hour in (("immich", 6), ("paperless", 10)):
            with self.subTest(job=job):
                self.check_retry_bounds(job, hour)

    def check_retry_bounds(self, job, hour):
        start = epoch(f"2026-12-03T{hour:02d}:00:00+00:00")
        state = schedule.new_state()
        self.assertEqual(schedule.select(job, state, start + 20, "a", True), "regular")
        self.assertIsNone(schedule.select(job, state, start + 30, "a", True))
        schedule.retry_after(job, state, start + 30)
        # A reboot can retain the one pending retry, never a backlog.
        state = json.loads(json.dumps(state))
        self.assertIsNone(schedule.select(job, state, start + 1829, "a", True))
        self.assertEqual(schedule.select(job, state, start + 1830, "a", True), "retry")
        schedule.retry_after(job, state, start + 1835)
        self.assertEqual(schedule.select(job, state, start + 3635, "a", True), "retry")
        schedule.retry_after(job, state, start + 3640)
        self.assertIsNone(state["due"])

        state = schedule.new_state()
        self.assertIsNone(schedule.select(job, state, start + 1000, "a", True))
        self.assertEqual(schedule.select(job, state, start + 43200, "a", True), "regular")
        schedule.retry_after(job, state, start + 43201)
        self.assertIsNone(schedule.select(job, state, start + 46000, "b", True))
        self.assertIsNone(schedule.select(job, state, start + 46000, "a", True))
        schedule.retry_after(job, state, start + 43201)
        self.assertIsNone(schedule.select(job, state, start + 46000, "a", False))
        self.assertIsNone(schedule.select(job, state, start + 46000, "a", True))
        schedule.retry_after(job, state, start + 86000)
        self.assertIsNone(state["due"])
        schedule.retry_after(job, state, start + 84000)
        self.assertEqual(schedule.select(job, state, start + 86400, "a", True), "regular")
        self.assertIsNone(state["due"])
        self.assertIsNone(schedule.select(job, state, start + 85000, "a", True))

    def test_utc_cadence_over_both_dst_boundaries_and_quarterly_windows(self):
        zone = ZoneInfo("America/New_York")
        for sample in ("2026-03-08T06:00:00+00:00", "2026-11-01T06:00:00+00:00"):
            start, end = schedule.window("vaultwarden", epoch(sample))
            self.assertEqual(end - start, 3 * 3600)
            self.assertNotEqual(datetime.fromtimestamp(start, zone).utcoffset(),
                                datetime.fromtimestamp(end, zone).utcoffset())
        start, end = schedule.window("restic-full-data", epoch("2026-11-15T00:00:00+00:00"))
        self.assertEqual(start, epoch("2026-10-01T16:00:00+00:00"))
        self.assertEqual(end, epoch("2027-01-01T16:00:00+00:00"))

    def test_structured_event_safety_and_independent_service_and_publication(self):
        event = launcher.Events("paperless", "backup")
        rid = "20261201T100000Z-Fixture001"
        at = "2026-12-01T10:00:00Z"
        event.line(f"job=paperless outcome=validated recovery_id={rid} retryable=no", at)
        event.line(f"job=paperless event=published recovery_id={rid} published_at_utc={at}", at)
        event.line("job=paperless-broker outcome=service_recovery_failed recovery_id=- retryable=no", at)
        self.assertTrue(event.recovery_failed)
        self.assertEqual(event.publication(), (rid, at))
        event.line(f"job=paperless event=published recovery_id={rid} published_at_utc=malformed", at)
        self.assertIsNone(event.publication())
        offline = launcher.Events("immich", "backup")
        offline.line("job=immich outcome=destination_unavailable recovery_id=- retryable=no", at)
        self.assertFalse(offline.retryable)
        offline.line("job=immich outcome=destination_unavailable recovery_id=- retryable=yes", at)
        self.assertTrue(offline.retryable)
        for code in (0, 64, 70, 73, 74, 143):
            self.assertNotEqual(launcher.attempt_outcome(code, offline), "destination_unavailable")
        self.assertEqual(launcher.attempt_outcome(75, offline), "destination_unavailable")
        offline.validated.append((rid, at))
        self.assertEqual(launcher.attempt_outcome(75, offline), "failed")

    def test_supervision_deadlines_and_grace_with_real_processes(self):
        with tempfile.TemporaryDirectory() as folder:
            marker = Path(folder) / "recovery"
            events = launcher.Events("vaultwarden", "backup")
            observations = []

            def run(source, deadline=0.5, grace=0.35):
                return launcher.run_child([sys.executable, "-c", source], {}, (), deadline, grace,
                                          launcher.Stop(), events, "fixture", observations.append)

            self.assertEqual(run("raise SystemExit(7)"), (7, None))
            self.assertEqual(observations, [])
            graceful = (
                "import signal,time,pathlib\n"
                "def recover(*_):\n"
                "    time.sleep(0.12)\n"
                f"    pathlib.Path({str(marker)!r}).touch()\n"
                "    raise SystemExit(0)\n"
                "signal.signal(signal.SIGTERM,recover)\n"
                "while True: time.sleep(0.01)\n"
            )
            self.assertEqual(run(graceful), (0, "cancelled"))
            self.assertTrue(marker.exists())
            self.assertEqual(observations, ["cancelled"])
            observations.clear()
            ignore = "import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(30)"
            self.assertEqual(run(ignore), (137, "forced"))
            self.assertEqual(observations, ["cancelled", "forced"])
            events.retryable = True
            self.assertEqual(launcher.attempt_outcome(75, events, "forced"), "interrupted")

    def test_escalation_waits_for_adopted_process_and_retains_lock(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            pid_file = root / "child"
            guard = root / "guard"
            guard.touch()
            observations = []

            def notify(termination):
                observations.append(termination)
                with self.assertRaises(BlockingIOError):
                    with release.lock(root, "guard", exclusive=True):
                        pass

            sleeper = "import time; time.sleep(30)"
            spawn = ("import subprocess,sys,pathlib\n"
                     f"child=subprocess.Popen([sys.executable,'-c',{sleeper!r}],start_new_session=True)\n"
                     f"pathlib.Path({str(pid_file)!r}).write_text(str(child.pid))\n")
            with release.lock(root, "guard", exclusive=True) as fd:
                code, termination = launcher.run_child([sys.executable, "-c", spawn], {}, (fd,),
                    0.45, 0.25, launcher.Stop(), launcher.Events("restic", "backup"), "fixture", notify)
                self.assertEqual((code, termination), (0, "forced"))
                self.assertFalse(Path("/proc", pid_file.read_text()).exists())
            self.assertEqual(observations, ["cancelled", "forced"])
            with release.lock(root, "guard", exclusive=True):
                pass

    def test_status_writer_contention_budget(self):
        outcomes = [subprocess.CompletedProcess([], 73, b""), subprocess.CompletedProcess([], 0, b"ready")]
        with patch.object(launcher.subprocess, "run", side_effect=outcomes) as run:
            self.assertEqual(launcher.status_call(["writer"], ["start"], ()), (0, "ready"))
        self.assertEqual(run.call_count, 2)


class Deployment(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="backup-deployment-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.git = self.root / "repo"
        self.opt = self.root / "opt"
        self.etc = self.root / "etc"
        self.var = self.root / "var"
        self.source = self.root / "source"
        self.records = self.var / "backup-staging/records"
        self.locks = self.var / "locks"
        for folder in (self.git, self.opt, self.opt / "releases", self.etc / "backups",
                       self.etc / "monitoring", self.etc / "credentials", self.source, self.locks,
                       self.var / "backup-status", self.var / "backup-scheduler",
                       self.var / "backup-staging/restic", self.records):
            folder.mkdir(parents=True)
        self.opt.chmod(0o755)
        (self.opt / "releases").chmod(0o755)
        self.legacy_cron = self.root / "synthetic-cron"
        self.legacy_cron.write_text("fixture legacy schedule\n")
        for name in ("deployment.lock", "restic.invocation.lock", "local-restic.lock"):
            (self.locks / name).touch()
        self.git_call("init", "-q")
        for name in release.FILES:
            p = self.git / name
            p.parent.mkdir(parents=True, exist_ok=True)
            if name.endswith(("backup-restic.sh", "maintain-restic.sh")):
                p.write_text(FIXTURE)
            else:
                p.write_bytes((ROOT / name).read_bytes())
            p.chmod(0o755 if os.access(ROOT / name, os.X_OK) else 0o644)
        self.first = self.commit("first")
        self.deploy("stage", self.first)
        self.deploy("promote", self.first)

    def git_call(self, *args):
        return subprocess.check_output(["git", "-C", str(self.git), "-c", "user.name=Lab",
                                        "-c", "user.email=lab@example.invalid", *args], text=True)

    def commit(self, message):
        self.git_call("add", ".")
        self.git_call("commit", "-qm", message)
        return self.git_call("rev-parse", "HEAD").strip()

    def deploy(self, action, commit):
        output = subprocess.run([sys.executable, str(ROOT / "scripts/deployment/release.py"), action,
                                 "--repo", str(self.git), "--commit", commit, "--root", str(self.opt),
                                 "--locks", str(self.locks)], capture_output=True)
        self.assertEqual(output.returncode, 0, output.stderr)
        return output

    def configure(self):
        mounted = json.loads(subprocess.check_output(
            ["findmnt", "-J", "-T", str(self.root), "-o", "TARGET,SOURCE,FSTYPE"], text=True))["filesystems"][0]
        if mounted["fstype"] != "ext4" or "[" in mounted["source"]:
            self.skipTest("real status integration fixture needs a whole ext4 test mount")
        mount, device = mounted["target"], mounted["source"]
        repo = "a" * 64
        data = json.loads((ROOT / "configs/backups/restic.example.json").read_text())
        data["manual"] = dict.fromkeys(data["manual"], True)
        data["env"].update(LR_SOURCE=str(self.source), LR_STATUS_ROOT=str(self.records),
                           LR_REPOSITORY=str(self.root / "synthetic"), LR_REPOSITORY_ID=repo,
                           LR_SOURCE_MOUNT=mount, LR_SOURCE_DEVICE=device,
                           LR_REPOSITORY_MOUNT=mount, LR_REPOSITORY_DEVICE=device,
                           LR_MIN_FREE_BYTES=1024, LR_STAGE_ROOT=str(self.var / "backup-staging/restic"),
                           LR_LOCK_FILE=str(self.locks / "local-restic.lock"),
                           LR_CREDENTIAL_FILE=str(self.etc / "credentials/disposable"))
        (self.etc / "backups/restic.json").write_text(json.dumps(data))
        monitor = json.loads((ROOT / "configs/monitoring/backup-status.example.json").read_text())
        monitor["workloads"]["restic"] = {"enabled": True, "destination": {
            "mount": mount, "source": device, "root": str(self.records), "fstype": "ext4", "repository_id": repo}}
        (self.etc / "monitoring/backup-status.json").write_text(json.dumps(monitor))

    def command(self, job="restic", mode="manual"):
        return ["flock", "--no-fork", "--shared", "--nonblock", "--conflict-exit-code", "73",
                str(self.locks / "deployment.lock"), sys.executable, "-I",
                str(self.opt / "current/scripts/deployment/backup-launcher.py"), mode, job,
                "--root", str(self.opt), "--etc", str(self.etc), "--var", str(self.var)]

    def run_job(self, job="restic"):
        result = subprocess.run(self.command(job), capture_output=True, timeout=12)
        self.assertNotIn(b"SENSITIVE_FIXTURE", result.stdout + result.stderr)
        return result

    def wait_file(self, path):
        for _ in range(100):
            if path.exists():
                return
            time.sleep(0.02)
        self.fail("fixture did not reach expected boundary")

    def test_exact_release_atomic_switch_and_rollback(self):
        path = self.git / "scripts/backups/backup-restic.sh"
        path.write_text(FIXTURE + "\n# change")
        second = self.commit("second")
        path.write_text("dirty unreviewed workspace\n")
        self.deploy("plan", second)
        self.assertFalse((self.opt / "releases" / second).exists())
        self.deploy("stage", second)
        self.assertTrue((self.opt / "current").readlink().name == self.first)
        self.deploy("promote", second)
        self.assertTrue((self.opt / "current").readlink().name == second)
        self.assertNotIn("dirty", (self.opt / "current/scripts/backups/backup-restic.sh").read_text())
        self.deploy("promote", self.first)
        self.assertTrue((self.opt / "releases" / second).is_dir())
        self.assertEqual((self.opt / "current").readlink().name, self.first)
        self.assertEqual(self.legacy_cron.read_text(), "fixture legacy schedule\n")
        tampered = self.opt / "releases" / second / "scripts/backups/backup-restic.sh"
        tampered.write_text("tampered")
        with self.assertRaises(ValueError):
            release.verify(self.opt / "releases" / second, second)
        current = self.opt / "current"
        current.unlink()
        current.symlink_to("../unsafe")
        with self.assertRaises(ValueError):
            release.active(self.opt)

    def test_unverified_invalid_config_and_lock_cannot_start_child(self):
        self.configure()
        p = self.etc / "backups/restic.json"
        p.chmod(0o666)
        self.assertEqual(self.run_job().returncode, 74)
        p.chmod(0o600)
        with patch.object(release.os, "geteuid", return_value=os.geteuid() + 1):
            with self.assertRaises(ValueError):
                release.trusted(p, 0o600, directory=False)
        config = json.loads(p.read_text())
        config["env"]["RESTIC_PASSWORD"] = "SENSITIVE_FIXTURE"
        p.write_text(json.dumps(config))
        self.assertEqual(self.run_job().returncode, 74)
        self.configure()
        with release.lock(self.locks, "restic.invocation.lock", exclusive=True):
            self.assertEqual(self.run_job().returncode, 73)
        self.assertEqual(self.run_job("arbitrary").returncode, 64)
        status_dir = self.var / "backup-status"
        (status_dir / ".writer.lock").touch()
        with release.lock(status_dir, ".writer.lock", exclusive=True):
            self.assertEqual(self.run_job().returncode, 73)
        self.assertFalse((self.source / "calls").exists())

    def test_configured_grace_caps_and_manual_release_gate(self):
        self.configure()
        p = self.etc / "backups/restic.json"
        data = json.loads(p.read_text())
        self.assertEqual(launcher.config("restic", self.etc, self.var)[0]["recovery_seconds"]["backup"], 180)
        for value in (0, 721):
            data["recovery_seconds"]["backup"] = value
            p.write_text(json.dumps(data))
            self.assertEqual(self.run_job().returncode, 74)
        self.configure()
        with release.lock(self.locks, "deployment.lock", exclusive=True):
            self.assertEqual(self.run_job().returncode, 73)
        self.assertFalse((self.source / "calls").exists())

    def test_paperless_requires_reviewed_coordination_for_both_modes(self):
        path = self.etc / "backups/paperless.json"
        data = json.loads((ROOT / "configs/backups/paperless.example.json").read_text())
        path.write_text(json.dumps(data))
        self.assertFalse(launcher.config("paperless", self.etc, self.var)[0]["scheduled"]["backup"])
        stage = self.var / "backup-staging/paperless"
        data["env"].update(
            PL_STAGE_ROOT=str(stage), PL_LOCK_FILE=str(stage / ".paperless.lock"),
            PL_APP_IMAGE_DIGEST="ghcr.io/paperless-ngx/paperless-ngx@sha256:" + "a" * 64,
            PL_COORDINATION_TIMEOUT=90, PL_APP_READY_DEADLINE=60, PL_SOURCE_FSTYPE="ext4",
            PL_CAPTURE_BUDGET=1024, PL_DB_BUDGET=1024, PL_DEST_RESERVE=1024,
        )
        for mode, other in (("scheduled", "manual"), ("manual", "scheduled")):
            with self.subTest(mode=mode):
                data[mode]["backup"] = True
                data[other]["backup"] = False
                path.write_text(json.dumps(data))
                actual, _ = launcher.config("paperless", self.etc, self.var)
                self.assertTrue(actual[mode]["backup"])
                for name in ("PL_APP_IMAGE_DIGEST", "PL_COORDINATION_TIMEOUT", "PL_APP_READY_DEADLINE"):
                    old = data["env"].pop(name)
                    path.write_text(json.dumps(data))
                    with self.assertRaises(ValueError):
                        launcher.config("paperless", self.etc, self.var)
                    data["env"][name] = old

    def test_exact_status_nonzero_publication_registration_failure_and_maintenance(self):
        self.configure()
        state = self.var / "backup-status/restic.json"
        for mode, status, registered in (("absent", 0, False), ("partial", 74, False),
                                          ("conflict", 0, False), ("failed", 74, True)):
            (self.source / "mode").write_text(mode)
            for point in self.records.iterdir():
                shutil.rmtree(point)
            result = self.run_job()
            self.assertEqual(result.returncode, status, result.stderr)
            data = json.loads(state.read_text())
            self.assertEqual(data["attempts"]["backup"]["exit_code"], status)
            self.assertEqual(data["recovery"] is not None, registered)
            if mode == "absent":
                self.assertIn(b"registration_failed", result.stderr)
            if registered:
                self.assertEqual(data["recovery"]["attempt_id"], data["attempts"]["backup"]["id"])
        previous = data["recovery"]
        (self.source / "mode").write_text("absent")
        self.assertEqual(self.run_job().returncode, 0)
        self.assertEqual(json.loads(state.read_text())["recovery"], previous)
        self.assertTrue((self.records / previous["id"] / ".complete").is_dir())
        (self.source / "mode").write_text("valid")
        for job, op in (("restic-structural", "structural"), ("restic-full-data", "full_data"),
                        ("restic-retention", "retention")):
            self.assertEqual(self.run_job(job).returncode, 0)
            data = json.loads(state.read_text())
            self.assertEqual(data["maintenance"][op]["result"], "success")
        self.assertEqual(data["maintenance"]["retention"]["counts"], [1, 0, 1, 0])
        (self.source / "mode").write_text("empty")
        self.assertIn(b"maintenance_unverified", self.run_job("restic-structural").stderr)
        self.assertEqual(json.loads(state.read_text())["maintenance"]["structural"],
                         data["maintenance"]["structural"])

    def test_installed_collector_keeps_legacy_file(self):
        self.configure()
        output = self.root / "textfiles"
        output.mkdir()
        legacy = output / "backup_status.prom"
        legacy.write_text("legacy_fixture 1\n")
        inode = legacy.stat().st_ino
        command = self.command()
        command[10:12] = ["collect"]
        result = subprocess.run([*command, "--output", str(output)], capture_output=True, timeout=12)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(legacy.read_text(), "legacy_fixture 1\n")
        self.assertEqual(legacy.stat().st_ino, inode)
        self.assertIn("homelab_backup_v2_collector_healthy 1",
                      (output / "homelab_backup_v2.prom").read_text())

    def test_cancellation_holds_release_and_invocation_locks(self):
        self.configure()
        (self.source / "mode").write_text("wait")
        child = subprocess.Popen(self.command(), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            self.wait_file(self.source / "ready")
            with self.assertRaises(BlockingIOError):
                with release.lock(self.locks, "deployment.lock", exclusive=True):
                    pass
            child.terminate()
            self.wait_file(self.source / "stopping")
            self.assertEqual(self.run_job().returncode, 73)
            _, err = child.communicate(timeout=12)
            self.assertEqual(child.returncode, 143, err)
            data = json.loads((self.var / "backup-status/restic.json").read_text())
            self.assertEqual(data["attempts"]["backup"]["outcome"], "interrupted")
        finally:
            if child.poll() is None:
                child.terminate()
                child.communicate(timeout=12)

    def test_adopted_descendant_blocks_lock_release_after_child_exit(self):
        self.configure()
        (self.source / "mode").write_text("orphan")
        ready = self.source / "descendant-ready"
        release_descendant = self.source / "release-descendant"
        stderr_path = self.root / "launcher.stderr"
        diagnostic = b"backup_launcher job=restic event=waiting_for_descendants\n"
        with stderr_path.open("wb") as stderr:
            child = subprocess.Popen(self.command(), stdout=subprocess.PIPE, stderr=stderr)
        try:
            # The diagnostic proves the launcher observed a live descendant after reaping its direct child.
            for _ in range(100):
                err = stderr_path.read_bytes()
                if ready.exists() and diagnostic in err:
                    break
                time.sleep(0.02)
            else:
                self.fail(f"fixture did not reach descendant supervision boundary: {err!r}")
            self.assertEqual(self.run_job().returncode, 73)
            release_descendant.touch()
            child.communicate(timeout=12)
            err = stderr_path.read_bytes()
            self.assertEqual(child.returncode, 0, err)
            self.assertIn(b"waiting_for_descendants", err)
            with release.lock(self.locks, "restic.invocation.lock", exclusive=True):
                pass
        finally:
            release_descendant.touch()
            if child.poll() is None:
                child.communicate(timeout=12)

    def test_interrupted_finalization_is_resumed_without_another_backup(self):
        self.configure()
        (self.source / "mode").write_text("hold")
        child = subprocess.Popen(self.command(), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            self.wait_file(self.source / "ready")
            status_dir = self.var / "backup-status"
            with release.lock(status_dir, ".writer.lock", exclusive=True):
                (self.source / "proceed").touch()
                state_path = self.var / "backup-scheduler/restic.json"
                for _ in range(80):
                    pending = json.loads(state_path.read_text())["pending"]
                    if pending and pending["finish"]:
                        break
                    time.sleep(0.01)
                self.assertTrue(pending["finish"])
                child.kill()
                child.communicate(timeout=12)
                self.assertEqual(child.returncode, -signal.SIGKILL)
            for _ in range(20):
                result = self.run_job()
                if result.returncode != 73:
                    break
                time.sleep(0.05)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((self.source / "calls").read_text().splitlines(), ["hold"])
            data = json.loads((status_dir / "restic.json").read_text())
            self.assertEqual(data["attempts"]["backup"]["outcome"], "success")
            self.assertIsNone(json.loads(state_path.read_text())["pending"])
        finally:
            if child.poll() is None:
                child.terminate()
                child.communicate(timeout=12)


if __name__ == "__main__":
    os.umask(0o077)
    unittest.main(verbosity=2)
