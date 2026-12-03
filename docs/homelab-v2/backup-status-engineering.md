# Backup status reporting and alert candidates

Phase 1.3e adds a candidate writer, collector and alert expressions for Vaultwarden, Immich, Paperless and local Restic. Production uses node-exporter textfile metrics, Prometheus, Grafana-managed alerts and Discord. The operator reports root cron runs `/usr/local/bin/homelab-backup-status.sh` about every 15 minutes and it writes `/var/lib/node_exporter/textfile_collector/backup_status.prom`. Current alert thresholds reported by the operator are 72 hours for critical backups and 168 hours for standard backups. Verify the deployed selectors, policies and evaluation settings privately before cutover. [Operational alerting](../alerting.md) · [December backup audit](../audits/backup-reconciliation-2026-12-02.md)

File modification times cannot establish that all Paperless artifacts were captured together or that Immich media coverage was verified. The old calculated age can freeze after collector failure. The legacy design offers limited destination verification and lacks local Restic recovery coverage, durable attempt outcomes and a reliable collector heartbeat alert. Keep the existing producer, metric file and alerts active during the candidate rollout.

## Runtime and trust

Use [backup-status.py](../../scripts/monitoring/backup-status.py) with its adjacent [evidence reader](../../scripts/monitoring/backup_evidence.py) from a trusted release. It requires Linux procfs and Python 3.10+ standard library. Run the writer and collector as root in production. Supply explicit `--config` and `--state-dir` arguments. Proposed locations are protected configuration under `/etc/homelab` and a pre-provisioned root-owned mode-0700 status directory at `/var/lib/homelab/backup-status/`. Supply `--output-dir /var/lib/node_exporter/textfile_collector` only during an approved integration. The collector writes only the fixed `homelab_backup_v2.prom` metric path there.

The configuration, local directories and state files use canonical absolute paths and reject symlink components. Local directory ownership and write permissions must prevent unprivileged replacement. A root-owned sticky ancestor may protect a private child such as a disposable test directory. Keep configuration root-owned with no group/other write permission. Use local ext4, XFS, Btrfs or tmpfs for configured local directories. Use persistent storage for status and locks across reboots. The output directory must allow the node-exporter process to traverse it and read the root-owned mode-0644 candidate file. Validate effective ACLs, runtime mounts and reader identity at deployment. Keep trusted publisher access to completed recovery directories, including server-side CIFS access controls.

Example of a configuration with all candidates awaiting rollout:

```json
{
  "schema_version": 1,
  "probe_seconds": 3,
  "workloads": {
    "vaultwarden": {"enabled": false, "destination": null},
    "immich": {"enabled": false, "destination": null},
    "paperless": {"enabled": false, "destination": null},
    "restic": {"enabled": false, "destination": null}
  }
}
```

Supply `destination` before enabling a workload. It contains `root` (the exact recovery-set publication directory), `mount` (the containing mount target), `fstype` (`cifs` for the three application workloads, `ext4` for local Restic) and `source` (exact decoded mount source as shown by kernel mount metadata). Immich and Restic additionally require `repository_id` from approved authenticated repository discovery. For local Restic the publication directory is the backup's `LR_STATUS_ROOT`, which is separate from the repository. For Immich use `IM_RECORD_ROOT`. Configure status, exporter output and publication roots separately. Keep repository IDs and host configuration private. A disabled workload can retain a configured destination for reviewed historical reconciliation. It can also receive reviewed restore evidence. Collection skips its state and destination until enablement.

## Version 1 local status and writer interface

Each workload has one mode-0600 `<service>.json` with `schema_version: 1`. Use the writer to create or update it. It validates the complete versioned document, takes a nonblocking exclusive local writer lock, then persists by same-directory atomic replacement with file and directory synchronization. Retain the stable lock inode. Attempts use opaque random IDs and reject stale completions, concurrent transitions and wall-clock rollback detected from prior start/finish timestamps. Keep the host clock synchronized. Protect local status from manual edits. A missing file represents unknown evidence. Repair a corrupted status file from reviewed evidence with writers paused.

| Status field | Durable evidence |
|---|---|
| `attempts` | Latest attempt per operation, including its ID, Unix start, deadline, nullable finish and exit code, finite outcome and reported destination verification. Duration is finish minus start. |
| `recovery` | Latest validated point by conservative capture time, with exact recovery ID and any repository and snapshot IDs, canonical consistency classification, manifest digest, artifact sizes, publication time if known and validation provenance. |
| `service_recovery` | Latest explicitly assessed required service recovery outcome with observation time. An attempt with no assessment, including lock contention, leaves this value in place. |
| `maintenance` | Latest completed execution result and last successful completion for each Restic operation, plus the last trusted retention counts when supplied. Lock contention, retryable unavailability and interruption have separate attempt states. |
| `restore` | Latest explicitly supplied restore exercise result and last successful exercise time. Keep scope, exact restored content, application behavior and timing evidence separately in private exercise reports. |

Use `backup-status.py --config PATH --state-dir PATH` followed by one of these commands:

| Command | Contract |
|---|---|
| `start SERVICE --timeout-seconds N [--operation OP]` | Begins an attempt and returns its ID to the trusted launcher. The deadline is a lease for reporting, with a maximum of seven days. A live attempt blocks replacement. Once its deadline passes collection reports abandoned and another start can replace it. The lease alone gives no authority to start a backup over an old process. |
| `finish SERVICE --attempt ID --outcome STATE --exit-code N [--operation OP]` | Finishes exactly that attempt. Optional `--destination` records `unknown`, `verified`, `unavailable` or `wrong_mount`. Use `--service-recovery ok\|failed` only for explicit Vaultwarden or Paperless evidence. Supply `--recovery-id ID --published-at UTC` only after observing validated publication from that invocation. |
| `finish restic --operation retention ... --counts R7 C7 R14 C14` | On successful maintenance, optionally records baseline and extended retained/candidate counts from both policy summaries. Their totals must match and the extended policy must retain at least as many. |
| `reconcile SERVICE --recovery-id ID [--published-at UTC]` | Explicit reviewed import of a completed point from the configured destination. Rehashes all declared artifacts once and never changes attempt state. The reviewer must confirm provenance and any exact Restic verification externally before using this command. An older or equal capture cannot replace the current record. |
| `restore SERVICE --result success\|failed --observed-at UTC` | Records a separately reviewed exercise outcome with monotonically increasing observation time. |
| `collect --output-dir PATH` | Publishes candidate metrics. Does not run backups, restores, maintenance or retention. |

Operations are `backup` for all workloads and `structural`, `full_data` and `retention` for local Restic. A finished attempt may be `success` (exit 0), `failed` (nonzero), `destination_unavailable` (retryable exit 75 with unavailable destination), `lock_contended` (73), or `interrupted` (129, 130, 137 or 143). Writer/collector exit 73 denotes status lock contention or a stale update. Exit 74 denotes invalid configuration, evidence or local I/O. Use ISO UTC timestamps with seconds for CLI input. Local epochs must be at least 2020-01-01 and within 60 seconds of the reporting clock. Correlated new publications require attempt start ≤ capture ≤ observed publication ≤ finish.

Phase 1.3f must acquire a stable scheduler-side invocation lock before starting an attempt. Retain each token in private invocation state, parse only allowlisted structured events from the actual child, and use the child's true exit status. The backup's own lock remains authoritative for backup and maintenance concurrency. A second scheduler launch should skip contention without replacing the first invocation's running status. If the backup process itself returns contention, record it on that invocation's existing token. Use bounded, job-specific deadlines that cover graceful cancellation and post-publication reporting. Release or supersede a lease only after verifying the underlying process has stopped. For a crash, surface the expired lease. A delayed finalizer can finish it only while its token is still current.

For Vaultwarden, Immich and Paperless, pair the child publication event with the exact recovery ID and timestamp after the completion marker. For Restic, the merged job logs `outcome=validated` with the exact recovery ID only after the marker. The launcher can record UTC when it observes that event, an upper bound on actual publication time. Keep it separate from snapshot capture time. A small publisher hook could report exact completion time in Phase 1.3f if needed. The launcher uses the exact recovery ID, never the newest directory. If a validated publication precedes a later cleanup or service recovery failure, the launcher can report both in the same finish update. Restic exit 3, retryable unavailability, lock contention and interruption cannot register success. A zero exit alone never advances capture freshness. If publication evidence cannot be verified during finish, persist the attempt outcome without a recovery reference and reconcile the point explicitly later. When scheduling maintenance, map `check` and `check-data` to structural and full-data result evidence and accept retention counts only from both expected completed dry-run summaries of that invocation.

## What recovery evidence means

| Workload | Exact artifact set, in manifest order | Timestamp used for freshness |
|---|---|---|
| Vaultwarden | `vaultwarden.tar.gz`, `capture.txt` | `captured_at_utc`, taken during quiescence |
| Immich | `recovery-point.txt` | `database_captured_at_utc`, before database export and the media walk |
| Paperless | `application.tar.gz`, `database.sql.gz`, `broker.tar.gz`, `capture.json` | `capture_started_at_utc` after quiescence, with database capture required to fall between capture start and end |
| Local Restic | `snapshot.json` | `capture_started_at_utc`, at the beginning of the live backup |

Every record needs exactly the listed names, `SHA256SUMS` and an empty `.complete/` marker. The verifier opens known filenames without following symlinks, rejects unexpected entries and multiply linked regular files, compares pinned mount IDs, and rejects arbitrary names in manifests. It validates supported metadata versions and time order, hashes the small metadata file and checks it against the manifest. Immich must name the expected repository, full snapshot ID and the merged validation classification for exact media structure and capture readback. Local Restic must match the expected repository, full snapshot ID and the merged authenticated-metadata validation and supplemental live-filesystem classifications.

The writer trusts the exact completion event emitted by the reviewed backup process after that process validates and publishes its artifacts. Neither a marker alone nor a directory listing advances freshness. The periodic collector compares the exact recorded manifest checksum, metadata and artifact sizes against the local record. It reads only nominated sets and small documents. A same-size archive change can escape a lightweight check. Show later presence, structural verification, pack-data verification and actual restore evidence independently. Immich's reference record supplies evidence about the snapshot that was originally verified. Ongoing repository integrity and cross-file consistency require separate checks. The local Restic backup is a same-SSD supplemental live-filesystem copy and cannot satisfy critical application RPOs. [Shared publication protocol](backup-engineering.md) · [Immich engineering](immich-backup-engineering.md) · [Local Restic engineering](restic-backup-engineering.md)

The collector bounds each enabled workload's destination probe with a separate process deadline of 1–10 seconds. It checks the kernel mount table before opening a candidate and validates the opened mount's ID, filesystem type and source. It rejects nested redirects on the path to the exact expected set. Mount absence, an autofs-only placeholder, I/O errors and timeouts retain last successful local evidence and make current presence unknown. A wrong mount is separately classified. An accessible verified mount with a missing expected record or artifact has presence state missing. Invalid manifests, metadata or linked entries have presence state invalid. If a probe is stuck in kernel I/O beyond KILL, its inherited collector lock prevents a second collector from piling on. No kernel guarantee about prompt process termination is assumed. Local status and metric writes should be on a reliable local filesystem.

## Metric contract

All exported values under `homelab_backup_v2_*` are gauges. Timestamp values are Unix seconds. Ages are evaluated at query time. The exposition carries no sample timestamps. Labels are bounded to `service` (`vaultwarden`, `immich`, `paperless`, `restic`), `operation` (`backup`, `structural`, `full_data`, `retention`, `restore` as applicable) and `policy` (`baseline`, `extended`). Backup IDs, filesystem and repository paths, filenames and diagnostics are kept out of metrics. Collectors publish one expected row per workload regardless of rollout state.

| Suffix after `homelab_backup_v2_` | Labels and values |
|---|---|
| `enabled`, `status_valid`, `recovery_known` | Service, 0/1. Missing local state is valid unknown evidence. Malformed state has `status_valid=0`. |
| `capture_timestamp_seconds`, `publication_timestamp_seconds` | Service, known time of the nominated point or -1. A reviewed import may have a capture time with unknown publication time. |
| `attempt_timestamp_seconds`, `attempt_finish_timestamp_seconds`, `attempt_exit_code`, `attempt_duration_seconds` | Service and operation, -1 when unknown or not finished as applicable. |
| `attempt_state` | Service and operation. 0 unknown, 1 running, 2 success, 3 failed, 4 retryable destination unavailable, 5 lock contended, 6 interrupted, 7 abandoned. |
| `service_recovery_failed` | Service, -1 unknown, 0 assessed OK, 1 failed. |
| `destination_state`, `attempt_destination_state` | Service (current probe), or service and operation (attempt evidence). 0 unknown, 1 verified, 2 unavailable, 3 wrong mount. |
| `recovery_presence_state` | Service. 0 unknown, 1 presence verified, 2 missing, 3 invalid. A known previously validated capture remains visible through a later presence failure. |
| `collector_healthy`, `collector_timestamp_seconds` | No labels from the exporter. Health is 0 if any enabled local status file is invalid, otherwise 1. Each completed collection reports a new heartbeat, even with all workloads pending. |
| `check_result`, `check_timestamp_seconds`, `check_last_success_timestamp_seconds` | Service and operation for Restic maintenance and explicitly observed restore results. Result is 0 unknown, 1 success, 2 failed. Times use -1 for unknown. |
| `retention_retained`, `retention_removal_candidates` | Restic by policy, -1 if the last successful retention evaluation supplied no counts. |

The collector takes a separate stable local flock, validates all emitted names, labels, types and uniqueness, and publishes from a same-directory temporary file with a `.tmp` suffix and atomic rename. A failure before rename preserves the previous valid file. A successful collection that detects malformed status produces health 0 and unknown evidence for that service. Consumers can still see valid evidence from other workloads. The previous metric file remains visible through collector crashes, so alerts must check the Unix heartbeat. node-exporter collects `*.prom` and exposes `node_textfile_scrape_error`. [node-exporter textfile collector](https://github.com/prometheus/node_exporter#textfile-collector)

## Alert candidates and missing data

The [candidate definitions](../../configs/monitoring/backup-status-candidates.rules.yml) emit numeric 0/1 signals with fixed `condition` and `severity` labels and a workload label where applicable. These are review and lab rules. The [Grafana alert review specification](../../configs/monitoring/backup-status-alerts.candidates.yml) pairs each signal with an alert name, severity and proposed pending time. The target selector uses the repository's `node` job and configured target. Verify actual `job`, `instance`, filesystem mount, type and device labels before adopting them, especially in a multi-host datasource. The missing-target signal covers this expected node-exporter target. Continue using existing infrastructure alerts for the other targets.

```promql
time() - homelab_backup_v2_capture_timestamp_seconds{job="node",instance="host.docker.internal:9100",service="vaultwarden"}
```

Use the raw expression for inspection with `recovery_known=1`. For alerting use the enabled, known and healthy-stream gates in the candidate rules. Select a candidate signal in Grafana and apply Reduce Last with threshold above 0.5:

```promql
homelab_backup_v2_candidate_signal{condition="recovery_age",severity="critical"}
```

| Signal | Threshold or trigger |
|---|---|
| Validated capture age | Vaultwarden warns at 4.5h, critical at 6h. Immich and Paperless warn at 18h, critical at 24h. Local Restic warns at 36h, critical at 48h as an operational target. The warning ends at the critical threshold. |
| Execution and recovery | Warn on non-retryable failure, unexpected interruption, abandoned execution and accessible-but-missing/invalid registered sets. Page on assessed service/dependency recovery failure. The same failure suppresses the generic backup-failure signal. |
| Missing evidence | Enabled critical workload with no validated capture is critical, and enabled local Restic with no point is warning. Route missing individual series as telemetry warnings. |
| Pipeline | Warn for collector heartbeat absent, future beyond clock tolerance, stale at 45 minutes or collector status invalid. Warn on node-exporter textfile scrape errors. Page if the expected node-exporter target is down or absent. A healthy collector with all workloads disabled still emits its heartbeat and workload rows. |
| SSD | Warn below 35 GiB available and critical below 20 GiB, with mutually exclusive thresholds. Warn if the expected SSD series is missing while the node target is up. |
| Restic maintenance | Warn on no successful structural or full-data evidence or when elapsed time exceeds 8 or 100 days respectively. Warn on latest failed maintenance checks or retention evaluation independently of last success. |

A retryable destination outage or contention alone does not page. Treat retries as bounded scheduling work and use capture age to surface missed objectives. Enable the missing-evidence and maintenance gates as each workload cutover is approved. Validate the review specification's proposed pending times against actual scrape timing, the candidate collector cadence, and retry and maintenance windows. Stage enablement after an initial candidate run. Avoid a delay that moves critical notification materially beyond an approved RPO.

PromQL comparisons normally filter. Boolean comparisons keep numeric zero for healthy matching samples, but still drop unmatched series. The candidate signals use fallback vectors and an independent four-service inventory to distinguish a missing workload sample from a healthy result or a missing collector. Target, collector and workload outcomes cover different failure layers. Treat genuine Grafana No Data or Error from these dense queries as a telemetry or datasource incident and route it separately. Avoid setting No Data/Error to OK for the whole backup alert set. Verify the Grafana version's missing-series behavior, dashboard display, policy routing and resolved notifications. Keep the existing backup alerts until independent verification of replacement coverage and Discord delivery. [Prometheus operators](https://prometheus.io/docs/prometheus/latest/querying/operators/) · [Grafana No Data and Error](https://grafana.com/docs/grafana/latest/alerting/fundamentals/alert-rule-evaluation/nodata-and-error-states/)

## Lab validation and cutover

Run `bash tests/monitoring/test-backup-status.sh` as an ordinary user. It tests all four publication formats, local manifest and marker validation, private and atomic state updates, parallel writers, expiry and interruption, service recovery, later attempt failures, restore evidence, retention results, timed subprocess cancellation, exposition and isolation of the legacy metric. CIFS discovery is simulated with synthetic mount metadata and real descriptor-based file reads. The CLI test uses a disposable directory on the lab's existing ext4 filesystem. It does not use Restic or mount anything. Run on a host with a trusted temporary directory and local filesystem ownership visible to the test account. The six existing backup regression suites also passed. Genuine Restic 0.16.4 subtests were skipped because the binary was unavailable.

The runner uses `promtool check metrics`, `promtool check rules` and `promtool test rules` if already available. Promtool and ShellCheck were unavailable in this lab. The [rule fixtures](../../tests/monitoring/backup-status-candidates.test.yml) cover healthy disabled workloads, an individual missing series, thresholds, a failed attempt, service recovery failure, stale and absent collector output and an absent scrape target. Run them on a lab host with the deployed Prometheus tool version before adopting these expressions. [Prometheus rule unit testing](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/)

1. In Phase 1.3f, provision versioned releases and protected configuration, wire the attempt and exact publication interface, and test systemd lifecycle, retries, interrupted finalizers and restart behavior. Map both candidate and prior alert signals. Keep all four workloads initially disabled in the candidate config.
2. After change approval, run the candidate collector in parallel with the legacy producer. Verify that node-exporter reads the candidate file and that Prometheus labels match the pinned selectors. Deploy the candidate recording expressions only in an approved configuration change, or use their expanded PromQL in reviewed Grafana-managed alert rules. Test thresholds, missing series, target loss, service recovery failure, desktop absence and restore status in isolation.
3. Enable workloads individually after the backup job, capture record and operational readiness are verified. Integrate dashboard panels for capture age, presence, latest attempt, last successful checks and uncertainty. Test actual Discord firing and resolution before retiring any matching legacy alert. Leave unmigrated workloads covered by the current monitoring.
4. If a cutover fails, pause candidate rules and disable the candidate workloads or collector under change control. Restore the prior approved dashboard, alert rules and scheduler for the affected workload, keeping the legacy metric producer and local status evidence available. Remove candidate-only recording rules from the approved integration after validating rollback. Recheck legacy metric freshness and actual alert delivery. Preserve recovery points and apply the individual backup rollback plan.

Real CIFS authentication and mount loss, acceptance of the installed tool versions and configured selectors, application consistency, full Restic integrity and timed representative restores still need approved runtime evidence. This architecture shares the OptiPlex failure domain. Independent observability remains later infrastructure work.
