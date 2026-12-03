#!/usr/bin/env python3
"""Version 1 status writer and node-exporter textfile collector."""

import argparse
import fcntl
import json
import os
import stat
import subprocess
import sys
import time
import uuid
from contextlib import ExitStack, contextmanager, suppress

sys.dont_write_bytecode = True

from backup_evidence import (
    ARTIFACTS, CLASSIFICATIONS, DIR_FLAGS, FILE_FLAGS, HEX, RECOVERY_ID, UUID,
    destination, epoch, file_info, integer, keys, matches, mount_id, mounts,
    opened, parse_json, path, read_small, require, timestamp,
)

OPERATIONS = ("backup", "structural", "full_data", "retention")
OUTCOMES = ("unknown", "running", "success", "failed", "destination_unavailable",
            "lock_contended", "interrupted", "abandoned")
DESTINATIONS = ("unknown", "verified", "unavailable", "wrong_mount")
PRESENCE = ("unknown", "present", "missing", "invalid")
RECOVERY_SERVICES = ("vaultwarden", "paperless")
METRIC_FILE = "homelab_backup_v2.prom"
LOCAL_FILESYSTEMS = ("ext4", "xfs", "btrfs", "tmpfs")
MAX_RUNTIME = 7 * 86400
METRIC_HELP = {
    "enabled": "Workload enabled for candidate monitoring.",
    "status_valid": "Local status can be read and validated. An absent file is unknown evidence.",
    "recovery_known": "A validated recovery point is registered in local status.",
    "capture_timestamp_seconds": "Conservative Unix timestamp of the registered capture, or -1.",
    "publication_timestamp_seconds": "Observed Unix publication timestamp of the registered capture, or -1.",
    "recovery_presence_state": "Lightweight presence state for the registered recovery point.",
    "destination_state": "Current destination verification state.",
    "service_recovery_failed": "Latest assessed required service recovery failure, or -1.",
    "attempt_timestamp_seconds": "Unix start timestamp of the latest attempt, or -1.",
    "attempt_finish_timestamp_seconds": "Unix finish timestamp of the latest attempt, or -1.",
    "attempt_exit_code": "Exit code of the latest finished attempt, or -1.",
    "attempt_duration_seconds": "Elapsed seconds of the latest finished attempt, or -1.",
    "attempt_state": "State of the latest execution attempt.",
    "attempt_destination_state": "Destination verification state observed by the latest attempt.",
    "check_result": "Latest explicitly observed check or restore result.",
    "check_timestamp_seconds": "Unix timestamp of the latest check or restore result, or -1.",
    "check_last_success_timestamp_seconds": "Unix timestamp of the last successful check or restore, or -1.",
    "retention_retained": "Retained snapshots in the last trusted dry run, or -1.",
    "retention_removal_candidates": "Removal candidates in the last trusted dry run, or -1.",
    "collector_healthy": "Collector completed with valid local status input for all enabled workloads.",
    "collector_timestamp_seconds": "Unix timestamp at which the collector prepared this output.",
}


class StaleUpdate(Exception):
    """The writer must preserve a newer or still-running attempt."""


def now_seconds():
    return int(time.time())


@contextmanager
def trusted_dir(directory, private=False):
    """Reject symlinks and paths replaceable by an unprivileged account."""
    def check(fd, leaf):
        info = os.fstat(fd)
        mode = stat.S_IMODE(info.st_mode)
        require(info.st_uid in (0, os.geteuid()))
        if mode & 0o022:
            require(not leaf and info.st_uid == 0 and mode & stat.S_ISVTX)
        if leaf:
            require(info.st_uid == os.geteuid() and (not private or mode == 0o700))
            require(mounts()[mount_id(fd)][1] in LOCAL_FILESYSTEMS)

    parts = path(directory).parts[1:]
    with ExitStack() as stack:
        fd = stack.enter_context(opened("/", DIR_FLAGS))
        for part in parts:
            check(fd, False)
            fd = stack.enter_context(opened(part, DIR_FLAGS, fd))
        check(fd, True)
        yield fd


def owned_file(fd, mode=None):
    info = file_info(fd)
    require(info.st_uid == os.geteuid() and not info.st_mode & 0o022)
    if mode is not None:
        require(stat.S_IMODE(info.st_mode) == mode)
    return info


def read_config(filename):
    name = path(filename)
    with trusted_dir(str(name.parent)) as folder:
        with opened(name.name, FILE_FLAGS, folder) as fd:
            owned_file(fd)
            config = parse_json(read_small(fd, 32768))
    keys(config, "schema_version probe_seconds workloads")
    integer(config["schema_version"], 1, 1)
    integer(config["probe_seconds"], 1, 10)
    keys(config["workloads"], " ".join(ARTIFACTS))
    for service, entry in config["workloads"].items():
        keys(entry, "enabled destination")
        require(type(entry["enabled"]) is bool)
        spec = entry["destination"]
        if spec is None:
            require(not entry["enabled"])
            continue
        expected = "mount root fstype source"
        if service in ("immich", "restic"):
            expected += " repository_id"
        keys(spec, expected)
        require(path(spec["root"]).is_relative_to(path(spec["mount"]))
                and spec["fstype"] == ("ext4" if service == "restic" else "cifs")
                and isinstance(spec["source"], str) and 0 < len(spec["source"]) <= 512
                and all(ord(char) >= 32 and ord(char) != 127 for char in spec["source"]))
        if "repository_id" in spec:
            require(matches(spec["repository_id"], HEX))
    return config


@contextmanager
def locked(folder, name):
    fd = os.open(name, os.O_RDONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
                 0o600, dir_fd=folder)
    try:
        owned_file(fd, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield fd
    finally:
        os.close(fd)


def atomic_write(folder, name, data, mode):
    temporary = ".backup-status-" + uuid.uuid4().hex + ".tmp"
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=folder)
    renamed = False
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fchmod(stream.fileno(), mode)
            os.fsync(stream.fileno())
        os.replace(temporary, name, src_dir_fd=folder, dst_dir_fd=folder)
        renamed = True
        os.fsync(folder)
    finally:
        if not renamed:
            os.unlink(temporary, dir_fd=folder)


def validate_attempt(attempt, now):
    termination = attempt.get("termination") if type(attempt) is dict else None
    optional = " termination" if type(attempt) is dict and "termination" in attempt else ""
    keys(attempt, "id start deadline finish exit_code outcome destination" + optional)
    if optional:
        require(termination in ("cancelled", "forced") and attempt["outcome"] == "interrupted")
    start = epoch(attempt["start"], now)
    require(matches(attempt["id"], UUID) and attempt["destination"] in DESTINATIONS)
    integer(attempt["deadline"], start + 1, start + MAX_RUNTIME)
    outcome = attempt["outcome"]
    if outcome == "running":
        require(attempt["finish"] is None and attempt["exit_code"] is None
                and attempt["destination"] == "unknown")
        return
    require(outcome in OUTCOMES[2:7] and epoch(attempt["finish"], now) >= start)
    code = integer(attempt["exit_code"], 0, 255)
    expected = {"success": (0,), "failed": tuple(range(1, 256)),
                "destination_unavailable": (75,), "lock_contended": (73,),
                "interrupted": (129, 130, 137, 143)}
    require(termination is not None or code in expected[outcome])
    if outcome == "destination_unavailable":
        require(attempt["destination"] == "unavailable")


def validate_recovery(recovery, service, spec, now):
    keys(recovery, "id capture_at publication_lower_bound publication_at method attempt_id "
                   "repository_id snapshot_id manifest_sha256 sizes consistency")
    capture = epoch(recovery["capture_at"], now)
    lower = epoch(recovery["publication_lower_bound"], now)
    require(capture <= lower and matches(recovery["id"], RECOVERY_ID)
            and matches(recovery["manifest_sha256"], HEX)
            and recovery["consistency"] == CLASSIFICATIONS[service])
    keys(recovery["sizes"], " ".join(ARTIFACTS[service]))
    for size in recovery["sizes"].values():
        integer(size, 1, 2**63 - 1)
    if service in ("immich", "restic"):
        require(recovery["repository_id"] == (spec or {}).get("repository_id")
                and matches(recovery["repository_id"], HEX) and matches(recovery["snapshot_id"], HEX))
    else:
        require(recovery["repository_id"] is None and recovery["snapshot_id"] is None)
    if recovery["publication_at"] is not None:
        require(lower <= epoch(recovery["publication_at"], now))
    if recovery["method"] == "producer":
        require(matches(recovery["attempt_id"], UUID) and recovery["publication_at"] is not None)
    else:
        require(recovery["method"] == "reviewed" and recovery["attempt_id"] is None)


def counts_valid(counts):
    require(type(counts) is list and len(counts) == 4)
    kept, candidates, extended_kept, extended_candidates = [
        integer(count, 0, 2**31 - 1) for count in counts]
    require(kept + candidates == extended_kept + extended_candidates and kept <= extended_kept)


def validate_result(result, now, retention=False):
    keys(result, "at result last_success_at counts")
    completed = epoch(result["at"], now)
    require(result["result"] in ("success", "failed"))
    last = result["last_success_at"]
    if last is not None:
        require(epoch(last, now) <= completed)
    if result["result"] == "success":
        require(last == completed)
    if result["counts"] is not None:
        require(retention and last is not None)
        counts_valid(result["counts"])


def validate_state(state, service, spec, now):
    keys(state, "schema_version attempts recovery service_recovery maintenance restore")
    integer(state["schema_version"], 1, 1)
    legal = OPERATIONS if service == "restic" else ("backup",)
    require(type(state["attempts"]) is dict and state["attempts"].keys() <= set(legal))
    for attempt in state["attempts"].values():
        validate_attempt(attempt, now)
    recovery = state["recovery"]
    if recovery is not None:
        validate_recovery(recovery, service, spec, now)
        backup = state["attempts"].get("backup")
        if backup is not None and backup["id"] == recovery["attempt_id"]:
            require(backup["outcome"] in ("success", "failed") and backup["exit_code"] != 3
                    and backup["start"] <= recovery["capture_at"] <= recovery["publication_at"] <= backup["finish"])
    assessment = state["service_recovery"]
    if assessment is not None:
        optional = " unresolved" if type(assessment) is dict and "unresolved" in assessment else ""
        keys(assessment, "at failed" + optional)
        if optional:
            require(assessment["unresolved"] is True and assessment["failed"] is True)
        epoch(assessment["at"], now)
        require(service in RECOVERY_SERVICES and type(assessment["failed"]) is bool)
    require(type(state["maintenance"]) is dict and state["maintenance"].keys() <= set(legal[1:]))
    for operation, result in state["maintenance"].items():
        validate_result(result, now, operation == "retention")
    if state["restore"] is not None:
        validate_result(state["restore"], now)


def read_state(folder, service, spec, now):
    try:
        fd_context = opened(service + ".json", FILE_FLAGS, folder)
        with fd_context as fd:
            owned_file(fd, 0o600)
            state = parse_json(read_small(fd, 32768))
    except FileNotFoundError:
        return {"schema_version": 1, "attempts": {}, "recovery": None,
                "service_recovery": None, "maintenance": {}, "restore": None}
    validate_state(state, service, spec, now)
    return state


def bounded_probe(service, spec, recovery_id, now, seconds, lock_fd):
    request = json.dumps([service, spec, recovery_id, now]).encode("ascii")
    worker = subprocess.Popen(
        [sys.executable, __file__, "_probe"], stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        pass_fds=() if lock_fd is None else (lock_fd,),
    )
    try:
        output, _ = worker.communicate(request, timeout=seconds)
    except subprocess.TimeoutExpired:
        with suppress(ProcessLookupError):
            worker.kill()
        worker.stdin.close()
        worker.stdout.close()
        with suppress(subprocess.TimeoutExpired):
            worker.wait(timeout=0.1)
        # A kernel-blocked probe can outlive KILL and retains its inherited
        # collector lock until it exits. The collector never waits on it.
        return "unavailable", "unknown", None
    require(worker.returncode == 0)
    return parse_json(output)


def result_update(previous, at, result, counts=None):
    if previous is not None and at < previous["at"]:
        raise StaleUpdate
    success = result == "success"
    return {"at": at, "result": result,
            "last_success_at": at if success else (previous or {}).get("last_success_at"),
            "counts": counts if success else (previous or {}).get("counts")}


def require_newer(recovery, previous):
    if previous is not None and recovery["capture_at"] <= previous["capture_at"]:
        raise StaleUpdate


def read_registration(args, entry, now, seconds):
    if getattr(args, "recovery_id", None) is None:
        require(getattr(args, "published_at", None) is None)
        return None
    require(args.operation == "backup" and matches(args.recovery_id, RECOVERY_ID))
    spec = entry["destination"]
    require(spec is not None)
    historical = args.command == "reconcile"
    if not historical:
        require(args.outcome in ("success", "failed") and args.exit_code != 3 and args.published_at)
    request = (args.service, spec, args.recovery_id, now)
    if historical:
        state, presence, point = destination(*request, full=True)
    else:
        state, presence, point = bounded_probe(*request, seconds, None)
    require((state, presence) == ("verified", "present"))
    point.update(publication_at=timestamp(args.published_at, now) if args.published_at else None,
                 method="reviewed" if historical else "producer",
                 attempt_id=None if historical else args.attempt)
    validate_recovery(point, args.service, spec, now)
    return point


def update(args, folder, entry, seconds):
    service, operation = args.service, args.operation
    require(operation in ("backup", "restore") or service == "restic")
    require(entry["enabled"] or args.command in ("finish", "reconcile", "restore", "assess-service"))
    point = read_registration(args, entry, now_seconds(), seconds)
    require(entry["enabled"] or args.command != "finish" or point is None)
    with locked(folder, ".writer.lock"):
        now = now_seconds()
        spec = entry["destination"]
        state = read_state(folder, service, spec, now)
        previous = state["attempts"].get(operation)
        if args.command == "start":
            if previous and (now < (previous["finish"] or previous["start"])
                             or (previous["finish"] is None and now < previous["deadline"])):
                raise StaleUpdate
            limit = integer(args.timeout_seconds, 1, MAX_RUNTIME)
            attempt = {"id": str(uuid.uuid4()), "start": now, "deadline": now + limit,
                       "finish": None, "exit_code": None, "outcome": "running", "destination": "unknown"}
            state["attempts"][operation] = attempt
        elif args.command == "finish":
            if not previous or previous["id"] != args.attempt or previous["finish"] is not None:
                raise StaleUpdate
            if point:
                require(previous["start"] <= point["capture_at"] <= point["publication_at"] <= now)
                require_newer(point, state["recovery"])
                state["recovery"] = point
            previous.update(finish=now, exit_code=args.exit_code, outcome=args.outcome,
                            destination=args.destination)
            termination = getattr(args, "termination", None)
            if termination is not None:
                require(args.outcome == "interrupted" and point is None)
                previous["termination"] = termination
            if args.service_recovery != "unknown":
                require(operation == "backup" and service in RECOVERY_SERVICES
                        and args.outcome in ("success", "failed", "interrupted"))
                require(args.service_recovery != "unresolved" or termination == "forced")
                require(args.service_recovery != "failed" or args.exit_code != 0 or termination is not None)
                assessment = {"at": now, "failed": args.service_recovery != "ok"}
                if args.service_recovery == "unresolved":
                    assessment["unresolved"] = True
                state["service_recovery"] = assessment
            unverified = getattr(args, "maintenance_unverified", False)
            if unverified:
                require(operation != "backup" and args.outcome == "success" and args.counts is None)
            if args.counts is not None:
                require(operation == "retention" and args.outcome == "success")
            if operation != "backup" and args.outcome in ("success", "failed") and not unverified:
                record = state["maintenance"].get(operation)
                state["maintenance"][operation] = result_update(record, now, args.outcome, args.counts)
        elif args.command == "reconcile":
            require_newer(point, state["recovery"])
            state["recovery"] = point
        elif args.command == "assess-service":
            require(service in RECOVERY_SERVICES)
            observed = timestamp(args.observed_at, now)
            require(observed <= now)
            assessment = state["service_recovery"]
            if assessment and observed <= assessment["at"]:
                raise StaleUpdate
            state["service_recovery"] = {"at": observed, "failed": args.result != "success"}
            if args.result == "unresolved":
                state["service_recovery"]["unresolved"] = True
        else:
            observed = timestamp(args.observed_at, now)
            if state["restore"] and observed <= state["restore"]["at"]:
                raise StaleUpdate
            state["restore"] = result_update(state["restore"], observed, args.result)
        validate_state(state, service, spec, now)
        data = (json.dumps(state, sort_keys=True, allow_nan=False) + "\n").encode("ascii")
        atomic_write(folder, service + ".json", data, 0o600)
    if args.command == "start":
        print(attempt["id"])


class Metrics:
    def __init__(self):
        self.families = {}

    def add(self, name, value, **labels):
        require(name in METRIC_HELP and type(value) is int)
        require(all(key in ("service", "operation", "policy") and matches(label, r"[a-z0-9_]+")
                    for key, label in labels.items()))
        family = self.families.setdefault("homelab_backup_v2_" + name, {})
        identity = tuple(sorted(labels.items()))
        require(identity not in family)
        family[identity] = value

    def render(self):
        lines = []
        for name, family in sorted(self.families.items()):
            help_text = METRIC_HELP[name.removeprefix("homelab_backup_v2_")]
            lines.extend((f"# HELP {name} {help_text}\n", f"# TYPE {name} gauge\n"))
            for labels, value in sorted(family.items()):
                suffix = ",".join(f'{label}="{item}"' for label, item in labels)
                lines.append(f"{name}" + ("{" + suffix + "}" if labels else "") + f" {value}\n")
        return "".join(lines).encode("ascii")


def add_attempt(metrics, service, operation, attempt, now):
    attempt = attempt or {}
    outcome = attempt.get("outcome", "unknown")
    if outcome == "running" and now >= attempt["deadline"]:
        outcome = "abandoned"
    start, finish = attempt.get("start"), attempt.get("finish")
    values = {"attempt_timestamp_seconds": start, "attempt_finish_timestamp_seconds": finish,
              "attempt_exit_code": attempt.get("exit_code"),
              "attempt_duration_seconds": None if finish is None else finish - start,
              "attempt_state": OUTCOMES.index(outcome),
              "attempt_destination_state": DESTINATIONS.index(attempt.get("destination", "unknown"))}
    for name, value in values.items():
        metrics.add(name, -1 if value is None else value, service=service, operation=operation)


def add_result(metrics, service, operation, result):
    result = result or {}
    for label, field in (("check_timestamp_seconds", "at"),
                         ("check_last_success_timestamp_seconds", "last_success_at")):
        value = result.get(field)
        metrics.add(label, -1 if value is None else value, service=service, operation=operation)
    metrics.add("check_result", (None, "success", "failed").index(result.get("result")),
                service=service, operation=operation)


def collect(folder, output, config):
    try:
        with opened(METRIC_FILE, FILE_FLAGS, output) as fd:
            owned_file(fd, 0o644)
    except FileNotFoundError:
        pass
    with locked(output, ".homelab-backup-v2.lock") as collector_lock:
        metrics = Metrics()
        now = now_seconds()
        healthy = True
        for service, entry in config["workloads"].items():
            enabled = entry["enabled"]
            spec = entry["destination"]
            state = {}
            valid = True
            if enabled:
                try:
                    state = read_state(folder, service, spec, now)
                except (ValueError, OSError, OverflowError, RecursionError):
                    valid = healthy = False
            recovery = state.get("recovery")
            destination_state = presence = "unknown"
            if enabled:
                destination_state, presence, evidence = bounded_probe(
                    service, spec, recovery["id"] if recovery else None, now,
                    config["probe_seconds"], collector_lock)
                if evidence is not None and any(recovery[key] != evidence[key] for key in evidence):
                    presence = "invalid"
            metrics.add("enabled", int(enabled), service=service)
            metrics.add("status_valid", int(valid), service=service)
            metrics.add("recovery_known", int(recovery is not None), service=service)
            for label, field in (("capture_timestamp_seconds", "capture_at"),
                                 ("publication_timestamp_seconds", "publication_at")):
                value = (recovery or {}).get(field)
                metrics.add(label, -1 if value is None else value, service=service)
            metrics.add("recovery_presence_state", PRESENCE.index(presence), service=service)
            metrics.add("destination_state", DESTINATIONS.index(destination_state), service=service)
            assessment = state.get("service_recovery")
            metrics.add("service_recovery_failed", -1 if assessment is None else int(assessment["failed"]),
                        service=service)
            for operation in (OPERATIONS if service == "restic" else ("backup",)):
                add_attempt(metrics, service, operation, state.get("attempts", {}).get(operation), now)
            add_result(metrics, service, "restore", state.get("restore"))
            if service == "restic":
                maintenance = state.get("maintenance", {})
                for operation in OPERATIONS[1:]:
                    add_result(metrics, service, operation, maintenance.get(operation))
                counts = maintenance.get("retention", {}).get("counts") or [-1] * 4
                for policy, kept, candidates in (("baseline", *counts[:2]), ("extended", *counts[2:])):
                    metrics.add("retention_retained", kept, service=service, policy=policy)
                    metrics.add("retention_removal_candidates", candidates, service=service, policy=policy)
        metrics.add("collector_healthy", int(healthy))
        metrics.add("collector_timestamp_seconds", now_seconds())
        atomic_write(output, METRIC_FILE, metrics.render(), 0o644)


class StatusParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, "backup-status: invalid arguments\n")


def parser():
    root = StatusParser(description=__doc__)
    root.add_argument("--config", required=True)
    root.add_argument("--state-dir", required=True)
    commands = root.add_subparsers(dest="command", required=True)
    commands.add_parser("collect").add_argument("--output-dir", required=True)
    for command in ("start", "finish", "reconcile", "restore", "assess-service"):
        sub = commands.add_parser(command)
        sub.add_argument("service", choices=ARTIFACTS)
        if command in ("start", "finish"):
            sub.add_argument("--operation", choices=OPERATIONS, default="backup")
        if command == "start":
            sub.add_argument("--timeout-seconds", required=True, type=int)
        if command == "finish":
            sub.add_argument("--attempt", required=True)
            sub.add_argument("--outcome", required=True, choices=OUTCOMES[2:7])
            sub.add_argument("--exit-code", required=True, type=int)
            sub.add_argument("--destination", choices=DESTINATIONS, default="unknown")
            sub.add_argument("--service-recovery", choices=("unknown", "ok", "failed", "unresolved"), default="unknown")
            sub.add_argument("--termination", choices=("cancelled", "forced"))
            sub.add_argument("--counts", type=int, nargs=4)
            sub.add_argument("--maintenance-unverified", action="store_true")
        if command in ("finish", "reconcile"):
            sub.add_argument("--recovery-id", required=command == "reconcile")
            sub.add_argument("--published-at")
        if command == "reconcile":
            sub.set_defaults(operation="backup")
        if command in ("restore", "assess-service"):
            sub.set_defaults(operation="restore" if command == "restore" else "backup")
            results = ("success", "failed", "unresolved") if command == "assess-service" else ("success", "failed")
            sub.add_argument("--result", choices=results, required=True)
            sub.add_argument("--observed-at", required=True)
    return root


def main():
    if sys.argv[1:] == ["_probe"]:
        request = parse_json(sys.stdin.buffer.read(8192))
        print(json.dumps(destination(*request), ensure_ascii=True))
        return 0

    args = parser().parse_args()
    config = read_config(args.config)
    with trusted_dir(args.state_dir, private=True) as folder:
        if args.command == "collect":
            require(path(args.state_dir) != path(args.output_dir))
            with trusted_dir(args.output_dir) as output:
                collect(folder, output, config)
        else:
            update(args, folder, config["workloads"][args.service], config["probe_seconds"])
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    try:
        sys.exit(main())
    except (BlockingIOError, StaleUpdate):
        print("backup-status: lock contended or stale update", file=sys.stderr)
        sys.exit(73)
    except (ValueError, OSError, OverflowError, RecursionError, KeyError):
        print("backup-status: invalid configuration, evidence or local I/O", file=sys.stderr)
        sys.exit(74)
