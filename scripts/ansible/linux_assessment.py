"""Local Ubuntu evidence collection and private publication for play 07."""

import fcntl
import json
import os
import pwd
import secrets
import stat
import subprocess
import sys
import time
from contextlib import suppress
from pathlib import Path

SOURCES = ("standard", "esm_apps", "esm_infra")
STAMP = "/var/lib/apt/periodic/update-success-stamp"


def freshness(timestamp, now):
    age = now - timestamp if timestamp is not None and timestamp <= now else None
    return {"age_seconds": age, "fresh": age < 86400 if age is not None else None}


def security_versions(cache, origin, archive, installed, compare):
    """Keep the highest newer version per pair. None means no index."""
    files = {f.id for f in cache.file_list if (f.origin, f.archive) == (origin, archive)}
    if not files:
        return None
    matches = {}
    for package in cache.packages:
        key = (package.name, package.architecture)
        if key not in installed:
            continue
        for version in package.version_list:
            if any(f.id in files for f, _ in version.file_list):
                if compare(version.ver_str, matches.get(key, installed[key])) > 0:
                    matches[key] = version.ver_str
    return matches


def summarize(installed, candidates, security, compare):
    rows = []
    for key, current in sorted(installed.items()):
        candidate = candidates.get(key) if candidates is not None else None
        newer = compare(candidate, current) > 0 if candidate else None
        versions = {name: (security[name] or {}).get(key) for name in SOURCES}
        if newer or any(versions.values()):
            rows.append(dict(name=key[0], architecture=key[1], installed=current,
                             candidate=candidate, newer_candidate=newer, **versions))

    counts = {"candidates": sum(r["newer_candidate"] is True for r in rows)
              if candidates is not None else None}
    for name in SOURCES:
        counts[name] = (sum(r[name] is not None for r in rows)
                        if security[name] is not None else None)
    return {"counts": counts, "findings": rows,
            "coverage": {name: security[name] is not None for name in SOURCES}}


def updates(series):
    installed = {}
    candidates = None
    security = dict.fromkeys(SOURCES)
    compare = None
    try:
        import apt_pkg as apt

        apt.init()
        for name in ("pkgcache", "srcpkgcache"):
            apt.config.set("Dir::Cache::" + name, "")
        compare = apt.version_compare
        cache = apt.Cache(None)
        packages = [p for p in cache.packages if p.current_ver]
        if packages:
            installed = {(p.name, p.architecture): p.current_ver.ver_str for p in packages}
            security["standard"] = security_versions(
                cache, "Ubuntu", series + "-security", installed, compare)
            if any(f.origin == "Ubuntu" and f.archive == series + "-updates"
                   for f in cache.file_list):
                policy = apt.DepCache(cache)
                candidates = {(p.name, p.architecture): v.ver_str for p in packages
                              if (v := policy.get_candidate_ver(p)) is not None}

            # Pro's CLI can initialize directories. Read its local indexes directly.
            apt.config.set("Dir", "/var/lib/ubuntu-advantage/apt-esm")
            esm = apt.Cache(None)
            security["esm_apps"] = security_versions(
                esm, "UbuntuESMApps", series + "-apps-security", installed, compare)
            security["esm_infra"] = security_versions(
                esm, "UbuntuESM", series + "-infra-security", installed, compare)
    except (ImportError, OSError, SystemError):
        # Preserve completed sources. Unread sources retain null counts.
        pass
    return summarize(installed, candidates, security, compare)


def collect(system):
    packages = updates(system["release"])
    packages.update(manager="APT/dpkg", installed_count=None)
    with suppress(OSError, subprocess.CalledProcessError):
        rows = subprocess.check_output(
            ["/usr/bin/dpkg-query", "-W", r"-f=${db:Status-Abbrev}\n"],
            text=True).splitlines()
        if rows and all(len(row) == 3 for row in rows):
            packages["installed_count"] = sum(row[1] == "i" for row in rows)

    timestamp = None
    with suppress(OSError):
        timestamp = os.stat(STAMP).st_mtime
    metadata = freshness(timestamp, time.time())
    reboot = None
    try:
        os.lstat("/run/reboot-required")
        reboot = True
    except FileNotFoundError:
        reboot = False
    except OSError:
        pass

    root = None
    with suppress(OSError):
        fs = os.statvfs("/")
        used = fs.f_blocks - fs.f_bfree
        if used + fs.f_bavail > 0:
            root = dict(total_bytes=fs.f_blocks * fs.f_frsize,
                        available_bytes=fs.f_bavail * fs.f_frsize,
                        used_percent=round(100 * used / (used + fs.f_bavail), 1))

    counts = packages["counts"]
    missing = [key for key, count in counts.items() if count is None]
    for name, value in (("installed count", packages["installed_count"]),
                        ("reboot indicator", reboot), ("root capacity", root)):
        if value is None:
            missing.append(name)
    gaps, actions = [], []
    if not metadata["fresh"]:
        gaps.append("APT success stamp is stale, missing or in the future.")
        actions.append("Verify metadata freshness before relying on these findings.")
    if missing:
        gaps.append("Unavailable evidence: " + ", ".join(missing) + ".")
    if counts["standard"]:
        actions.append("Review standard Ubuntu security versions against APT policy.")
    if missing:
        actions.append("Investigate unavailable evidence: " + ", ".join(missing) + ".")
    if counts["esm_apps"] or counts["esm_infra"]:
        actions.append("Check subscription coverage for ESM findings.")
    if reboot:
        actions.append("Plan an owner-approved reboot.")
    if counts["candidates"] is not None:
        actions.append("Review candidate versions before maintenance." if counts["candidates"]
                       else "No newer candidates found in the available policy evidence.")

    return dict(schema_version=1, timestamp_utc=system.pop("timestamp_utc"),
                host=system.pop("host"), system=system, packages=packages,
                apt_metadata=metadata, reboot_required=reboot, root=root,
                status="PARTIAL" if gaps else "COMPLETE", recommendations=actions,
                limitations=gaps + [
                    "The 24-hour APT stamp cannot verify each index or ESM freshness.",
                    "Counts overlap. Security indexes can offer newer versions even "
                    "when policy selects another version. A transaction may differ.",
                    "Zeros apply only to loaded indexes. ESM entitlement is unverified."])


def publish(home, assessment, markdown):
    """Pin directories by descriptor and stage both files before either rename."""
    outputs = {"latest.json": json.dumps(assessment, indent=2) + "\n",
               "latest.md": markdown}
    directory = home
    fd = os.open(home, os.O_DIRECTORY | os.O_NOFOLLOW)
    staged = {}
    try:
        for part in (".local", "state", "homelab", "assessments", "codex-lab"):
            directory /= part
            with suppress(FileExistsError):
                os.mkdir(part, 0o700, dir_fd=fd)
            child = os.open(part, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
            info = os.fstat(fd)
            private = part in ("assessments", "codex-lab")
            if (info.st_uid != os.geteuid() or info.st_mode & 0o022
                    or private and stat.S_IMODE(info.st_mode) != 0o700):
                raise PermissionError("Unsafe report directory")

        fcntl.flock(fd, fcntl.LOCK_EX)
        for name, content in outputs.items():
            with suppress(FileNotFoundError):
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                        or info.st_uid != os.geteuid()):
                    raise PermissionError("Unsafe report destination")
            temp = "." + secrets.token_hex(16)
            handle = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=fd)
            staged[name] = temp
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
        for name, temp in staged.items():
            os.replace(temp, name, src_dir_fd=fd, dst_dir_fd=fd)
        return directory
    finally:
        for temp in staged.values():
            with suppress(FileNotFoundError):
                os.unlink(temp, dir_fd=fd)
        os.close(fd)


if __name__ == "__main__":
    uid = os.geteuid()
    if not uid or os.uname().nodename != "codex-lab":
        sys.exit("Expected unprivileged codex-lab execution")
    payload = json.load(sys.stdin)
    if sys.argv[1] == "collect":
        print(json.dumps(collect(payload)))
    elif sys.argv[1] == "publish":
        home = Path(pwd.getpwuid(uid).pw_dir)
        if home.resolve() != home or home.stat().st_uid != uid:
            sys.exit("Unsafe account home")
        print(publish(home, payload["assessment"], payload["markdown"]))
    else:
        sys.exit("Invalid operation")
