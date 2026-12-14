#!/usr/bin/env bash
set -euo pipefail
umask 077

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)
temp=$(mktemp -d)
worker=
cleanup() {
    if [[ -n $worker ]]; then kill -TERM "$worker" 2>/dev/null || :; wait "$worker" || :; fi
    rm -rf -- "$temp"
}
trap cleanup EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

# Exercise the real root lookup before installing the synthetic mount table.
# shellcheck source=scripts/backups/lib/backup-common.sh
source "$repo/scripts/backups/lib/backup-common.sh"
root_identity=$(findmnt --kernel --target '//.' --uniq --noheadings --raw --output ID,TARGET,FSTYPE,SOURCE) ||
    fail 'real findmnt could not read the root mount'
[[ $root_identity != *$'\n'* ]] || fail 'real root mount lookup was ambiguous'
read -r TEST_ROOT_MOUNT_ID root_target root_type root_source <<< "$root_identity"
[[ $TEST_ROOT_MOUNT_ID =~ ^[0-9]+$ && $root_target == / && -n $root_type && -n $root_source ]] ||
    fail 'real findmnt did not return a root mount identity'
backup_require_mount source / "$root_type" "$root_source" 5 || fail 'real root mount verification failed'
printf 'PASS: genuine findmnt root identity and shared mount verification\n'

export MOCK=$temp/mock
TEST_MOUNT_ID=$(findmnt --kernel --target "$temp" --uniq --noheadings --raw --output ID)
export TEST_MOUNT_ID TEST_ROOT_MOUNT_ID
mkdir -- "$MOCK" "$temp/bin" "$temp/local" "$temp/share"
command -v gzip > "$MOCK/real-gzip"
command -v cp > "$MOCK/real-cp"
command -v mkdir > "$MOCK/real-mkdir"
command -v sha256sum > "$MOCK/real-sha256sum"
command -v python3 > "$MOCK/real-python3"
command -v mktemp > "$MOCK/real-mktemp"
export PATH="$temp/bin:$PATH"
export PL_APP_CONTAINER=app PL_DB_CONTAINER=db PL_BROKER_CONTAINER=broker PL_COMPOSE_PROJECT=synthetic
export PL_SOURCE_MOUNT=$temp/local PL_SOURCE_FSTYPE=ext4 PL_SOURCE_DEVICE=/dev/synthetic
export PL_STORAGE_ROOT=$PL_SOURCE_MOUNT/paperless
export PL_COMPOSE_FILE=$PL_STORAGE_ROOT/compose.yaml PL_ENV_FILE=$PL_STORAGE_ROOT/.env
export PL_STAGE_ROOT=$PL_SOURCE_MOUNT/stage PL_DOCKER_SOCKET=$PL_SOURCE_MOUNT/docker.sock
export PL_LOCK_FILE=$PL_STAGE_ROOT/paperless.lock
export PL_CIFS_MOUNT=$temp/share PL_CIFS_SOURCE=//synthetic/share PL_RECORD_ROOT=$temp/share/records
export PL_DB_NAME=paperless PL_DB_USER=paperless PL_WRITERS_PAUSED=yes PL_STOPPED_BROKER_RDB_CONFIRMED=yes
export PL_APP_IMAGE_DIGEST=ghcr.io/paperless-ngx/paperless-ngx@sha256:1b19c2776eac9188d3ce2dde9795ef97260c190ba8ad5abf77a3f8a74e2125d0
export PL_COORDINATION_TIMEOUT=12 PL_APP_READY_DEADLINE=3
export PL_CAPTURE_BUDGET=1048576 PL_DB_BUDGET=1048576 PL_DEST_RESERVE=1048576 PL_OP_TIMEOUT=60 PL_STOP_TIMEOUT=5
export PL_BROKER_READY_DEADLINE=3 PL_DB_READY_DEADLINE=3 PL_READINESS_INTERVAL=1 PL_READINESS_PROBE_TIMEOUT=5
mkdir -p -- "$PL_STORAGE_ROOT"/{data,media,export,consume,postgres,valkey} "$PL_STAGE_ROOT" \
    "$PL_RECORD_ROOT" "$PL_CIFS_MOUNT"/{archive,postgres,redis}
printf 'prior archive\n' > "$PL_CIFS_MOUNT/archive/paperless-old.tar.gz"
printf 'prior dump\n' > "$PL_CIFS_MOUNT/postgres/paperless-postgres-old.sql.gz"
printf 'prior broker\n' > "$PL_CIFS_MOUNT/redis/paperless-redis-old.tar.gz"
printf 'services: {}\n' > "$PL_COMPOSE_FILE"
printf 'TEST_ONLY=synthetic-confidential-value\n' > "$PL_ENV_FILE"
printf 'synthetic SQLite-free PostgreSQL storage\n' > "$PL_STORAGE_ROOT/postgres/raw"
# A mock checker fixture only. This does not represent a loadable RDB.
printf 'VALKEY081fixture RDB payload\n' > "$MOCK/accepted-rdb-fixture"
cp -- "$MOCK/accepted-rdb-fixture" "$PL_STORAGE_ROOT/valkey/dump.rdb"
printf 'synthetic index\n' > "$PL_STORAGE_ROOT/data/index"
printf 'synthetic document\n' > "$PL_STORAGE_ROOT/media/private-fixture.pdf"
printf 'synthetic export\n' > "$PL_STORAGE_ROOT/export/export.txt"
printf 'synthetic pending input\n' > "$PL_STORAGE_ROOT/consume/input.pdf"
chmod 0400 -- "$PL_ENV_FILE"
chmod 0640 -- "$PL_STORAGE_ROOT/media/private-fixture.pdf" "$PL_STORAGE_ROOT/valkey/dump.rdb"
chmod 0750 -- "$PL_STORAGE_ROOT/media" "$PL_STORAGE_ROOT/valkey"

python3 -I - "$PL_DOCKER_SOCKET" <<'PY'
import socket, sys
with socket.socket(socket.AF_UNIX) as endpoint:
    endpoint.bind(sys.argv[1])
PY

cat > "$MOCK/hold.py" <<'PY'
import fcntl
import os
import pathlib
import signal

root = pathlib.Path(os.environ["MOCK"])
stage = pathlib.Path(os.environ["PL_STAGE_ROOT"])
rfd, wfd = os.pipe()
child = os.fork()

def verify_and_exit(marker):
    with open(os.environ["PL_LOCK_FILE"]) as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if any(stage.glob(".paperless-*")) and (root / "broker").read_text().startswith("exited"):
                (root / marker).touch()
                os._exit(0)
    os._exit(90)

if child == 0:
    os.close(rfd)
    def stop_child(_signal, _frame):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        verify_and_exit("child-stopped")
    signal.signal(signal.SIGTERM, stop_child)
    signal.alarm(20)
    os.write(wfd, b"1")
    os.close(wfd)
else:
    os.close(wfd)
    def stop_parent(_signal, _frame):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        if os.waitpid(child, 0)[1] != 0:
            os._exit(90)
        verify_and_exit("export-stopped")
    signal.signal(signal.SIGTERM, stop_parent)
    signal.alarm(20)
    if os.read(rfd, 1) != b"1":
        os._exit(90)
    os.close(rfd)
    (root / "actors").write_text(f"{os.getpid()} {child}\n")
    (root / "ready").touch()
while True:
    signal.pause()
PY

cat > "$temp/bin/docker" <<'PY'
#!/usr/bin/env python3
import json
import os
import pathlib
import signal
import sys

root = pathlib.Path(os.environ["MOCK"])
storage = pathlib.Path(os.environ["PL_STORAGE_ROOT"])
mode = (root / "mode").read_text().strip()
args = sys.argv[1:]
if args[:2] != ["--host", "unix://" + os.environ["PL_DOCKER_SOCKET"]]:
    sys.exit(90)
args = args[2:]
roles = {"app": 1, "db": 2, "broker": 3}
running = "running true false false 0 false\n"
exited = "exited false false false 0 false\n"

def event(text):
    with (root / "actions").open("a") as out:
        print(text, file=out)

def role_of(value):
    for role, number in roles.items():
        if value in (role, f"{number:064d}"):
            return role
    sys.exit(90)

if args[0] == "inspect":
    role = role_of(args[-1])
    fmt = args[4]
    if fmt.startswith('{"id"'):
        source = {
            "app": {f"/usr/src/paperless/{name}": name for name in ("data", "media", "export", "consume")},
            "broker": {"/data": "valkey"},
            "db": {"/var/lib/postgresql": "postgres"},
        }[role]
        mounts = [dict(Type="bind", RW=True, Destination=dest, Source=str(storage / name))
                  for dest, name in source.items()]
        if mode == "wrong_bind" and role == "app":
            mounts[0]["Source"] += "/wrong"
        image_refs = {"app": "synthetic/paperless:test", "db": "postgres:18",
                      "broker": "docker.io/valkey/valkey:9-alpine"}
        print(json.dumps(dict(id=f"{roles[role]:064d}", image_id=f"sha256:{roles[role]:064d}",
                              image_ref=image_refs[role], project="synthetic",
                              service="paperless-ngx" if role == "app" else role, mounts=mounts,
                              networks={"default": {"Aliases": [role, "paperless-ngx"]}})))
    elif fmt.startswith("{{.Path}}"):
        print("/init []  json-file")
    elif fmt.startswith("{{range"):
        if mode == "external_config":
            print("unsupported")
        else:
            print("PAPERLESS_DBENGINE\nPAPERLESS_DBHOST\nPAPERLESS_DBNAME\nPAPERLESS_DBUSER\nPAPERLESS_REDIS")
    else:
        print((root / role).read_text(), end="")
elif args[:2] == ["image", "inspect"]:
    print("ghcr.io/paperless-ngx/paperless-ngx@sha256:" + "c" * 64
          if mode == "wrong_image" else os.environ["PL_APP_IMAGE_DIGEST"])
elif args[0] == "logs":
    print("worker: Warm shutdown (MainProcess)")
    if mode == "worker_lost":
        print("WorkerLostError")
elif args[0] == "stop":
    role = role_of(args[-1])
    if role == "db":
        sys.exit(90)
    event("stop-" + role)
    if mode == "stop_" + role + "_failed":
        sys.exit(1)
    if mode == "forced_stop" and role == "app":
        (root / role).write_text("exited false false false 137 true\n")
    else:
        (root / role).write_text(exited)
elif args[0] == "start":
    role = role_of(args[-1])
    if role == "db":
        sys.exit(90)
    event("start-" + role)
    if role == "app" and (root / "broker").read_text() != running:
        sys.exit(90)
    if mode == "interrupt_recovery" and role == "broker":
        marker, = pathlib.Path(os.environ["PL_STAGE_ROOT"]).glob(".control-*/worker")
        os.kill(int(marker.read_text()), signal.SIGTERM)
        event("recovery-signal")
    if mode == role + "_restart_failed" or (mode == "combined_failure" and role == "broker"):
        print("synthetic-confidential-value private-fixture.pdf", file=sys.stderr)
        sys.exit(1)
    if mode == "broker_no_running_state" and role == "broker":
        sys.exit(0)
    if role == "app":
        (root / "producer-down").unlink(missing_ok=True)
        (root / "worker-down").unlink(missing_ok=True)
    if mode == "bad_rdb_payload" and role == "broker":
        (storage / "valkey/dump.rdb").write_bytes((root / "accepted-rdb-fixture").read_bytes())
    (root / role).write_text(running)
elif args[0] == "exec":
    role = role_of(args[1])
    if (root / role).read_text() != running:
        sys.exit(90)
    if args[2:4] == ["pg_dump", "--version"]:
        print("pg_dump (PostgreSQL) 18.7")
    elif args[2:4] == ["/command/s6-rc-db", "list"]:
        print("s6rc-oneshot-runner\ns6rc-fdholder\nsvc-consumer\nsvc-flower\nsvc-scheduler\nsvc-webserver\nsvc-worker")
        if mode == "unknown_service":
            print("svc-extra-writer")
    elif args[2] == "/bin/sh":
        pass
    elif args[2].endswith("/s6-svstat"):
        service = args[-1].split("/")[-1]
        if service == "svc-flower":
            print("false false false -1 15 -1 @disabled")
        elif service in ("svc-webserver", "svc-consumer", "svc-scheduler") and (root / "producer-down").exists():
            if mode == "slow_transition" and service == "svc-webserver" and not (root / "settling").exists():
                (root / "settling").touch()
                print("true false false -1 -1 17 @original")
            elif service == "svc-consumer":
                print("false false true -1 15 -1 @stopped")
            else:
                print("false false true 0 -1 -1 @stopped")
        elif service == "svc-worker" and (root / "worker-down").exists():
            if mode == "forced_worker":
                print("false false true -1 9 -1 @stopped")
            else:
                print("false false true 0 -1 -1 @stopped")
        else:
            print("true true false -1 -1 17 @original")
    elif args[2].endswith("/s6-rc"):
        if "listall" in args:
            if args[-1] == "svc-worker":
                print("legacy-services\nsvc-flower\nsvc-scheduler\nsvc-webserver\nsvc-worker")
            elif len(args) == 6:
                print("legacy-services\nsvc-webserver")
            else:
                print("legacy-services\nsvc-consumer\nsvc-flower\nsvc-scheduler\nsvc-webserver")
        elif "-u" in args:
            event("resume-app")
            if mode == "slow_transition" and not (root / "settling").exists():
                sys.exit(90)
            (root / "producer-down").unlink(missing_ok=True)
            (root / "worker-down").unlink(missing_ok=True)
        elif args[-1] == "svc-worker":
            if not (root / "producer-down").exists():
                sys.exit(90)
            event("stop-worker")
            (root / "worker-down").touch()
        else:
            already_down = (root / "producer-down").exists()
            event("fence-producers")
            (root / "producer-down").touch()
            if mode == "slow_transition" and not already_down:
                sys.exit(2)
            if mode == "interrupt_fence" and not already_down:
                marker, = pathlib.Path(os.environ["PL_STAGE_ROOT"]).glob(".control-*/worker")
                os.kill(int(marker.read_text()), signal.SIGTERM)
    elif args[2] == "/command/with-contenv":
        phase = args[-1]
        if phase == "topology":
            print("unknown" if mode == "unknown_queue" else "prefix=")
        elif phase == "ready":
            print("ready")
        elif phase == "drain":
            event("inspect-worker")
            if not (root / "producer-down").exists() or mode == "missing_worker":
                sys.exit(2)
            if mode in ("active_early_ack", "reserved", "eta") and not (root / "drained").exists():
                (root / "drained").touch()
                print("busy")
            else:
                print("idle")
        elif phase == "frozen":
            if mode == "orphan_scratch":
                sys.exit(2)
            print("empty")
    elif args[2:4] == ["valkey-cli", "--raw"]:
        cmd = args[4]
        if cmd == "INFO":
            print("valkey_version:9.2.3" if mode == "wrong_broker_version" else "valkey_version:9.2.2")
        elif cmd == "CONFIG":
            print("dir\n/data\ndbfilename\ndump.rdb\nsave\n3600 1\nappendonly")
            print("yes" if mode == "aof" else "no")
            print("rdbchecksum")
            print("no" if mode == "no_checksum" else "yes")
            print("rdbcompression")
            print("zstd" if mode == "wrapped_rdb" else "yes")
        elif args[4:7] == ["-n", "0", "EVAL_RO"]:
            print(1 if mode == "residual_delivery" and (root / "worker-down").exists() else 0)
        elif cmd == "SAVE":
            if (root / "app").read_text() != exited:
                sys.exit(90)
            event("broker-save")
            if mode == "missing_rdb":
                (storage / "valkey/dump.rdb").unlink()
            print("OK")
        elif cmd == "PING":
            if mode in ("broker_slow", "broker_unready", "interrupt_polling"):
                first = not (root / "broker-probed").exists()
                (root / "broker-probed").touch()
                event("probe-broker")
                if mode == "interrupt_polling" and first:
                    marker, = pathlib.Path(os.environ["PL_STAGE_ROOT"]).glob(".control-*/worker")
                    os.kill(int(marker.read_text()), signal.SIGTERM)
                    event("polling-signal")
                if mode == "broker_unready" or first:
                    print("LOADING fixture persistence")
                    sys.exit(0)
            print("PONG")
        else:
            sys.exit(90)
    elif "psql" in args:
        if mode == "db_unavailable":
            sys.exit(1)
        if any("documents_paperlesstask" in item for item in args):
            print("t" if mode == "unresolved_task" else "f")
        elif "SELECT 1;" in args:
            if mode in ("db_slow", "db_unready"):
                first = not (root / "db-probed").exists()
                (root / "db-probed").touch()
                event("probe-db")
                if mode == "db_unready" or first:
                    sys.exit(1)
            print("1")
        else:
            print("180007\nplpgsql=1.0")
    elif "pg_dump" in args:
        event("database-export")
        if (root / "app").read_text() != exited or (root / "broker").read_text() != exited:
            sys.exit(90)
        if mode == "interrupt_capture":
            os.execv(sys.executable, [sys.executable, str(root / "hold.py")])
        if mode not in ("empty_database",):
            print("-- synthetic SQL with no actual Paperless data")
        if mode in ("capture_failed", "combined_failure"):
            print("synthetic-confidential-value private-fixture.pdf", file=sys.stderr)
            sys.exit(1)
    else:
        sys.exit(90)
else:
    sys.exit(90)
PY

cat > "$temp/bin/mountpoint" <<'SH'
#!/usr/bin/env bash
set -eu
mode=$(<"$MOCK/mode")
case ${*: -1} in
    "$PL_SOURCE_MOUNT") [[ $mode != missing_source ]] || exit 32 ;;
    "$PL_CIFS_MOUNT")
        [[ $mode != destination_missing && $mode != destination_offline ]] || exit 32
        if [[ $mode == destination_disappeared ]] && grep -qx start-app "$MOCK/actions"; then exit 32; fi
        ;;
    *) exit 90 ;;
esac
SH

cat > "$temp/bin/findmnt" <<'SH'
#!/usr/bin/env bash
set -eu
mode=$(<"$MOCK/mode")
if [[ ${2-} == --nocanonicalize ]]; then
    printf 'autofs systemd-1\n'
    exit 0
fi
if [[ $* == '--kernel --noheadings --raw --output TARGET' ]]; then
    printf '%s\n' "$PL_SOURCE_MOUNT" "$PL_CIFS_MOUNT"
    if [[ $mode == nested_mount ]]; then printf '%s/media/nested\n' "$PL_STORAGE_ROOT"; fi
    exit 0
fi
id=$TEST_MOUNT_ID
case $3 in
    "$PL_CIFS_MOUNT"|"$PL_CIFS_MOUNT/"*) root=$PL_CIFS_MOUNT; type=cifs; source=//synthetic/share ;;
    "$PL_SOURCE_MOUNT"|"${PL_SOURCE_MOUNT%/}/"*) root=$PL_SOURCE_MOUNT; type=ext4; source=/dev/synthetic ;;
    *) exit 90 ;;
esac
if [[ $root == "$PL_CIFS_MOUNT" && $mode == destination_wrong ]]; then source=//synthetic/wrong; fi
[[ $# == 8 && $1 == --kernel && $2 == --target && $4 == --uniq &&
   $5 == --noheadings && $6 == --raw && $7 == --output ]] || exit 90
case $8 in
    TARGET) printf '%s\n' "$root" ;;
    ID,FSTYPE,SOURCE)
        [[ $3 == "$root/." ]] || exit 90
        if [[ $root == / ]]; then id=$TEST_ROOT_MOUNT_ID; fi
        printf '%s %s %s\n' "$id" "$type" "$source" ;;
    *) exit 90 ;;
esac
SH

cat > "$temp/bin/gzip" <<'SH'
#!/usr/bin/env bash
set -eu
if [[ $(<"$MOCK/mode") == corrupt_database && ${1-} == -c && ${*: -1} == */database.sql ]]; then
    printf 'corrupt gzip fixture\n'
    exit 0
fi
exec "$(<"$MOCK/real-gzip")" "$@"
SH

cat > "$temp/bin/df" <<'SH'
#!/usr/bin/env bash
set -eu
printf 'Avail\n'
if [[ $(<"$MOCK/mode") == low_capacity ]]; then printf '1\n'; else printf '1000000000\n'; fi
SH

cat > "$temp/bin/systemctl" <<'SH'
#!/usr/bin/env bash
printf '%s\ncifs\n' "$PL_CIFS_SOURCE"
SH

cat > "$temp/bin/python3" <<'SH'
#!/usr/bin/env bash
if [[ $# == 5 && $1 == -I && $2 == - && $3 == "$PL_CIFS_MOUNT" && $4 == "$PL_CIFS_SOURCE" ]]; then
    [[ $(<"$MOCK/mode") == destination_offline ]] && exit 75
    exit 64
fi
exec "$(<"$MOCK/real-python3")" "$@"
SH

cat > "$temp/bin/sha256sum" <<'SH'
#!/usr/bin/env bash
if [[ $# == 2 && $1 == -- && $2 == */bin/valkey-check-rdb && $(<"$MOCK/mode") != wrong_checker ]]; then
    printf '052861caa2c7304b396b62f25b9996e5acd65c6ed913b97ca8dc8cfeec1b4f24  %s\n' "$2"
else
    exec "$(<"$MOCK/real-sha256sum")" "$@"
fi
SH

cat > "$temp/bin/mktemp" <<'SH'
#!/usr/bin/env bash
if [[ ${*: -1} == "$PL_RECORD_ROOT/"* && $(<"$MOCK/mode") == destination_permission ]]; then exit 1; fi
exec "$(<"$MOCK/real-mktemp")" "$@"
SH

cat > "$temp/bin/cp" <<'SH'
#!/usr/bin/env bash
set -eu
target=${*: -1}
if [[ $target == "$PL_RECORD_ROOT/"* ]]; then
    printf 'remote-transfer\n' >> "$MOCK/actions"
    if grep -qx stop-app "$MOCK/actions"; then
        [[ $(<"$MOCK/app") == 'running true false false 0 false' ]] || exit 90
    fi
    if grep -qx stop-broker "$MOCK/actions"; then
        [[ $(<"$MOCK/broker") == 'running true false false 0 false' ]] || exit 90
    fi
fi
"$(<"$MOCK/real-cp")" "$@"
if [[ $target == "$PL_RECORD_ROOT/"* && $(<"$MOCK/mode") == partial_transfer ]]; then
    rm -- "${target%/}/broker.tar.gz"
fi
SH

cat > "$temp/bin/mkdir" <<'SH'
#!/usr/bin/env bash
set -eu
if [[ ${*: -1} == */.complete && $(<"$MOCK/mode") == marker_failed ]]; then exit 1; fi
exec "$(<"$MOCK/real-mkdir")" "$@"
SH

cat > "$temp/bin/valkey-check-rdb" <<'SH'
#!/usr/bin/env bash
set -eu
[[ $# == 1 && $1 == "$PL_STAGE_ROOT/".paperless-*/captured.rdb && -f $1 && ! -L $1 ]] || exit 90
for role in app broker; do
    if grep -qx "stop-$role" "$MOCK/actions"; then
        [[ $(<"$MOCK/$role") == 'running true false false 0 false' ]] || exit 90
    fi
done
printf 'rdb-check\n' >> "$MOCK/actions"
printf 'checker fixture diagnostic private-fixture.pdf synthetic-confidential-value\n' >&2
[[ $(<"$MOCK/mode") != checker_failed ]] || exit 2
cmp -s -- "$MOCK/accepted-rdb-fixture" "$1"
SH
chmod +x -- "$temp/bin/"*

running='running true false false 0 false'
exited='exited false false false 0 false'
reset() {
    printf '%s\n' "$1" > "$MOCK/mode"
    printf '%s\n' "${2:-$running}" > "$MOCK/app"
    printf '%s\n' "${3:-$running}" > "$MOCK/broker"
    printf '%s\n' "${4:-$running}" > "$MOCK/db"
    : > "$MOCK/actions"
    : > "$MOCK/log"
    rm -f -- "$MOCK/"{ready,actors,child-stopped,export-stopped,broker-probed,db-probed,producer-down,worker-down,settling,drained}
}
clean_run() {
    if grep -Eq 'private-fixture.pdf|synthetic-confidential-value' "$MOCK/log"; then fail 'sensitive fixture leaked'; fi
    [[ -z $(find "$PL_STAGE_ROOT" -mindepth 1 ! -name paperless.lock -print) ]] || fail 'local staging leaked'
    [[ -z $(find "$PL_RECORD_ROOT" -maxdepth 1 -name '.stage-*' -print) ]] || fail 'remote staging leaked'
}
run_status() {
    local expected=$1 actual=0
    shift
    env "$@" bash "$repo/scripts/backups/backup-paperless.sh" > "$MOCK/log" 2>&1 || actual=$?
    [[ $actual == "$expected" ]] || fail "$(<"$MOCK/mode"): expected $expected, got $actual"
    clean_run
}
has() { grep -qx -- "$1" "$MOCK/actions" || fail "missing action $1"; }
missing() { if grep -qx -- "$1" "$MOCK/actions"; then fail "unexpected action $1"; fi; }
reported() { grep -q -- "$1" "$MOCK/log" || fail "missing outcome $1"; }
no_success() { if grep -q 'outcome=validated' "$MOCK/log"; then fail 'false validated outcome'; fi; }
complete_count() {
    local actual
    actual=$(find "$PL_RECORD_ROOT" -type d -name .complete -printf x | wc -c)
    [[ $actual == "$1" ]] || fail "expected $1 completed recovery sets, got $actual"
}

for case_status in destination_offline:75 destination_missing:64 destination_wrong:64 destination_permission:74 \
    missing_source:64 nested_mount:64 wrong_bind:64 external_config:64 aof:64 no_checksum:64 \
    wrong_broker_version:64 wrapped_rdb:64 \
    db_unavailable:64 low_capacity:74 wrong_checker:64 wrong_image:64 unknown_service:64 unknown_queue:64; do
    reset "${case_status%:*}"
    run_status "${case_status#*:}"
    missing stop-app
    missing stop-broker
    missing fence-producers
    missing database-export
done
reset ok
run_status 64 PL_APP_IMAGE_DIGEST=ghcr.io/paperless-ngx/paperless-ngx@sha256:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc
missing fence-producers
reset ok 'paused true true false 0 false'
run_status 64
missing stop-app
reset ok "$running" "$running" "$exited"
run_status 64
missing stop-app
reset ok
ln -s -- "$temp" "$PL_STORAGE_ROOT/data/redirect"
run_status 64
rm -- "$PL_STORAGE_ROOT/data/redirect"
missing stop-app
PL_BROKER_READY_DEADLINE=0 run_status 64
missing stop-app
PL_READINESS_INTERVAL=invalid run_status 64
missing stop-app
run_status 64 PL_APP_IMAGE_DIGEST=
run_status 64 PL_COORDINATION_TIMEOUT=

# Hide the checker even on a host where a real Valkey binary is installed.
mkdir -- "$temp/tools"
for tool in env bash dirname python3 timeout realpath stat grep find df du head flock ps sleep awk date tar gzip \
    sha256sum cmp wc cp mkdir mktemp mv rm rmdir; do
    ln -s -- "$(command -v "$tool")" "$temp/tools/$tool"
done
mv -- "$temp/bin/valkey-check-rdb" "$MOCK/rdb-checker"
PATH="$temp/bin:$temp/tools" run_status 64
missing stop-app
missing stop-broker
mv -- "$MOCK/rdb-checker" "$temp/bin/valkey-check-rdb"
chmod 644 -- "$PL_ENV_FILE"
run_status 64
chmod 400 -- "$PL_ENV_FILE"
missing stop-app
(
    flock -x 9
    run_status 73
) 9>>"$PL_LOCK_FILE"
missing stop-app
complete_count 0
printf 'PASS: fail-closed preflight, explicit persistence and advisory locking\n'

reject_paths() {
    run_status 64 "$@"
    missing stop-app
    missing stop-broker
    missing database-export
    no_success
}
reset root_source_validation
reject_paths PL_SOURCE_MOUNT=/ PL_SOURCE_FSTYPE=xfs
reject_paths PL_SOURCE_MOUNT=/ PL_SOURCE_DEVICE=/dev/unexpected
for bad_mount in '' 'relative' '//'; do
    reject_paths "PL_SOURCE_MOUNT=$bad_mount"
done
noncanonical_root="$PL_STORAGE_ROOT/../${PL_STORAGE_ROOT##*/}"
reject_paths PL_SOURCE_MOUNT=/ "PL_STORAGE_ROOT=$noncanonical_root" \
    "PL_COMPOSE_FILE=$noncanonical_root/compose.yaml" "PL_ENV_FILE=$noncanonical_root/.env"
for name in PL_DOCKER_SOCKET PL_STORAGE_ROOT PL_COMPOSE_FILE PL_ENV_FILE PL_STAGE_ROOT \
    PL_LOCK_FILE PL_CIFS_MOUNT PL_RECORD_ROOT; do
    reject_paths PL_SOURCE_MOUNT=/ "$name=/"
done
for mode in nested_mount destination_wrong; do
    reset "$mode"
    reject_paths PL_SOURCE_MOUNT=/
done
complete_count 0
printf 'PASS: root source preserves preflight identity, nesting and path restrictions\n'

reset root_source_capture
run_status 0 PL_SOURCE_MOUNT=/
reported 'outcome=validated'
[[ $(<"$MOCK/actions") == $'fence-producers\ninspect-worker\nstop-worker\nstop-app\nbroker-save\nstop-broker\ndatabase-export\nstart-broker\nstart-app\nrdb-check\nremote-transfer' ]] ||
    fail 'backup and recovery operation order was unsafe'
complete_count 1
set_dir=$(find "$PL_RECORD_ROOT" -type d -name .complete -printf '%h\n')
backup_verify_manifest "$set_dir" application.tar.gz database.sql.gz broker.tar.gz capture.json ||
    fail 'manifest verification failed'
mkdir -- "$temp/restore"
tar --same-permissions --numeric-owner -xzf "$set_dir/application.tar.gz" -C "$temp/restore"
tar --same-permissions --numeric-owner -xzf "$set_dir/broker.tar.gz" -C "$temp/restore"
for path in .env compose.yaml data/index media/private-fixture.pdf export/export.txt consume/input.pdf valkey/dump.rdb; do
    cmp -s -- "$PL_STORAGE_ROOT/$path" "$temp/restore/$path" || fail 'recovered content differs'
    [[ $(stat -c '%a:%u:%g' -- "$PL_STORAGE_ROOT/$path") == $(stat -c '%a:%u:%g' -- "$temp/restore/$path") ]] ||
        fail 'recovered file metadata differs'
done
for path in data media export consume valkey; do
    [[ $(stat -c '%a:%u:%g' -- "$PL_STORAGE_ROOT/$path") == $(stat -c '%a:%u:%g' -- "$temp/restore/$path") ]] ||
        fail 'recovered directory metadata differs'
done
[[ ! -e $temp/restore/postgres ]] || fail 'raw PostgreSQL storage captured'
gzip -dc -- "$set_dir/database.sql.gz" | grep -q 'synthetic SQL' || fail 'dump not recoverable'
python3 -I - "$set_dir/capture.json" <<'PY'
import json, sys
with open(sys.argv[1]) as file:
    capture = json.load(file)
assert capture["postgres_server_version_num"] == 180007
assert capture["capture_started_at_utc"] <= capture["database_captured_at_utc"] <= capture["capture_ended_at_utc"]
assert set(capture["images"]) == {"app", "db", "broker"}
assert all(image["repo_digest"] for image in capture["images"].values())
PY
reported 'event=published'
printf 'PASS: root source capture, ordered SQL and RDB recovery, publication and synthetic extraction\n'

reset ok "$exited" "$exited"
run_status 64
no_success
missing start-app
missing start-broker
missing broker-save
complete_count 1
reset ok "$exited" "$running"
run_status 64
missing start-app
missing start-broker
complete_count 1
for test in stop_app_failed stop_broker_failed forced_stop; do
    reset "$test"
    run_status 74
    missing database-export
    no_success
    if [[ $test == forced_stop ]]; then
        [[ $(<"$MOCK/app") == "$running" && $(<"$MOCK/broker") == "$running" ]] || fail 'forced stop was not recovered'
    else
        reported 'job=paperless-app outcome=service_recovery_failed'
        missing start-app
    fi
done

for work in active_early_ack reserved eta; do
    reset "$work"
    run_status 0 PL_WRITERS_PAUSED= PL_EXECUTION=scheduled
    [[ $(grep -cx inspect-worker "$MOCK/actions") == 2 ]] || fail 'work was not drained'
done
for defect in missing_worker residual_delivery orphan_scratch unresolved_task worker_lost forced_worker slow_transition interrupt_fence; do
    reset "$defect"
    if [[ $defect == interrupt_fence ]]; then run_status 143; else run_status 74; fi
    has fence-producers
    has resume-app
    missing stop-app
    missing database-export
    no_success
done
printf 'PASS: staged producer and worker shutdown, outstanding work, ambiguous exits and cancellation\n'
for test in empty_database corrupt_database missing_rdb capture_failed; do
    reset "$test"
    run_status 74
    has start-broker
    has start-app
    missing remote-transfer
    no_success
    if [[ $test == missing_rdb ]]; then printf 'VALKEY081fixture RDB payload\n' > "$PL_STORAGE_ROOT/valkey/dump.rdb"; fi
done
for test in broker_restart_failed broker_no_running_state; do
    reset "$test"
    run_status 70
    reported 'job=paperless-broker outcome=service_recovery_failed'
    reported 'job=paperless-app outcome=service_recovery_failed'
    missing start-app
    no_success
done
reset app_restart_failed
run_status 70
has start-broker
has start-app
reported 'job=paperless-app outcome=service_recovery_failed'
no_success
reset combined_failure
run_status 74
reported 'job=paperless-broker outcome=service_recovery_failed'
reported 'job=paperless outcome=backup_failed'
missing start-app
no_success
printf 'PASS: stopped-state preservation and stop, capture and dependency recovery failures\n'

for dependency in broker db; do
    reset "${dependency}_slow"
    run_status 0
    [[ $(grep -cx "probe-$dependency" "$MOCK/actions") -ge 2 ]] || fail 'transient readiness was not polled'
    [[ $(grep -cx start-broker "$MOCK/actions") == 1 && $(grep -cx start-app "$MOCK/actions") == 1 ]] ||
        fail 'readiness restarted a service more than once'
    reported 'outcome=validated'
done
complete_count 6
for dependency in broker db; do
    reset "${dependency}_unready"
    PL_BROKER_READY_DEADLINE=2 PL_DB_READY_DEADLINE=2 run_status 70
    [[ $(grep -cx "probe-$dependency" "$MOCK/actions") -ge 2 ]] || fail 'readiness deadline was not exercised'
    [[ $(grep -cx start-broker "$MOCK/actions") == 1 ]] || fail 'failed readiness repeated a start'
    reported "job=paperless-$dependency outcome=service_recovery_failed"
    reported 'job=paperless-app outcome=service_recovery_failed'
    missing start-app
    missing rdb-check
    no_success
    complete_count 6
done
reset interrupt_polling
run_status 143
has polling-signal
[[ $(grep -cx probe-broker "$MOCK/actions") -ge 2 &&
   $(grep -cx start-broker "$MOCK/actions") == 1 ]] || fail 'signal interrupted the bounded recovery obligation'
has start-app
missing rdb-check
no_success
complete_count 6
printf 'PASS: bounded broker and PostgreSQL polling, recovery despite interruption and no repeated starts\n'

for test in bad_rdb_header bad_rdb_payload checker_failed; do
    reset "$test"
    case $test in
        bad_rdb_header) printf 'INVALID00 fixture bytes\n' > "$PL_STORAGE_ROOT/valkey/dump.rdb" ;;
        bad_rdb_payload) printf 'VALKEY080invalid partial payload\n' > "$PL_STORAGE_ROOT/valkey/dump.rdb" ;;
    esac
    run_status 74
    has start-broker
    has start-app
    if [[ $test == bad_rdb_header ]]; then missing rdb-check; else has rdb-check; fi
    missing remote-transfer
    no_success
    complete_count 6
    backup_verify_manifest "$set_dir" application.tar.gz database.sql.gz broker.tar.gz capture.json ||
        fail 'previous recovery set changed during RDB validation failure'
    cp -- "$MOCK/accepted-rdb-fixture" "$PL_STORAGE_ROOT/valkey/dump.rdb"
done
printf 'PASS: captured RDB checker runs after recovery and rejects invalid snapshots\n'

reset interrupt_recovery
run_status 143
has recovery-signal
has start-app
missing remote-transfer
no_success
[[ $(<"$MOCK/app") == "$running" && $(<"$MOCK/broker") == "$running" ]] || fail 'signal bypassed recovery'
reset interrupt_capture
bash "$repo/scripts/backups/backup-paperless.sh" > "$MOCK/log" 2>&1 &
worker=$!
for ((attempt=0; attempt<250; attempt++)); do
    [[ ! -e $MOCK/ready ]] || break
    sleep 0.02
done
[[ -e $MOCK/ready ]] || fail 'database capture did not reach readiness marker'
read -r export_pid child_pid < "$MOCK/actors"
kill -TERM "$worker"
for ((attempt=0; attempt<250; attempt++)); do
    kill -0 "$worker" 2>/dev/null || break
    sleep 0.02
done
if kill -0 "$worker" 2>/dev/null; then fail 'capture did not cancel promptly'; fi
status=0
wait "$worker" || status=$?
worker=
[[ $status == 143 && -e $MOCK/export-stopped && -e $MOCK/child-stopped ]] ||
    fail 'termination did not precede service recovery, cleanup or lock release'
for pid in "$export_pid" "$child_pid"; do
    if kill -0 "$pid" 2>/dev/null; then fail 'capture left a live child'; fi
done
has start-broker
has start-app
missing remote-transfer
no_success
clean_run
flock -n "$PL_LOCK_FILE" true || fail 'lock unavailable after interrupted capture'
printf 'PASS: interruption during capture and recovery, process termination and lock handoff\n'

for test in destination_disappeared partial_transfer marker_failed; do
    reset "$test"
    run_status 74
    no_success
    complete_count 6
done
[[ $(<"$PL_CIFS_MOUNT/archive/paperless-old.tar.gz") == 'prior archive' &&
   $(<"$PL_CIFS_MOUNT/postgres/paperless-postgres-old.sql.gz") == 'prior dump' &&
   $(<"$PL_CIFS_MOUNT/redis/paperless-redis-old.tar.gz") == 'prior broker' &&
   -d $set_dir/.complete ]] || fail 'previous recovery points changed'
backup_verify_manifest "$set_dir" application.tar.gz database.sql.gz broker.tar.gz capture.json ||
    fail 'previous set did not survive'
printf 'PASS: failed CIFS and partial publication preserve completed and legacy recovery points\n'
