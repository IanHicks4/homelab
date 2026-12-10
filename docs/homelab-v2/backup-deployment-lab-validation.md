# Backup deployment lab validation

Use this checklist during Phase 1.4 and individual rollout approvals. The repository suites use synthetic fixtures. Lab systemd activation, Docker, network shares and restore exercises require a separately authorized isolated VM.

The operator completed the isolated Local Restic, CIFS, Vaultwarden, Paperless and Immich core exercises. All nine repository suites passed on the validation VM, including genuine Restic and Promtool coverage. Phase 1.4h accepted regular scheduled Local Restic execution and verified the isolated monitoring path to a local webhook. Use this checklist for reproductions and newly approved exercises. [Observed runtime results and remaining gates](backup-runtime-validation.md)

## Prerequisites

- Ubuntu 24.04-compatible Linux VM booted with systemd 255, Linux procfs and an ext4 scratch filesystem. Record local time synchronization and test elapsed UTC schedule windows across both New York DST transitions.
- Bash 4.4 or later, Python 3.10 or later with SQLite support, and the backup-specific tools in the engineering guides. The Ubuntu package prerequisites for the repository suites include `bash`, `python3`, `git`, `util-linux`, `coreutils`, `findutils`, `diffutils`, `tar`, `gzip`, an `awk` provider such as `mawk`, `grep`, `sed`, `jq`, `procps` and `ripgrep` (command `rg`). The Restic suites check required commands before creating fixtures. Missing commands fail the suite. The real Restic binary remains optional for those suites.
- Restic **0.16.4**, a compatible Valkey 9 `valkey-check-rdb`, Promtool matching the intended Prometheus version and ShellCheck. Use already approved lab dependencies. The genuine disposable Restic paths skip if the expected binary is absent.
- Go is optional for the repository-side notification template test. This test uses the standard library and synthetic alert data.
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
promtool check rules compose/monitoring/rules/backup-status-candidates.rules.yml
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

**Passed for the corrective runtime.** The operator verified genuine publication, exact registration and two historical exact-ID restores. Phase 1.4h later verified regular timer dispatch. For a rerun, use the supervised manual local Restic service with disposable inputs, candidate timers disabled and Restic 0.16.4. Check the finalized attempt's exact recovery ID and snapshot ID, the collector's capture timestamp against `snapshot.json`, and representative file contents from an exact-ID restore. Preserve previously unregistered sets for separately approved exact-ID reconciliation. [Local Restic results](backup-runtime-validation.md#local-restic) · [Backup status engineering](backup-status-engineering.md)

### LAB-014 and LAB-015 — Stacked CIFS automounts

The operator reproduced exit 75 on release `bf7611e73749c3866c9ed2f72c6a8f61fc1559eb` with both cold and warm CIFS mounts. Connectivity and directory access succeeded. With util-linux 2.39.3, the original `findmnt` command returned the autofs and CIFS rows at the same target. The autofs prefix check classified both rows as an unavailable destination. The corrected lookup uses `--uniq` and compares the result with the kernel mount ID of the opened directory before trusting the filesystem and source. The child-path lookups in Vaultwarden, Immich and Paperless also deduplicate by target. Nested-mount enumeration keeps all rows. The collector already checks mount identity by open descriptor, and local Restic requires a single unambiguous local identity.

Run `bash tests/backups/test-backup-common.sh` to exercise real `findmnt` against synthetic stacked mountinfo, including a tmpfs cover over the expected CIFS row and a case where the retained row has the wrong mount ID. The test directory is local and `mountpoint` is mocked for these synthetic targets. The same suite tests a real ordinary directory and uses mocks for standalone CIFS, autofs-only, wrong source, lookup ambiguity, stalls and source error classification. Live stacked kernel mounts and remote writes require the approved lab exercise below.

**Closed for the tested runtime behavior.** The operator verified cold and warm access, wrong-source and wrong-filesystem rejection, private-namespace overmount rejection, genuine remote publication, offline rejection and preservation of earlier sets. The operator also verified safe rejection and cleanup when the destination was replaced after staging. A later Vaultwarden exercise covered interruption during an active CIFS transfer. [CIFS results](backup-runtime-validation.md#cifs-and-automount)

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

The operator verified supervised backup, CIFS publication and durable registration, a timed historical restore, preflight outage handling, cooperative cancellation during Docker shutdown and the resulting collector output. The valid outage test stopped Samba on the separate target VM. The earlier attempt on the client VM created a backup and supplied no outage evidence. Later isolated exercises verified interruption during an active CIFS transfer and a regular timer dispatch that registered and completed an automatic retry. [Vaultwarden results](backup-runtime-validation.md#vaultwarden) · [Restore runbook](../../runbooks/restore-vaultwarden.md)

### LAB-016 through LAB-021 — Paperless runtime validation

- **LAB-016, root source mount.** PR #63 corrected rejection of `PL_SOURCE_MOUNT=/`. The regression exercised both source layouts and retained the identity, nesting and path checks. On the reviewed release, the operator verified genuine wrong-device rejection and successful root-source capture, publication and durable registration.
- **LAB-017, PostgreSQL 18 provisioning.** Initialization failed because the lab bind-mount parent directories were root-owned with mode 0700. A targeted ownership correction allowed PostgreSQL to initialize. Review access and traversal for the required container identity during lab provisioning. This finding concerns lab directory ownership.
- **LAB-018, dependency readiness procedure.** The initial operator loop kept polling after a dependency container had exited. The corrected procedure checks container state on each iteration and stops on exit, with a bounded wait for readiness. Review the dependency failure before attempting to continue.

The initial provisioning exercise reached HTTP readiness in 20 seconds and verified genuine Valkey 9.1.2 RDB creation and checker validation. Phase 1.4f subsequently verified two complete sets, historical application recovery, a cold CIFS outage, and cooperative cancellation during application shutdown. LAB-019 tracks the expected browser relay expiration. LAB-020 records the validated test synchronization correction. LAB-021 records the lab checker placement fix and the production managed dependency gate. [Paperless evidence and issue register](backup-runtime-validation.md#paperless)

For an approved rerun, leave the timer disabled. Confirm exact source identity and placement, the separate CIFS destination, and the compatible checker on the restricted launcher `PATH`. Coordinate external writers before the supervised manual invocation. Restore an exact set into the separate project and evaluate pending tasks before permitting workers. Further lab work includes cancellation during broker shutdown, SQL export and dependency polling, forced termination and active CIFS stalls or disconnects. [Restore procedure](../../runbooks/restore-paperless.md)

### LAB-022 — Immich media filesystem provisioning

The initial provisioning procedure used `blkid -L`, which resolves a filesystem label to a device path. `findmnt --verify` rejected the resulting `fstab` source before mount. The operator queried the UUID from the independently verified block device, corrected the entry, and verified filesystem identity, persistent mount configuration and capacity. This resolved an operator procedure defect. For a later approved provisioning exercise, query the verified device explicitly with `blkid -s UUID -o value "$media_device"`. [blkid reference](https://man7.org/linux/man-pages/man8/blkid.8.html)

### LAB-023 — Immich PostgreSQL 14 metadata capture

On release `a6c85d274ab780478b01b46ddd6b812ecdbe395a`, the first supervised Immich v3.2.2 backup in the isolated VM recorded exit 64 and outcome `failed`. Filesystem, CIFS, repository, capacity, container and database connectivity checks passed. No Restic snapshot or recovery record was created, and all application containers remained healthy.

The PostgreSQL 14.19 client received both queries in one `--command` argument and printed the final result only. The former mock printed both results and masked the failure. PR #65 split the arguments and added regression coverage for complete metadata and fail-closed handling. The operator subsequently verified the prior and corrected output against genuine PostgreSQL. The corrected query returned `140019` and all eight extensions, and both backups passed publication and independent metadata readback. **Resolved for the tested runtime behavior.** [PostgreSQL 14 psql](https://www.postgresql.org/docs/14/app-psql.html) · [Immich runtime evidence](backup-runtime-validation.md#immich)

Phase 1.4g also verified an exact historical restore, cold CIFS outage handling and cooperative cancellation during SQL export. The later scheduled outage and retry passed in isolation. Other interruption phases and full-library production recovery remain open. Keep candidate timers inactive for reproductions and select the exact historical point from private evidence. [Restore procedure](../../runbooks/restore-immich.md) · [Remaining acceptance gates](backup-runtime-validation.md#remaining-acceptance-gates)

The owner later completed the production persistence review for the identified capture scope. [Immich production evidence](backup-production-validation.md#readiness-and-provisioning)

## Phase 1.4h monitoring and scheduler validation

The existing lab timer selected a single eligible noon UTC Local Restic backup, registered recovery automatically and skipped duplicate dispatch on later eligibility ticks. The scheduled retention dry run later verified both policies and preservation of all seven snapshots. [Retention evidence](backup-runtime-validation.md#scheduled-restic-retention-dry-run) [Timer evidence](backup-monitoring-runtime-validation.md#scheduled-local-restic-backup) · [Subsequent runtime evidence and open gates](backup-runtime-validation.md)

The operator verified both live exporter collectors, Prometheus scraping and evaluation, and Grafana firing and resolved delivery across MON-01 through MON-08. This is the baseline evidence for the later notification candidate. [Monitoring evidence](backup-monitoring-runtime-validation.md) · [MON-F01](backup-monitoring-runtime-validation.md#mon-f01--resolution-during-telemetry-loss)

## Phase 1.4i.1 notification semantics validation

Phase 1.4i.2 completed a focused subset of this procedure, using the Phase 1.4h evidence for earlier behavior. The owner accepted the MON-F01 residual risk after verifying the candidate wording and delivery in isolation. Use the checklist below for separately approved reproductions and deferred checks. [Completed exercises and limits](backup-monitoring-runtime-validation.md#phase-14i2-focused-notification-validation)

Run only in a separately approved isolated lab exercise. Check the deployed commit, current service and timer states, versions, selectors, rule identities, pending periods, keep-firing settings and notification grouping rather than assuming the Phase 1.4h setup persists. Use the reviewed Node Exporter, Prometheus, Grafana and Promtool versions identified in the prior evidence. Export the baseline lab notification settings for rollback. Verify the local receiver can distinguish the logical routes and record HTTP results. Use synthetic status and disposable recovery artifacts, a control workload that can stay firing, and a known healthy starting pipeline. Wait for steady evaluations before each exercise. Keep the legacy collector, its file and production contact points outside this procedure. [Phase 1.4h versions and lab topology](backup-monitoring-runtime-validation.md#monitoring-pipeline) · [Candidate notification semantics](../alerting.md#candidate-backup-notification-semantics)

Use the exact candidate specification and template for the mitigation run. Configure the backup-scoped policies and enable firing and resolved delivery. Confirm no rule bypasses the policies via direct contact selection. Record the current policy group wait, group interval and repeat interval for interpreting delivery times. Leave rule pending periods, evaluation intervals, the heartbeat threshold and keep-firing settings at the reviewed baseline. Use synchronized UTC observations to capture the fault injection, first raw scrape change, candidate value or empty/error result, Grafana instance state and reason, receipt time, route, fingerprint, grouped entries and rendered text. Keep raw payloads and recovery identities in restricted operator evidence. After each exercise, restore the affected lab component or fixture, verify healthy control telemetry and recheck prior evidence. If a fault leaves state ambiguous, stop and reconcile it before proceeding.

| Exercise | Injection, observations and acceptance |
|---|---|
| **MON-F01 baseline and mitigation** | With stable firing age and interruption controls, stop only the lab exporter. In a separate run, keep the exporter healthy, pause the candidate collector and move its candidate file aside without changing its bytes. Run both faults on baseline delivery and then on candidate delivery. Capture raw series disappearance, same-label workload candidates falling to `0`, the transition reason and order of workload and telemetry notifications. Restore the exporter or exact file and collector. Pass if the correct critical telemetry incident fires and resolves, unchanged workload conditions return, and candidate messages make no workload recovery claim. |
| **Whole-result Grafana No Data** | Use a disposable Grafana rule scoped by its own test name in the lab allowlist. Start with a successful Prometheus query and a usable sample. Remove all fixture input so the unchanged query returns a successful empty result. Capture query success, Grafana No Data state and `DatasourceNoData` receipt. Restore input and remove the temporary rule and matcher after resolution. Pass if critical monitoring delivery is separate from workload wording and datasource-error delivery. |
| **Partial Grafana result disappearance** | Use a disposable Grafana rule with two firing label sets and no dense fallback in its query. Remove only one fixture series while the other continues to fire. Capture both query results, the configured missing evaluations to resolve, Grafana's per-instance reason and messages. Restore the series, then remove the temporary rule and route. Pass if the missing instance resolves with `MissingSeries`, the remaining instance stays firing and no whole-result No Data notification is produced. |
| **Invalid registered evidence** | Register a disposable known-good recovery set for a critical workload on a verified lab destination. Save its original manifest and hash. Make the manifest invalid while retaining the nominated directory and destination, for example by adding an unexpected manifest entry. Capture `destination_state=1`, `recovery_presence_state=3`, unchanged registered capture, the critical presence signal and delivery. Restore the original manifest and verify its exact hash. Pass if presence returns to `1`, the alert resolves and durable evidence is unchanged. |
| **Missing required workload metric** | Serve a controlled copy of the candidate feed with only the enabled control workload's capture timestamp omitted. Keep heartbeat, enablement, status and attempt evidence in the feed. Capture the absent series, numeric age fallback, still-firing independent interruption predicate, per-workload telemetry incident and healthy siblings. Restore the omitted series and hand output back to the collector. Pass if the affected critical coverage incident fires and resolves and the unchanged age failure returns. |
| **Sustained datasource outage and fan-out** | Keep Grafana and the receiver up while making the lab Prometheus datasource unavailable. Hold the fault across relevant configured pending and grouping intervals so later rule instances can join. Record elapsed time, each generating rule and fingerprint, delivery group keys, initial versus update messages and any reminders. Restore Prometheus, verify rule evaluation and check grouped resolutions. Pass if the first critical notification meets the time target, each datasource and incident class has one initial group, and later deliveries are grouped updates or intentional reminders. |
| **Dedicated monitoring routing** | During the prior faults and a stale-heartbeat exercise, record matching routes for exporter, collector, missing critical workload telemetry, datasource Error and No Data. Include a supplemental Restic coverage warning and an ordinary workload control. Exercise a grouped update with both firing and resolved entries so each entry's wording can be checked. Restore the baseline lab policies at the end of the trial. Pass if monitoring and workload routes are distinct, severities are preserved, firing and resolved delivery work, and originating rule names appear in generated incident entries without inherited workload annotations. |
| **Genuine workload recovery** | With telemetry healthy, begin with a known Vaultwarden freshness breach or Immich interruption and keep a sibling incident firing. Run a supervised backup and verify exact automatic registration and the new durable evidence. Capture the first zero predicate evaluation and matching resolved receipt. Retain the new point and prior evidence. Pass if the notification arrives within target, the underlying condition has verified improvement and the sibling remains firing. |
| **MON-01 through MON-08 regression** | Replay MON-01 with controlled age and interruption predicates, MON-02 and MON-03 with the baseline and mitigation faults above, MON-04 by naturally letting the intact readable heartbeat reach 30 minutes with the existing two-minute pending period, and MON-05 with the datasource exercise. Run one genuine supervised Immich backup for MON-06 and one genuine supervised Vaultwarden backup for MON-07 to prove publication and notification correlation. Use a disposable nominated point with a reversible directory move on the same verified destination for MON-08. Verify each prior scoped behavior, unaffected controls, preserved evidence and both notification statuses. Existing historical restores and integrity exercises supply recovery evidence for this review. The notification exercises do not require rerunning those restores. |

Measure from fault injection to first webhook receipt for exporter loss (three minutes), collector-feed loss (four minutes) and sustained datasource failure (five minutes). Measure from the first zero predicate evaluation to matching webhook receipt for genuine workload resolution (three minutes). Require firing and resolved delivery. Preserve the timing and grouping evidence if a target is missed and propose a separate timing change for review. Production selectors, actual external Discord delivery and separate monitoring during host loss remain distinct gates.

## Paperless unattended validation

Use a disposable Paperless 3.2.1 project on the existing validation client, distinct protected fixture state, and a dedicated publication directory on the isolated Samba share. Pin PostgreSQL 18.6 and Valkey 9.1.2 and verify candidate release files through the normal installer. Verify both an ordinary manual invocation and a genuine 10:00 or 22:00 UTC timer dispatch with the production template and its unchanged five-minute calendar. In the lab, the Paperless instance may use a temporary service drop-in to select the isolated release, config and state paths. Preserve the existing state and all genuine timestamps.

| Cases | Evidence to collect |
| --- | --- |
| PL-U01 to PL-U03 | Exact manual publication and registration. Test genuine OCR, admitted and reserved uploads, and an upload spanning producer fencing. Record worker drain and post-capture HTTP and worker readiness. |
| PL-U04 to PL-U08 | Preserve ETA work, reject forced or ambiguous lifecycle, reconcile timed-out s6 transitions, and cancel during producer fencing and SQL or broker stop. Record service availability, attempt outcome and previous recovery ID. |
| PL-U09 to PL-U11 | Arm a target-side Samba restart before stopping the service for the cold outage. Record destination-only status 75 and the real eligible retry, no retry for permission or post-coordination failures, and no duplicate on subsequent ticks. Exercise exhaustion, supersession and reboot persistence in deterministic regressions. |
| PL-U12 | Install the checker-only package in the lab, verify package ownership, test valid and damaged RDBs in the restricted launcher environment, remove and reinstall, then check the frozen Paperless RDB. |
| PL-U13 | Restore the exact unattended recovery ID into a separate stack. Verify stored source bytes, task replay decision, metadata, search, authentication and intake. |

Use finite fixture settings and record timestamps for coordination, the producer fence, worker drain, local quiesced capture, and verified recovery. Keep directories and service settings private. Restore lab settings at the end and record what was retained. [Paperless results](backup-runtime-validation.md#paperless) · [Managed checker](paperless-backup-engineering.md#managed-checker)

## Authorized VM exercise

1. Review exact commit, candidate unit contents and config. Follow the [staging procedure](backup-deployment-engineering.md). Verify trusted runtime and unit files, stable locks, credential access, approved environment and phase-specific restore prerequisites.
2. Stage two releases and exercise atomic promotion and rollback. Confirm that an active job prevents pointer changes, children run from one release, old releases and stable locks survive, and disabled timers receive no work. Verify no legacy lab schedule changes when staging or promoting.
3. Check each candidate service and timer instance with `systemd-analyze verify`. In the isolated VM only, use short synthetic windows or time fixtures to exercise duplicate activation, stop, clock rollback, reboot, timers missed outside the dispatch grace, supersession, disablement and bounded retry. Verify the configured normal and separate recovery deadlines with both a cooperative backup and a killable TERM-ignoring descendant. Confirm TERM reaches the entry point first and recovery can complete within grace. Confirm escalation cannot release locks over live descendants. Verify both scheduled and supervised manual invocations under `KillMode=mixed`. Test the actual final cgroup fence during grace and status finalization. Confirm expiry shows an abandoned attempt when no actual result was persisted, retains previous capture evidence, and does not trigger a retry. Review unresolved service recovery and kernel-blocked process behavior.
4. Run one workload at a time with approved test identities and actual storage. Compare no destination, wrong mount and I/O interruption. Confirm exit 75 schedules only eligible retries and exit 3, other failures, lock contention and failed registration do not schedule them. Verify a valid registration is associated with the exact captured point. Demonstrate that the repository and earlier snapshots remain intact.
5. Restore synthetic data using exact IDs or manifest-verified sets. Check representative login/data or file contents and record data age and elapsed recovery time. Exercise Paperless broker persistence with a genuine Valkey 9 RDB and queue replay controls. Validate Immich original-to-database relations, not just mirror size.
6. Run structural and full Restic data checks and both retention dry runs, recording timing and inventory preservation. Test maintenance missing, never-successful, failed, interrupted and overdue signals. Verify node-exporter textfile parsing, real Prometheus selectors, Grafana No Data/Error routing and actual notification delivery in the approved test channel. Test healthy, missing, stale and resolved output without replacing legacy coverage.
7. Rehearse rollback with a paused timer, backed-out pending retry generation, prior release, unit and config restoration, and preserved status and recovery sets. Record exact SHA, observed services/timers, tool versions and open gates. Plan the authorized production changes by workload, including the Restic permission and credential migration and the unresolved Paperless unattended-writer gate.
