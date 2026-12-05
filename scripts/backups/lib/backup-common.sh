#!/usr/bin/env bash
# Source this file. See docs/homelab-v2/backup-engineering.md for the contract.

backup_require_mount() {
    local role=${1-} path=${2-} type=${3-} source=${4-}
    local seconds=${5:-10} status tool

    [[ $role == source || $role == destination ]] || return 64
    [[ $path == /* && -n $type && $type != autofs && -n $source &&
        $seconds =~ ^[1-9][0-9]*$ ]] || return 64
    for tool in timeout stat mountpoint findmnt; do
        command -v "$tool" >/dev/null || return 64
    done

    # Resolve path/. before consulting the kernel mount table to trigger automounts.
    if timeout --kill-after=2s "${seconds}s" bash -c '
        path=$1
        stat -- "$path/." >/dev/null || exit 75
        mountpoint -q -- "$path" || exit 75
        identity=$(findmnt --kernel --target "$path/." --uniq --noheadings --raw \
            --output ID,FSTYPE,SOURCE) || exit 75
        [[ $identity != *[[:cntrl:]]* ]] || exit 64
        # Match the visible mount, even if the table retained a hidden entry.
        exec {mount_fd}< "$path/." || exit 75
        mount_id=
        while read -r field value; do
            if [[ $field == mnt_id: ]]; then mount_id=$value; break; fi
        done < "/proc/self/fdinfo/$mount_fd"
        [[ $mount_id =~ ^[0-9]+$ ]] || exit 64
        [[ $identity == "$mount_id autofs "* ]] && exit 75
        [[ $identity == "$mount_id $2 $3" ]] || exit 64
        [[ -d $path && -r $path && -x $path ]] || exit 75
        if [[ $4 == destination && ! -w $path ]]; then exit 75; fi
    ' bash "$path" "$type" "$source" "$role" 2>/dev/null; then
        return 0
    else
        status=$?
    fi
    if [[ $role == destination ]]; then
        case $status in
            75|124|137) return 75 ;;
        esac
    fi
    return 64
}

backup_mount_targets() {
    local seconds=${1:-10} targets
    [[ $seconds =~ ^[1-9][0-9]*$ ]] || return 64
    # Raw output already lists one target per line. util-linux 2.39.3
    # rejects an explicit --list in combination with --raw.
    targets=$(timeout --kill-after=2s "${seconds}s" findmnt --kernel --noheadings --raw --output TARGET) ||
        return 64
    [[ -n $targets ]] || return 64
    printf '%s\n' "$targets"
}

backup_require_source() {
    local kind=${1-} path=${2-}
    [[ $path == /* && -r $path ]] || return 64
    case $kind in
        file) [[ -f $path ]] || return 64 ;;
        directory) [[ -d $path && -x $path ]] || return 64 ;;
        *) return 64 ;;
    esac
}

backup_with_lock() (
    local lock=${1-} fd status
    [[ $lock == /* && $# -ge 2 ]] || return 64
    shift
    # A trusted local directory and a stable filename per job are required.
    umask 077
    exec {fd}>>"$lock" || return 64
    if flock -n -E 73 "$fd"; then
        "$@"
    else
        status=$?
        [[ $status == 73 ]] && return 73
        return 74
    fi
)

backup_begin_set() {
    local root=${1-} stamp stage identity
    [[ $root == /* && -z ${_backup_stage-} ]] || return 64
    root=$(cd -P -- "$root" && pwd -P) || return 74
    stamp=$(date -u +%Y%m%dT%H%M%SZ) || return 74
    stage=$(mktemp -d -- "${root%/}/.stage-$stamp-XXXXXXXXXX") || return 74

    # Remember the exact directory and process, independently of public outputs.
    identity=$(stat -Lc '%d:%i' -- "$stage") || return 74
    _backup_stage=$stage
    _backup_stage_identity=$identity
    _backup_stage_owner=$BASHPID
    BACKUP_STAGE_DIR=$stage
    BACKUP_RECOVERY_ID=${stage##*/.stage-}
}

_backup_owns_stage() {
    [[ ${_backup_stage_owner-} == "$BASHPID" && -d ${_backup_stage-} &&
        ! -L $_backup_stage ]] || return 64
    [[ $(stat -Lc '%d:%i' -- "$_backup_stage") == "$_backup_stage_identity" ]] ||
        return 64
}

backup_validate_artifact() (
    local file=${1-} bytes
    [[ -f $file && ! -L $file && -s $file && -r $file ]] || return 74
    case $file in
        *.tar.gz)
            gzip -t -- "$file" 2>/dev/null || return 74
            set -o pipefail
            # GNU tar can accept a short non-tar stream as an empty archive.
            tar -tzf "$file" 2>/dev/null | awk 'END { exit (NR == 0) }' || return 74
            ;;
        *.gz)
            set -o pipefail
            # Read every member for integrity and count actual decompressed bytes.
            bytes=$(gzip -dc -- "$file" 2>/dev/null | wc -c) || return 74
            [[ $bytes =~ [1-9] ]] || return 74
            ;;
    esac
)

_backup_check_names() {
    local name LC_ALL=C
    local -A seen=()
    (( $# )) || return 64
    for name in "$@"; do
        [[ $name =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ && $name != SHA256SUMS ]] ||
            return 64
        [[ ! ${seen[$name]+present} ]] || return 64
        seen[$name]=1
    done
}

backup_write_manifest() (
    local directory=${1-} name
    [[ $# -ge 2 && $directory == /* ]] || return 64
    shift
    _backup_check_names "$@" || return 64
    cd -- "$directory" || return 74
    for name in "$@"; do
        backup_validate_artifact "$name" || return 74
    done
    umask 077
    set -o noclobber
    [[ ! -e SHA256SUMS && ! -L SHA256SUMS ]] || return 74
    sha256sum -- "$@" > SHA256SUMS || return 74
)

backup_verify_manifest() (
    local directory=${1-} name
    [[ $# -ge 2 && $directory == /* ]] || return 64
    shift
    _backup_check_names "$@" || return 64
    cd -- "$directory" || return 74
    [[ -f SHA256SUMS && ! -L SHA256SUMS ]] || return 74
    for name in "$@"; do
        [[ -f $name && ! -L $name && -s $name && -r $name ]] || return 74
    done
    # Recompute only the declared artifacts. Never resolve paths from a manifest.
    set -o pipefail
    sha256sum -- "$@" | cmp -s -- - SHA256SUMS || return 74
)

_backup_check_set_layout() (
    cd -- "$1" || return 74
    shift
    unset GLOBIGNORE
    set +f
    shopt -u failglob
    shopt -s nullglob dotglob
    local -a entries=(./*)
    (( ${#entries[@]} == $# + 1 )) || return 74
)

backup_publish_set() {
    local name final id manifest moved_manifest
    _backup_owns_stage || return 64
    _backup_check_names "$@" || return 64
    id=${_backup_stage##*/.stage-}
    final=${_backup_stage%/*}/$id
    [[ ! -e $final && ! -L $final ]] || return 74

    if [[ ! -e $_backup_stage/SHA256SUMS && ! -L $_backup_stage/SHA256SUMS ]]; then
        backup_write_manifest "$_backup_stage" "$@" || return "$?"
    else
        for name in "$@"; do
            backup_validate_artifact "$_backup_stage/$name" || return 74
        done
    fi
    backup_verify_manifest "$_backup_stage" "$@" || return "$?"
    _backup_check_set_layout "$_backup_stage" "$@" || return "$?"
    manifest=$(sha256sum < "$_backup_stage/SHA256SUMS") || return 74

    # GNU mv -n can report success when it skips an existing target.
    mv -nT -- "$_backup_stage" "$final" || return 74
    [[ ! -e $_backup_stage && ! -L $_backup_stage ]] || return 74
    # Require a same-directory rename and recheck what readers will see.
    [[ -d $final && ! -L $final ]] || return 74
    [[ $(stat -Lc '%d:%i' -- "$final") == "$_backup_stage_identity" ]] || return 74
    _backup_check_set_layout "$final" "$@" || return "$?"
    backup_verify_manifest "$final" "$@" || return "$?"
    moved_manifest=$(sha256sum < "$final/SHA256SUMS") || return 74
    [[ $moved_manifest == "$manifest" ]] || return 74
    # A failed move, verification or marker creation leaves an unmarked set.
    mkdir -- "$final/.complete" || return 74
    unset _backup_stage _backup_stage_identity _backup_stage_owner BACKUP_STAGE_DIR
    BACKUP_RECOVERY_ID=$id
}

backup_cleanup_stage() {
    (( $# == 0 )) || return 64
    [[ -n ${_backup_stage-} ]] || return 0
    # The caller may be interrupted after rename but before state is cleared.
    if [[ -e $_backup_stage || -L $_backup_stage ]]; then
        _backup_owns_stage || return 64
        (
            local item
            cd -- "$_backup_stage" || return 74
            [[ $(stat -Lc '%d:%i' -- .) == "$_backup_stage_identity" ]] || return 64
            unset GLOBIGNORE
            set +f
            shopt -u failglob
            shopt -s nullglob dotglob
            for item in ./*; do
                # Flat staging only. rm -f unlinks symlinks without following them.
                rm -f -- "$item" || return 74
            done
        ) || return "$?"
        rmdir -- "$_backup_stage" || return 74
    fi
    unset _backup_stage _backup_stage_identity _backup_stage_owner BACKUP_STAGE_DIR
}

backup_retryable() {
    [[ ${1-} == 75 ]]
}

backup_log() {
    local job=${1-} outcome=${2-} id=${3:--} retryable=no LC_ALL=C
    [[ $job =~ ^[a-z][a-z0-9_-]*$ &&
        ( $id == - || $id =~ ^[0-9]{8}T[0-9]{6}Z-[A-Za-z0-9]{10}$ ) ]] ||
        return 64
    case $outcome in
        validated|lock_contended|invalid_input|backup_failed|service_recovery_failed) ;;
        destination_unavailable) retryable=yes ;;
        *) return 64 ;;
    esac
    printf 'job=%s outcome=%s recovery_id=%s retryable=%s\n' \
        "$job" "$outcome" "$id" "$retryable" >&2
}
