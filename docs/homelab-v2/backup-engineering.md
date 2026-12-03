# Shared backup safeguards

Phase 1.3a provides a source-only Bash library for future backup jobs. Application backups, scheduling and production promotion remain pending. The [recovery policy](recovery-objectives.md) supplies the targets that integrations must validate.

## Architecture and interfaces

Source [backup-common.sh](../../scripts/backups/lib/backup-common.sh) from Bash. Sourcing defines functions without I/O, traps, shell option changes or filesystem writes. The library owns filesystem preflight checks, per-job locking, flat staging, artifact validation, publication and outcome formatting. Applications own data selection, database consistency, service lifecycle, retention, trap installation and orchestration.

Dependencies are Bash 4.4 or later, util-linux `findmnt`, `mountpoint` and `flock`, GNU coreutils `timeout`, `date`, `mktemp`, `stat`, `sha256sum`, `wc`, `mv`, `mkdir`, `rm` and `rmdir`, plus `cmp`, `awk`, `gzip` and GNU `tar`. The mount check uses Linux kernel mount metadata. Publication uses GNU `mv -nT`. Check versions and filesystem behavior on intended integration hosts.

| Interface | Contract |
|---|---|
| `backup_require_mount ROLE PATH FSTYPE SOURCE [SECONDS]` | Check an absolute mountpoint for the exact kernel-visible filesystem type and source. Use `destination` for read, search and write access and `source` for read and search access. Expect the source spelling reported by `findmnt --raw`, including any escapes and subvolume suffix. The default preflight timeout is 10 seconds, with a 2-second termination grace. An inaccessible, absent or autofs-only destination returns 75. A mounted identity mismatch or invalid source returns 64. |
| `backup_require_source file\|directory PATH` | Check the type and readability of an absolute required path, including search permission for directories. Returns 64 on failure. Use the mount check separately for mounted source data. |
| `backup_with_lock LOCK_FILE COMMAND [ARG ...]` | Run a foreground function or command under a nonblocking exclusive lock in a subshell with umask 077. Use a stable absolute lock path in a trusted local directory per job. Returns 73 on contention, 64 for invalid setup, 74 on lock system failure, or the command's status. |
| `backup_begin_set ROOT` | Create a unique, private staging directory below an existing absolute publication root. Call directly in the job shell after preflight. Sets `BACKUP_STAGE_DIR` and `BACKUP_RECOVERY_ID`. Invalid arguments or an active stage return 64. I/O failures return 74. |
| `backup_validate_artifact FILE` | Check for a readable, nonempty regular file without following a final symlink. For `.gz`, stream and count actual decompressed bytes across all members, rejecting corrupt or empty payloads. For `.tar.gz`, test gzip integrity and require a readable tar listing with at least one member. Other suffixes receive file checks only. Returns 74 on failure. |
| `backup_write_manifest DIR NAME [NAME ...]` | Validate the declared artifacts in an absolute directory, then write `SHA256SUMS` exclusively. Use distinct flat basenames beginning with an ASCII letter or digit and containing letters, digits, periods, underscores or hyphens. The manifest name is reserved. Invalid inputs return 64. Existing manifests, invalid artifacts and write failures return 74. |
| `backup_verify_manifest DIR NAME [NAME ...]` | Recompute SHA-256 hashes for the same ordered artifact list and compare it with the stored manifest. Paths come from the caller. Invalid inputs return 64. Missing files, read and digest failures, or a mismatch return 74. |
| `backup_publish_set NAME [NAME ...]` | Validate the active owned stage, including the exact artifact list and manifest. Generate a manifest if needed. Move without replacing a destination, verify the final directory identity and layout, verify its artifact hashes against the unchanged manifest, then create the completion marker. Returns 64 for invalid inputs or ownership and 74 for artifact, collision or publication failures. On success clears `BACKUP_STAGE_DIR` and retains `BACKUP_RECOVERY_ID`. |
| `backup_cleanup_stage` | Clean only the invocation's recorded staging directory. Check process ownership and directory identity, then unlink flat entries and remove the empty directory. Returns 0 if no stage remains, 64 on ownership mismatch and 74 on an I/O or layout failure. Accepts no path argument. |
| `backup_retryable STATUS` | Returns 0 only for status 75 and 1 for other statuses. |
| `backup_log JOB OUTCOME [RECOVERY_ID]` | Write a single structured line to stderr. Use a static lowercase job slug and a generated recovery ID when one exists. Returns 64 for invalid fields. |

The lock applies to cooperating invocations using the same lock file. The kernel releases the lock once the last copy of its descriptor closes. Foreground children may inherit it, so avoid leaving children or daemons running with the descriptor. Preserve the lock file and let the operating system manage the lock. Separate job locks allow independent jobs to run concurrently.

## Execution lifecycle and publication

1. Acquire the local job lock. Verify required source files, source filesystems and destination identity before writing to the share or stopping services. Resolve the destination with a metadata probe so a configured automount can activate. Leave mount repair to the operator.
2. Create or resolve the job's publication directory under the verified mount. Use a trusted directory with restricted access, no nested mount or redirect, and a single cooperating publisher per job. Begin staging inside it. Call staging, publication and cleanup in the same job shell without command substitution or an intervening subshell.
3. Capture application-aware artifacts as flat files below `BACKUP_STAGE_DIR`. Only write the declared artifacts and close their writers before validation. Applications decide when to start or restart services based on capture requirements.
4. Publish after staging validation. An ID such as `20261203T010203Z-a1B2c3D4e5` contains the UTC staging start and a random suffix from `mktemp`. The library moves the hidden sibling `.stage-<ID>` to `<ID>` with no-clobber behavior and then checks the final directory and its artifacts. It creates an empty `.complete` directory only after those checks pass. Consumers only consider final ID directories with the marker and should verify their expected artifact list against `SHA256SUMS` before using them.
5. Report the artifact and service outcomes, and clean up only the job's remaining stage. The job lock spans capture, restart handling, publication and cleanup.

Example orchestration for a caller that defines its own `capture_artifacts` function and supplies paths explicitly:

```bash
source "$library_path"

run_backup() {
    trap 'status=$?; backup_cleanup_stage || { backup_log example backup_failed; if (( status == 0 )); then status=74; fi; }; exit "$status"' EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM

    backup_require_mount destination "$destination_mount" cifs "$expected_share" || return "$?"
    backup_require_source directory "$source_directory" || return "$?"
    backup_begin_set "$publication_root" || return "$?"
    capture_artifacts "$BACKUP_STAGE_DIR" || return 74
    backup_publish_set database.gz files.tar.gz || return "$?"
    backup_log example validated "$BACKUP_RECOVERY_ID"
}

backup_with_lock "$local_lock_file" run_backup
```

Here `publication_root` is an existing restricted directory below the validated destination. The caller maps failures to structured outcomes. Explicitly check command status even when using Bash `errexit`, which can be suppressed in conditionally invoked functions.

## Outcomes and interruption

Each line uses `job=<slug> outcome=<event> recovery_id=<ID-or-dash> retryable=<yes-or-no>`. Use allowlisted fields only. Keep paths, credentials, database output and private application data out of these events.

| Status | Outcome | Handling |
|---|---|---|
| 0 | `validated` | The recovery set was published and has a completion marker. |
| 75 | `destination_unavailable` | Eligible for a bounded retry after destination preflight fails before capture. |
| 73 | `lock_contended` | Record a skipped invocation. Let the lock holder continue without queueing another attempt. |
| 64 | `invalid_input` | Review source, configuration, or unexpected mounted filesystem identity. |
| 74 | `backup_failed` | Inspect capture, validation, publication or cleanup failure. No automatic retry. |
| 70 | `service_recovery_failed` | Caller reports restart or recovery failure and raises an operational alert. No automatic retry. |

If capture and service recovery both fail, emit both events and keep the primary backup failure status. If a set was published and the service recovery fails, emit `validated` for the set and `service_recovery_failed` for the service, then exit 70. Application integrations should retain any service restart details in their approved operational logs. A failure after a marker was created can leave a usable set even if the caller never logs success.

The caller's EXIT and signal handling should preserve its original failure status and attempt cleanup and required application recovery. CTRL-C or SIGTERM can enter those handlers. SIGKILL, a process crash or power loss can leave a hidden stage or an unmarked final directory. Leave those directories for separately reviewed recovery or cleanup. The library performs no recursive cleanup and never sweeps previous recovery points.

## Filesystem and integrity limits

The accessibility probe uses filesystem metadata and permission checks. It cannot prove sustained share access or that the server will accept a later write. Timeouts cover preflight where the kernel permits interruption, and cannot guarantee that a blocked network filesystem operation stops promptly. The mount can change after validation. Revalidate at critical boundaries and test disappearance or remount behavior with the real destination before promotion.

Same-parent staging keeps the move on one filesystem in the intended setup. Publication requires the final directory to retain the stage's device and inode. A copy fallback or unstable filesystem identity can fail verification and leave an unmarked directory. CIFS rename, inode reporting, caching and permissions require integration testing. Final verification is point-in-time and cannot rule out concurrent mount or filesystem changes. A visible marker does not guarantee durable server-side storage after power loss.

Archive checks and the unsigned manifest detect supported format errors and file changes. Always check the database export's exit status, including every step of a compression pipeline. A producer can fail after emitting valid content. Application-level consistency and successful restoration require separate tests.

## Scheduling proposal

Evaluate one systemd timer and oneshot worker per job in a separate change. Keep the existing cron schedule in place during this phase. A future cutover needs one active scheduler per job. Use the regular cadences and workload scope in the [recovery policy](recovery-objectives.md), staggering bandwidth- and I/O-heavy jobs such as Immich and Restic. Measure contention and add shared coordination only if overlapping workloads interfere.

Start with a 30-minute retry interval for destination preflight status 75. Keep at most one pending retry per job. Bound its count and elapsed time to the current scheduled window, with the next scheduled run superseding pending retries. Release the job lock between attempts. Both scheduled runs and retries must use the same lock and check retry eligibility again before capture. If a regular run is already active, report contention and skip the retry. Keep restart, artifact and wrong-identity failures terminal for automated retry and surface them immediately.

Monitor the age of captured data in the last validated complete recovery point against its RPO, independently of attempt count and scheduler health. The ID records when staging began. Future application integrations must record the actual capture time separately from successful publication time. An unavailable desktop can prevent any off-host success even after retries. Report breaches and stale or missing collector output. Test compatibility with the existing freshness collector and retain alerts until replacements are validated. The metrics producer and timer implementation remain future work.

## Tests and integration

Run from the repository root as an ordinary user:

```bash
bash -n scripts/backups/lib/backup-common.sh
bash -n tests/backups/test-backup-common.sh
bash tests/backups/test-backup-common.sh
```

The [test harness](../../tests/backups/test-backup-common.sh) exercises real temporary files, gzip payloads and concatenated members, archives, manifests, locks, publication, signals and cleanup. It simulates mount identities, unavailability, a stalled probe, a fixed clock, incomplete or changed final artifacts, and a completion-marker failure. A synthetic job exercises the documented workflow on successful capture and capture failure. The suite invokes `--force-failure` in a subprocess and asserts its diagnostic and nonzero exit status. No production data or mounted remote filesystem is used.

For Vaultwarden, wire the lock and preflight into a separate application change before service interruption. Evaluate an online database backup paired with the required configuration and other application files. Use a reviewed quiesce and restart path if online capture cannot produce a consistent set. Keep prior recovery points and run an isolated, timed restore including credential/configuration recovery before promotion. Verify that application publication roots resolve beneath their intended filesystems, and test real CIFS and autofs behavior, mount disappearance, interrupted publication and restart failure in a lab. Plan rollback to the previously approved script and scheduler while preserving recovery sets and rechecking service and alert health. Follow [change control](../change-control.md).
