#!/usr/bin/env bash
set -euo pipefail
umask 077

script_dir=$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=scripts/backups/lib/backup-common.sh
source "$script_dir/lib/backup-common.sh"

job=immich
work=
work_identity=
media_dirs=(upload library profile thumbs encoded-video backups)
capture_files=(database.sql.gz compose.yaml config.yml environment.env capture.json)
db_id=
run_id=
operation_pid=
operation_starting=false
operation_signal=0

log_failure() {
    local outcome
    case $1 in
        64) outcome=invalid_input ;;
        73) outcome=lock_contended ;;
        75) outcome=destination_unavailable ;;
        *) outcome=backup_failed ;;
    esac
    backup_log "$job" "$outcome"
}

docker_local() {
    local seconds=$1
    shift
    DOCKER_CONTEXT= DOCKER_HOST= timeout --foreground --kill-after=2s "${seconds}s" \
        docker --host "unix://$IM_DOCKER_SOCKET" "$@" 2>/dev/null </dev/null
}

restic_local() {
    local seconds=$1
    shift
    # No inherited repository, password command/file, key hint, proxy or cache settings.
    env -i PATH="$PATH" HOME="$work" timeout --foreground --kill-after=2s "${seconds}s" restic \
        --no-cache --repo "$IM_REPOSITORY" --password-file "$IM_REPO_CREDENTIAL_FILE" \
        "$@" 2>/dev/null </dev/null
}

handle_worker_signal() {
    if [[ $operation_starting == true ]]; then
        # Publish the new group PID before acting on an interrupt during launch.
        (( operation_signal != 0 )) || operation_signal=$1
    else
        exit "$1"
    fi
}

operation_alive() {
    local processes
    kill -0 -- "-$operation_pid" 2>/dev/null || return 1
    processes=$(ps -e -o pgid=,stat= 2>/dev/null) || return 0
    awk -v group="$operation_pid" '$1 == group && $2 !~ /^Z/ { live=1 } END { exit !live }' \
        <<< "$processes"
}

stop_operation() {
    local attempt
    [[ -n $operation_pid ]] || return 0
    if operation_alive; then
        kill -TERM -- "-$operation_pid" 2>/dev/null || :
        for ((attempt=0; attempt<20; attempt++)); do
            operation_alive || break
            sleep 0.1
        done
        if operation_alive; then
            kill -KILL -- "-$operation_pid" 2>/dev/null || :
        fi
    fi
    wait "$operation_pid" 2>/dev/null || :
    # An uninterruptible kernel operation must finish before we release staging.
    while operation_alive; do sleep 0.1; done
    operation_pid=
}

run_operation() {
    local status=0
    operation_starting=true
    set -m
    (
        # Keep the pipeline in this invocation's new job-control group.
        set +m
        trap ':' TERM
        "$@"
    ) &
    operation_pid=$!
    set +m
    operation_starting=false
    (( operation_signal == 0 )) || exit "$operation_signal"
    wait "$operation_pid" || status=$?
    if operation_alive; then
        (( status != 0 )) || status=74
    fi
    stop_operation
    return "$status"
}

canonical() {
    [[ $(timeout --kill-after=2s 10s realpath -e -- "$1" 2>/dev/null) == "$1" ]]
}

mount_target() {
    timeout --kill-after=2s 10s findmnt --kernel --target "$1" --noheadings --raw --output TARGET 2>/dev/null
}

local_filesystem() {
    local type
    type=$(timeout --kill-after=2s 10s findmnt --kernel --target "$1" --noheadings --raw \
        --output FSTYPE 2>/dev/null) || return 64
    [[ $type =~ ^(ext4|xfs|btrfs|zfs|tmpfs)$ ]] || return 64
}

no_nested_mounts() {
    local targets target
    targets=$(timeout --kill-after=2s 10s findmnt --kernel --list --noheadings --raw --output TARGET 2>/dev/null) ||
        return 64
    while IFS= read -r target; do
        [[ $target != "$1/"* ]] || return 64
    done <<< "$targets"
}

private_file() {
    backup_require_source file "$1" && canonical "$1" && [[ -s $1 ]] &&
        [[ $(stat -c '%a' -- "$1" 2>/dev/null) =~ ^[46]00$ ]]
}

check_media() {
    local dir
    backup_require_mount source "$IM_MEDIA_MOUNT" "$IM_MEDIA_FSTYPE" "$IM_MEDIA_SOURCE" || return 64
    canonical "$IM_UPLOAD_ROOT" && [[ $(mount_target "$IM_UPLOAD_ROOT") == "$IM_MEDIA_MOUNT" ]] &&
        no_nested_mounts "$IM_UPLOAD_ROOT" || return 64
    for dir in "${media_dirs[@]}"; do
        [[ -d $IM_UPLOAD_ROOT/$dir && ! -L $IM_UPLOAD_ROOT/$dir &&
            -f $IM_UPLOAD_ROOT/$dir/.immich && ! -L $IM_UPLOAD_ROOT/$dir/.immich &&
            -r $IM_UPLOAD_ROOT/$dir/.immich ]] || return 64
    done
}

check_remote() {
    local path
    backup_require_mount destination "$IM_CIFS_MOUNT" cifs "$IM_CIFS_SOURCE" || return "$?"
    for path in "$IM_REPOSITORY" "$IM_RECORD_ROOT"; do
        canonical "$path" && [[ $(mount_target "$path") == "$IM_CIFS_MOUNT" ]] &&
            no_nested_mounts "$path" || return 64
        timeout --kill-after=2s 10s bash -c '[[ -d $1 && -r $1 && -w $1 && -x $1 ]]' \
            bash "$path" 2>/dev/null || return 64
    done
}

check_repository() {
    # Check the known local-backend layout before handing it to Restic.
    timeout --kill-after=2s 10s bash -c '
        root=$1
        [[ -f $root/config && ! -L $root/config ]] || exit 1
        for dir in data index keys locks snapshots; do
            [[ -d $root/$dir && ! -L $root/$dir && -r $root/$dir && -x $root/$dir ]] || exit 1
        done
        for dir in data index locks snapshots; do
            [[ -w $root/$dir ]] || exit 1
        done
        for shard in "$root"/data/*; do
            [[ ! -L $shard ]] || exit 1
        done
    ' bash "$IM_REPOSITORY" 2>/dev/null || return 64
    restic_local 30 --no-lock cat config | python3 -I -c '
import json, sys
config = json.load(sys.stdin)
sys.exit(config.get("id") != sys.argv[1] or config.get("version") not in (1, 2))
' "$IM_REPOSITORY_ID" 2>/dev/null
}

available_bytes() {
    local output
    output=$(timeout --kill-after=2s 10s df -B1 --output=avail -- "$1" 2>/dev/null) || return 74
    [[ ${output##*$'\n'} =~ ^[[:space:]]*([0-9]+)$ ]] || return 74
    printf '%s\n' "${BASH_REMATCH[1]}"
}

check_capacity() {
    local local_free remote_free first media_bytes write_budget=$IM_REMOTE_WRITE_BUDGET
    local_free=$(available_bytes "$IM_STAGE_ROOT") || return 74
    remote_free=$(available_bytes "$IM_REPOSITORY") || return 74
    (( local_free >= IM_LOCAL_DUMP_BUDGET )) || return 74
    first=$(restic_local 30 --no-lock --json snapshots --host immich | python3 -I -c '
import json, sys
snapshots = json.load(sys.stdin)
if not isinstance(snapshots, list):
    sys.exit(1)
print(int(not snapshots))
' 2>/dev/null) || return 74
    if [[ $first == 1 ]]; then
        media_bytes=$(timeout --foreground --kill-after=2s "${IM_BACKUP_TIMEOUT}s" \
            du -sB1 --apparent-size -- "$IM_UPLOAD_ROOT" 2>/dev/null) ||
            return 74
        read -r media_bytes _ <<< "$media_bytes"
        [[ $media_bytes =~ ^[0-9]{1,16}$ ]] || return 74
        if (( write_budget < media_bytes + IM_LOCAL_DUMP_BUDGET )); then
            write_budget=$((media_bytes + IM_LOCAL_DUMP_BUDGET))
        fi
    fi
    (( remote_free >= write_budget + IM_REMOTE_RESERVE )) || return 74
}

inspect_container() {
    docker_local 10 inspect --type container --format \
        '{"id":{{json .Id}},"running":{{json .State.Running}},"image_id":{{json .Image}},"image_ref":{{json .Config.Image}},"mounts":{{json .Mounts}},"networks":{{json .NetworkSettings.Networks}}}' "$1"
}

check_containers() {
    local role name
    for role in app db ml redis; do
        case $role in
            app) name=$IM_APP_CONTAINER ;;
            db) name=$IM_DB_CONTAINER ;;
            ml) name=$IM_ML_CONTAINER ;;
            redis) name=$IM_REDIS_CONTAINER ;;
        esac
        inspect_container "$name" > "$work/$role.json" || return 64
    done
    python3 -I - "$work" "$IM_UPLOAD_ROOT" "$IM_CONFIG_FILE" "$IM_CONFIG_TARGET" \
        "$IM_DB_DATA_ROOT" "${IM_REVIEWED_DATA_VOLUME-}" "$IM_DB_HOSTNAME" 2>/dev/null <<'PY'
import json
import pathlib
import re
import sys

work, upload, conf, conf_target, db_root, reviewed_volume, db_hostname = sys.argv[1:]
root = pathlib.Path(work)
containers = {role: json.loads((root / f"{role}.json").read_text())
              for role in ("app", "db", "ml", "redis")}

def require(condition):
    if not condition:
        sys.exit(1)

for item in containers.values():
    require(item["running"] is True)
    require(re.fullmatch(r"[a-f0-9]{64}", item["id"]))
    require(re.fullmatch(r"sha256:[a-f0-9]{64}", item["image_id"]))
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/@-]*", item["image_ref"]))
require(len({item["id"] for item in containers.values()}) == 4)

app, db = containers["app"], containers["db"]
mounts = {m["Destination"]: m for m in app["mounts"]}
require(len(mounts) == len(app["mounts"]))
for target, source, rw in (("/usr/src/app/upload", upload, True), (conf_target, conf, False)):
    item = mounts.pop(target)
    require(item["Type"] == "bind" and item["Source"] == source and item["RW"] is rw)
if "/dev/dri" in mounts:
    item = mounts.pop("/dev/dri")
    require(item["Type"] == "bind" and item["Source"] == "/dev/dri")
if reviewed_volume:
    item = mounts.pop("/data")
    require(item["Type"] == "volume" and item["Name"] == reviewed_volume)
require(not mounts)
require(len(db["mounts"]) == 1)
item = db["mounts"][0]
require(item["Type"] == "bind" and item["Destination"] == "/var/lib/postgresql/data"
        and item["Source"] == db_root and item["RW"] is True)
require(any(db_hostname in (db["networks"][net].get("Aliases") or [])
            for net in app["networks"].keys() & db["networks"].keys()))
for role, target in (("ml", "/cache"), ("redis", "/data")):
    mounts = containers[role]["mounts"]
    require(len(mounts) <= 1)
    require(all(m["Type"] == "volume" and m["Destination"] == target for m in mounts))
print(app["id"], db["id"])
PY
}

check_database() {
    docker_local 30 exec "$db_id" sh -ec '
        test "${POSTGRES_USER-}" = "$1" && test "${POSTGRES_DB-}" = "$2" || exit 1
        export PGPASSWORD="${POSTGRES_PASSWORD-}"
        unset PGSERVICE PGSERVICEFILE PGHOSTADDR PGOPTIONS
        exec psql --host=/var/run/postgresql --port=5432 --username="$1" --dbname="$2" \
            --no-password -XAt --set=ON_ERROR_STOP=on --command "$3"
    ' immich-db "$IM_DB_USER" "$IM_DB_NAME" \
        "SELECT current_setting('server_version_num'); SELECT extname || '=' || extversion FROM pg_extension ORDER BY extname;"
}

capture_database() (
    # Bound the compressed dump on the local staging filesystem.
    ulimit -S -f "$((IM_LOCAL_DUMP_BUDGET / 1024))" || return 74
    docker_local "$IM_BACKUP_TIMEOUT" exec "$db_id" sh -ec '
        test "${POSTGRES_USER-}" = "$1" && test "${POSTGRES_DB-}" = "$2" || exit 1
        export PGPASSWORD="${POSTGRES_PASSWORD-}"
        unset PGSERVICE PGSERVICEFILE PGHOSTADDR PGOPTIONS
        exec pg_dump --host=/var/run/postgresql --port=5432 --username="$1" --dbname="$2" \
            --no-password --format=plain --clean --if-exists --no-owner --no-privileges
    ' immich-db "$IM_DB_USER" "$IM_DB_NAME" | gzip -c > "$work/capture/database.sql.gz"
)

write_capture_metadata() {
    python3 -I - "$work" "$run_id" "$1" "$IM_DB_NAME" "$IM_DB_USER" 2>/dev/null <<'PY'
import json
import pathlib
import re
import sys

root, run, captured, database, role = sys.argv[1:]
root = pathlib.Path(root)
images = {}
for service in ("app", "db", "ml", "redis"):
    item = json.loads((root / f"{service}.json").read_text())
    digest, reference = (root / f"{service}.digest").read_text().strip(), item["image_ref"]
    if digest and not re.fullmatch(r"[A-Za-z0-9._:/-]+@sha256:[a-f0-9]{64}", digest):
        sys.exit(1)
    images[service] = {"id": item["image_id"], "reference": reference, "repo_digest": digest or None}
version, *extensions = (root / "db-details").read_text().splitlines()
if not re.fullmatch(r"14[0-9]{4}", version) or not all(
    re.fullmatch(r"[A-Za-z0-9_-]+=[A-Za-z0-9_.+-]+", entry) for entry in extensions
):
    sys.exit(1)
capture = {"format": 1, "run_id": run, "database_captured_at_utc": captured,
           "database": database, "restore_role": role, "postgres_server_version_num": int(version),
           "extensions": extensions, "images": images, "consistency": "online_database_first",
           "database_format": "pg_dump_plain_sql_gzip_no_owner_no_acl"}
(root / "capture/capture.json").write_text(json.dumps(capture, indent=2) + "\n")
PY
}

snapshot_summary_id() {
    python3 -I -c '
import json, re, sys
summary = None
for line in sys.stdin:
    item = json.loads(line)
    if item.get("message_type") == "error" or item.get("error_count", 0):
        sys.exit(1)
    if item.get("message_type") == "summary":
        if summary is not None:
            sys.exit(1)
        summary = item.get("snapshot_id", "")
if not re.fullmatch(r"[a-f0-9]{64}", summary or ""):
    sys.exit(1)
print(summary)
' 2>/dev/null
}

backup_snapshot() {
    restic_local "$IM_BACKUP_TIMEOUT" --json --quiet backup --one-file-system \
        --group-by host,paths --host immich --tag immich --tag "run-$run_id" -- "$IM_UPLOAD_ROOT" "$work/capture" |
        snapshot_summary_id
}

verify_snapshot_media() {
    local id=$1 dir
    local -a paths=("$IM_UPLOAD_ROOT" "${media_dirs[@]/#/$IM_UPLOAD_ROOT/}")
    # Nonrecursive filters visit the required directories without walking their subtrees.
    restic_local 60 --json ls "$id" "${paths[@]}" | python3 -I -c '
import json, sys
snapshot_id, root, *directories = sys.argv[1:]
expected = {path: "dir" for path in (root, *directories)}
expected.update({path + "/.immich": "file" for path in directories})
header = False
seen = set()
for line in sys.stdin:
    item = json.loads(line)
    path = item.get("path")
    if item.get("struct_type") == "snapshot":
        if header or item.get("id") != snapshot_id:
            sys.exit(1)
        header = True
    elif item.get("struct_type") != "node" or not header:
        sys.exit(1)
    elif path in expected:
        if path in seen or item.get("type") != expected[path]:
            sys.exit(1)
        seen.add(path)
sys.exit(not header or seen != expected.keys())
' "$id" "${paths[@]}" 2>/dev/null || return 74
    for dir in "${media_dirs[@]}"; do
        restic_local 60 dump "$id" "$IM_UPLOAD_ROOT/$dir/.immich" |
            cmp -s -- "$IM_UPLOAD_ROOT/$dir/.immich" - || return 74
    done
}

verify_snapshot() {
    local id=$1 name
    restic_local 60 --json snapshots "$id" | python3 -I -c '
import json, sys
snapshots = json.load(sys.stdin)
snapshot_id, media, capture, run = sys.argv[1:]
if len(snapshots) != 1:
    sys.exit(1)
item = snapshots[0]
sys.exit(item.get("id") != snapshot_id or item.get("hostname") != "immich"
         or sorted(item.get("paths", [])) != sorted((media, capture))
         or sorted(item.get("tags", [])) != sorted(("immich", "run-" + run)))
' "$id" "$IM_UPLOAD_ROOT" "$work/capture" "$run_id" 2>/dev/null || return 74
    verify_snapshot_media "$id" || return 74
    for name in "${capture_files[@]}" SHA256SUMS; do
        restic_local "$IM_BACKUP_TIMEOUT" dump "$id" "$work/capture/$name" |
            cmp -s -- "$work/capture/$name" - || return 74
    done
}

utc_now() { date -u +%FT%TZ; }

finish_job() {
    local status=$1
    trap - EXIT
    trap '' INT TERM HUP
    stop_operation
    backup_cleanup_stage 2>/dev/null || { (( status != 0 )) || status=74; }
    if [[ -n $work ]]; then
        if [[ ! -L $work && -n $work_identity &&
            $(stat -Lc '%d:%i' -- "$work" 2>/dev/null) == "$work_identity" ]] &&
            rm -rf --one-file-system -- "$work" 2>/dev/null; then
            :
        else
            (( status != 0 )) || status=74
        fi
    fi
    rm -f -- "$control/worker" 2>/dev/null || { (( status != 0 )) || status=74; }
    exit "$status"
}

run_backup() {
    local scratch identity app_id version file target role image captured started ended snapshot publication
    trap 'finish_job "$?"' EXIT
    trap 'handle_worker_signal 143' TERM
    trap 'handle_worker_signal 130' INT
    trap 'handle_worker_signal 129' HUP
    printf '%s\n' "$BASHPID" > "$control/worker" || return 74
    [[ ! -e $control/cancel ]] || return 143

    check_media || return 64
    check_remote || return "$?"
    for file in "$IM_COMPOSE_FILE" "$IM_CONFIG_FILE" "$IM_ENV_FILE" "$IM_REPO_CREDENTIAL_FILE"; do
        target=$(mount_target "$file") || return 64
        backup_require_source file "$file" && canonical "$file" && [[ -s $file ]] &&
            [[ -n $target && $target != "$IM_CIFS_MOUNT" && $file != "$IM_UPLOAD_ROOT/"* &&
               $file != "$IM_DB_DATA_ROOT/"* ]] || return 64
    done
    private_file "$IM_ENV_FILE" && local_filesystem "$IM_ENV_FILE" &&
        private_file "$IM_REPO_CREDENTIAL_FILE" && local_filesystem "$IM_REPO_CREDENTIAL_FILE" || return 64
    canonical "$IM_DB_DATA_ROOT" && [[ -d $IM_DB_DATA_ROOT ]] || return 64
    scratch=$IM_STAGE_ROOT/capture-work
    mkdir -- "$scratch" 2>/dev/null || return 74
    work=$scratch
    work_identity=$(stat -Lc '%d:%i' -- "$work") || return 74
    mkdir -- "$work/capture" || return 74
    run_operation timeout --foreground --kill-after=2s "${IM_BACKUP_TIMEOUT}s" find -P "$IM_UPLOAD_ROOT" \
        ! -type d ! -type f -printf x -quit > "$work/media-preflight" 2>/dev/null || return 64
    [[ ! -s $work/media-preflight ]] || return 64
    version=$(restic_local 10 version) || return 64
    [[ $version == 'restic 0.16.4 '* ]] || return 64
    check_repository || return 64
    run_operation check_capacity || return "$?"
    identity=$(check_containers) || return 64
    read -r app_id db_id <<< "$identity" || return 64
    docker_local 10 exec "$app_id" sh -ec '
        test "${DB_USERNAME-}" = "$1" && test "${DB_DATABASE_NAME-}" = "$2" &&
        test "${DB_HOSTNAME-database}" = "$3" && test "${IMMICH_CONFIG_FILE-}" = "$4" &&
        test -z "${DB_URL-}${IMMICH_MEDIA_LOCATION-}${IMMICH_IGNORE_MOUNT_CHECK_ERRORS-}"
    ' immich-app "$IM_DB_USER" "$IM_DB_NAME" "$IM_DB_HOSTNAME" "$IM_CONFIG_TARGET" >/dev/null || return 64
    version=$(docker_local 10 exec "$db_id" pg_dump --version) || return 64
    [[ $version == 'pg_dump (PostgreSQL) 14.'* ]] || return 64
    check_database > "$work/db-details" || return 64
    for role in app db ml redis; do
        image=$(python3 -I -c 'import json,sys; print(json.load(sys.stdin)["image_id"])' < "$work/$role.json" 2>/dev/null) ||
            return 64
        docker_local 10 image inspect --format '{{if .RepoDigests}}{{index .RepoDigests 0}}{{end}}' "$image" \
            > "$work/$role.digest" || return 64
    done

    run_id=$(cat /proc/sys/kernel/random/uuid) || return 74
    [[ $run_id =~ ^[a-f0-9-]{36}$ ]] || return 74
    captured=$(utc_now) || return 74
    write_capture_metadata "$captured" || return 64
    cp -- "$IM_COMPOSE_FILE" "$work/capture/compose.yaml" 2>/dev/null &&
        cp -- "$IM_CONFIG_FILE" "$work/capture/config.yml" 2>/dev/null &&
        cp -- "$IM_ENV_FILE" "$work/capture/environment.env" 2>/dev/null || return 74
    run_operation capture_database || return 74
    run_operation backup_write_manifest "$work/capture" "${capture_files[@]}" || return 74

    # Any disappearance after capture is terminal for unattended retries.
    check_media && check_remote && check_repository || return 74
    started=$(utc_now) || return 74
    run_operation backup_snapshot > "$work/snapshot-id" || return 74
    read -r snapshot < "$work/snapshot-id" || return 74
    ended=$(utc_now) || return 74
    check_media && check_remote && check_repository || return 74
    run_operation backup_verify_manifest "$work/capture" "${capture_files[@]}" || return 74
    run_operation verify_snapshot "$snapshot" || return 74

    check_remote && check_repository || return 74
    backup_begin_set "$IM_RECORD_ROOT" || return 74
    check_remote && [[ $(mount_target "$BACKUP_STAGE_DIR") == "$IM_CIFS_MOUNT" ]] || return 74
    publication=$(utc_now) || return 74
    printf '%s\n' "format=1" "repository_id=$IM_REPOSITORY_ID" "snapshot_id=$snapshot" "run_id=$run_id" \
        "database_captured_at_utc=$captured" "filesystem_started_at_utc=$started" \
        "filesystem_ended_at_utc=$ended" "publication_started_at_utc=$publication" \
        'scope=verified_upload_root_database_and_configuration' \
        'database_format=pg_dump_plain_sql_gzip_no_owner_no_acl' 'consistency=online_database_first' \
        'validation=exact_snapshot_media_structure_and_capture_readback' > "$BACKUP_STAGE_DIR/recovery-point.txt" || return 74
    check_remote && [[ $(mount_target "$BACKUP_STAGE_DIR") == "$IM_CIFS_MOUNT" ]] || return 74
    backup_publish_set recovery-point.txt || return 74
    TZ=UTC printf -v publication '%(%FT%TZ)T' -1
    backup_log "$job" validated "$BACKUP_RECOVERY_ID"
    printf 'job=immich event=published recovery_id=%s published_at_utc=%s\n' "$BACKUP_RECOVERY_ID" "$publication" >&2
}

clear_control() {
    rm -f -- "$control/worker" "$control/cancel" && rmdir -- "$control"
}

interrupt_job() {
    local status=$1 pid
    trap '' INT TERM HUP
    : > "$control/cancel"
    if [[ -f $control/worker ]] && read -r pid < "$control/worker" && [[ $pid =~ ^[1-9][0-9]*$ ]]; then
        kill -TERM "$pid" 2>/dev/null || :
    fi
    if [[ -n $worker ]]; then
        wait "$worker" || :
    fi
    clear_control || :
    log_failure "$status"
    exit "$status"
}

check_settings() {
    local name
    for name in IM_MEDIA_MOUNT IM_UPLOAD_ROOT IM_COMPOSE_FILE IM_CONFIG_FILE IM_CONFIG_TARGET \
        IM_ENV_FILE IM_DB_DATA_ROOT IM_DOCKER_SOCKET IM_STAGE_ROOT IM_LOCK_FILE IM_CIFS_MOUNT \
        IM_REPOSITORY IM_REPO_CREDENTIAL_FILE IM_RECORD_ROOT; do
        [[ ${!name-} =~ ^/[A-Za-z0-9._/-]+$ ]] || return 64
    done
    for name in IM_APP_CONTAINER IM_DB_CONTAINER IM_ML_CONTAINER IM_REDIS_CONTAINER IM_DB_HOSTNAME \
        IM_DB_NAME IM_DB_USER; do
        [[ ${!name-} =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]] || return 64
    done
    for name in IM_LOCAL_DUMP_BUDGET IM_REMOTE_WRITE_BUDGET IM_REMOTE_RESERVE IM_BACKUP_TIMEOUT; do
        [[ ${!name-} =~ ^[1-9][0-9]{0,14}$ ]] || return 64
    done
    (( IM_LOCAL_DUMP_BUDGET >= 1024 )) || return 64
    [[ ${IM_PERSISTENCE_REVIEWED-} == yes && ${IM_REPOSITORY_ID-} =~ ^[a-f0-9]{64}$ &&
        ${IM_REVIEWED_DATA_VOLUME-} =~ ^[A-Za-z0-9_.-]*$ &&
        -n ${IM_MEDIA_FSTYPE-} && -n ${IM_MEDIA_SOURCE-} && ${IM_CIFS_SOURCE-} == //* &&
        $IM_UPLOAD_ROOT == "$IM_MEDIA_MOUNT/"* &&
        $IM_REPOSITORY == "$IM_CIFS_MOUNT/"* && $IM_RECORD_ROOT == "$IM_CIFS_MOUNT/"* &&
        $IM_REPOSITORY != "$IM_RECORD_ROOT" && $IM_REPOSITORY != "$IM_RECORD_ROOT/"* &&
        $IM_RECORD_ROOT != "$IM_REPOSITORY/"* &&
        $IM_DB_DATA_ROOT != "$IM_UPLOAD_ROOT" && $IM_DB_DATA_ROOT != "$IM_UPLOAD_ROOT/"* &&
        $IM_UPLOAD_ROOT != "$IM_DB_DATA_ROOT/"* &&
        $IM_CONFIG_TARGET != /usr/src/app/upload* && $IM_CONFIG_TARGET != /data &&
        -S $IM_DOCKER_SOCKET && $IM_LOCK_FILE == "$IM_STAGE_ROOT/"* &&
        ${IM_LOCK_FILE#"$IM_STAGE_ROOT/"} != */* &&
        ${IM_LOCK_FILE##*/} =~ ^[A-Za-z0-9_.-]+\.lock$ && ! -L $IM_LOCK_FILE &&
        ( ! -e $IM_LOCK_FILE || ( -f $IM_LOCK_FILE && -O $IM_LOCK_FILE ) ) ]] || return 64
    for name in docker restic python3 timeout realpath findmnt mountpoint stat du df env cat cmp \
        gzip sha256sum wc awk flock date cp find mkdir mktemp mv rm rmdir ps sleep; do
        command -v "$name" >/dev/null || return 64
    done
    canonical "$IM_STAGE_ROOT" && [[ -d $IM_STAGE_ROOT && -O $IM_STAGE_ROOT &&
        $(stat -c '%a' -- "$IM_STAGE_ROOT" 2>/dev/null) == 700 &&
        $IM_STAGE_ROOT != "$IM_UPLOAD_ROOT" && $IM_STAGE_ROOT != "$IM_UPLOAD_ROOT/"* &&
        $IM_UPLOAD_ROOT != "$IM_STAGE_ROOT/"* && $IM_STAGE_ROOT != "$IM_DB_DATA_ROOT" &&
        $IM_STAGE_ROOT != "$IM_DB_DATA_ROOT/"* && $IM_DB_DATA_ROOT != "$IM_STAGE_ROOT/"* ]] || return 64
    local_filesystem "$IM_STAGE_ROOT" && no_nested_mounts "$IM_STAGE_ROOT"
}

main() {
    local status=0 worker= control
    check_settings || { log_failure 64; return 64; }
    control=$(mktemp -d -- "$IM_STAGE_ROOT/.control-XXXXXXXXXX") || { log_failure 74; return 74; }
    trap 'interrupt_job 143' TERM
    trap 'interrupt_job 130' INT
    trap 'interrupt_job 129' HUP
    backup_with_lock "$IM_LOCK_FILE" run_backup &
    worker=$!
    wait "$worker" || status=$?
    trap - INT TERM HUP
    clear_control || { (( status != 0 )) || status=74; }
    if (( status != 0 )); then
        log_failure "$status"
    fi
    return "$status"
}

main "$@"
