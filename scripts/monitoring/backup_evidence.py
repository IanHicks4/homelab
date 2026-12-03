"""Read only the nominated backup set, through pinned Linux mount descriptors."""

import errno
import hashlib
import json
import os
import re
import stat
from contextlib import ExitStack, contextmanager
from datetime import datetime
from pathlib import Path

ARTIFACTS = {
    "vaultwarden": ("vaultwarden.tar.gz", "capture.txt"),
    "immich": ("recovery-point.txt",),
    "paperless": ("application.tar.gz", "database.sql.gz", "broker.tar.gz", "capture.json"),
    "restic": ("snapshot.json",),
}
CLASSIFICATIONS = {
    "vaultwarden": "quiesced_sqlite",
    "immich": "online_database_first",
    "paperless": "quiesced_application_and_broker",
    "restic": "supplemental_live_filesystem",
}
HEX = r"[a-f0-9]{64}"
UUID = r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}"
RECOVERY_ID = r"[0-9]{8}T[0-9]{6}Z-[A-Za-z0-9]{10}"
MIN_TIME = 1577836800  # 2020-01-01 UTC
FUTURE_SKEW = 60
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


def require(condition):
    if not condition:
        raise ValueError("invalid evidence")


def matches(value, pattern):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def keys(value, expected):
    require(type(value) is dict and value.keys() == set(expected.split()))


def integer(value, low, high):
    require(type(value) is int and low <= value <= high)
    return value


def epoch(value, now):
    return integer(value, MIN_TIME, now + FUTURE_SKEW)


def timestamp(value, now):
    require(matches(value, r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z"))
    return epoch(int(datetime.fromisoformat(value[:-1] + "+00:00").timestamp()), now)


def unique_pairs(pairs):
    result = {}
    for name, value in pairs:
        require(name not in result)
        result[name] = value
    return result


def parse_json(data):
    return json.loads(data, object_pairs_hook=unique_pairs)


def path(value):
    require(isinstance(value, str) and value.startswith("/") and str(Path(value)) == value
            and len(value) <= 4096 and not value.startswith("//") and ".." not in Path(value).parts
            and all(ord(char) >= 32 and ord(char) != 127 for char in value))
    return Path(value)


@contextmanager
def opened(name, flags, parent=None):
    fd = os.open(name, flags, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


@contextmanager
def walk_dir(base, parts, check):
    with ExitStack() as stack:
        fd = base
        for part in parts:
            fd = stack.enter_context(opened(part, DIR_FLAGS, fd))
            check(fd)
        yield fd


def mount_id(fd):
    with open(f"/proc/self/fdinfo/{fd}", encoding="ascii") as info:
        for line in info:
            if line.startswith("mnt_id:"):
                return int(line.split()[1])
    raise ValueError("mount ID unavailable")


def mounts():
    def decode(field):
        return re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), field)

    result = {}
    with open("/proc/self/mountinfo", encoding="utf-8", errors="surrogateescape") as info:
        for line in info:
            before, after = line.rstrip("\n").split(" - ", 1)
            fields, filesystem = before.split(), after.split()
            result[int(fields[0])] = (decode(fields[4]), filesystem[0], decode(filesystem[1]))
    return result


def file_info(fd):
    info = os.fstat(fd)
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    return info


def read_small(fd, limit):
    info = file_info(fd)
    require(0 < info.st_size <= limit)
    with os.fdopen(os.dup(fd), "rb") as stream:
        data = stream.read(limit + 1)
    require(len(data) == info.st_size)
    return data


def text_record(data):
    entries = []
    for line in data.decode("ascii").splitlines():
        name, sep, value = line.partition("=")
        require(sep and value and not any(ord(char) < 32 for char in value))
        entries.append((name, value))
    return unique_pairs(entries)


def capture_metadata(service, data, now, spec):
    repository = snapshot = None
    if service in ("vaultwarden", "immich"):
        item = text_record(data)
        require(item.get("format") == "1")
    else:
        item = parse_json(data)

    if service == "vaultwarden":
        keys(item, "format captured_at_utc image_id image_ref database_layout")
        require(item["database_layout"] == "sqlite_with_matching_wal_if_present"
                and matches(item["image_id"], "sha256:" + HEX)
                and matches(item["image_ref"], r"[A-Za-z0-9][A-Za-z0-9._:/@-]*"))
        capture = lower_bound = timestamp(item["captured_at_utc"], now)
    elif service == "immich":
        keys(item, "format repository_id snapshot_id run_id database_captured_at_utc filesystem_started_at_utc "
                   "filesystem_ended_at_utc publication_started_at_utc scope database_format consistency validation")
        require(matches(item["run_id"], UUID)
                and item["scope"] == "verified_upload_root_database_and_configuration"
                and item["database_format"] == "pg_dump_plain_sql_gzip_no_owner_no_acl"
                and item["consistency"] == "online_database_first"
                and item["validation"] == "exact_snapshot_media_structure_and_capture_readback")
        capture, start, end, lower_bound = (
            timestamp(item[field], now) for field in (
                "database_captured_at_utc", "filesystem_started_at_utc", "filesystem_ended_at_utc",
                "publication_started_at_utc"))
        require(capture <= start <= end <= lower_bound)
        repository, snapshot = item["repository_id"], item["snapshot_id"]
    elif service == "paperless":
        keys(item, "format capture_started_at_utc database_captured_at_utc capture_ended_at_utc "
                   "consistency database_format database restore_role postgres_server_version_num "
                   "extensions images persistence")
        integer(item["format"], 1, 1)
        require(item["consistency"] == "quiesced_application_and_broker"
                and item["database_format"] == "pg_dump_plain_sql_gzip_no_owner_no_acl"
                and item["persistence"] == {
                    "application": ["compose.yaml", ".env", "data", "media", "export", "consume"],
                    "broker": "valkey/dump.rdb (RDB-only)"})
        integer(item["postgres_server_version_num"], 180000, 189999)
        require(all(matches(item[field], r"[A-Za-z0-9][A-Za-z0-9_.-]*") for field in ("database", "restore_role"))
                and type(item["extensions"]) is list
                and all(matches(value, r"[A-Za-z0-9_-]+=[A-Za-z0-9_.+-]+") for value in item["extensions"]))
        keys(item["images"], "app db broker")
        for image in item["images"].values():
            keys(image, "id reference repo_digest")
            require(matches(image["id"], "sha256:" + HEX)
                    and matches(image["reference"], r"[A-Za-z0-9][A-Za-z0-9._:/@-]*")
                    and (image["repo_digest"] is None
                         or matches(image["repo_digest"], r"[A-Za-z0-9._:/-]+@sha256:" + HEX)))
        capture, database, lower_bound = (
            timestamp(item[field], now) for field in
            ("capture_started_at_utc", "database_captured_at_utc", "capture_ended_at_utc"))
        require(capture <= database <= lower_bound)
    else:
        keys(item, "schema_version repository_id snapshot_id capture_started_at_utc backup_completed_at_utc "
                   "scope validation consistency")
        integer(item["schema_version"], 1, 1)
        require(item["scope"] == "whole_source_tree" and item["consistency"] == "supplemental_live_filesystem"
                and item["validation"] == {"result": "validated", "method": "authenticated_snapshot_metadata"})
        capture = timestamp(item["capture_started_at_utc"], now)
        lower_bound = timestamp(item["backup_completed_at_utc"], now)
        require(capture <= lower_bound)
        repository, snapshot = item["repository_id"], item["snapshot_id"]

    if service in ("immich", "restic"):
        require(repository == spec["repository_id"] and matches(snapshot, HEX))
    return capture, lower_bound, repository, snapshot


def read_set(root, service, recovery_id, spec, check, now, full=False):
    require(matches(recovery_id, RECOVERY_ID))
    names = ARTIFACTS[service]
    with walk_dir(root, [recovery_id], check) as point:
        with os.scandir(point) as entries:
            found = {entry.name for _, entry in zip(range(len(names) + 3), entries)}
        expected = {*names, "SHA256SUMS", ".complete"}
        if found < expected:
            raise FileNotFoundError
        require(found == expected)
        with walk_dir(point, [".complete"], check) as marker:
            with os.scandir(marker) as entries:
                require(next(entries, None) is None)
        with opened("SHA256SUMS", FILE_FLAGS, point) as fd:
            check(fd)
            manifest = read_small(fd, 4096)
        lines = manifest.decode("ascii").split("\n")
        require(len(lines) == len(names) + 1 and lines[-1] == "")
        digests, sizes = {}, {}
        for name, line in zip(names, lines):
            require(matches(line, HEX + r"  " + re.escape(name)))
            digests[name] = line[:64]
            with opened(name, FILE_FLAGS, point) as fd:
                check(fd)
                info = file_info(fd)
                require(info.st_size > 0)
                sizes[name] = info.st_size
                if name == names[-1]:
                    metadata = read_small(fd, 32768)
                    require(hashlib.sha256(metadata).hexdigest() == digests[name])
                elif full:
                    with os.fdopen(os.dup(fd), "rb") as stream:
                        digest = hashlib.sha256()
                        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                            digest.update(chunk)
                    require(digest.hexdigest() == digests[name])

    capture, lower_bound, repository, snapshot = capture_metadata(service, metadata, now, spec)
    return {"id": recovery_id, "capture_at": capture, "publication_lower_bound": lower_bound,
            "repository_id": repository, "snapshot_id": snapshot,
            "manifest_sha256": hashlib.sha256(manifest).hexdigest(), "sizes": sizes,
            "consistency": CLASSIFICATIONS[service]}


def destination(service, spec, recovery_id, now, full=False):
    """Return (destination state, presence state, evidence or None)."""
    mount, root = path(spec["mount"]), path(spec["root"])
    records = mounts()
    expected = (str(mount), spec["fstype"], spec["source"])
    at_target = {mid for mid, record in records.items() if record[0] == str(mount)}
    if not at_target or all(records[mid][1] == "autofs" for mid in at_target):
        return "unavailable", "unknown", None
    if not any(records[mid] == expected for mid in at_target):
        return "wrong_mount", "unknown", None

    def check(fd):
        require(mount_id(fd) == pinned)

    pinned = None
    try:
        with opened("/", DIR_FLAGS) as slash:
            with walk_dir(slash, mount.parts[1:], lambda fd: None) as target:
                pinned = mount_id(target)
                if records.get(pinned) != expected:
                    return "wrong_mount", "unknown", None
                if recovery_id is None:
                    return "verified", "unknown", None
                with walk_dir(target, root.relative_to(mount).parts, check) as records_root:
                    evidence = read_set(records_root, service, recovery_id, spec, check, now, full)
                    return "verified", "present", evidence
    except FileNotFoundError:
        return ("verified", "missing", None) if pinned is not None else ("unavailable", "unknown", None)
    except (ValueError, OverflowError, RecursionError):
        return ("verified", "invalid", None) if pinned is not None else ("wrong_mount", "unknown", None)
    except OSError as error:
        # Linux O_NOFOLLOW with O_DIRECTORY can return ENOTDIR for symlinks.
        if error.errno in (errno.ENOTDIR, errno.ELOOP):
            return ("verified", "invalid", None) if pinned is not None else ("wrong_mount", "unknown", None)
        return "unavailable", "unknown", None
