#!/usr/bin/env bash
set -uo pipefail

case ${1-} in
    check|check-data|retention) ;;
    *) set -- ;;
esac
if (( $# != 1 )); then
    printf 'Usage: maintain-restic.sh {check|check-data|retention}\n' >&2
    exit 64
fi

script_dir=$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P) || exit 64
# shellcheck source=scripts/backups/backup-restic.sh
source "$script_dir/backup-restic.sh"

restic_retention() {
    local result=$BACKUP_STAGE_DIR/result inventory=$BACKUP_STAGE_DIR/inventory
    local daily counts retained candidates
    local -a reports=()
    restic_run "$LR_MAINTENANCE_SECONDS" --json snapshots > "$result" || return $?
    jq -es '
        def ids: map(.id | strings | select(length == 64 and test("^[0-9a-f]{64}$")));
        select(length == 1) | .[0] | (. // []) | arrays |
        ids as $ids | select(length == ($ids | unique | length)) | $ids | sort
    ' "$result" > "$inventory" || return 74
    for daily in 7 14; do
        restic_paths || return 64
        restic_run "$LR_MAINTENANCE_SECONDS" --json forget --dry-run --group-by host,paths \
            --keep-daily "$daily" --keep-weekly 4 --keep-monthly 6 > "$result" || return $?
        counts=$(jq -ers --slurpfile inventory "$inventory" '
            def list: if . == null then [] else . end;
            def ids($key): map(.[$key] | list | map(.id)) | add // [];
            if length == 0 then [] else select(length == 1) | .[0] end |
            arrays |
            select(all(.[]; has("keep") and has("remove") and
                ([.keep, .remove] | all(.[]; (list | type) == "array")))) |
            ids("keep") as $keep | ids("remove") as $remove |
            select(($keep + $remove | sort) == $inventory[0]) |
            [($keep | length), ($remove | length)] | @tsv
        ' "$result") || return 74
        read -r retained candidates <<< "$counts"
        [[ $retained =~ ^[0-9]+$ && $candidates =~ ^[0-9]+$ ]] || return 74
        reports+=("daily=$daily retained=$retained removal_candidates=$candidates")
    done
    restic_paths || return 64
    restic_authenticate || return $?
    for counts in "${reports[@]}"; do
        printf 'job=restic operation=retention event=completed dry_run=yes weekly=4 monthly=6 %s\n' "$counts" >&3
    done
}

restic_maintain() {
    phase=$operation
    case $operation in
        check) restic_run "$LR_MAINTENANCE_SECONDS" check >/dev/null || return $? ;;
        check-data) restic_run "$LR_MAINTENANCE_SECONDS" check --read-data >/dev/null || return $? ;;
        retention) restic_retention; return $? ;;
    esac
    restic_paths || return 64
    restic_authenticate || return $?
    printf 'job=restic operation=%s event=completed\n' "$operation" >&3
}

restic_main "$1" restic_maintain
