# Phase 1.4 backup runtime validation

The operator supplied these results from the isolated Ubuntu 24.04 backup-validation VM and a separate Samba target VM. The Local Restic, CIFS and Vaultwarden record used reviewed release `e309892913cf0430788ce7c329d188e45fc15228`. Paperless used the later release listed below. The exercises used synthetic data and isolated access. Production migration and cutover remain unauthorized.

## Local Restic

LAB-010 and LAB-011 passed corrective runtime validation after PR #60. The actual systemd-launched backup used Restic 0.16.4 on ext4, published a completed set and registered its exact recovery point. The operator restored two historical snapshots independently by exact snapshot ID and compared the original and modified test files and a 16 MiB binary fixture successfully.

| Operation | Observed result |
|---|---|
| Structural repository check | Passed in approximately 2.039 seconds |
| Full stored-data check | Passed in approximately 2.134 seconds |
| Retention dry runs | Approximately 3.542 seconds. Both policies reported two retained snapshots and zero removals |

No snapshots were pruned or deleted. The operator exercised the real systemd deployment, invocation locking and repository lock contention. Repository contention preserved prior recovery evidence. Cooperative and forced cancellation and the outer systemd containment were exercised with a dedicated launcher fixture. Genuine Restic cancellation and scheduled enabled Restic execution remain unverified.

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

LAB-014 and LAB-015 are closed for these tested behaviors. Stalled or disconnected CIFS writes during active transfer remain untested.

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

The operator was instructed to record a direct successful health assessment with `assess-service`. Completion of that update was not supplied. Prometheus scraping and Grafana alert delivery remain unverified. [Metric contract](backup-status-engineering.md#metric-contract)

## Paperless

Phase 1.4f exercised reviewed and deployed release `a6c85d274ab780478b01b46ddd6b812ecdbe395a`, which includes PR #63. The operator imported the commit into the protected root-owned Git repository, verified it, staged it and promoted it. All 11 runtime artifacts passed integrity verification. All nine regression suites passed across the initial run and the deployment-suite rerun, including genuine Restic and Promtool coverage. The first deployment run hit one descendant supervision diagnostic assertion. Ten isolated reruns and the full deployment suite passed afterward. The launcher and deployment test were unchanged from the previous runtime release. The cause remains unconfirmed and is tracked under LAB-020.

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
| LAB-020 | A descendant supervision diagnostic assertion failed on the first deployment run. A test synchronization race is suspected. Ten isolated reruns and the full suite passed. Diagnosis and any correction are deferred for review before production acceptance. |
| LAB-021 | The compatible Valkey checker was initially outside the launcher's restricted `PATH` and could not be found under the exact supervised environment. After checking package ownership, the operator installed a checksum-identical root-owned executable at `/usr/bin/valkey-check-rdb` in the lab. Genuine RDB validation passed. Production requires a reviewed managed installation method. |

Core isolated backup, historical application restoration, destination outage and cooperative cancellation validation are complete. Production writer coordination and unattended safety, CIFS server-side permissions and archive confidentiality, independent encrypted protection, managed checker installation, representative production-sized capture and recovery performance, further cancellation and transfer scenarios, and production deployment, schedule changes and operational acceptance remain open. [Lab checklist](backup-deployment-lab-validation.md#lab-016-through-lab-021--paperless-runtime-validation)

## Remaining acceptance gates

Vaultwarden and Paperless core isolated functional validation is complete. Phase 1 remains open. Verify scheduled enabled Restic execution, actual application forced termination and unresolved recovery handling, stalled or disconnected CIFS transfers, Immich application recovery, live Prometheus scraping and Grafana alert delivery, and production destination ACLs and confidentiality. Independent encrypted protection, production-specific migration and rollback approval, replacement-hardware recovery and the broader recovery objectives remain open. [Migration roadmap](migration-roadmap.md) · [Recovery objectives](recovery-objectives.md)
