# Restore Immich

Use the V2 procedure for an approved isolated recovery. The historical isolated restore used Immich v3.2.2, PostgreSQL 14.19 and Restic 0.16.4.

The owner [upgraded production to v4.0.1](../docs/homelab-v2/backup-production-validation.md#immich-v401-upgrade) after verifying a v3.4.2 V2 recovery record. Scheduled backup success and restoration under v4.0.1 remain unverified. Select images and restore instructions for the captured versions. Do not assume that starting older images against an upgraded database is safe.

Full independent production restoration and representative RTO remain deferred. Verify that the required images and credentials can be retrieved independently. Production recovery or rollback requires separate owner approval. [Production evidence](../docs/homelab-v2/backup-production-validation.md#immich-production-migration) · [Scheduler rollback](../docs/homelab-v2/backup-deployment-engineering.md#immich-production-rollback)

Keep the original instance, backup histories and repository intact. Use synthetic data for exercises and keep media, credentials, SQL, captured environment files, logs and the operational recovery inventory in protected local storage. [Phase 1.4g runtime evidence](../docs/homelab-v2/backup-runtime-validation.md#immich) · [Change control](../docs/change-control.md)

## Versioned Restic recovery

A completed recovery record names a snapshot in the dedicated encrypted repository. The snapshot contains the captured media and a separate set of database and configuration artifacts. The backup uses `online_database_first`. The database and media are read at different times, so verify that referenced media exists before starting the restored application.

### 1. Select the exact recovery point and verify its record

Choose the exact recovery directory ID from protected recovery evidence. Obtain the independently retained SHA-256 of that directory's `SHA256SUMS`. Durable status can supply `recovery.manifest_sha256` when its `recovery.id` exactly matches the selected point. Use separately retained evidence for a historical point. If the independent value is missing or differs, stop and investigate the selected point's provenance. The manifest checks internal consistency. An independent match ties it to trusted prior evidence.

Use a reviewed release, Bash, GNU filesystem tools, `jq`, Docker Compose and Restic 0.16.4. Obtain the expected CIFS mount and share source, a protected password file recoverable independently, and the configured full repository ID. Before accessing repository contents, verify the expected mount and that the repository, record and its files resolve canonically on that same mount. Reject symlinks, nested mounts and a local fallback directory. Stop on failed mount, record, credential or repository identification. Use the normal approved Restic repository lock handling and coordinate with backup and maintenance jobs.

Set the variables in the example from protected configuration and evidence. `record_root` and `repository` are separate paths below `backup_mount`. Use a canonical mode-0700 local `restore_parent` outside live application storage, with room for extracted files, the isolated instance and a rollback copy.

```bash
record_dir=$(
  set -euo pipefail
  umask 077
  source "$release/scripts/backups/lib/backup-common.sh"
  backup_require_mount source "$backup_mount" cifs "$backup_source" 10
  [[ $recovery_id =~ ^[0-9]{8}T[0-9]{6}Z-[A-Za-z0-9]{10}$ ]]
  point=$record_root/$recovery_id
  [[ $repository == "$backup_mount/"* && $point == "$backup_mount/"* ]]
  for path in "$repository" "$point" "$point/.complete" "$point/recovery-point.txt" "$point/SHA256SUMS"; do
    [[ $(realpath -e -- "$path") == "$path" ]]
    [[ $(findmnt --kernel --target "$path" --uniq --noheadings --raw --output TARGET) == "$backup_mount" ]]
  done
  targets=$(backup_mount_targets 10)
  while IFS= read -r target; do
    [[ $target != "$repository/"* && $target != "$point/"* ]]
  done <<< "$targets"
  [[ -d $point/.complete && ! -L $point/.complete ]]
  entry=$(find -P "$point/.complete" -mindepth 1 -print -quit)
  entries=$(find -P "$point" -mindepth 1 -maxdepth 1 -printf x)
  [[ -z $entry && ${#entries} == 3 ]]
  backup_verify_manifest "$point" recovery-point.txt
  digest=$(sha256sum < "$point/SHA256SUMS")
  [[ $expected_manifest_sha256 =~ ^[a-f0-9]{64}$ && ${digest%% *} == "$expected_manifest_sha256" ]]
  local_record=$(mktemp -d -- "$restore_parent/immich-record.XXXXXXXX")
  cp -P -- "$point/recovery-point.txt" "$point/SHA256SUMS" "$local_record/"
  backup_verify_manifest "$local_record" recovery-point.txt
  copied_digest=$(sha256sum < "$local_record/SHA256SUMS")
  [[ $copied_digest == "$digest" ]]
  printf '%s\n' "$local_record"
)
```

Continue only after verification succeeds. Read the staged `recovery-point.txt` as data. Confirm `format=1`, `scope=verified_upload_root_database_and_configuration`, `consistency=online_database_first` and `validation=exact_snapshot_media_structure_and_capture_readback`. Match `repository_id` to the independently configured one. Set `snapshot_id` and `run_id` from the staged record and keep them and the database capture time private. Stop on ambiguity or disagreement. Select explicitly by the full ID regardless of the latest registered backup. [Status evidence and exact-ID registration](../docs/homelab-v2/backup-status-engineering.md#what-recovery-evidence-means)

### 2. Authenticate and extract the exact snapshot

Use Restic 0.16.4 and the reviewed protected credential file. Resolve the media and capture paths from the approved deployment record and the exact snapshot metadata. They must be the captured absolute upload root and the capture directory under the job's `capture-work/capture` staging path. Compare the snapshot ID, host, paths and run tag before extracting. Restic preserves those paths beneath the target.

```bash
(
  set -euo pipefail
  umask 077
  source "$release/scripts/backups/lib/backup-common.sh"
  backup_require_mount source "$backup_mount" cifs "$backup_source" 10
  [[ $(realpath -e -- "$repository") == "$repository" ]]
  [[ $(findmnt --kernel --target "$repository" --uniq --noheadings --raw --output TARGET) == "$backup_mount" ]]
  [[ $snapshot_id =~ ^[a-f0-9]{64}$ && $expected_repository_id =~ ^[a-f0-9]{64}$ ]]
  [[ $upload_path == /* && $capture_path == /* ]]
  grep -Fxq -- "repository_id=$expected_repository_id" "$record_dir/recovery-point.txt"
  grep -Fxq -- "snapshot_id=$snapshot_id" "$record_dir/recovery-point.txt"
  grep -Fxq -- "run_id=$run_id" "$record_dir/recovery-point.txt"
  restic_cmd=(env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
    restic --repo "$repository" --password-file "$password_file" --no-cache)
  repo_id=$("${restic_cmd[@]}" cat config | jq -er 'select(.version == 2) | .id')
  [[ $repo_id == "$expected_repository_id" ]]
  "${restic_cmd[@]}" --json snapshots "$snapshot_id" |
    jq -e --arg id "$snapshot_id" --arg upload "$upload_path" --arg capture "$capture_path" \
      --arg run "run-$run_id" 'length == 1 and .[0].id == $id and .[0].hostname == "immich"
        and (.[0].paths | sort) == ([$upload, $capture] | sort)
        and (.[0].tags | (index("immich") != null and index($run) != null))' >/dev/null
  work=$(mktemp -d -- "$restore_parent/immich-restore.XXXXXXXX")
  mkdir -m 0700 -- "$work/extracted"
  printf 'Protected restore workspace: %s\n' "$work"
  "${restic_cmd[@]}" restore "$snapshot_id" --verify --target "$work/extracted" \
    > "$work/restic-restore.log" 2>&1
)
```

Use the reported workspace only after the command succeeds. A failed extraction stays protected for investigation. If retry is approved after resolving the cause, use a fresh target. [Restic 0.16.4 restore](https://restic.readthedocs.io/en/v0.16.4/050_restore.html) · [Restic 0.16.4 `--verify` implementation](https://github.com/restic/restic/blob/v0.16.4/cmd/restic/cmd_restore.go#L78-L89)

Set `capture` to the extracted snapshot's capture directory and `media` to the extracted upload root, using the paths verified above. Check canonical containment under the extraction root. Then run the artifact checks in the capture's published manifest order.

```bash
(
  set -euo pipefail
  source "$release/scripts/backups/lib/backup-common.sh"
  backup_verify_manifest "$capture" database.sql.gz compose.yaml config.yml environment.env capture.json
  gzip -t -- "$capture/database.sql.gz"
  for dir in upload library profile thumbs encoded-video backups; do
    [[ -d $media/$dir && ! -L $media/$dir ]]
    [[ -f $media/$dir/.immich && ! -L $media/$dir/.immich ]]
  done
)
```

Compare representative original files to independently recorded SHA-256 values for the selected point. Verify expected historical absences as well as presence. Review `capture.json` for the matching run ID and database capture time, recorded database and restore role, numeric server version, extension inventory and all four image records. The SQL format is `pg_dump_plain_sql_gzip_no_owner_no_acl`. Stop for an unsupported format, broken marker or hash check, inconsistent metadata or unresolved missing file.

### 3. Create a separate instance and import PostgreSQL

Make protected working copies of the captured Compose file, `environment.env` and `config.yml`. Use the verified extraction as evidence. Map media from the working copy into `/usr/src/app/upload` for the reviewed stack and keep the captured internal configuration mount. Preserve permissions and numeric ownership where relevant. Compare each application and dependency image reference, image ID and repository digest to the reviewed retained image. Resolve unavailable images, incompatible versions or missing independent image evidence before proceeding.

Give the restore a distinct Compose project, network, containers, bind mounts, volumes and protected administrative endpoint. Verify the rendered mounts and network membership privately. Isolate outbound integrations, clients and workers from production. The offline lab disabled machine learning and reverse geocoding. Keep the original application and storage separate throughout the exercise.

Prepare a fresh PostgreSQL bind directory with the required owner and parent traversal access. Use the matching captured image and the protected environment to create the recorded role and database, with the intended database owner and required grants. The single-database dump omits owners and privileges. Verify required extension binaries and compatibility before import. Start only the reviewed `database` service with pulls and builds disabled. Wait for PostgreSQL readiness using bounded probes and stop if the container exits. Ensure the app has never run against this database.

For Immich v3.2.2 the tagged upstream CLI guide changes the empty search path in the SQL stream. Confirm the expected search-path statement in the trusted dump header before applying the example. It changes only the first matching line and preserves the original verified gzip file. Use the captured `restore_role` and `restore_db`. This example assumes the initialized container's `POSTGRES_USER` and `POSTGRES_DB` match those values. `--file=-` makes the piped stream a file input for PostgreSQL 14's `--single-transaction` handling. [Immich v3.2.2 CLI guidance](https://github.com/immich-app/immich/blob/v3.2.2/docs/docs/administration/backup-and-restore.md#L113-L177) · [PostgreSQL 14 psql](https://www.postgresql.org/docs/14/app-psql.html)

```bash
restore=(docker compose --project-directory "$restore_project_dir" --env-file "$restore_env"
  -f "$restore_compose" -p "$restore_project")
"${restore[@]}" config --quiet
```

```bash
(
  set -euo pipefail
  gzip -dc -- "$capture/database.sql.gz" |
    sed "0,/^SELECT pg_catalog\\.set_config('search_path', '', false);$/s//SELECT pg_catalog.set_config('search_path', 'public, pg_catalog', true);/" |
    "${restore[@]}" exec -T database sh -ec '
      test "${POSTGRES_USER-}" = "$1" && test "${POSTGRES_DB-}" = "$2" || exit 1
      export PGPASSWORD="${POSTGRES_PASSWORD-}"
      unset PGSERVICE PGSERVICEFILE PGHOSTADDR PGOPTIONS
      exec psql -X --host=/var/run/postgresql --port=5432 --no-password \
        --username="$1" --dbname="$2" --single-transaction --set=ON_ERROR_STOP=on --file=-
    ' immich-restore "$restore_role" "$restore_db"
)
```

Keep import output private. An import error, unavailable extension, unexpected search-path form or version mismatch needs diagnosis before another attempt. Preserve the failed target and use a new empty database for a reviewed retry. Check the actual server's numeric version and extension versions against `capture.json` before startup. Use separate `psql --command` arguments for the version and extension queries on PostgreSQL 14.

### 4. Verify database-to-media mappings and application recovery

- Before app startup, follow the schema of the restored Immich version to obtain a read-only inventory of the original and derived media references. Resolve each relevant reference as the app would within the reviewed internal media mount. Verify file presence and sizes, compare originals with the independent hash inventory where available, and verify expected historical album, favorite and ownership metadata. Use a representative sample only where the exercise is scoped to that sample. Missing referenced originals or cross-point inconsistencies require investigation before startup.
- Start the verified dependencies and isolated app with the reviewed images and pulls disabled. Check the actual binds and network. Confirm HTTP readiness and authenticate with the recovered synthetic account in a separate client profile. Verify historical originals, thumbnails, rendering, video playback, downloads and SHA-256, and album and favorite state. Upload a synthetic file to the restored instance and verify processing, rendering and original bytes. Check that the original service, assets and writes remained separate.
- Privately record the exact recovery ID and full snapshot ID, capture time, manifest and image checks, functional results and exceptions. For a timed exercise record scenario start, readiness and verified recovery separately, and record the age of the selected point. The Phase 1.4g checkpoint-to-readiness observation does not establish full recovery time. [Recovery objectives](../docs/homelab-v2/recovery-objectives.md)

Register a successful restore assessment only after operator acceptance. Use the actual observed time in UTC with seconds. This writes service-level restore evidence and preserves the latest registered backup. Keep the exact tested point in the separate protected exercise record. [Status writer interface](../docs/homelab-v2/backup-status-engineering.md#version-1-local-status-and-writer-interface)

```bash
/usr/bin/python3 -B "$release/scripts/monitoring/backup-status.py" \
  --config "$status_config" --state-dir "$status_dir" \
  restore immich --result success --observed-at "$restore_observed_at"
```

## Legacy dump and media mirror

The legacy procedure uses a dated PostgreSQL `pg_dumpall` archive, a separately synchronized media mirror and available Compose or configuration copies. It has a different database and media restore contract from V2. Treat this procedure as conditional on an independently verified compatible recovery set. The owner deleted the legacy `thumbnails` and `library` backup copies. For a full restore, use a verified V2 recovery point or establish coverage from another verified source before starting. [Cleanup evidence](../docs/homelab-v2/backup-production-validation.md#legacy-immich-media-cleanup) · [Legacy backup script](../scripts/backup-immich.sh) · [Immich backup engineering](../docs/homelab-v2/immich-backup-engineering.md)

1. Verify the approved source mount and select the exact dated dump. Check gzip integrity and any independently retained digest. Verify which media and configuration trees actually exist and their provenance. The documented legacy script mirrors the library directory. Review coverage of uploads, other media and deletions before relying on that mirror. If the database references missing data, investigate another compatible point or obtain an approved partial-recovery decision.
2. Recover the historical image and protected configuration into a separate project. Stage verified media and preserve the internal paths it expects. Initialize a fresh isolated PostgreSQL cluster with compatible extensions. Review the cluster dump's role, ownership, database creation and reconnect statements against the matching PostgreSQL and Immich guidance. A cluster dump needs a reviewed cluster-level import with a suitable administrative role and `ON_ERROR_STOP`. The V2 single-database search-path and transaction example does not apply to a cluster dump with database creation or reconnects.
3. Import before starting the app, retain any failures for investigation, and verify the database-to-media mapping, accounts and application behavior using the checks above. Record exact legacy paths and hashes and any coverage exceptions privately.

For an isolated exercise, stop only the restore project at closeout and retire its temporary access under the lab approval. Keep the original service and backup histories unchanged. For separately approved production work, preserve the prior data, images, configuration, schedules and routing before switching. If validation fails, fence replacement writes, preserve any new data and restore the approved prior configuration only after reviewing divergence with the operator.
