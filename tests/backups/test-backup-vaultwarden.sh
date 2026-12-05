#!/usr/bin/env bash
set -euo pipefail
umask 077

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)
script=$repo/scripts/backups/backup-vault.sh
temp=$(mktemp -d)
worker=
cleanup() {
    if [[ -n $worker ]]; then
        kill -TERM "$worker" 2>/dev/null || :
        wait "$worker" 2>/dev/null || :
    fi
    chmod u+w -- "$temp/local/data/attachments" "$temp/attachments" \
        "$temp/restore/data/attachments" 2>/dev/null || :
    rm -rf -- "$temp"
}
trap cleanup EXIT

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

expect_status() {
    local expected=$1 actual=0
    shift
    "$@" || actual=$?
    [[ $actual == "$expected" ]] || fail "expected status $expected, got $actual"
}

export MOCK=$temp/mock TEST_MODE=ok REAL_CP REAL_MV
TEST_MOUNT_ID=$(findmnt --kernel --target "$temp" --uniq --noheadings --raw --output ID)
export TEST_MOUNT_ID
REAL_CP=$(command -v cp)
REAL_MV=$(command -v mv)
mkdir -- "$MOCK" "$temp/bin"
export PATH="$temp/bin:$PATH"
export VW_CONTAINER=synthetic-vault
export VW_SOURCE_MOUNT=$temp/local VW_SOURCE_FSTYPE=ext4 VW_SOURCE_DEVICE=/dev/synthetic
export VW_DEST_MOUNT=$temp/share VW_DEST_SOURCE=//synthetic/backup
export VW_DATA_DIR=$VW_SOURCE_MOUNT/data VW_COMPOSE_FILE=$VW_SOURCE_MOUNT/compose.yaml
export VW_ENV_FILE=$VW_SOURCE_MOUNT/.env VW_LOCAL_STAGE_ROOT=$VW_SOURCE_MOUNT/staging
export VW_DOCKER_SOCKET=$VW_SOURCE_MOUNT/mock.sock VW_DEST_ROOT=$VW_DEST_MOUNT/recovery-sets
mkdir -p -- "$VW_DATA_DIR" "$VW_LOCAL_STAGE_ROOT" "$VW_DEST_ROOT" "$VW_DEST_MOUNT/archive" "$VW_DEST_MOUNT/data"
printf 'protected historical archive\n' > "$VW_DEST_MOUNT/archive/historical.tar.gz"
printf 'protected historical mirror\n' > "$VW_DEST_MOUNT/data/history"

cat > "$temp/bin/docker" <<'SH'
#!/usr/bin/env bash
set -eu

interrupt_worker() {
    local signal=$1
    local -a controls=("$VW_LOCAL_STAGE_ROOT"/.control-*/worker)
    [[ ${#controls[@]} == 1 ]] || exit 92
    printf 'signal:%s\n' "$signal" >> "$MOCK/actions"
    kill "-$signal" "$(<"${controls[0]}")"
}

[[ $1 == --host && $2 == "unix://$VW_DOCKER_SOCKET" ]] || exit 90
shift 2
case $1 in
    inspect)
        case $5 in
            '{{.Id}} {{.Image}} {{.Config.Image}}')
                printf -v id '%064d' 1
                printf -v image '%064d' 2
                printf '%s sha256:%s synthetic/vault:test\n' "$id" "$image"
                ;;
            '{{json .Mounts}}')
                source=$VW_DATA_DIR
                [[ $TEST_MODE != wrong_bind ]] || source=$VW_DATA_DIR/other
                printf '[{"Type":"bind","Source":"%s","Destination":"/data","RW":true}]\n' "$source"
                ;;
            '{{.State.Status}} {{.State.ExitCode}} {{.State.OOMKilled}}')
                if [[ $TEST_MODE == inspect_interrupt ]] &&
                    grep -qx capture "$MOCK/actions" &&
                    ! grep -qx 'signal:HUP' "$MOCK/actions"; then
                    interrupt_worker HUP
                    exit 143
                fi
                cat -- "$MOCK/state"
                ;;
            '{{range .Config.Env}}'*)
                if [[ $TEST_MODE == storage_override ]]; then printf 'override'; fi
                ;;
            *) exit 90 ;;
        esac
        ;;
    stop)
        printf 'stop\n' >> "$MOCK/actions"
        case $TEST_MODE in
            stop_failure) exit 1 ;;
            still_running) exit 0 ;;
            killed) printf 'exited 137 true\n' > "$MOCK/state"; exit 0 ;;
        esac
        printf 'exited 0 false\n' > "$MOCK/state"
        ;;
    start)
        printf 'start\n' >> "$MOCK/actions"
        case $TEST_MODE in
            restart_failure|combined_failure) exit 1 ;;
            restart_not_running) exit 0 ;;
            restart_interrupt) interrupt_worker TERM ;;
            restart_interrupt_int) interrupt_worker INT ;;
            restart_interrupt_failure|combined_interrupt_failure)
                interrupt_worker TERM
                exit 1
                ;;
        esac
        printf 'running 0 false\n' > "$MOCK/state"
        ;;
    *) exit 90 ;;
esac
SH

cat > "$temp/bin/mountpoint" <<'SH'
#!/usr/bin/env bash
set -eu
path=${*: -1}
[[ $path == "$VW_SOURCE_MOUNT" || $path == "$VW_DEST_MOUNT" ]] || exit 32
if [[ $path == "$VW_DEST_MOUNT" ]]; then
    [[ $TEST_MODE != missing_destination ]] || exit 32
    if [[ $TEST_MODE == destination_disappears ]] && grep -qx start "$MOCK/actions"; then
        exit 32
    fi
fi
SH

cat > "$temp/bin/findmnt" <<'SH'
#!/usr/bin/env bash
set -eu
if [[ $* == '--kernel --noheadings --raw --output TARGET' ]]; then
    printf '%s\n' "$VW_SOURCE_MOUNT" "$VW_DEST_MOUNT"
    if [[ $TEST_MODE == nested_destination ]]; then
        printf '%s/unexpected\n' "$VW_DEST_ROOT"
    fi
    exit 0
fi
[[ $# == 8 && $1 == --kernel && $2 == --target && $4 == --uniq &&
   $5 == --noheadings && $6 == --raw && $7 == --output ]] || exit 90
path=$3
case $path in
    "$VW_SOURCE_MOUNT"|"$VW_SOURCE_MOUNT/"*) root=$VW_SOURCE_MOUNT ;;
    "$VW_DEST_MOUNT"|"$VW_DEST_MOUNT/"*) root=$VW_DEST_MOUNT ;;
    *) exit 1 ;;
esac
if [[ $8 == TARGET ]]; then
    printf '%s\n' "$root"
elif [[ $8 != ID,FSTYPE,SOURCE || $path != "${root}/." ]]; then
    exit 90
elif [[ $root == "$VW_SOURCE_MOUNT" ]]; then
    printf '%s ext4 /dev/synthetic\n' "$TEST_MOUNT_ID"
elif [[ $TEST_MODE == wrong_destination ]]; then
    printf '%s cifs //synthetic/other\n' "$TEST_MOUNT_ID"
else
    printf '%s cifs //synthetic/backup\n' "$TEST_MOUNT_ID"
fi
SH

cat > "$temp/bin/cp" <<'SH'
#!/usr/bin/env bash
set -eu
target=${*: -1}
case $target in
    "$VW_LOCAL_STAGE_ROOT/"*/payload/data/)
        printf 'capture\n' >> "$MOCK/actions"
        [[ $(<"$MOCK/state") == 'exited 0 false' ]] || exit 91
        case $TEST_MODE in
            capture_failure|combined_failure|combined_interrupt_failure) exit 1 ;;
            interrupt)
                touch -- "$MOCK/capturing"
                sleep 1
                ;;
        esac
        ;;
    "$VW_DEST_ROOT/"*)
        printf 'transfer\n' >> "$MOCK/actions"
        if grep -qx stop "$MOCK/actions"; then
            [[ $(<"$MOCK/state") == 'running 0 false' ]] || exit 91
        fi
        ;;
esac
exec "$REAL_CP" "$@"
SH

cat > "$temp/bin/mv" <<'SH'
#!/usr/bin/env bash
set -eu
"$REAL_MV" "$@"
if [[ $TEST_MODE == partial_publication ]]; then
    printf 'fault\n' > "${*: -1}/vaultwarden.tar.gz"
fi
SH
chmod +x -- "$temp/bin/"*

# Create a live WAL fixture, including data committed only to the WAL, then
# preserve its matching database/WAL pair after the fixture connection closes.
python3 -I - "$VW_DATA_DIR" "$VW_DOCKER_SOCKET" <<'PY'
import pathlib
import socket
import sqlite3
import sys
import tempfile

target = pathlib.Path(sys.argv[1])
with socket.socket(socket.AF_UNIX) as listener:
    listener.bind(sys.argv[2])
with tempfile.TemporaryDirectory() as directory:
    path = pathlib.Path(directory) / "db.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA wal_autocheckpoint=0")
        db.executescript("CREATE TABLE users(id INTEGER); CREATE TABLE ciphers(id INTEGER);")
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        db.execute("INSERT INTO ciphers VALUES (42)")
        db.commit()
        wal = path.with_name("db.sqlite3-wal")
        assert wal.stat().st_size > 0
        (target / path.name).write_bytes(path.read_bytes())
        (target / wal.name).write_bytes(wal.read_bytes())
    with sqlite3.connect((target / path.name).as_uri() + "?immutable=1", uri=True) as db:
        assert db.execute("SELECT count(*) FROM ciphers").fetchone() == (0,)
PY
printf 'synthetic key material\n' > "$VW_DATA_DIR/rsa_key.pem"
printf 'synthetic public key\n' > "$VW_DATA_DIR/rsa_key.pub.der"
printf '{"synthetic":true}\n' > "$VW_DATA_DIR/config.json"
printf 'services: {}\n' > "$VW_COMPOSE_FILE"
printf 'TEST_VALUE=synthetic-fixture\n' > "$VW_ENV_FILE"
mkdir -- "$VW_DATA_DIR/attachments" "$VW_DATA_DIR/sends"
printf 'synthetic attachment\n' > "$VW_DATA_DIR/attachments/example"
printf 'synthetic send\n' > "$VW_DATA_DIR/sends/example"
chmod 0750 -- "$VW_DATA_DIR"
chmod 0551 -- "$VW_DATA_DIR/attachments"
chmod 0640 -- "$VW_DATA_DIR/attachments/example" "$VW_DATA_DIR/config.json"
chmod 0644 -- "$VW_COMPOSE_FILE" "$VW_DATA_DIR/rsa_key.pub.der"
chmod 0400 -- "$VW_ENV_FILE"

reset_case() {
    TEST_MODE=$1
    printf '%s\n' "${2:-running 0 false}" > "$MOCK/state"
    : > "$MOCK/actions"
    : > "$MOCK/log"
    rm -f -- "$MOCK/capturing"
}
run_status() {
    local expected=$1 actual=0
    bash "$script" >"$MOCK/log" 2>&1 || actual=$?
    [[ $actual == "$expected" ]] ||
        fail "$TEST_MODE: expected backup status $expected, got $actual"
}
assert_action() {
    grep -qx "$1" "$MOCK/actions" || fail "missing action $1"
}
no_action() {
    if grep -qx "$1" "$MOCK/actions"; then fail "unexpected action $1"; fi
}
outcome() {
    grep -q "outcome=$1 " "$MOCK/log" || fail "missing outcome $1"
}
no_success() {
    if grep -q 'outcome=validated ' "$MOCK/log"; then fail "unexpected success"; fi
}
only_complete_count() {
    local -a marks
    shopt -s nullglob
    marks=("$VW_DEST_ROOT"/*/.complete)
    shopt -u nullglob
    [[ ${#marks[@]} == "$1" ]] || fail "unexpected completed recovery set count"
}
no_stage() {
    local -a stages
    shopt -s nullglob
    stages=("$VW_LOCAL_STAGE_ROOT"/vaultwarden.* "$VW_LOCAL_STAGE_ROOT"/.control-*
        "$VW_DEST_ROOT"/.stage-*)
    shopt -u nullglob
    [[ ${#stages[@]} == 0 ]] || fail "staging was not cleaned"
}

reset_case missing_destination
run_status 75
outcome destination_unavailable
no_action stop
for fault in wrong_destination wrong_bind nested_destination storage_override; do
    reset_case "$fault"
    run_status 64
    outcome invalid_input
    no_action stop
done
reset_case ok
mkdir -- "$VW_DEST_MOUNT/other"
ln -s -- "$VW_DEST_MOUNT/other" "$VW_DEST_MOUNT/redirect"
saved_root=$VW_DEST_ROOT
VW_DEST_ROOT=$VW_DEST_MOUNT/redirect
run_status 64
no_action stop
VW_DEST_ROOT=$saved_root
reset_case ok
chmod 644 -- "$VW_ENV_FILE"
run_status 64
no_action stop
chmod 400 -- "$VW_ENV_FILE"
printf '{"database_url":"synthetic-alternate"}\n' > "$VW_DATA_DIR/config.json"
run_status 64
no_action stop
printf '{"synthetic":true}\n' > "$VW_DATA_DIR/config.json"
"$REAL_MV" -- "$VW_DATA_DIR/db.sqlite3" "$temp/db"
run_status 64
no_action stop
"$REAL_MV" -- "$temp/db" "$VW_DATA_DIR/db.sqlite3"
reset_case ok 'paused 0 false'
run_status 64
no_action stop
reset_case ok
(
    flock -x 9
    run_status 73
) 9>>"$VW_LOCAL_STAGE_ROOT/.vaultwarden.lock"
outcome lock_contended
no_action stop
only_complete_count 0
printf 'PASS: source, destination, mount identity, configuration, state and lock preflight\n'

reset_case ok
run_status 0
outcome validated
assert_action stop
assert_action start
assert_action transfer
[[ $(<"$MOCK/state") == 'running 0 false' ]] || fail 'container did not recover'
grep -Eq 'event=published .*published_at_utc=[0-9T:Z-]+$' "$MOCK/log" || fail 'missing publication time'
only_complete_count 1
no_stage
set_dirs=("$VW_DEST_ROOT"/*)
first=${set_dirs[0]}
mkdir -- "$temp/restore"
# shellcheck source=scripts/backups/lib/backup-common.sh
source "$repo/scripts/backups/lib/backup-common.sh"
expect_status 0 backup_verify_manifest "$first" vaultwarden.tar.gz capture.txt
tar --numeric-owner --same-permissions -xzf "$first/vaultwarden.tar.gz" -C "$temp/restore"
grep -Eq '^captured_at_utc=[0-9T:Z-]+$' "$first/capture.txt" || fail 'missing capture time'
grep -Eq '^image_id=sha256:[a-f0-9]{64}$' "$first/capture.txt" || fail 'missing image identity'
grep -qx 'image_ref=synthetic/vault:test' "$first/capture.txt" || fail 'missing image reference'
for path in .env compose.yaml data/rsa_key.pem data/rsa_key.pub.der data/config.json data/attachments/example data/sends/example; do
    cmp -s -- "$VW_SOURCE_MOUNT/$path" "$temp/restore/$path" || fail "missing or changed $path"
done
python3 -I - "$first/vaultwarden.tar.gz" "$VW_SOURCE_MOUNT" "$temp/restore" <<'PY'
import pathlib
import stat
import sys
import tarfile

archive, live, restored = map(pathlib.Path, sys.argv[1:])
expected_modes = {
    "data": 0o750, "data/attachments": 0o551,
    "data/attachments/example": 0o640, "data/config.json": 0o640,
    "data/rsa_key.pem": 0o600, "data/rsa_key.pub.der": 0o644,
    "compose.yaml": 0o644, ".env": 0o400,
}
with tarfile.open(archive, "r:gz") as recovery:
    for name, mode in expected_modes.items():
        source = (live / name).stat()
        actual = (restored / name).stat()
        member = recovery.getmember(name)
        assert stat.S_IMODE(source.st_mode) == member.mode == stat.S_IMODE(actual.st_mode) == mode, name
        assert (source.st_uid, source.st_gid) == (member.uid, member.gid), name
        assert (source.st_uid, source.st_gid) == (actual.st_uid, actual.st_gid), name
PY
[[ -s $temp/restore/data/db.sqlite3-wal && ! -e $temp/restore/data/db.sqlite3-shm ]] ||
    fail 'incorrect restored WAL layout'
python3 -I - "$temp/restore/data/db.sqlite3" <<'PY'
import sqlite3
import sys

with sqlite3.connect(sys.argv[1]) as db:
    assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    assert db.execute("SELECT id FROM ciphers").fetchall() == [(42,)]
PY

reset_case ok 'exited 0 false'
chmod u+w -- "$VW_DATA_DIR/attachments"
"$REAL_MV" -- "$VW_DATA_DIR/attachments" "$temp/attachments"
"$REAL_MV" -- "$VW_DATA_DIR/sends" "$temp/sends"
"$REAL_MV" -- "$VW_DATA_DIR/config.json" "$temp/config"
run_status 0
outcome validated
no_action stop
no_action start
[[ $(<"$MOCK/state") == 'exited 0 false' ]] || fail 'stopped container was started'
only_complete_count 2
no_stage
printf 'PASS: running and stopped captures, optional paths, restored modes, numeric ownership and committed WAL row\n'

for fault in stop_failure still_running killed; do
    reset_case "$fault"
    run_status 74
    assert_action stop
    no_action capture
    no_action transfer
    no_success
done
for fault in capture_failure combined_failure restart_failure restart_not_running; do
    reset_case "$fault"
    case $fault in
        capture_failure|combined_failure) run_status 74; outcome backup_failed ;;
        *) run_status 70 ;;
    esac
    assert_action start
    [[ $fault == capture_failure ]] || outcome service_recovery_failed
    no_action transfer
    no_success
done
reset_case ok
"$REAL_MV" -- "$VW_DATA_DIR/db.sqlite3" "$temp/db"
printf 'not a database\n' > "$VW_DATA_DIR/db.sqlite3"
run_status 74
assert_action start
no_action transfer
no_success
"$REAL_MV" -- "$temp/db" "$VW_DATA_DIR/db.sqlite3"
printf 'PASS: stop, capture, integrity and service recovery failures\n'

for fault in inspect_interrupt restart_interrupt restart_interrupt_int restart_interrupt_failure combined_interrupt_failure; do
    reset_case "$fault"
    case $fault in
        inspect_interrupt)
            run_status 129
            assert_action signal:HUP
            ;;
        restart_interrupt)
            run_status 143
            assert_action signal:TERM
            ;;
        restart_interrupt_int)
            run_status 130
            assert_action signal:INT
            ;;
        restart_interrupt_failure)
            run_status 70
            outcome service_recovery_failed
            ;;
        combined_interrupt_failure)
            run_status 74
            outcome service_recovery_failed
            ;;
    esac
    [[ $(grep -cx start "$MOCK/actions") == 1 ]] || fail 'expected one bounded restart attempt'
    if [[ $fault == *_failure ]]; then
        assert_action signal:TERM
        [[ $(<"$MOCK/state") == 'exited 0 false' ]] || fail 'failed restart reported running'
    else
        [[ $(<"$MOCK/state") == 'running 0 false' ]] || fail 'interrupted recovery left service stopped'
    fi
    [[ $fault == restart_interrupt_failure ]] || outcome backup_failed
    no_action transfer
    no_success
    no_stage
    only_complete_count 2
done
printf 'PASS: signals during recovery inspection and restart, bounded recovery failure and primary status\n'

reset_case destination_disappears
run_status 74
assert_action start
no_action transfer
outcome backup_failed
no_success

reset_case partial_publication
run_status 74
assert_action start
assert_action transfer
no_success
set_dirs=("$VW_DEST_ROOT"/*)
[[ ${#set_dirs[@]} == 3 ]] || fail 'publication fault did not leave a final directory'
only_complete_count 2
no_stage
printf 'PASS: destination disappearance and archive presence without completion\n'

for initial_state in 'running 0 false' 'exited 0 false'; do
    reset_case interrupt "$initial_state"
    bash "$script" > "$MOCK/log" 2>&1 &
    worker=$!
    for ((attempt=0; attempt<100; attempt++)); do
        [[ ! -e $MOCK/capturing ]] || break
        sleep 0.02
    done
    [[ -e $MOCK/capturing ]] || fail 'interrupted job did not reach capture'
    kill -TERM "$worker"
    expect_status 143 wait "$worker"
    worker=
    if [[ $initial_state == running* ]]; then
        assert_action start
    else
        no_action start
    fi
    [[ $(<"$MOCK/state") == "$initial_state" ]] || fail 'interruption changed original service state'
    no_action transfer
    no_success
    no_stage
    only_complete_count 2
done
expect_status 0 flock -n "$VW_LOCAL_STAGE_ROOT/.vaultwarden.lock" true
expect_status 0 backup_verify_manifest "$first" vaultwarden.tar.gz capture.txt
[[ $(<"$VW_DEST_MOUNT/archive/historical.tar.gz") == 'protected historical archive' &&
   $(<"$VW_DEST_MOUNT/data/history") == 'protected historical mirror' ]] ||
    fail 'historical artifacts changed'
printf 'PASS: single-PID interruption, service recovery, cleanup and preserved history\n'
