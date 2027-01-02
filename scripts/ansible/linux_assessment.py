"""Publish private reports for approved controller, target and category combinations."""

import fcntl
import json
import os
import pwd
import secrets
import stat
import sys
from contextlib import contextmanager, suppress
from enum import IntEnum
from pathlib import Path

DESTINATIONS = {
    # (execution hostname, inventory target, category): (report host, filename stem)
    ("codex-lab", "localhost", "maintenance"): ("codex-lab", "maintenance-latest"),
    ("codex-lab", "localhost", "linux"): ("codex-lab", "latest"),
    ("codex-lab", "localhost", "docker"): ("codex-lab", "docker-latest"),
    ("codex-lab", "localhost", "registry"): ("codex-lab", "registry-latest"),
    ("codex-lab", "localhost", "releases"): ("codex-lab", "releases-latest"),
    ("codex-lab", "automation-lab-01", "linux"): ("automation-lab-01", "latest"),
    ("automation-mgmt-01", "localhost", "linux"): ("automation-mgmt-01", "latest"),
}


class Failure(IntEnum):
    IDENTITY = 20
    ROUTE = 21
    PAYLOAD = 22
    DIRECTORY = 23
    DESTINATION = 24
    STAGING = 25
    REPLACEMENT = 26
    INTERNAL = 27


@contextmanager
def phase(code):
    # Keep the exception types used by direct callers. Only the CLI emits codes.
    try:
        yield
    except (OSError, KeyError, ValueError, TypeError) as error:
        error.publication_failure = code
        raise


def publish(home, target, assessment, markdown, category="linux"):
    """Pin directories by descriptor and stage both files before either rename."""
    with phase(Failure.PAYLOAD):
        if (not isinstance(assessment, dict) or not isinstance(markdown, str)
                or not isinstance(assessment.get("host"), str)):
            raise ValueError("Invalid report")
    with phase(Failure.IDENTITY):
        controller = os.uname().nodename
        uid = os.geteuid()
        if not uid or ((controller == "automation-mgmt-01" or category == "maintenance")
                       and pwd.getpwuid(uid).pw_name != "ian"):
            raise PermissionError("Unexpected publisher account")
    with phase(Failure.ROUTE):
        route = DESTINATIONS.get((controller, target, category))
        if not route:
            raise ValueError("Unsupported assessment destination")
        destination, stem = route
    with phase(Failure.IDENTITY):
        if assessment.get("host") != destination:
            raise ValueError("Mismatched assessment identity")
    with phase(Failure.PAYLOAD):
        if assessment.get("status") not in ("COMPLETE", "PARTIAL"):
            raise ValueError("Cannot publish a failed assessment")
        if category != assessment.get("category", "linux"):
            raise ValueError("Mismatched report category")
        outputs = {stem + ".json": json.dumps(assessment, indent=2) + "\n",
                   stem + ".md": markdown}
    directory = home
    with phase(Failure.DIRECTORY):
        fd = os.open(home, os.O_DIRECTORY | os.O_NOFOLLOW)
    staged = {}
    try:
        with phase(Failure.DIRECTORY):
            for part in (".local", "state", "homelab", "assessments", destination):
                directory /= part
                with suppress(FileExistsError):
                    os.mkdir(part, 0o700, dir_fd=fd)
                child = os.open(part, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                os.close(fd)
                fd = child
                info = os.fstat(fd)
                private = part in ("assessments", destination)
                if (info.st_uid != os.geteuid() or info.st_mode & 0o022
                        or private and stat.S_IMODE(info.st_mode) != 0o700):
                    raise PermissionError("Unsafe report directory")

            fcntl.flock(fd, fcntl.LOCK_EX)
        for name, content in outputs.items():
            with phase(Failure.DESTINATION):
                with suppress(FileNotFoundError):
                    info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                            or info.st_uid != os.geteuid()):
                        raise PermissionError("Unsafe report destination")
            with phase(Failure.STAGING):
                temp = "." + secrets.token_hex(16)
                handle = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=fd)
                staged[name] = temp
                with os.fdopen(handle, "w", encoding="utf-8") as stream:
                    stream.write(content)
                    stream.flush()
                    os.fsync(stream.fileno())
        with phase(Failure.REPLACEMENT):
            for name, temp in staged.items():
                os.replace(temp, name, src_dir_fd=fd, dst_dir_fd=fd)
        return directory
    finally:
        for temp in staged.values():
            with suppress(FileNotFoundError):
                os.unlink(temp, dir_fd=fd)
        os.close(fd)


def account_home():
    uid = os.geteuid()
    home = Path(pwd.getpwuid(uid).pw_dir)
    if home.resolve() != home or home.stat().st_uid != uid:
        raise PermissionError("Unsafe account home")
    return home


def main():
    try:
        with phase(Failure.ROUTE):
            if len(sys.argv) not in (2, 3):
                raise ValueError("Invalid route")
        with phase(Failure.PAYLOAD):
            payload = json.load(sys.stdin)
            assessment, markdown = payload["assessment"], payload["markdown"]
        with phase(Failure.DIRECTORY):
            home = account_home()
        print(publish(home, sys.argv[1], assessment, markdown, *sys.argv[2:]))
        return 0
    except Exception as error:
        return getattr(error, "publication_failure", Failure.INTERNAL)


if __name__ == "__main__":
    sys.exit(main())
