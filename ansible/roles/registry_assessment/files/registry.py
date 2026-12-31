"""Assess three reviewed references against historical Docker inventory."""

from datetime import datetime, timezone
import hashlib
from http.client import HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
import pwd
import re
import stat
import signal
import ssl
import sys
from urllib.parse import urlencode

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
# Manifest host, challenge realm host and Bearer service. Paths are built locally.
ENDPOINTS = {
    "docker.io": ("registry-1.docker.io", "auth.docker.io", "registry.docker.io"),
    "ghcr.io": ("ghcr.io", "ghcr.io", "ghcr.io"),
    "lscr.io": ("lscr.io", "ghcr.io", "ghcr.io"),
}
ACCEPT = ", ".join(sorted(INDEX | MANIFEST))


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


def get(host, path, headers, limit):
    """Direct HTTPS only. No ambient credentials, proxies or automatic redirects."""
    connection = HTTPSConnection(host, timeout=8, context=ssl.create_default_context())
    try:
        connection.request("GET", path, headers=headers)
        response = connection.getresponse()
        body = response.read(limit + 1) if response.status == 200 else b""
        if len(body) > limit:
            raise QueryError("TOO_LARGE")
        selected = {}
        for key in ("Location", "WWW-Authenticate", "Docker-Content-Digest", "Content-Type"):
            values = response.headers.get_all(key, [])
            require(len(values) <= 1)
            if values:
                selected[key] = values[0]
        return response.status, selected, body
    finally:
        connection.close()


def check_status(status):
    if status == 200:
        return
    if 300 <= status < 400:
        raise QueryError("REDIRECT_REJECTED")
    raise QueryError({401: "AUTH_REQUIRED", 403: "AUTH_REQUIRED", 404: "NOT_FOUND",
                      429: "RATE_LIMITED"}.get(status, "HTTP_ERROR"))


class Registry:
    """One approved repository, one short-lived token and one manifest cache."""

    def __init__(self, ref):
        require(ref in APPROVED)
        registry, path = ref.split("/", 1)
        self.repo, self.tag = path.rsplit(":", 1)
        self.host, self.auth, self.service = ENDPOINTS[registry]
        self.token = None
        self.cache = {}
        self.requests = 0
        self.endpoints = set()

    def request(self, host, path, headers, limit=LIMIT):
        self.requests += 1
        if self.requests > 8:
            raise QueryError("REQUEST_LIMIT")
        self.endpoints.add(host + ("/token" if path.startswith("/token?") else "/v2/"))
        return get(host, path, headers, limit)

    def authenticate(self, challenge):
        scope = f"repository:{self.repo}:pull"
        expected = dict(realm=f"https://{self.auth}/token", service=self.service, scope=scope)
        scheme, _, params = challenge.partition(" ")
        # Reject extra parameters, duplicate fields, escapes and wider scopes.
        fields = {}
        for part in params.split(","):
            match = re.fullmatch(r'(realm|service|scope)="([^"\\]+)"', part.strip())
            if not match or match[1] in fields:
                raise QueryError("CHALLENGE_REJECTED")
            fields[match[1]] = match[2]
        if scheme.lower() != "bearer" or fields != expected:
            raise QueryError("CHALLENGE_REJECTED")
        path = "/token?" + urlencode(dict(service=self.service, scope=scope))
        status, _, body = self.request(self.auth, path, {"Accept": "application/json"}, 65536)
        check_status(status)
        data = decode(body)
        token = data.get("token") or data.get("access_token")
        if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9._~+/-]{1,16384}=*", token):
            raise QueryError("AUTH_REQUIRED")
        self.token = token

    def manifest(self, key):
        require(key == self.tag or re.fullmatch(SHA, key))
        if key in self.cache:
            return self.cache[key]
        path = f"/v2/{self.repo}/manifests/{key}"
        headers = {"Accept": ACCEPT}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        status, meta, body = self.request(self.host, path, headers)
        # The only allowed redirect is LSCR's documented GitHub backend.
        if self.host == "lscr.io" and status in (301, 302, 307, 308):
            if meta.get("Location") != "https://ghcr.io" + path:
                raise QueryError("REDIRECT_REJECTED")
            self.host = "ghcr.io"
            status, meta, body = self.request(self.host, path, {"Accept": ACCEPT})
        if status == 401 and self.token is None:
            self.authenticate(meta.get("WWW-Authenticate", ""))
            # A GHCR token is presented only to GHCR, never to the vanity host.
            if self.host == "lscr.io":
                self.host = "ghcr.io"
            status, meta, body = self.request(self.host, path, {
                "Accept": ACCEPT, "Authorization": "Bearer " + self.token})
        check_status(status)

        digest = "sha256:" + hashlib.sha256(body).hexdigest()
        if (key != self.tag and key != digest) or meta.get("Docker-Content-Digest", digest) != digest:
            raise QueryError("DIGEST_MISMATCH")
        doc = decode(body)
        require(doc["schemaVersion"] == 2)
        media = doc["mediaType"]
        if media not in INDEX | MANIFEST or doc.get("artifactType") or doc.get("subject"):
            raise QueryError("UNSUPPORTED")
        require(meta.get("Content-Type", media).split(";")[0].strip() == media)
        if media in MANIFEST:
            if doc["config"]["mediaType"] not in CONFIG:
                raise QueryError("UNSUPPORTED")
            require(isinstance(doc["layers"], list) and re.fullmatch(SHA, doc["config"]["digest"]))
        self.cache[key] = self.cache[digest] = (digest, doc)
        return digest, doc


def resolve(client, key, historical=False):
    evidence = None
    try:
        digest, doc = client.manifest(key)
        media = doc["mediaType"]
        evidence = dict(root_digest=digest, media_type=media,
                        kind="index" if media in INDEX else "manifest",
                        observed_utc=datetime.now(timezone.utc).isoformat(),
                        platform=None, manifest_digest=None, config_digest=None)
        if media in INDEX:
            selected = platform_descriptor(doc)
            _, doc = client.manifest(selected)
            require(doc["mediaType"] in MANIFEST)
            evidence.update(platform=PLATFORM, manifest_digest=selected)
        else:
            # Only an associated historical image supplies independent platform evidence.
            evidence.update(manifest_digest=digest, platform=PLATFORM if historical else None)
        evidence["config_digest"] = doc["config"]["digest"]
        return "SUCCESS", evidence
    except QueryError as exc:
        return exc.args[0], evidence
    except ssl.SSLError:
        return "TLS_ERROR", evidence
    except TimeoutError:
        return "TIMEOUT", evidence
    except (HTTPException, OSError):
        return "UNREACHABLE", evidence
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return "INVALID_RESPONSE", evidence


def finding(ref, entries):
    client = Registry(ref)
    outcome, current = resolve(client, client.tag)
    historical, prior = "NOT_NEEDED", None
    digests = {d for entry in entries for d in entry["repository_digests"]}
    old = next(iter(digests)) if len(digests) == 1 else None
    usable = old and all(e["platform"] == PLATFORM and e["repository_digests"] for e in entries)
    if not entries:
        result, basis = "NO_LOCAL_BASELINE", "No matching inventory reference"
    elif outcome != "SUCCESS":
        result, basis = "UNKNOWN", "Current registry evidence incomplete"
    elif not usable:
        result, basis = "UNKNOWN", "Missing or ambiguous local repository or platform evidence"
    elif old == current["root_digest"]:
        result, basis = "MATCH", "Same repository descriptor digest"
    elif old == current["manifest_digest"]:
        result, basis = "MATCH", "Repository digest matches selected platform manifest"
    elif not current["platform"]:
        result, basis = "UNKNOWN", "Standalone current manifest lacks platform proof"
    else:
        historical, prior = resolve(client, old, historical=True)
        if historical != "SUCCESS":
            result = "INDEX_CHANGED_PLATFORM_UNKNOWN" if prior and prior["kind"] == "index" else "UNKNOWN"
            basis = "Historical platform manifest unavailable"
        elif prior["manifest_digest"] == current["manifest_digest"]:
            result, basis = "INDEX_CHANGED_PLATFORM_MATCH", "Same platform manifest across different indexes"
        else:
            result, basis = "CONTENT_CHANGED", "Different verified linux/amd64 manifest digests"
    return dict(reference=ref, registry=ref.split("/")[0], repository=client.repo, tag=client.tag,
                purpose="inventory" if entries else "compatibility", local=entries,
                query=outcome, upstream=current, observed_utc=current["observed_utc"] if current else None,
                historical_query=historical, historical=prior, requests=client.requests,
                endpoints=sorted(client.endpoints),
                comparison=result, basis=basis)


def assess(source, now):
    local, age = baselines(source, now)
    findings, gaps, actions = [], [], []
    if source["status"] == "PARTIAL":
        gaps.append("Source inventory is partial. Missing observations cannot establish absence.")
    for ref, entries in local.items():
        # Also bound DNS resolution and slowly trickling responses on this Linux controller.
        signal.alarm(40)
        try:
            row = finding(ref, entries)
        finally:
            signal.alarm(0)
        findings.append(row)
        if row["query"] != "SUCCESS":
            gaps.append(ref + " current query: " + row["query"])
        if row["historical_query"] not in ("SUCCESS", "NOT_NEEDED"):
            gaps.append(ref + " historical query: " + row["historical_query"])
        if row["comparison"] in ("UNKNOWN", "INDEX_CHANGED_PLATFORM_UNKNOWN"):
            gaps.append(ref + ": " + row["basis"])
    if gaps:
        actions.append("Review incomplete evidence before drawing content conclusions.")
    if any(f["comparison"] == "CONTENT_CHANGED" for f in findings):
        actions.append("Review platform content differences against the intended deployment.")
    return dict(schema_version=1, category="registry", host="codex-lab",
                timestamp_utc=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                source=dict(timestamp_utc=source["timestamp_utc"], age_seconds=age, status=source["status"]),
                platform=PLATFORM, approved=len(local), attempted=len(findings),
                successful=sum(f["query"] == "SUCCESS" for f in findings),
                comparable=sum(f["comparison"] in ("MATCH", "CONTENT_CHANGED", "INDEX_CHANGED_PLATFORM_MATCH")
                               for f in findings),
                findings=findings, status="PARTIAL" if gaps else "COMPLETE", vulnerabilities="NOT_ASSESSED",
                limitations=gaps, recommendations=actions or ["Retain this snapshot for comparison."])


def deadline(signum, frame):
    raise TimeoutError


if __name__ == "__main__":
    try:
        account = pwd.getpwuid(os.geteuid())
        require(account.pw_uid > 0 and account.pw_name == "ian" and os.uname().nodename == "codex-lab")
        signal.signal(signal.SIGALRM, deadline)
        print(json.dumps(assess(read_source(Path(account.pw_dir)), datetime.now(timezone.utc))))
    except (OSError, ValueError, TypeError, KeyError, IndexError, RecursionError):
        sys.exit("FAILED - verify controller and protected Docker inventory")
