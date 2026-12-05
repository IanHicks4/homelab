# Restore Vaultwarden

Use this runbook for an isolated restore exercise or an individually approved production recovery. The procedure assumes Vaultwarden's default SQLite database and a writable host bind at `/data`. Confirm the database backend and storage layout before starting. Use an isolated VM or network with administrator-only access, a trusted HTTPS endpoint, and no production ingress, clients, SMTP or integrations for a restore exercise. Leave the original service running and its data untouched. [Vaultwarden backup engineering](../docs/homelab-v2/vaultwarden-backup-engineering.md) · [Change control](../docs/change-control.md)

For production recovery, obtain approval for the stopping point, expected data loss, cutover and rollback. Inventory the original target, exact container image, environment, reverse-proxy routing and backup jobs. Plan to keep the original target and its configuration intact until the replacement has been verified and accepted.

## Select and verify the recovery point

1. Record the exact candidate recovery ID and capture time in the private recovery log before extracting anything. Select it from the reviewed recovery history. Use the exact ID from durable status when restoring the registered point. For an older point, read its own `capture.txt`. Use `captured_at_utc` to determine its age at scenario onset.
2. Verify the host's approved backup mountpoint, filesystem type and source. For CIFS, use the configured share source and the reviewed installed helper. The `source` role checks read and traversal access without requiring write access to the backup share. Use the configured filesystem and device for a local backup. Confirm the recovery root and selected path are canonical and the artifacts are on that same mount ID, with no symlink or nested mount redirects. Abort if identity, provenance or access is uncertain.

   ```bash
   source "$release/scripts/backups/lib/backup-common.sh"
   backup_require_mount source "$backup_mount" "$backup_fstype" "$backup_source" 10
   findmnt --kernel --target "$backup_mount" --uniq --noheadings --raw --output ID,TARGET,FSTYPE,SOURCE
   ```

   Set `release` to the reviewed absolute release directory. Use the exact reviewed values for the backup mount and check the same `findmnt` columns on each selected path. Keep these details private.

3. Verify the selected format.

   - **Completion-marked set.** The canonical directory directly under `recovery_root` is named by the exact recovery ID and contains only `vaultwarden.tar.gz`, `capture.txt`, `SHA256SUMS` and an empty `.complete/` directory. Require regular, readable, non-symlink files and a non-symlink marker. Use the shared helper to recompute the fixed artifacts against the manifest in published order. Review the capture time and image metadata without sourcing it.

     ```bash
     (
       set -euo pipefail
       [[ $recovery_id =~ ^[0-9]{8}T[0-9]{6}Z-[A-Za-z0-9]{10}$ ]]
       point=$recovery_root/$recovery_id
       [[ $(realpath -e -- "$point") == "$point" ]]
       [[ -d $point/.complete && ! -L $point/.complete ]]
       marker_entry=$(find -P "$point/.complete" -mindepth 1 -print -quit)
       [[ -z $marker_entry ]]
       backup_verify_manifest "$point" vaultwarden.tar.gz capture.txt
       grep -Fxq -- 'format=1' "$point/capture.txt"
       grep -Fxq -- 'database_layout=sqlite_with_matching_wal_if_present' "$point/capture.txt"
     )
     ```

   - **Legacy archive.** Record the exact file and known capture date. Dated archives can appear as `vaultwarden-YYYY-MM-DD.tar.gz` under `archive/`, or as `vaultwarden-backup-YYYY-MM-DD.tar.gz`. Check the available provenance and any independently recorded checksum. Record the selected archive's SHA-256 even if no older digest exists. Legacy archives have no new-format completion evidence. A synchronized `data/` directory is a separate last-resort source whose consistency and age must be assessed before use. Keep an uncertain capture time unknown.

## Extract and verify the data

Use an approved local filesystem for the restore. Set `restore_parent` to a trusted private directory and `archive` to the verified archive. Keep the old target, all historical backups and the input archive intact. Use a new work directory and a clean target inside it.

```bash
umask 077
work=$(mktemp -d -- "$restore_parent/vaultwarden-restore.XXXXXXXX")
target=$work/target
mkdir -m 0700 -- "$target"
tar --list --gzip --verbose --numeric-owner --quoting-style=escape --file "$archive"
```

Review the member listing privately. Reject absolute paths, path traversal, links, special files, duplicates and unexpected entries. The completion-marked archive contains `data/`, `compose.yaml` and `.env` at its root. Some legacy archives contain the contents of `data/` at the archive root. For that layout, create a clean `$target/data` and extract there. If a legacy archive has an outer directory, unpack it into an empty review directory under the private workspace and identify the one trusted data directory before placing it under the clean target. Never merge two archive layouts or recovery points.

Set `extract_to` to the chosen clean directory. Run extraction from the authorized recovery account with permission to restore archived numeric IDs. Compare resulting owners and modes against the member listing, including the data root, the database and WAL, the signing keys and any archived environment file. If service UID/GID mappings differ, document and adjust only the affected paths. Avoid recursive ownership or mode changes.

```bash
(
  set -euo pipefail
  [[ -d $extract_to && ! -L $extract_to ]]
  [[ $(realpath -e -- "$extract_to") == "$extract_to" && $extract_to == "$work/"* ]]
  entry=$(find -P "$extract_to" -mindepth 1 -print -quit)
  [[ -z $entry ]]
  tar --extract --gzip --numeric-owner --same-owner --same-permissions \
    --keep-old-files --file "$archive" --directory "$extract_to"
)
```

- Recover `db.sqlite3` and any matching `db.sqlite3-wal` from the same point. Never overlay an existing data directory or bring along a WAL or SHM from another database. For legacy archives, quarantine an archived `db.sqlite3-shm` outside the runtime data directory. SQLite recreates it. Resolve unexpected rollback journals or an uncertain database/WAL pairing before proceeding. [SQLite WAL guidance](https://sqlite.org/wal.html#the_wal_file)
- Retain archived attachments, Sends, signing keys such as `rsa_key.pem`, and `config.json` when present. Recover missing environment settings or signing material only from independently reachable protected backups. The legacy data-only archive needs a separately recovered environment and reviewed Compose definition. Verify the environment is mode 0400 or 0600. Review effective settings because `config.json` can override environment values. Never source the archived environment as shell code.
- Check SQLite integrity on a writable disposable copy of the restored database and its matching WAL before starting Vaultwarden. Opening the copy can checkpoint it. Keep the verified extraction and the input archive separate.

```bash
/usr/bin/python3 -B - "$target/data" "$work" <<'PY'
from contextlib import closing
from pathlib import Path
from shutil import copyfile
from sqlite3 import connect
from tempfile import TemporaryDirectory
import sys

data, work = map(Path, sys.argv[1:])

with TemporaryDirectory(dir=work) as directory:
    check_dir = Path(directory)
    database = check_dir / "db.sqlite3"
    copyfile(data / database.name, database)
    wal = data / "db.sqlite3-wal"
    if wal.is_file():
        copyfile(wal, check_dir / wal.name)
    with closing(connect(database.as_uri() + "?mode=rw", uri=True)) as db:
        tables = {row[0] for row in db.execute(
            "SELECT name FROM sqlite_schema WHERE type='table' AND name IN ('users','ciphers')"
        )}
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or tables != {"users", "ciphers"}:
            raise SystemExit("Vaultwarden database integrity or schema check failed")
PY
```

## Start and validate the restored instance

1. For a completion-marked set, use `image_id` and `image_ref` in `capture.txt` and match the configured digest and local image ID to the reviewed image. For legacy archives, use the protected deployment history to identify the compatible pinned image. Load an approved saved image or retrieve the exact approved digest if needed. Avoid pulling `latest` or allowing an implicit upgrade during recovery.
2. Review the archived Compose definition as reference. Write or review a separate restore definition with a unique Compose project and container identity, the correct restored host path at `/data`, a unique admin-only port or route and an isolated network. Check resolved bind mounts, environment, named volumes and networks for collisions. Archived `container_name`, shared external networks, published ports and absolute host binds can point at the original deployment even under a different project name. Keep signup, outbound notifications and other external integrations disabled during the exercise. Validate the reviewed definition without printing interpolated secrets. Start with pulls and builds disabled. [Docker Compose start options](https://docs.docker.com/reference/cli/docker/compose/up/)

   ```bash
   docker compose --project-directory "$target" --env-file "$approved_env" \
  -f "$restore_compose" -p "$unique_project" config --quiet &&
   docker compose --project-directory "$target" --env-file "$approved_env" \
     -f "$restore_compose" -p "$unique_project" up -d --pull never --no-build
   ```

3. Verify the image ID and mounted path on the restored container, inspect restricted logs for startup or schema errors, and confirm HTTP readiness through the isolated endpoint. Use an isolated client profile to authenticate as the expected account, decrypt representative historical items, verify the expected versions and verify vault sync. Download a representative attachment and compare its SHA-256 with the independently retained expected digest. Record applicable checks for other recovered data such as Sends. Use synthetic accounts and data for lab exercises. Check the original service separately if it remained running.

## Record recovery evidence and roll back if needed

Record scenario start, HTTP readiness and verified application recovery in UTC. Measure the recovery time from scenario start to functional verification, including operator interaction, and record capture age separately. Keep the exact recovery ID or legacy path and digest, image identity, integrity and functional results, and any exceptions in private evidence. Report the scenario exercised. An isolated application restore does not establish full server-loss RTO. [Recovery objectives](../docs/homelab-v2/recovery-objectives.md) · [Phase 1.4 runtime evidence](../docs/homelab-v2/backup-runtime-validation.md#vaultwarden)

After review, register the actual restore result with the existing status writer. Set `restore_result` to `success` or `failed` and `restore_observed_at` to the actual observation time in UTC with seconds. Use the authorized writer account and protected status paths for the environment tested. The assessment is service-level. Keep the exact tested recovery ID in the private exercise log and leave the registered backup point as it was. Use Python `-B` to suppress bytecode in the immutable release. `-I` would prevent this entry point from importing its adjacent module.

```bash
/usr/bin/python3 -B "$release/scripts/monitoring/backup-status.py" \
  --config "$status_config" --state-dir "$status_dir" \
  restore vaultwarden --result "$restore_result" --observed-at "$restore_observed_at"
```

If recording a direct successful health assessment of the actual service after recovery, use `assess-service vaultwarden --result success --observed-at "$health_observed_at"` with the same command and paths. A restore assessment or a running container alone does not establish the original service's recovery.

For an isolated exercise, stop only the restore project and remove its temporary access under the lab approval. Preserve the restore workspace and evidence under the approved confidentiality and retention rules. If production cutover fails, stop the replacement and fence its writes before restoring the preserved original target, image, reviewed configuration, routing and scheduling. If the replacement accepted writes, preserve them and obtain an operator decision before reverting. Revalidate integrity, client access and one active backup scheduler. Keep all historical backups and both recovery targets available until the rollback is accepted.
