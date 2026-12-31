"""Publish private reports on the controller for the two reviewed targets."""

import fcntl
import json
import os
import pwd
import secrets
import stat
import sys
from contextlib import suppress
from pathlib import Path

DESTINATIONS = {"localhost": "codex-lab", "automation-lab-01": "automation-lab-01"}


def publish(home, target, assessment, markdown, category="linux"):
    """Pin directories by descriptor and stage both files before either rename."""
    destination = DESTINATIONS.get(target)
    if not destination or assessment.get("host") != destination:
        raise ValueError("Unknown target or mismatched assessment identity")
    if assessment.get("status") not in ("COMPLETE", "PARTIAL"):
        raise ValueError("Cannot publish a failed assessment")
    if category != assessment.get("category", "linux"):
        raise ValueError("Mismatched report category")
    if category == "docker" and target == "localhost":
        stem = "docker-latest"
    elif category == "registry" and target == "localhost":
        stem = "registry-latest"
    elif category == "releases" and target == "localhost":
        stem = "releases-latest"
    elif category == "linux":
        stem = "latest"
    else:
        raise ValueError("Unsupported assessment destination")
    outputs = {stem + ".json": json.dumps(assessment, indent=2) + "\n",
               stem + ".md": markdown}
    directory = home
    fd = os.open(home, os.O_DIRECTORY | os.O_NOFOLLOW)
    staged = {}
    try:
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
    home = Path(pwd.getpwuid(uid).pw_dir)
    if home.resolve() != home or home.stat().st_uid != uid:
        sys.exit("Unsafe account home")
    print(publish(home, sys.argv[1], payload["assessment"], payload["markdown"], *sys.argv[2:]))
