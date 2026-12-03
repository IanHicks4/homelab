#!/usr/bin/env bash
# Source from either Restic test entry point.
set -euo pipefail
umask 077

test_dir=$(cd -P -- "$(dirname -- "${BASH_SOURCE[1]}")" && pwd -P)
repo_dir=$(cd -P -- "$test_dir/../.." && pwd -P)
real_restic=$(type -P restic || :)
test_root=$(mktemp -d /tmp/homelab-restic.XXXXXXXX)
test_pid=
trap '
    if [[ -n $test_pid ]]; then kill -TERM "$test_pid" 2>/dev/null || :; wait "$test_pid" 2>/dev/null || :; fi
    rm -rf -- "$test_root"
' EXIT

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
pass() { printf 'PASS: %s\n' "$*"; }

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
    '--kernel --list --noheadings --raw --output TARGET')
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
output=$test_root/control/output
calls=$test_root/control/calls

expect_status() {
    local expected=$1 actual=0
    shift
    "$@" > "$output" 2>&1 || actual=$?
    [[ $actual == "$expected" ]] || { cat "$output" >&2; fail "expected exit $expected, got $actual"; }
}

no_record() {
    [[ -z $(find "$LR_STATUS_ROOT" -mindepth 1 -print -quit) ]] || fail 'unexpected published record'
    [[ -z $(find "$LR_STAGE_ROOT" -mindepth 1 -print -quit) ]] || fail 'scratch was not cleaned'
    [[ $(sha256sum < "$LR_REPOSITORY/snapshots/prior") == "$prior_digest" ]] || fail 'historical fixture changed'
}

assert_private() {
    if rg -q "private-filename.fixture|sensitive-|$test_root" "$output"; then
        fail 'private data reached diagnostics'
    fi
}
