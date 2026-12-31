"""Assess three reviewed references against historical Docker inventory."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess
import sys
import tempfile

APPROVED = (
    "docker.io/library/hello-world:latest",
    "ghcr.io/immich-app/immich-server:v4.0.1",
    "lscr.io/linuxserver/sonarr:latest",
)
PLATFORM = "linux/amd64"
SHA = r"sha256:[a-f0-9]{64}"
LIMIT = 4 * 1024 * 1024
INDEX = {"application/vnd.oci.image.index.v1+json",
         "application/vnd.docker.distribution.manifest.list.v2+json"}
MANIFEST = {"application/vnd.oci.image.manifest.v1+json",
            "application/vnd.docker.distribution.manifest.v2+json"}
CONFIG = {"application/vnd.oci.image.config.v1+json",
          "application/vnd.docker.container.image.v1+json"}
BLOCK = ("Redirect and token-realm restrictions could not be verified for this Buildx CLI. "
         "No registry requests were sent.")


def require(condition):
    if not condition:
        raise ValueError("Invalid assessment evidence")


def normalize(ref):
    """Parse a conservative subset of Docker names without guessing aliases."""
    require(isinstance(ref, str) and 0 < len(ref) <= 512)
    name, at, digest = ref.partition("@")
    require(not at or re.fullmatch(SHA, digest))
    require(not re.fullmatch(SHA, name) and not re.fullmatch("[a-f0-9]{64}", name))
    parts = name.split("/")
    leaf, colon, tag = parts[-1].partition(":")
    require(not colon or re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", tag))
    parts[-1] = leaf
    host = "docker.io"
    if len(parts) > 1 and ("." in parts[0] or ":" in parts[0] or parts[0] == "localhost"):
        host = parts.pop(0)
        domain, sep, port = host.partition(":")
        require(all(re.fullmatch("[a-z0-9]+(-[a-z0-9]+)*", x) for x in domain.split(".")))
        require(not sep or (re.fullmatch("[1-9][0-9]{0,4}", port) and int(port) <= 65535))
    require(all(re.fullmatch(r"[a-z0-9]+([._-][a-z0-9]+)*", x) for x in parts))
    if host == "docker.io" and len(parts) == 1:
        parts.insert(0, "library")
    suffix = ":" + tag if colon else ("" if at else ":latest")
    return "/".join([host, *parts]) + suffix + at + digest


def read_source(home):
    """Open each directory relative to its pinned parent. Refuse links and FIFOs."""
    require(home.is_absolute() and home.resolve() == home)
    flags = os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(home, flags)
    try:
        for part in ("", ".local", "state", "homelab", "assessments", "codex-lab"):
            if part:
                child = os.open(part, flags, dir_fd=fd)
                os.close(fd)
                fd = child
            info = os.fstat(fd)
            require(info.st_uid == os.geteuid() and not info.st_mode & 0o022)
            if part in ("assessments", "codex-lab"):
                require(stat.S_IMODE(info.st_mode) == 0o700)
        source = os.open("docker-latest.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                         dir_fd=fd)
        with os.fdopen(source, "rb") as stream:
            info = os.fstat(source)
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                    and info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == 0o600)
            return decode(stream.read(LIMIT + 1))
    finally:
        os.close(fd)


def decode(data):
    require(len(data) <= LIMIT)
    result = json.loads(data)
    require(isinstance(result, dict))
    return result


def baselines(source, now):
    require(type(source["schema_version"]) is int and source["schema_version"] == 1
            and source["host"] == "codex-lab" and source["category"] == "docker"
            and source["status"] in ("COMPLETE", "PARTIAL"))
    observed = datetime.strptime(source["timestamp_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    require(observed <= now and observed.strftime("%Y-%m-%dT%H:%M:%SZ") == source["timestamp_utc"])
    for field in ("containers", "images"):
        require(isinstance(source[field], list) and type(source["counts"][field]) is int
                and len(source[field]) == source["counts"][field])
    images = {}
    for image in source["images"]:
        key = image["id"]
        require(re.fullmatch(SHA, key) and key not in images)
        require(isinstance(image["digests"], list) and isinstance(image["containers"], list))
        require(all(re.fullmatch("[a-f0-9]{64}", cid) for cid in image["containers"]))
        for item in image["digests"]:
            require(isinstance(item, str) and "@" in item)
            repo, digest = item.split("@", 1)
            require(":" not in repo.rsplit("/", 1)[-1] and re.fullmatch(SHA, digest))
        require(all(isinstance(image[x], str) and image[x] for x in ("os", "architecture")))
        images[key] = image

    local = {ref: [] for ref in APPROVED}
    seen = set()
    for row in source["containers"]:
        cid, key = row["id"], row["image_id"]
        require(re.fullmatch("[0-9a-f]{64}", cid) and cid not in seen and re.fullmatch(SHA, key))
        seen.add(cid)
        require(isinstance(row["reference"], str) and row["reference"])
        try:
            ref = normalize(row["reference"])
        except ValueError:
            continue  # Bare image IDs and unsupported names cannot authorize a query.
        if ref not in local:
            continue
        image = images.get(key)
        require(image is not None or source["status"] == "PARTIAL")
        digests = set()
        if image:
            require(cid in image["containers"])
            for item in image["digests"]:
                try:
                    repo, digest = normalize(item).split("@")
                except ValueError:
                    continue
                if repo == ref.rsplit(":", 1)[0]:
                    digests.add(digest)
        local[ref].append(dict(container_id=cid, image_id=key,
                               platform=image["os"] + "/" + image["architecture"] if image else None,
                               repository_digests=sorted(digests)))
    return local, int((now - observed).total_seconds())


def probe():
    # Empty PATH prevents Docker's automatic pass/secretservice helper discovery.
    with tempfile.TemporaryDirectory() as root:
        env = dict(HOME=root, DOCKER_CONFIG=root, BUILDX_CONFIG=root, PATH=root)
        cli = ["/usr/bin/docker", "--host", "unix:///var/run/docker.sock", "buildx"]

        def output(*args):
            return subprocess.run(cli + list(args), env=env, cwd=root, timeout=10,
                                  check=True, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, text=True).stdout

        version = output("version").split()[1]
        require(re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", version))
        help_text = output("imagetools", "inspect", "--help")
        require("--raw" in help_text and "--format" in help_text)
        return version


class QueryError(Exception):
    """Only fixed classifications are surfaced in the reports."""


def platform_descriptor(doc):
    matches = set()
    require(isinstance(doc["manifests"], list))
    for desc in doc["manifests"]:
        platform = desc.get("platform") or {}
        if (platform.get("os"), platform.get("architecture")) != ("linux", "amd64"):
            continue
        if (platform.get("variant") or platform.get("os.version") or platform.get("os.features")
                or desc.get("artifactType") or desc.get("annotations", {}).get("vnd.docker.reference.type")
                or desc.get("annotations", {}).get("vnd.docker.reference.digest")
                or desc.get("mediaType") not in MANIFEST):
            continue
        require(re.fullmatch(SHA, desc["digest"]))
        matches.add(desc["digest"])
    if len(matches) != 1:
        raise QueryError("PLATFORM_UNAVAILABLE")
    return matches.pop()


def resolve(ref, inspect):
    """Interpret bounded Buildx output. The caller must enforce transport policy."""
    require(ref in APPROVED)
    # Resolve once by tag, then request immutable content only in this repository.
    summary = inspect("--format", "{{.Manifest}}", ref)
    require(len(summary) <= LIMIT)
    digests = re.findall(rb"^Digest:[ \t]+(sha256:[a-f0-9]{64})[ \t]*$", summary, re.M)
    require(len(digests) == 1)
    root = digests[0].decode()
    repo = ref.rsplit(":", 1)[0]

    def manifest(digest):
        doc = decode(inspect("--raw", repo + "@" + digest))
        require(doc["schemaVersion"] == 2)
        if doc.get("artifactType") or doc.get("subject"):
            raise QueryError("UNSUPPORTED")
        return doc

    doc = manifest(root)
    media = doc["mediaType"]
    selected = None
    if media in INDEX:
        selected = platform_descriptor(doc)
        doc = manifest(selected)
    if doc["mediaType"] not in MANIFEST or doc["config"]["mediaType"] not in CONFIG:
        raise QueryError("UNSUPPORTED")
    require(isinstance(doc["layers"], list) and re.fullmatch(SHA, doc["config"]["digest"]))
    # A standalone manifest does not itself assert OS/architecture.
    return dict(media_type=media, root_digest=root, manifest_digest=selected or root,
                platform=PLATFORM if selected else None, config_digest=doc["config"]["digest"])


def compare(ref, local, upstream, prior=None):
    if "@" in ref:
        return "DIGEST_PINNED", "Configured by digest"
    if not local:
        return "NO_LOCAL_BASELINE", "No matching inventory reference"
    identities = {d for entry in local for d in entry["repository_digests"]}
    if (len(identities) != 1 or any(e["platform"] != PLATFORM or not e["repository_digests"]
                                   for e in local)):
        return "UNKNOWN", "Missing or ambiguous repository or platform evidence"
    old = identities.pop()
    if old == upstream["root_digest"]:
        return "MATCH", "Same repository descriptor digest"
    if upstream["platform"] != PLATFORM:
        return "UNKNOWN", "Standalone manifest platform unverified"
    if old == upstream["manifest_digest"]:
        return "MATCH", "Repository digest matches selected platform manifest"
    # Schema v1 Docker inventories do not identify the prior descriptor type.
    if not prior or prior["root_digest"] != old:
        return "UNKNOWN", "Prior descriptor type and platform manifest unverified"
    if prior["media_type"] in MANIFEST and prior.get("platform") == PLATFORM:
        if prior.get("manifest_digest") != old:
            return "UNKNOWN", "Inconsistent prior manifest evidence"
        return "CONTENT_CHANGED", "Prior repository manifest and current platform manifest differ"
    if prior["media_type"] not in INDEX:
        return "UNKNOWN", "Prior descriptor type and platform manifest unverified"
    if prior.get("platform") != PLATFORM or not prior.get("manifest_digest"):
        return "INDEX_CHANGED_PLATFORM_UNKNOWN", "Different indexes without prior platform evidence"
    require(re.fullmatch(SHA, prior["manifest_digest"]))
    if prior["manifest_digest"] == upstream["manifest_digest"]:
        return "INDEX_CHANGED_PLATFORM_MATCH", "Same platform manifest across different indexes"
    return "CONTENT_CHANGED", "Different verified linux/amd64 manifest digests"


def query(ref, inspect):
    if inspect is None:
        return "NOT_ASSESSED", None
    try:
        return "SUCCESS", resolve(ref, inspect)
    except QueryError as exc:
        return exc.args[0], None
    except subprocess.TimeoutExpired:
        return "UNREACHABLE", None
    except subprocess.CalledProcessError as exc:
        message = (exc.stderr or b"").lower()
        if isinstance(message, str):
            message = message.encode()
        for marker, outcome in ((b"429", "RATE_LIMITED"), (b"too many requests", "RATE_LIMITED"),
                                (b"401", "AUTH_REQUIRED"), (b"403", "AUTH_REQUIRED"),
                                (b"404", "NOT_FOUND"), (b"unauthorized", "AUTH_REQUIRED"),
                                (b"denied", "AUTH_REQUIRED"), (b"not found", "NOT_FOUND")):
            if marker in message:
                return outcome, None
        return "ERROR", None
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError, OSError):
        return "ERROR", None


def assess(source, now, version, inspect=None):
    local, age = baselines(source, now)
    findings = []
    gaps = []
    if source["status"] == "PARTIAL":
        gaps.append("Source inventory is partial. Missing observations cannot establish absence.")
    if inspect is None:
        gaps.append(BLOCK)
    for ref, entries in local.items():
        outcome, upstream = query(ref, inspect)
        if upstream:
            result, basis = compare(ref, entries, upstream)
        else:
            result = "UNKNOWN" if entries else "NO_LOCAL_BASELINE"
            basis = "No upstream evidence" if entries else "No matching inventory reference"
        if outcome not in ("SUCCESS", "NOT_ASSESSED"):
            gaps.append(ref + " query: " + outcome)
        if result == "UNKNOWN" and upstream:
            gaps.append(ref + ": " + basis)
        registry, path = ref.split("/", 1)
        repo, tag = path.rsplit(":", 1)
        findings.append(dict(reference=ref, registry=registry, repository=repo, tag=tag,
                             purpose="inventory" if entries else "compatibility",
                             local=entries, upstream=upstream, query=outcome,
                             observed_utc=datetime.now(timezone.utc).isoformat() if upstream else None,
                             comparison=result, basis=basis))
    success = sum(f["query"] == "SUCCESS" for f in findings)
    comparable = sum(f["comparison"] in ("MATCH", "CONTENT_CHANGED", "INDEX_CHANGED_PLATFORM_MATCH")
                     for f in findings)
    actions = []
    if inspect is None:
        actions.append("Review endpoint enforcement before enabling anonymous Buildx requests.")
    elif success < len(findings):
        actions.append("Review unavailable registry evidence before repeating discovery.")
    if any(f["comparison"] == "UNKNOWN" for f in findings):
        actions.append("Establish equivalent descriptor evidence before drawing update conclusions.")
    if any(f["comparison"] == "CONTENT_CHANGED" for f in findings):
        actions.append("Review platform content differences against the intended deployment.")
    return dict(schema_version=1, category="registry", host="codex-lab",
                timestamp_utc=now.strftime("%Y-%m-%dT%H:%M:%SZ"), buildx=version,
                source=dict(timestamp_utc=source["timestamp_utc"], age_seconds=age, status=source["status"]),
                platform=PLATFORM, approved=len(findings), attempted=len(findings) if inspect else 0,
                successful=success, comparable=comparable, findings=findings,
                status="PARTIAL" if gaps else "COMPLETE", vulnerabilities="NOT_ASSESSED",
                limitations=gaps, recommendations=actions or ["Retain this snapshot for comparison."])


if __name__ == "__main__":
    try:
        account = pwd.getpwuid(os.geteuid())
        require(account.pw_uid > 0 and account.pw_name == "ian" and os.uname().nodename == "codex-lab")
        source = read_source(Path(account.pw_dir))
        # No installed Buildx transport enforces both redirect and challenge scope.
        # No CLI flag, environment variable or inventory field enables requests.
        print(json.dumps(assess(source, datetime.now(timezone.utc), probe())))
    except (OSError, ValueError, TypeError, KeyError, IndexError, RecursionError, subprocess.SubprocessError):
        sys.exit("FAILED - verify controller, protected Docker inventory and Buildx prerequisites")
