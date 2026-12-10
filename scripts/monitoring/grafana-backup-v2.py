#!/usr/bin/env python3
"""Owner-operated Grafana 13.2.2 API deployment for the reviewed backup rules."""

import argparse
import copy
import fcntl
import getpass
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import warnings
from pathlib import Path


URL = "http://127.0.0.1:3002"
API = "/api/v1/provisioning"
FOLDERS = "/apis/folder.grafana.app/v1/namespaces/default/folders"
NOTIFICATIONS = "notifications.alerting.grafana.app/v1beta1"
POLICIES = f"/apis/{NOTIFICATIONS}/namespaces/default/routingtrees/user-defined"
RULES = API + "/alert-rules"
CONTACTS = API + "/contact-points"
TEMPLATES = API + "/templates"
DATASOURCE = "bfkacgazfswsga"
LEGACY_FOLDER = "afouibz234buoa"
LEGACY_CONTACT = "Discord - Homelab Alerts"
LEGACY_CONTACT_UID = "efoui3f12vqwwd"
LEGACY_TEMPLATE = "homelab.discord.message"
FOLDER_UID = "homelab-v2-backups"
FOLDER = "Homelab V2 Backups"
GROUP = "homelab-backup-v2"
GROUP_API = f"{API}/folder/{FOLDER_UID}/rule-groups/{GROUP}"
ACTIVE_ALERTS = "/api/alertmanager/grafana/api/v2/alerts"
CONTACT = "Discord - Homelab V2"
CONTACT_UID = "homelab-v2-discord"
TEMPLATE = "homelab.backup.v2"
CONFIG = Path(__file__).resolve().parents[2] / "configs/monitoring"
STEPS = ("folder", "template", "contact", "policy", "group")
CONTACT_SETTINGS = {
    "title": '{{ template "homelab.backup.title" . }}',
    "message": '{{ template "homelab.backup.message" . }}',
}


class Stop(Exception):
    pass


def require(condition, message):
    if not condition:
        raise Stop(message)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Grafana:
    def __init__(self, token):
        self.headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def request(self, path, method="GET", payload=None, *, missing=False):
        headers = self.headers.copy()
        data = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            headers["X-Disable-Provenance"] = "true"
            data = json.dumps(payload).encode()
        request = urllib.request.Request(URL + path, data, headers, method=method)
        try:
            with self.opener.open(request, timeout=20) as response:
                # Write responses may echo request values. Ignore their bodies.
                return json.load(response) if method == "GET" else None
        except urllib.error.HTTPError as exc:
            if missing and exc.code == 404 and method == "GET":
                return None
            raise Stop(f"{method} {path} returned HTTP {exc.code}") from None
        except (OSError, ValueError):
            raise Stop(f"{method} {path} failed or returned an unreadable response") from None


def rule_model(entry):
    labels = {key: entry[key] for key in ("condition", "severity")}
    title = entry["title"]
    expr = "homelab_backup_v2_candidate_signal{" + ",".join(
        f'{key}="{value}"' for key, value in labels.items()
    ) + "}"
    models = [
        {"refId": "A", "datasource": {"type": "prometheus", "uid": DATASOURCE},
         "expr": expr, "instant": True, "range": False, "intervalMs": 15000,
         "maxDataPoints": 43200},
        {"refId": "B", "type": "reduce", "expression": "A", "reducer": "last"},
        {"refId": "C", "type": "threshold", "expression": "B", "conditions": [{
            "type": "query", "evaluator": {"type": "gt", "params": [0.5]},
            "operator": {"type": "and"}, "query": {"params": ["C"]},
            "reducer": {"type": "last", "params": []},
        }]},
    ]
    for model in models[1:]:
        model["datasource"] = {"type": "__expr__", "uid": "__expr__"}
        # Grafana 13.2.2 adds these defaults when saving expression queries.
        model.update(intervalMs=1000, maxDataPoints=43200)
    data = [
        {"refId": model["refId"], "queryType": "", "datasourceUid": model["datasource"]["uid"],
         "relativeTimeRange": {"from": 300 if model["refId"] == "A" else 0, "to": 0},
         "model": model}
        for model in models
    ]
    return {
        "uid": entry["uid"], "title": title, "orgID": 1, "folderUID": FOLDER_UID,
        "ruleGroup": GROUP, "condition": "C", "data": data, "noDataState": "NoData",
        "execErrState": "Error", "for": entry["pending"], "labels": labels,
        "annotations": {"summary": title, "description": entry.get("description", title)},
        "isPaused": False,
    }


def backup_routes(titles):
    # Quote regex metacharacters using syntax accepted by RE2.
    names = "|".join(re.sub(r"([\\.^$*+?{}\[\]|()])", r"\\\1", title) for title in titles)

    def route(matchers, group):
        return {"receiver": CONTACT, "matchers": [
                    {"label": label, "type": operator, "value": value}
                    for label, operator, value in matchers],
                "group_by": group, "continue": False}

    native = [["alertname", "=~", names]]
    workload_group = ["condition", "severity", "service"]
    return [
        route([["alertname", "=", name], ["rulename", "=~", names]],
              ["alertname", "datasource_uid"])
        for name in ("DatasourceError", "DatasourceNoData")
    ] + [
        route(native + [["condition", "=~", "target_unavailable|collector_missing|"
                        "collector_stale_or_invalid|textfile_scrape_error|ssd_series_missing"]],
              ["condition", "severity"]),
        route(native + [["condition", "=~", "workload_telemetry_lost|"
                        "restic_maintenance_telemetry_lost"]], workload_group),
        route(native, workload_group),
    ]


def policy_body(tree):
    spec = copy.deepcopy(tree["spec"])
    spec["routes"] = spec.get("routes") or []
    for route in spec["routes"]:
        route.setdefault("continue", False)
    provenance = tree["metadata"].get("annotations", {}).get("grafana.com/provenance", "")
    return {"spec": spec, "provenance": provenance}


class Deployment:
    def __init__(self, api):
        self.get = api.request
        self.rules = [rule_model(row) for row in json.loads(
            (CONFIG / "backup-status-grafana-v2.json").read_text()
        )]
        self.template = (CONFIG / "backup-status-notifications.candidate.tmpl").read_bytes().decode()
        self.uids = {rule["uid"]: rule for rule in self.rules}
        self.titles = [rule["title"] for rule in self.rules]
        self.routes = backup_routes(self.titles)
        require(len(self.rules) == len(self.uids) == len(set(self.titles)) == 23,
                "Expected 23 unique candidate rule UIDs and names")
        self.revision = digest([self.rules, self.template, self.routes, CONTACT_SETTINGS])

    def check_target(self):
        health = self.get("/api/health")
        require(health.get("version") == "13.2.2" and health.get("database") == "ok",
                "Expected Grafana 13.2.2 with a healthy database")
        require(self.get("/api/org").get("id") == 1, "Expected Grafana organization 1")
        ds = self.get(f"/api/datasources/uid/{DATASOURCE}")
        require(ds.get("uid") == DATASOURCE and ds.get("type") == "prometheus",
                "Production Prometheus datasource UID or type differs")
        folder = self.get(f"{FOLDERS}/{LEGACY_FOLDER}")
        require(folder["spec"]["title"] == "Homelab", "Legacy Homelab folder title differs")
        return {"datasource": digest(ds), "folder": digest(folder)}

    def check_recording_rules(self):
        path = f"/api/datasources/proxy/uid/{DATASOURCE}/api/v1/rules?type=record"
        reading = self.get(path)
        groups = [g for g in reading["data"]["groups"]
                  if g["name"] == "homelab-backup-status-candidates"]
        require(reading["status"] == "success" and len(groups) == 1
                and len(groups[0]["rules"]) == 38
                and all(rule["health"] == "ok" for rule in groups[0]["rules"]),
                "Expected one healthy 38-rule candidate Prometheus recording group")

    def inventory(self):
        """Read redacted API resources. Preserve only hashes of legacy resources."""
        identity = self.check_target()
        rules = self.get(RULES)
        contacts = self.get(CONTACTS)
        templates = self.get(TEMPLATES)
        legacy_rules = [r for r in rules if r["folderUID"] != FOLDER_UID]
        new_rules = [r for r in rules if r["folderUID"] == FOLDER_UID]
        legacy_contacts = [c for c in contacts if c["uid"] != CONTACT_UID]
        new_contacts = [c for c in contacts if c["uid"] == CONTACT_UID]
        legacy_templates = [t for t in templates if t["name"] != TEMPLATE]
        new_templates = [t for t in templates if t["name"] == TEMPLATE]

        require(len(legacy_rules) == 5 and all(r["folderUID"] == LEGACY_FOLDER for r in legacy_rules),
                "Expected five legacy Grafana rules in the Homelab folder")
        require(not any(r["uid"] in self.uids or r["title"] in self.titles for r in legacy_rules),
                "Candidate rule UID or reviewed title already exists outside the V2 folder")
        legacy_receiver = [c for c in legacy_contacts if c["name"] == LEGACY_CONTACT]
        require(len(legacy_receiver) == 1 and legacy_receiver[0]["uid"] == LEGACY_CONTACT_UID
                and legacy_receiver[0]["type"] == "discord"
                and legacy_receiver[0]["settings"].get("url") == "[REDACTED]",
                "Legacy Discord contact differs or its stored URL is not masked")
        require(not any(c["name"] == CONTACT for c in legacy_contacts),
                "V2 contact name already exists under another UID")
        require(sum(t["name"] == LEGACY_TEMPLATE for t in legacy_templates) == 1,
                "Expected the existing legacy template group")
        require(not any(re.search(r'\bdefine\s+"homelab\.backup\.(title|message)"', t["template"])
                        for t in legacy_templates), "Candidate template definition name collision")

        baseline = {
            **identity,
            "legacy_rules": digest(sorted(legacy_rules, key=lambda r: r["uid"])),
            "legacy_contacts": digest(sorted(legacy_contacts, key=lambda c: c["uid"])),
            "legacy_templates": digest(sorted(legacy_templates, key=lambda t: t["name"])),
        }
        tree = self.get(POLICIES)
        folder = self.get(f"{FOLDERS}/{FOLDER_UID}", missing=True)
        return baseline, tree, folder, new_templates, new_contacts, new_rules

    def preflight(self):
        baseline, tree, folder, templates, contacts, rules = self.inventory()
        require(not (folder or templates or contacts or rules),
                "V2 folder UID, template, contact UID or rules already exist")
        folder_query = urllib.parse.urlencode({"type": "dash-folder", "query": FOLDER, "limit": 1000})
        found = self.get("/api/search?" + folder_query)
        require(len(found) < 1000 and not any(f["title"] == FOLDER for f in found),
                "V2 folder title already exists or folder search is incomplete")
        expected = {"receiver": LEGACY_CONTACT, "group_by": ["grafana_folder", "alertname"],
                    "group_wait": "30s", "group_interval": "5m", "repeat_interval": "4h"}
        root = policy_body(tree)
        require(all(root["spec"]["defaults"].get(k) == v for k, v in expected.items())
                and not root["spec"]["routes"],
                "Legacy policy receiver, grouping, timing or child policies differ")
        require(not root["provenance"], "Expected an editable root policy")
        require(isinstance(self.get(ACTIVE_ALERTS), list),
                "Local Alertmanager inventory is unavailable for rollback")
        self.check_recording_rules()
        return {"baseline": baseline, "root": root, "revision": self.revision, "attempted": []}

    def expected_policy(self, state):
        return {**state["root"], "spec": {**state["root"]["spec"], "routes": self.routes}}

    def write_policy(self, tree, policy):
        self.get(POLICIES, "PUT", {
            "apiVersion": NOTIFICATIONS, "kind": "RoutingTree",
            "metadata": {"name": "user-defined", "namespace": "default",
                         "resourceVersion": tree["metadata"]["resourceVersion"]},
            "spec": policy["spec"],
        })

    def check_candidate(self, state, complete=False):
        baseline, tree, folder, templates, contacts, rules = self.inventory()
        require(baseline == state["baseline"], "Existing Grafana resources have drifted from preflight")
        policy = policy_body(tree)
        installed = self.expected_policy(state)
        require(policy == installed or (policy == state["root"] and not complete),
                "Notification policy drifted from the captured root and planned tree")
        presence = {"folder": bool(folder), "template": bool(templates), "contact": bool(contacts),
                    "policy": policy == installed, "group": bool(rules)}
        for step, present in presence.items():
            require(not present or step in state["attempted"], f"Unexpected V2 {step} resource")
            require(not complete or present, f"Missing V2 {step} resource")
        if folder:
            require(folder["spec"]["title"] == FOLDER and
                    not folder["metadata"].get("annotations", {}).get("grafana.app/folder"),
                    "V2 folder identity or parent differs")
        if templates:
            require(len(templates) == 1 and templates[0]["template"] == self.template.strip()
                    and not templates[0].get("provenance"), "V2 notification template differs")
        if contacts:
            settings = contacts[0]["settings"].copy()
            require(settings.pop("url", None) == "[REDACTED]", "V2 webhook is missing or unmasked")
            require(len(contacts) == 1 and contacts[0]["name"] == CONTACT
                    and contacts[0]["type"] == "discord" and not contacts[0]["disableResolveMessage"]
                    and not contacts[0].get("provenance") and settings == CONTACT_SETTINGS,
                    "V2 contact point settings differ")
        for rule in rules:
            require(rule.get("uid") in self.uids, "Unexpected rule in the V2 folder")
            expected = self.uids[rule["uid"]]
            require(all(rule.get(k) == v for k, v in expected.items())
                    and not any(rule.get(k) for k in ("notification_settings", "notificationSettings",
                                                     "provenance", "record"))
                    and rule.get("keepFiringFor", "0s") == "0s",
                    f"V2 rule settings differ for {expected['uid']}")
        if rules:
            group = self.get(GROUP_API)
            require(group["interval"] == 60 and group["title"] == GROUP
                    and group["folderUid"] == FOLDER_UID, "V2 evaluation group differs")
        if complete:
            require({r["uid"] for r in rules} == self.uids.keys() and len(rules) == len(self.rules),
                    "V2 rule inventory is incomplete")
        return presence, tree

    def apply(self, state, save, webhook):
        writes = [
            (f"{FOLDERS}", "POST", {"metadata": {"name": FOLDER_UID}, "spec": {"title": FOLDER}}),
            (f"{TEMPLATES}/{TEMPLATE}", "PUT", {"template": self.template}),
            (CONTACTS, "POST", {"uid": CONTACT_UID, "name": CONTACT, "type": "discord",
                                "settings": {**CONTACT_SETTINGS, "url": webhook},
                                "disableResolveMessage": False}),
            (POLICIES, "PUT", None),
            (GROUP_API, "PUT", {"folderUid": FOLDER_UID, "title": GROUP, "interval": 60,
                                "rules": self.rules}),
        ]
        for step, (path, method, payload) in zip(STEPS, writes):
            if step == "template":
                require(self.get(path, missing=True) is None,
                        "V2 template appeared before its write")
            if step in ("policy", "group"):
                presence, tree = self.check_candidate(state)
                require(not presence[step], f"V2 {step} appeared before its write")
                require(all(presence[p] for p in state["attempted"]),
                        "An earlier V2 resource disappeared before the next write")
            state["attempted"].append(step)
            save(state)
            if step == "policy":
                self.write_policy(tree, self.expected_policy(state))
            else:
                self.get(path, method, payload)
        self.check_candidate(state, complete=True)

    def drain(self):
        deadline = time.monotonic() + 360
        while True:
            alerts = self.get(ACTIVE_ALERTS)
            if not any(a["labels"].get("alertname") in self.titles or
                       (a["labels"].get("alertname") in ("DatasourceError", "DatasourceNoData")
                        and a["labels"].get("rulename") in self.titles) for a in alerts):
                return
            require(time.monotonic() < deadline, "V2 alerts still active; candidate routes retained")
            time.sleep(5)

    def rollback(self, state):
        presence, _ = self.check_candidate(state)
        if presence["group"]:
            self.get(GROUP_API, "DELETE")
        if presence["policy"]:
            print("Waiting for candidate alert instances to leave Alertmanager.", flush=True)
            self.drain()
            presence, tree = self.check_candidate(state)
            require(not presence["group"], "V2 rules reappeared during rollback")
            if presence["policy"]:
                self.write_policy(tree, state["root"])
            require(not self.check_candidate(state)[0]["policy"], "Root policy was not restored")
        if presence["contact"]:
            self.get(f"{CONTACTS}/{CONTACT_UID}", "DELETE")
        if presence["template"]:
            self.get(f"{TEMPLATES}/{TEMPLATE}", "DELETE")
        if presence["folder"]:
            # This API refuses to delete a nonempty folder.
            self.get(f"{FOLDERS}/{FOLDER_UID}", "DELETE")
        require(not any(self.check_candidate(state)[0].values()), "Rollback left V2 resources behind")


def read_secret(prompt):
    require(sys.stdin.isatty(), "Run interactively from a terminal")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass(prompt)
        except getpass.GetPassWarning:
            raise Stop("Terminal cannot accept hidden input") from None


def validate_webhook(webhook):
    require(re.fullmatch(r"https://(?:discord\.com|discordapp\.com)/api/webhooks/[0-9]+/[A-Za-z0-9_-]+",
                         webhook), "Expected the approved HTTPS Discord webhook URL")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("preflight", "apply", "verify", "rollback"))
    parser.add_argument("--state", type=Path, help="Private deployment state directory")
    parser.add_argument("--expect", help="Read-only preflight receipt required by apply")
    args = parser.parse_args()
    if (args.operation != "preflight") != (args.state is not None):
        parser.error("--state is required for apply, verify and rollback only")
    if (args.operation == "apply") != (args.expect is not None):
        parser.error("--expect is required for apply only")

    token = read_secret("Grafana service account token: ")
    require(token and token.isascii() and not any(c.isspace() for c in token), "Invalid token input")
    deployment = Deployment(Grafana(token))
    if args.operation == "preflight":
        state = deployment.preflight()
        print("Preflight passed for five legacy rules, the existing Discord contact, template, "
              "root policy and 38 recording rules.")
        print(f"Preflight receipt {digest(state)}")
        return

    if args.operation == "apply":
        webhook = read_secret("Approved Discord webhook URL: ")
        validate_webhook(webhook)
        state = deployment.preflight()
        require(digest(state) == args.expect, "Preflight receipt differs; run preflight again")
        args.state.mkdir(mode=0o700)

    directory = os.open(args.state, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    state_file = args.state / "deployment.json"
    try:
        details = os.fstat(directory)
        require(details.st_uid == os.getuid() and details.st_mode & 0o077 == 0,
                "Deployment state directory must be private and owned by the current user")
        fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.operation == "apply":
            def save(value):
                staging = args.state / "deployment.tmp"
                with open(staging, "w", opener=lambda p, f: os.open(p, f, 0o600)) as stream:
                    json.dump(value, stream, indent=2)
                    stream.flush()
                    os.fsync(stream.fileno())
                staging.replace(state_file)
                os.fsync(directory)

            save(state)
            print("Applying V2 resources. Run rollback with this state directory if interrupted.",
                  flush=True)
            deployment.apply(state, save, webhook)
            print("Apply and configuration verification passed. Check live alert delivery.")
        else:
            state = json.loads(state_file.read_text())
            require(state["revision"] == deployment.revision
                    and state["attempted"] == list(STEPS[:len(state["attempted"])]),
                    "State does not match this deployment revision")
            if args.operation == "verify":
                deployment.check_candidate(state, complete=True)
                deployment.check_recording_rules()
                print("Verified 23 V2 rules, five scoped routes and the unchanged legacy inventory.")
            else:
                deployment.rollback(state)
                print("Rollback verified. Original policy and legacy inventory match preflight.")
    finally:
        os.close(directory)


if __name__ == "__main__":
    try:
        main()
    except Stop as exc:
        sys.exit(f"Stopped. {exc}")
    except (OSError, KeyError, TypeError, ValueError, KeyboardInterrupt):
        # Avoid printing request bodies, secrets, response values or tracebacks.
        sys.exit("Stopped. Local I/O, unexpected API shape or interruption. See the runbook.")
