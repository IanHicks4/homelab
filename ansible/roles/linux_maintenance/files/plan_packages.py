"""Local, unprivileged Ubuntu preview. No execution or refresh path."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import pwd
import re
import subprocess
import sys
import time

# The existing collector is also streamed standalone to remote assessment targets.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "linux_assessment/files"))
import collect_linux as assessment

ENV = {"LC_ALL": "C", "PATH": "/usr/sbin:/usr/bin:/sbin:/bin"}
COMMAND = ("/usr/bin/apt-get", "--simulate", "--no-remove",
           "-o", "Dir::Cache::pkgcache=", "-o", "Dir::Cache::srcpkgcache=",
           "-o", "Dir::Log::Planner=",
           "-o", "APT::Get::Show-User-Simulation-Note=false",
           "-o", "APT::Get::Show-Upgraded=true", "-o", "quiet=1",
           "-o", "APT::Get::Upgrade-Allow-New=false",
           "-o", "APT::Get::AutomaticRemove=false",
           "-o", "APT::Get::HideAutoRemove=true",
           "-o", "APT::Get::Fix-Broken=false",
           "-o", "APT::Ignore-Hold=false", "upgrade")
POCKETS = {"noble", "noble-updates", "noble-security"}
RISKS = {
    "kernel": ("linux-", "initramfs", "kmod", "dkms"),
    "boot": ("grub", "shim", "systemd", "efiboot", "dracut"),
    "network": ("netplan", "network-manager", "iproute", "iptables", "nftables",
                "ufw", "tailscale", "systemd", "openssh", "libnetplan", "resolvconf"),
    "authentication": ("libpam", "libnss", "passwd", "sudo", "openssh", "sssd", "login"),
    "storage": ("lvm", "mdadm", "cryptsetup", "zfs", "btrfs", "e2fs", "xfs",
                "mount", "util-linux", "libcryptsetup", "multipath", "nfs-", "cifs-"),
    "container_runtime": ("docker", "containerd", "runc", "podman", "lxd", "incus"),
}


def supported():
    uid = os.geteuid()
    release = platform.freedesktop_os_release()
    return (uid != 0 and uid == os.getuid() and pwd.getpwuid(uid).pw_name == "ian"
            and os.uname().nodename == "codex-lab" and platform.machine() == "x86_64"
            and release.get("ID") == "ubuntu" and release.get("VERSION_ID") == "24.04"
            and release.get("VERSION_CODENAME") == "noble")


def configuration_ok(config):
    # Binary-specific settings can make apt-get disagree with libapt clients.
    if any(key.lower().startswith("binary::apt-get::") for key in config.keys()):
        return False
    if (config.find("APT::Solver", "internal") != "internal"
            or config.find("APT::Planner", "internal") != "internal"
            or config.find("APT::Machine-ID", "")
            or config.value_list("APT::Get::Pre-Invoke")
            or config.value_list("APT::Get::Post-Invoke")):
        return False
    for key in ("APT::Get::Always-Include-Phased-Updates", "APT::Get::Never-Include-Phased-Updates",
                "Update-Manager::Always-Include-Phased-Updates",
                "Update-Manager::Never-Include-Phased-Updates", "APT::Get::Allow-Change-Held-Packages",
                "APT::Get::Allow-Downgrades", "APT::Get::ReInstall", "APT::Get::AllowUnauthenticated",
                "APT::Get::Upgrade-Allow-New", "APT::Get::AutomaticRemove", "APT::Ignore-Hold",
                "APT::Get::Fix-Broken", "APT::Get::Fix-Missing", "APT::Get::Purge",
                "APT::Get::Download-Only", "APT::Get::Only-Source", "APT::Get::Trivial-Only"):
        if config.find_b(key):
            return False
    return (config.find_dir("Dir::State::lists").rstrip("/") == assessment.LISTS
            and config.find_file("Dir::State::status") == "/var/lib/dpkg/status"
            and config.find_file("Dir::State::extended_states") == "/var/lib/apt/extended_states")


def origins(version):
    return [dict(origin=o.origin, label=o.label, archive=o.archive, site=o.site,
                 trusted=o.trusted) for o in version.origins
            if not (o.archive == "now" and not o.site)]


def inventory(cache, apt):
    packages = {}
    healthy = cache.broken_count == 0
    # The high-level iterator skips records without versions.
    for raw in cache._cache.packages:
        if raw.inst_state != apt.INSTSTATE_OK or raw.current_state not in (
                apt.CURSTATE_NOT_INSTALLED, apt.CURSTATE_CONFIG_FILES, apt.CURSTATE_INSTALLED):
            healthy = False
        if raw.current_state == apt.CURSTATE_INSTALLED and not raw.current_ver:
            healthy = False
    for package in cache:
        raw = package._pkg
        old = package.installed
        if old is None:
            if raw.current_state not in (apt.CURSTATE_NOT_INSTALLED, apt.CURSTATE_CONFIG_FILES):
                healthy = False
            continue
        if (raw.current_state != apt.CURSTATE_INSTALLED
                or raw.selected_state not in (apt.SELSTATE_INSTALL, apt.SELSTATE_HOLD)):
            healthy = False
        candidate = package.candidate
        require(package.name not in packages)
        packages[package.name] = dict(
            name=package.name, architecture=old.architecture, installed=old.version,
            automatic=package.is_auto_installed, held=raw.selected_state == apt.SELSTATE_HOLD,
            candidate=candidate.version if candidate else None,
            candidate_architecture=candidate.architecture if candidate else None,
            downloadable=bool(candidate and candidate.downloadable),
            origins=origins(candidate) if candidate else [], installed_origins=origins(old))
    return packages, healthy and bool(packages)


def simulate():
    result = subprocess.run(COMMAND, env=ENV, stdin=subprocess.DEVNULL, capture_output=True,
                            timeout=90, check=True, text=True, encoding="utf-8")
    if result.stderr.strip():
        raise ValueError("resolver diagnostics")
    return result.stdout


NAME = r"[a-z0-9][a-z0-9+.-]*(?::[a-z0-9-]+)?"
SUMMARY = re.compile(r"(\d+) upgraded, (\d+) newly installed, (\d+) to remove and (\d+) not upgraded\.")
RECORD = re.compile(rf"(Inst|Conf) ({NAME})(?: \[([^\]]+)\])? "
                    r"\((\S+) (.+?) \[([a-z0-9-]+)\]\)")
SECTIONS = {"The following packages will be upgraded:": "upgrade",
            "The following NEW packages will be installed:": "install",
            "The following packages will be REMOVED:": "remove",
            "The following packages have been kept back:": "kept",
            "The following upgrades have been deferred due to phasing:": "phased"}
PROGRESS = {"Reading package lists...", "Building dependency tree...",
            "Reading state information...", "Calculating upgrade..."}


def require(condition):
    if not condition:
        raise ValueError("inconsistent resolver evidence")


def parse(output):
    """Accept the reviewed C-locale simulation grammar only."""
    summary = section = None
    listed, operations, configured, headings = {}, {}, set(), set()
    for line in output.splitlines():
        if not line.strip():
            continue
        if summary is None:
            if line in PROGRESS:
                require(not headings)
                continue
            if line in SECTIONS:
                section = SECTIONS[line]
                require(section not in headings)
                headings.add(section)
                continue
            if section and line.startswith("  "):
                for name in line.split():
                    require(re.fullmatch(NAME, name) and name not in listed)
                    listed[name] = section
                continue
            match = SUMMARY.fullmatch(line)
            require(match)
            summary = tuple(map(int, match.groups()))
            continue
        removal = re.fullmatch(rf"Remv ({NAME}) \[([^\]]+)\]", line)
        if removal:
            name, old = removal.groups()
            require(name not in operations and listed.get(name) == "remove")
            operations[name] = dict(name=name, action="remove", installed=old)
            continue
        match = RECORD.fullmatch(line)
        require(match)
        kind, name, old, new, source, arch = match.groups()
        if kind == "Conf":
            require(not old and name in operations and name not in configured)
            item = operations[name]
            require((new, source, arch) == (item.get("proposed"), item.get("source"),
                                            item.get("architecture")))
            configured.add(name)
            continue
        action = "upgrade" if old else "install"
        require(name not in operations and listed.get(name) == action)
        require(":" not in name or name.endswith(":" + arch))
        operations[name] = dict(name=name, action=action, installed=old, proposed=new,
                                source=source, architecture=arch)
    require(summary is not None and set(listed.values()) == headings)
    require(set(operations) == {n for n, k in listed.items() if k in ("upgrade", "install", "remove")})
    require(configured == {n for n in operations if listed[n] != "remove"})
    counts = [list(listed.values()).count(k) for k in ("upgrade", "install", "remove")]
    require(summary == (*counts, len(listed) - sum(counts)))
    return operations, listed


def origin_policy(sources):
    if any((o["origin"] or "").startswith("UbuntuESM") for o in sources):
        return "esm"
    if not sources or len({(o["origin"], o["archive"], o["site"]) for o in sources}) != 1:
        return "ambiguous_origin"
    if not all(o["trusted"] and o["site"] and o["origin"] == o["label"] == "Ubuntu"
               and o["archive"] in POCKETS for o in sources):
        return "unapproved_origin"
    return None


def validate(report, packages, output, compare, cache):
    operations, listed = parse(output)
    require(all(name in packages or kind == "install" for name, kind in listed.items()))
    for name, item in operations.items():
        issues = []
        if item["action"] == "install":
            require(name not in packages and name in cache)
            new = cache[name]
            require(new.name == name and new.installed is None and new.candidate)
            item.update(candidate=new.candidate.version, downloadable=new.candidate.downloadable,
                        candidate_architecture=new.candidate.architecture,
                        origins=origins(new.candidate))
            issues.append("new_install")
        else:
            package = packages[name]
            require(package["installed"] == item["installed"])
            require(isinstance(package["automatic"], bool))
            if package["held"]:
                issues.append("held")
            if item["action"] == "remove":
                issues.append("removal")
            else:
                require(item["architecture"] == package["architecture"])
                order = compare(item["proposed"], item["installed"])
                if order <= 0:
                    issues.append("downgrade" if order < 0 else "reinstall")
                if package["installed_origins"] and origin_policy(package["installed_origins"]):
                    issues.append("installed_origin")
            item.update(package)
        if item["action"] != "remove":
            require(item["architecture"] == item["candidate_architecture"])
            require(item["proposed"] == item["candidate"] and item["downloadable"])
            require(item["origins"])
            issue = origin_policy(item["origins"])
            if issue:
                issues.append(issue)
            else:
                archive = item["origins"][0]["archive"]
                require(item["source"] == "Ubuntu:24.04/" + archive)
        item.pop("source", None)
        item["review"] = [risk for risk, prefixes in RISKS.items() if name.startswith(prefixes)]
        item["violations"] = issues
        report["violations"].extend(f"{name}: {reason}" for reason in issues)
        report["operations"].append(item)
    for name, package in packages.items():
        if name in operations:
            continue
        newer = package["candidate"] and compare(package["candidate"], package["installed"]) > 0
        if newer or name in listed:
            report["deferred"].append(dict(package, reason="phased" if listed.get(name) == "phased"
                                           else "unknown"))
    report["resolver"]["validated"] = True


def missing_indexes(cache, packages):
    # libapt can register an empty Packages file. Require actual versions for
    # each installed architecture, including the native one for Architecture: all.
    arches = {p["architecture"] for p in packages.values()}
    arches.discard("all")
    arches.add("amd64")
    missing = {(arch, pocket) for arch in arches for pocket in POCKETS}
    for raw in cache._cache.packages:
        for version in raw.version_list:
            for source, _ in version.file_list:
                if source.origin == "Ubuntu" and source.component == "main":
                    missing.discard((source.architecture, source.archive))
        if not missing:
            break
    return missing


def resolve(report):
    import apt
    import apt_pkg

    apt_pkg.init()
    config = apt_pkg.config
    report["resolver"]["version"] = apt_pkg.VERSION
    if not configuration_ok(config):
        report["gaps"].append("unsupported_apt_configuration")
        return
    for name in ("pkgcache", "srcpkgcache"):
        config.set("Dir::Cache::" + name, "")
    with apt.Cache(memonly=True) as cache:
        packages, healthy = inventory(cache, apt_pkg)
        missing = missing_indexes(cache, packages)
        report["metadata"]["pockets"] = sorted(p for p in POCKETS if ("amd64", p) not in missing)
        report["metadata"]["missing_indexes"] = [f"{arch}/{p}" for arch, p in sorted(missing)]
        report["database"] = dict(healthy=healthy, installed_count=len(packages),
                                  broken_count=cache.broken_count)
        report["held"] = [p for p in packages.values() if p["held"]]
        if missing:
            report["gaps"].append("missing_indexes")
        if not healthy:
            report["gaps"].append("unhealthy_database")
        if not healthy or missing:
            return
        output = simulate()
        report["resolver"]["succeeded"] = True
        validate(report, packages, output, apt_pkg.version_compare, cache)


def readiness():
    try:
        stamp = os.stat(assessment.STAMP).st_mtime
    except OSError:
        stamp = None
    try:
        os.lstat("/run/reboot-required")
        reboot = True
    except FileNotFoundError:
        reboot = False
    except OSError:
        reboot = None
    space = {}
    for path in ("/", "/boot", "/var/cache/apt/archives"):
        try:
            fs = os.statvfs(path)
            space[path] = fs.f_bavail * fs.f_frsize
        except OSError:
            space[path] = None
    return assessment.freshness(stamp, time.time()), reboot, space


def plan():
    report = dict(schema_version=1, host="codex-lab", category="maintenance",
                  timestamp_utc=datetime.now(timezone.utc).isoformat(), mode="conservative_bulk",
                  resolver=dict(version=None, operation="apt-get --simulate --no-remove upgrade",
                                succeeded=None, validated=False), database=None,
                  held=None, deferred=[], operations=[], violations=[], gaps=[],
                  limitations=["Unprivileged APT can miss restricted configuration.",
                               "The 24-hour stamp cannot establish freshness of every index.",
                               "Samples can miss maintenance during planning.",
                               "Available bytes do not establish sufficient space.",
                               "Review flags are heuristics. Service effects are unknown.",
                               "No installation is authorized."])
    before = assessment.observe()
    report["metadata"] = {}
    failure = None
    try:
        resolve(report)
    except subprocess.TimeoutExpired:
        failure = "resolver_timeout"
    except subprocess.CalledProcessError:
        failure = "resolver_failed"
    except ValueError:
        report["gaps"].append("inconsistent_resolver_evidence")
    except (ImportError, OSError, SystemError, RuntimeError, KeyError, AttributeError, TypeError):
        failure = "planning_prerequisite_or_cache_failure"
    freshness, report["reboot_required"], report["available_bytes"] = readiness()
    report["metadata"].update(freshness)
    activity = assessment.maintenance(before, assessment.observe())
    report["maintenance"] = activity
    if activity["potentially_inconsistent"]:
        report["gaps"].append("unstable_or_unverified_package_state")
    if not report["metadata"]["fresh"]:
        report["gaps"].append("unverified_freshness")
    if failure:
        report["gaps"].append(failure)
        report["resolver"]["succeeded"] = False
    valid = report["resolver"]["validated"]
    if not valid:
        report.update(operations=None, deferred=None, violations=None)
    report["transaction"] = ("UNKNOWN" if not valid else
                             "CHANGES" if report["operations"] else "NO_OP")
    report["status"] = "PARTIAL" if report["gaps"] or not valid else "COMPLETE"
    report["policy_eligible"] = not report["violations"] if valid else None
    if failure:
        outcome, advice = "TECHNICAL_FAILURE", "Investigate planner and resolver prerequisites."
    elif report["status"] == "PARTIAL":
        outcome, advice = "INSUFFICIENT_EVIDENCE", "Resolve evidence gaps and repeat the preview."
    elif report["violations"]:
        outcome, advice = "BLOCKED", "Review policy violations. Do not apply this transaction."
    else:
        outcome, advice = "REVIEW_READY", "Review the preview, deferrals and recovery needs."
    report.update(outcome=outcome, recommendations=[advice])
    return report


if __name__ == "__main__":
    os.environ.clear()
    os.environ.update(ENV)
    if not supported():
        sys.exit(1)
    print(json.dumps(plan()))
