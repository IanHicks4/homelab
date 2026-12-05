#!/usr/bin/env bash
# shellcheck source=tests/backups/fixtures/restic-test-common.sh
source "$(dirname -- "${BASH_SOURCE[0]}")/fixtures/restic-test-common.sh"

expect_status 64 env LR_REPOSITORY_ID="$snapshot_id" "$backup"
rg -Fxq 'job=restic operation=backup phase=authentication event=failed status=64' "$output" ||
    fail 'missing authentication failure event'
expect_status 64 env LR_REPOSITORY="$test_root/absent" "$backup"
[[ ! -e $test_root/absent ]] || fail 'missing repository was created'
expect_status 64 env LR_SOURCE="$test_root/missing" "$backup"
expect_status 64 env LR_SOURCE_DEVICE=/dev/wrong "$backup"
expect_status 64 env LR_REPOSITORY_DEVICE=/dev/wrong "$backup"
expect_status 64 env LR_SOURCE="$LR_REPOSITORY/data" "$backup"
ln -s "$LR_SOURCE" "$test_root/alias"
expect_status 64 env LR_SOURCE="$test_root/alias" "$backup"
printf '%s/nested\n' "$LR_SOURCE" > "$test_root/control/nested"
expect_status 64 "$backup"
rm -f -- "$test_root/control/nested"
ln -s "$LR_SOURCE" "$LR_REPOSITORY/data/alias"
expect_status 64 "$backup"
rm -f -- "$LR_REPOSITORY/data/alias"
chmod 750 "$LR_REPOSITORY/data"
expect_status 64 "$backup"
chmod 700 "$LR_REPOSITORY/data"
pass 'mocked filesystem and repository guards (missing, wrong, overlap, nested mount and redirect)'

chmod 644 "$LR_CREDENTIAL_FILE"
expect_status 64 "$backup"
chmod 400 "$LR_CREDENTIAL_FILE"
ln "$LR_CREDENTIAL_FILE" "$test_root/hardlink"
expect_status 64 "$backup"
rm -f -- "$test_root/hardlink"
ln -s "$LR_CREDENTIAL_FILE" "$test_root/link"
expect_status 64 env LR_CREDENTIAL_FILE="$test_root/link" "$backup"
chmod 777 "$test_root/runtime"
expect_status 64 "$backup"
chmod 700 "$test_root/runtime"
ln -s "$LR_LOCK_FILE" "$test_root/lock-link"
expect_status 64 env LR_LOCK_FILE="$test_root/lock-link" "$backup"
pass 'real permission and link guards for credential and lock'

: > "$calls"
: > "$test_root/control/full"
expect_status 74 "$backup"
no_record
assert_no_match 'backup bypassed capacity floor' -q ' backup ' "$calls"
rm -f -- "$test_root/control/full"
pass 'mocked low capacity prevents backup'

for mode in failure partial missing malformed duplicate bad-scope bad-id bad-time swap; do
    printf '%s\n' "$mode" > "$test_root/control/mode"
    expected=74
    if [[ $mode == swap ]]; then expected=64; fi
    expect_status "$expected" "$backup"
    rg -q "^job=restic operation=backup phase=[a-z_]+ event=failed status=$expected$" "$output" ||
        fail 'missing structured backup failure event'
    assert_no_match 'failed backup reported publication' -Fq 'outcome=validated' "$output" "$stdout"
    assert_private
    no_record
done
rm -f -- "$test_root/control/source-swapped"
pass 'mocked backup failures, status 3, mismatched identity and late source change preserve earlier points'

printf 'child\n' > "$test_root/control/mode"
"$backup" > "$test_root/control/background" 2>&1 &
test_pid=$!
for ((attempt=0; attempt<200; attempt++)); do
    [[ ! -s $test_root/control/ready ]] || break
    sleep 0.05
done
[[ -s $test_root/control/ready ]] || fail 'mock child failed to start'
child=$(<"$test_root/control/ready")
expect_status 73 "$backup"
assert_event lock_contended
expect_status 73 "$maintain" check
assert_event lock_contended
kill -TERM "$test_pid"
for ((attempt=0; attempt<200; attempt++)); do
    [[ ! -s $test_root/control/stopping ]] || break
    sleep 0.01
done
[[ -s $test_root/control/stopping ]] || fail 'operation descendants did not receive TERM'
[[ -n $(find "$LR_STAGE_ROOT" -mindepth 1 -print -quit) ]] || fail 'stage removed during descendant shutdown'
if flock -n "$LR_LOCK_FILE" true; then fail 'lock released during descendant shutdown'; fi
status=0
wait "$test_pid" || status=$?
test_pid=
[[ $status == 143 && -s $test_root/control/stopped ]] || fail 'launcher did not wait for child cancellation'
[[ $(ps -o stat= -p "$child") =~ ^(Z.*)?$ ]] || fail 'child still running'
flock -n "$LR_LOCK_FILE" true || fail 'lock not released'
no_record
rm -f -- "$test_root/control/stopping" "$test_root/control/stopped"
expect_status 74 env LR_BACKUP_SECONDS=1 "$backup"
[[ -s $test_root/control/stopped ]] || fail 'timeout did not terminate descendant'
rg -q 'restic_status=124' "$output" || fail 'timeout did not report status'
no_record
pass 'real lock contention, TERM and timeout drain mock child processes before cleanup'

printf '#!/usr/bin/env bash\nexit 1\n' > "$test_root/bin/flock"
chmod 700 "$test_root/bin/flock"
expect_status 74 "$backup"
assert_event backup_failed
expect_status 74 "$maintain" check
assert_event backup_failed
rm -f -- "$test_root/bin/flock"
pass 'lock contention and lock failure events are delivered on stderr with their original exit codes'

rm -f -- "$test_root/control/mode"
expect_status 0 env RESTIC_REPOSITORY=/unexpected RESTIC_PASSWORD=fixture RESTIC_PASSWORD_FILE=/wrong \
    RESTIC_PASSWORD_COMMAND=false RESTIC_HOST=wrong RESTIC_CACHE_DIR=/wrong RESTIC_KEY_HINT=wrong \
    RESTIC_REPOSITORY_FILE=/wrong HTTPS_PROXY=http://unexpected.invalid "$backup"
assert_private
mapfile -t records < <(find "$LR_STATUS_ROOT" -name snapshot.json)
[[ ${#records[@]} == 1 && -d ${records[0]%/*}/.complete ]] || fail 'missing exact validated record'
record_dir=${records[0]%/*}
assert_event validated "${record_dir##*/}"
(cd "$record_dir" && sha256sum -c SHA256SUMS >/dev/null) || fail 'invalid manifest'
jq -e --arg id "$snapshot_id" --arg repo "$repo_id" '
    .snapshot_id == $id and .repository_id == $repo and .scope == "whole_source_tree" and
    .validation == {result:"validated",method:"authenticated_snapshot_metadata"} and
    .consistency == "supplemental_live_filesystem" and
    (.capture_started_at_utc <= .backup_completed_at_utc)
' "${records[0]}" >/dev/null || fail 'unexpected record metadata'
assert_no_match 'unexpected Restic command' -q '(^| )(forget|prune|init|unlock|repair|key|latest)( |$)' "$calls"
published_digest=$(sha256sum < "${records[0]}")
printf 'partial\n' > "$test_root/control/mode"
expect_status 74 "$backup"
[[ $(sha256sum < "${records[0]}") == "$published_digest" && -d ${records[0]%/*}/.complete ]] ||
    fail 'later failure changed registered recovery point'
[[ $(find "$LR_STATUS_ROOT" -type d -name .complete | wc -l) == 1 ]] ||
    fail 'later failure registered another recovery point'
pass 'isolated environment, exact-ID stderr publication and preservation after later failure'


if use_real_filesystem; then
    rm -f -- "$test_root/control/mode"
    mkdir "$test_root/status-real"
    export LR_STATUS_ROOT="$test_root/status-real"
    expect_status 0 "$backup"
    expect_status 64 env LR_SOURCE_DEVICE=/dev/wrong "$backup"
    [[ $(find "$LR_STATUS_ROOT" -type d -name .complete | wc -l) == 1 ]] ||
        fail 'real filesystem did not produce exactly one registration with mocked Restic'
    pass 'genuine ext4 mount discovery, identity validation and capacity with mocked Restic backup'
fi
