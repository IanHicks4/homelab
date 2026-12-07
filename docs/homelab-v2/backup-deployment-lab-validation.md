# Backup deployment lab validation

Use this checklist during Phase 1.4 and individual rollout approvals. The repository suites use synthetic fixtures. Lab systemd activation, Docker, network shares and restore exercises require a separately authorized isolated VM.

The operator completed the isolated Local Restic, CIFS, Vaultwarden, Paperless and Immich core exercises. All nine repository suites passed on the validation VM, including genuine Restic and Promtool coverage. Phase 1.4h accepted regular scheduled Local Restic execution and verified the isolated monitoring path to a local webhook. LAB-020 remains deferred despite successful subsequent runs. Use this checklist for reproductions and newly approved exercises. [Observed runtime results and remaining gates](backup-runtime-validation.md)

## Prerequisites

- Ubuntu 24.04-compatible Linux VM booted with systemd 255, Linux procfs and an ext4 scratch filesystem. Record local time synchronization and test elapsed UTC schedule windows across both New York DST transitions.
- Bash 4.4 or later, Python 3.10 or later with SQLite support, and the backup-specific tools in the engineering guides. The Ubuntu package prerequisites for the repository suites include `bash`, `python3`, `git`, `util-linux`, `coreutils`, `findutils`, `diffutils`, `tar`, `gzip`, an `awk` provider such as `mawk`, `grep`, `sed`, `jq`, `procps` and `ripgrep` (command `rg`). The Restic suites check required commands before creating fixtures. Missing commands fail the suite. The real Restic binary remains optional for those suites.
- Restic **0.16.4**, a compatible Valkey 9 `valkey-check-rdb`, Promtool matching the intended Prometheus version and ShellCheck. Use already approved lab dependencies. The genuine disposable Restic paths skip if the expected binary is absent.
- Disposable Docker stacks with fixture-only identities, synthetic Vaultwarden entries and attachments, Immich photos and database records, and Paperless documents, PostgreSQL state and Valkey RDB data. Use isolated restoration networks and disable production routes, identities, producers, consumers and notifications.
- A representative lab CIFS server and automount with isolated credentials. Test intentional offline state, wrong mounted source/type, denied access, movement/remount during operations, and subsequent recoverability. Use protected repository and application credentials recoverable independently of the lab host.

## Repository checks as an ordinary user

From a clean reviewed checkout run:

```bash
for test in test-backup-common test-backup-vaultwarden test-backup-immich \
  test-backup-paperless test-backup-restic test-maintain-restic; do
  bash "tests/backups/$test.sh" || exit
done
bash tests/backups/test-restic-event-delivery.sh
bash tests/monitoring/test-backup-status.sh
bash tests/deployment/test-backup-deployment.sh
systemd-analyze calendar '*-*-* *:00/5:00 UTC' '*-*-* *:02/15:00 UTC'
systemd-analyze verify deploy/systemd/*.service deploy/systemd/*.timer
promtool check rules configs/monitoring/backup-status-candidates.rules.yml
promtool test rules tests/monitoring/backup-status-candidates.test.yml
bash -n tests/deployment/test-backup-deployment.sh
shellcheck tests/deployment/test-backup-deployment.sh
git diff --check
bash scripts/check_secrets.sh
```

The monitoring runner checks generated exposition and runs rule fixtures when Promtool exists. Use fresh ordinary-user temp directories with visible Unix ownership. The deployment suite stages synthetic Git commits in disposable directories, uses the real writer against synthetic ext4 recovery records, and sends actual process signals. It models schedule state and clock boundaries with fixed clocks. Most application mount and Docker cases are mocked. The shared suite also runs the exact runtime `findmnt` target enumeration on the real kernel mount table and compares its raw output with the observed scratch mount. On a whole ext4 scratch filesystem, the Restic backup and maintenance suites also run the actual mount identity and capacity checks against disposable fixtures, even with a mocked Restic backend. If the scratch filesystem is unsuitable, the suites print a skip for that part and retain the mocked negative cases. The genuine Restic branches require 0.16.4 and use only disposable repositories to demonstrate history, checks, retention dry-run and exact-ID reads/restores. No repository fixture demonstrates real production CIFS, Docker, application recovery or systemd lifecycle.

## Phase 1.4 corrective release validation

The first systemd-launched local Restic backup on the isolated Ubuntu 24.04.5 VM failed with exit 64 on release `ae0979f89a269cb2bd6eb639d4db1cd936e38060`. The launcher finalized the attempt. The failure occurred before snapshot or recovery-record creation. util-linux 2.39.3 rejects combining `--list` and `--raw`. The same enumeration path was used in Restic maintenance, Vaultwarden, Immich and Paperless. The earlier tests accepted the incompatible command in their mocks, even where the repository backend was genuine. The correction shares the compatible raw invocation across all four jobs. It retains the timeout, mount identity and nested-mount rejection checks.

For a separately approved corrective-release rerun in the isolated VM:

1. Run `findmnt --version` and `findmnt --kernel --noheadings --raw --output TARGET`. Expect exit 0 and one absolute target per line. Run the nine suites above as an ordinary user with the listed packages. Expect the genuine mount-table assertion, no cleanup prompts and a clear explanation for any skipped coverage.
2. Use the [release procedure](backup-deployment-engineering.md) to plan, stage and promote only the reviewed correction. Keep timers disabled. Verify that `current` identifies the expected commit. Use the approved disposable ext4 source and Restic 0.16.4 repository, with separately protected fixture credentials and stable locks.
3. Execute the supervised manual local Restic candidate and confirm the actual child result, exact completed status record and snapshot ID. Run the structural and full-data checks and retention dry-run against that same disposable repository. Verify the previous snapshots remain present and restore a representative test file from the exact ID into a new isolated directory.
4. Repeat the affected Vaultwarden, Immich and Paperless preflights in their approved disposable stacks. Verify an expected mounted destination succeeds and wrong or unavailable mounts fail safely. Verify nested mounts only in a separately authorized environment. Keep repository IDs, device details and diagnostics private.

### LAB-010 and LAB-011 — Local Restic publication event

The operator confirmed that release `0f4be3bc6b43cd18b9aa4bae8d31812b0ebe18a8` created a genuine snapshot and a completed recovery set. The launcher recorded `publication_unverified` followed by `success`. The attempt retained exit 0 with no registered recovery point, and the collector reported `recovery_known=0` and `capture_timestamp_seconds=-1`.

The script saves its original stderr on FD 3 and suppresses ordinary stderr. `backup_log` writes explicitly to stderr, so the former stdout redirection discarded the event. The correction sends the validation, lock contention and lock failure events to FD 3 with `2>&3`. Raw Restic diagnostics remain suppressed. The regression tests check the exact stderr line and recovery ID, empty stdout, lock exit codes and diagnostic redaction. The event-delivery test runs the actual backup script with a mocked Restic backend, real ext4 mount checks, the real launcher event parser and the real status writer. It skips if a whole ext4 scratch mount is unavailable. When Restic 0.16.4 is present, the disposable real repository suite also verifies each backup's event and performs its existing restore checks.

**Passed for the corrective runtime.** The operator verified genuine publication, exact registration and two historical exact-ID restores. Scheduled enabled execution remains unverified. For a rerun, use the supervised manual local Restic service with disposable inputs, candidate timers disabled and Restic 0.16.4. Check the finalized attempt's exact recovery ID and snapshot ID, the collector's capture timestamp against `snapshot.json`, and representative file contents from an exact-ID restore. Preserve previously unregistered sets for separately approved exact-ID reconciliation. [Local Restic results](backup-runtime-validation.md#local-restic) · [Backup status engineering](backup-status-engineering.md)

### LAB-014 and LAB-015 — Stacked CIFS automounts

The operator reproduced exit 75 on release `bf7611e73749c3866c9ed2f72c6a8f61fc1559eb` with both cold and warm CIFS mounts. Connectivity and directory access succeeded. With util-linux 2.39.3, the original `findmnt` command returned the autofs and CIFS rows at the same target. The autofs prefix check classified both rows as an unavailable destination. The corrected lookup uses `--uniq` and compares the result with the kernel mount ID of the opened directory before trusting the filesystem and source. The child-path lookups in Vaultwarden, Immich and Paperless also deduplicate by target. Nested-mount enumeration keeps all rows. The collector already checks mount identity by open descriptor, and local Restic requires a single unambiguous local identity.

Run `bash tests/backups/test-backup-common.sh` to exercise real `findmnt` against synthetic stacked mountinfo, including a tmpfs cover over the expected CIFS row and a case where the retained row has the wrong mount ID. The test directory is local and `mountpoint` is mocked for these synthetic targets. The same suite tests a real ordinary directory and uses mocks for standalone CIFS, autofs-only, wrong source, lookup ambiguity, stalls and source error classification. Live stacked kernel mounts and remote writes require the approved lab exercise below.

**Closed for the tested runtime behavior.** The operator verified cold and warm access, wrong-source and wrong-filesystem rejection, private-namespace overmount rejection, genuine remote publication, offline rejection and preservation of earlier sets. The operator also verified safe rejection and cleanup when the destination was replaced after staging. Stalled or disconnected writes during active transfer remain untested. [CIFS results](backup-runtime-validation.md#cifs-and-automount)

For a separately approved rerun, stage the exact reviewed release in the isolated VM. Keep candidate timers disabled. Use a disposable CIFS share and synthetic application data. Record the recovery IDs and manifest verification results for the completed sets already present on that share.

1. Start with the lab automount idle. Check for an autofs-only row with `findmnt --kernel --nocanonicalize --mountpoint "$lab_mount" --noheadings --raw --output ID,FSTYPE,SOURCE` before accessing the path. Run the approved supervised manual backup. Confirm it triggers CIFS and publishes a complete, manifest-verified recovery set on the remote share. Run it again with CIFS warm. Verify the configured source and exact recovery record on both runs.
2. With that share reachable, source the reviewed `scripts/backups/lib/backup-common.sh` and run `backup_require_mount destination "$lab_mount" cifs //example.invalid/wrong-share 10`. Expect exit 64. This changes only the expected source for the test.
3. From an authorized lab administrator shell, use the private mount namespace below to cover the disposable CIFS mount with tmpfs. Set `release` to the reviewed absolute release directory, `lab_mount` to the dedicated lab mountpoint, and `lab_share` to its configured CIFS source. The first probe must pass before the cover is created. The second must exit 64 while the expected CIFS row still exists underneath. After leaving the namespace, confirm the original namespace still resolves the expected CIFS share.

   ```bash
   unshare --mount --propagation private bash -s -- "$release" "$lab_mount" "$lab_share" <<'BASH'
   set -eu
   source "$1/scripts/backups/lib/backup-common.sh"
   lab_mount=$2
   lab_share=$3
   backup_require_mount destination "$lab_mount" cifs "$lab_share" 10
   mount -t tmpfs -o size=1m,nosuid,nodev,noexec lab-overmount "$lab_mount"
   trap 'umount -- "$lab_mount"' EXIT
   findmnt --kernel --mountpoint "$lab_mount" --noheadings --raw --output ID,FSTYPE,SOURCE
   status=0
   backup_require_mount destination "$lab_mount" cifs "$lab_share" 10 || status=$?
   [[ $status == 64 ]]
   BASH
   ```

4. With the lab automount cold and the disposable endpoint unreachable, confirm that preflight exits 75 within its timeout and publishes no new set, including no local fallback. Reconnect the endpoint and verify earlier recovery IDs and their manifests. Include the sets created by the cold and warm runs. Record the statuses and release SHA in the lab results without recording private share or credential details.

### Vaultwarden isolated functional validation

The operator verified supervised backup, CIFS publication and durable registration, a timed historical restore, preflight outage handling, cooperative cancellation during Docker shutdown and the resulting collector output. The valid outage test stopped Samba on the separate target VM. The earlier attempt on the client VM created a backup and supplied no outage evidence. [Vaultwarden results](backup-runtime-validation.md#vaultwarden) · [Restore runbook](../../runbooks/restore-vaultwarden.md)

### LAB-016 through LAB-021 — Paperless runtime validation

- **LAB-016, root source mount.** PR #63 corrected rejection of `PL_SOURCE_MOUNT=/`. The regression exercised both source layouts and retained the identity, nesting and path checks. On the reviewed release, the operator verified genuine wrong-device rejection and successful root-source capture, publication and durable registration.
- **LAB-017, PostgreSQL 18 provisioning.** Initialization failed because the lab bind-mount parent directories were root-owned with mode 0700. A targeted ownership correction allowed PostgreSQL to initialize. Review access and traversal for the required container identity during lab provisioning. This finding concerns lab directory ownership.
- **LAB-018, dependency readiness procedure.** The initial operator loop kept polling after a dependency container had exited. The corrected procedure checks container state on each iteration and stops on exit, with a bounded wait for readiness. Review the dependency failure before attempting to continue.

The initial provisioning exercise reached HTTP readiness in 20 seconds and verified genuine Valkey 9.1.2 RDB creation and checker validation. Phase 1.4f subsequently verified two complete sets, historical application recovery, a cold CIFS outage, and cooperative cancellation during application shutdown. LAB-019 tracks the expected browser relay expiration. LAB-020 tracks the unconfirmed test reliability issue. LAB-021 records the lab checker placement fix and the production managed dependency gate. [Paperless evidence and issue register](backup-runtime-validation.md#paperless)

For an approved rerun, leave the timer disabled. Confirm exact source identity and placement, the separate CIFS destination, and the compatible checker on the restricted launcher `PATH`. Coordinate external writers before the supervised manual invocation. Restore an exact set into the separate project and evaluate pending tasks before permitting workers. Further lab work includes cancellation during broker shutdown, SQL export and dependency polling, forced termination and active CIFS stalls or disconnects. [Restore procedure](../../runbooks/restore-paperless.md)

### LAB-022 — Immich media filesystem provisioning

The initial provisioning procedure used `blkid -L`, which resolves a filesystem label to a device path. `findmnt --verify` rejected the resulting `fstab` source before mount. The operator queried the UUID from the independently verified block device, corrected the entry, and verified filesystem identity, persistent mount configuration and capacity. This resolved an operator procedure defect. For a later approved provisioning exercise, query the verified device explicitly with `blkid -s UUID -o value "$media_device"`. [blkid reference](https://man7.org/linux/man-pages/man8/blkid.8.html)

### LAB-023 — Immich PostgreSQL 14 metadata capture

On release `a6c85d274ab780478b01b46ddd6b812ecdbe395a`, the first supervised Immich v3.2.2 backup in the isolated VM recorded exit 64 and outcome `failed`. Filesystem, CIFS, repository, capacity, container and database connectivity checks passed. No Restic snapshot or recovery record was created, and all application containers remained healthy.

The PostgreSQL 14.19 client received both queries in one `--command` argument and printed the final result only. The former mock printed both results and masked the failure. PR #65 split the arguments and added regression coverage for complete metadata and fail-closed handling. The operator subsequently verified the prior and corrected output against genuine PostgreSQL. The corrected query returned `140019` and all eight extensions, and both backups passed publication and independent metadata readback. **Resolved for the tested runtime behavior.** [PostgreSQL 14 psql](https://www.postgresql.org/docs/14/app-psql.html) · [Immich runtime evidence](backup-runtime-validation.md#immich)

Phase 1.4g also verified an exact historical restore, cold CIFS outage handling and cooperative cancellation during SQL export. The scheduled retry path, other interruption phases, production persistence and full-library recovery remain open. Keep candidate timers inactive for reproductions and select the exact historical point from private evidence. [Restore procedure](../../runbooks/restore-immich.md) · [Remaining acceptance gates](backup-runtime-validation.md#remaining-acceptance-gates)

## Phase 1.4h monitoring and scheduler validation

The existing lab timer selected a single eligible noon UTC Local Restic backup, registered recovery automatically and skipped duplicate dispatch on later eligibility ticks. This accepts the regular backup path. Scheduled maintenance, retry during destination outage and genuine Restic cancellation remain open. [Timer evidence](backup-monitoring-runtime-validation.md#scheduled-local-restic-backup)

The operator verified both live exporter collectors, Prometheus scraping and evaluation, and Grafana firing and resolved delivery across MON-01 through MON-08. Before production alert adoption, review MON-F01, exercise separate No Data and invalid-evidence scenarios, check policy, templates and selectors, and verify actual external Discord firing and resolved delivery. Datasource-error fan-out and independent monitoring during host loss remain untested. [Monitoring evidence](backup-monitoring-runtime-validation.md) · [MON-F01](backup-monitoring-runtime-validation.md#mon-f01--resolution-during-telemetry-loss)

## Authorized VM exercise

1. Review exact commit, candidate unit contents and config. Follow the [staging procedure](backup-deployment-engineering.md). Verify trusted runtime and unit files, stable locks, credential access, approved environment and phase-specific restore prerequisites.
2. Stage two releases and exercise atomic promotion and rollback. Confirm that an active job prevents pointer changes, children run from one release, old releases and stable locks survive, and disabled timers receive no work. Verify no legacy lab schedule changes when staging or promoting.
3. Check each candidate service and timer instance with `systemd-analyze verify`. In the isolated VM only, use short synthetic windows or time fixtures to exercise duplicate activation, stop, clock rollback, reboot, timers missed outside the dispatch grace, supersession, disablement and bounded retry. Verify the configured normal and separate recovery deadlines with both a cooperative backup and a killable TERM-ignoring descendant. Confirm TERM reaches the entry point first and recovery can complete within grace. Confirm escalation cannot release locks over live descendants. Verify both scheduled and supervised manual invocations under `KillMode=mixed`. Test the actual final cgroup fence during grace and status finalization. Confirm expiry shows an abandoned attempt when no actual result was persisted, retains previous capture evidence, and does not trigger a retry. Review unresolved service recovery and kernel-blocked process behavior.
4. Run one workload at a time with approved test identities and actual storage. Compare no destination, wrong mount and I/O interruption. Confirm exit 75 schedules only eligible retries and exit 3, other failures, lock contention and failed registration do not schedule them. Verify a valid registration is associated with the exact captured point. Demonstrate that the repository and earlier snapshots remain intact.
5. Restore synthetic data using exact IDs or manifest-verified sets. Check representative login/data or file contents and record data age and elapsed recovery time. Exercise Paperless broker persistence with a genuine Valkey 9 RDB and queue replay controls. Validate Immich original-to-database relations, not just mirror size.
6. Run structural and full Restic data checks and both retention dry runs, recording timing and inventory preservation. Test maintenance missing, never-successful, failed, interrupted and overdue signals. Verify node-exporter textfile parsing, real Prometheus selectors, Grafana No Data/Error routing and actual notification delivery in the approved test channel. Test healthy, missing, stale and resolved output without replacing legacy coverage.
7. Rehearse rollback with a paused timer, backed-out pending retry generation, prior release, unit and config restoration, and preserved status and recovery sets. Record exact SHA, observed services/timers, tool versions and open gates. Plan the authorized production changes by workload, including the Restic permission and credential migration and the unresolved Paperless unattended-writer gate.
