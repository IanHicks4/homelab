# Restore Paperless-ngx

Use the completion-marked procedure for an exact supervised or unattended V2 recovery point in an authorized isolated environment. Production uses V2 completion-marked sets. Retained legacy archives use the date-matched procedure below. A production restore, schedule change or migration requires separate approval. Record the objective, expected data loss, cutover and rollback before changing a live target. [Production evidence](../docs/homelab-v2/backup-production-validation.md#paperless-production-migration) · [Phase 1.4 runtime evidence](../docs/homelab-v2/backup-runtime-validation.md#paperless) · [Change control](../docs/change-control.md)

Paperless archives include confidential documents, OCR, metadata and protected configuration. Keep archives, SQL, broker state, logs, temporary files and restore evidence in authorized private storage. Run isolated exercises with synthetic data, a trusted administrator-only endpoint and no production routes, workers, scanners, mail or other producers.

## Select and independently verify a recovery point

Verify the exact mountpoint, filesystem and source before reading the backup. With the reviewed release in `release`, use `backup_require_mount source "$backup_mount" "$backup_fstype" "$backup_source" 10` from its `scripts/backups/lib/backup-common.sh` to check read and traversal access. Use the configured CIFS share identity, or the approved local filesystem and device. Resolve the selected paths canonically, reject symlinks and nested mounts, and compare the mount ID of the recovery directory and each artifact to the verified mount with `findmnt --kernel --target PATH --uniq --noheadings --raw --output ID,TARGET,FSTYPE,SOURCE`. Abort if identity, access or provenance cannot be verified.

### Completion-marked candidate set

Select the exact recovery ID under the configured recovery root. Use durable status for the currently registered ID or an independently reviewed exact ID for a historical restore. Require exactly `application.tar.gz`, `database.sql.gz`, `broker.tar.gz`, `capture.json`, `SHA256SUMS` and an empty, real `.complete/` directory. Recompute the fixed artifact hashes against the manifest in published order. Keep the input set read-only during recovery. For an unattended validation point, identify the uploads admitted before the fence and compare their original bytes and metadata after import.

Set `expected_manifest_sha256` to the independently recorded SHA-256 of `SHA256SUMS` when available. Use durable status `recovery.manifest_sha256` only when `recovery.id` exactly matches the selected ID. For a historical restore, use independently retained evidence for that exact historical ID. Leave the variable empty and record the evidence gap if no matching digest is available. A manifest check establishes internal artifact consistency. Backup authenticity depends on trusted provenance or independent evidence outside the set.

Use the local staging procedure exercised in Phase 1.4f. Set `recovery_workspace` to an existing trusted, canonical local directory owned by the restore account with mode 0700. Budget space for the five staged files, the extracted application and broker data, the initialized database and any rollback copy. Keep the artifact directory separate from the initially empty extraction target.

```bash
artifact_dir=$(
  set -euo pipefail
  umask 077
  source "$release/scripts/backups/lib/backup-common.sh"
  backup_require_mount source "$backup_mount" "$backup_fstype" "$backup_source" 10
  [[ $recovery_id =~ ^[0-9]{8}T[0-9]{6}Z-[A-Za-z0-9]{10}$ ]]
  point=$recovery_root/$recovery_id
  [[ $(realpath -e -- "$point") == "$point" ]]
  [[ -d $point/.complete && ! -L $point/.complete ]]
  entry=$(find -P "$point/.complete" -mindepth 1 -print -quit)
  [[ -z $entry ]]
  entries=$(find -P "$point" -mindepth 1 -maxdepth 1 -printf x)
  [[ ${#entries} == 6 ]]
  artifacts=(application.tar.gz database.sql.gz broker.tar.gz capture.json)
  backup_verify_manifest "$point" "${artifacts[@]}"
  remote_manifest=$(sha256sum < "$point/SHA256SUMS")
  if [[ -n ${expected_manifest_sha256:-} ]]; then
    [[ $expected_manifest_sha256 =~ ^[a-f0-9]{64}$ ]]
    [[ ${remote_manifest%% *} == "$expected_manifest_sha256" ]]
  fi

  [[ -d $recovery_workspace && -O $recovery_workspace ]]
  [[ $(realpath -e -- "$recovery_workspace") == "$recovery_workspace" ]]
  [[ $(stat -c '%a' -- "$recovery_workspace") == 700 ]]
  staged=$(mktemp -d -- "$recovery_workspace/artifacts-$recovery_id.XXXXXXXX")
  printf 'Local recovery-artifact directory: %s\n' "$staged" >&2
  for file in "${artifacts[@]}" SHA256SUMS; do
    cp -P -- "$point/$file" "$staged/$file"
  done
  backup_verify_manifest "$staged" "${artifacts[@]}"
  local_manifest=$(sha256sum < "$staged/SHA256SUMS")
  [[ $local_manifest == "$remote_manifest" ]]
  printf '%s\n' "$staged"
)
```

Continue only after the staging command exits successfully. The completion marker was checked on the source. Restoration uses only the five verified local files in `artifact_dir` and can continue if CIFS becomes unavailable. Preserve any failed or incomplete copy in its protected directory for reviewed investigation. Use a fresh directory for another staging attempt.

Review the staged `capture.json` privately. Confirm format 1, the quiesced application and broker consistency method, PostgreSQL plain SQL without owner or grants, the intended database and restore role, extensions, and all three image identities. Record the conservative capture start time and the database capture time separately. [Paperless backup engineering](../docs/homelab-v2/paperless-backup-engineering.md)

### Legacy production archives

Select the exact three artifacts from the same capture in the existing production layout. Confirm provenance and match dates. Where multiple captures used one date, confirm all three belong to the same run before using them.

| Artifact | Reported production layout |
|---|---|
| Application | `/mnt/backupshare/paperless/archive/paperless-YYYY-MM-DD.tar.gz` |
| PostgreSQL SQL | `/mnt/backupshare/paperless/postgres/paperless-postgres-YYYY-MM-DD.sql.gz` |
| Valkey | `/mnt/backupshare/paperless/redis/paperless-redis-YYYY-MM-DD.tar.gz` |

Verify gzip integrity for all three, list both tar archives, and compare any independently recorded hashes. Record the three exact paths and digests. Legacy archives have no candidate completion marker or manifest. Leave capture time unknown when there is only filename or modification-time evidence. Recover a compatible deployment definition, files and credentials from protected records. Continue with the recovery steps below under the approved production procedure when restoring production.

## Prepare the isolated target and recover dependencies

### 1. Safely extract and configure the recovered stack

Create a fresh, empty, canonical local extraction target in the protected workspace, separate from the staged archives. Set `target` to that directory. For a candidate restore, set `application_archive`, `broker_archive` and `database_archive` to `"$artifact_dir/application.tar.gz"`, `"$artifact_dir/broker.tar.gz"` and `"$artifact_dir/database.sql.gz"` respectively. For a legacy restore, use the three verified legacy artifact paths. Allow space for the recovery artifacts, restored data and any rollback copy.

Use a private listing of the tar members and archived numeric owners and modes before extraction. The application archive should contain only the expected `compose.yaml`, `.env`, `data/`, `media/`, `export/` and `consume/` trees. The broker archive supplies the separate `valkey/` tree. Reject absolute paths, traversal, overlapping or duplicate members, links, special files and unexpected paths. Keep raw PostgreSQL files out of the target. A legacy archive with a different layout needs separate inspection and explicit path mapping before extraction.

```bash
(
  set -euo pipefail
  umask 077
  [[ -d $target && ! -L $target && $(realpath -e -- "$target") == "$target" ]]
  entry=$(find -P "$target" -mindepth 1 -print -quit)
  [[ -z $entry ]]
  for archive in "$application_archive" "$broker_archive"; do
    tar --extract --gzip --numeric-owner --same-owner --same-permissions \
      --keep-old-files --file "$archive" --directory "$target"
  done
  [[ ! -e $target/postgres && ! -L $target/postgres ]]
)
```

Run extraction under an authorized account that can apply archived numeric IDs. Compare restored modes and ownership against the listing. Keep the recovered `.env` protected and review the matching settings for the isolated instance without sourcing it or printing values. Create a fresh empty PostgreSQL bind directory. Verify the exact image's database bind target and the container identity's required ownership and parent-directory traversal before initialization. Apply any adjustments only to the required paths. Preserve the service-specific ownership of Paperless, PostgreSQL and Valkey.

Verify each candidate image against the captured image ID and repository digest. Use the verified cached image or retrieve the exact approved digest. For legacy data, establish compatibility and a pinned image from protected deployment history. Review the archived Compose file as reference and prepare a separate definition for the isolated stack. Use a unique project and distinct container names, network, bind paths, volumes and administrator-only route. Prevent the restored app and broker from communicating with production instances. Disable external producers and suppress automatic workers or scheduled tasks until the replay decision. Pause or hold restored files in `consume/` for explicit review before starting consumers. Keep the input archives intact.

Use the reviewed service names and the explicit project and paths for every command. Keep the approved environment file private. Verify the effective network and bind settings privately before startup, including that every data bind belongs to the restore target. [Docker Compose start options](https://docs.docker.com/reference/cli/docker/compose/up/)

```bash
restore=(docker compose --project-directory "$target" --env-file "$approved_env"
  -f "$restore_compose" -p "$restore_project")
"${restore[@]}" config --quiet
```

### 2. Initialize and import PostgreSQL before starting Paperless

Start only `db` with the empty bind directory and verified image. In an isolated override, disable automatic restarts so an exited dependency stays visible. Use bounded readiness with an exit check. The sample assumes the pinned PostgreSQL image uses TCP on local loopback once initialization is complete.

```bash
(
  set -euo pipefail
  "${restore[@]}" up -d --no-deps --pull never --no-build db
  db_id=$("${restore[@]}" ps --all --quiet db)
  [[ -n $db_id ]]
  deadline=$((SECONDS + 60))
  while (( SECONDS < deadline )); do
    [[ $(timeout 5s docker inspect --format '{{.State.Status}}' "$db_id") == running ]] || exit 1
    if timeout 5s "${restore[@]}" exec -T db sh -c \
      'pg_isready -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'; then
      exit 0
    fi
    sleep 2
  done
  exit 1
)
```

Stop on exit or timeout and investigate the dependency before continuing. Confirm the correct database and restore role from the protected configuration and capture metadata, with compatible extensions and required privileges available for import. The sample assumes `POSTGRES_USER` and `POSTGRES_DB` inside the database container match those values. Verify that the target database is clean, then import the verified SQL with the application stopped. Keep error output private. [PostgreSQL 18 psql](https://www.postgresql.org/docs/18/app-psql.html)

```bash
(
  set -o pipefail
  gzip -dc -- "$database_archive" | "${restore[@]}" exec -T db sh -c \
    'psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
)
```

On import error, stop and investigate. Use a fresh empty target for a repeat import. Verify the expected historical document count and representative metadata before launching Paperless.

### 3. Validate broker state and decide task replay

Run the reviewed managed `valkey-check-rdb` on the extracted `valkey/dump.rdb` before starting any broker that can load it. Confirm the pinned broker's RDB-only settings and mounted persistence path. For legacy archives with AOF or a different persistence layout, stop and review a compatible recovery procedure before startup. Preserve the archive and work only on the restored copy.

Start only the isolated `broker` with `"${restore[@]}" up -d --no-deps --pull never --no-build broker`. Use bounded readiness with exit detection as for PostgreSQL, and verify `PING` returns `PONG`. With workers and producers still disconnected, inspect the configured Valkey databases and applicable Celery/Kombu queue and unacknowledged structures. Use a complete cursor scan and review the types and counts of relevant keys in private. For the reviewed Kombu layout, check all four priority queues, the unacknowledged delivery hash and index, and the configured database and prefix. Check for delayed or scheduled work and reconcile it against the restored SQL and staged consume files. Ordinary cache, session or task-result keys can coexist with pending work. [Valkey SCAN](https://valkey.io/commands/scan/)

Record an explicit decision before starting the application or workers. If the selected point has no pending work and the consume directory is controlled, document that no replay is required. When work exists or its safety is uncertain, keep consumers stopped until the operator has reconciled each item and approved any replay, requeue or exclusion. Preserve the original RDB and pending input evidence. Avoid broad key deletion. Make this decision independently for each recovery point.

## Start, verify and record recovery

1. Start the isolated `paperless-ngx` service only after SQL import, broker verification and the replay decision. Use `"${restore[@]}" up -d --no-deps --pull never --no-build paperless-ngx` with the reviewed restore project. Recheck the actual container images, bind paths and networks before using the endpoint.
2. Verify HTTP readiness, authentication, representative historical document access and exact checksums, metadata, OCR and search. Check that expected later documents and tags are absent when restoring an older point. Introduce one synthetic intake file in the isolated stack. Confirm single ingestion, content extraction and an exact comparison of the stored original bytes. Verify the original stack and its data stayed separate.
3. Keep a private record of the exact recovery ID or legacy artifact paths and hashes, captured time, image identities, replay decision and functional results. In a continuous exercise, record scenario start, readiness and verified recovery separately to measure RTO, and record recovery-point age at scenario onset. Mark RTO unmeasured when the exercise is split across sessions without continuous timing. [Recovery objectives](../docs/homelab-v2/recovery-objectives.md)

For V2, register the reviewed restore result with the approved status writer. Use the observed UTC time with seconds and `success` or `failed`. Use Python `-B` so the installed script imports its adjacent module without writing bytecode. The service-level assessment leaves the latest registered backup unchanged. Keep the exact restored ID in private evidence. [Status writer interface](../docs/homelab-v2/backup-status-engineering.md#version-1-local-status-and-writer-interface)

```bash
/usr/bin/python3 -B "$release/scripts/monitoring/backup-status.py" \
  --config "$status_config" --state-dir "$status_dir" \
  restore paperless --result "$restore_result" --observed-at "$restore_observed_at"
```

## Production cutover and rollback

For an approved recovery of the existing production deployment, pause V2 dispatch, let any active attempt and finalization settle, and coordinate all writers. Verify the legacy cron entry stays paused during recovery. Verify the protected environment, compatible images, restored data, dependencies and endpoint routing first. Stop the affected production stack and preserve the original `/srv/docker/paperless` tree and configuration under a unique rollback name before any approved switch to the restored target. Keep the prior Compose definition, service identities and internal Caddy route available. Preserve all backups and rollback copies. Avoid commands that remove volumes or merge restored files into the old data tree.

Validate the new production stack before resuming producers or its existing backup schedule. If validation fails, stop and fence the restored stack, preserve any new writes and obtain an operator decision before reverting. Restore the preserved target, image, configuration, routing and approved backup schedule, then recheck service health and verify that exactly one backup procedure is active. Retain the legacy procedure until retirement is explicitly approved.

For an isolated rollback or exercise closeout, stop only the isolated project, remove temporary access under the lab approval, and retain the protected artifacts and evidence according to the approved retention policy.
