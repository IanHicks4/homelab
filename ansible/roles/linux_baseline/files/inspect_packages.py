"""Report only confirmed missing packages from the existing system cache."""

import json
import os
import sys


def missing_packages(cache, names, apt_pkg):
    missing = []
    for name in dict.fromkeys(names):
        try:
            package = cache[name]
        except KeyError:
            raise SystemExit(f"{name}: unknown package, check name and indexes") from None

        # The high-level is_installed only checks for a current version.
        raw = package._pkg
        if raw.inst_state != apt_pkg.INSTSTATE_OK:
            raise SystemExit(f"{name}: inspect dpkg error flags before continuing")
        if raw.current_state == apt_pkg.CURSTATE_INSTALLED and package.installed is not None:
            if raw.selected_state not in (apt_pkg.SELSTATE_INSTALL, apt_pkg.SELSTATE_HOLD):
                raise SystemExit(f"{name}: unexpected installed selection, review dpkg status")
            continue
        if raw.current_state != apt_pkg.CURSTATE_NOT_INSTALLED or package.installed is not None:
            raise SystemExit(f"{name}: incomplete or inconsistent dpkg state, review status")
        if raw.selected_state != apt_pkg.SELSTATE_UNKNOWN:
            raise SystemExit(f"{name}: unexpected dpkg selection, review status")
        candidate = package.candidate
        if candidate is None or not candidate.downloadable:
            raise SystemExit(f"{name}: no downloadable candidate, check indexes and policy")
        missing.append(name)
    return missing


def main():
    import apt
    import apt_pkg

    apt_pkg.init()
    lists = apt_pkg.config.find_dir("Dir::State::Lists")
    if not any("_Packages" in name for name in os.listdir(lists)):
        raise SystemExit("Existing APT package indexes required")
    status = apt_pkg.config.find_file("Dir::State::status")
    with open(status, "rb") as stream:
        if not stream.read(1):
            raise SystemExit("Empty dpkg status file, verify the package database")
    with apt.Cache(memonly=True) as cache:
        if cache.broken_count:
            raise SystemExit("Broken dependencies, review package state before continuing")
        missing = missing_packages(cache, json.loads(sys.argv[1]), apt_pkg)
    print(json.dumps({"missing": missing}))


if __name__ == "__main__":
    main()
