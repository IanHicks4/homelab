# Phase 1.4 backup runtime validation

The results come from the isolated Ubuntu 24.04 backup-validation VM and a separate Samba target VM. The initial Local Restic, CIFS and Vaultwarden exercises used reviewed release `e309892913cf0430788ce7c329d188e45fc15228`. The later exercises identify their deployed releases. The exercises used synthetic data and isolated access. The owner reported the initial production deployment separately. [Production evidence](backup-production-validation.md)

## Local Restic

LAB-010 and LAB-011 passed corrective runtime validation after PR #60. The actual systemd-launched backup used Restic 0.16.4 on ext4, published a completed set and registered its exact recovery point. The operator restored two historical snapshots independently by exact snapshot ID and compared the original and modified test files and a 16 MiB binary fixture successfully.

| Operation | Observed result |
|---|---|
| Structural repository check | Passed in approximately 2.039 seconds |
| Full stored-data check | Passed in approximately 2.134 seconds |
| Retention dry runs | Approximately 3.542 seconds. Both policies reported two retained snapshots and zero removals |

No snapshots were pruned or deleted. The operator exercised the real systemd deployment, invocation locking and repository lock contention. Repository contention preserved prior recovery evidence. Cooperative and forced cancellation and the outer systemd containment were exercised with a dedicated launcher fixture. Phase 1.4h subsequently accepted the regular timer-driven backup in isolation. [Scheduled backup evidence](backup-monitoring-runtime-validation.md#scheduled-local-restic-backup)

### Genuine Restic cancellation

On December 8, 2026, at approximately 00:39:32–00:39:33 UTC, the operator observed the genuine Restic process (PID 941053) under release `6655f6a1b6ad6a78181d0a4e8095bbf522128249`. The launcher recorded `cancellation_started` and `interrupted`. The workload exited **143** with termination `cancelled`. The prior recovery record stayed intact and scheduler pending state was null. The first attempt completed before cancellation could be triggered and was inconclusive for this exercise.

### Scheduled Restic retention dry run

The regular retention invocation ran on December 8, 2026, at 15:00:07–15:00:11 UTC under release `6655f6a1b6ad6a78181d0a4e8095bbf522128249`. It exited 0 and registered both policy results. The policies (7 or 14 daily, 4 weekly and 6 monthly) each reported five retained snapshots and two hypothetical removal candidates. The 15:05 and 15:10 eligibility ticks launched no duplicate. The original config was restored and the temporary retention timer stopped. The regular backup and collector timers stayed active.

All seven snapshot IDs matched manifest-verified pre-run recovery records. The dry run reconciled both policies to its seven-snapshot inventory. Ext4 modification and inode change times corroborated continuity of the snapshot directory and objects. The deployed path used `forget --dry-run` for both policies. No snapshots were removed or pruned. A standalone pre-run inventory export was unavailable.

## CIFS and automount

PR #61 corrected LAB-014 and LAB-015. All nine repository regression suites passed on the validation VM, including the optional genuine Restic and Promtool paths. The operator separately ran these live tests.

| Runtime exercise | Observed result |
|---|---|
| Cold systemd automount and warm CIFS access | Exit 0 in each case |
| Incorrect CIFS source or incorrect filesystem | Exit 64 in each case |
| Ordinary local directory | Exit 75 |
| tmpfs over the expected CIFS share in a private mount namespace | Exit 64. The original mount namespace was unaffected |
| Remote recovery-set publication | Completed on the actual remote share and its manifest verified |
| Unavailable Samba endpoint | Exit 75 in under one second. The previously completed point verified after destination recovery |
| Destination replaced after staging | Publication rejected with exit 64. The replacement filesystem received no publication. Invocation-owned staging was cleaned safely and the prior point was preserved |

LAB-014 and LAB-015 are closed for these tested behaviors.

### Active CIFS transfer interruption

On December 8, 2026, at 00:45:52 UTC, the operator observed an active Vaultwarden remote transfer under release `6655f6a1b6ad6a78181d0a4e8095bbf522128249`. The operator blocked SMB for 60 seconds, then removed the temporary firewall rule. The backup exited **74** after 59 seconds with durable outcome `failed` and no automatic retry. The prior recovery record stayed intact. Its manifest, archive and capture metadata checksums verified, Vaultwarden was healthy, and the operator removed the synthetic source fixture. Temporary CIFS writeback errors cleared and subsequent checks found no blocked processes. The precise kernel-level cause remains unverified.

A later metadata-only inspection dated an unpublished Vaultwarden staging directory to 00:45:53 UTC, about 21 hours and 34 minutes before inspection. It contained a zero-byte archive and lacked capture metadata, a manifest and a completion marker. Its contents and timestamps are consistent with the interrupted transfer, which logged a CIFS socket error at 00:45:52.775 UTC and exited 74 at 00:46:34 UTC. The directory was preserved in place.

## Vaultwarden

The lab used Vaultwarden 1.37.3 and Web Vault 2026.7.0 from a digest-pinned cached image, with default SQLite and a writable host bind at `/data`. The operator created a synthetic account, login, folder, secure note and attachment. Access was temporary administrator-only HTTPS through SSH and isolated network relays.

### Backup and restore

A genuine supervised systemd backup took 5.782 seconds. Docker stop to start took approximately 180 ms. The job captured a clean application state, restarted the container, checked SQLite integrity, built the archive, published it over CIFS and registered the exact recovery point. Recovery points A and B were verified. A contained one cipher and B contained two, including changes made after A. Point C was created when an attempted outage stopped Samba on the client VM instead of the separate target. C was preserved and that exercise supplied no outage evidence.

The operator restored A into a separate directory and container. The manifest verified, extraction preserved numeric ownership and permission bits, and the restored container used the matching cached image. The operator verified HTTP readiness, signed in to the existing synthetic account, checked the original historical password and decrypted vault contents, and downloaded the attachment and matched its SHA-256. The original application remained healthy with both current ciphers.

HTTP readiness took 18 seconds and verified application recovery took 321 seconds. These timings include operator interaction and cover the isolated application recovery scenario. Full server-loss recovery remains unmeasured. The operator registered a successful service-level restore assessment through the status writer and retained separate private evidence of the exact tested recovery point. [Restore runbook](../../runbooks/restore-vaultwarden.md)

### Destination outage and cancellation

When the operator stopped Samba on the separate target VM, the workload returned **75** in under one second. The durable outcome was `destination_unavailable` and destination state was `unavailable`. The original container identity and `StartedAt` were unchanged, and prior recovery and restore evidence was preserved. The `systemd-run` client returned **1** because the transient unit failed. The recorded workload exit was **75**.

The operator sent SIGTERM to the installed launcher when Docker emitted the shutdown signal event during a genuine backup.

| Relative time | Observed event |
|---:|---|
| 0 ms | Docker emitted the shutdown signal event |
| ~3 ms | SIGTERM reached the launcher |
| ~49 ms | Launcher cancellation started |
| ~135 ms | Container stopped |
| ~272 ms | Container restarted |
| ~394 ms | Launcher reported interruption |
| ~400 ms | Launcher exited |

Cancellation began before container shutdown completed. The original container recovered in approximately 137 ms from stop to start and was running, healthy and HTTP-responsive. The durable outcome was `interrupted`, exit **143**, termination `cancelled`. There was no additional completed recovery set. Previous recovery and restore evidence remained intact, all three execution locks were released, scheduler pending state was null, and local staging contained only the stable lock file.

### Scheduled Vaultwarden destination-outage retry

On December 8, 2026, Codex exercised the armed Vaultwarden timer under release `6655f6a1b6ad6a78181d0a4e8095bbf522128249`. The `02:15 UTC` window was eligible, the automount was active with no CIFS filesystem mounted, and the previously registered manifest and both files verified on the target. The application was healthy and its `/alive` endpoint returned HTTP 200.

Samba stopped on the isolated target at 02:14:37 UTC with a one-time target-side restart armed for 02:16:45 UTC. The launcher recorded `regular` at 02:15:07 UTC and `destination_unavailable` at 02:15:08 UTC. The durable attempt recorded exit **75**. The scheduler recorded a retry due at 02:45:08 UTC with no pending finalization. The failure preserved the previous recovery, restore and service-recovery records, the four existing recovery directories and the application's container start time. Samba was active again at 02:15:17 UTC. The restart failsafe was cleared and the prior artifacts and application health verified again.

The 02:45 tick started at 02:45:06 UTC, two seconds before the retry became eligible, and preserved the registered due time. The 02:50 tick selected `retry` at 02:50:07 UTC. The attempt exited **0** at 02:50:08 UTC and registered the newly published recovery point against the same attempt ID. Durable scheduler state recorded one retry, with `due`, `pending` and `last_abandoned` all null.

The retry mounted CIFS through the existing automount. Readback verified the completion markers, manifest digests, archives and capture metadata for the previous and new recovery points. All four prior directories remained present and the new point was the only addition. The restore and service-recovery assessments stayed intact. Vaultwarden was Docker-healthy and HTTP-responsive at 02:51:23 UTC after its backup restart. At 02:52 UTC Codex restored the operator's saved pre-exercise Vaultwarden configuration and stopped its temporary timer. Samba stayed active and the Restic retention timer remained armed. **The scheduled Vaultwarden outage and automatic retry passed in isolation.**

### Genuine Vaultwarden forced termination and recovery

On December 8, 2026, a supervised manual backup on release `6655f6a1b6ad6a78181d0a4e8095bbf522128249` used a supported 60-second normal budget and 180-second recovery grace. With an independent restart failsafe armed, Codex observed the real Docker stop request at 18:43:52 UTC and sent SIGSTOP only to the backup worker. The original container exited cleanly while all three locks were held. At 18:43:53 UTC Codex sent SIGTERM only to the launcher.

The launcher escalated at 18:46:53 UTC. The child exited 137 and durable status recorded `interrupted`, `forced` and unresolved service recovery. All six observed process identities exited and all three locks became available. The attempt registered no recovery point or retry. All five prior recovery sets and the previous durable recovery and restore records verified.

Codex independently restarted the original container at 18:46:58 UTC. At 18:48:02 UTC Docker health, HTTP readiness, synthetic-account prelogin and read-only SQLite integrity verified. The reviewed status writer recorded successful service recovery and cleared the unresolved flag. The forced backup attempt stayed interrupted. The original configuration and timer states were restored and invocation-owned scratch and transient controls cleared. The owner accepted this isolated exercise.

### Collector output

The operator verified textfile collector output for Vaultwarden after the cooperative cancellation.

| Metric suffix | Observed value and meaning |
|---|---|
| `attempt_state`, `attempt_exit_code` | `6`, `143` for the interrupted backup |
| `attempt_destination_state`, `destination_state` | `0` unknown during the attempt, `1` verified by the current probe |
| `recovery_known`, `recovery_presence_state` | `1`, `1` for a known recovery point whose presence verified |
| `check_result` with operation `restore` | `1` for the registered successful restore assessment |
| `status_valid` | `1` for valid local status |
| `service_recovery_failed` | Initially `-1` because no explicit service assessment was recorded |

The collector initially showed unknown service recovery. During MON-07 the operator confirmed that durable status held the successful explicit assessment. Phase 1.4h subsequently verified isolated Prometheus scraping and Grafana notification delivery to the local webhook. [MON-07 evidence](backup-monitoring-runtime-validation.md#mon-07--vaultwarden-freshness-and-interruption-predicates-resolved) · [Metric contract](backup-status-engineering.md#metric-contract)

## Paperless

Phase 1.4f exercised reviewed and deployed release `a6c85d274ab780478b01b46ddd6b812ecdbe395a`, which includes PR #63. The operator imported the commit into the protected root-owned Git repository, verified it, staged it and promoted it. All 11 runtime artifacts passed integrity verification. All nine regression suites passed across the initial run and the deployment-suite rerun, including genuine Restic and Promtool coverage. The first deployment run hit one descendant supervision diagnostic assertion. Ten isolated reruns and the full deployment suite passed afterward. The launcher and deployment test were unchanged from the previous runtime release. [LAB-020 follow-up](#lab-020-test-synchronization)

The isolated backup client (VM 150, `backup-validation-01`) used a separate Samba target (VM 151, `backup-target-01`). The source was the ext4 root filesystem on `/dev/sda1`. The original stack at `/srv/lab-data/paperless` and the restored stack at `/srv/lab-data/paperless-restore-a` had separate Compose projects, networks, containers and bind mounts. The lab used PostgreSQL 18.6 and Valkey 9.1.2 with RDB-only persistence. The operator verified the application and dependency images against captured image IDs and repository digests. Backup execution remained manual-only.

### Capture and publication

| Synthetic recovery point | Runtime | Application archive | Database archive | Broker archive | Capture metadata |
|---|---:|---:|---:|---:|---:|
| A · `20261205T084405Z-RXWEdoyeYv` | 8.602 s | 76,348 bytes | 30,565 bytes | 2,688 bytes | 1,659 bytes |
| B · `20261205T085109Z-HhFbX9OSuc` | 8.601 s | 86,393 bytes | 31,020 bytes | 3,814 bytes | 1,659 bytes |

Both completed sets passed independent manifest verification. The producer registered both exact IDs automatically through the supervised launcher. A contained three documents, two correspondents, three document types and three tags. B contained four documents, including `lab-recovery-b`, and an additional `Recovery-B` tag. The original invoice title and tags remained unchanged. Docker events for A gave approximately 928 ms application stop-to-start and 384 ms broker stop-to-start. PostgreSQL remained running. The intervals cover container events only. Application readiness and production-sized downtime were not measured by them.

### Historical restore

The operator restored A into the separate project using the exact captured images. The application and broker archives preserved numeric ownership and permission bits on extraction. PostgreSQL initialized with an empty data directory and imported the logical SQL with `ON_ERROR_STOP`. The database contained exactly three historical documents and the expected original tags. The later document and `Recovery-B` tag were absent.

The genuine Valkey RDB passed checksum validation. It contained 19 keys. Fifteen loaded and four had expired naturally. Inspection found cached metadata, task results, session cache and Kombu binding. The inspected Celery queue and unacknowledged structures were empty. The operator deliberately deleted no broker keys. Replay safety for recovery points with pending work remains a case-by-case decision. [Pending-task review](../../runbooks/restore-paperless.md#3-validate-broker-state-and-decide-task-replay)

Authentication, document access, metadata and search worked. All three original document checksums matched. New document ingestion, content extraction and original-file byte comparison passed. The restored stack then held four documents including `lab-post-restore`, while the original retained its four documents including `lab-recovery-b`. All restored bind mounts pointed to the separate restore directory.

The operator registered the successful service-level restore assessment on December 6, 2026. B remained the latest registered backup. The exercise spanned multiple operator sessions, so a continuous measured RTO is unavailable. [Paperless restore runbook](../../runbooks/restore-paperless.md)

### Cold destination outage

The operator stopped Samba on the separate target VM and triggered a cold CIFS automount. The connection was refused. The workload exited **75** with durable outcome `destination_unavailable` after approximately 227 ms from systemd start to exit. The original application and dependency startup timestamps were unchanged. Previous backup and restore records were preserved and all three execution locks released.

The collector remained healthy. During the outage it reported the destination unavailable and recovery presence unknown. After reconnection it reported a verified destination and present recovery point, while the failed attempt remained recorded. Both historical manifests verified and the completed recovery inventory was unchanged. Active-transfer interruption remains untested.

### Cooperative cancellation

The operator sent SIGTERM to the supervised launcher after observing the original application's Docker shutdown initiation event. Signal delivery succeeded and the launcher logged `cancellation_started`. The application completed shutdown and automatically restarted. Docker recorded approximately 6.62 seconds from the initial shutdown signal to stop and 265 ms from stop to start. The launcher exited approximately seven seconds after shutdown initiation. The recorded workload exit was **143**, outcome `interrupted` and termination `cancelled`. Escalation was unnecessary.

Valkey and PostgreSQL remained running. Paperless became healthy and returned HTTP 302, Valkey returned `PONG`, and PostgreSQL retained all four original documents. Both earlier manifests, the completed inventory, and the previous backup and restore records remained intact. All three execution locks released, local staging contained only its stable lock and scheduler pending state was null.

This runtime exercise covers cancellation during application shutdown. Broker shutdown, SQL export, dependency polling, forced termination and active CIFS transfer remain separate runtime scenarios.

### Issue register

| ID | Status and evidence |
|---|---|
| LAB-016 | Corrected by PR #63. Genuine wrong-device rejection and successful backup publication with `/` as the source mount verified the correction. |
| LAB-017 | PostgreSQL initialization was blocked by bind-mount parent permissions. Targeted ownership correction resolved the lab provisioning issue. |
| LAB-018 | The initial operator readiness loop kept polling an exited dependency. The corrected bounded procedure checks for container exit on each iteration. |
| LAB-019 | The temporary browser access relay expired as designed. This was an operational inconvenience. |
| LAB-020 | **Closed for the test synchronization defect after PR #71 merged.** The original failure's exact process ordering remains unverified. [Controlled reproduction and test results](#lab-020-test-synchronization) |
| LAB-021 | The compatible Valkey checker was initially outside the launcher's restricted `PATH` and could not be found under the exact supervised environment. After checking package ownership, the operator installed a checksum-identical root-owned executable at `/usr/bin/valkey-check-rdb` in the lab. Genuine RDB validation passed. The managed package was later verified in production. [Paperless production evidence](backup-production-validation.md#paperless-production-migration) |

Core isolated backup, historical application restoration, destination outage and cooperative cancellation validation are complete. These results describe the original isolated manual candidate. Coordinated isolated validation is recorded below. [Paperless production evidence](backup-production-validation.md#paperless-production-migration) · [Lab checklist](backup-deployment-lab-validation.md#lab-016-through-lab-021--paperless-runtime-validation)

### LAB-020 test synchronization

On December 8, 2026, four ordinary local runs passed. A controlled run of the original test paused its disposable launcher long enough for the test to release the descendant before the launcher polled it. This reproduced the missing `waiting_for_descendants` assertion. Both execution locks remained held while the descendant was unreaped and were available after the launcher exited. The controlled result demonstrates the test race. The exact ordering of the original lab failure is unverified.

The corrected test polls a regular diagnostic file within the existing readiness budget. It waits for the fixture marker and `waiting_for_descendants` before probing contention or releasing the descendant. The assertions still require the competing invocation to exit 73, the launcher to exit 0, and the invocation lock to be available afterward. The corrected test passed 20/20, both related supervision checks passed, and the full deployment suite passed 14/14. A deliberately failed assertion verified that the descendant exited during cleanup.

### Coordinated Paperless follow-on

On December 10, 2026, the isolated client used the cached Paperless 3.2.1 image at source revision `7575d6078227ebdb4cf443f263d53ebc7575aa37`, PostgreSQL 18.6 and Valkey 9.1.2. The verified runtime for the scheduled validation was `d3275674de40041be1fb9260d068ec3d798d0ce7` with eleven verified release files. A separate protected release and state root preserved the existing client runtime and its historical attempts. The Paperless timer used its regular UTC eligibility calendar and a temporary service drop-in to select those roots.

The checker package was built twice with identical SHA-256 `e3a3fc2ef74372480ad9758a49c96d14e0cc58f63bb598195a96f7ebed5349ea`. The package owned the root-owned mode-0755 checker on the restricted launcher path. A real Valkey 9.1.2 RDB returned 0. Truncation and a bad CRC with intact headers each returned 1. Removal left no package-owned checker, and reinstall passed the valid fixture again. [Build, install and verification](paperless-backup-engineering.md#managed-checker)

| Exercise | Observed evidence |
| --- | --- |
| PL-U01 supervised manual | The final runtime published and registered `20261210T220309Z-OmU4N0gLjq`, with a 167,641,550-byte application archive. The invocation took about 46 s. Coordination took 10.37 s, the producer fence 0.98 s, worker drain 5.38 s, and local quiesced capture 0.28 s. Capture end to verified recovery took 18.99 s, with 32.08 s from admission closure to verified availability. Earlier candidate runs also published two complete sets. |
| PL-U02 scheduled OCR and admitted uploads | The 22:30:07 UTC timer retry began during upload activity. Genuine Tesseract processing and one unacknowledged delivery were observed. The staged fence drained the admitted work and the clean worker stop passed the frozen checks. The job registered `20261210T223012Z-t9kxTjkT9a` at 22:31:29 UTC. |
| PL-U03 slow upload | The slow request opened at 22:30:09 UTC, before coordination began at 22:30:12. It returned 200 at 22:30:20, at the end of the producer fence. The restored original and database row matched the admitted upload. |
| PL-U04 ETA delivery | The signed worker inspection observed scheduled work. The attempt returned 74 and preserved the original upload scratch hash and scheduled delivery. The same container recovered and the document ingested at its ordinary ETA. This ran under `69dec79d04a63a1084bc292528f85bc34e950569`. |
| PL-U05 forced worker exit | The worker was killed during the fence. The capture was rejected with 74, the same app container regained HTTP and worker readiness, and the previous complete recovery point stayed registered. |
| PL-U06 deadline | A PostgreSQL lock held a genuine HTTP request open across the fence. s6 returned after the 14 s coordination deadline. After the fixture lock was released, the candidate reconciled s6 state in place and verified readiness 7.35 s after declaring coordination failure. The attempt returned 74. |
| PL-U07 fence cancellation | TERM arrived during the real HTTP-held s6 transition. The original container resumed and became ready in about 7 s. The attempt ended 143 with a durable interrupted outcome. |
| PL-U08 SQL cancellation | The test observed real `pg_dump` waiting for a fixture table lock after app and broker shutdown. TERM produced a durable interrupted outcome, exit 143 and application recovery in about 20 s. The prior registered recovery did not advance. |
| PL-U09 cold outage | The genuine 22:00:02 UTC regular dispatch exited 75 at 22:00:07 while the dedicated Samba service was down. The producer process and app start time were unchanged. The prior point remained registered. Durable state reserved the same window and recorded a retry due at 22:30:07 UTC. Samba was restored immediately after the failure was observed. The genuine timer claimed the same window at the due time and registered the exact recovery point in PL-U02. |
| PL-U10 denied destination | A server-side mode change restricted the dedicated fixture directory. Denial before fencing returned 74 with the app still up. Denial after fencing and capture returned 74 after verified readiness, with the previously scheduled retry timestamp and prior recovery ID intact. The original permissions were restored. The post-capture trial left one empty hidden stage, which was removed by exact path after access recovered. |
| PL-U11 duplicate prevention | The 22:35 UTC eligibility tick left the successful attempt, exact recovery ID and retry count of one unchanged. Durable state held neither a pending retry nor unfinished finalization. |
| PL-U12 checker lifecycle | Install, removal and reinstall passed with the authentic Noble checker and a Valkey 9.1.2 fixture. The installed checker also read the frozen 2,131-byte Paperless RDB from the unattended set with a valid checksum. |
| PL-U13 exact unattended restore | Recomputed the manifest for `20261210T223012Z-t9kxTjkT9a` and imported SQL and RDB into a separate stack. Broker delivery counts, unresolved SQL task counts and the consume directory were empty before app start. Verified authentication, OCR search, original bytes and metadata for all three admitted uploads, and new intake confined to the restore. HTTP was available after 22 s. Functional verification and durable restore registration completed in 34 s. |


The discovery run and initial integration attempts exposed differences in s6 exit fields, signed inspection reply imports and reconciliation after an s6 timeout. The final runtime parses actual supervisor exit fields, initializes Django for signed worker inspection, and completes a settled down transition before issuing the corresponding up transition. The corrected timeout rerun verified recovery. The lab timers and settings are not production approval.

The unattended invocation took 82 s. Producer fencing took 8.20 s, followed by 34.51 s of worker drain and 47.00 s of total coordination through worker stop. The local quiesced capture took 0.27 s. Capture end to verified readiness took 18.90 s, and the producer fence to verified availability took 61.43 s. The application archive was 176,005,938 bytes, near the owner-reported production application and media size. The synthetic SQL gzip was 33,057 bytes. The fixture had fewer documents and much less database data than production, and storage and SMB timings are specific to the lab.

The owner used the lab-informed limits in the supervised production deployment. Production RTO still requires a timed production-representative recovery. [Paperless production evidence](backup-production-validation.md#paperless-production-migration)

The isolated collector reported the new capture time, known recovery and a healthy service assessment. At closeout, the earlier Paperless A and B manifests independently verified. The disposable source project, restore project, volumes, networks and protected state root were removed. The temporary Paperless timer drop-in was removed and the timer returned to inactive and disabled. The original checker was restored, the shared release pointer remained at `6655f6a1b6ad6a78181d0a4e8095bbf522128249`, and Samba, the collector and the Restic timer retained their baseline states. The completed synthetic recovery sets remain in the dedicated lab publication directory for review.

The Paperless, deployment, common backup, Vaultwarden, Immich, Restic and status regression suites passed on the exact runtime revision. Deployment passed 15 tests, status passed 13 and Promtool verified 38 rules. The optional Go notification test was skipped because Go was unavailable. Deterministic tests cover retry exhaustion, persisted retry selection and generation and window supersession. The timed lab exercised the real cold failure, regular window and retry.

## Immich

Phase 1.4g exercised deployed release `6655f6a1b6ad6a78181d0a4e8095bbf522128249`, which includes PR #65. The installer verified all 11 runtime artifacts. All nine regression suites passed on the validation VM, including genuine Restic 0.16.4 coverage. Promtool validated 38 rules, the monitoring suite passed 13/13 and deployment passed 14/14. LAB-020 did not recur in this run.

The Ubuntu 24.04 client used a dedicated 16 GiB ext4 media filesystem and a separate Samba destination VM. The lab ran Immich v3.2.2, PostgreSQL 14.19 and Restic 0.16.4 with an encrypted format-2 repository. Four digest-pinned images were cached. The original and restore stacks used separate Compose projects, networks, containers, bind mounts and volumes. Access was temporary and administrator-only. Machine learning and reverse geocoding were disabled for the offline synthetic exercise. The original exercises were manual. Later exercises added scheduled dispatch.

### Provisioning and persistence

| Finding | Resolution and evidence |
|---|---|
| LAB-022 · Filesystem UUID | `blkid -L` resolved a label to a device path. The provisioning procedure used it as a UUID and `findmnt --verify` rejected the invalid `fstab` entry before mount. An explicit UUID query against the independently verified device corrected the entry. Filesystem identity, persistent mount configuration and capacity checks passed. The operator procedure is corrected. |
| LAB-023 · PostgreSQL metadata | On the previous release the first supervised backup exited 64 before publication. The genuine PostgreSQL 14 client returned only extensions when both queries shared one command argument. PR #65 split the arguments. The corrected call returned `140019` followed by all eight extensions, both backups published, and independent snapshot readback verified the metadata. Resolved for the tested behavior. |

The lab created all six required media directories and `.immich` markers on the dedicated mount. The internal media path remained `/usr/src/app/upload`. The operator reviewed the exact anonymous application `/data` volume privately and approved its exclusion for the lab after verifying it remained empty before and after actual asset ingestion and processing. The ML model cache was empty. Redis was considered rebuildable transient job state for this controlled exercise. The later owner-reported production review covered the identified capture scope. [Immich production evidence](backup-production-validation.md#readiness-and-provisioning)

### Capture and publication

| Recovery point | Runtime | Synthetic state |
|---|---:|---|
| A | 16 s | Two photographs, one video, and historical album and favorite state |
| B | 17 s | One original photograph permanently deleted and replaced with a new photograph. Album and favorite state changed. |

Both completed records passed independent marker and manifest validation and both exact encrypted snapshots remained available. All three originals in A matched independently recorded SHA-256 values. The deleted original was present in A and absent from B. The replacement was present in B and absent from A. Full repository data verification passed for two snapshots and five packs after B. No application container restarted during either backup. Capture used `online_database_first`. A database-to-media race remains possible during online capture.

### Historical application restore

The operator selected exact snapshot A using privately retained recovery evidence. Restic extracted 54 files and directories totaling 19.471 MiB into protected local staging and verified all 21 restored files. The operator independently verified the capture manifest, gzip integrity, all three historical original hashes, absence of the B-only original, all four captured image identities, and separation of restored media, database and configuration paths.

The operator adapted recovered Compose and protected environment files for the isolated instance. The matching PostgreSQL image initialized an empty database. Before starting Immich, the operator imported the logical SQL with the version-appropriate search-path transformation, `ON_ERROR_STOP` and a single transaction. PostgreSQL reported 14.19 (`140019`). All captured extensions matched on restore: `cube` 1.5, `earthdistance` 1.1, `pg_trgm` 1.6, `plpgsql` 1.0, `unaccent` 1.1, `uuid-ossp` 1.1, `vchord` 0.4.3 and `vector` 0.8.1.

Before startup, all three original database references resolved to the restored media and matched the independent hash inventory. Six derived-media references resolved to nonempty files for those historical assets. Metadata, album and favorite state matched A. The recovered account authenticated and accessed all three assets, including the photograph deleted before B. Thumbnails, photograph rendering, video playback and original-file downloads passed. A fourth synthetic photograph uploaded, processed, rendered and matched its expected SHA-256. The original instance retained its three B assets with unchanged media hashes.

HTTP readiness was observed 52 seconds after the recorded pre-start checkpoint, including operator interaction. That interval covers the checkpoint to observed readiness. Precise startup duration and end-to-end production recovery time remain unmeasured. The operator registered the successful service-level restore assessment on December 7, 2026 UTC. B remained the latest successful backup. [Immich restore runbook](../../runbooks/restore-immich.md)

### Cold destination outage

The operator cleanly disconnected CIFS and stopped Samba on the separate target before triggering the cold automount. The workload exited **75** with durable outcome `destination_unavailable` and destination `unavailable`. Systemd start-to-exit elapsed time was approximately 238 ms. Prior successful recovery and restore records remained intact. After reconnection, both historical manifests verified, the repository still held exactly two snapshots and a structural check passed. All three execution locks released and local staging contained only its stable lock. All eight original and restored containers kept their identities and startup times, and both applications answered HTTP pings.

During the outage the collector reported unavailable destination and unknown recovery presence. After reconnection it reported verified destination and present recovery while retaining the failed attempt. Active-transfer interruption for Immich remains untested. The later scheduled test is recorded below.

### Cooperative cancellation

With the installed backup under systemd supervision, a cgroup-scoped diagnostic identified the active Docker PostgreSQL export client. The operator sent SIGTERM to the launcher during export. The launcher exited approximately 166 ms after signal delivery. The workload recorded exit **143**, outcome `interrupted` and termination `cancelled`. A subsequent PostgreSQL activity check found no remaining `pg_dump` sessions. All three locks released, invocation-owned staging was cleaned, and scheduler pending state was null.

Prior successful recovery and restore records and the snapshot inventory remained intact. Both manifests verified and a full Restic data check passed for two snapshots and five packs. No original or restored container restarted, and both apps remained HTTP-responsive. This exercise covers cooperative cancellation during SQL export. Other interruption phases, forced termination and active CIFS transfer failures remain open.

| Collector metric suffix | Final value |
|---|---:|
| `attempt_state` | 6 |
| `attempt_exit_code` | 143 |
| `attempt_destination_state` | 0 |
| `destination_state` | 1 |
| `recovery_known` | 1 |
| `recovery_presence_state` | 1 |
| `check_result` with operation `restore` | 1 |
| `status_valid` | 1 |
| `collector_healthy` | 1 |
| `service_recovery_failed` | -1 |

The online Immich exercise required no explicit service recovery assessment. The `-1` value means unknown. Phase 1.4h subsequently confirmed a healthy scrape and a genuine interruption resolution after backup C registered. [MON-06 evidence](backup-monitoring-runtime-validation.md#mon-06--immich-interruption-predicate-resolved) · [Metric contract](backup-status-engineering.md#metric-contract)

## Phase 1.4 monitoring and scheduling

Phase 1.4h accepted regular scheduled Local Restic execution with automatic exact recovery registration. The isolated monitoring stack verified both Node Exporter collectors, all 38 recording rules, Grafana evaluation and local webhook firing and resolved delivery across eight exercises. Phase 1.4i.2 verified PR #68's candidate wording and scoped routes in the lab and restored the baseline provisioning. The owner accepted the remaining risk that workload alerts can stop firing during sustained telemetry loss, so MON-F01 is mitigated for the tested scope. [Phase 1.4h results](backup-monitoring-runtime-validation.md) · [Phase 1.4i.2 results](backup-monitoring-runtime-validation.md#phase-14i2-focused-notification-validation)

### Scheduled Immich backup and destination-outage retry

The December 8 outage window was missed. The first Samba stop guard read stdout while Samba reported its no-lock result on stderr. A revised command hit a shell quoting error before stopping Samba. The 18:00:07–18:00:25 UTC regular dispatch ran with Samba available, exited 0 and registered one new recovery point. It preserved the three prior sets and passed full Restic readback of four snapshots and nine packs. Immich stayed healthy. The temporary schedule and unused failsafes were removed.

On December 9 the corrected guard passed with CIFS cold, the automount active and an independent restart armed. Samba stopped at 05:58:55 UTC. The 06:00:03 UTC dispatch exited 75 and recorded `destination_unavailable`, with a retry due at 06:30:03 UTC. Samba returned at 06:00:10 UTC. All four prior recovery points and restore evidence were preserved.

The 06:30:02 UTC tick arrived before eligibility. The next tick selected the automatic retry at 06:35:07 UTC. It exited 0 at 06:35:25 UTC and registered exactly one new point against the successful attempt. The repository identity, exact snapshot and manifest matched the authenticated readback. All five snapshots and eleven packs verified. Immich returned HTTP 200 with unchanged container start times and restart counts. The scheduler recorded one retry and cleared due and pending state. The original config was restored byte-for-byte and other timers matched the baseline. The owner accepted this isolated exercise.

## Remaining acceptance gates

Core isolated functional validation is complete for Local Restic, Vaultwarden, Paperless and Immich. Remaining Phase 1.4 checks carry forward as operational follow-ups. The owner accepted Phase 1 on December 14, 2026 with the remaining follow-ups. Overall production acceptance remains pending. [Phase 1 acceptance record](acceptance-criteria.md#phase-1-owner-acceptance)

- Scheduled Restic retention dry-run, scheduled Immich and Vaultwarden outage retries, and genuine Vaultwarden forced termination and recovery are complete in isolation. Other scheduled Restic maintenance modes, additional workload-specific cancellation and CIFS interruption cases, and forced recovery for other workloads remain unexercised.
- The owner verified D.4 production monitoring and genuine Vaultwarden firing and resolution under the revised template. Independent Grafana No Data, controlled partial-series disappearance, invalid recovery artifacts, explicit `DatasourceError` resolved delivery and independent monitoring during primary-host loss remain open. [D.4 production evidence](backup-production-validation.md#d4-production-monitoring-integration) · [Monitoring evidence and limits](backup-monitoring-runtime-validation.md#phase-14i2-focused-notification-validation)
- The owner accepted Immich production scheduler and monitoring migration and the online database-first consistency risk. Representative capture performance and additional external-library dependencies remain open. [Immich production evidence](backup-production-validation.md#immich-production-migration)
- Immich and Vaultwarden have verified independent encrypted B2 copies. The owner reported both workloads met the 24-hour site-loss RPO in the first two unattended runs and confirmed independent access to offsite recovery credentials was addressed. Sustained RPO and credential retrieval during an independent disaster-recovery exercise remain unverified. Verify production CIFS access and archive confidentiality. [Offsite evidence](backup-production-validation.md#immich-and-vaultwarden-offsite-production-deployment)
- Paperless production execution, scheduling and monitoring are operationally accepted. The owner verified both incident alerts resolved in Grafana and Discord after the compatibility correction. Sustained RPO remains open. [Paperless production evidence](backup-production-validation.md#paperless-production-migration)
- The owner completed Local Restic production backup cutover, maintenance scheduler adoption and legacy script retirement. First unattended production dispatch of all three maintenance operations, sustained backup RPO performance and Restic-specific Discord delivery remain open. [Local Restic production evidence](backup-production-validation.md#local-restic-production-migration)
- Functional production application recovery and representative production RTO remain unverified under the [owner-approved exercise deferral](backup-production-validation.md#production-recovery-exercise-deferral).
- Verify remaining DNS and Proxmox recovery and unattended backup requirements, replacement-hardware recovery and the broader recovery objectives. [Phase 1.7 production evidence](backup-production-validation.md#phase-17-infrastructure-protection)

[Migration roadmap](migration-roadmap.md) · [Recovery objectives](recovery-objectives.md)
