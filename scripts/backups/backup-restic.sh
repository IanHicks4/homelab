#!/usr/bin/env bash
# Repository contract shared with maintain-restic.sh. Sourcing only defines functions.
if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    set -uo pipefail
fi

# Deliberately restrict configured paths so findmnt's raw fields compare literally.
restic_path() {
    [[ $1 =~ ^/[a-zA-Z0-9._/-]+$ && $(restic_probe realpath -e -- "$1") == "$1" ]]
}

restic_probe() {
    timeout --kill-after=2s "${LR_PROBE_SECONDS}s" "$@"
}

restic_trusted_dir() {
    local dir=${1:-/} owner mode ancestor=false
    while :; do
        read -r owner mode < <(restic_probe stat -c '%u %a' -- "$dir") || return 1
        [[ $owner == 0 || $owner == "$EUID" ]] || return 1
        # A root-owned sticky directory can protect entries owned by this job
        # (e.g. an ordinary user's disposable directory beneath /tmp).
        if (( (8#$mode & 0022) != 0 )); then
            [[ $ancestor == true && $owner == 0 ]] && (( 8#$mode & 01000 )) || return 1
        fi
        [[ $dir != / ]] || return 0
        dir=${dir%/*}
        dir=${dir:-/}
        ancestor=true
    done
}

restic_private_file() {
    restic_path "$1" && [[ -f $1 && -r $1 ]] || return 1
    case $(restic_probe stat -c '%u:%a:%h' -- "$1") in
        "$EUID:600:1")
            if [[ $2 == lock ]]; then [[ -w $1 ]]; else [[ -s $1 ]]; fi ;;
        "$EUID:400:1") [[ $2 == credential && -s $1 ]] ;;
        *) return 1 ;;
    esac
}

restic_local_mount() {
    local metadata id target type device fsroot
    metadata=$(restic_probe findmnt --kernel --target "$1" --noheadings --raw \
        --output ID,TARGET,FSTYPE,SOURCE,FSROOT) || return 1
    [[ $metadata != *$'\n'* ]] || return 1
    read -r id target type device fsroot <<< "$metadata"
    [[ $id =~ ^[0-9]+$ && $target == /* && -n $device && $fsroot == / ]] || return 1
    case $type in ext4|xfs|tmpfs) ;; *) return 1 ;; esac
    # Reject a bind mount at a protected file and require the configured
    # source and repository mountpoint and device exactly.
    [[ $target != "$1" || -d $1 ]] || return 1
    if [[ $# == 3 ]]; then
        [[ $type == ext4 && $target == "$2" && $device == "$3" ]] || return 1
    fi
    printf '%s\n' "$metadata"
}

restic_paths() {
    local path other identity mount targets target leaf device mount_id source_path=
    local -A device_mounts=()
    local -a paths=("$LR_REPOSITORY" "$LR_CREDENTIAL_FILE" "$LR_LOCK_FILE" "$LR_STAGE_ROOT")
    if [[ $operation == backup ]]; then
        source_path=$LR_SOURCE
        paths+=("$source_path" "$LR_STATUS_ROOT")
    fi

    targets=$(restic_probe findmnt --kernel --list --noheadings --raw --output TARGET) || return 1
    [[ -n $targets ]] || return 1
    for path in "${paths[@]}"; do
        restic_path "$path" || return 1
        for other in "${paths[@]}"; do
            [[ $path != "$other/"* ]] || return 1
        done
        while IFS= read -r target; do
            [[ $target != "$path/"* ]] || return 1
        done <<< "$targets"

        case $path in
            "$LR_REPOSITORY")
                [[ -d $path && -w $path ]] && restic_trusted_dir "$path" || return 1
                mount=$(restic_local_mount "$path" "$LR_REPOSITORY_MOUNT" "$LR_REPOSITORY_DEVICE") || return 1 ;;
            "$source_path")
                backup_require_source directory "$path" || return 1
                restic_trusted_dir "${path%/*}" || return 1
                mount=$(restic_local_mount "$path" "$LR_SOURCE_MOUNT" "$LR_SOURCE_DEVICE") || return 1 ;;
            "$LR_CREDENTIAL_FILE"|"$LR_LOCK_FILE")
                leaf=credential
                if [[ $path == "$LR_LOCK_FILE" ]]; then leaf=lock; fi
                restic_private_file "$path" "$leaf" && restic_trusted_dir "${path%/*}" || return 1
                mount=$(restic_local_mount "$path") || return 1 ;;
            *)
                [[ -d $path && -w $path && $(restic_probe stat -c '%u:%a' -- "$path") == "$EUID:700" ]] &&
                    restic_trusted_dir "$path" || return 1
                mount=$(restic_local_mount "$path") || return 1 ;;
        esac
        identity=$(restic_probe stat -c '%d:%i' -- "$path") || return 1
        # Two mountpoints of the same filesystem could make distinct paths
        # aliases. One shared mount (the production layout) is supported.
        device=${identity%%:*}
        mount_id=${mount%% *}
        [[ ${device_mounts[$device]-$mount_id} == "$mount_id" ]] || return 1
        device_mounts[$device]=$mount_id
        identity+=":$mount"
        [[ ${path_identity[$path]-$identity} == "$identity" ]] || return 1
        path_identity[$path]=$identity
    done
    [[ ${#path_identity[@]} == ${#paths[@]} ]]
}

restic_layout() {
    local dir unsafe
    [[ -f $LR_REPOSITORY/config && -s $LR_REPOSITORY/config ]] || return 1
    for dir in data index keys locks snapshots; do
        [[ -d $LR_REPOSITORY/$dir ]] || return 1
    done
    # Inspect every entry before Restic opens the repository. Refuse links,
    # non-regular entries and modes Restic's local backend does not need.
    unsafe=$(restic_probe find -P "$LR_REPOSITORY" -xdev \
        \( ! -uid "$EUID" -o ! \( -type d -perm 0700 -o \
        -type f -links 1 \( -perm 0400 -o -perm 0600 \) \) \) -printf x -quit) || return 1
    [[ -z $unsafe ]]
}

restic_operation_alive() {
    local processes
    kill -0 -- "-$operation_pid" 2>/dev/null || return 1
    processes=$(ps -e -o pgid=,stat=) || return 0
    awk -v group="$operation_pid" '$1 == group && $2 !~ /^Z/ { live=1 } END { exit !live }' \
        <<< "$processes"
}

restic_stop_operation() {
    local attempt
    [[ -n $operation_pid ]] || return 0
    if restic_operation_alive; then
        kill -TERM -- "-$operation_pid" 2>/dev/null || :
        for ((attempt=0; attempt<20; attempt++)); do
            restic_operation_alive || break
            sleep 0.1
        done
        if restic_operation_alive; then kill -KILL -- "-$operation_pid" 2>/dev/null || :; fi
    fi
    wait "$operation_pid" 2>/dev/null || :
    # A kernel-blocked process can outlive KILL. Keep its stage and lock until it exits.
    while restic_operation_alive; do sleep 0.1; done
    operation_pid=
}

restic_signal() {
    if [[ $starting == true ]]; then
        if (( interrupted == 0 )); then interrupted=$1; fi
    else
        exit "$1"
    fi
}

restic_run() {
    local seconds=$1 status=0
    shift
    starting=true
    set -m
    # timeout is the process group leader. Its deadline and our signal handler
    # can both terminate the entire group, including invocation-owned descendants.
    timeout --kill-after=2s "${seconds}s" env -i PATH="$PATH" LC_ALL=C \
        HOME="$BACKUP_STAGE_DIR" TMPDIR="$BACKUP_STAGE_DIR" \
        "$restic_bin" --no-cache --repo "$LR_REPOSITORY" --password-file "$LR_CREDENTIAL_FILE" \
        "$@" </dev/null 3>&- &
    operation_pid=$!
    set +m
    starting=false
    (( interrupted == 0 )) || exit "$interrupted"
    wait "$operation_pid" || status=$?
    if restic_operation_alive && (( status == 0 )); then status=74; fi
    restic_stop_operation
    if (( status != 0 )); then
        printf 'job=restic operation=%s phase=%s restic_status=%s\n' "$operation" "$phase" "$status" >&3
        return 74
    fi
}

restic_authenticate() {
    local result=$BACKUP_STAGE_DIR/result
    restic_run "$LR_PROBE_SECONDS" --no-lock --json cat config > "$result" || return $?
    jq -es --arg id "$LR_REPOSITORY_ID" \
        'length == 1 and (.[0] | .id == $id and .version == 2)' "$result" >/dev/null || return 64
}

restic_capacity() {
    local output available
    output=$(restic_probe df -B1 --output=avail -- "$LR_REPOSITORY") || return 74
    available=${output##*$'\n'}
    [[ $available =~ ^[[:space:]]*([0-9]{1,16})$ ]] || return 74
    (( 10#${BASH_REMATCH[1]} >= LR_MIN_FREE_BYTES )) || return 74
}

restic_backup_capture() {
    local start end snapshot timestamp record
    local result=$BACKUP_STAGE_DIR/result

    phase=capacity
    restic_capacity || return $?
    phase=backup
    start=$(date +%s) || return 74
    restic_run "$LR_BACKUP_SECONDS" --json backup --host "$LR_SNAPSHOT_HOST" -- "$LR_SOURCE" > "$result" ||
        return $?
    end=$(date +%s) || return 74

    phase=snapshot_identity
    snapshot=$(jq -ers '
        select(all(.[]; type == "object" and (.message_type | type == "string") and
            .message_type != "error" and ((.error_count // 0) == 0))) |
        select(([.[] | select(.message_type == "summary")] | length) == 1) |
        last | select(.message_type == "summary" and .dry_run != true) |
        .snapshot_id | strings | select(length == 64 and test("^[0-9a-f]{64}$"))
    ' "$result") || return 74

    phase=post_backup_identity
    restic_paths && restic_layout || return 64
    restic_authenticate || return $?

    phase=snapshot_metadata
    restic_run "$LR_PROBE_SECONDS" --json snapshots "$snapshot" > "$result" || return $?
    timestamp=$(jq -ers --arg id "$snapshot" --arg source "$LR_SOURCE" --arg host "$LR_SNAPSHOT_HOST" '
        select(length == 1) | .[0] | arrays | select(length == 1) | .[0] |
        select(.id == $id and .paths == [$source] and .hostname == $host and
            (.tree | strings | length == 64 and test("^[0-9a-f]{64}$")) and
            (.tags // []) == [] and (.excludes // []) == []) |
        .time | strings | select(test("^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\\.[0-9]+)?(Z|[+-][0-9]{2}:[0-9]{2})$"))
    ' "$result") || return 74
    timestamp=$(date -d "$timestamp" +%s) || return 74
    (( start <= timestamp && timestamp <= end )) || return 74
    start=$(date -u -d "@$start" +%FT%TZ) && end=$(date -u -d "@$end" +%FT%TZ) || return 74

    phase=publication
    restic_paths || return 64
    backup_cleanup_stage && backup_begin_set "$LR_STATUS_ROOT" || return 74
    record=$BACKUP_STAGE_DIR/snapshot.json
    jq -n --arg repo "$LR_REPOSITORY_ID" --arg id "$snapshot" --arg start "$start" --arg end "$end" '
        {schema_version: 1, repository_id: $repo, snapshot_id: $id, capture_started_at_utc: $start,
         backup_completed_at_utc: $end, scope: "whole_source_tree",
         validation: {result: "validated", method: "authenticated_snapshot_metadata"}, consistency: "supplemental_live_filesystem"}
    ' > "$record" || return 74
    backup_publish_set snapshot.json || return $?
    backup_log restic validated "$BACKUP_RECOVERY_ID" >&3
}

restic_finish() {
    local status=$1
    trap - EXIT
    trap '' INT TERM HUP
    restic_stop_operation
    if ! backup_cleanup_stage; then
        printf 'job=restic operation=%s event=cleanup_failed\n' "$operation" >&3
        if (( status == 0 )); then status=74; fi
    fi
    if (( status != 0 )); then
        printf 'job=restic operation=%s phase=%s event=failed status=%s\n' "$operation" "$phase" "$status" >&3
    fi
    exit "$status"
}

restic_worker() {
    restic_paths && restic_layout || return 64
    backup_begin_set "$LR_STAGE_ROOT" || return 74
    phase=version
    restic_run "$LR_PROBE_SECONDS" version > "$BACKUP_STAGE_DIR/result" || return $?
    [[ $(<"$BACKUP_STAGE_DIR/result") == 'restic 0.16.4 '* ]] || return 64
    phase=authentication
    restic_authenticate || return $?
    restic_paths || return 64
    "$1"
}

restic_locked() {
    # These locals are shared via Bash's dynamic scope with the worker and traps.
    local phase=preflight operation_pid= starting=false interrupted=0 status=0
    local _backup_stage= _backup_stage_owner= _backup_stage_identity=
    local BACKUP_STAGE_DIR= BACKUP_RECOVERY_ID=
    trap 'restic_finish "$?"' EXIT
    trap 'restic_signal 130' INT
    trap 'restic_signal 143' TERM
    trap 'restic_signal 129' HUP
    restic_worker "$1" || status=$?
    restic_finish "$status"
}

restic_settings() {
    local value tool
    for value in "${LR_PROBE_SECONDS-}" "${LR_REPOSITORY_ID-}" "${LR_REPOSITORY_MOUNT-}" \
        "${LR_REPOSITORY_DEVICE-}" "${LR_REPOSITORY-}" "${LR_CREDENTIAL_FILE-}" \
        "${LR_LOCK_FILE-}" "${LR_STAGE_ROOT-}"; do
        [[ -n $value ]] || return 1
    done
    [[ $LR_PROBE_SECONDS =~ ^[1-9][0-9]{0,4}$ && $LR_REPOSITORY_ID =~ ^[a-f0-9]{64}$ ]] || return 1
    if [[ $operation == backup ]]; then
        [[ -n ${LR_SOURCE-} && -n ${LR_SOURCE_MOUNT-} && -n ${LR_SOURCE_DEVICE-} &&
            -n ${LR_STATUS_ROOT-} && ${LR_SNAPSHOT_HOST-} =~ ^[a-zA-Z0-9][a-zA-Z0-9._-]*$ &&
            ${LR_BACKUP_SECONDS-} =~ ^[1-9][0-9]{0,5}$ && ${LR_MIN_FREE_BYTES-} =~ ^[1-9][0-9]{0,15}$ ]] || return 1
    else
        [[ ${LR_MAINTENANCE_SECONDS-} =~ ^[1-9][0-9]{0,5}$ ]] || return 1
    fi
    for tool in awk cmp date df dirname env find findmnt flock jq mkdir mktemp mv ps realpath rm rmdir sha256sum sleep stat timeout; do
        command -v "$tool" >/dev/null || return 1
    done
    restic_bin=$(type -P restic) && [[ $restic_bin == /* && -x $restic_bin ]] || return 1
    restic_path "$LR_REPOSITORY_MOUNT" || [[ $LR_REPOSITORY_MOUNT == / ]] || return 1
    if [[ $operation == backup ]]; then
        restic_path "$LR_SOURCE_MOUNT" || [[ $LR_SOURCE_MOUNT == / ]] || return 1
    fi
}

restic_main() {
    local operation=$1 callback=$2 restic_bin lock_fd identity status=0
    local owner_pid=$BASHPID
    local -A path_identity=()
    local script_dir
    umask 077
    export LC_ALL=C
    exec 3>&2 2>/dev/null
    script_dir=$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P) || return 64
    # shellcheck source=scripts/backups/lib/backup-common.sh
    source "$script_dir/lib/backup-common.sh" || return 64

    if ! restic_settings || ! restic_paths; then
        printf 'job=restic operation=%s phase=preflight event=failed status=64\n' "$operation" >&3
        return 64
    fi

    # Use the shared flock protocol directly so the scheduler's PID owns
    # both the lock and the cancellation handler. Do not create or replace it.
    exec {lock_fd}<"$LR_LOCK_FILE" || return 64
    identity=$(restic_probe stat -Lc '%d:%i' -- "/proc/$owner_pid/fd/$lock_fd") || return 64
    [[ ${path_identity[$LR_LOCK_FILE]} == "$identity:"* ]] || return 64
    flock -n -E 73 "$lock_fd" || status=$?
    case $status in
        0) restic_locked "$callback" ;;
        73) backup_log restic lock_contended >&3; return 73 ;;
        *) backup_log restic backup_failed >&3; return 74 ;;
    esac
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    if (( $# != 0 )); then
        printf 'Usage: backup-restic.sh\n' >&2
        exit 64
    fi
    restic_main backup restic_backup_capture
fi
