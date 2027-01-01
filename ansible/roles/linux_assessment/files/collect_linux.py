"""Read Ubuntu evidence on the assessed host. Return schema v1 JSON."""

import json
import os
import stat
import subprocess
import sys
import time
from contextlib import suppress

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


LOCKS = ("/var/lib/dpkg/lock", "/var/lib/dpkg/lock-frontend",
         "/var/lib/apt/lists/lock", "/var/cache/apt/archives/lock")
LISTS = "/var/lib/apt/lists"
ESM_LISTS = "/var/lib/ubuntu-advantage/apt-esm/var/lib/apt/lists"


def record_lock():
    identities = set()
    for path in LOCKS:
        try:
            info = os.stat(path)
        except FileNotFoundError:
            continue
        identities.add((os.major(info.st_dev), os.minor(info.st_dev), info.st_ino))
    with open("/proc/locks", encoding="ascii") as locks:
        for line in locks:
            fields = line.split()
            # Blocked waiters have an extra -> field. flock is independent.
            if fields[1] not in ("POSIX", "OFDLCK"):
                continue
            major, minor, inode = fields[5].split(":")
            if (int(major, 16), int(minor, 16), int(inode)) in identities:
                return True
    return False


def daily_activity():
    # The persistent unattended-upgrades shutdown helper is not a job signal.
    states = subprocess.check_output(
        ["/usr/bin/systemctl", "show", "--property=ActiveState", "--value",
         "apt-daily.service", "apt-daily-upgrade.service"],
        timeout=3, text=True, stderr=subprocess.DEVNULL).split()
    if any(state in ("active", "activating", "reloading", "deactivating") for state in states):
        return True
    return False if len(states) == 2 and set(states) <= {"inactive", "failed"} else None


def fingerprint(path, optional=False):
    try:
        info = os.stat(path)
    except FileNotFoundError:
        if optional:
            return None
        raise
    if not stat.S_ISREG(info.st_mode):
        raise OSError("Expected regular package state")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def indexes(directory, optional=False):
    try:
        entries = os.scandir(directory)
    except FileNotFoundError:
        if optional:
            return None
        raise
    with entries as files:
        return {entry.name: fingerprint(entry.path) for entry in files
                if entry.name != "lock" and not entry.is_dir()}


def observe():
    sample = dict(record_lock=None, daily_service=None)
    with suppress(OSError, ValueError, IndexError):
        sample["record_lock"] = record_lock()
    with suppress(OSError, subprocess.SubprocessError, ValueError):
        sample["daily_service"] = daily_activity()
    state = {}
    for key, read in (
            ("dpkg", lambda: fingerprint("/var/lib/dpkg/status")),
            ("marks", lambda: fingerprint("/var/lib/apt/extended_states", optional=True)),
            ("indexes", lambda: indexes(LISTS)),
            ("esm_indexes", lambda: indexes(ESM_LISTS, optional=True)),
            ("stamp", lambda: fingerprint(STAMP, optional=True))):
        with suppress(OSError):
            state[key] = read()
    return sample, state


def maintenance(before, after):
    first, start = before
    last, end = after
    active = any(value is True for sample in (first, last) for value in sample.values())
    common = start.keys() & end.keys()
    changed = sorted(key for key in common if start[key] != end[key])
    missing = {"dpkg", "marks", "indexes", "esm_indexes", "stamp"} - common
    if first["record_lock"] is None or last["record_lock"] is None:
        missing.add("record_lock")
    return dict(before=first, after=last, activity_observed=active, changed=changed,
                unavailable=sorted(missing), potentially_inconsistent=bool(active or changed or missing))


def collect(system):
    before = observe()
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
    activity = maintenance(before, observe())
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
    if activity["potentially_inconsistent"]:
        gaps.append("Package findings may be inconsistent. Check maintenance evidence.")
        actions.append("Repeat assessment after maintenance ends and package state can be verified.")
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
                maintenance=activity, apt_metadata=metadata, reboot_required=reboot, root=root,
                status="PARTIAL" if gaps else "COMPLETE", recommendations=actions,
                limitations=gaps + [
                    "Maintenance samples can miss activity and do not guarantee an atomic snapshot.",
                    "The 24-hour APT stamp cannot verify each index or ESM freshness.",
                    "Counts overlap. Security indexes can offer newer versions even "
                    "when policy selects another version. A transaction may differ.",
                    "Zeros apply only to loaded indexes. ESM entitlement is unverified."])


if __name__ == "__main__":
    system = json.loads(sys.argv[1])
    if not os.geteuid() or system["host"] != os.uname().nodename:
        sys.exit("Unexpected managed-node identity")
    print(json.dumps(collect(system)))
