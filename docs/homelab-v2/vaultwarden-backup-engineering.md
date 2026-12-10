# Vaultwarden backup engineering

Phase 1.3b implemented a repository candidate for Vaultwarden. The production reconciliation recorded a roughly 1.3 MiB data directory, a daily backup, an intermittent desktop CIFS destination and script drift. The six-hour RPO and proposed three-hour schedule are policy targets. Phase 1.4 subsequently verified the candidate's core functionality in isolation. The owner reported partial production permissions remediation. Candidate scheduling and achieved production RPO remain unverified. [Backup reconciliation](../audits/backup-reconciliation-2026-12-02.md) · [Recovery policy](recovery-objectives.md) · [Isolated runtime results](backup-runtime-validation.md#vaultwarden)

## Backup method

| Method | Database and WAL | Files, dependencies and recovery |
|---|---|---|
| Vaultwarden built-in backup | SQLite backup available since Vaultwarden 1.32.1. It can produce a database snapshot while Vaultwarden runs. Restore the snapshot without sidecars from the old live database. | Requires a compatible deployed version. Attachments, Sends, keys and configuration require separate capture. Database and file captures can represent different moments. |
| SQLite Online Backup API or CLI `.backup` | Produces a consistent SQLite snapshot, including committed changes visible through the WAL. Restore the snapshot as a standalone database. | Requires a compatible SQLite client with access to the database. No planned application stop for the database operation. It cannot coordinate changes to attachments or Sends by itself. |
| Brief quiescence and local capture | Copy the database and its matching WAL if present after verified clean shutdown, and omit SHM. Verify a disposable copy with SQLite after restart. | Capture database, attachments, Sends, signing material and configuration in the same quiescent window. Requires Docker access and local staging. The service interruption is limited to stop, local capture and start under normal operation. |

Use **brief quiescence and local capture** initially. For the reported data size, it keeps the capture path small and addresses cross-file consistency without depending on the built-in backup command. The lab measured application interruption. Confirm timing again in any approved production window. No online backup mode is implemented. [Vaultwarden backup guidance](https://github.com/dani-garcia/vaultwarden/wiki/Backing-up-your-vault) · [SQLite Online Backup API](https://sqlite.org/backup.html)

## Dependencies and explicit inputs

Run the [backup script](../../scripts/backups/backup-vault.sh) using Bash 4.4 or later with the [shared library](../../scripts/backups/lib/backup-common.sh) alongside it. Use a compatible Docker CLI with permission to inspect, stop and start the designated container through an explicit local Unix socket. Python 3 with the standard-library `sqlite3` module checks the captured copy. There is no separate SQLite CLI package requirement. Other tools are the shared library's Linux utilities plus GNU `realpath`, `du`, `df`, `find`, `cp` and `dirname`. Docker inspection uses selected fields, JSON mount metadata and a flag for storage overrides. [Docker CLI formatting](https://docs.docker.com/engine/cli/formatting/)

Supply settings through the reviewed job environment. No production paths or share names are defaults. Paths must be absolute and canonical, using letters, digits, periods, underscores, hyphens and slashes.

| Setting | Purpose |
|---|---|
| `VW_CONTAINER`, `VW_DOCKER_SOCKET` | Container name or ID and absolute local Docker socket. The job pins the inspected container ID for later operations. |
| `VW_SOURCE_MOUNT`, `VW_SOURCE_FSTYPE`, `VW_SOURCE_DEVICE` | Expected exact local mountpoint, type and backing source as reported by `findmnt --raw`. Supported source types are ext4, XFS, Btrfs and ZFS. |
| `VW_DATA_DIR`, `VW_COMPOSE_FILE`, `VW_ENV_FILE` | Canonical live data directory, deployed Compose file, and protected environment file on that local filesystem. The env file must be nonempty and mode 0400 or 0600. |
| `VW_LOCAL_STAGE_ROOT` | Existing job-owned mode-0700 local directory on the source filesystem, outside the application data tree. It holds the stable advisory lock and private invocation staging. |
| `VW_DEST_MOUNT`, `VW_DEST_SOURCE`, `VW_DEST_ROOT` | Expected CIFS mountpoint, share source and existing restricted recovery-set directory beneath it. Provision the directory separately in an approved change. |

The script expects the repository's single writable host bind at `/data`, the default SQLite database, and default storage locations for keys, attachments and Sends. It rejects nested Docker mounts under `/data`, known storage location or database overrides, and symlink redirects in validated paths. Verify the effective configuration, image version, credential sources and absence of other writers before deployment. Custom persistence, external database services and external credential stores require their own recovery design. The process lock covers cooperating backups of this job. Coordinate separately with deployments, manual restarts and maintenance. [Compose definition](../../compose/vaultwarden/compose.yaml) · [Vaultwarden configuration reference](https://raw.githubusercontent.com/dani-garcia/vaultwarden/main/.env.template)

## Lifecycle and recovery sets

1. Verify tool availability and lock placement, then take the per-job lock. Verify the source mount and required files, container identity and state, destination mount and publication root, and approximate capacity on both filesystems. Capacity uses four times the apparent source size plus 16 MiB as a conservative screen. Quotas, concurrent writers and server behavior can still prevent later writes.
2. Only an initially running container is stopped. The job verifies a clean exit with exit code zero and no OOM kill before capturing. An already cleanly exited container is captured without starting it. An unexpected or changed state aborts the attempt.
3. Record UTC capture time at the start of local capture. Copy the database, matching WAL if present, signing keys, optional existing attachments, Sends, admin configuration and custom templates, plus the Compose file and environment file. Omit the SQLite SHM file and rebuildable caches. An unexpected nonempty rollback journal aborts this WAL-layout implementation.
4. Start an originally running container immediately after the local copy. Verify the Docker running state with bounded commands. A running container can still be unready. Application readiness and access checks are deployment gates. After restart handling succeeds, run `PRAGMA integrity_check` and check expected tables on a disposable local database/WAL copy, then build and validate the archive and manifest.
5. Recheck CIFS identity and publication-root containment before creating the remote stage, before transferring the archive and before publishing. The shared library verifies the final set and writes `.complete` last. The job separately logs `published_at_utc` after that marker. Use `captured_at_utc` to measure data age. The recovery ID reflects when remote staging began.

A completed recovery-set directory contains `vaultwarden.tar.gz`, `capture.txt`, `SHA256SUMS` and `.complete/`. The archive contains `data/`, `compose.yaml` and `.env`. The metadata records the capture time, database layout, inspected image ID and image reference. A mutable tag or a local image ID alone may be insufficient to retrieve that image on another host. Confirm a compatible version and preserve a retrievable digest or image through approved deployment planning.

The database and any included WAL are a pair. Restore them together into a clean data directory. SQLite rebuilds SHM on open. Keep sidecars from older recoveries out of the target directory. If a future backup method produces a self-contained database, restore it without old WAL or SHM. The integrity check and synthetic recovery demonstrate readable SQLite data. Full application consistency, credential recovery and service readiness require an isolated Vaultwarden restore. [Vaultwarden backup guidance](https://github.com/dani-garcia/vaultwarden/wiki/Backing-up-your-vault)

Capture preserves permission bits and numeric UID/GID for the selected files and directories, including the data root. It compares the staged metadata with the source before accepting capture. The staging parent remains private even if individual application files have broader modes. The captured environment file must remain mode 0400 or 0600. The tar archive records numeric owners. Review those IDs against the restore host and container before extracting into a clean, restricted directory. A privileged, authorized restore can apply the archived numeric owners and permission bits. An unprivileged restore applies only ownership permitted by the restore account. If user namespace mappings or IDs differ, map and verify the affected paths explicitly. Blanket recursive ownership changes can erase distinctions the archive preserves. Extended ACL and security-label recovery remain separate deployment checks.

## Failure handling and sensitive data

Only temporary destination unavailability detected in preflight returns retryable status 75. Contention returns 73, invalid configuration or identity returns 64, and capture, late destination, integrity or publication failure returns 74. An independent service recovery event is logged if restart fails or the container fails its running-state check. A restart failure by itself returns 70 and halts publication. If capture and recovery both fail, the job reports both outcomes and preserves the primary capture failure status.

The exit handler prioritizes service recovery before cleanup. Signals sent to the script are relayed to the locked worker, and the launcher waits. During recovery the worker records the signal and lets the bounded attempt finish before exiting. The recovery obligation clears only after Docker reports the original container running. An inspection interrupted by a signal can be rechecked once. A failed start or failed running-state verification is reported and ends the attempt without a recursive restart. Earlier backup failures retain their status. An initially stopped container stays stopped.

Docker calls are bounded from the client's perspective. A timed-out or interrupted command can leave an asynchronous daemon request in flight, and Docker can force a stop after the stop grace period. A forced or unclean stop is ineligible for capture. Verify scheduler signal and shutdown behavior before cutover. SIGKILL, power failure, daemon failure or uninterruptible I/O can leave an interrupted stage or the application stopped. Handle these through operator recovery and alerts.

The locally owned staging directory uses restrictive permissions. The archive includes sensitive state, environment settings and signing material. It is **not encrypted**. Independently verify CIFS server-side permissions and trust boundaries before permitting a transfer. Unix mode bits on the client cannot establish confidentiality on the share. Keep secrets, archive contents and raw diagnostics out of Git and logs. Independent encrypted storage remains separate work. Only invocation-owned staging is eligible for cleanup. Legacy archives, mirrors, and prior recovery sets are preserved. No pruning or delete-sync runs.

## Synthetic validation

From the repository root, run as an ordinary user:

```bash
bash -n scripts/backups/backup-vault.sh
bash -n tests/backups/test-backup-vaultwarden.sh
bash tests/backups/test-backup-common.sh
bash tests/backups/test-backup-vaultwarden.sh
```

The Vaultwarden suite passed with a real synthetic SQLite database and matching WAL, real archives and manifests, and actual local locks and signals. Extraction verified the WAL-only committed row, integrity, representative file and directory modes, environment file permissions, and the unprivileged account's UID/GID in both the archive and extracted files. Preserving and restoring different service IDs requires a separately authorized privileged lab test. Mocked Docker calls sent signals during recovery inspection and restart, including a restart failure. The suite also simulated mount discovery, destination disappearance and partial publication. An unmarked archive never triggered a success outcome. [Vaultwarden test suite](../../tests/backups/test-backup-vaultwarden.sh)

## Monitoring, restore and cutover gates

Core isolated functional validation is complete. The operator verified supervised backup, historical application restore, a real preflight Samba outage, genuine cooperative cancellation and textfile status. The restore reached HTTP readiness in 18 seconds and verified application recovery in 321 seconds. The genuine forced-termination exercise verified unresolved recovery and a separate successful service assessment. The owner later verified the first supervised production backup. Functional production recovery remains open. [Production evidence](backup-production-validation.md) · [Runtime evidence](backup-runtime-validation.md#vaultwarden)

Keep the current production script, daily schedule and legacy date-named archive signal operating until a reviewed cutover. The candidate collector uses the capture time of the validated completion-marked set. In Phase 1.4h, a genuine backup resolved Vaultwarden freshness and interruption alerts through the local webhook and the operator confirmed the successful explicit service-recovery assessment. Missing registered evidence fired and resolved in a separate exercise. The owner verified production scraping, alert policy and genuine Vaultwarden firing and resolved delivery in Discord. Scheduler cutover requires separate owner approval. [D.4 production evidence](backup-production-validation.md#d4-production-monitoring-integration) The three-hour candidate schedule and retries cannot guarantee a six-hour off-host RPO while the desktop is unavailable. [Phase 1.4h evidence](backup-monitoring-runtime-validation.md#mon-07--vaultwarden-freshness-and-interruption-predicates-resolved) · [Backup status engineering](backup-status-engineering.md)

Before an individually approved promotion, verify production image and socket compatibility, graceful stop and readiness, capacity, expected mounts, destination ACLs and confidentiality, and availability of the protected environment and exact image for recovery. Stalled or disconnected CIFS writes during active transfer remain untested. Use the updated runbook for both historical formats, measure recovery time and data age, and verify exact recovery evidence. Select an approved window and one scheduler for cutover. [Vaultwarden restore runbook](../../runbooks/restore-vaultwarden.md)

For rollback, return to the approved prior script and its scheduler after verifying service health and the active monitoring signal. Preserve all new and historical recovery sets. Treat any fresh legacy run and its retention behavior as a separate operator decision. Follow [change control](../change-control.md).
