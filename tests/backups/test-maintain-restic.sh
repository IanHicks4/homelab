#!/usr/bin/env bash
# shellcheck source=tests/backups/fixtures/restic-test-common.sh
source "$(dirname -- "${BASH_SOURCE[0]}")/fixtures/restic-test-common.sh"

for command in prune unlock repair forget init key snapshots backup --help; do
    expect_status 64 "$maintain" "$command"
done
expect_status 64 "$maintain"
expect_status 64 "$maintain" retention --prune
expect_status 64 "$maintain" check --read-data
[[ ! -e $calls ]] || fail 'unsupported operation reached Restic'
expect_status 64 env LR_REPOSITORY_ID="$snapshot_id" "$maintain" check
pass 'maintenance rejects unsupported operations, extra arguments and wrong repository ID'

expect_status 0 env LR_SOURCE="$LR_STAGE_ROOT" "$maintain" check
rg -q 'operation=check event=completed' "$output" || fail 'missing structural-check result'
assert_private
expect_status 0 "$maintain" check-data
rg -q 'operation=check-data event=completed' "$output" || fail 'missing full-data result'
assert_private
rg -qx 'check' "$calls" && rg -qx 'check --read-data' "$calls" || fail 'incorrect check invocation'
printf 'failure\n' > "$test_root/control/mode"
for operation in check check-data; do
    expect_status 74 "$maintain" "$operation"
    rg -q "operation=$operation phase=$operation restic_status=1" "$output" || fail 'missing sanitized failure reason'
    assert_no_match 'failed check reported completion' -q 'event=completed' "$output"
    assert_private
done
rm -f -- "$test_root/control/mode"
pass 'mocked structural and full-data check outcomes with sanitized diagnostics'

expect_status 0 "$maintain" retention
rg -q 'dry_run=yes weekly=4 monthly=6 daily=7 retained=1 removal_candidates=1' "$output" ||
    fail 'invalid baseline retention report'
rg -q 'dry_run=yes weekly=4 monthly=6 daily=14 retained=2 removal_candidates=0' "$output" ||
    fail 'invalid extended retention report'
[[ $(rg -c '^--json forget --dry-run --group-by host,paths --keep-daily (7|14) --keep-weekly 4 --keep-monthly 6$' "$calls") == 2 ]] ||
    fail 'incorrect retention invocation'
printf 'empty\n' > "$test_root/control/mode"
expect_status 0 "$maintain" retention
[[ $(rg -c 'retained=0 removal_candidates=0' "$output") == 2 ]] || fail 'invalid empty repository report'
printf 'invalid-plan\n' > "$test_root/control/mode"
expect_status 74 "$maintain" retention
assert_no_match 'missing partition reported completion' -q 'event=completed' "$output"
no_record
pass 'mocked retention dry runs reconcile both policies to inventory and preserve history'

filesystem='mocked mount discovery and capacity'
if use_real_filesystem; then
    filesystem='genuine ext4 mount discovery and capacity'
    rm -f -- "$test_root/control/mode"
    expect_status 0 "$maintain" check
    expect_status 64 env LR_REPOSITORY_DEVICE=/dev/wrong "$maintain" check
    pass 'genuine ext4 mount discovery and identity validation with mocked Restic maintenance'
fi

if [[ ! -x $real_restic || $("$real_restic" version) != 'restic 0.16.4 '* ]]; then
    printf 'SKIP: disposable real repository requires an existing Restic 0.16.4 binary\n'
    exit 0
fi

# From here onward Restic is genuine. Keep the filesystem mode selected above.
rm -f -- "$test_root/bin/restic"
ln -s "$real_restic" "$test_root/bin/restic"
mkdir "$test_root/disposable"
export LR_REPOSITORY="$test_root/disposable"
real() {
    env -i PATH="$PATH" HOME="$test_root" TMPDIR="$test_root" \
        "$real_restic" --no-cache --repo "$LR_REPOSITORY" --password-file "$LR_CREDENTIAL_FILE" "$@"
}
real init --repository-version 2 > "$output" 2>&1 || fail 'disposable init failed'
LR_REPOSITORY_ID=$(real --no-lock --json cat config | jq -er '.id')
export LR_REPOSITORY_ID
export LR_PROBE_SECONDS=30 LR_BACKUP_SECONDS=60 LR_MAINTENANCE_SECONDS=60
file=private-filename.fixture
expect_status 0 "$backup"
mapfile -t first_records < <(find "$LR_STATUS_ROOT" -name snapshot.json)
[[ ${#first_records[@]} == 1 && -d ${first_records[0]%/*}/.complete ]] || fail 'missing first real record'
record_dir=${first_records[0]%/*}
assert_event validated "${record_dir##*/}"
first=$(jq -er '.snapshot_id' "${first_records[0]}")

printf 'changed version\n' > "$LR_SOURCE/$file"
expect_status 0 "$backup"
mapfile -t real_records < <(find "$LR_STATUS_ROOT" -name snapshot.json)
[[ ${#real_records[@]} == 2 ]] || fail 'missing second real record'
for record in "${real_records[@]}"; do
    [[ $record == "${first_records[0]}" ]] && continue
    record_dir=${record%/*}
    [[ -d $record_dir/.complete ]] || fail 'second real record is incomplete'
    assert_event validated "${record_dir##*/}"
done
ids=$(jq -rs 'map(.snapshot_id) | sort' "${real_records[@]}")
second=$(jq -er --arg first "$first" '.[] | select(. != $first)' <<< "$ids")
inventory() { real --json snapshots | jq -ce 'map(.id) | sort'; }
[[ $(inventory) == "$(jq -c . <<< "$ids")" ]] || fail 'record IDs do not match real snapshots'

expect_status 64 env LR_REPOSITORY_ID="$snapshot_id" "$backup"
expect_status 0 "$maintain" check
expect_status 0 "$maintain" check-data
expect_status 0 "$maintain" retention
[[ $(rg -c 'retained=[12] removal_candidates=[01]' "$output") == 2 ]] || fail 'missing real retention counts'
[[ $(inventory) == "$(jq -c . <<< "$ids")" ]] || fail 'retention or failed backup changed inventory'

real restore "$first" --target "$test_root/restore-first" > "$output" 2>&1 || fail 'first real restore failed'
real restore "$second" --target "$test_root/restore-second" > "$output" 2>&1 || fail 'second real restore failed'
[[ $(<"$test_root/restore-first$LR_SOURCE/$file") == 'initial version' ]] || fail 'older recovery content changed'
cmp -s "$test_root/restore-second$LR_SOURCE/$file" "$LR_SOURCE/$file" || fail 'recent recovery content mismatch'
pass "Restic 0.16.4 with $filesystem: two exact stderr events and snapshots, history, both checks, dry runs and exact-ID restores"
