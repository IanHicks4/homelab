#!/usr/bin/env bash
# Source from either Restic test entry point.
set -euo pipefail
umask 077

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
pass() { printf 'PASS: %s\n' "$*"; }

# Check tools before creating fixtures or printing test results. Restic itself
# is optional because the mandatory suites also exercise the synthetic backend.
for tool in awk bash cat chmod cmp cp date df dirname env find findmnt flock jq ln mkdir \
    mktemp mv ps realpath rg rm rmdir sha256sum sleep stat timeout wc; do
    command -v "$tool" >/dev/null || fail "missing required test command: $tool"
done

test_dir=$(cd -P -- "$(dirname -- "${BASH_SOURCE[1]}")" && pwd -P)
repo_dir=$(cd -P -- "$test_dir/../.." && pwd -P)
real_findmnt=$(type -P findmnt)
real_restic=$(type -P restic || :)
test_root=$(mktemp -d /tmp/homelab-restic.XXXXXXXX)
test_root_identity=$(stat -c '%d:%i' -- "$test_root")
readonly test_root test_root_identity
test_pid=

cleanup_restic_test() {
    local status=$?
    if [[ -n $test_pid ]]; then
        kill -TERM "$test_pid" 2>/dev/null || :
        wait "$test_pid" 2>/dev/null || :
    fi
    if [[ ! $test_root =~ ^/tmp/homelab-restic\.[A-Za-z0-9]{8}$ || ! -O $test_root ||
          ! -d $test_root || -L $test_root || $(stat -c '%d:%i' -- "$test_root") != "$test_root_identity" ]]; then
        fail 'refusing cleanup outside the owned fixture directory'
    fi
    rm -rf --one-file-system -- "$test_root" || fail 'could not remove disposable Restic fixture'
    return "$status"
}
trap cleanup_restic_test EXIT

mkdir "$test_root"/{bin,repo,source,runtime,stage,status,control}
mkdir "$test_root"/repo/{data,index,keys,locks,snapshots}
printf 'synthetic config\n' > "$test_root/repo/config"
printf 'historical fixture\n' > "$test_root/repo/snapshots/prior"
printf 'initial version\n' > "$test_root/source/private-filename.fixture"
printf 'sensitive-%s\n' "${test_root##*/}" > "$test_root/runtime/credential"
: > "$test_root/runtime/repository.lock"
chmod 400 "$test_root/runtime/credential" "$test_root/repo/config" "$test_root/repo/snapshots/prior"
prior_digest=$(sha256sum < "$test_root/repo/snapshots/prior")
printf -v repo_id '%064x' 1
printf -v old_id '%064x' 2
printf -v snapshot_id '%064x' 3
printf '%s\n' "$repo_id" > "$test_root/control/repo-id"

cp "$test_dir/fixtures/restic-mock" "$test_root/bin/restic"
cat > "$test_root/bin/findmnt" <<'MOCK'
#!/usr/bin/env bash
root=${0%/bin/*}
case "$*" in
    '--kernel --noheadings --raw --output TARGET')
        printf '/\n'
        if [[ -f $root/control/nested ]]; then cat "$root/control/nested"; fi ;;
    '--kernel --target '*)
        device=/dev/synthetic
        if [[ -f $root/control/source-swapped && $3 == "$root/source" ]]; then device=/dev/unexpected; fi
        printf '1 / ext4 %s /\n' "$device" ;;
    *) exit 99 ;;
esac
MOCK
cat > "$test_root/bin/stat" <<'MOCK'
#!/usr/bin/env bash
# User namespaces can present system ancestors as overflow UID 65534.
# Normalize only / and /tmp in this harness. Fixture modes and owners are real.
if [[ $* == '-c %u %a -- /' || $* == '-c %u %a -- /tmp' ]]; then
    read -r uid mode < <(/usr/bin/stat "$@")
    if [[ $uid == 65534 ]]; then uid=0; fi
    printf '%s %s\n' "$uid" "$mode"
else
    exec /usr/bin/stat "$@"
fi
MOCK
cat > "$test_root/bin/df" <<'MOCK'
#!/usr/bin/env bash
root=${0%/bin/*}
printf 'Avail\n'
if [[ -f $root/control/full ]]; then printf '1\n'; else printf '100000000000\n'; fi
MOCK
chmod 700 "$test_root/bin/"*
export PATH="$test_root/bin:$PATH"
export LR_REPOSITORY="$test_root/repo" LR_REPOSITORY_ID="$repo_id"
export LR_REPOSITORY_MOUNT=/ LR_REPOSITORY_DEVICE=/dev/synthetic
export LR_CREDENTIAL_FILE="$test_root/runtime/credential" LR_LOCK_FILE="$test_root/runtime/repository.lock"
export LR_STAGE_ROOT="$test_root/stage" LR_STATUS_ROOT="$test_root/status"
export LR_PROBE_SECONDS=5 LR_BACKUP_SECONDS=12 LR_MAINTENANCE_SECONDS=12 LR_MIN_FREE_BYTES=1073741824
export LR_SOURCE="$test_root/source" LR_SOURCE_MOUNT=/ LR_SOURCE_DEVICE=/dev/synthetic
export LR_SNAPSHOT_HOST=synthetic-host
backup=$repo_dir/scripts/backups/backup-restic.sh
maintain=$repo_dir/scripts/backups/maintain-restic.sh
output=$test_root/control/stderr
stdout=$test_root/control/stdout
calls=$test_root/control/calls

expect_status() {
    local expected=$1 actual=0
    shift
    "$@" > "$stdout" 2> "$output" || actual=$?
    [[ $actual == "$expected" ]] || { cat "$output" >&2; fail "expected exit $expected, got $actual"; }
}

no_record() {
    local entry
    entry=$(find "$LR_STATUS_ROOT" -mindepth 1 -print -quit) || fail 'could not inspect status root'
    [[ -z $entry ]] || fail 'unexpected published record'
    entry=$(find "$LR_STAGE_ROOT" -mindepth 1 -print -quit) || fail 'could not inspect scratch root'
    [[ -z $entry ]] || fail 'scratch was not cleaned'
    [[ $(sha256sum < "$LR_REPOSITORY/snapshots/prior") == "$prior_digest" ]] || fail 'historical fixture changed'
}

assert_no_match() {
    local failure=$1 status=0
    shift
    rg "$@" || status=$?
    case $status in
        0) fail "$failure" ;;
        1) return 0 ;;
        *) fail "ripgrep assertion failed to execute (exit $status)" ;;
    esac
}

assert_event() {
    local outcome=$1 record_id=${2:--}
    [[ ! -s $stdout ]] || fail 'unexpected stdout in Restic invocation'
    cmp -s -- "$output" <(printf 'job=restic outcome=%s recovery_id=%s retryable=no\n' "$outcome" "$record_id") ||
        fail "expected exactly one $outcome event on stderr with the expected recovery ID"
}

assert_private() {
    assert_no_match 'private data reached diagnostics' -Fq -e 'private-filename.fixture' \
        -e 'sensitive-' -e "$test_root" "$output" "$stdout"
}

use_real_filesystem() {
    local identity id mount fstype device fsroot
    identity=$(timeout 5s "$real_findmnt" --kernel --target "$test_root" --noheadings --raw \
        --output ID,TARGET,FSTYPE,SOURCE,FSROOT) || fail 'real findmnt failed to identify Restic fixture filesystem'
    [[ $identity != *$'\n'* ]] || fail 'ambiguous real Restic fixture mount metadata'
    read -r id mount fstype device fsroot <<< "$identity"
    [[ $id =~ ^[0-9]+$ && $mount == /* && -n $fstype && -n $device && -n $fsroot ]] ||
        fail 'malformed real Restic fixture mount metadata'
    if [[ $fstype != ext4 || $fsroot != / ]]; then
        printf 'SKIP: whole ext4 scratch mount required for Restic filesystem integration\n'
        return 1
    fi
    rm -f -- "$test_root/bin/findmnt" "$test_root/bin/df" || fail 'could not remove filesystem mocks'
    export LR_REPOSITORY_MOUNT="$mount" LR_REPOSITORY_DEVICE="$device"
    export LR_SOURCE_MOUNT="$mount" LR_SOURCE_DEVICE="$device" LR_MIN_FREE_BYTES=1
}
