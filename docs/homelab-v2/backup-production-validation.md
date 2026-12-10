# Production backup deployment and monitoring evidence

The owner supplied the production observations below. The isolated synthetic exercises are recorded separately. Phase 1.4, Phase 1 and overall production acceptance remain open. [Isolated validation](backup-runtime-validation.md)

## Shared runtime and first Vaultwarden backup

The owner reported deploying shared runtime release `6655f6a1b6ad6a78181d0a4e8095bbf522128249` and running the candidate collector in parallel with the legacy collector. Prometheus ingested the candidate metrics successfully. Legacy cron jobs and alerting were preserved.

For SEC-01, the owner remediated Vaultwarden's sensitive file permissions and provisioned a dedicated restricted SMB share with encryption in transit. The production-wide per-stack audit, backup archive confidentiality, and legacy-share hardening and retirement remain open. [SEC-01 finding](findings-register.md#sec-01-production-permissions-and-backup-confidentiality)

The first supervised production Vaultwarden candidate backup ran on December 8, 2026, at **23:34 UTC**. It completed in **6.801 seconds**, exited **0**, and registered recovery point `20261208T233428Z-9KhzPVkoVb`. The owner verified the archive and manifest, Vaultwarden health and HTTP readiness. Manual and scheduled candidate backup execution were disabled after the exercise. Vaultwarden V2 monitoring stayed enabled. The first exercise verified Prometheus ingestion. The monitoring integration was verified separately under D.4.

## D.4 production monitoring integration

**Passed on December 10, 2026, per the owner.** Prometheus 3.14.0 was recreated using the original image. All three existing scrape targets and all 38 recording rules were healthy. All 15 observed legacy backup metric series were retained. The deployed rules file SHA256 was `00ffc085c2ba1793bcdc10edcb37f37b35461bc793e374484d34333f8c8e1a69`. The repository copy matched that digest and the reviewed PR #68 file. [Authoritative rules and deployment](../alerting.md#production-recording-rules)

The owner deployed Grafana 13.2.2 alerts using the merged PR #73 utility and verified all 23 candidate rules and five scoped notification routes. The five legacy rules, legacy contact point and legacy template matched their pre-deployment inventory. Discord received a genuine Vaultwarden critical freshness notification. After the second supervised backup published and the collector refreshed, the predicate changed from `1` to `0` and Discord received the genuine resolved notification under the revised template. [Deployment runbook](../../runbooks/deploy-grafana-backup-v2.md) · [PR #73](https://github.com/IanHicks4/homelab/pull/73)

### Second supervised Vaultwarden backup

| Item | Owner-reported result |
| --- | --- |
| Start | 2026-12-10 01:36:30 UTC |
| Completion | 2026-12-10 01:36:37 UTC |
| Runtime and exit | 6.913 seconds, exit code 0 |
| Recovery ID | `20261210T013637Z-mx1HjAOEZO` |
| Destination and registration | Destination verified and durable recovery registered |
| Service | Vaultwarden returned HTTP 200 and subsequently reported healthy in Docker |
| Protected workload configuration | Restored byte for byte |
| Candidate schedule during this exercise | Disabled |

MON-F01 retains its accepted residual risk. Deferred monitoring scenarios, functional production restoration, establishment of a production RTO, remaining SEC-01 work and individual scheduler cutover approval remain open. [Monitoring limits](backup-monitoring-runtime-validation.md#phase-14i2-focused-notification-validation) · [SEC-01](findings-register.md#sec-01-production-permissions-and-backup-confidentiality)

## D.6 Vaultwarden production migration

**Accepted by the owner.** The owner performed the scheduler cutover on December 10, 2026, at approximately 02:10 UTC and explicitly accepted the incomplete functional production restoration risk for this migration. These are owner-reported observations.

- The active release remained `6655f6a1b6ad6a78181d0a4e8095bbf522128249`. The original root crontab SHA256 was `78b0a3866d4cc74c76b043e4f51d0ff27a5fc5e35288d2c0e08b3d00bce73ee6`. Only the legacy Vaultwarden entry was commented out. All other entries were preserved.
- Vaultwarden's `scheduled.backup` changed from `false` to `true`, and `manual.backup` remained `false`. The `homelab-backup@vaultwarden.timer` was enabled and active. The shared status collector stayed active, and the other candidate workload timers were inactive at that cutover.
- Vaultwarden now uses the V2 three-hour fixed-UTC schedule, with bounded retries for qualifying destination preflight outages and a six-hour recovery point objective. The legacy script, historical archives and legacy collector are retained. [Schedule and rollback](backup-deployment-engineering.md#vaultwarden-production-rollback)

### First scheduled production backup

| Item | Owner-reported result |
| --- | --- |
| Regular dispatch | 2026-12-10 02:15:01 UTC |
| Completion and exit | 2026-12-10 02:15:08 UTC, exit code 0 |
| Attempt ID | `430d843f-5767-4d06-9484-2241b8ceaaba` |
| Recovery ID | `20261210T021507Z-CEDlMbXFZ0` |
| Manifest SHA256 | `e7f451889b6ef70a5a3f54fbec57f0411e835d0bfcad397c4d2f035a533a3d2f` |
| Capture and registration | Quiesced SQLite. Destination verified and durable recovery registered |
| Scheduler state | No pending retry, finalization or abandoned attempt |
| Application | Docker health healthy and HTTP readiness 200 |
| Next eligibility tick | 02:20:03 UTC. No additional backup. Recovery ID, attempt ID and scheduler window stayed the same |
| Prometheus | New recovery capture age approximately 343 seconds |

### Monitoring transition

The owner had already accepted genuine Discord firing and resolution in D.4. The owner removed the temporary Grafana deployment service account and token, and removed only Vaultwarden from the legacy **Critical Backups Stale** PromQL allowlist. Vaultwarden now uses V2 alert coverage, with all other legacy monitoring retained. The selector change is owner-reported. Independent Grafana readback and evaluation of the remaining workloads were outside this verification. [Selectors and alert rollback](../alerting.md#vaultwarden-legacy-alert-rollback)

Functional production restoration, production RTO, SEC-01, independent encrypted backup protection, MON-F01 residual risk, deferred monitoring scenarios and independent monitoring during primary-host loss remain open. Phase 1 and the overall backup migration remain open. [Acceptance criteria](acceptance-criteria.md)

## Partial recovery on an independent Mint laptop

The owner independently retrieved the application image and transferred the exact registered recovery archive to a Mint laptop. The manifest and SQLite integrity checks passed. The restored database contained one user and 121 cipher records. The restored application started and reached namespace-local HTTPS readiness.

Temporary recovery-environment networking difficulties prevented functional authentication and decryption. The owner intentionally stopped further troubleshooting and verified cleanup. Functional production restore validation and representative recovery timing remain open. No RTO was established and durable restore assessments were left unchanged. [Remaining acceptance gates](acceptance-criteria.md)

## Immich production migration

**Accepted by the owner on December 10, 2026**, following successful scheduled execution and monitoring validation. The production observations below were supplied by the owner. The repository documents the reviewed implementation, and the historical restore and destination-outage retry were verified separately in isolation. [Backup engineering](immich-backup-engineering.md) · [Isolated restore](backup-runtime-validation.md#immich) · [Isolated retry](backup-runtime-validation.md#scheduled-immich-backup-and-destination-outage-retry)

### Readiness and provisioning

- Immich was upgraded from v3.2.2 to v3.4.2 before deployment. All four containers reported healthy and the API returned HTTP 200. Comprehensive post-upgrade functional validation remains unverified.
- The deployed shared runtime remained `6655f6a1b6ad6a78181d0a4e8095bbf522128249`. Immich reused that release without a new shared deployment.
- The media root was `/mnt/media/photos/immich/library`, with approximately 266 GiB observed. The owner completed the persistence review for the identified capture scope and accepted exclusions for regenerable cache and Redis persistence. Additional external-library dependencies remain unverified.
- Restic 0.16.4 provisioned the dedicated encrypted format-2 repository at `/mnt/homelab-backups/immich/repository`, with identity `f6e5a72207ee48ce62aeb0bdb7132bcdfd1fff850f09a973ede2c10217b43a14`. Recovery records are under `/mnt/homelab-backups/immich/recovery-records`. The owner verified the CIFS destination identity and observed SMB 3.1.1 encryption in transit. Effective server-side share permissions remain unverified.
- The owner provisioned protected workload configuration, the Restic credential file and stable invocation and staging locks, and changed the Compose `.env` mode from 0644 to 0600. Settings included a 100 GiB destination reserve, a 2 GiB database dump budget, a 20 GiB incremental remote-write budget and an eight-hour execution deadline. Independent credential retrieval remains unverified. [Open SEC-01 finding](findings-register.md#sec-01-production-permissions-and-backup-confidentiality)

### Initial supervised production backup

The owner enabled manual execution and V2 status collection while keeping scheduled execution disabled, and temporarily paused the legacy root cron entry to prevent overlap. A supervised transient systemd service invoked the reviewed launcher under the existing shared deployment lock.

| Item | Owner-reported result |
| --- | --- |
| Start | 2026-12-10 04:12:18 UTC |
| Database capture | 2026-12-10 04:12:24 UTC |
| Filesystem capture start | 2026-12-10 04:13:29 UTC |
| Filesystem capture end | 2026-12-10 05:51:40 UTC |
| Completion | 2026-12-10 05:52:05 UTC |
| Runtime and exit | 5,987 seconds, exit code 0 |
| Attempt ID | `a1e9099a-064c-47ce-9865-66179eac03d0` |
| Run ID | `6fce8f55-35a8-486e-937f-74f69914900e` |
| Recovery ID | `20261210T055205Z-kLWhPIsz1v` |
| Snapshot ID | `f3e95454b1dd03ebffe42026cc89183a043fa43481a9d4784b88f5ec31eb784a` |
| Manifest SHA256 | `289fbf92e20b97409aacf38fed1f738519f9f07c9fee3932682035b13464c670` |
| Destination | Verified, approximately 288 GiB free |
| Application | All four containers healthy |

The owner listed the exact snapshot from the authenticated repository and verified that it contained the configured media root and capture staging path. The recovery record contained `recovery-point.txt`, `SHA256SUMS` and `.complete`. The `sha256sum -c SHA256SUMS` check passed. Durable status correlated the successful attempt with the exact repository and snapshot, and scheduler state showed no pending work or abandoned attempt.

The record identified scope `verified_upload_root_database_and_configuration`, database format `pg_dump_plain_sql_gzip_no_owner_no_acl`, consistency `online_database_first` and validation `exact_snapshot_media_structure_and_capture_readback`. This establishes exact snapshot verification and captured-artifact readback. Functional production restoration remains deferred.

### V2 monitoring

Immich reused the deployed V2 collector, Prometheus recording rules, Grafana alerts and Discord routes. After initial recovery registration, the owner observed workload enabled, status valid, recovery known, recovery presence state and destination state all at `1`. Successful backup attempt state was `2` and attempt exit code was `0`. All Immich-derived alert signal predicates returned `0`. Warning and critical capture ages were 64,800 and 86,400 seconds, respectively.

During the initial backup lifecycle, genuine Discord firing arrived at approximately 2026-12-10 04:33 UTC and resolution at approximately 2026-12-10 06:03 UTC. The supplied evidence did not retain the notification payload or condition label. Delivery required no artificial production failure, temporary threshold adjustment or additional notification infrastructure. MON-F01 remains mitigated with accepted residual risk. The deferred monitoring scenarios remain open. [Monitoring findings](findings-register.md#phase-14-runtime-and-monitoring-findings) · [Deferred scenarios](backup-monitoring-runtime-validation.md#phase-14i2-focused-notification-validation)

### Permanent scheduler cutover

The owner approved and completed cutover on December 10, 2026, at approximately 06:34 UTC. The final state was `manual.backup=false`, `scheduled.backup=true` and V2 status collection enabled. `homelab-backup@immich.timer` was enabled, active and waiting. The Vaultwarden and shared backup status timers remained active. The legacy script and historical recovery artifacts were retained. The legacy Immich root cron line was left as follows.

```text
# Retired by Homelab V2: 0 3 * * * /srv/docker/immich/scripts/backup-immich.sh >> /srv/docker/immich/backups/backup.log 2>&1
```

Regular windows are 06:00 and 18:00 UTC with five-minute eligibility checks, an 18-hour warning age and a 24-hour RPO. The reviewed scheduler allows at most two retries within the same window for qualifying destination preflight failures. The checked-in systemd timer, scheduler and recording rules corroborate those timing and retry settings. [Schedule and retry design](backup-deployment-engineering.md#window-selection-and-retries) · [Immich rollback](backup-deployment-engineering.md#immich-production-rollback)

### First scheduled Immich backup

| Item | Owner-reported result |
| --- | --- |
| Scheduled window | 2026-12-10 18:00:00 UTC |
| Regular dispatch | 2026-12-10 18:00:01 UTC |
| Database capture | 2026-12-10 18:09:25 UTC |
| Completion | 2026-12-10 18:14:10 UTC |
| Runtime and exit | 849 seconds, exit code 0 |
| Attempt ID | `0c6ba689-a818-4d0b-99e2-c1c7fcd3aa0f` |
| Recovery ID | `20261210T181409Z-VBZCNGJTsr` |
| Snapshot ID | `01400ceb7d49d26a292df27de584c2ef830548b8ef700b49ca1d5eff2f69267a` |
| Manifest SHA256 | `c948562562d444e3d6bb25be01c56a8dfbd5670f61f47f12209705024e16d2ef` |
| Destination | Verified, approximately 286 GiB free |
| Application | All four containers healthy |

The supplied journal covered 2026-12-10 06:35 to 19:00 UTC and showed exactly one regular dispatch. Eligibility checks before the window did not start a backup, and subsequent checks after completion did not dispatch a duplicate. The scheduler registered the window and generation with `pending=null`, `due=null`, `retries=0` and `last_abandoned=null`. Independent Prometheus readback after the scheduled backup was not supplied.

**Derived from the reported measurements.** The incremental run took 14 minutes 9 seconds, approximately 85.8% less time than the initial run. Destination free space decreased by approximately 2 GiB across the two observations. That measurement reflects total destination consumption and cannot isolate repository growth. The database capture interval of 13 hours 57 minutes 1 second met the 24-hour RPO for these two recovery points. Sustained RPO performance remains unverified. Using the reported completion time as the publication endpoint, the database capture-to-publication interval was 4 minutes 45 seconds. The filesystem consistency window cannot be inferred exactly from that interval.

### Legacy monitoring and outstanding work

The owner inspected both legacy freshness selectors in Grafana, left **Critical Backups Stale** unchanged and removed only `immich-postgres` from **Standard Backups Stale**. The owner confirmed the edited rule was saved and evaluates normally. Before the edit, Prometheus contained the 13 remaining legacy workload series plus the historical Immich and Vaultwarden series. The legacy collector remains unchanged and historical series can remain. Independent API readback and post-change per-series evaluation evidence were not supplied. [Final selectors and alert rollback](../alerting.md#standard-backups-stale)

The owner accepted the online database-first consistency risk for this migration. Full independent production restoration, representative production RTO, independent recovery credential and image retrieval, effective server-side share access and verification of additional external-library dependencies remain outstanding. SEC-01, independent encrypted/offsite protection, and deferred isolated failure and monitoring scenarios remain open. Legacy backup data retirement requires separate authorization. Phase 1.4, Phase 1 and the overall V2 backup migration remain open, including Paperless and Local Restic production migrations. [Acceptance criteria](acceptance-criteria.md) · [Roadmap](migration-roadmap.md)
