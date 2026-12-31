"""Selective synthetic Docker CLI responses. No daemon required."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ansible/roles/docker_assessment/files"))
sys.path.insert(0, str(ROOT / "scripts/ansible"))
import collect_docker as lab
from linux_assessment import publish

IMAGE = "sha256:" + "a" * 64
OTHER = "sha256:" + "b" * 64
CID = "1" * 64


def container(key=CID, state="exited", health=None):
    return dict(id=key, name="/sample", state=state, health=health, has_check=bool(health),
                reference="demo", image_id=IMAGE, restarts=0, restart_policy="no",
                created="example", started=None, service=None, project=None,
                version=None, revision=None)


def image(key=IMAGE, tags=None):
    return dict(id=key, tags=tags, digests=None, created="example", os="linux",
                architecture="amd64", size_bytes=10, version=None, revision=None)


def assess(containers=(), images=(), disappeared=False):
    objects = {row["id"]: row for row in [*images, *containers]}
    initial = disappeared

    def cli(*args):
        nonlocal initial
        if args[0] == "info":
            return '["codex-lab","overlayfs"]'
        if args[0] == "version":
            return '["29","29","1.57","linux","amd64"]'
        if args[0] == "compose":
            return "5"
        if args[1] == "ls":
            if args[0] == "container" and initial:
                initial = False
                return CID
            if "--filter" in args:
                return ""
            rows = containers if args[0] == "container" else images
            return "\n".join(row["id"] for row in rows)
        if args[1] != "inspect" or args[2] not in objects:
            raise RuntimeError("missing")
        spec = lab.CONTAINER if args[0] == "container" else lab.IMAGE
        return json.dumps([objects[args[2]][k] for k in spec])

    with patch.object(lab, "cli", cli):
        return lab.inventory()


class DockerTests(unittest.TestCase):
    def test_empty(self):
        a = assess()
        self.assertEqual(a["status"], "COMPLETE")
        self.assertEqual(a["counts"]["images"], 0)
        self.assertEqual(a["counts"]["containers"], 0)
        self.assertEqual(a["updates"], "NOT_ASSESSED")
        self.assertEqual(a["vulnerabilities"], "NOT_ASSESSED")

    def test_states_and_health(self):
        rows = [container(), container("2"*64, "running", "healthy"),
                container("3"*64, "restarting", "unhealthy")]
        a = assess(rows, [image()])
        counts = a["counts"]
        self.assertEqual(counts["stopped"], 1)
        self.assertEqual(counts["states"]["restarting"], 1)
        for key in ("healthy", "unhealthy", "none"):
            self.assertEqual(counts["health"][key], 1)
        self.assertIsNone(a["containers"][0]["version"])
        self.assertEqual(a["images"][0]["digests"], [])

    def test_styles(self):
        for ref, expected in {
            "sonarr:latest": "floating", "immich:release": "floating",
            "localhost:5000/a/b": "implicit_latest", "ubuntu": "implicit_latest",
            "localhost:5000/a/b:v4.0.1": "explicit_version", "recyclarr:8": "major",
            "redis:7.4-alpine": "version_family", "demo@" + IMAGE: "digest_pinned",
            "demo:v1.2.3@" + IMAGE: "digest_pinned", IMAGE: "image_id",
            "postgres:14-vectorchord0.4.3-pgvectors0.2.0": "unknown",
            "a@sha256:bad": "unknown", "x|\n#": "unknown",
        }.items():
            self.assertEqual(lab.classify(ref), expected, ref)

    def test_tag_movement_and_multiple_tags(self):
        old = image(IMAGE, ["demo:old"])
        new = image(OTHER, ["demo:latest", "demo:v2"])
        a = assess([container()], [old, new, new])
        self.assertEqual(a["counts"]["images"], 2)
        self.assertEqual(a["counts"]["moved"], 1)
        self.assertEqual(a["images"][0]["containers"], [CID])
        self.assertEqual(a["images"][1]["containers"], [])
        self.assertEqual(a["counts"]["unassociated_non_dangling"], 1)

    def test_disappearance(self):
        a = assess(disappeared=True)
        self.assertEqual(a["status"], "PARTIAL")
        self.assertIn("disappeared", " ".join(a["limitations"]))

    def test_unsafe_label(self):
        a = assess([dict(container(), version="v1|\n<script>")], [image()])
        self.assertIsNone(a["containers"][0]["version"])
        self.assertNotIn("<script>", json.dumps(a))
        self.assertEqual(a["status"], "PARTIAL")

    def test_untrusted_markdown_fields(self):
        from ansible.plugins.filter.core import regex_replace
        from jinja2 import Environment, StrictUndefined

        a = assess([dict(container(), name="/demo|\n<script>")], [image()])
        env = Environment(trim_blocks=True, undefined=StrictUndefined)
        env.filters["regex_replace"] = regex_replace
        path = ROOT / "ansible/roles/docker_assessment/templates/docker-host-assessment.md.j2"
        template = env.from_string(path.read_text())
        markdown = template.render(docker_assessment_result=a)
        self.assertNotIn("<script>", markdown)
        self.assertNotIn("demo|", markdown)
        self.assertIn(a["timestamp_utc"], markdown)
        self.assertIn("Containers: 0.", template.render(docker_assessment_result=assess()))

    def test_environment_override_rejected(self):
        with patch.dict(lab.os.environ, {"DOCKER_CONTEXT": "synthetic"}), patch.object(lab.os, "lstat"):
            with self.assertRaises(PermissionError):
                lab.preflight()

    def test_local_socket_only(self):
        with patch.object(lab.subprocess, "run") as run:
            run.return_value.returncode = 0
            lab.cli("info")
            self.assertEqual(run.call_args.args[0], [
                "/usr/bin/docker", "--host", "unix:///var/run/docker.sock", "info"])

    def test_separate_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            linux = {"host": "codex-lab", "status": "COMPLETE"}
            directory = publish(home, "localhost", linux, "linux")
            a = assess()
            publish(home, "localhost", a, "docker", "docker")
            self.assertEqual((directory / "latest.md").read_text(), "linux")
            self.assertEqual(json.loads((directory / "latest.json").read_text()), linux)
            self.assertEqual((directory / "docker-latest.md").read_text(), "docker")
            self.assertEqual(json.loads((directory / "docker-latest.json").read_text()), a)
            with self.assertRaises(ValueError):
                publish(home, "localhost", a, "wrong")
            with self.assertRaises(ValueError):
                publish(home, "automation-lab-01", dict(a, host="automation-lab-01"), "", "docker")


if __name__ == "__main__":
    unittest.main()
