#!/usr/bin/env python3
"""Replicate the completed Immich and Vaultwarden recovery points."""

import configparser
import fcntl
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path


COMMON = Path(__file__).resolve().parent / "lib/backup-common.sh"
HEX_ID = re.compile(r"[a-f0-9]{64}")
RECORD_ID = re.compile(r"[0-9]{8}T[0-9]{6}Z-[A-Za-z0-9]{10}")
UTC_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
MANIFEST = "SHA256SUMS"
VAULT_FILES = ("vaultwarden.tar.gz", "capture.txt")
ENV = {"PATH": os.environ.get("PATH", os.defpath), "LC_ALL": "C"}


class Failure(Exception):
    pass


def require(condition, reason):
    if not condition:
        raise Failure(reason)


def private_file(value):
    path = Path(value)
    info = path.lstat()
    require(path == path.resolve(strict=True) and stat.S_ISREG(info.st_mode)
            and info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) in (0o400, 0o600)
            and info.st_size > 0, "unsafe_config_or_credential_file")
    return path


def run(args, lock_fd, *, env=ENV, seconds=60, cwd=None, digest=False):
    # Retain the invocation lock in subprocesses, including during cancellation.
    command = ["timeout", "--foreground", "--kill-after=20s", str(seconds), *map(str, args)]
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, cwd=cwd,
                          env=env, pass_fds=(lock_fd,)) as child:
        if digest:
            result = hashlib.file_digest(child.stdout, "sha256").hexdigest()
        else:
            result, _ = child.communicate()
        status = child.wait()
    if status:
        # Restic and backend error messages can contain authentication details.
        raise Failure(f"command_exit_{status}")
    return result


def check_mount(mount, share, paths, lock_fd):
    try:
        run(["bash", "-c", '''
            set -eu
            source "$1"
            mount=$2 share=$3
            shift 3
            backup_require_mount source "$mount" cifs "$share"
            mounts=$(backup_mount_targets)
            for path; do
                [[ $path == "$mount/"* && $(realpath -e -- "$path") == "$path" && -d $path ]]
                [[ $(findmnt --kernel --target "$path/." --uniq --noheadings --raw --output TARGET) == "$mount" ]]
                while IFS= read -r target; do
                    [[ $target != "$path/"* ]]
                done <<< "$mounts"
            done
        ''', "offsite-mount", COMMON, mount, share, *paths], lock_fd, seconds=25)
    except Failure as error:
        raise Failure("cifs_unavailable_or_unexpected") from error


def recovery_set(root, files, lock_fd):
    # A producer publishes these sets under its own lock by rename, then creates
    # the empty completion directory. Published sets are immutable inputs.
    candidates = [path for path in Path(root).iterdir() if RECORD_ID.fullmatch(path.name)
                  and (path.is_symlink() or os.path.lexists(path / ".complete"))]
    require(candidates, "no_completed_recovery_set")
    point = max(candidates)
    marker = point / ".complete"
    require(not point.is_symlink() and marker.is_dir() and not marker.is_symlink()
            and not any(marker.iterdir())
            and {entry.name for entry in point.iterdir()} == {*files, MANIFEST, ".complete"},
            "invalid_recovery_set_layout")
    try:
        run(["bash", "-c", 'source "$1"; shift; backup_verify_manifest "$@"',
             "offsite-manifest", COMMON, point, *files], lock_fd, seconds=300)
    except Failure as error:
        raise Failure("invalid_recovery_manifest") from error
    return point


def fields(data):
    pairs = [line.split("=", 1) for line in data.decode().splitlines()]
    values = dict(pairs)
    require(len(values) == len(pairs) and values.get("format") == "1", "invalid_recovery_metadata")
    return values


def captured_at(value):
    stamp = datetime.strptime(value, UTC_FORMAT).replace(tzinfo=timezone.utc)
    require(stamp.strftime(UTC_FORMAT) == value and 0 < stamp.timestamp() <= time.time(),
            "invalid_capture_timestamp")
    return int(stamp.timestamp())


class Repository:
    def __init__(self, location, password, expected_id, lock_fd, aws_file=None):
        require(HEX_ID.fullmatch(expected_id), "invalid_expected_repository_id")
        self.id = expected_id
        self.password = private_file(password)
        self.location = location
        self.lock_fd = lock_fd
        self.env = ENV.copy()
        if location.startswith("s3:"):
            require(location.startswith("s3:https://") and aws_file, "invalid_s3_endpoint_or_credential_file")
            credentials = configparser.ConfigParser(interpolation=None)
            credentials.read_string(private_file(aws_file).read_text())
            for setting in ("aws_access_key_id", "aws_secret_access_key"):
                value = credentials["default"][setting]
                require(value and not any(char.isspace() for char in value), "invalid_s3_credentials")
                self.env[setting.upper()] = value
            self.env["AWS_DEFAULT_REGION"] = "us-east-005"
        config = self.json("cat", "config")
        require(config.get("id") == self.id and config.get("version") in (1, 2),
                "unexpected_repository_identity")

    def restic(self, *args, **kwargs):
        try:
            return run(["restic", "--no-cache", "--repo", self.location, "--password-file",
                        self.password, *args], self.lock_fd, env=self.env, **kwargs)
        except Failure as error:
            command = args[1] if args[0] == "--json" else args[0]
            raise Failure(f"restic_{command}_{error}") from error

    def json(self, *args):
        return json.loads(self.restic("--json", *args))

    def tagged(self, *tags):
        snapshots = self.json("snapshots", "--host", "homelab-offsite", "--tag", ",".join(tags))
        require(len(snapshots) <= 1, "ambiguous_destination_publication")
        if snapshots:
            snapshot_id = snapshots[0]["id"]
            require(HEX_ID.fullmatch(snapshot_id), "invalid_destination_snapshot_id")
            return snapshot_id
        return None


def publish_immich(destination, config, point, lock_fd):
    record = (point / "recovery-point.txt").read_bytes()
    values = fields(record)
    source_id, run_id = values["snapshot_id"], values["run_id"]
    capture = captured_at(values["database_captured_at_utc"])
    require(HEX_ID.fullmatch(source_id) and re.fullmatch(r"[a-f0-9-]{36}", run_id)
            and values["repository_id"] == config["source_repository_id"]
            and values["scope"] == "verified_upload_root_database_and_configuration"
            and values["database_format"] == "pg_dump_plain_sql_gzip_no_owner_no_acl"
            and values["consistency"] == "online_database_first"
            and values["validation"] == "exact_snapshot_media_structure_and_capture_readback"
            and capture <= captured_at(values["filesystem_started_at_utc"])
            <= captured_at(values["filesystem_ended_at_utc"])
            <= captured_at(values["publication_started_at_utc"]), "invalid_immich_recovery_record")
    source = Repository(config["source_repository"], config["source_password_file"],
                        config["source_repository_id"], lock_fd)
    snapshot, = source.json("snapshots", source_id)
    paths = snapshot["paths"]
    capture_path, = [path for path in paths if path.endswith("/capture-work/capture")]
    require(snapshot["id"] == source_id and not snapshot.get("original") and len(paths) == 2
            and snapshot["hostname"] == "immich" and {"immich", f"run-{run_id}"} <= set(snapshot["tags"]),
            "immich_snapshot_record_mismatch")

    # Shared Restic source/destination locks exclude incompatible maintenance
    # while allowing an ordinary local Immich backup to run concurrently.
    destination.restic("copy", "--from-repo", source.location, "--from-password-file",
                       source.password, source_id, seconds=4 * 3600)
    copied, = [item for item in destination.json("snapshots", "--host", "immich", "--tag", f"run-{run_id}")
               if item.get("original") == source_id]
    cloud_id = copied["id"]
    require(HEX_ID.fullmatch(cloud_id) and all(copied[key] == snapshot[key]
            for key in ("tree", "paths", "tags", "time")), "immich_cloud_snapshot_mismatch")
    metadata = json.loads(destination.restic("dump", cloud_id, f"{capture_path}/capture.json"))
    require(metadata.get("format") == 1 and metadata.get("run_id") == run_id
            and metadata.get("database_captured_at_utc") == values["database_captured_at_utc"],
            "immich_cloud_capture_mismatch")

    tags = ("offsite-immich-record", f"record-{point.name}")
    manifest = (point / MANIFEST).read_bytes()
    record_id = destination.tagged(*tags)
    if not record_id:
        destination.restic("backup", "--host", "homelab-offsite", "--tag", ",".join((*tags, f"cloud-{cloud_id}")),
                           "--", "recovery-point.txt", MANIFEST, cwd=point)
    record_id = destination.tagged(*tags, f"cloud-{cloud_id}")
    require(record_id and destination.restic("dump", record_id, "/recovery-point.txt") == record
            and destination.restic("dump", record_id, f"/{MANIFEST}") == manifest,
            "immich_cloud_record_mismatch")
    return capture, cloud_id


def publish_vaultwarden(destination, point):
    values = fields((point / "capture.txt").read_bytes())
    capture = captured_at(values["captured_at_utc"])
    require(values["database_layout"] == "sqlite_with_matching_wal_if_present"
            and re.fullmatch(r"sha256:[a-f0-9]{64}", values["image_id"]) and values["image_ref"],
            "invalid_vaultwarden_capture_record")
    manifest = (point / MANIFEST).read_bytes()
    tags = ("offsite-vaultwarden", f"record-{point.name}")
    cloud_id = destination.tagged(*tags)
    if not cloud_id:
        destination.restic("backup", "--host", "homelab-offsite", "--tag", ",".join(tags),
                           "--", *VAULT_FILES, MANIFEST, cwd=point, seconds=1800)
        cloud_id = destination.tagged(*tags)
    require(cloud_id and destination.restic("dump", cloud_id, f"/{MANIFEST}") == manifest,
            "vaultwarden_cloud_manifest_mismatch")
    for name, line in zip(VAULT_FILES, manifest.decode().splitlines(), strict=True):
        require(destination.restic("dump", cloud_id, f"/{name}", digest=True, seconds=600) == line[:64],
                "vaultwarden_cloud_artifact_mismatch")
    return capture, cloud_id


def write_metrics(folder, service, capture):
    # This textfile is also the durable record of the last verified publication.
    # On failure leave the prior timestamps intact so their age keeps increasing.
    with tempfile.NamedTemporaryFile(dir=folder, prefix=".offsite-", delete=False) as output:
        temporary = Path(output.name)
        try:
            for name, stamp in (("capture", capture), ("last_success", int(time.time()))):
                output.write(f'homelab_offsite_{name}_timestamp_seconds{{service="{service}"}} {stamp}\n'.encode())
            os.fchmod(output.fileno(), 0o644)
            output.flush()
            os.fsync(output.fileno())
            temporary.replace(folder / f"homelab_offsite_{service}.prom")
        finally:
            temporary.unlink(missing_ok=True)


def replicate(service, settings, folder, lock_fd):
    step = "config"
    try:
        config = settings[service]
        source_paths = [config["recovery_root"]]
        if service == "immich":
            source_paths.append(config["source_repository"])
            require(config["source_repository_id"] != config["destination_repository_id"],
                    "source_and_destination_identical")
        step = "source_mount"
        check_mount(settings["cifs_mount"], settings["cifs_source"], source_paths, lock_fd)
        step = "source_record"
        files = ("recovery-point.txt",) if service == "immich" else VAULT_FILES
        point = recovery_set(config["recovery_root"], files, lock_fd)
        step = "destination_identity"
        location = config["destination_repository"]
        destination = Repository(location, config["destination_password_file"],
                                 config["destination_repository_id"], lock_fd,
                                 config["s3_credentials_file"] if location.startswith("s3:") else None)
        step = "publication"
        if service == "immich":
            capture, cloud_id = publish_immich(destination, config, point, lock_fd)
        else:
            capture, cloud_id = publish_vaultwarden(destination, point)
        step = "metrics"
        write_metrics(folder, service, capture)
        print(f"service={service} outcome=verified record={point.name} cloud_snapshot={cloud_id} capture={capture}",
              flush=True)
        return True
    except (Failure, OSError, ValueError, KeyError, TypeError, configparser.Error) as error:
        reason = str(error) if isinstance(error, Failure) else type(error).__name__
        print(f"service={service} outcome=failed step={step} reason={reason}", file=sys.stderr, flush=True)
        return False


def main(config, state, folder):
    os.umask(0o077)
    with (state / "invocation.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("outcome=skipped reason=replication_already_running")
            return 73
        settings = json.loads(private_file(config).read_text())
        require(re.fullmatch(rb"restic 0\.16\.4 [^\n]+\n", run(["restic", "version"], lock.fileno())),
                "restic_0.16.4_required")
        with ThreadPoolExecutor(max_workers=2) as pool:
            attempts = [pool.submit(replicate, service, settings, folder, lock.fileno())
                        for service in ("immich", "vaultwarden")]
            return int(not all([attempt.result() for attempt in attempts]))


if __name__ == "__main__":
    try:
        sys.exit(main(*map(Path, sys.argv[1:])))
    except (Failure, OSError, ValueError, KeyError, TypeError) as error:
        reason = str(error) if isinstance(error, Failure) else type(error).__name__
        print(f"outcome=failed reason={reason}", file=sys.stderr)
        sys.exit(1)
