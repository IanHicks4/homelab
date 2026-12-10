#!/usr/bin/python3
"""Run one allowlisted backup, maintenance or collector invocation."""

import argparse
import ctypes
import hashlib
import json
import os
import re
import signal
import stat
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from release import ENV, PATH, active, atomic_json, config_path, lock, read_json, require, trusted
from schedule import new_state, retry_after, select, window

JOBS = {
    "vaultwarden": ("vaultwarden", "backup", "backup-vault.sh", ()),
    "immich": ("immich", "backup", "backup-immich.sh", ()),
    "paperless": ("paperless", "backup", "backup-paperless.sh", ()),
    "restic": ("restic", "backup", "backup-restic.sh", ()),
    "restic-structural": ("restic", "structural", "maintain-restic.sh", ("check",)),
    "restic-full-data": ("restic", "full_data", "maintain-restic.sh", ("check-data",)),
    "restic-retention": ("restic", "retention", "maintain-restic.sh", ("retention",)),
}

# Tokens are grouped by type. The actual backup scripts still own their runtime
# filesystem, container, repository authentication and capacity checks.
VARS = {
    "vaultwarden": ("VW", {
        "path": "DATA_DIR COMPOSE_FILE ENV_FILE SOURCE_MOUNT LOCAL_STAGE_ROOT DEST_MOUNT DEST_ROOT DOCKER_SOCKET",
        "name": "CONTAINER", "fstype": "SOURCE_FSTYPE", "device": "SOURCE_DEVICE", "share": "DEST_SOURCE"}),
    "immich": ("IM", {
        "path": "MEDIA_MOUNT UPLOAD_ROOT COMPOSE_FILE CONFIG_FILE CONFIG_TARGET ENV_FILE DB_DATA_ROOT DOCKER_SOCKET "
                "STAGE_ROOT LOCK_FILE CIFS_MOUNT REPOSITORY REPO_CREDENTIAL_FILE RECORD_ROOT",
        "name": "APP_CONTAINER DB_CONTAINER ML_CONTAINER REDIS_CONTAINER DB_HOSTNAME DB_NAME DB_USER",
        "size": "LOCAL_DUMP_BUDGET REMOTE_WRITE_BUDGET REMOTE_RESERVE", "seconds": "BACKUP_TIMEOUT",
        "fstype": "MEDIA_FSTYPE", "device": "MEDIA_SOURCE", "share": "CIFS_SOURCE",
        "repo": "REPOSITORY_ID", "yes": "PERSISTENCE_REVIEWED", "optional_name": "REVIEWED_DATA_VOLUME"}),
    "paperless": ("PL", {
        "path": "DOCKER_SOCKET SOURCE_MOUNT STORAGE_ROOT COMPOSE_FILE ENV_FILE STAGE_ROOT LOCK_FILE CIFS_MOUNT RECORD_ROOT",
        "name": "APP_CONTAINER DB_CONTAINER BROKER_CONTAINER COMPOSE_PROJECT DB_NAME DB_USER",
        "size": "CAPTURE_BUDGET DB_BUDGET DEST_RESERVE", "seconds": "OP_TIMEOUT STOP_TIMEOUT",
        "short": "BROKER_READY_DEADLINE DB_READY_DEADLINE READINESS_INTERVAL READINESS_PROBE_TIMEOUT "
                 "COORDINATION_TIMEOUT APP_READY_DEADLINE",
        "image_digest": "APP_IMAGE_DIGEST",
        "fstype": "SOURCE_FSTYPE", "device": "SOURCE_DEVICE", "share": "CIFS_SOURCE"}),
    "restic": ("LR", {
        "path": "REPOSITORY REPOSITORY_MOUNT CREDENTIAL_FILE LOCK_FILE STAGE_ROOT SOURCE SOURCE_MOUNT STATUS_ROOT",
        "device": "REPOSITORY_DEVICE SOURCE_DEVICE", "repo": "REPOSITORY_ID", "name": "SNAPSHOT_HOST",
        "size": "MIN_FREE_BYTES", "seconds": "BACKUP_SECONDS MAINTENANCE_SECONDS PROBE_SECONDS"}),
}
ID = r"[0-9]{8}T[0-9]{6}Z-[A-Za-z0-9]{10}"
UTC = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z"
TOKEN = r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}"
FINALIZATION_GRACE = 120
START_ALLOWANCE = 60
OUTER_START_SECONDS = 25 * 3600
OUTER_STOP_SECONDS = 900
MIN_RECOVERY = {"vaultwarden": 180, "immich": 120, "paperless": 600, "restic": 120}
PR_SET_CHILD_SUBREAPER = 36


def bounded(value, lower, upper):
    require(type(value) is int and lower <= value <= upper)
    return value


def exact(value, names):
    require(type(value) is dict and value.keys() == set(names.split()))


def parse_env(service, values):
    prefix, groups = VARS[service]
    types = {f"{prefix}_{name}": kind for kind, names in groups.items() for name in names.split()}
    if service == "paperless" and isinstance(values, dict) and "PL_STOPPED_BROKER_RDB_CONFIRMED" in values:
        # Existing protected configurations may still carry this flag.
        types["PL_STOPPED_BROKER_RDB_CONFIRMED"] = "boolean"
    require(type(values) is dict and values.keys() == types.keys())
    patterns = {
        "name": r"[A-Za-z0-9][A-Za-z0-9_.-]*", "optional_name": r"[A-Za-z0-9_.-]*",
        "device": r"/dev/[A-Za-z0-9_./:\[\]\\-]+", "share": r"//[^/\s]+/[^\s]+",
        "repo": r"[a-f0-9]{64}", "fstype": r"ext4|xfs|btrfs|zfs", "yes": r"yes",
        "boolean": r"yes|no",
        "image_digest": r"ghcr\.io/paperless-ngx/paperless-ngx@sha256:[a-f0-9]{64}",
    }
    for name, kind in types.items():
        value = values[name]
        if kind == "path":
            config_path(value)
        elif kind in ("size", "seconds", "short"):
            bounded(value, 1024 if kind == "size" else 1,
                    {"size": 10**15 - 1, "seconds": 86400, "short": 300}[kind])
        else:
            require(isinstance(value, str) and len(value) <= 512 and re.fullmatch(patterns[kind], value))
    if service == "paperless":
        bounded(values["PL_STOP_TIMEOUT"], 1, 300)
        require(sum(values[n] for n in ("PL_BROKER_READY_DEADLINE", "PL_DB_READY_DEADLINE",
                                        "PL_READINESS_PROBE_TIMEOUT")) <= 600)
    if service == "restic":
        bounded(values["LR_PROBE_SECONDS"], 1, 120)
    return {key: str(value) for key, value in values.items()}


def config(service, etc, var):
    filename = etc / "backups" / (service + ".json")
    data = read_json(filename, 0o600)
    info = filename.stat()
    exact(data, "version scheduled manual deadlines recovery_seconds env")
    bounded(data["version"], 1, 1)
    expected = ("backup structural full_data retention" if service == "restic" else "backup")
    for kind in ("scheduled", "manual", "deadlines", "recovery_seconds"):
        exact(data[kind], expected)
    for op in expected.split():
        require(type(data["manual"][op]) is bool and type(data["scheduled"][op]) is bool)
        normal = bounded(data["deadlines"][op], 60, 86400)
        recovery = bounded(data["recovery_seconds"][op], MIN_RECOVERY[service], 720)
        require(normal + recovery + FINALIZATION_GRACE + START_ALLOWANCE < OUTER_START_SECONDS
                and recovery + FINALIZATION_GRACE < OUTER_STOP_SECONDS)
    if not (any(data["scheduled"].values()) or any(data["manual"].values())):
        return data, f"{info.st_ino}:{info.st_ctime_ns}"
    env = parse_env(service, data["env"])
    stage_key = {"vaultwarden": "VW_LOCAL_STAGE_ROOT", "immich": "IM_STAGE_ROOT",
                 "paperless": "PL_STAGE_ROOT", "restic": "LR_STAGE_ROOT"}[service]
    stage = Path(env[stage_key])
    require(stage.is_relative_to(var / "backup-staging") and stage != var / "backup-staging")
    if service in ("immich", "paperless"):
        key = "IM_LOCK_FILE" if service == "immich" else "PL_LOCK_FILE"
        require(Path(env[key]).parent == stage and env[key].endswith(".lock"))
    if service == "restic":
        require(Path(env["LR_LOCK_FILE"]).parent == var / "locks")
    if service in ("immich", "restic"):
        name = "IM_REPO_CREDENTIAL_FILE" if service == "immich" else "LR_CREDENTIAL_FILE"
        require(Path(env[name]).is_relative_to(etc / "credentials") and Path(env[name]) != etc / "credentials")
    if service == "immich":
        require(int(env["IM_BACKUP_TIMEOUT"]) < data["deadlines"]["backup"])
    if service == "restic":
        require(int(env["LR_BACKUP_SECONDS"]) < data["deadlines"]["backup"])
        require(all(int(env["LR_MAINTENANCE_SECONDS"]) < data["deadlines"][op] for op in
                    ("structural", "full_data", "retention")))
    if service == "paperless":
        require(int(env["PL_OP_TIMEOUT"]) + int(env["PL_COORDINATION_TIMEOUT"]) < data["deadlines"]["backup"])
        require(sum(int(env[k]) for k in ("PL_BROKER_READY_DEADLINE", "PL_DB_READY_DEADLINE",
                                         "PL_APP_READY_DEADLINE", "PL_STOP_TIMEOUT"))
                + int(env["PL_APP_READY_DEADLINE"]) + 120
                <= data["recovery_seconds"]["backup"])
    data["env"] = env
    return data, f"{info.st_ino}:{info.st_ctime_ns}"


def verify_monitoring(service, env, monitor):
    entry = monitor["workloads"][service]
    require(entry["enabled"] is True)
    spec = entry["destination"]
    if service == "restic":
        expected = {"mount": env["LR_REPOSITORY_MOUNT"], "source": env["LR_REPOSITORY_DEVICE"],
                    "fstype": "ext4", "root": env["LR_STATUS_ROOT"], "repository_id": env["LR_REPOSITORY_ID"]}
    else:
        names = {"vaultwarden": ("VW_DEST_MOUNT", "VW_DEST_SOURCE", "VW_DEST_ROOT"),
                 "immich": ("IM_CIFS_MOUNT", "IM_CIFS_SOURCE", "IM_RECORD_ROOT"),
                 "paperless": ("PL_CIFS_MOUNT", "PL_CIFS_SOURCE", "PL_RECORD_ROOT")}[service]
        expected = dict(zip(("mount", "source", "root"), (env[name] for name in names)), fstype="cifs")
        if service == "immich":
            expected["repository_id"] = env["IM_REPOSITORY_ID"]
    expected["source"] = re.sub(r"\\x([a-fA-F0-9]{2})", lambda m: chr(int(m[1], 16)), expected["source"])
    if service == "restic":
        # The publication root can be on a different ext4 mount from the repository.
        # An alternate layout needs a separate reviewed configuration contract.
        require(Path(expected["root"]).is_relative_to(Path(expected["mount"])))
    require(spec == expected)


def log(job, event):
    print(f"backup_launcher job={job} event={event}", file=sys.stderr, flush=True)


class Events:
    def __init__(self, service, operation):
        self.service, self.operation = service, operation
        self.validated = []
        self.publications = []
        self.bad_publication = False
        self.recovery_failed = False
        self.dependency_failed = False
        self.retryable = False
        self.partial = False
        self.checks = 0
        self.counts = {}

    def line(self, text, observed):
        service = self.service
        if service == "paperless" and re.fullmatch(
            r"job=paperless event=(?:coordination_started|producers_fenced|worker_busy|worker_drained|worker_stopped|"
            r"capture_started|capture_ended|application_ready|unsupported_topology|coordination_failed)"
            r" monotonic_cs=[0-9]{1,16}", text
        ):
            print(text, file=sys.stderr, flush=True)
        validated = re.fullmatch(fr"job={service} outcome=validated recovery_id=({ID}) retryable=no", text)
        published = re.fullmatch(fr"job={service} event=published recovery_id=({ID}) published_at_utc=({UTC})", text)
        if validated and len(self.validated) < 2:
            self.validated.append((validated[1], observed))
        elif published and len(self.publications) < 2:
            self.publications.append((published[1], published[2]))
        elif text.startswith(f"job={service} ") and ("outcome=validated" in text or "event=published" in text):
            self.bad_publication = True
        if re.fullmatch(fr"job={service} outcome=destination_unavailable recovery_id=(?:-|{ID}) retryable=yes", text):
            self.retryable = True
        if re.fullmatch(fr"job=(vaultwarden|paperless-(?:app|db|broker)) outcome=service_recovery_failed "
                        fr"recovery_id=(?:-|{ID}) retryable=no", text):
            self.recovery_failed |= text.startswith("job=" + service)
            self.dependency_failed |= service == "paperless" and text.startswith(("job=paperless-db ", "job=paperless-broker "))
        self.partial |= text == "job=restic operation=backup phase=backup restic_status=3"
        if text == {"structural": "job=restic operation=check event=completed",
                     "full_data": "job=restic operation=check-data event=completed"}.get(self.operation):
            self.checks += 1
        if self.operation == "retention":
            match = re.fullmatch(r"job=restic operation=retention event=completed dry_run=yes weekly=4 monthly=6 "
                                 r"daily=(7|14) retained=([0-9]{1,10}) removal_candidates=([0-9]{1,10})", text)
            if match:
                self.counts[match[1]] = None if match[1] in self.counts else (int(match[2]), int(match[3]))

    def publication(self):
        if self.bad_publication or self.partial or len(self.validated) != 1:
            return None
        recovery_id, observed = self.validated[0]
        if self.service == "restic" and not self.publications:
            return recovery_id, observed
        if self.service != "restic" and len(self.publications) == 1 and self.publications[0][0] == recovery_id:
            return self.publications[0]
        return None

    def maintenance(self):
        if self.operation == "retention" and self.counts.keys() == {"7", "14"} and all(self.counts.values()):
            counts = self.counts["7"] + self.counts["14"]
            if max(counts) <= 2**31 - 1 and sum(counts[:2]) == sum(counts[2:]) and counts[0] <= counts[2]:
                return True, counts
        return self.operation in ("structural", "full_data") and self.checks == 1, ()


def attempt_outcome(code, events, termination=None):
    if termination:
        return "interrupted"
    if code == 0:
        return "success"
    if code in (129, 130, 137, 143):
        return "interrupted"
    if code == 73 and not events.recovery_failed:
        return "lock_contended"
    if code == 75 and events.retryable and not (events.recovery_failed or events.validated
                                                 or events.publications or events.bad_publication):
        return "destination_unavailable"
    return "failed"


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Stop:
    requested = False

    def handle(self, *_):
        self.requested = True


def drain(stream, events):
    with stream:
        for line in iter(lambda: stream.readline(4096), b""):
            if len(line) == 4096 and not line.endswith(b"\n"):
                if b"validated" in line or b"published" in line:
                    events.bad_publication = True
                while line and not line.endswith(b"\n"):
                    line = stream.readline(4096)
                continue
            if line.endswith(b"\n") and line.isascii():
                events.line(line[:-1].decode("ascii"), utc_now())


def process_identity(pid):
    # The parenthesized comm field can contain spaces or parentheses.
    fields = Path(f"/proc/{pid}/stat").read_text(errors="replace").rsplit(")", 1)[1].split()
    return int(fields[1]), fields[19]  # parent PID and start time


def still_owned(pid, started):
    parent, identity = process_identity(pid)
    if identity != started:
        return False
    seen = {pid}
    while parent > 1 and parent not in seen:
        if parent == os.getpid():
            return True
        seen.add(parent)
        parent, _ = process_identity(parent)
    return False


def kill_descendants():
    # Adopted children can have their own sessions and process groups. Snapshot
    # the ancestry, then pin each signal target with a pidfd and recheck identity.
    children = {}
    for entry in Path("/proc").iterdir():
        if entry.name.isdecimal():
            pid = int(entry.name)
            try:
                parent, started = process_identity(pid)
            except (OSError, IndexError, ValueError):
                continue
            children.setdefault(parent, []).append((pid, started))
    pending = list(children.get(os.getpid(), ()))
    seen = {os.getpid()}
    while pending:
        pid, started = pending.pop()
        if pid in seen:
            continue
        seen.add(pid)
        pending.extend(children.get(pid, ()))
        try:
            fd = os.pidfd_open(pid)
            try:
                if still_owned(pid, started):
                    signal.pidfd_send_signal(fd, signal.SIGKILL)
            finally:
                os.close(fd)
        except (OSError, IndexError, ValueError):
            # Children can exit or reparent during the scan. The caller checks
            # for unreaped children and repeats rather than assuming success.
            continue


def run_child(command, env, locks, seconds, recovery_seconds, stop, events, job, notice):
    require(ctypes.CDLL(None, use_errno=True).prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0) == 0)
    with subprocess.Popen(command, env={**ENV, **env}, stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                          pass_fds=locks, start_new_session=True) as child:
        reader = threading.Thread(target=drain, args=(child.stderr, events))
        reader.start()
        deadline = time.monotonic() + seconds
        force_at = None
        termination = None
        waiting = False
        while True:
            if child.poll() is not None:
                # Only reap adopted children after Popen has collected its own
                # child so its actual exit status is never lost.
                try:
                    pid, _ = os.waitpid(-1, os.WNOHANG)
                except ChildProcessError:
                    break
                if pid:
                    continue
                if not waiting:
                    log(job, "waiting_for_descendants")
                    waiting = True
            now = time.monotonic()
            if termination is None and (stop.requested or now >= deadline):
                termination = "cancelled"
                force_at = now + recovery_seconds
                if child.returncode is None:
                    child.terminate()
                notice(termination)
            if force_at is not None and now >= force_at:
                if termination != "forced":
                    termination = "forced"
                    notice(termination)
                kill_descendants()
            # A kernel-blocked child can retain locks even after KILL. Stay
            # accountable until it exits or the systemd cgroup fence takes over.
            time.sleep(0.1)
        reader.join()
        code = child.returncode if child.returncode >= 0 else 128 - child.returncode
        return code, termination


def status_call(base, args, locks):
    for attempt in range(3):
        try:
            result = subprocess.run([*base, *args], env=ENV, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    timeout=16, pass_fds=locks)
        except subprocess.TimeoutExpired:
            return 74, ""
        if result.returncode != 73:
            return result.returncode, result.stdout.decode("ascii", errors="replace").strip()
        if attempt < 2:
            time.sleep(0.2)
    return 73, ""


def state_attempt(folder, service, operation):
    name = folder / (service + ".json")
    if not os.path.lexists(name):
        return None
    return read_json(name, 0o600)["attempts"].get(operation)


def finish_attempt(base, pending, locks, folder, service, operation, job):
    attempt = state_attempt(folder, service, operation)
    if attempt is None or attempt["id"] != pending["token"]:
        log(job, "attempt_superseded")
        return True
    if attempt["finish"] is not None:
        return True
    if pending["finish"] is None:
        if int(time.time()) < pending["deadline"]:
            return False
        log(job, "attempt_abandoned")
        pending["abandoned"] = True
        if operation == "backup" and service in ("vaultwarden", "paperless"):
            observed = pending["cancellation_at"] or attempt["start"]
            at = datetime.fromtimestamp(observed, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            rc, _ = status_call(base, ["assess-service", service, "--result", "unresolved",
                                      "--observed-at", at], locks)
            if rc != 0:
                log(job, "service_assessment_pending")
        return True
    args = ["finish", service, "--operation", operation, "--attempt", pending["token"], *pending["finish"]]
    publication = pending["publication"]
    if publication:
        rc, _ = status_call(base, [*args, "--recovery-id", publication[0], "--published-at", publication[1]], locks)
        if rc == 0:
            return True
        log(job, "registration_failed")
    rc, _ = status_call(base, args, locks)
    if rc == 0:
        return True
    if int(time.time()) >= pending["deadline"]:
        log(job, "finalization_abandoned")
        pending["abandoned"] = True
        return True
    log(job, "finalization_pending")
    return False


def read_scheduler(path):
    state = read_json(path, 0o600) if os.path.lexists(path) else new_state()
    state.setdefault("last_abandoned", None)
    exact(state, "version window selected_at retries due generation pending last_abandoned")
    bounded(state["version"], 1, 1)
    for field in ("window", "selected_at"):
        bounded(state[field], 0, 2**63 - 1)
    bounded(state["retries"], 0, 2)
    if state["due"] is not None:
        bounded(state["due"], state["selected_at"], 2**63 - 1)
    require(isinstance(state["generation"], str) and re.fullmatch(r"(?:[a-f0-9]{64})?", state["generation"]))
    pending = state["pending"]
    if pending is not None:
        pending.setdefault("termination", None)
        pending.setdefault("cancellation_at", None)
        exact(pending, "token deadline finish publication generation termination cancellation_at")
        require(pending["termination"] in (None, "cancelled", "forced"))
        if pending["cancellation_at"] is not None:
            bounded(pending["cancellation_at"], 1, 2**63 - 1)
        require(re.fullmatch(TOKEN, pending["token"]) and re.fullmatch(r"[a-f0-9]{64}", pending["generation"]))
        bounded(pending["deadline"], 1, 2**63 - 1)
        if pending["publication"] is not None:
            require(type(pending["publication"]) is list and len(pending["publication"]) == 2
                    and re.fullmatch(ID, pending["publication"][0]) and re.fullmatch(UTC, pending["publication"][1]))
        if pending["finish"] is not None:
            # Persisted finalizations can only supply these writer options.
            patterns = {
                "--outcome": r"success|failed|destination_unavailable|lock_contended|interrupted",
                "--exit-code": r"[0-9]{1,3}", "--destination": r"verified|unavailable",
                "--service-recovery": r"failed|unresolved", "--maintenance-unverified": None,
                "--termination": r"cancelled|forced",
                "--counts": r"[0-9]{1,10}",
            }
            finish = pending["finish"]
            require(type(finish) is list and len(finish) <= 14 and all(isinstance(arg, str) for arg in finish))
            seen, index = set(), 0
            while index < len(finish):
                flag = finish[index]
                require(flag in patterns and flag not in seen)
                seen.add(flag)
                count = 4 if flag == "--counts" else 0 if patterns[flag] is None else 1
                values = finish[index + 1:index + 1 + count]
                require(len(values) == count and all(re.fullmatch(patterns[flag], value) for value in values))
                index += count + 1
            require({"--outcome", "--exit-code"} <= seen)
    return state


def clear_pending(state, pending):
    if pending.get("abandoned"):
        state["last_abandoned"] = {field: pending[field] for field in ("token", "termination", "finish")}
    state["pending"] = None


def dispatch(args, etc, var, release, promotion, deployment_fd, stop):
    status_file = etc / "monitoring" / "backup-status.json"
    status_folder = trusted(var / "backup-status", 0o700)
    status_cmd = ["/usr/bin/python3", "-B", str(release / "scripts/monitoring/backup-status.py"),
                  "--config", str(trusted(status_file, 0o600, directory=False)), "--state-dir", str(status_folder)]
    if args.mode == "collect":
        return subprocess.call([*status_cmd, "collect", "--output-dir", str(config_path(args.output))],
                               env=ENV, pass_fds=(deployment_fd,))
    job = args.job
    service, operation, script, flags = JOBS[job]
    locks_folder = var / "locks"
    state_file = trusted(var / "backup-scheduler", 0o700) / (job + ".json")
    # A single scheduler lock covers every Restic operation; Restic's existing
    # repository lock remains the authority for operations outside the launcher.
    with lock(locks_folder, service + ".invocation.lock", exclusive=True) as inv_fd:
        locks = deployment_fd, inv_fd
        data, revision = config(service, etc, var)
        env = data["env"]
        state = read_scheduler(state_file)
        generation = hashlib.sha256(f"{release.name}:{promotion}:{revision}".encode()).hexdigest()
        if state["pending"]:
            pending = state["pending"]
            if pending["generation"] != generation or not (data["manual"][operation] or data["scheduled"][operation]):
                pending["publication"] = None
            if not finish_attempt(status_cmd, pending, locks, status_folder, service, operation, job):
                return 73
            clear_pending(state, pending)
            atomic_json(state_file, state)
            # Recovered finalization never implicitly launches a new backup.
            return 0
        now = int(time.time())
        before = state.copy()
        if args.mode == "tick":
            mode = select(job, state, now, generation, data["scheduled"][operation])
        else:
            require(data["manual"][operation])
            mode = "manual"
            if job == "paperless":
                require(args.writers_paused)
                env["PL_WRITERS_PAUSED"] = "yes"
        if job == "paperless" and mode in ("regular", "retry"):
            env["PL_EXECUTION"] = "scheduled"
        if state != before:
            atomic_json(state_file, state)
        if mode is None or stop.requested:
            return 0
        verify_monitoring(service, env, read_json(status_file, 0o600))
        timeout = data["deadlines"][operation]
        recovery_seconds = data["recovery_seconds"][operation]
        rc, token = status_call(status_cmd, ["start", service, "--operation", operation,
                                            "--timeout-seconds", str(timeout + recovery_seconds + FINALIZATION_GRACE)], locks)
        if rc != 0 or not re.fullmatch(TOKEN, token):
            log(job, "attempt_start_failed")
            return rc or 74
        current_attempt = state_attempt(status_folder, service, operation)
        require(current_attempt is not None and current_attempt["id"] == token
                and current_attempt["finish"] is None)
        pending = {"token": token, "deadline": current_attempt["deadline"], "finish": None,
                   "publication": None, "generation": generation, "termination": None, "cancellation_at": None}
        state["pending"] = pending
        atomic_json(state_file, state)
        log(job, mode)
        events = Events(service, operation)
        allowed = not stop.requested
        if mode == "retry":
            # Attempt creation can wait on the status lock. Recheck that the
            # window and protected configuration still authorize this retry.
            try:
                current, current_revision = config(service, etc, var)
                allowed &= (current_revision == revision and current["scheduled"][operation]
                            and window(job, int(time.time()))[0] == state["window"])
            except (ValueError, OSError):
                allowed = False
        def notice(termination):
            pending["termination"] = termination
            pending["cancellation_at"] = int(time.time())
            try:
                atomic_json(state_file, state)
            except OSError:
                log(job, "cancellation_state_write_failed")
            log(job, "forced_termination" if termination == "forced" else "cancellation_started")

        code, termination = run_child(["/bin/bash", str(release / "scripts/backups" / script), *flags],
                                      env, locks, timeout, recovery_seconds, stop, events, job, notice
                                      ) if allowed else (143, "cancelled")
        outcome = attempt_outcome(code, events, termination)
        finish = ["--outcome", outcome, "--exit-code", str(code)]
        if termination:
            finish += ["--termination", termination]
        if outcome == "destination_unavailable":
            finish += ["--destination", "unavailable"]
        if events.recovery_failed and (code != 0 or termination):
            finish += ["--service-recovery", "failed"]
            log(job, "dependency_recovery_failed" if events.dependency_failed else "service_recovery_failed")
        elif termination == "forced" and operation == "backup" and service in ("vaultwarden", "paperless"):
            finish += ["--service-recovery", "unresolved"]
            log(job, "service_recovery_unresolved")
        if code == 64:
            log(job, "invalid_configuration")
        if operation == "backup" and outcome in ("success", "failed") and code != 3:
            pending["publication"] = events.publication()
            if pending["publication"]:
                finish += ["--destination", "verified"]
            elif code == 0 or events.validated or events.bad_publication:
                log(job, "publication_unverified")
        if operation != "backup" and code == 0 and not termination:
            confirmed, counts = events.maintenance()
            if not confirmed:
                finish += ["--maintenance-unverified"]
                log(job, "maintenance_unverified")
            else:
                finish += ["--destination", "verified"]
                if counts:
                    finish += ["--counts", *map(str, counts)]
        pending["finish"] = finish
        if outcome == "destination_unavailable" and mode != "manual" and not stop.requested:
            retry_after(job, state, int(time.time()))
        atomic_json(state_file, state)
        if finish_attempt(status_cmd, pending, locks, status_folder, service, operation, job):
            clear_pending(state, pending)
            atomic_json(state_file, state)
        log(job, outcome)
        return code


def main():
    class Parser(argparse.ArgumentParser):
        def error(self, message):
            self.exit(64, "backup_launcher event=invalid_arguments\n")
    parser = Parser(description=__doc__)
    parser.add_argument("mode", choices=("tick", "manual", "collect"))
    parser.add_argument("job", choices=JOBS, nargs="?")
    parser.add_argument("--writers-paused", action="store_true")
    parser.add_argument("--root", default="/opt/homelab")
    parser.add_argument("--etc", default="/etc/homelab")
    parser.add_argument("--var", default="/var/lib/homelab")
    parser.add_argument("--output", default="/var/lib/node_exporter/textfile_collector")
    args = parser.parse_args()
    require((args.job is None) == (args.mode == "collect"))
    require(not args.writers_paused or args.mode == "manual" and args.job == "paperless")
    for directory in PATH.split(":"):
        for part in (Path(directory).resolve(strict=True), *Path(directory).resolve(strict=True).parents):
            info = part.stat()
            require(stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022)
    root, etc, var = (trusted(value) for value in (args.root, args.etc, args.var))
    stop = Stop()
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, stop.handle)
    with lock(var / "locks", "deployment.lock", exclusive=False) as deployment_fd:
        release, promotion = active(root)
        require(Path(__file__).resolve() == release / "scripts/deployment/backup-launcher.py")
        return dispatch(args, etc, var, release, promotion, deployment_fd, stop)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        sys.exit(main())
    except BlockingIOError:
        sys.exit(73)
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError, RecursionError):
        print("backup_launcher event=invalid_input_or_runtime_failure", file=sys.stderr)
        sys.exit(74)
