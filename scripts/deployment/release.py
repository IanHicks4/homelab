#!/usr/bin/python3
"""Stage and promote a reviewed backup runtime, without installing units."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path

SHA = r"[0-9a-f]{40}"
PATH = "/usr/sbin:/usr/bin:/sbin:/bin"
ENV = {"PATH": PATH, "LC_ALL": "C", "TZ": "UTC"}
FILES = (
    "scripts/deployment/release.py", "scripts/deployment/backup-launcher.py",
    "scripts/deployment/schedule.py",
    "scripts/backups/backup-vault.sh", "scripts/backups/backup-immich.sh",
    "scripts/backups/backup-paperless.sh", "scripts/backups/backup-restic.sh",
    "scripts/backups/maintain-restic.sh", "scripts/backups/lib/backup-common.sh",
    "scripts/monitoring/backup-status.py", "scripts/monitoring/backup_evidence.py",
)
MANIFEST = "release.json"


def require(predicate):
    if not predicate:
        raise ValueError("invalid deployment input")


def config_path(value):
    require(isinstance(value, str) and re.fullmatch(r"/[A-Za-z0-9_./-]*", value))
    path = Path(value)
    require(str(path) == value and ".." not in path.parts and not value.startswith("//"))
    return path


def trusted(path, mode=None, directory=True):
    path = config_path(str(path))
    require(path.resolve(strict=True) == path)
    for folder in (path if directory else path.parent, * (path if directory else path.parent).parents):
        info = folder.lstat()
        require(stat.S_ISDIR(info.st_mode) and info.st_uid in (0, os.geteuid()))
        if info.st_mode & 0o022:
            require(folder != path and info.st_uid == 0 and info.st_mode & stat.S_ISVTX)
    info = path.lstat()
    require(info.st_uid == os.geteuid())
    if not directory:
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and not info.st_mode & 0o022)
    if mode is not None:
        require(stat.S_IMODE(info.st_mode) == mode)
    return path


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result)
        result[key] = value
    return result


def read_json(path, mode=None):
    p = trusted(path, mode, directory=False)
    require(p.stat().st_size <= 65536)
    return json.loads(p.read_text(encoding="utf-8"), object_pairs_hook=unique)


def atomic_json(path, value):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, prefix=".scheduler-",
                                     encoding="ascii", delete=False) as out:
        tmp = Path(out.name)
        try:
            json.dump(value, out, sort_keys=True, allow_nan=False)
            out.write("\n")
            out.flush()
            os.fsync(out.fileno())
            os.replace(tmp, path)
            sync_dir(path.parent)
        finally:
            tmp.unlink(missing_ok=True)


def sync_dir(path):
    fd = os.open(path, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextmanager
def lock(folder, name, exclusive):
    trusted(folder, 0o700)
    fd = os.open(folder / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        require(info.st_uid == os.geteuid() and stat.S_ISREG(info.st_mode)
                and stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1)
        fcntl.flock(fd, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        yield fd
    finally:
        os.close(fd)


def git_bytes(repo, *args):
    return subprocess.check_output(
        ["/usr/bin/git", "--no-pager", "-c", f"safe.directory={repo}", "-C", str(repo), *args],
        env={**ENV, "GIT_NO_REPLACE_OBJECTS": "1", "GIT_CONFIG_NOSYSTEM": "1",
             "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_TERMINAL_PROMPT": "0"},
        stderr=subprocess.DEVNULL, timeout=30)


def verified_object(repo, kind, oid):
    require(re.fullmatch(SHA, oid))
    contents = git_bytes(repo, "cat-file", kind, oid)
    digest = hashlib.sha1(f"{kind} {len(contents)}\0".encode() + contents).hexdigest()
    require(digest == oid)
    return contents


def package(repo, commit):
    root = verified_object(repo, "commit", commit).splitlines()[0].decode()
    require(re.fullmatch("tree " + SHA, root))
    trees = {(): root.split()[1]}
    verified_object(repo, "tree", trees[()])
    files = {}
    for name in FILES:
        parts = Path(name).parts
        for index, part in enumerate(parts):
            if parts[:index + 1] in trees:
                continue
            data = git_bytes(repo, "ls-tree", trees[parts[:index]], "--", part).decode().strip()
            metadata, found = data.split("\t")
            mode, kind, oid = metadata.split()
            require(found == part)
            if index < len(parts) - 1:
                require(mode == "040000" and kind == "tree")
                verified_object(repo, kind, oid)
                trees[parts[:index + 1]] = oid
            else:
                require(mode in ("100755", "100644") and kind == "blob")
                body = verified_object(repo, kind, oid)
                require(len(body) <= 1024 * 1024)
                files[name] = (int(mode[-3:], 8), body)
    return files


def manifest(commit, files):
    return {"commit": commit, "files": {
        name: {"mode": mode, "sha256": hashlib.sha256(content).hexdigest()}
        for name, (mode, content) in files.items()}}


def verify(root, commit, expected=None):
    trusted(root, 0o755)
    record = read_json(root / MANIFEST, 0o644)
    require(record.keys() == {"commit", "files"} and record["commit"] == commit
            and set(record["files"]) == set(FILES))
    if expected is not None:
        require(record == expected)
    directories = {str(parent) for file in FILES for parent in Path(file).parents if parent != Path(".")}
    seen = set()
    for path in root.rglob("*"):
        relative = str(path.relative_to(root))
        seen.add(relative)
        if relative in directories:
            trusted(path, 0o755)
        elif relative != MANIFEST:
            require(relative in record["files"])
            info = record["files"][relative]
            require(info["mode"] in (0o644, 0o755))
            trusted(path, info["mode"], directory=False)
            require(hashlib.sha256(path.read_bytes()).hexdigest() == info["sha256"])
    require(seen == directories | set(FILES) | {MANIFEST})


def active(root):
    pointer = root / "current"
    info = pointer.lstat()
    target = os.readlink(pointer)
    require(info.st_uid == os.geteuid() and re.fullmatch("releases/" + SHA, target))
    release = root / target
    verify(release, release.name)
    # The pointer generation changes on each promotion, including rollback.
    return release, f"{info.st_ino}:{info.st_ctime_ns}"


def install(root, commit, files, command):
    releases = trusted(root / "releases", 0o755)
    final = releases / commit
    expected = manifest(commit, files)
    if command == "plan":
        if os.path.lexists(final):
            verify(final, commit, expected)
        print(f"commit={commit} runtime_files={len(files)} action=plan")
        return
    if command == "stage" and not os.path.lexists(final):
        stage = Path(tempfile.mkdtemp(prefix=".release-", dir=releases))
        try:
            stage.chmod(0o755)
            for name, (mode, body) in files.items():
                output = stage / name
                output.parent.mkdir(parents=True, exist_ok=True)
                for parent in output.parents:
                    if parent == stage:
                        break
                    parent.chmod(0o755)
                output.write_bytes(body)
                output.chmod(mode)
            (stage / MANIFEST).write_text(json.dumps(expected, sort_keys=True) + "\n")
            (stage / MANIFEST).chmod(0o644)
            verify(stage, commit, expected)
            for dirpath, _, names in os.walk(stage, topdown=False):
                for name in names:
                    with open(Path(dirpath) / name, "rb") as staged:
                        os.fsync(staged.fileno())
                sync_dir(dirpath)
            os.rename(stage, final)
            sync_dir(releases)
        finally:
            if stage.exists():
                shutil.rmtree(stage)
    verify(final, commit, expected)
    if command == "promote":
        if os.path.lexists(root / "current"):
            active(root)
        pending = root / (".current-" + uuid.uuid4().hex)
        pending.symlink_to("releases/" + commit)
        try:
            os.replace(pending, root / "current")
            sync_dir(root)
        finally:
            pending.unlink(missing_ok=True)
    print(f"commit={commit} action={command}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("plan", "stage", "promote"))
    parser.add_argument("--repo", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--root", default="/opt/homelab")
    parser.add_argument("--locks", default="/var/lib/homelab/locks")
    args = parser.parse_args()
    root = trusted(args.root, 0o755)
    files = package(config_path(args.repo), args.commit)
    if args.command == "plan":
        install(root, args.commit, files, args.command)
    else:
        with lock(config_path(args.locks), "deployment.lock", exclusive=True):
            install(root, args.commit, files, args.command)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError):
        sys.exit("backup-release: invalid input, busy deployment lock or verification failed")
