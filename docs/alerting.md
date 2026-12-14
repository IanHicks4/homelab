# Homelab Alerting

## Purpose

This document describes the current homelab alerting architecture, alert rules, validation workflow, and known limitations.

## Architecture

- Grafana-managed alerts provide infrastructure and backup-freshness alerting.
- Discord is the notification destination.
- Grafana uses a custom Discord notification template.
- Alert rules use labels such as `severity=critical` and `severity=warning` for routing and message context.
- Uptime Kuma separately checks service availability. It is not the source of the infrastructure and backup-freshness rules documented here.
- Prometheus uses a global `15s` scrape interval and scrapes:
  - node-exporter at `host.docker.internal:9100`
  - cAdvisor at `cadvisor:8080`
  - the Pi-hole LXC node-exporter at `192.168.1.53:9100`
- Backup freshness metrics are exposed through the node-exporter textfile collector as `homelab_backup_*` metrics.
- `compose/monitoring/compose.yaml` enables that collector at `/host/var/lib/node_exporter/textfile_collector`. Because the host root is mounted at `/host`, this corresponds to `/var/lib/node_exporter/textfile_collector` on `server`.

Grafana, Prometheus, and their administrative interfaces should remain internal/private.

## Backup Freshness Model

The backup share is hosted on the user's desktop and is not always mounted. Alerting should therefore focus on the age of the last successful backup rather than firing immediately when `/mnt/backupshare` is absent.

The textfile collector file is expected at:

```text
/var/lib/node_exporter/textfile_collector/backup_status.prom
```

The key freshness series is:

```promql
homelab_backup_age_seconds
```

Additional `homelab_backup_*` series and their labels may be present. Inspect the current metric output before changing alert selectors. The label schema and exact stale thresholds are not provisioned in this repository and need verification in the Grafana UI.

The repository does not contain the producer or scheduler that writes `backup_status.prom`. The reconciled node-exporter setting proves collection intent, not metric freshness or writer health.

Paperless uses V2 production monitoring. The owner observed all eight predicates at zero and accepted shared Discord delivery evidence from Vaultwarden and Immich. During the December compatibility incident, the freshness and non-retryable execution alerts fired. The owner verified both resolved in Grafana and Discord after the successful backup. [Paperless incident evidence](homelab-v2/backup-production-validation.md#december-14-paperless-compatibility-incident-resolution)

## Candidate backup status reporting

[Phase 1.3e](homelab-v2/backup-status-engineering.md) defines a separate `homelab_backup_v2.prom` file and candidate PromQL for validated capture age, attempt outcomes, service recovery, collector health and Restic maintenance. The local Restic producer design merged in PR #56. The production monitoring stack loads the reviewed recording rules, and Grafana evaluates the 23 V2 backup alert definitions. [Phase 1.3f](homelab-v2/backup-deployment-engineering.md) provides candidate status production, bounded retries and scheduling for separately approved individual rollout. The updated Restic rules distinguish missing maintenance telemetry from overdue or failed checks. The operational collector and `backup_status.prom` still provide the legacy signal. Preserve legacy coverage through the separately approved workload cutovers.

The operator reports existing thresholds of 72 hours for critical backups and 168 hours for standard backups. Verify the deployed per-workload selectors, actual configured values and No Data/Error behavior in the UI during an approved change. The candidate thresholds use the approved application RPOs, with separate operational freshness thresholds for local Restic.

### Production recording rules

The [rules file in the monitoring Compose stack](../compose/monitoring/rules/backup-status-candidates.rules.yml) is the authoritative copy of the 38 recording rules reviewed in PR #68. Deploy the `compose/monitoring/rules/` directory alongside `compose.yaml` and `prometheus.yml` when staging the monitoring stack. The Prometheus service mounts that directory read-only at `/etc/prometheus/rules` and loads `/etc/prometheus/rules/*.yml`. Lab checks and test fixtures use the same repository file. The deployed file is a byte-for-byte copy of this source. [D.4 production evidence](homelab-v2/backup-production-validation.md#d4-production-monitoring-integration)

### Isolated monitoring validation

Phase 1.4h verified the isolated Node Exporter and Prometheus scrape path, all 38 recording rules and Grafana firing and resolved notifications through a local webhook. The lab provisioning of the 23 reviewed candidates and the restricted filesystem probe were exercised in isolation. The owner later verified D.4 in production, including genuine Vaultwarden firing and resolved delivery in Discord. [D.4 production evidence](homelab-v2/backup-production-validation.md#d4-production-monitoring-integration) [Phase 1.4h evidence](homelab-v2/backup-monitoring-runtime-validation.md)

**MON-F01 is mitigated with accepted residual risk.** Phase 1.4i.2 verified that critical exporter and feed-loss incidents reached the monitoring route within their targets and that workload resolutions explicitly left recovery unconfirmed. Workload alerts can still stop firing during sustained telemetry loss. The operator restored the lab's original provisioning after the exercise. Individual workload cutovers still require owner approval. [MON-F01 finding](homelab-v2/backup-monitoring-runtime-validation.md#mon-f01--resolution-during-telemetry-loss) · [Focused evidence and deferred checks](homelab-v2/backup-monitoring-runtime-validation.md#phase-14i2-focused-notification-validation)

### Local Restic production monitoring

The owner verified Prometheus ingestion and Grafana evaluation during Local Restic production migration, including all five maintenance rules and their expected evaluation states. The owner accepted shared Discord firing and resolution evidence. Restic-specific Discord delivery and first unattended maintenance results remain open. The legacy collector was preserved during script retirement. [Production evidence](homelab-v2/backup-production-validation.md#local-restic-production-migration) · [Deferred monitoring cases](homelab-v2/backup-monitoring-runtime-validation.md#phase-14i2-focused-notification-validation)

### Offsite production monitoring

The owner verified the two Grafana offsite capture-age rules and the extended Discord V2 routing policy. They use the existing node-exporter and Prometheus path. Offsite-specific Discord firing and resolution remain unverified. [Production rules, thresholds and routing evidence](homelab-v2/backup-production-validation.md#scheduling-and-monitoring)

### Candidate backup notification semantics

A firing notification reports that the predicate evaluated as firing. A resolved notification reports that the instance stopped firing. Verify telemetry and condition-specific evidence before closing a workload incident, and verify the affected monitoring coverage before closing a monitoring incident. During sustained telemetry loss the numeric workload predicates can still fall to zero and stop firing. Resume the workload investigation when the feed returns, including when the original predicate fires again. `MissingSeries` on a resolved instance means Grafana lost the series supporting that instance.

Apply first-match routing within the reviewed backup scope. Match `DatasourceError` and `DatasourceNoData` first by exact `alertname` and a `rulename` allowlist derived from the reviewed backup alert names. Match native backup alerts by their reviewed alert names and `condition`, routing pipeline and workload coverage conditions before the ordinary workload fallback. Stop sibling evaluation for each match. Keep `condition`, `severity` and `service` identity labels stable. Route generated incidents as critical using the monitoring route and explicit message severity, regardless of inherited labels. Group generated incidents by `alertname` and `datasource_uid`. Keep `rulename` in each message entry, allowing additional rule failures to appear as grouped updates.

Use policy-based delivery for these candidates so direct per-rule contact selection cannot bypass the matcher order. The logical monitoring and workload routes can share one approved Discord destination. Keep resolved delivery enabled. The separate V2 contact point uses the reviewed title and message templates. Each entry shows the alert's own status, with shared explanations for statuses present in the group. Generated alerts use datasource and originating rule details in place of inherited workload annotations. Grouped rule-name display in Discord remains unverified. Keep unrelated Grafana routes outside the backup scope. [Review specification](../configs/monitoring/backup-status-alerts.candidates.yml) · [Message template](../configs/monitoring/backup-status-notifications.candidate.tmpl) · [Grafana No Data and Error routing](https://grafana.com/docs/grafana/latest/alerting/fundamentals/alert-rule-evaluation/nodata-and-error-states/)

## Alert Rules

### Critical Backups Stale

**Purpose:** Detect stale backups for services classified as critical.

**Owner-confirmed PromQL after Paperless migration**

```promql
homelab_backup_age_seconds{backup=~"n8n|authelia|homepage-stack|ddns|caddy|vikunja"}
```

The owner removed Vaultwarden earlier and removed only Paperless at the Paperless cutover. The legacy metric producer remains active. Independent Grafana readback, evaluation of the remaining workloads and verification of the configured threshold remain open. [Paperless monitoring evidence](homelab-v2/backup-production-validation.md#paperless-monitoring-acceptance) · [D.6 production evidence](homelab-v2/backup-production-validation.md#d6-vaultwarden-production-migration)

**Threshold:** Configured critical-backup maximum age. Needs verification in Grafana UI.

**Evaluation timing:** Needs verification in Grafana UI.

**No Data handling:** Needs verification in Grafana UI. Confirm that missing metrics are handled intentionally and are not silently masking a failed collector.

**Severity label:** `severity=critical`

**When it fires:**

1. Query `homelab_backup_age_seconds` in Prometheus and identify the stale backup series.
2. Inspect `/var/lib/node_exporter/textfile_collector/backup_status.prom` for the affected backup.
3. Confirm the relevant backup script last completed successfully.
4. Confirm the backup destination was available when that backup was expected to run.
5. Inspect the selected archive under `/mnt/backupshare/<stack>/archive/` when the share is mounted.
6. Check the active scheduler for the affected workload.

### Vaultwarden legacy alert rollback

For an owner-approved alert rollback, capture the current **Critical Backups Stale** rule privately. Confirm the legacy collector is running and Prometheus has a Vaultwarden freshness series. Change only the allowlist, restoring `vaultwarden` alongside the existing workloads. The saved pre-cutover query was:

```promql
homelab_backup_age_seconds{backup=~"vaultwarden|n8n|authelia|homepage-stack|ddns|caddy|vikunja|paperless"}
```

Keep any later approved allowlist edits and preserve the rule's threshold, evaluation, labels and routing. Read back the saved query in Grafana, check all expected legacy series and verify that the legacy rule evaluates and delivers through its existing route. Keep V2 coverage during the handoff. Any temporary V2 silence during rollback must match only Vaultwarden workload instances and leave shared telemetry and other workloads' coverage in place. [Scheduler rollback](homelab-v2/backup-deployment-engineering.md#vaultwarden-production-rollback)

### Paperless legacy alert rollback

With owner approval, save the current Critical Backups Stale rule and verify the legacy Paperless freshness series. Add only `paperless` to the current allowlist, preserving later approved edits, thresholds and delivery settings. Verify saved rule evaluation and delivery before withdrawing Paperless V2 coverage. [Scheduler rollback](homelab-v2/backup-deployment-engineering.md#paperless-production-rollback)

### Standard Backups Stale

**Purpose:** Detect stale backups for services classified as standard/non-critical.

**Owner-reported PromQL after Immich migration**

```promql
homelab_backup_age_seconds{backup=~"logging|arr|vpn|jellyfin|speedtest-tracker|monitoring"}
```

The owner removed only `immich-postgres` from the standard allowlist, confirmed the rule was saved and evaluates normally, and left **Critical Backups Stale** unchanged at the time of that edit. Immich uses the shared V2 monitoring and Discord routes. Independent Grafana API readback, post-change per-series evaluation and verification of the legacy threshold remain open. Historical metric series can remain in Prometheus. [Production monitoring evidence](homelab-v2/backup-production-validation.md#v2-monitoring) · [Legacy transition evidence](homelab-v2/backup-production-validation.md#legacy-monitoring-and-outstanding-work)

**Threshold:** Configured standard-backup maximum age. Needs verification in Grafana UI.

**Evaluation timing:** Needs verification in Grafana UI.

**No Data handling:** Needs verification in Grafana UI.

**Severity label:** `severity=warning`

**When it fires:**

1. Identify the stale series in Prometheus.
2. Check the textfile collector output and metric timestamp/age.
3. Check the corresponding backup archive when `/mnt/backupshare` is mounted.
4. Review backup-script output or operational scheduler logs.
5. Do not treat an intentionally unmounted desktop backup share as an immediate failure; determine whether the backup age exceeded its allowed window.

### Immich legacy alert rollback

For an owner-approved rollback, retain a protected copy of the current **Standard Backups Stale** rule. Confirm the legacy collector is running and verify Immich freshness in Prometheus after an approved legacy backup. Restore only `immich-postgres` to the current standard allowlist. The pre-cutover selector was:

```promql
homelab_backup_age_seconds{backup=~"immich-postgres|logging|arr|vpn|jellyfin|speedtest-tracker|monitoring"}
```

Preserve any later approved selector edits, the critical rule, and the existing threshold, evaluation, labels and routing. Read back the saved rule in Grafana and verify legacy evaluation and delivery through the existing route. Keep V2 coverage in place during the handoff. Scope any approved temporary V2 silence to Immich workload instances and keep shared telemetry alerts active. [Scheduler rollback](homelab-v2/backup-deployment-engineering.md#immich-production-rollback)

### Prometheus Target Down

**Purpose:** Detect when Prometheus cannot scrape node-exporter, cAdvisor, or the Pi-hole LXC target.

**PromQL/query shape:**

```promql
up
```

**Grafana condition:** Reduce using **Last**, then apply a threshold of **is below 1**.

The raw `up` metric is used because `up == 0` may return no series while every target is healthy. Using `up` with Grafana's **Reduce Last** and **Threshold is below 1** condition preserves healthy series and avoids treating the normal healthy state as No Data.

The Grafana query may further filter or group by `job` and `instance`; verify the exact selector in the Grafana UI.

**Threshold:** One or more expected targets report `up = 0`.

**Evaluation timing:** Needs verification in Grafana UI.

**No Data handling:** Needs verification in Grafana UI.

**Severity label:** `severity=critical`

**When it fires:**

1. Open Prometheus **Status > Targets** and identify the failed job/instance.
2. Check the target's last error and last scrape time.
3. Confirm network reachability from Prometheus to the target.
4. For the node job, check `host.docker.internal:9100`.
5. For cAdvisor, check `cadvisor:8080` on the monitoring network.
6. For Pi-hole LXC, check `192.168.1.53:9100` and the LXC/network path.

### OptiPlex Root Disk Above 85%

**Purpose:** Warn when the OptiPlex root filesystem exceeds 85% usage.

**PromQL/query shape:**

```promql
100 * (1 - (
  node_filesystem_avail_bytes{mountpoint="/",fstype!~"tmpfs|overlay"}
  /
  node_filesystem_size_bytes{mountpoint="/",fstype!~"tmpfs|overlay"}
)) > 85
```

The exact instance/device filters need verification in the Grafana UI so the rule targets the OptiPlex node rather than the Pi-hole LXC.

**Threshold:** Root filesystem usage above `85%`.

**Evaluation timing:** Needs verification in Grafana UI.

**No Data handling:** Needs verification in Grafana UI.

**Severity label:** `severity=warning`

**When it fires:**

1. Confirm the alert instance is the OptiPlex node.
2. Check root filesystem usage and inode usage.
3. Identify large Docker data, logs, caches, archives, or temporary files.
4. Confirm `/mnt/media` and `/mnt/backupshare` have not failed to mount in a way that redirected writes onto the root filesystem.
5. Avoid deleting data until ownership and retention requirements are understood.

### Backup Share Above 85%

**Purpose:** Warn when the mounted backup share exceeds 85% usage without alerting merely because the desktop-hosted share is intentionally unmounted.

**PromQL/query shape:**

```promql
100 * (1 - (
  node_filesystem_avail_bytes{mountpoint="/mnt/backupshare"}
  /
  node_filesystem_size_bytes{mountpoint="/mnt/backupshare"}
)) > 85
```

The exact instance/device filters need verification in the Grafana UI.

**Threshold:** Backup share usage above `85%` while mounted and emitting filesystem metrics.

**Evaluation timing:** Needs verification in Grafana UI.

**No Data handling:** `OK`. The desktop-hosted share may be intentionally unmounted.

**Severity label:** `severity=warning`

**When it fires:**

1. Confirm `/mnt/backupshare` is currently mounted.
2. Check filesystem capacity and identify which stack archive directories consume the most space.
3. Confirm backup retention cleanup is running as intended.
4. Check for unexpected duplicate archives or failed partial backups.
5. Do not delete the newest known-good backup without confirming another valid restore point exists.

## Manual Metric Verification

### Inspect The Textfile Collector

Run on the OptiPlex host:

```bash
cat /var/lib/node_exporter/textfile_collector/backup_status.prom
```

Expected:

- Valid Prometheus text exposition format.
- One or more `homelab_backup_*` metrics.
- No secret values in labels or metric content.

### Query node-exporter Directly

```bash
curl -s http://127.0.0.1:9100/metrics | grep '^homelab_backup_'
```

If node-exporter is checked from another trusted host, use the OptiPlex's private address instead of `127.0.0.1`. Do not expose node-exporter publicly.

### Query Prometheus

Use the Prometheus expression browser:

```promql
homelab_backup_age_seconds
```

Or query the local Prometheus HTTP API:

```bash
curl -sG http://127.0.0.1:9090/api/v1/query \
  --data-urlencode 'query=homelab_backup_age_seconds'
```

If the metric exists in node-exporter but not Prometheus, check the node target's scrape status and the textfile collector configuration.

## Verify Prometheus Targets

Open the internal Prometheus targets page:

```text
http://127.0.0.1:9090/targets
```

Or query the API:

```bash
curl -s http://127.0.0.1:9090/api/v1/targets
```

Expected jobs from repository configuration:

| Job | Target |
|---|---|
| `node` | `host.docker.internal:9100` |
| `cadvisor` | `cadvisor:8080` |
| `pihole-lxc` | `192.168.1.53:9100` |

Review each target's health, last scrape time, and last error.

## Discord Notifications

Grafana sends alerts to Discord through a contact point and custom notification template. Webhook URLs and credentials are intentionally not documented here.

### Test The Contact Point

1. Open the internal Grafana UI.
2. Go to **Alerting > Contact points**.
3. Select the Discord contact point.
4. Use Grafana's **Test** function.
5. Confirm a test message arrives in the intended Discord channel.
6. Confirm the custom template renders alert name, state, severity, and useful labels/annotations as expected.

If the test fails, check Grafana's error message and contact-point configuration without copying the webhook URL into tickets or Git.

## Temporarily Silence An Alert

Use a Grafana silence/mute timing rather than deleting or weakening the alert rule.

1. Open **Alerting > Silences** in Grafana. Depending on the Grafana version, this may appear under **Alerting > Alert rules** or **Alerting > Notification policies**.
2. Create a silence that matches the narrowest useful labels, such as the alert name, instance, job, or service.
3. Set an explicit start time, end time, owner, and reason.
4. Confirm unrelated critical alerts are not matched.
5. Remove or allow the silence to expire after maintenance.

If Grafana uses mute timings instead of silences for the current rule path, create a temporary mute timing and attach it through the relevant notification policy. Needs verification in the Grafana UI.

## Responsibilities And Separation

- Grafana-managed alerts: infrastructure health, disk capacity, Prometheus target status, and backup freshness.
- Uptime Kuma: service availability checks.
- Prometheus: metric collection and query source.
- node-exporter textfile collector: backup freshness metric publication.
- Discord: notification delivery only; it is not the source of alert state.

## Known Limitations

- Grafana alert rules, contact points, notification policies, and custom templates are configured through the Grafana UI unless later provisioned as code.
- Exact backup alert label selectors, stale thresholds, evaluation intervals, pending durations, and most No Data/error settings are not present in this repository and need verification in the Grafana UI.
- A deliberately unmounted backup share produces no filesystem data; the backup-share-fullness rule therefore uses **No Data = OK**.
- **No Data = OK** for share fullness must not replace stale-backup alerting. Backup age remains the primary signal that expected backups are not occurring.
- Discord delivery depends on external service availability and valid contact-point configuration.
- The producer and scheduler for `backup_status.prom` are outside the repository and need operational verification.

## Future Improvements

- Provision Grafana alert rules, contact points, notification policies, and templates as code.
- If immediate provisioning is not practical, export and securely retain Grafana alerting resources for recovery and review.
- Document exact backup metric labels and stale thresholds in version-controlled, non-secret configuration.
- Add periodic alert tests for Discord delivery, target-down detection, disk thresholds, and stale-backup detection.
