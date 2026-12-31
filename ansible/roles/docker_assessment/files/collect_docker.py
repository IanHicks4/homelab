"""Read selected local Docker fields only. Never pass metadata to a shell."""

from collections import Counter
from datetime import datetime, timezone
import grp
import json
import os
import re
import stat
import subprocess
import sys

SOCKET = "/var/run/docker.sock"
CLI = ["/usr/bin/docker", "--host", "unix://" + SOCKET]
DIGEST = r"sha256:[0-9a-f]{64}"
STATES = ("running", "exited", "created", "paused", "restarting", "removing", "dead", "other")
HEALTH = ("healthy", "unhealthy", "starting", "none", "unknown")


def preflight():
    socket = os.lstat(SOCKET)
    if (os.uname().nodename != "codex-lab" or not os.geteuid()
            or any(key.startswith("DOCKER_") for key in os.environ)
            or not stat.S_ISSOCK(socket.st_mode) or socket.st_uid != 0
            or socket.st_gid != grp.getgrnam("docker").gr_gid
            or stat.S_IMODE(socket.st_mode) != 0o660
            or not os.access(SOCKET, os.R_OK | os.W_OK)):
        raise PermissionError("Unexpected Docker execution context")


def classify(ref):
    if re.fullmatch(DIGEST, ref) or re.fullmatch(r"[0-9a-f]{64}", ref):
        return "image_id"
    if not ref or not re.fullmatch(r"[a-zA-Z0-9./_:@+-]+", ref):
        return "unknown"
    if "@" in ref:
        return "digest_pinned" if re.fullmatch(DIGEST, ref.split("@", 1)[1]) else "unknown"
    leaf = ref.rsplit("/", 1)[-1]
    if ":" not in leaf:
        return "implicit_latest"
    tag = leaf.split(":", 1)[1]
    if tag in ("latest", "release"):
        return "floating"
    if re.fullmatch(r"v?\d+", tag):
        return "major"
    if re.fullmatch(r"v?\d+\.\d+(-alpine)?", tag):
        return "version_family"
    if re.fullmatch(r"v?\d+\.\d+\.\d+", tag):
        return "explicit_version"
    return "unknown"


def tag_key(ref):
    if classify(ref) in ("image_id", "digest_pinned") or "@" in ref:
        return None
    ref = ref.removeprefix("docker.io/")
    if "/" not in ref:
        ref = "library/" + ref
    return ref if ":" in ref.rsplit("/", 1)[-1] else ref + ":latest"


def cli(*args):
    result = subprocess.run(CLI + list(args), stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True, timeout=30)
    if result.returncode:
        raise RuntimeError("Docker query failed")
    return result.stdout.strip()


def fields(*args, spec):
    # Each expression emits one JSON scalar or an explicitly selected array.
    fmt = "[" + ",".join("{{" + expr + "}}" for expr in spec.values()) + "]"
    values = json.loads(cli(*args, "--format", fmt))
    return dict(zip(spec, values, strict=True))


def label(key):
    return 'if index .Config "Labels"}}{{json (index .Config.Labels "' + key + '")}}{{else}}null{{end'


CONTAINER = {
    "id": "json .Id", "name": "json .Name", "reference": "json .Config.Image",
    "image_id": "json .Image", "state": "json .State.Status",
    "health": 'if index .State "Health"}}{{json .State.Health.Status}}{{else}}null{{end',
    "has_check": ('if and (index .Config "Healthcheck") (index .Config.Healthcheck "Test") '
                  '(ne (index .Config.Healthcheck.Test 0) "NONE")}}true{{else}}false{{end'),
    "restarts": "json .RestartCount", "restart_policy": "json .HostConfig.RestartPolicy.Name",
    "created": "json .Created", "started": "json .State.StartedAt",
    "project": label("com.docker.compose.project"), "service": label("com.docker.compose.service"),
    "version": label("org.opencontainers.image.version"),
    "revision": label("org.opencontainers.image.revision"),
}
IMAGE = {
    "id": "json .Id", "tags": 'json (index . "RepoTags")', "digests": 'json (index . "RepoDigests")',
    "created": "json .Created", "os": "json .Os", "architecture": "json .Architecture",
    "size_bytes": "json .Size", "version": label("org.opencontainers.image.version"),
    "revision": label("org.opencontainers.image.revision"),
}


def ids(kind, *filters):
    values = set(cli(kind, "ls", "--all", "--quiet", "--no-trunc", *filters).splitlines())
    pattern = DIGEST if kind == "image" else r"[0-9a-f]{64}"
    if any(not re.fullmatch(pattern, value) for value in values):
        raise ValueError("Unexpected object identifier")
    return values


def inspect(kind, selected, gaps):
    rows = []
    for key in sorted(selected):
        try:
            row = fields(kind, "inspect", key, spec=IMAGE if kind == "image" else CONTAINER)
        except RuntimeError:
            if key in ids(kind):
                raise
            gaps.append(f"A listed {kind} disappeared before inspection.")
            continue
        if row["id"] != key:
            raise ValueError("Unexpected object identity")
        for field in ("project", "service", "version", "revision"):
            if field in row:
                value = row[field]
                if value and not re.fullmatch(r"[A-Za-z0-9_.:+-]{1,128}", value):
                    gaps.append("An unsupported label value was omitted.")
                    value = None
                row[field] = value or None
        rows.append(row)
    return rows


def tally(rows, field, keys):
    counts = Counter(row[field] for row in rows)
    return {key: counts[key] for key in keys}


def inventory():
    engine = fields("info", spec={"host": "json .Name", "driver": "json .Driver"})
    if engine.pop("host") != "codex-lab":
        raise RuntimeError("Unexpected daemon")
    engine.update(fields("version", spec={
        "client": "json .Client.Version", "server": "json .Server.Version",
        "api": "json .Server.APIVersion", "os": "json .Server.Os", "architecture": "json .Server.Arch"}))
    gaps = []
    try:
        engine["compose"] = cli("compose", "version", "--short") or None
    except RuntimeError:
        engine["compose"] = None
    if not all(engine[key] for key in ("server", "client", "api", "os", "architecture", "driver")):
        gaps.append("Engine metadata incomplete.")
    if not engine["compose"]:
        gaps.append("Compose version unavailable.")

    selected = ids("container")
    local = ids("image")
    dangling = ids("image", "--filter", "dangling=true")
    containers = inspect("container", selected, gaps)
    images = inspect("image", local, gaps)
    if selected != ids("container") or local != ids("image") or not dangling <= local:
        gaps.append("Docker inventory changed during collection.")

    by_id = {image["id"]: image for image in images}
    tags = {}
    for image in images:
        image["containers"] = []
        image["dangling"] = image["id"] in dangling
        for field in ("tags", "digests"):
            image[field] = sorted(set(image[field] or []))
        for tag in image["tags"]:
            tags[tag_key(tag)] = image["id"]

    for row in containers:
        row["name"] = row["name"].removeprefix("/")
        if row["started"] and row["started"].startswith("0001-"):
            row["started"] = None
        if row["state"] not in STATES:
            row["state"] = "other"
        if not row["health"]:
            row["health"] = "unknown" if row["has_check"] else "none"
        if row["health"] not in HEALTH:
            row["health"] = "unknown"
        if row["health"] == "unknown":
            gaps.append("A configured health check has no usable status.")
        ref = row["reference"]
        row["style"] = classify(ref)
        current = tags.get(tag_key(ref)) if tag_key(ref) else None
        row["tag_moved"] = current != row["image_id"] if current else None
        image = by_id.get(row["image_id"])
        if image:
            image["containers"].append(row["id"])
            for field in ("version", "revision"):
                row[field] = row[field] or image[field]
        else:
            gaps.append("A container image was absent from the inspected image set.")

    states = tally(containers, "state", STATES)
    health = tally(containers, "health", HEALTH)
    styles = Counter(row["style"] for row in containers)
    counts = dict(containers=len(containers), images=len(images), states=states, health=health,
                  stopped=states["exited"], styles=dict(sorted(styles.items())),
                  floating=styles["floating"] + styles["implicit_latest"],
                  moved=sum(r["tag_moved"] is True for r in containers),
                  with_restarts=sum(r["restarts"] > 0 for r in containers),
                  dangling=sum(i["dangling"] for i in images),
                  unassociated_non_dangling=sum(not i["containers"] and not i["dangling"]
                                               for i in images) if len(containers) == len(selected) else None)
    actions = []
    if gaps:
        actions.append("Verify incomplete evidence before relying on inventory counts.")
    if health["unhealthy"] or states["restarting"]:
        actions.append("Investigate unhealthy or restarting containers against expected behavior.")
    if counts["moved"]:
        actions.append("Compare moved local tags with the intended deployment.")
    if not actions:
        actions.append("Use this inventory as a baseline for a separately approved registry review.")
    return dict(schema_version=1, category="docker", host="codex-lab",
                timestamp_utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                engine=engine, containers=containers, images=images, counts=counts,
                status="PARTIAL" if gaps else "COMPLETE", updates="NOT_ASSESSED",
                vulnerabilities="NOT_ASSESSED", recommendations=actions,
                limitations=sorted(set(gaps)) + [
                    "Counts describe inspected objects in a non-atomic local snapshot.",
                    "Upstream updates and vulnerability applicability were not assessed."])


if __name__ == "__main__":
    try:
        preflight()
        print(json.dumps(inventory()))
    except (OSError, KeyError, ValueError, TypeError, RuntimeError, subprocess.TimeoutExpired):
        sys.exit("FAILED - check local Docker prerequisites and inventory access")
