#!/usr/bin/env bash
set -euo pipefail

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
temp=$(mktemp -d)
worker=
cleanup_test() {
    if [[ -n $worker ]]; then
        touch -- "$temp/release"
        kill -TERM "$worker" 2>/dev/null || :
        wait "$worker" 2>/dev/null || :
    fi
    rm -rf -- "$temp"
}
trap cleanup_test EXIT

fail() {
    printf 'FAIL: %s\n' "$*" >&2
    exit 1
}

expect_status() {
    local expected=$1 actual=0
    shift
    "$@" || actual=$?
    [[ $actual == "$expected" ]] ||
        fail "expected status $expected, received $actual from $1"
}

if [[ ${1-} == --force-failure ]]; then
    expect_status 0 false
    exit 0
fi
[[ $# == 0 ]] || fail "unknown argument"

shell_flags=$-
caller_traps=$(trap -p)
caller_shopt=$(shopt -p)
# shellcheck source=scripts/backups/lib/backup-common.sh
source "$repo/scripts/backups/lib/backup-common.sh"
[[ $- == "$shell_flags" && $(trap -p) == "$caller_traps" && $(shopt -p) == "$caller_shopt" ]] ||
    fail "sourcing changed caller flags or traps"
[[ -z $(ls -A -- "$temp") ]] || fail "sourcing created files"

mkdir -- "$temp/mock" "$temp/share" "$temp/sets" "$temp/lock"
export TEST_REAL_STAT
TEST_REAL_STAT=$(command -v stat)
export TEST_MOUNT_STATE=cifs
cat > "$temp/mock/stat" <<'SH'
#!/usr/bin/env bash
if [[ ${*: -1} == */. ]]; then
    case $TEST_MOUNT_STATE in
        unavailable) exit 1 ;;
        stalled) exec sleep 30 ;;
    esac
fi
exec "$TEST_REAL_STAT" "$@"
SH
cat > "$temp/mock/mountpoint" <<'SH'
#!/usr/bin/env bash
[[ ${*: -1} == */share && $TEST_MOUNT_STATE != unmounted ]]
SH
cat > "$temp/mock/findmnt" <<'SH'
#!/usr/bin/env bash
case $TEST_MOUNT_STATE in
    cifs) printf '%s\n' 'cifs //example/backup' ;;
    wrong_source) printf '%s\n' 'cifs //example/other' ;;
    wrong_type) printf '%s\n' 'ext4 //example/backup' ;;
    autofs) printf '%s\n' 'autofs systemd-1' ;;
    unmounted) printf '%s\n' 'ext4 /dev/synthetic' ;;
    *) exit 1 ;;
esac
SH
chmod +x -- "$temp/mock/"*
export PATH="$temp/mock:$PATH"

mount_status() {
    TEST_MOUNT_STATE=$2 expect_status "$1" backup_require_mount destination \
        "$temp/share" cifs //example/backup "${3:-2}"
}

mount_status 0 cifs
mount_status 64 wrong_source
mount_status 64 wrong_type
mount_status 75 autofs
mount_status 75 unavailable
mount_status 75 stalled 1
mount_status 75 unmounted
expect_status 64 backup_require_mount source "$temp/no-source" ext4 /dev/synthetic
expect_status 64 backup_require_source file "$temp/missing"
expect_status 64 backup_require_source directory "$temp/missing"
expect_status 0 backup_require_source directory "$temp/share"
printf 'synthetic\n' > "$temp/source"
expect_status 0 backup_require_source file "$temp/source"
printf 'PASS: mount identity, unavailable and stalled destinations, required sources\n'

wait_for_file() {
    local attempt
    for ((attempt = 0; attempt < 100; attempt++)); do
        [[ ! -f $1 ]] || return 0
        sleep 0.02
    done
    fail "child did not signal readiness"
}

hold_lock() {
    touch -- "$temp/ready"
    while [[ ! -e $temp/release ]]; do sleep 0.02; done
}

lock=$temp/lock/job.lock
expect_status 0 backup_with_lock "$lock" true
backup_with_lock "$lock" hold_lock &
holder=$!
worker=$holder
wait_for_file "$temp/ready"
expect_status 73 backup_with_lock "$lock" touch "$temp/unexpected"
[[ ! -e $temp/unexpected ]] || fail "contending command ran"
expect_status 0 backup_with_lock "$temp/lock/other.lock" true
touch -- "$temp/release"
expect_status 0 wait "$holder"
worker=
expect_status 0 backup_with_lock "$lock" true
[[ -f $lock ]] || fail "lock file was removed"
printf 'PASS: lock acquisition, contention, distinct jobs and release on exit\n'

gzip -c -- "$temp/source" > "$temp/valid.gz"
tar -czf "$temp/valid.tar.gz" -C "$temp" source
printf 'not a stream\n' > "$temp/corrupt.gz"
gzip -c -- "$temp/source" > "$temp/not-tar.tar.gz"
touch -- "$temp/empty"
expect_status 74 backup_validate_artifact "$temp/missing"
expect_status 74 backup_validate_artifact "$temp/empty"
expect_status 0 backup_validate_artifact "$temp/valid.gz"
expect_status 0 backup_validate_artifact "$temp/valid.tar.gz"
expect_status 74 backup_validate_artifact "$temp/corrupt.gz"
expect_status 74 backup_validate_artifact "$temp/not-tar.tar.gz"

expect_status 0 backup_begin_set "$temp/sets"
first=$BACKUP_RECOVERY_ID
[[ $first =~ ^[0-9]{8}T[0-9]{6}Z-[A-Za-z0-9]{10}$ ]] || fail "invalid recovery ID"
cp -- "$temp/valid.gz" "$BACKUP_STAGE_DIR/db.gz"
expect_status 74 backup_publish_set db.gz files.tar.gz
[[ ! -e $temp/sets/$first ]] || fail "incomplete set was published"
cp -- "$temp/valid.tar.gz" "$BACKUP_STAGE_DIR/files.tar.gz"
expect_status 0 backup_write_manifest "$BACKUP_STAGE_DIR" db.gz files.tar.gz
expect_status 0 backup_verify_manifest "$BACKUP_STAGE_DIR" db.gz files.tar.gz
printf 'different synthetic data\n' | gzip > "$BACKUP_STAGE_DIR/db.gz"
expect_status 74 backup_verify_manifest "$BACKUP_STAGE_DIR" db.gz files.tar.gz
expect_status 74 backup_publish_set db.gz files.tar.gz
[[ ! -e $temp/sets/$first ]] || fail "checksum failure was published"
cp -- "$temp/valid.gz" "$BACKUP_STAGE_DIR/db.gz"
expect_status 0 backup_publish_set db.gz files.tar.gz
[[ -d $temp/sets/$first/.complete ]] || fail "missing completion marker"
expect_status 0 backup_verify_manifest "$temp/sets/$first" db.gz files.tar.gz
expect_status 0 backup_cleanup_stage
printf 'PASS: artifact checks, corrupt archives, checksum mismatch and complete-set publication\n'

# Fix the clock for subsequent IDs to prove uniqueness within the same second.
cat > "$temp/mock/date" <<'SH'
#!/usr/bin/env bash
printf '20261203T010203Z\n'
SH
chmod +x -- "$temp/mock/date"
expect_status 0 backup_begin_set "$temp/sets"
second=$BACKUP_RECOVERY_ID
cp -- "$temp/valid.gz" "$BACKUP_STAGE_DIR/db.gz"
touch -- "$BACKUP_STAGE_DIR/.complete"
expect_status 74 backup_publish_set db.gz
[[ ! -e $temp/sets/$second ]] || fail "unexpected staging entry was published"
rm -- "$BACKUP_STAGE_DIR/.complete"
expect_status 0 backup_publish_set db.gz
expect_status 0 backup_begin_set "$temp/sets"
third=$BACKUP_RECOVERY_ID
[[ ${second%-*} == "${third%-*}" && $second != "$third" ]] ||
    fail "same-second recovery IDs collided"
cp -- "$temp/valid.gz" "$BACKUP_STAGE_DIR/db.gz"
expect_status 0 backup_publish_set db.gz
[[ -d $temp/sets/$second/.complete && -d $temp/sets/$third/.complete ]] ||
    fail "same-second publication lost a set"

# Simulate a replay of an owned stage under an already published ID.
expect_status 0 backup_begin_set "$temp/sets"
mv -- "$BACKUP_STAGE_DIR" "$temp/sets/.stage-$second"
_backup_stage=$temp/sets/.stage-$second
BACKUP_STAGE_DIR=$_backup_stage
printf 'replacement\n' | gzip > "$BACKUP_STAGE_DIR/db.gz"
expect_status 74 backup_publish_set db.gz
expect_status 0 backup_cleanup_stage
expect_status 0 cmp "$temp/valid.gz" "$temp/sets/$second/db.gz"

expect_status 74 backup_begin_set "$temp/missing-root" 2>/dev/null
expect_status 0 backup_begin_set "$temp/sets"
failed=$BACKUP_RECOVERY_ID
cp -- "$temp/valid.gz" "$BACKUP_STAGE_DIR/db.gz"
# Simulate a move that writes the destination and then reports failure.
cat > "$temp/mock/mv" <<'SH'
#!/usr/bin/env bash
mkdir -- "${*: -1}" || exit 1
touch -- "${*: -1}/partial"
exit 1
SH
chmod +x -- "$temp/mock/mv"
hash -r
expect_status 74 backup_publish_set db.gz
rm -- "$temp/mock/mv"
hash -r
[[ -e $temp/sets/$failed/partial && ! -e $temp/sets/$failed/.complete ]] ||
    fail "failed publication appeared complete"
expect_status 0 backup_cleanup_stage
expect_status 0 backup_verify_manifest "$temp/sets/$first" db.gz files.tar.gz
[[ -d $temp/sets/$first/.complete ]] || fail "prior set was damaged"
printf 'PASS: same-second IDs, no replacement and preservation after failed staging/publication\n'

interrupted_job() {
    trap 'exit 143' TERM
    trap 'status=$?; backup_cleanup_stage || :; exit "$status"' EXIT
    expect_status 0 backup_begin_set "$temp/sets"
    printf '%s\n' "$BACKUP_RECOVERY_ID" > "$temp/interrupted-id"
    printf 'partial\n' > "$BACKUP_STAGE_DIR/db.gz"
    touch -- "$temp/interrupted-ready"
    while :; do sleep 0.02; done
}

interrupted_job &
child=$!
worker=$child
wait_for_file "$temp/interrupted-ready"
kill -TERM "$child"
expect_status 143 wait "$child"
worker=
interrupted=$(<"$temp/interrupted-id")
[[ ! -e $temp/sets/$interrupted && ! -e $temp/sets/.stage-$interrupted ]] ||
    fail "interruption published a set or skipped caller cleanup"

expect_status 0 backup_begin_set "$temp/sets"
stage=$BACKUP_STAGE_DIR
ln -s -- "$temp/sets/$first" "$stage/outside"
BACKUP_STAGE_DIR=$temp/sets/$first
expect_status 64 backup_cleanup_stage "$temp/sets/$first"
expect_status 0 backup_cleanup_stage
[[ ! -e $stage && -d $temp/sets/$first/.complete ]] ||
    fail "cleanup escaped owned staging directory"
expect_status 0 backup_begin_set "$temp/sets"
stage=$BACKUP_STAGE_DIR
mv -- "$stage" "$stage.original"
ln -s -- "$temp/sets/$first" "$stage"
expect_status 64 backup_cleanup_stage
[[ -d $temp/sets/$first/.complete ]] || fail "cleanup followed a substituted stage"
rm -- "$stage"
mv -- "$stage.original" "$stage"
expect_status 0 backup_cleanup_stage
printf 'PASS: interrupted execution and scoped cleanup\n'

expect_status 0 backup_retryable 75
for status in 0 64 70 73 74 143; do
    expect_status 1 backup_retryable "$status"
done
for outcome in validated destination_unavailable lock_contended invalid_input backup_failed service_recovery_failed; do
    log=$(backup_log synthetic "$outcome" "$first" 2>&1)
    retryable=no
    [[ $outcome != destination_unavailable ]] || retryable=yes
    [[ $log == "job=synthetic outcome=$outcome recovery_id=$first retryable=$retryable" ]] ||
        fail "wrong structured outcome for $outcome"
done
expect_status 64 backup_log 'invalid job' backup_failed
if diagnostic=$(bash "${BASH_SOURCE[0]}" --force-failure 2>&1); then
    fail "an intentional failed assertion returned success"
else
    [[ $? == 1 && $diagnostic == 'FAIL: expected status 0, received 1 from false' ]] ||
        fail "intentional failure did not produce the expected assertion diagnostic"
fi
printf 'PASS: retry classification, structured outcomes and nonzero assertion failure\n'
