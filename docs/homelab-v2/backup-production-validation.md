# Production backup deployment and monitoring evidence

The owner supplied the production observations below. The isolated synthetic exercises are recorded separately. Phase 1 was accepted on December 14, 2026 with outstanding Phase 1.4 follow-ups. Overall production acceptance remains open. [Isolated validation](backup-runtime-validation.md)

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

The subsequent reconciliation records [Vaultwarden offsite protection](backup-production-validation.md#immich-and-vaultwarden-offsite-production-deployment) and the [production exercise deferral](backup-production-validation.md#production-recovery-exercise-deferral). Representative production RTO, SEC-01, MON-F01 residual risk, deferred monitoring scenarios and independent monitoring during primary-host loss remain open. [Acceptance criteria](acceptance-criteria.md)

## Partial recovery on an independent Mint laptop

The owner independently retrieved the application image and transferred the exact registered recovery archive to a Mint laptop. The manifest and SQLite integrity checks passed. The restored database contained one user and 121 cipher records. The restored application started and reached namespace-local HTTPS readiness.

Temporary recovery-environment networking difficulties prevented functional authentication and decryption. The owner intentionally stopped further troubleshooting and verified cleanup. Functional production restore validation and representative recovery timing remain open. No RTO was established and durable restore assessments were left unchanged. [Remaining acceptance gates](acceptance-criteria.md)

## Immich production migration

**Accepted by the owner on December 10, 2026**, following successful scheduled execution and monitoring validation. The production observations below were supplied by the owner. The repository documents the reviewed implementation, and the historical restore and destination-outage retry were verified separately in isolation. [Backup engineering](immich-backup-engineering.md) · [Isolated restore](backup-runtime-validation.md#immich) · [Isolated retry](backup-runtime-validation.md#scheduled-immich-backup-and-destination-outage-retry)

### Readiness and provisioning

- Immich was upgraded from v3.2.2 to v3.4.2 before the December 10 backup cutover. All four containers reported healthy and the API returned HTTP 200. Comprehensive functional validation of v3.4.2 was unverified at cutover.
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

The owner accepted the online database-first consistency risk for this migration. Full-library functional production restoration is unverified and further exercises using production artifacts are [deferred by the owner](backup-production-validation.md#production-recovery-exercise-deferral). Representative production RTO, independent recovery credential and image retrieval, effective server-side share access and verification of additional external-library dependencies remain outstanding. [Immich offsite protection](backup-production-validation.md#immich-and-vaultwarden-offsite-production-deployment) was subsequently established for the validated scope. SEC-01 and deferred isolated failure and monitoring scenarios remain open. Legacy backup data retirement requires separate authorization. [Acceptance criteria](acceptance-criteria.md) · [Roadmap](migration-roadmap.md)

### Legacy Immich media cleanup

The owner reported deleting the legacy Immich backup directories named `thumbnails` and `library`. Exclude those copies from current recovery planning. The owner tentatively identified `Backups/immich/library`, consistent with the checked-in legacy script writing to `/mnt/backupshare/immich/library`. The exact location of the deleted `thumbnails` directory and availability of other legacy artifacts remain unconfirmed. At cutover the legacy script was retained and its root cron line was commented out, as recorded above. No later script or scheduler change was reported. Reclaimed capacity and post-cleanup verification of V2 recovery points were not supplied. The original V2 cutover evidence and existing recovery limitations apply. [Immich restore runbook](../../runbooks/restore-immich.md#legacy-dump-and-media-mirror)

### Immich v4.0.1 upgrade

The owner reported the following assessment and maintenance results for the OptiPlex on December 30, 2026. Upstream references include the [v4 migration guide](https://immich.app/blog/v4-migration), [v4.0.1 release notes](https://github.com/immich-app/immich/releases/tag/v4.0.1) and [upgrade instructions](https://docs.immich.app/install/upgrading/).

**Baseline.** All four containers were healthy. Server and Machine Learning ran v3.4.2 via the mutable `release` tag. PostgreSQL 14.19 held about 899 MB with VectorChord 0.4.3 and pgvector 0.8.1 installed. Redis used 7.4 Alpine. SHA-256 checksums for Compose and application configuration matched the reviewed Git revision. With `IMMICH_MEDIA_LOCATION` unset, the owner verified the upload bind mount and six media markers. The anonymous `/data` volume used 4 KB.

**Recovery preparation.** The owner selected a successful V2 point captured at `2026-12-30T18:06:46Z` and published at `2026-12-30T18:09:17Z`, accepting possible loss of later changes instead of running another backup. Checks covered destination identity, recovery paths, completion marker, record integrity and the registered manifest checksum. The owner did not extract the full snapshot or perform a restore.

The owner securely preserved the original application configuration and retained both prior application images under local backup tags, matching them to the running image IDs. Removal has not been reported. These artifacts alone do not establish a supported downgrade path.

**Deployment.** At about 21:42 EST the owner upgraded only Server and Machine Learning, pinning v4.0.1 in the protected production environment file and verifying both resolved Compose image references. PostgreSQL and Redis retained their uptime. The owner deferred a PostgreSQL major upgrade and the optional server cache mount. No storage migration or tracked Compose or application configuration change was needed. Caddy, hardware acceleration, backup implementation and recovery ownership stayed unchanged.

**Application checks passed.** All four containers were healthy. The HDD-backed upload bind mount, six markers, anonymous `/data` volume identity and 4 KB usage, ML cache, read-only configuration mount and acceleration device were preserved. Over HTTPS the API ping returned `pong` and the web interface returned HTTP 200. The owner found no actionable errors in the reviewed logs and reported successful functional testing. Individual user and device coverage was unspecified.

**Recovery evidence pending.** The owner chose to rely on existing scheduling and monitoring for failure detection. The next scheduled backup result, v4.0.1 backup compatibility and recovery from a post-upgrade snapshot still need verification. The [isolated restore](backup-runtime-validation.md#immich) used synthetic data on v3.2.2.

## Paperless production migration

**The owner accepted production backup execution, scheduling and monitoring on December 11, 2026.** The production observations in this section were supplied or explicitly confirmed by the owner during supervised deployment. The coordinated OCR and upload stress tests and the exact-ID restore used synthetic data in the isolated lab. [Isolated validation](backup-runtime-validation.md#coordinated-paperless-follow-on) · [Acceptance criteria](acceptance-criteria.md)

### Runtime, checker and configuration

On December 10 the owner imported the PR #77 merge revision `643d4bc45d90529671fc6c9ea050e0ca9d5d25f3` by verified Git bundle into the protected root-owned deployment repository. All 11 installer artifact checks passed, and staging and atomic promotion succeeded. The previous release, `6655f6a1b6ad6a78181d0a4e8095bbf522128249`, remains available. Existing Vaultwarden and Immich recovery registrations were preserved. Both workloads subsequently completed scheduled backups successfully under the promoted release, and the V2 collector continued normal execution.

The owner installed `homelab-valkey-rdb-checker` version `9.1.5-1` for amd64. The package SHA-256 was `e3a3fc2ef74372480ad9758a49c96d14e0cc58f63bb598195a96f7ebed5349ea`. The root-owned mode-0755 executable at `/usr/bin/valkey-check-rdb` had SHA-256 `11f76c2541c3a31c58babc062469da693e0dec7765c4138973bba3a71d469c44`, matching the isolated checker. It resolved under the restricted launcher PATH and verified the existing production Valkey 9.1.2 RDB with a valid checksum and exit 0. [Managed checker procedure](paperless-backup-engineering.md#managed-checker)

| Setting | Owner-confirmed value |
| --- | --- |
| Paperless | 3.2.1, source revision `7575d6078227ebdb4cf443f263d53ebc7575aa37` |
| App image | `ghcr.io/paperless-ngx/paperless-ngx@sha256:5fa76604a81df6945086e0837b14b56543d137e8ce4f311cc5d9ebe907e74e79` |
| Database and broker | PostgreSQL 18.6, effective engine `postgresql`. Valkey 9.1.2, RDB-only |
| Application root | `/srv/docker/paperless` |
| Protected workload config | `/etc/homelab/backups/paperless.json` |
| Local staging | `/var/lib/homelab/backup-staging/paperless` |
| Publication root | `/mnt/homelab-backups/paperless/recovery-records` on the dedicated HomelabBackups CIFS share |

The protected configuration and locks were root-owned with mode 0600. The existing invocation lock was preserved. Local staging and remote publication appeared root-owned with mode 0700 on Linux. Windows ACL inspection of the publication directory showed inherited FullControl for SYSTEM and Administrators and Modify/Synchronize for the dedicated backup identity. The owner reported manual web and mobile use with no independent automated writers.

| Approved budget | Value |
| --- | ---: |
| Application capture | 1 GiB |
| Database | 256 MiB |
| Destination reserve | 100 GiB |
| Coordination | 120 s |
| Long operation | 180 s |
| Stop | 30 s |
| Broker readiness | 60 s |
| Database readiness | 30 s |
| Application readiness | 90 s |
| Readiness interval | 2 s |
| Readiness probe | 5 s |
| Normal launcher deadline | 600 s |
| Cancellation recovery allowance | 600 s |

The supervised manual run used a transient systemd unit with a 24-minute start ceiling and a 13-minute stop ceiling.

### Production backup and scheduler cutover

| Evidence | Supervised manual | First unattended |
| --- | --- | --- |
| Start or regular dispatch (UTC) | 06:14:22 | 10:00:07 |
| Capture (UTC) | 06:14:47 | 10:00:33 |
| Completion (UTC) | 06:15:28 | 10:01:13 |
| Duration | 66 s | 66 s |
| Recovery ID | `20261211T061429Z-7XVAm0EkRz` | `20261211T100014Z-DKsIRBPjz1` |
| Manifest SHA-256 | `ee9366300c5a0ceffb2a41fff21c8c43328af8a8c4281fa552b115fe2a001cb0` | `cb70676628f9956d2020e372eddf6e324d74169ff4e468604c451ae0782c90b3` |
| Result | Success, exit 0, destination verified | Success, exit 0, destination verified |

Both runs occurred on December 11. For the manual set, the owner independently recomputed all artifact checksums, matched the registered manifest digest, verified the empty completion marker and inspected capture metadata. The recorded consistency was `quiesced_application_and_broker`. The set contained `application.tar.gz` (140,581,260 bytes), `database.sql.gz` (885,014 bytes), `broker.tar.gz` (1,465 bytes) and `capture.json` (1,478 bytes). The app recovered, its container was healthy, and the owner confirmed Paperless functionality.

The owner saved the complete root crontab and commented out only the Paperless 05:35 local entry. The resulting complete crontab preserved unrelated active entries and the previously retired Vaultwarden and Immich entries. No legacy Paperless invocation remained active. The legacy script and archives were retained.

The owner set `manual.backup=false` and `scheduled.backup=true` and enabled and started `homelab-backup@paperless.timer`. Five-minute eligibility checks select regular windows at 10:00 and 22:00 UTC. Qualifying destination preflight outages can receive up to two same-window retries, 30 minutes apart. The off-host RPO is 24 hours.

The first unattended run automatically registered the exact recovery ID. Durable scheduler state showed zero retries and null `due`, `pending` and `last_abandoned`. Subsequent eligibility checks through 18:40 UTC did not dispatch another Paperless backup.

| Observed phase | Manual | Scheduled |
| --- | ---: | ---: |
| Producer fence | 1.36 s | 1.39 s |
| Worker drain | 7.24 s | 7.32 s |
| Worker shutdown | 5.11 s | 5.28 s |
| Coordination start to capture start | 17.63 s | 17.95 s |
| Quiesced capture | 0.74 s | 0.79 s |
| Capture end to verified readiness | 24.58 s | 24.56 s |
| Fence closure to verified readiness | 41.59 s | 41.91 s |
| Total execution | 66 s | 66 s |

Fence closure to verified readiness measures a specific interval in the backup lifecycle. Complete user-visible interruption and disaster-recovery RTO still require separate measurement. The production runs used ordinary workload conditions, with concurrent OCR and slow-upload stress covered in isolation. [Isolated stress and restore results](backup-runtime-validation.md#coordinated-paperless-follow-on)

### Paperless monitoring acceptance

The owner verified the existing V2 collector, Prometheus recording rules and Grafana alert predicates. Paperless uses the shared Discord routes. Workload enabled, status valid, recovery known, recovery presence and destination state each read 1. Backup attempt state was 2 and exit code was 0. All eight Paperless alert predicates read 0. The warning and critical freshness thresholds were 64,800 and 86,400 seconds respectively.

The service-recovery assessment metric read `-1` (unknown, with no separate assessment recorded). The journal, container health and owner-confirmed functionality established successful app recovery. Production restore telemetry remained unknown.

The owner accepted shared Vaultwarden and Immich Discord firing and resolution evidence and did not deliberately induce a production Paperless failure. That was the initial monitoring acceptance. See the later [incident and alert resolution](#december-14-paperless-compatibility-incident-resolution). The owner confirmed removal of only `paperless` from the legacy Critical Backups Stale selector. The Standard selector and legacy metric producer stayed in place. Independent Grafana API readback and post-edit evaluation remain unverified. [Exact selectors and alert rollback](../alerting.md#critical-backups-stale)

### December 14 Paperless compatibility incident resolution

The owner verified that updates to Paperless 3.6.0 and Valkey 9.2.2 crossed the old backup release's compatibility checks. The December 13, 2026 17:00 EST attempt exited 64 before capture. The previous recovery point remained available and the application stayed healthy. The capture-freshness and non-retryable execution alerts fired.

On December 14, the owner successfully promoted corrected release `4def66820460243d90372c69687b580488c60179` from [PR #83](https://github.com/IanHicks4/homelab/pull/83) and installed and verified the managed Valkey RDB checker `9.2.2-1`. A supervised production backup exited 0 in approximately 67 seconds and published validated recovery point `20261214T181229Z-FdeoXyuE8g`. Paperless and Valkey recovered successfully. PostgreSQL 18.7 remained running. The owner disabled manual backup mode and restored normal scheduled operation. Both Paperless incident alerts resolved in Grafana and Discord.

The owner manually pinned all three production Compose images to the reviewed digests. The repository mirrors those pins. [Paperless Compose](../../compose/paperless/compose.yaml) · [Managed checker and container update policy](paperless-backup-engineering.md#managed-checker)

After the NET-02 allowed-host change, the owner confirmed that the Paperless backup timer was active. The first scheduled run after the change remains unverified. [NET-02 Paperless evidence](net-02-ingress-matrix.md#paperless-monitor-compatibility)

### Paperless outstanding work

A functional restore of a production set remains unverified under the [owner-approved exercise deferral](backup-production-validation.md#production-recovery-exercise-deferral). Representative disaster-recovery RTO and sustained 24-hour RPO compliance remain unverified. Independent recovery credential access is owner-confirmed. Credential and image retrieval during disaster recovery and independent encrypted/offsite Paperless protection remain unverified. SEC-01 and production-wide confidentiality remediation, retention policy and authorized cleanup, deferred runtime and monitoring scenarios, and the remaining Phase 1.4 validation and overall V2 gates remain open. [Paperless production rollback](backup-deployment-engineering.md#paperless-production-rollback) · [Findings register](findings-register.md) · [Acceptance criteria](acceptance-criteria.md)

## Local Restic production migration

**The owner completed the Local Restic backup migration, adopted the maintenance schedules and retired the legacy script on December 11–13, 2026.** The owner supplied the production evidence in this section and identified `643d4bc45d90529671fc6c9ea050e0ca9d5d25f3` as the active runtime release. Phase 1 was accepted on December 14, 2026 with outstanding Phase 1.4 follow-ups. Overall production acceptance remains open. [Acceptance criteria](acceptance-criteria.md)

### Repository hardening and supervised backup

- On December 11 the owner paused the legacy Local Restic root cron entry, preserved the other jobs and kept protected copies of the original script, crontab and repository permission inventory. The owner provisioned the existing repository password in a root-owned mode-0400 credential file and verified the authenticated repository identity and all 14 historical snapshots.
- The owner applied root ownership throughout the repository, mode 0700 to directories and mode 0400 to files, then verified historical access. A standalone structural check passed in approximately three seconds. The owner restored two representative files from the oldest exact snapshot ID, independently verified content and metadata, and removed the restored payloads while preserving restricted evidence. The repository encryption identity and password were retained. The owner reported no known unauthorized disclosure. Historical file permissions allowed broader access and remain a documented risk. Unauthorized access or master-key compromise has not been established. [SEC-01](findings-register.md#sec-01-production-permissions-and-backup-confidentiality)
- The supervised V2 backup succeeded in 13.170 seconds, added exactly one snapshot and increased the inventory from 14 to 15. The owner verified the exact recovery registration and manifest, restored two representative files from the newly registered exact snapshot ID, and verified content hashes, ownership, permissions, sizes and timestamps. The owner cleaned the restored payloads and temporary staging and disabled manual backup execution after validation.
- The owner verified Prometheus ingestion and Grafana evaluation and accepted the shared Discord firing and resolution evidence. Restic-specific Discord firing and resolution remain unverified. [Local Restic monitoring](../alerting.md#local-restic-production-monitoring)

### Regular backup scheduler

The owner approved the daily 12:00 UTC backup and completed cutover on December 11. Out-of-window eligibility checks preserved the existing recovery point.

| Unattended backup | Execution (UTC) | Owner-reported evidence |
|---|---|---|
| December 12 | 12:00:07–12:00:19 | Regular dispatch, automatic recovery registration and no duplicate dispatch. Inventory increased from 15 to 16 with every prior snapshot preserved. Prometheus capture timestamp independently confirmed by the owner as `1797076808` (12:00:08 UTC). |
| December 13 | 12:00:09–12:00:24 | Inventory increased from 16 to 17 with every prior snapshot ID preserved. The new recovery record verified. |

These two runs establish regular dispatch and preservation of prior recovery points in the observed windows. Sustained production backup RPO performance remains open. [Recovery policy](recovery-objectives.md#local-restic-production-policy)

### Supervised production maintenance

The owner confirmed successful durable registration, authenticated repository identity, snapshot preservation, cleanup and Prometheus ingestion for all three operations. The owner verified all five relevant Grafana maintenance rules and their expected evaluation states.

| Operation | Execution (UTC) | Systemd runtime | Owner-reported evidence |
|---|---|---:|---|
| Structural verification | Dec 12, 18:04:58–18:05:03 | 4.763 s | Passed with no repository allocation change. |
| Retention dry-run | Dec 12, 18:16:05–18:16:09 | 4.345 s | Baseline `7/4/6` retained 14 with 2 removal candidates. Extended `14/4/6` retained 15 with 1 removal candidate. All 16 snapshots were preserved. Two preceding invocations stopped during preflight before maintenance was enabled or executed. |
| Full-data verification | Dec 13, 18:41:26–18:52:04 | 638.245 s | Full stored-data verification passed. CPU time was 1217.133 s. All 17 snapshots were preserved and repository allocation stayed at 72,631,783,424 bytes. A preceding invocation stopped during preflight because separation from the next scheduled backup was insufficient. |

Peak memory, disk throughput and application responsiveness were outside the supplied measurements. Full-data verification establishes integrity of the stored packs. Functional application recovery, representative production RTO and independent disaster recovery require separate evidence. The retention runs were simulations, and all snapshots were preserved.

### Maintenance scheduler adoption

The owner approved and completed the cutover on December 13. All four regular backup timers, all three Restic maintenance timers and the shared collector timer were active. All manual Restic execution flags were false and all four scheduled Restic flags were true. The free-space preflight floor remained 70 GiB.

| Local Restic operation | Fixed UTC schedule | Next expected window after cutover (UTC) |
|---|---|---|
| Backup | Daily at 12:00 | December 14, 2026 at 12:00 |
| Structural verification | Sundays at 15:00 | December 20, 2026 at 15:00 |
| Retention dry-run | Tuesdays at 15:00 | December 15, 2026 at 15:00 |
| Full-data verification | January 1, April 1, July 1 and October 1 at 16:00 | January 1, 2027 at 16:00 |

Initial maintenance eligibility ticks ran outside their dispatch windows and preserved durable maintenance evidence. One retention tick returned expected lock-contention exit 73. The first unattended production dispatch and result registration remain outstanding for each maintenance operation. [Scheduler design](backup-deployment-engineering.md#window-selection-and-retries)

### Legacy script retirement

On December 13 the owner explicitly approved retirement. The inspected scheduler and wrapper locations had no references to the legacy script. The owner verified that the protected rollback copy was byte-identical to the operational script, removed `/srv/scripts/backup.sh` from its operational location and preserved the restricted copy and original schedule evidence. External or dynamically constructed dependencies remain possible beyond the inspected locations.

The owner confirmed preservation of repository identity, all 17 snapshots, the credential, stable lock inodes, monitoring configuration and durable status. All eight V2 timers remained active, no repository locks or scratch artifacts remained, and unrelated legacy jobs and the legacy collector were preserved. The retained script and schedule are restricted rollback evidence. Any return to a legacy capture path requires separate owner approval and a reviewed credential-file workflow with destructive retention disabled. [Rollback constraints](backup-deployment-engineering.md#local-restic-production-rollback)

### Capacity and recovery limits

Net repository growth was 213,032,960 bytes (approximately 203.16 MiB) on December 11, approximately 188.50 MiB on December 12 and approximately 247.23 MiB on December 13. Three observations are insufficient to establish a reliable growth rate. The approximately 7.5 GiB decrease in filesystem availability between December 12 and 13 remains historically unattributed. [SSD capacity remediation](#ssd-capacity-remediation)

Local Restic provides supplemental recovery from a live filesystem on the same SSD as its source. Copies can contain application and database files from different points in time, and SSD loss can remove both source and backup. The exact-snapshot file restores establish representative file recovery only. Application-level production recovery, representative RTO and independent encrypted/offsite protection remain open. The owner confirmed independent recovery credential access. Retrieval during an independent recovery exercise remains unverified. Existing deferred failure and monitoring validation and SEC-01 work also remain open. [Findings register](findings-register.md) · [Recovery policy](recovery-objectives.md#local-restic-production-policy)

## Immich and Vaultwarden offsite production deployment

The owner reported successful deployment of [PR #80](https://github.com/IanHicks4/homelab/pull/80). Existing local backup jobs continued unchanged. The approved B2 scope covers Immich and Vaultwarden with a 24-hour site-loss RPO. [Offsite recovery policy](recovery-objectives.md#offsite-production-policy) · [Operational runbook](../../runbooks/offsite-backup.md)

### Provisioning and security

The owner initialized two private B2 repositories with independent Restic encryption, retained Restic 0.16.4 and copied the local Immich repository's chunker parameters. Writer keys are bucket-scoped and omit `deleteFiles`. Credential files are root-owned with mode `0400` and the offsite configuration is root-owned with mode `0600`. The owner confirmed secure independent storage of the recovery passwords and reported on December 14 that independent access to offsite recovery credentials had been addressed. Credential retrieval during an independent disaster-recovery exercise remains unverified. Live B2 authentication, publication, readback and normal lock cleanup succeeded. Writers can still hide or overwrite objects by name. Retained versions provide deletion resistance while the repository remains mutable. Full ransomware resistance remains unverified.

### Initial replication and cost

| Event on December 13, 2026 | EST (UTC−05:00) |
|---|---|
| Service started | 18:05:54 |
| Vaultwarden verified | 18:06:06 |
| Immich verified | 21:06:44 |
| Service completed | 21:06:44 |

The service exited successfully with code 0. Vaultwarden publication took 12 seconds and the initial Immich replication took 3 hours and 50 seconds. The service used 2 hours, 36 minutes and 33.921 seconds of CPU time. Both protected captures met the 24-hour RPO at initial verification. Exact source and cloud SHA-256 comparisons passed for an original Immich media file and the database dump. The Vaultwarden cloud archive and metadata hashes verified. Both repositories had zero remaining locks after validation. Full cloud data-pack integrity verification and functional application recovery were outside this exercise.

The source measurements were 258 GiB for the Immich repository, 40 KiB for its recovery records and 3.4 MiB for the Vaultwarden recovery root. Average measured internet upload was 612.85 Mbps. At $6.95 per TB-month, estimated initial storage is about $1.93 per month against the approved $5–10 budget. The owner reported configuring Backblaze Caps & Alerts with a `$0.30` Daily Storage Cap and a `$1.00` Daily Download Bandwidth Cap. Actual billed capacity and long-term growth remain unverified.

### Scheduling and monitoring

The standalone `homelab-offsite-backup.service` was installed and validated. The owner confirmed `homelab-offsite-backup.timer` remained on the approved six-hour cadence with persistent catch-up and fixed UTC windows at 02:30, 08:30, 14:30 and 20:30.

The owner reported that the first two unattended executions on December 14, 2026 succeeded. Immich and Vaultwarden both reported verified outcomes in each execution.

| Execution | EST (UTC−05:00) | Result |
|---|---|---|
| First | 03:30:00–03:30:42 | Success, both workloads verified |
| Second | 09:30:09–09:30:31 | Success, both workloads verified |

The owner reported `Result=success`, `ExecMainStatus=0` and `ActiveState=inactive` for the service after execution. The second run reverified the existing Immich cloud snapshot and replicated a newer Vaultwarden recovery point.

| Workload | Latest verified capture (Unix seconds) | Latest successful verification (Unix seconds) | Capture age at verification |
|---|---:|---:|---:|
| Immich | 1797228497 | 1797258631 | 8 h 22 min 14 s |
| Vaultwarden | 1797257711 | 1797258622 | 15 min 11 s |

Both workloads met the 24-hour site-loss RPO in the two observed runs. Sustained RPO performance and functional production restoration remain unverified.

The owner validated and loaded the three Prometheus recording rules. During initial rule validation, capture ages were approximately 39,642 seconds for Immich and 32,000 seconds for Vaultwarden. Both workloads returned zero for the warning and critical predicates.

| Grafana-managed alert | UID | Capture age threshold |
|---|---|---:|
| Offsite backup approaching RPO | `hl-offsite-warning` | 18 hours |
| Offsite backup RPO exceeded | `hl-offsite-critical` | 24 hours |

The owner created the rules through the local provisioning API in the existing Homelab V2 backup folder and evaluation group. Both evaluate every minute with no pending period and use `condition=offsite_recovery_age`. Both evaluated normally. The existing Discord V2 policy allowlists were extended for the two rules and their generated datasource error and No Data alerts. Policy readback matched the proposed configuration, all previous rules were preserved and Grafana required no restart. Offsite-specific Discord firing and resolution remain unverified. [Alerting](../alerting.md#offsite-production-monitoring)

## SSD capacity remediation

The owner reclaimed SSD space by pruning only dangling Docker images older than an age cutoff. No volumes were pruned. All 38 containers remained running and all configured health checks remained healthy.

| Metric | Before | After |
|---|---:|---:|
| Docker images | 79 | 43 |
| Reported image storage | 43.78 GB | 23.29 GB |
| Active containers | 38 | 38 |
| Available SSD capacity | Approximately 83 GiB | 104 GiB |

The operational capacity concern is resolved with about 34 GiB above the existing 70 GiB Restic free-space floor. The historical cause of the 7.5 GiB decrease remains uncertain. Automated image pruning, additional storage changes and destructive backup retention remain outside the approval.

## Production recovery exercise deferral

On December 14, 2026, the owner accepted the residual risk of deferring further functional recovery exercises using production backup artifacts. Vaultwarden, Immich and Paperless have existing isolated restoration evidence with synthetic data. Production evidence covers representative file or archive readback, including exact-snapshot Local Restic files, Immich media and SQL, Vaultwarden archive verification and the partial Mint recovery. Functional restoration of production applications and representative production RTO remain unverified. The existing RPOs and RTOs still apply. The exception is limited to exercises using production artifacts. Security, monitoring, backup reliability and infrastructure recovery findings retain their existing requirements. [Isolated recovery evidence](backup-runtime-validation.md#remaining-acceptance-gates) · [Partial Mint recovery](#partial-recovery-on-an-independent-mint-laptop) · [Acceptance criteria](acceptance-criteria.md)

## Phase 1.7 infrastructure protection

The owner reported the following production results for December 14, 2026. Proxmox VE 9.2.11 previously had zero scheduled guest backup jobs and one historical local Home Assistant archive. The owner approved recurring protection for guest 130 (`codex-lab`) and guest 200 (`pihole-lxc`). Preserve all other guests and historical artifacts. [Infrastructure backup policy](recovery-objectives.md#infrastructure-backup-policy)

### Proxmox guest backups

Proxmox storage `desktop-proxmox` uses the dedicated Windows SMB share `ProxmoxBackups` and a dedicated non-administrative identity. The owner verified restricted share and NTFS permissions. The server required SMB encryption and the connection negotiated SMB 3.1.1. Storage content is restricted to backup archives. Available capacity went from about 315 GiB to 306 GiB across initial publication. Guest archives lack independent at-rest encryption.

| Guest | Archive bytes | Duration | Archive verification |
|---|---:|---:|---|
| 130 | 6,739,563,363 | 70 seconds | VM VMA verification passed |
| 200 | 490,060,014 | 13 seconds | LXC Zstandard and tar verification passed |

Both native `vzdump` snapshot backups succeeded and both guests remained running. The VM guest agent froze and thawed the filesystem. The LXC temporary snapshot was created and removed. The thin pool showed 44.43% data and 1.98% metadata utilization with 16 GiB of volume-group free space. Proxmox warned about overcommitment and disabled automatic extension. Storage reconfiguration remains outside the approval.

The owner enabled `homelab-weekly` and confirmed that `pvescheduler` was active. The weekly job covers VM 130 and CT 200 on Sundays at noon Eastern using snapshot mode, Zstandard and `keep-last=4`. The owner reported that the December 20 and 27, 2026 runs both dispatched and failed because `desktop-proxmox` was offline. Why storage was unavailable remains unknown. [January 1 manual backups](p360-network-incident-2027-01-01.md#recovery-and-maintenance) succeeded. Successful unattended backup, native notification delivery and sustained backup reliability remain unverified. Desktop availability limits the schedule. [Recurring policy](recovery-objectives.md#infrastructure-backup-policy) · [Proxmox runbook](../../runbooks/proxmox-backup-recovery.md)

### Hypervisor configuration capture

The owner published the first manual configuration archive at 01:05 EST. The capture used Python’s SQLite online backup API for the Proxmox cluster configuration database and passed its integrity check. The archive includes Proxmox configuration, networking, host identity, fstab, APT configuration and package inventory. The AES-256 GPG archive was about 108 KiB and was published to independent desktop SMB storage. Remote ciphertext comparison and decrypted plaintext checksum comparison both passed. Full hypervisor recovery remains untested. [Capture and recovery procedure](../../runbooks/proxmox-backup-recovery.md)

### DNS configuration captures

| Resolver | Installed stack | Independently stored archive |
|---|---|---|
| Primary Raspberry Pi | Raspbian Bullseye, containerized Pi-hole Core 6.6, Web 6.6.1, FTL 6.9 and host-native Unbound | Approximately 44 KiB, sent to the Windows desktop over SCP |
| Secondary LXC, guest 200 | Native Pi-hole Core 6.4.3, Web 6.6, FTL 6.7.1 and Unbound | Approximately 27 KiB, published directly to desktop storage |

The primary capture includes a native Teleporter export, Compose configuration, Docker deployment metadata, dnsmasq and Unbound configuration, and selected host and network configuration. The first encryption attempt failed at non-interactive GPG pinentry. The corrected loopback procedure succeeded. Teleporter, archive, Unbound configuration and decrypted checksum checks passed, and the destination SHA-256 matched the source.

The secondary capture includes its own native Teleporter export and Unbound configuration. FTL was active with TCP and UDP DNS listeners, and Unbound configuration validation passed. Teleporter and archive integrity, AES-256 encryption and remote decrypted checksum verification passed. The weekly LXC image provides supplementary protection. Functional DNS recovery and failover remain unverified. [DNS runbook](../../runbooks/dns-backup-recovery.md)

### Owner-accepted guest recovery deferral

On December 14, 2026, the owner accepted deferral of functional Proxmox guest recovery testing for guests 130 and 200. Archive verification passed. Actual restoration, boot and functional application behavior remain unverified. The exception preserves unattended backup verification, native notification delivery, independent credential retrieval, guest archive confidentiality and unrelated infrastructure and security requirements. **Proposed review:** annually or after a material change to the backup or virtualization architecture. [Acceptance criteria](acceptance-criteria.md)
