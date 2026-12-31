"""Synthetic public release responses and private disposable report trees."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from jinja2 import Environment, StrictUndefined

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "ansible/roles/release_assessment"
sys.path.insert(0, str(ROLE / "files"))
sys.path.insert(0, str(ROOT / "scripts/ansible"))
import releases as app
from linux_assessment import publish


def item(tag, **changes):
    return dict(dict(tag_name=tag, published_at="2026-12-30T00:00:00Z",
                     draft=False, prerelease=False, body="Routine fixes."), **changes)


BASE = item("v4.0.1")


def assess(rows, latest=BASE, baseline=app.BASELINE):
    return app.assess(baseline, lambda page: (latest if page is None else rows, False))


class ReleaseTests(unittest.TestCase):
    def test_numeric_history_and_steps(self):
        top = item("v5.0.0")
        report = assess([top, item("v4.10.0"), BASE, item("v4.0.2"), item("v4.9.0")], top)
        self.assertEqual(report["status"], "COMPLETE")
        self.assertEqual(report["availability"], "UPDATE_AVAILABLE")
        self.assertEqual(report["difference"], "MAJOR")
        self.assertEqual(report["review"], "REVIEW_REQUIRED")
        self.assertEqual([r["tag"] for r in report["releases"]],
                         ["v4.0.2", "v4.9.0", "v4.10.0", "v5.0.0"])
        self.assertEqual([r["step"] for r in report["releases"]], ["PATCH", "MINOR", "MINOR", "MAJOR"])
        self.assertEqual(app.version("4.0.1"), app.version("v4.0.1"))

    def test_current_and_ahead(self):
        report = assess([BASE, item("v5.0.0", draft=True), item("v6.0.0", prerelease=True)])
        self.assertEqual(report["availability"], "CURRENT")
        self.assertEqual(report["review"], "NO_NEW_RELEASE")
        self.assertEqual(report["difference"], "NONE")
        ahead = assess([BASE], baseline=dict(app.BASELINE, version="v4.0.2"))
        self.assertEqual(ahead["availability"], "BASELINE_AHEAD")
        self.assertEqual(ahead["status"], "PARTIAL")

    def test_invalid_baseline(self):
        for bad in (None, "latest", "v4.1", "v04.0.1", "v4.0.2-rc1"):
            report = assess([BASE], baseline=dict(app.BASELINE, version=bad))
            self.assertEqual(report["availability"], "UNKNOWN")
            self.assertEqual(report["review"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(assess([BASE], baseline={})["status"], "PARTIAL")

    def test_missing_and_malformed(self):
        with self.assertRaises(app.DiscoveryError):
            assess([], None)
        for bad in (None, item("weekly"), item("v4.0.0", published_at="bad"), {}):
            report = assess([BASE, bad])
            self.assertEqual(report["status"], "PARTIAL")
            self.assertEqual(report["availability"], "UNKNOWN")
        newer = item("v4.1.0", body=None)
        report = assess([newer], newer)
        self.assertFalse(report["baseline_observed"])
        self.assertEqual(report["availability"], "UPDATE_AVAILABLE")
        self.assertEqual(report["difference"], "MINOR")
        self.assertIsNone(report["releases"][0]["indicators"])

    def test_nonstandard_tag_coverage(self):
        old = item("legacy", published_at="2020-01-01T00:00:00Z")
        report = assess([BASE, old])
        self.assertEqual(report["availability"], "CURRENT")
        self.assertEqual(report["excluded_tags"], 1)
        self.assertEqual(report["latest_excluded_utc"], old["published_at"])
        for stamp in (None, BASE["published_at"], "2026-12-31T00:00:00Z"):
            uncertain = assess([BASE, old, item("other", published_at=stamp)])
            self.assertEqual(uncertain["availability"], "UNKNOWN")
            self.assertEqual(uncertain["status"], "PARTIAL")

    def test_latest_conflict(self):
        report = assess([BASE, item("v4.0.2")])
        self.assertEqual(report["highest"]["tag"], "v4.0.2")
        self.assertEqual(report["latest"]["tag"], "v4.0.1")
        self.assertEqual(report["status"], "PARTIAL")
        self.assertEqual(report["availability"], "UPDATE_AVAILABLE")
        self.assertEqual(report["difference"], "PATCH")

    def test_pagination(self):
        top = item("v4.0.2")
        fetch = Mock(side_effect=[([top], True), ([BASE], False), (top, False)])
        self.assertEqual(app.assess(fetch=fetch)["status"], "COMPLETE")
        self.assertEqual([c.args[0] for c in fetch.call_args_list], [1, 2, None])
        fetch = Mock(side_effect=lambda page: (BASE if page is None else [BASE], True))
        report = app.assess(fetch=fetch)
        self.assertFalse(report["listing_exhausted"])
        self.assertEqual(report["availability"], "UNKNOWN")
        self.assertEqual(fetch.call_count, app.PAGES + 1)

    def test_partial_transport(self):
        fetch = Mock(side_effect=[([BASE], True), app.AccessDenied("rate limited")])
        self.assertEqual(app.assess(fetch=fetch)["status"], "PARTIAL")
        self.assertEqual(fetch.call_count, 2)
        fetch = Mock(side_effect=[([BASE], False), app.DiscoveryError("timeout")])
        self.assertEqual(app.assess(fetch=fetch)["availability"], "UNKNOWN")

    def test_review_and_untrusted_content(self):
        body = ("<script> {{ unsafe }} [x](https://example.invalid) | ` "
                "Breaking changes: manual intervention, migration, PostgreSQL, Docker Compose, "
                "environment variables, media path, client compatibility, deprecated, security fixes. "
                + "unused " * 1000)
        top = item("v4.0.2", body=body, html_url="https://example.invalid")
        report = assess([BASE, top], top)
        self.assertEqual(report["indicator_count"], 10)
        template = (ROLE / "templates/application-releases.md.j2").read_text()
        text = Environment(undefined=StrictUndefined, trim_blocks=True).from_string(template).render(
            release_assessment_result=report)
        for token in ("example.invalid", "<script>", "{{", "unused " * 100):
            self.assertNotIn(token, text + json.dumps(report))
        self.assertIn("https://github.com/immich-app/immich/releases/tag/v4.0.2", text)
        for finding in report["releases"][0]["indicators"]:
            self.assertLessEqual(len(finding["excerpt"]), 140)

    @patch.object(app, "HTTPSConnection")
    def test_fixed_anonymous_requests(self, https):
        client = https.return_value
        response = client.getresponse.return_value
        response.status = 200
        response.read.return_value = b"[]"
        response.getheader.return_value = '<https://example.invalid>; rel="next"'
        self.assertEqual(app.request(1), ([], True))
        self.assertEqual(https.call_args.args[0], "api.github.com")
        self.assertTrue(https.call_args.kwargs["context"].check_hostname)
        self.assertEqual(client.request.call_args.args, ("GET", app.PATH + "?per_page=100&page=1"))
        self.assertNotIn("Authorization", client.request.call_args.kwargs["headers"])
        app.request(None)
        self.assertEqual(client.request.call_args.args, ("GET", app.PATH + "/latest"))
        with self.assertRaises(ValueError):
            app.request(app.PAGES + 1)

    @patch.object(app, "HTTPSConnection")
    def test_rate_limit_redirect_and_failure(self, https):
        client = https.return_value
        response = client.getresponse.return_value
        for status in (403, 429, 302, 503):
            response.status = status
            with self.assertRaises(app.DiscoveryError):
                app.request(1)
        response.status = 200
        for payload in (b"{", b"x" * (app.MAX_BYTES + 1)):
            response.read.return_value = payload
            with self.assertRaises(app.DiscoveryError):
                app.request(1)
        client.request.side_effect = TimeoutError()
        with self.assertRaises(app.DiscoveryError):
            app.request(1)

    def test_report_separation(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            for kind in ("linux", "docker", "registry"):
                folder = publish(home, "localhost", dict(host="codex-lab", category=kind,
                                                         status="COMPLETE"), kind, kind)
            saved = {p: p.read_bytes() for p in folder.iterdir()}
            report = assess([BASE])
            publish(home, "localhost", report, "release", "releases")
            self.assertEqual(saved, {p: p.read_bytes() for p in saved})
            for suffix in ("md", "json"):
                self.assertEqual((folder / ("releases-latest." + suffix)).stat().st_mode & 0o777, 0o600)
            with self.assertRaises(ValueError):
                publish(home, "automation-lab-01", dict(report, host="automation-lab-01"), "", "releases")


if __name__ == "__main__":
    unittest.main()
