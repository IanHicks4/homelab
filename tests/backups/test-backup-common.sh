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

# Exercise the exact runtime enumeration before putting the mount mocks on PATH.
real_targets=$(backup_mount_targets 5) || fail 'real findmnt mount enumeration failed'
temp_target=$(timeout 5s findmnt --kernel --target "$temp" --noheadings --raw --output TARGET) ||
    fail 'real findmnt failed to identify the scratch filesystem'
scratch_seen=false
while IFS= read -r target; do
    [[ $target == /* ]] || fail 'real findmnt output was not one absolute path per line'
    if [[ $target == "$temp_target" ]]; then scratch_seen=true; fi
done <<< "$real_targets"
[[ $scratch_seen == true ]] || fail 'real findmnt output did not contain the scratch mount'
printf 'PASS: genuine findmnt runtime arguments and raw mount table parsing\n'

mkdir -- "$temp/mock" "$temp/share" "$temp/sets" "$temp/lock"
expect_status 75 backup_require_mount destination "$temp/share" cifs //example/backup 2
export TEST_REAL_STAT TEST_REAL_FINDMNT TEST_MOUNT_ID TEST_MOUNTINFO
TEST_REAL_STAT=$(command -v stat)
TEST_REAL_FINDMNT=$(command -v findmnt)
TEST_MOUNT_ID=$(findmnt --kernel --target "$temp/share" --uniq --noheadings --raw --output ID)
[[ $TEST_MOUNT_ID =~ ^[0-9]+$ ]] || fail 'missing real mount ID for scratch directory'
TEST_MOUNTINFO=$temp/mountinfo
mkdir -- "$temp/share/child" "$temp/covered" "$temp/reordered"
# These tables assign the real scratch mount ID to the synthetic visible mount.
# The covered case puts tmpfs above CIFS. The reordered case also exercises
# rejecting a hidden entry even if findmnt retains it after deduplication.
root_id=$((TEST_MOUNT_ID + 1))
autofs_id=$((TEST_MOUNT_ID + 2))
cifs_id=$((TEST_MOUNT_ID + 3))
printf '%s\n' \
    "$root_id 1 8:1 / / rw - ext4 /dev/synthetic rw" \
    "$autofs_id $root_id 0:1 / $temp/share rw - autofs systemd-1 rw" \
    "$TEST_MOUNT_ID $autofs_id 0:2 / $temp/share rw - cifs //example/backup rw" > "$TEST_MOUNTINFO"
for target in covered reordered; do
    {
        printf '%s\n' "$root_id 1 8:1 / / rw - ext4 /dev/synthetic rw"
        if [[ $target == reordered ]]; then
            printf '%s\n' "$TEST_MOUNT_ID $cifs_id 0:3 / $temp/$target rw - tmpfs tmpfs rw"
        fi
        printf '%s\n' "$cifs_id $root_id 0:2 / $temp/$target rw - cifs //example/backup rw"
        if [[ $target == covered ]]; then
            printf '%s\n' "$TEST_MOUNT_ID $cifs_id 0:3 / $temp/$target rw - tmpfs tmpfs rw"
        fi
    } > "$TEST_MOUNTINFO.$target"
done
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
[[ $* == '-q -- '* && $TEST_MOUNT_STATE != unmounted ]] || exit 32
case $TEST_MOUNT_STATE:${*: -1} in
    *:*/share|table.covered:*/covered|table.reordered:*/reordered) exit 0 ;;
    *) exit 32 ;;
esac
SH
cat > "$temp/mock/findmnt" <<'SH'
#!/usr/bin/env bash
if [[ $* == '--kernel --noheadings --raw --output TARGET' ]]; then
    case $TEST_MOUNT_STATE in
        empty_table) exit 0 ;;
        *) exit 1 ;;
    esac
fi
case $TEST_MOUNT_STATE in
    table) exec "$TEST_REAL_FINDMNT" --tab-file "$TEST_MOUNTINFO" "$@" ;;
    table.*) exec "$TEST_REAL_FINDMNT" --tab-file "$TEST_MOUNTINFO.${TEST_MOUNT_STATE#table.}" "$@" ;;
esac
[[ $# == 8 && $1 == --kernel && $2 == --target && $3 == */share/. && $4 == --uniq &&
   $5 == --noheadings && $6 == --raw && $7 == --output && $8 == ID,FSTYPE,SOURCE ]] || exit 99
case $TEST_MOUNT_STATE in
    cifs) identity='cifs //example/backup' ;;
    wrong_source) identity='cifs //example/other' ;;
    wrong_type) identity='ext4 //example/backup' ;;
    autofs) identity='autofs systemd-1' ;;
    ext4) identity='ext4 /dev/synthetic' ;;
    ambiguous) identity=$'autofs systemd-1\n123 cifs //example/backup' ;;
    *) exit 1 ;;
esac
printf '%s %s\n' "$TEST_MOUNT_ID" "$identity"
SH
chmod +x -- "$temp/mock/"*
export PATH="$temp/mock:$PATH"

mount_status() {
    TEST_MOUNT_STATE=$2 expect_status "$1" backup_require_mount destination \
        "$temp/share" cifs //example/backup "${3:-2}"
}

mount_status 0 table
for state in covered reordered; do
    TEST_MOUNT_STATE=table.$state expect_status 64 backup_require_mount destination \
        "$temp/$state" cifs //example/backup 2
done
temp_target=$("$TEST_REAL_FINDMNT" --kernel --target "$temp/share/child" --noheadings --raw --output TARGET \
    --tab-file "$TEST_MOUNTINFO")
[[ $temp_target == "$temp/share"$'\n'"$temp/share" ]] || fail 'fixture did not exercise stacked child lookup'
temp_target=$("$TEST_REAL_FINDMNT" --kernel --target "$temp/share/child" --uniq --noheadings --raw --output TARGET \
    --tab-file "$TEST_MOUNTINFO")
[[ $temp_target == "$temp/share" ]] || fail 'stacked child lookup did not resolve one target'
printf 'PASS: genuine findmnt on synthetic CIFS/autofs and overmount tables\n'

expect_status 64 backup_mount_targets 5
TEST_MOUNT_STATE=empty_table expect_status 64 backup_mount_targets 5
mount_status 0 cifs
mount_status 64 wrong_source
mount_status 64 wrong_type
mount_status 75 autofs
mount_status 75 unavailable
mount_status 75 stalled 1
mount_status 75 unmounted
mount_status 64 ambiguous
TEST_MOUNT_STATE=ext4 expect_status 0 backup_require_mount source "$temp/share" ext4 /dev/synthetic
TEST_MOUNT_STATE=ext4 expect_status 64 backup_require_mount source "$temp/share" ext4 /dev/wrong
TEST_MOUNT_STATE=unavailable expect_status 64 backup_require_mount source "$temp/share" ext4 /dev/synthetic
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
gzip -c </dev/null > "$temp/empty-payload.gz"
cat -- "$temp/empty-payload.gz" "$temp/empty-payload.gz" > "$temp/all-empty.gz"
cat -- "$temp/empty-payload.gz" "$temp/valid.gz" > "$temp/concatenated.gz"
tar -czf "$temp/valid.tar.gz" -C "$temp" source
printf 'not a stream\n' > "$temp/corrupt.gz"
cp -- "$temp/concatenated.gz" "$temp/truncated-member.gz"
truncate -s -1 -- "$temp/truncated-member.gz"
gzip -c -- "$temp/source" > "$temp/not-tar.tar.gz"
touch -- "$temp/empty"
expect_status 74 backup_validate_artifact "$temp/missing"
expect_status 74 backup_validate_artifact "$temp/empty"
expect_status 0 backup_validate_artifact "$temp/valid.gz"
expect_status 0 backup_validate_artifact "$temp/concatenated.gz"
expect_status 0 backup_validate_artifact "$temp/valid.tar.gz"
expect_status 0 gzip -t -- "$temp/empty-payload.gz"
expect_status 74 backup_validate_artifact "$temp/empty-payload.gz"
expect_status 74 backup_validate_artifact "$temp/all-empty.gz"
expect_status 74 backup_validate_artifact "$temp/truncated-member.gz"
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

post_move_failure() (
    local fault=$1 final
    mv() {
        local target=${*: -1}
        if [[ $fault == copied_directory ]]; then
            local source=${@: -2:1}
            cp -a -- "$source" "$target" &&
                rm -- "$source/db.gz" "$source/SHA256SUMS" &&
                rmdir -- "$source"
            return "$?"
        fi
        command mv "$@" || return "$?"
        case $fault in
            missing_artifact) rm -- "$target/db.gz" ;;
            changed_artifact) printf 'changed\n' > "$target/db.gz" ;;
            rewritten_manifest)
                (
                    cd -- "$target" &&
                        printf 'changed\n' | gzip > db.gz &&
                        sha256sum -- db.gz > SHA256SUMS
                )
                ;;
            marker_failure) ;;
        esac
    }
    mkdir() {
        if [[ $fault == marker_failure && ${*: -1} == */.complete ]]; then
            touch -- "$temp/marker-attempted" || return "$?"
            return 1
        fi
        command mkdir "$@"
    }

    expect_status 0 backup_begin_set "$temp/sets"
    final=$temp/sets/$BACKUP_RECOVERY_ID
    cp -- "$temp/valid.gz" "$BACKUP_STAGE_DIR/db.gz"
    expect_status 0 backup_write_manifest "$BACKUP_STAGE_DIR" db.gz
    expect_status 0 backup_verify_manifest "$BACKUP_STAGE_DIR" db.gz
    expect_status 74 backup_publish_set db.gz
    [[ ! -e $BACKUP_STAGE_DIR && -d $final && ! -e $final/.complete ]] ||
        fail "post-move failure did not leave an unmarked final set"
    case $fault in
        marker_failure)
            [[ -f $temp/marker-attempted ]] || fail "marker failure was not exercised"
            expect_status 0 backup_verify_manifest "$final" db.gz
            ;;
        copied_directory|rewritten_manifest) expect_status 0 backup_verify_manifest "$final" db.gz ;;
        *) expect_status 74 backup_verify_manifest "$final" db.gz ;;
    esac
    expect_status 0 backup_cleanup_stage
    [[ -d $final && ! -e $final/.complete && -d $temp/sets/$first/.complete ]] ||
        fail "cleanup damaged a final recovery set"
    expect_status 0 backup_verify_manifest "$temp/sets/$first" db.gz files.tar.gz
)

post_move_failure missing_artifact
post_move_failure changed_artifact
post_move_failure copied_directory
post_move_failure rewritten_manifest
post_move_failure marker_failure
printf 'PASS: post-move artifact verification and completion marker failure\n'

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

synthetic_capture() {
    gzip -c -- "$temp/source" > "$1/db.gz" || return "$?"
    # A failed producer can leave a well-formed first artifact behind.
    [[ $2 != fail_capture ]] || return 42
    tar -czf "$1/files.tar.gz" -C "$temp" source
}

synthetic_backup() {
    trap 'status=$?; if ! backup_cleanup_stage && (( status == 0 )); then status=74; fi; exit "$status"' EXIT
    backup_require_mount destination "$temp/share" cifs //example/backup || return "$?"
    backup_require_source file "$temp/source" || return "$?"
    backup_begin_set "$temp/job-sets" || return "$?"

    if ! synthetic_capture "$BACKUP_STAGE_DIR" "$1"; then
        backup_log synthetic-job backup_failed "$BACKUP_RECOVERY_ID"
        return 74
    fi
    backup_publish_set db.gz files.tar.gz || return "$?"
    backup_log synthetic-job validated "$BACKUP_RECOVERY_ID"
}

mkdir -- "$temp/job-sets"
job_lock=$temp/lock/synthetic-job.lock
expect_status 0 backup_with_lock "$job_lock" synthetic_backup success 2>"$temp/job-success.log"
successful_id=$(ls -A -- "$temp/job-sets")
[[ $(<"$temp/job-success.log") == "job=synthetic-job outcome=validated recovery_id=$successful_id retryable=no" ]] ||
    fail "synthetic job did not report a validated set"
[[ -d $temp/job-sets/$successful_id/.complete ]] || fail "synthetic job left no completed set"
expect_status 0 backup_with_lock "$job_lock" true

expect_status 74 backup_with_lock "$job_lock" synthetic_backup fail_capture 2>"$temp/job-failure.log"
[[ $(<"$temp/job-failure.log") == 'job=synthetic-job outcome=backup_failed recovery_id='*' retryable=no' ]] ||
    fail "synthetic capture failure did not report a terminal outcome"
expect_status 0 backup_with_lock "$job_lock" true
[[ $(ls -A -- "$temp/job-sets") == "$successful_id" &&
    -d $temp/job-sets/$successful_id/.complete ]] ||
    fail "failed synthetic job left artifacts or damaged the previous set"
expect_status 0 backup_verify_manifest "$temp/job-sets/$successful_id" db.gz files.tar.gz
printf 'PASS: synthetic orchestration, capture failure, cleanup and lock release\n'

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
