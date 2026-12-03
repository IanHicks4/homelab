# Backup deployment lab validation

Use this checklist during Phase 1.4 and individual rollout approvals. The repository suites use synthetic fixtures. Lab systemd activation, Docker, network shares and restore exercises require a separately authorized isolated VM.

## Prerequisites

- Ubuntu 24.04-compatible Linux VM booted with systemd 255, Linux procfs and an ext4 scratch filesystem. Record local time synchronization and test elapsed UTC schedule windows across both New York DST transitions.
- Bash 4.4 or later, Python 3.10 or later with SQLite support, Git, util-linux, GNU coreutils, findutils, tar, gzip, awk, cmp, jq, procps and the backup-specific tools in the engineering guides.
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

The monitoring runner checks generated exposition and runs rule fixtures when Promtool exists. Use fresh ordinary-user temp directories with visible Unix ownership. The deployment suite stages synthetic Git commits in disposable directories, uses the real writer against synthetic ext4 recovery records, and sends actual process signals. It models schedule state and clock boundaries with fixed clocks. The existing suites simulate mounts and Docker and exercise real local operations. The genuine Restic branches use only disposable repositories and demonstrate history, checks, retention dry-run and exact-ID reads/restores. No repository fixture demonstrates real production CIFS, Docker, application recovery or systemd lifecycle.

## Authorized VM exercise

1. Review exact commit, candidate unit contents and config. Follow the [staging procedure](backup-deployment-engineering.md). Verify trusted runtime and unit files, stable locks, credential access, approved environment and phase-specific restore prerequisites.
2. Stage two releases and exercise atomic promotion and rollback. Confirm that an active job prevents pointer changes, children run from one release, old releases and stable locks survive, and disabled timers receive no work. Verify no legacy lab schedule changes when staging or promoting.
3. Check each candidate service and timer instance with `systemd-analyze verify`. In the isolated VM only, use short synthetic windows or time fixtures to exercise duplicate activation, stop, clock rollback, reboot, timers missed outside the dispatch grace, supersession, disablement and bounded retry. Verify the configured normal and separate recovery deadlines with both a cooperative backup and a killable TERM-ignoring descendant. Confirm TERM reaches the entry point first and recovery can complete within grace. Confirm escalation cannot release locks over live descendants. Verify both scheduled and supervised manual invocations under `KillMode=mixed`. Test the actual final cgroup fence during grace and status finalization. Confirm expiry shows an abandoned attempt when no actual result was persisted, retains previous capture evidence, and does not trigger a retry. Review unresolved service recovery and kernel-blocked process behavior.
4. Run one workload at a time with approved test identities and actual storage. Compare no destination, wrong mount and I/O interruption. Confirm exit 75 schedules only eligible retries and exit 3, other failures, lock contention and failed registration do not schedule them. Verify a valid registration is associated with the exact captured point. Demonstrate that the repository and earlier snapshots remain intact.
5. Restore synthetic data using exact IDs or manifest-verified sets. Check representative login/data or file contents and record data age and elapsed recovery time. Exercise Paperless broker persistence with a genuine Valkey 9 RDB and queue replay controls. Validate Immich original-to-database relations, not just mirror size.
6. Run structural and full Restic data checks and both retention dry runs, recording timing and inventory preservation. Test maintenance missing, never-successful, failed, interrupted and overdue signals. Verify node-exporter textfile parsing, real Prometheus selectors, Grafana No Data/Error routing and actual notification delivery in the approved test channel. Test healthy, missing, stale and resolved output without replacing legacy coverage.
7. Rehearse rollback with a paused timer, backed-out pending retry generation, prior release, unit and config restoration, and preserved status and recovery sets. Record exact SHA, observed services/timers, tool versions and open gates. Plan the authorized production changes by workload, including the Restic permission and credential migration and the unresolved Paperless unattended-writer gate.
