"""Compare a reviewed Immich deployment record with public GitHub releases."""

from datetime import datetime, timezone
from http.client import HTTPSConnection, HTTPException
import json
import os
import pwd
import re
import signal
import ssl
import sys

BASELINE = {
    "application": "Immich",
    "repository": "immich-app/immich",
    "version": "v4.0.1",
    "date": "2026-12-30",
    "source": "docs/service-inventory.md",
    "provenance": "Owner-recorded historical deployment",
}
HOST = "api.github.com"
PATH = "/repos/immich-app/immich/releases"
PAGES = 6
PER_PAGE = 100
MAX_BYTES = 12 * 1024 * 1024
UTC = "%Y-%m-%dT%H:%M:%SZ"
RULES = {
    "Breaking changes": r"\bbreaking[ -]changes?\b|\bincompatible changes?\b",
    "Manual action": r"\b(manual (?:action|steps?|intervention)|action required|you must|must manually)\b",
    "Migration": r"\bmigrat(?:e|ing|ions?)\b",
    "Database": r"\b(database|postgres(?:ql)?|pgvecto\.rs|vectorchord|schema changes?)\b",
    "Compose": r"\b(?:docker[ -]compose|compose\.ya?ml)\b",
    "Configuration": r"\benv(?:ironment)? variables?\b|\.env\b|\bconfig(?:uration)? (?:changes?|files?)\b",
    "Storage": r"\b(storage (?:template|path|location)|media path|upload_location|library path|mount points?)\b",
    "Client compatibility": r"\b(?:client|server|mobile|app) (?:compatibility|versions?|requires?)\b|\bminimum version\b",
    "Deprecation or removal": r"\b(?:deprecat\w+|removed|removal of|no longer supported)\b",
    "Security": r"\b(?:security|vulnerabilit(?:y|ies)|CVE-\d{4}-\d+|GHSA-)\b",
}


def version(tag):
    if isinstance(tag, str) and re.fullmatch(r"v?(?:0|[1-9]\d{0,8})(?:\.(?:0|[1-9]\d{0,8})){2}", tag, re.ASCII):
        return tuple(map(int, tag.removeprefix("v").split(".")))
    return None


def difference(old, new):
    for kind, before, after in zip(("MAJOR", "MINOR", "PATCH"), old, new):
        if before != after:
            return kind
    return "NONE"


def indicators(body):
    # One short plain-text fragment per topic. Drop URLs, markup and control characters.
    text = re.sub(r"https?://\S+|<[^>\n]{0,512}>", " ", body, flags=re.I)
    text = re.sub(r"[^A-Za-z0-9 .,:_/()+-]", " ", text)
    text = " ".join(text.split())
    findings = []
    for topic, pattern in RULES.items():
        match = re.search(pattern, text, re.I)
        if match:
            snippet = text[max(0, match.start() - 42):match.start() + 98]
            findings.append({"topic": topic, "excerpt": snippet.strip()})
    return findings


class DiscoveryError(Exception):
    """Only locally defined error messages may reach a report."""


class AccessDenied(DiscoveryError):
    """Do not send another request after a denial."""


def request(page):
    # None selects GitHub's designated latest release. Never dereference a Link URL.
    if page is None:
        path = PATH + "/latest"
    elif type(page) is int and 1 <= page <= PAGES:
        path = f"{PATH}?per_page={PER_PAGE}&page={page}"
    else:
        raise ValueError("Invalid page")
    client = HTTPSConnection(HOST, timeout=10, context=ssl.create_default_context())
    try:
        client.request("GET", path, headers={
            "User-Agent": "homelab-immich-release-assessment",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2026-03-10",
        })
        response = client.getresponse()
        if response.status in (403, 429):
            raise AccessDenied("Access denied or rate limited")
        if 300 <= response.status < 400:
            raise DiscoveryError("Redirect rejected")
        if response.status != 200:
            raise DiscoveryError(f"GitHub HTTP {response.status}")
        data = response.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise DiscoveryError("Response size limit exceeded")
        more = 'rel="next"' in response.getheader("Link", "")
        return json.loads(data), more
    except (OSError, HTTPException) as exc:
        raise DiscoveryError("HTTPS request failed or timed out") from exc
    except (ValueError, RecursionError) as exc:
        raise DiscoveryError("Malformed JSON response") from exc
    finally:
        client.close()


def publication(row):
    try:
        return datetime.strptime(row.get("published_at"), UTC).strftime(UTC)
    except (ValueError, TypeError):
        return None


def stable(row, baseline, gaps, excluded=None):
    if not isinstance(row, dict) or any(type(row.get(k)) is not bool for k in ("draft", "prerelease")):
        gaps.add("Malformed release metadata was excluded.")
        return None
    if row["draft"] or row["prerelease"]:
        return None
    tag = row.get("tag_name")
    number = version(tag)
    if number is None:
        if excluded is not None and isinstance(tag, str) and tag:
            excluded.append(publication(row))
        else:
            gaps.add("Missing or unrecognized release tag.")
        return None
    published = publication(row)
    if not published:
        gaps.add("A stable release has no valid publication timestamp.")
    result = dict(tag=tag, published_utc=published,
                  url=f"https://github.com/immich-app/immich/releases/tag/{tag}")
    if baseline and number > baseline:
        body = row.get("body")
        if not isinstance(body, str) or not body.strip():
            result["indicators"] = None
        else:
            result["indicators"] = indicators(body)
    return result


def summary(row):
    if row:
        return {k: row[k] for k in ("tag", "published_utc", "url")}
    return None


def assess(record=BASELINE, fetch=request):
    timestamp = datetime.now(timezone.utc).strftime(UTC)
    baseline = version(record.get("version"))
    gaps = set()
    if not baseline:
        gaps.add("The recorded baseline version is missing or malformed.")
    history = {}
    excluded = []
    exhausted = False
    pages = 0
    latest = None
    denied = False
    try:
        # Stop at a denial rather than making another request against a rate limit.
        for page in range(1, PAGES + 1):
            rows, more = fetch(page)
            if not isinstance(rows, list) or len(rows) > PER_PAGE:
                raise DiscoveryError("Invalid release listing")
            pages += 1
            for row in rows:
                release = stable(row, baseline, gaps, excluded)
                if not release:
                    continue
                key = version(release["tag"])
                if key in history:
                    gaps.add("Duplicate stable versions appeared in the listing.")
                history[key] = release
            if not more:
                exhausted = True
                break
    except DiscoveryError as exc:
        gaps.add(f"Release listing: {exc}.")
        denied = isinstance(exc, AccessDenied)
        if denied and not history:
            raise
    if not denied:
        try:
            latest = stable(fetch(None)[0], baseline, gaps)
        except DiscoveryError as exc:
            gaps.add(f"Latest release: {exc}.")

    if not exhausted:
        gaps.add("Pagination incomplete. The observed release sequence may omit versions.")
    if not latest:
        gaps.add("GitHub's latest stable release could not be established.")
    else:
        key = version(latest["tag"])
        if key not in history:
            gaps.add("GitHub latest was absent from the release listing.")
        elif latest != history[key]:
            gaps.add("Latest release metadata disagrees with the listing.")
        history[key] = latest
    if not history:
        raise DiscoveryError("No usable stable releases")

    highest = max(history)
    if latest and highest != version(latest["tag"]):
        gaps.add("GitHub latest differs from the highest observed stable version.")
    found = baseline in history
    # Nonstandard tags predating the baseline do not belong to its upgrade interval.
    baseline_time = history[baseline]["published_utc"] if found else None
    last_excluded = max((stamp for stamp in excluded if stamp), default=None)
    if excluded and (not baseline_time or None in excluded or last_excluded >= baseline_time):
        gaps.add("Unrecognized tags may overlap the upgrade interval.")
    reliable = not gaps
    if baseline and not found:
        gaps.add("The historical baseline was absent from the observed releases.")

    newer = []
    availability, delta, review = "UNKNOWN", "UNKNOWN", "INSUFFICIENT_EVIDENCE"
    if baseline:
        previous = baseline
        for number in sorted(n for n in history if n > baseline):
            row = history[number]
            newer.append(dict(row, step=difference(previous, number)))
            previous = number
            if row["indicators"] is None:
                gaps.add(f"{row['tag']} release notes were unavailable.")
        if newer:
            availability, delta, review = "UPDATE_AVAILABLE", difference(baseline, highest), "REVIEW_REQUIRED"
        elif reliable and highest == baseline:
            availability, delta, review = "CURRENT", "NONE", "NO_NEW_RELEASE"
        elif reliable and highest < baseline:
            availability, delta = "BASELINE_AHEAD", difference(baseline, highest)

    actions = []
    if newer:
        actions.append("Read every listed release in order and review deployment and client requirements.")
    if gaps:
        actions.append("Reconcile missing or conflicting release evidence with the owner.")
    if not actions:
        actions.append("Confirm the recorded version before relying on this comparison.")
    return dict(schema_version=1, category="releases", host="codex-lab", timestamp_utc=timestamp,
                baseline=dict(record, version=record.get("version") if baseline else None),
                baseline_observed=found, baseline_published_utc=baseline_time,
                excluded_tags=len(excluded), latest_excluded_utc=last_excluded,
                pages=pages, listing_exhausted=exhausted,
                stable_count=len(history), latest=summary(latest), highest=summary(history[highest]),
                availability=availability, difference=delta, review=review, releases=newer,
                indicator_count=sum(len(r["indicators"] or []) for r in newer),
                status="PARTIAL" if gaps else "COMPLETE", limitations=sorted(gaps),
                recommendations=actions)


def timeout(signum, frame):
    raise SystemExit("FAILED - assessment timed out")


if __name__ == "__main__":
    if not os.geteuid() or pwd.getpwuid(os.geteuid()).pw_name != "ian" or os.uname().nodename != "codex-lab":
        sys.exit("FAILED - unexpected local execution identity")
    signal.signal(signal.SIGALRM, timeout)
    signal.alarm(60)
    try:
        print(json.dumps(assess()))
    except DiscoveryError as error:
        sys.exit(f"FAILED - {error}")
