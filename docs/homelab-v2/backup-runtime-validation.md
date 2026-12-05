# Phase 1.4 backup runtime validation

The operator supplied these results from the isolated Ubuntu 24.04 backup-validation VM and a separate Samba target VM. The reviewed runtime release was `e309892913cf0430788ce7c329d188e45fc15228`. The exercises used synthetic data and isolated access. Production migration and cutover remain unauthorized.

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

## Remaining acceptance gates

Vaultwarden core isolated functional validation is complete. Phase 1 remains open. Verify scheduled enabled Restic execution, actual application forced termination and unresolved recovery handling, and stalled or disconnected CIFS transfers. Verify Paperless and Immich application recovery, live Prometheus scraping and Grafana alert delivery, and production destination ACLs and confidentiality. Independent encrypted protection, production-specific migration and rollback approval, replacement-hardware recovery and the broader recovery objectives remain open. [Migration roadmap](migration-roadmap.md) · [Recovery objectives](recovery-objectives.md)
