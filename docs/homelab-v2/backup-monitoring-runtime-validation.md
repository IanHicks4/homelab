# Phase 1.4h monitoring and scheduler runtime validation

The operator ran these exercises on the isolated backup-validation VM without production or internet access. The deployed backup runtime remained `6655f6a1b6ad6a78181d0a4e8095bbf522128249` after the documentation-only merge of PR #66. The monitoring configuration and notification receiver were lab implementations. Production acceptance and Phases 1.4 and 1 remain open.

## Scheduled Local Restic backup

The existing timer dispatched one eligible regular backup on December 6, 2026 UTC.

| UTC | Observed result |
|---|---|
| 11:55:07 | Eligibility check with no dispatch |
| 12:00:07 | Launcher event `regular` |
| 12:00:10 | Launcher event `success` |
| 12:05, 12:10 and 12:15 | Eligibility checks with no duplicate dispatch |

Durable scheduler state recorded the noon UTC window and selection within it. There was no pending finalization, retry or abandoned attempt. Durable backup status correlated the successful scheduled attempt with automatic recovery registration. **Regular timer-driven Local Restic backup is accepted in isolation.** Scheduled maintenance, destination-outage retry execution and genuine Restic cancellation remain separate gates.

## Monitoring pipeline

The operator used cached digest-pinned Node Exporter 1.12.1, Prometheus 3.14.0 and Grafana 13.2.2 images, with an isolated Python standard-library webhook receiver.

| Component | Lab configuration and evidence |
|---|---|
| Node Exporter | Separate monitoring Docker network, non-root UID/GID 65534, read-only container filesystem and all capabilities dropped. The host PID namespace supplied mount metadata. Only filesystem and textfile collectors were enabled. An empty host directory on the actual ext4 root filesystem and the textfile directory were mounted read-only. Filesystem collection covered the root mount only. Both collectors succeeded, textfile scrape errors were zero, and all four workload metrics were present. Root filesystem total and available bytes matched independent `df -B1 /` values exactly. |
| Prometheus | Server and Promtool versions matched. Two scrape targets were healthy. A lab network alias preserved the reviewed `job` and `instance` selectors. Scrape and evaluation intervals were 15 seconds. The exact reviewed recording rules came from protected Git. All 38 evaluated live without errors. Status, restore results, recovery ages and filesystem telemetry were visible. No native Prometheus alert rules were added. |
| Grafana | SQLite was healthy. The declaratively provisioned Prometheus datasource was read-only. Browser authentication and Explore queries worked. All 23 reviewed candidates were translated into lab provisioning with stable deterministic rule UIDs and the original names, labels, severity, annotations and pending periods. Evaluation used a one-minute interval, an instant query, Reduce Last and a threshold above 0.5. No Data and Error states were explicitly configured. The local webhook policy included resolved notifications. |

Node Exporter ran without a whole-host-root bind, Docker socket or access to backup credentials. The restricted probe is a validated lab design. Production use requires separate review. The Grafana provisioning and receiver remain operator lab artifacts. The repository recording rules and alert specifications are unchanged.

## Notification exercises

All eight controlled exercises passed within the tested scope. The receiver was local to the lab. Production Discord firing and resolved delivery remain unverified.

### MON-01 — Initial firing notifications

Five genuine alert instances fired across two managed rules. Vaultwarden and Paperless had critical recovery freshness breaches. Vaultwarden, Paperless and Immich had interrupted-operation warnings. All five reached the receiver with the correct service, condition and severity. Requests returned HTTP 200. Firing-to-receipt intervals were approximately 15.7–18.3 seconds.

### MON-02 — Exporter unavailable

The operator stopped and restarted the isolated Node Exporter. The target-unavailable critical alert fired and resolved with matching fingerprints. Both delivery intervals were approximately 10.45 seconds. Both scrape targets and the collector heartbeat recovered, and the original five workload conditions returned. Both Immich instances and the existing backup timers stayed operational. This exercise exposed MON-F01.

### MON-03 — Missing collector feed

The operator paused the collector timer and temporarily renamed the metric file, preserving its contents and durable status. Node Exporter stayed scrapeable. Once the outage was established, `collector_missing` was the only active candidate signal. Its critical notification fired and resolved with matching fingerprints and delivery intervals of approximately 17.4 seconds. Collector presence and heartbeat recovered, both timers resumed, and the original five conditions returned. MON-F01 recurred.

### MON-04 — Natural heartbeat staleness

The operator paused collection while leaving the metric file readable with its SHA-256 unchanged. The 30-minute heartbeat threshold and two-minute pending period remained in use. The stale-heartbeat warning fired while all five workload incidents stayed active. The only firing and resolved notifications were for the stale heartbeat. Neither `collector_missing` nor target-unavailable fired. The fingerprints matched and both delivery intervals were approximately 16.54 seconds. The operator refreshed the collector, resumed its timer and removed the temporary recovery timer.

### MON-05 — Prometheus datasource failure

The operator stopped Prometheus while Grafana stayed running. One genuine Grafana `DatasourceError` firing identified the correct datasource and originating rule. The resolved notification matched its fingerprint after Prometheus recovered. Both delivery intervals were approximately 11.91 seconds. The resolved event contained `grafana_state_reason: MissingSeries`. Both scrape targets and all 38 rules recovered, and the original five conditions were visible again.

The error notification inherited workload-specific annotations. Review production templates and routing so operators can tell a datasource failure from an application recovery failure. Notification fan-out remains a potential concern. The short outage did not establish fan-out behavior, all error pending periods or independent No Data behavior.

### MON-06 — Immich interruption predicate resolved

A successful supervised Immich backup took 16.802 seconds and registered recovery point C automatically. The earlier restore assessment stayed intact. The attempt state changed from 6 to 2 and the interruption signal from 1 to 0. A matching resolved notification arrived approximately 112 seconds after recovery publication, with no `MissingSeries` reason. All three exact recovery points and manifests independently verified, and a full Restic data check passed for three snapshots and seven packs. Neither Immich instance restarted. The other four workload conditions stayed active and telemetry stayed healthy.

### MON-07 — Vaultwarden freshness and interruption predicates resolved

The operator restarted the previously stopped original lab instance and verified readiness. A supervised backup succeeded in 774 ms for the observed systemd invocation, increasing completed recovery points from three to four. Historical points and both the prior and new nominated manifests were preserved. The earlier restore assessment stayed intact. The attempt state changed from 6 to 2. Both recovery-age signals and the interruption signal became zero. Matching critical freshness and warning interruption resolutions arrived without a `MissingSeries` reason. Both Paperless control alerts stayed active. The original container was healthy and its HTTP alive endpoint responded. Durable status confirmed the previously outstanding successful Vaultwarden service-recovery assessment.

### MON-08 — Registered recovery point missing

The operator temporarily renamed the latest registered Vaultwarden recovery directory on the same verified CIFS filesystem. Artifact contents and durable status stayed unchanged. The collector distinguished confirmed missing registered evidence from an unavailable destination. The critical `recovery_not_present` signal became 1 and the firing notification reported Grafana expression values A=1, B=1 and C=1. Restoring the directory name returned the signal to 0. The resolved notification reported A=0, B=0 and C=0 and matched the firing fingerprint. Both delivery intervals were approximately 10.88 seconds. The exact four-directory inventory and the registered manifest independently verified. Both Paperless control alerts remained active. This covers missing registered evidence. Corrupt artifacts and other invalid-evidence scenarios remain separate gates.

## MON-F01 — Resolution during telemetry loss

MON-02 and MON-03 reproducibly resolved existing workload alerts when supporting telemetry disappeared. The underlying backup state had not improved. The workload resolution notifications preceded the corresponding telemetry-loss critical notification by approximately 52–55 seconds in MON-02 and 119–122 seconds in MON-03. The original workload conditions fired again when telemetry returned.

MON-04 preserved the incidents with stale, readable telemetry. In MON-06, MON-07 and MON-08 healthy telemetry and verified improvement supported actual predicate resolution. A workload resolution during feed loss is an alert-state transition. Use independent backup or recovery evidence to determine whether the workload improved.

MON-F01 is an operational alert-semantics concern that requires review before production adoption. Options for a separate review include explicit notification wording, aligning telemetry-loss pending periods with workload resolution timing, evaluating Grafana keep-firing behavior and its tradeoffs, and dedicated datasource and telemetry incident routing. [Alerting guide](../alerting.md#isolated-monitoring-validation) · [Remaining acceptance gates](backup-runtime-validation.md#remaining-acceptance-gates)
