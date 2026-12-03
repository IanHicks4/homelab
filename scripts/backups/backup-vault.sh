#!/usr/bin/env bash
set -euo pipefail
umask 077

# Runtime settings are explicit. See docs/homelab-v2/vaultwarden-backup-engineering.md.
script_dir=$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=scripts/backups/lib/backup-common.sh
source "$script_dir/lib/backup-common.sh"

job=vaultwarden
work=
work_identity=
restore_running=false
recovery_in_progress=false
recovery_failed=false
worker_signal=0
capture_time=
container_id=
image_id=
image_ref=
artifacts=(vaultwarden.tar.gz capture.txt)

log_failure() {
    local outcome
    case $1 in
        64) outcome=invalid_input ;;
        73) outcome=lock_contended ;;
        75) outcome=destination_unavailable ;;
        70) return 0 ;; # Service recovery is logged separately by the worker.
        *) outcome=backup_failed ;;
    esac
    backup_log "$job" "$outcome" "${BACKUP_RECOVERY_ID:--}"
}

docker_local() {
    local seconds=$1
    shift
    DOCKER_CONTEXT= DOCKER_HOST= timeout --kill-after=2s "${seconds}s" \
        docker --host "unix://$VW_DOCKER_SOCKET" "$@" 2>/dev/null
}

inspect_state() {
    docker_local 5 inspect --type container --format '{{.State.Status}} {{.State.ExitCode}} {{.State.OOMKilled}}' "$container_id"
}

restore_service() {
    local state
    [[ $restore_running == true && $recovery_failed == false ]] || return 0
    # A failed stop may have left the original container running.
    if ! state=$(inspect_state); then
        state=
        # A signal may also have interrupted the Docker CLI. Recheck once.
        if (( worker_signal != 0 )); then
            state=$(inspect_state) || state=
        fi
    fi
    case $state in
        running\ *)
            restore_running=false
            return 0
            ;;
        exited\ *)
            if docker_local 20 start "$container_id" >/dev/null &&
                state=$(inspect_state) && [[ $state == running\ * ]]; then
                restore_running=false
                return 0
            fi
            ;;
    esac
    backup_log "$job" service_recovery_failed "${BACKUP_RECOVERY_ID:--}"
    recovery_failed=true
    return 70
}

handle_worker_signal() {
    if [[ $recovery_in_progress == true ]]; then
        # Let the current bounded recovery attempt report its verified outcome.
        (( worker_signal != 0 )) || worker_signal=$1
    else
        exit "$1"
    fi
}

remove_local_capture() {
    if rm -rf --one-file-system -- "$work" 2>/dev/null; then
        return 0
    fi
    # A preserved read-only directory may block unprivileged staging cleanup.
    find -P "$work" -xdev -type d -uid "$EUID" -exec chmod u+rwx -- {} \; 2>/dev/null ||
        return 74
    rm -rf --one-file-system -- "$work" 2>/dev/null
}

finish_job() {
    local status=$1 cleanup_failed=false
    trap - EXIT
    trap '' INT TERM HUP
    restore_service || { (( status != 0 )) || status=70; }

    backup_cleanup_stage 2>/dev/null || cleanup_failed=true
    if [[ -n $work ]]; then
        if [[ -n $work_identity && ! -L $work &&
            $(stat -Lc '%d:%i' -- "$work" 2>/dev/null) == "$work_identity" ]]; then
            remove_local_capture || cleanup_failed=true
        else
            cleanup_failed=true
        fi
    fi
    if [[ $cleanup_failed == true ]]; then
        (( status != 0 )) || status=74
    fi
    rm -f -- "$control/worker" 2>/dev/null || { (( status != 0 )) || status=74; }
    exit "$status"
}

canonical_path() {
    local resolved
    resolved=$(timeout --kill-after=2s 10s realpath -e -- "$1" 2>/dev/null) &&
        [[ $resolved == "$1" ]]
}

on_mount() {
    local target
    canonical_path "$1" || return 64
    target=$(timeout --kill-after=2s 10s findmnt --kernel --target "$1" \
        --noheadings --raw --output TARGET 2>/dev/null) || return 64
    [[ $target == "$2" ]] || return 64
}

no_nested_mounts() {
    local mounts target
    mounts=$(timeout --kill-after=2s 10s findmnt --kernel --list --noheadings --raw \
        --output TARGET 2>/dev/null) || return 64
    while IFS= read -r target; do
        [[ $target != "$1/"* ]] || return 64
    done <<< "$mounts"
}

enough_space() {
    local available
    available=$(timeout --kill-after=2s 10s df -B1 --output=avail -- "$1" 2>/dev/null) || return 74
    available=${available##*$'\n'}
    [[ $available =~ ^[[:space:]]*([0-9]+)$ ]] || return 74
    (( 10#${BASH_REMATCH[1]} >= $2 )) || return 74
}

check_destination() {
    backup_require_mount destination "$VW_DEST_MOUNT" cifs "$VW_DEST_SOURCE" || return "$?"
    timeout --kill-after=2s 10s bash -c '[[ -d $1 && -w $1 && -x $1 ]]' \
        bash "$VW_DEST_ROOT" 2>/dev/null || return 64
    on_mount "$VW_DEST_ROOT" "$VW_DEST_MOUNT" && no_nested_mounts "$VW_DEST_ROOT" || return 64
}

check_container_mount() {
    docker_local 5 inspect --type container --format '{{json .Mounts}}' "$container_id" |
        python3 -I -c '
import json, sys
mounts = json.load(sys.stdin)
data_mounts = [m for m in mounts if m["Destination"] == "/data"]
if len(data_mounts) != 1:
    sys.exit(1)
mount = data_mounts[0]
if (mount["Type"] != "bind" or mount["Source"] != sys.argv[1] or not mount["RW"]
        or any(m["Destination"].startswith("/data/") for m in mounts)):
    sys.exit(1)
' "$VW_DATA_DIR" 2>/dev/null
}

check_storage_config() {
    local overrides
    # The formatter emits a fixed flag, never values from the container environment.
    overrides=$(docker_local 5 inspect --type container --format \
        '{{range .Config.Env}}{{$key := index (split . "=") 0}}{{if or (eq $key "DATABASE_URL") (eq $key "DATA_FOLDER") (eq $key "ATTACHMENTS_FOLDER") (eq $key "SENDS_FOLDER") (eq $key "RSA_KEY_FILENAME") (eq $key "TEMPLATES_FOLDER") (eq $key "ENV_FILE")}}override{{end}}{{end}}' \
        "$container_id") || return 64
    [[ -z $overrides ]] || return 64
    if [[ -e $VW_DATA_DIR/config.json || -L $VW_DATA_DIR/config.json ]]; then
        [[ -f $VW_DATA_DIR/config.json && ! -L $VW_DATA_DIR/config.json ]] || return 64
        python3 -I - "$VW_DATA_DIR/config.json" 2>/dev/null <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as file:
    config = json.load(file)
keys = {"database_url", "data_folder", "attachments_folder", "sends_folder",
        "rsa_key_filename", "templates_folder"}
if not isinstance(config, dict) or any(config.get(key) is not None for key in keys):
    sys.exit(1)
PY
    fi
}

capture_state() {
    local path unsafe source_owner staged_owner
    local -a files=(db.sqlite3 rsa_key.pem)
    # These entries are optional, but a present entry must be safe to copy.
    shopt -s nullglob
    for path in "$VW_DATA_DIR"/rsa_key*; do
        [[ ${path##*/} == rsa_key.pem ]] || files+=("${path##*/}")
    done
    shopt -u nullglob
    for path in db.sqlite3-wal config.json attachments sends templates; do
        if [[ -e $VW_DATA_DIR/$path || -L $VW_DATA_DIR/$path ]]; then
            files+=("$path")
        fi
    done
    # This integration expects the default SQLite WAL layout.
    [[ ! -s $VW_DATA_DIR/db.sqlite3-journal && ! -L $VW_DATA_DIR/db.sqlite3-journal ]] || return 74
    [[ -s $VW_DATA_DIR/db.sqlite3 && -s $VW_DATA_DIR/rsa_key.pem ]] || return 74
    capture_time=$(date -u +%FT%TZ) || return 74
    for path in "${files[@]}"; do
        case $path in
            attachments|sends|templates) [[ -d $VW_DATA_DIR/$path ]] || return 74 ;;
            *) [[ -f $VW_DATA_DIR/$path ]] || return 74 ;;
        esac
        unsafe=$(find -P "$VW_DATA_DIR/$path" ! -type f ! -type d -printf x -quit 2>/dev/null) || return 74
        [[ -z $unsafe ]] || return 74
        cp -R --preserve=mode,ownership -- "$VW_DATA_DIR/$path" "$work/payload/data/" 2>/dev/null ||
            return 74
    done
    cp --preserve=mode,ownership -- "$VW_COMPOSE_FILE" "$work/payload/compose.yaml" 2>/dev/null &&
        cp --preserve=mode,ownership -- "$VW_ENV_FILE" "$work/payload/.env" 2>/dev/null || return 74

    # The staged data root is created by the job. Apply its source metadata last.
    source_owner=$(stat -c '%u:%g' -- "$VW_DATA_DIR") || return 74
    staged_owner=$(stat -c '%u:%g' -- "$work/payload/data") || return 74
    if [[ $source_owner != "$staged_owner" ]]; then
        chown --reference="$VW_DATA_DIR" -- "$work/payload/data" 2>/dev/null || return 74
    fi
    chmod --reference="$VW_DATA_DIR" -- "$work/payload/data" 2>/dev/null || return 74
    verify_capture_metadata || return 74
}

verify_capture_metadata() {
    # Some unprivileged copies can succeed even when ownership was not preserved.
    python3 -I - "$work/payload" "$VW_DATA_DIR" "$VW_COMPOSE_FILE" "$VW_ENV_FILE" 2>/dev/null <<'PY'
import os
import pathlib
import stat
import sys

payload, data, compose, env = map(pathlib.Path, sys.argv[1:])

def metadata(path):
    info = path.lstat()
    return stat.S_IMODE(info.st_mode), info.st_uid, info.st_gid

def propagate(error):
    raise error

if metadata(payload / ".env")[0] not in (0o400, 0o600):
    sys.exit(1)

for target, source in ((payload / "data", data),
                       (payload / "compose.yaml", compose), (payload / ".env", env)):
    if metadata(target) != metadata(source):
        sys.exit(1)
    if target.is_dir():
        for directory, dirs, files in os.walk(target, onerror=propagate):
            for name in dirs + files:
                staged = pathlib.Path(directory) / name
                if metadata(staged) != metadata(source / staged.relative_to(target)):
                    sys.exit(1)
PY
}

check_captured_database() {
    # Let SQLite read and recover a disposable copy while the archived files stay untouched.
    python3 -I - "$work/payload/data" "$work" 2>/dev/null <<'PY'
import pathlib
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing

source = pathlib.Path(sys.argv[1])
with tempfile.TemporaryDirectory(dir=sys.argv[2]) as directory:
    target = pathlib.Path(directory)
    for name in ("db.sqlite3", "db.sqlite3-wal"):
        if (source / name).is_file():
            shutil.copyfile(source / name, target / name)
    with closing(sqlite3.connect((target / "db.sqlite3").as_uri() + "?mode=rw", uri=True)) as db:
        result = db.execute("PRAGMA integrity_check").fetchall()
        tables = {row[0] for row in db.execute(
            "SELECT name FROM sqlite_schema WHERE type = 'table' AND name IN ('users', 'ciphers')"
        )}
        if result != [("ok",)] or tables != {"users", "ciphers"}:
            sys.exit(1)
PY
}

run_backup() {
    local state identity sizes size path needed status=0 published
    trap 'finish_job "$?"' EXIT
    trap 'handle_worker_signal 130' INT
    trap 'handle_worker_signal 143' TERM
    trap 'handle_worker_signal 129' HUP
    printf '%s\n' "$BASHPID" > "$control/worker" || return 74
    [[ ! -e $control/cancel ]] || return 143

    backup_require_mount source "$VW_SOURCE_MOUNT" "$VW_SOURCE_FSTYPE" "$VW_SOURCE_DEVICE" || return 64
    backup_require_source directory "$VW_DATA_DIR" || return 64
    for path in "$VW_DATA_DIR" "$VW_COMPOSE_FILE" "$VW_ENV_FILE" "$VW_LOCAL_STAGE_ROOT"; do
        on_mount "$path" "$VW_SOURCE_MOUNT" || return 64
    done
    no_nested_mounts "$VW_DATA_DIR" && no_nested_mounts "$VW_LOCAL_STAGE_ROOT" || return 64
    for path in "$VW_DATA_DIR/db.sqlite3" "$VW_DATA_DIR/rsa_key.pem" "$VW_COMPOSE_FILE" "$VW_ENV_FILE"; do
        backup_require_source file "$path" && [[ ! -L $path && -s $path ]] || return 64
    done
    # Group or other access to the input environment file must be closed.
    [[ $(stat -Lc '%a' -- "$VW_ENV_FILE" 2>/dev/null) =~ ^[46]00$ ]] || return 64

    identity=$(docker_local 5 inspect --type container \
        --format '{{.Id}} {{.Image}} {{.Config.Image}}' "$VW_CONTAINER") || return 64
    read -r container_id image_id image_ref <<< "$identity" || return 64
    [[ $container_id =~ ^[a-f0-9]{64}$ && $image_id =~ ^sha256:[a-f0-9]{64}$ &&
        $image_ref =~ ^[A-Za-z0-9][A-Za-z0-9._:/@-]*$ ]] || return 64
    check_container_mount || return 64
    check_storage_config || return 64
    state=$(inspect_state) || return 64
    case $state in
        running\ *) ;;
        'exited 0 false') ;;
        *) return 64 ;;
    esac
    check_destination || return "$?"

    sizes=$(du -sB1 --apparent-size -- "$VW_DATA_DIR" "$VW_COMPOSE_FILE" "$VW_ENV_FILE" 2>/dev/null) || return 74
    needed=$((16 * 1024 * 1024))
    while read -r size _; do
        [[ $size =~ ^[0-9]+$ ]] || return 74
        needed=$((needed + size * 4))
    done <<< "$sizes"
    enough_space "$VW_LOCAL_STAGE_ROOT" "$needed" && enough_space "$VW_DEST_ROOT" "$needed" || return 74
    work=$(mktemp -d -- "$VW_LOCAL_STAGE_ROOT/vaultwarden.XXXXXXXXXX") || return 74
    work_identity=$(stat -Lc '%d:%i' -- "$work") || return 74
    mkdir -p -- "$work/payload/data" "$work/artifacts" || return 74

    # Pin the container by ID and refuse a state change between preflight and capture.
    [[ $(inspect_state) == "$state" ]] || return 64
    if [[ $state == running\ * ]]; then
        restore_running=true
        docker_local 35 stop --time 25 "$container_id" >/dev/null || return 74
    fi
    [[ $(inspect_state) == 'exited 0 false' ]] || return 74
    capture_state || status=$?
    # No remote I/O, compression or integrity checking before service recovery.
    recovery_in_progress=true
    if ! restore_service; then
        (( status != 0 )) || status=70
    fi
    (( status == 0 )) || return "$status"
    recovery_in_progress=false
    (( worker_signal == 0 )) || return "$worker_signal"

    check_captured_database || return 74
    tar --numeric-owner -czf "$work/artifacts/vaultwarden.tar.gz" -C "$work/payload" \
        -- data compose.yaml .env 2>/dev/null || return 74
    printf 'format=1\ncaptured_at_utc=%s\nimage_id=%s\nimage_ref=%s\ndatabase_layout=sqlite_with_matching_wal_if_present\n' \
        "$capture_time" "$image_id" "$image_ref" > "$work/artifacts/capture.txt" || return 74
    backup_write_manifest "$work/artifacts" "${artifacts[@]}" || return 74

    # After capture, any destination failure is terminal for automatic retries.
    check_destination && enough_space "$VW_DEST_ROOT" "$needed" || return 74
    backup_begin_set "$VW_DEST_ROOT" || return 74
    check_destination && on_mount "$BACKUP_STAGE_DIR" "$VW_DEST_MOUNT" || return 74
    cp -- "${artifacts[@]/#/$work/artifacts/}" "$work/artifacts/SHA256SUMS" "$BACKUP_STAGE_DIR/" 2>/dev/null || return 74
    check_destination || return 74
    on_mount "$BACKUP_STAGE_DIR" "$VW_DEST_MOUNT" || return 74
    backup_publish_set "${artifacts[@]}" || return 74
    TZ=UTC printf -v published '%(%FT%TZ)T' -1
    backup_log "$job" validated "$BACKUP_RECOVERY_ID"
    printf 'job=%s event=published recovery_id=%s published_at_utc=%s\n' \
        "$job" "$BACKUP_RECOVERY_ID" "$published" >&2
}

clear_control() {
    rm -f -- "$control/worker" "$control/cancel" && rmdir -- "$control"
}

interrupt_job() {
    local status=$1 job_pid worker_status=0
    trap '' INT TERM HUP
    # If the callback has not registered yet, its cancellation check stops it.
    : > "$control/cancel"
    if [[ -f $control/worker ]] && read -r job_pid < "$control/worker" &&
        [[ $job_pid =~ ^[1-9][0-9]*$ ]]; then
        kill -TERM "$job_pid" 2>/dev/null || :
    fi
    if [[ -n $worker ]]; then
        wait "$worker" || worker_status=$?
        # Preserve a backup or service failure that the worker already determined.
        case $worker_status in
            70|74) status=$worker_status ;;
        esac
    fi
    clear_control || :
    log_failure "$status"
    exit "$status"
}

main() {
    local name status=0 parent_mode worker= control
    local -a path_vars=(VW_DATA_DIR VW_COMPOSE_FILE VW_ENV_FILE VW_SOURCE_MOUNT
        VW_LOCAL_STAGE_ROOT VW_DEST_MOUNT VW_DEST_ROOT VW_DOCKER_SOCKET)
    for name in "${path_vars[@]}"; do
        [[ ${!name-} =~ ^/[A-Za-z0-9._/-]*$ ]] || { log_failure 64; return 64; }
    done
    [[ ${VW_CONTAINER-} =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ &&
        ${VW_SOURCE_FSTYPE-} =~ ^(ext4|xfs|btrfs|zfs)$ &&
        -n ${VW_SOURCE_DEVICE-} && ${VW_DEST_SOURCE-} == //* &&
        $VW_DEST_ROOT == "${VW_DEST_MOUNT%/}/"* && -S $VW_DOCKER_SOCKET &&
        $VW_LOCAL_STAGE_ROOT != "$VW_DATA_DIR" && $VW_LOCAL_STAGE_ROOT != "$VW_DATA_DIR/"* ]] ||
        { log_failure 64; return 64; }
    for name in docker python3 timeout findmnt mountpoint realpath stat du df flock find cp tar gzip \
        awk wc sha256sum cmp date mkdir mktemp mv rm rmdir chmod chown; do
        command -v "$name" >/dev/null || { log_failure 64; return 64; }
    done
    python3 -I -c 'import sqlite3' 2>/dev/null || { log_failure 64; return 64; }
    # Validate local lock placement before opening it.
    backup_require_mount source "$VW_SOURCE_MOUNT" "$VW_SOURCE_FSTYPE" "$VW_SOURCE_DEVICE" &&
        on_mount "$VW_LOCAL_STAGE_ROOT" "$VW_SOURCE_MOUNT" || { log_failure 64; return 64; }
    parent_mode=$(stat -Lc '%a' -- "$VW_LOCAL_STAGE_ROOT" 2>/dev/null) || { log_failure 64; return 64; }
    [[ -d $VW_LOCAL_STAGE_ROOT && -O $VW_LOCAL_STAGE_ROOT && $parent_mode == 700 &&
        ! -L $VW_LOCAL_STAGE_ROOT/.vaultwarden.lock ]] || { log_failure 64; return 64; }

    control=$(mktemp -d -- "$VW_LOCAL_STAGE_ROOT/.control-XXXXXXXXXX") ||
        { log_failure 74; return 74; }
    # Relay signals to the callback, so the lock wrapper can wait for recovery.
    trap 'interrupt_job 143' TERM
    trap 'interrupt_job 130' INT
    trap 'interrupt_job 129' HUP
    backup_with_lock "$VW_LOCAL_STAGE_ROOT/.vaultwarden.lock" run_backup &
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
