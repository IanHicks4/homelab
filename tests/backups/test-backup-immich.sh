#!/usr/bin/env bash
set -euo pipefail
umask 077

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)
script=$repo/scripts/backups/backup-immich.sh
temp=$(mktemp -d)
worker=
cleanup() {
    if [[ -n $worker ]]; then
        kill -TERM "$worker" 2>/dev/null || :
        wait "$worker" 2>/dev/null || :
    fi
    rm -rf -- "$temp"
}
trap cleanup EXIT
real_restic=$(command -v restic || :)
real_gzip=$(command -v gzip)
TEST_MOUNT_ID=$(findmnt --kernel --target "$temp" --uniq --noheadings --raw --output ID)
export TEST_MOUNT_ID
mkdir -- "$temp/bin" "$temp/mock" "$temp/local" "$temp/media" "$temp/share"
export PATH="$temp/bin:$PATH"
export IM_MEDIA_MOUNT=$temp/media IM_MEDIA_FSTYPE=ext4 IM_MEDIA_SOURCE=/dev/synthetic-media
export IM_UPLOAD_ROOT=$IM_MEDIA_MOUNT/upload-root
export IM_CIFS_MOUNT=$temp/share IM_CIFS_SOURCE=//synthetic/share
export IM_REPOSITORY=$IM_CIFS_MOUNT/repository IM_RECORD_ROOT=$IM_CIFS_MOUNT/records
export IM_COMPOSE_FILE=$temp/local/compose.yaml IM_CONFIG_FILE=$temp/local/config.yml
export IM_ENV_FILE=$temp/local/environment.env IM_REPO_CREDENTIAL_FILE=$temp/local/repository.access
export IM_CONFIG_TARGET=/etc/immich/config.yml IM_DB_DATA_ROOT=$temp/local/postgres
export IM_STAGE_ROOT=$temp/local/stage IM_DOCKER_SOCKET=$temp/local/docker.sock
export IM_LOCK_FILE=$IM_STAGE_ROOT/immich.lock
export IM_APP_CONTAINER=app IM_DB_CONTAINER=db IM_ML_CONTAINER=ml IM_REDIS_CONTAINER=redis
export IM_DB_HOSTNAME=database IM_DB_USER=immich IM_DB_NAME=immich
export IM_PERSISTENCE_REVIEWED=yes IM_LOCAL_DUMP_BUDGET=1048576 IM_REMOTE_RESERVE=1048576
export IM_REMOTE_WRITE_BUDGET=1048576 IM_BACKUP_TIMEOUT=120
export IM_REPOSITORY_ID
printf -v IM_REPOSITORY_ID '%064d' 1
mkdir -p -- "$IM_REPOSITORY" "$IM_RECORD_ROOT" "$IM_DB_DATA_ROOT" "$IM_STAGE_ROOT" "$IM_UPLOAD_ROOT" \
    "$IM_CIFS_MOUNT/legacy-mirror" "$IM_CIFS_MOUNT/legacy-dumps"
mkdir -- "$IM_REPOSITORY"/{data,index,keys,locks,snapshots}
touch -- "$IM_REPOSITORY/config"
for dir in upload library profile thumbs encoded-video backups; do
    mkdir -- "$IM_UPLOAD_ROOT/$dir"
    touch -- "$IM_UPLOAD_ROOT/$dir/.immich"
done
printf 'synthetic original\n' > "$IM_UPLOAD_ROOT/upload/private-fixture-name.jpg"
printf 'historical mirror\n' > "$IM_CIFS_MOUNT/legacy-mirror/original"
printf 'historical dump\n' > "$IM_CIFS_MOUNT/legacy-dumps/old"
printf 'never include raw postgres fixture\n' > "$IM_DB_DATA_ROOT/raw"
printf 'fixture compose\n' > "$IM_COMPOSE_FILE"
printf 'fixture config\n' > "$IM_CONFIG_FILE"
printf 'SYNTHETIC_VALUE=protected-fixture-value\n' > "$IM_ENV_FILE"
printf 'synthetic-repository-passphrase\n' > "$IM_REPO_CREDENTIAL_FILE"
python3 -I - "$IM_DOCKER_SOCKET" <<'PY'
import socket, sys
with socket.socket(socket.AF_UNIX) as server:
    server.bind(sys.argv[1])
PY
printf '%s\n' "$real_restic" > "$temp/mock/real-restic"
printf '%s\n' "$real_gzip" > "$temp/mock/real-gzip"
printf '%s\n' "$IM_REPOSITORY" > "$temp/mock/expected-repo"
printf '%s\n' "$IM_REPO_CREDENTIAL_FILE" > "$temp/mock/expected-access"
printf '%s\n' "$IM_REPOSITORY_ID" > "$temp/mock/repo-id"
cat > "$temp/mock/db-extensions" <<'EOF'
cube=1.5
earthdistance=1.1
pg_trgm=1.6
plpgsql=1.0
unaccent=1.1
uuid-ossp=1.1
vchord=0.4.3
vector=0.8.1
EOF
mkdir -- "$temp/mock/snapshots"
printf 'previous simulated snapshot\n' > "$temp/mock/snapshots/history"

cat > "$temp/mock/hold.py" <<'PY'
import fcntl
import os
import pathlib
import signal

root = pathlib.Path(__file__).resolve().parent
stage = root.parent / "local/stage"

def check_protected(name):
    with (stage / "immich.lock").open() as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if (stage / "capture-work").is_dir():
                (root / f"{name}-terminated").touch()
                return
    os._exit(93)

parent, child = os.pipe()
pid = os.fork()
if pid == 0:
    os.close(parent)
    def child_stop(_signal, _frame):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        check_protected("descendant")
        os._exit(0)
    signal.signal(signal.SIGTERM, child_stop)
    signal.alarm(20)
    os.write(child, b"1")
    os.close(child)
    while True:
        signal.pause()

os.close(child)
def parent_stop(_signal, _frame):
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    _, status = os.waitpid(pid, 0)
    if status != 0:
        os._exit(93)
    check_protected("operation")
    os._exit(0)

signal.signal(signal.SIGTERM, parent_stop)
signal.alarm(20)
if os.read(parent, 1) != b"1":
    os._exit(93)
os.close(parent)
(root / "actors").write_text(f"{os.getpid()} {pid}\n")
(root / "ready").touch()
while True:
    signal.pause()
PY

cat > "$temp/bin/docker" <<'PY'
#!/usr/bin/env python3
import json, os, pathlib, re, sys

root = pathlib.Path(__file__).resolve().parent.parent / "mock"
mode = (root / "mode").read_text().strip()
env = os.environ
args = sys.argv[1:]
if args[:2] != ["--host", "unix://" + env["IM_DOCKER_SOCKET"]]:
    sys.exit(90)
args = args[2:]
if args[0] == "inspect":
    role = args[-1]
    mounts = {
        "app": [{"Destination": "/usr/src/app/upload", "Source": env["IM_UPLOAD_ROOT"], "Type": "bind", "RW": True},
                {"Destination": env["IM_CONFIG_TARGET"], "Source": env["IM_CONFIG_FILE"], "Type": "bind", "RW": False}],
        "db": [{"Destination": "/var/lib/postgresql/data", "Source": env["IM_DB_DATA_ROOT"], "Type": "bind", "RW": True}],
        "ml": [{"Destination": "/cache", "Type": "volume"}],
        "redis": [{"Destination": "/data", "Type": "volume"}],
    }[role]
    if role == "app" and mode == "unknown_volume":
        mounts.append({"Destination": "/data", "Type": "volume", "Name": "unknown"})
    if role == "app" and mode == "wrong_bind":
        mounts[0]["Source"] += "/wrong"
    image = {"app": 11, "db": 12, "ml": 13, "redis": 14}[role]
    print(json.dumps(dict(id=f"{image:064d}", image_id=f"sha256:{image:064d}",
                          image_ref=f"synthetic/{role}:test", running=True, mounts=mounts,
                          networks={"immich": {"Aliases": ["database"] if role == "db" else [role]}})))
elif args[:2] == ["image", "inspect"]:
    print("synthetic/image@sha256:" + "b" * 64)
elif args[0] == "exec":
    if args[2:4] == ["pg_dump", "--version"]:
        print("pg_dump (PostgreSQL) 14.18")
    elif "immich-app" in args:
        sys.exit(mode == "storage_override")
    elif "exec psql" in args[4]:
        assert args[5:8] == ["immich-db", env["IM_DB_USER"], env["IM_DB_NAME"]]
        positions = re.findall(r'--command "\$(\d+)"', args[4])
        assert positions
        version_query = "SELECT current_setting('server_version_num')"
        extensions_query = "SELECT extname || '=' || extversion FROM pg_extension ORDER BY extname"
        version_rows = {"missing_db_version": [], "malformed_db_version": ["14.19"]}.get(mode, ["140019"])
        results = {version_query: version_rows, extensions_query: (root / "db-extensions").read_text().splitlines()}
        with (root / "actions").open("a") as out:
            print("database-metadata", file=out)
        # PostgreSQL 14 psql emits only the last result in each --command argument.
        for position in positions:
            command = args[5 + int(position)]
            queries = [query.strip() for query in command.split(";") if query.strip()]
            assert queries and all(query in results for query in queries)
            if mode == "metadata_query_failed" and extensions_query in queries:
                sys.exit(3)
            for row in results[queries[-1]]:
                print(row)
    elif "exec pg_dump" in args[4]:
        if mode == "cancel_database":
            os.execv(sys.executable, [sys.executable, str(root / "hold.py")])
        if mode != "empty_dump":
            print("-- fixture PostgreSQL export references private-fixture-name.jpg")
        with (root / "actions").open("a") as out:
            print("database-finished", file=out)
        if mode == "non_atomic":
            # A change after the DB snapshot can race an online filesystem walk.
            pathlib.Path(env["IM_UPLOAD_ROOT"], "upload/private-fixture-name.jpg").unlink()
        sys.exit(mode == "dump_failed")
    else:
        sys.exit(90)
else:
    sys.exit(90)
PY

cat > "$temp/bin/mountpoint" <<'SH'
#!/usr/bin/env bash
set -eu
mock=$(dirname -- "$0")/../mock
mode=$(<"$mock/mode")
case ${*: -1} in
    "$IM_MEDIA_MOUNT")
        [[ $mode != missing_media ]] || exit 32
        if [[ $mode == source_disappears ]] && grep -qx database-finished "$mock/actions"; then exit 32; fi
        ;;
    "$IM_CIFS_MOUNT")
        [[ $mode != missing_destination ]] || exit 32
        if [[ $mode == destination_disappears ]] && grep -qx snapshot "$mock/actions"; then exit 32; fi
        ;;
    *) exit 32 ;;
esac
SH

cat > "$temp/bin/findmnt" <<'SH'
#!/usr/bin/env bash
set -eu
mock=$(dirname -- "$0")/../mock
mode=$(<"$mock/mode")
if [[ $* == '--kernel --noheadings --raw --output TARGET' ]]; then
    printf '%s\n' "$IM_MEDIA_MOUNT" "$IM_CIFS_MOUNT"
    if [[ $mode == nested_media ]]; then printf '%s/library/nested\n' "$IM_UPLOAD_ROOT"; fi
    exit 0
fi
case $3 in
    "$IM_MEDIA_MOUNT"|"$IM_MEDIA_MOUNT/"*) root=$IM_MEDIA_MOUNT; type=ext4; device=/dev/synthetic-media ;;
    "$IM_CIFS_MOUNT"|"$IM_CIFS_MOUNT/"*) root=$IM_CIFS_MOUNT; type=cifs; device=//synthetic/share ;;
    *) root=/; type=ext4; device=/dev/local ;;
esac
if [[ $root == "$IM_MEDIA_MOUNT" && $mode == wrong_source ]]; then device=/dev/wrong; fi
if [[ $root == "$IM_CIFS_MOUNT" && $mode == wrong_destination ]]; then device=//synthetic/wrong; fi
if [[ $# == 7 && $1 == --kernel && $2 == --target && $4 == --noheadings &&
      $5 == --raw && $6 == --output && $7 == FSTYPE ]]; then
    printf '%s\n' "$type"
    exit 0
fi
[[ $# == 8 && $1 == --kernel && $2 == --target && $4 == --uniq &&
   $5 == --noheadings && $6 == --raw && $7 == --output ]] || exit 90
case $8 in
    TARGET) printf '%s\n' "$root" ;;
    ID,FSTYPE,SOURCE)
        [[ $3 == "$root/." ]] || exit 90
        printf '%s %s %s\n' "$TEST_MOUNT_ID" "$type" "$device" ;;
    *) exit 90 ;;
esac
SH

cat > "$temp/bin/df" <<'SH'
#!/usr/bin/env bash
set -eu
mock=$(dirname -- "$0")/../mock
printf 'Avail\n'
if [[ $(<"$mock/mode") == low_capacity ]]; then
    printf '1\n'
else
    printf '10000000000\n'
fi
SH

cat > "$temp/bin/gzip" <<'SH'
#!/usr/bin/env bash
set -eu
mock=$(dirname -- "$0")/../mock
if [[ $* == -c && $(<"$mock/mode") == corrupt_dump ]]; then
    cat >/dev/null
    printf 'invalid gzip\n'
    exit 0
fi
exec "$(<"$mock/real-gzip")" "$@"
SH

cat > "$temp/bin/mkdir" <<'SH'
#!/usr/bin/env bash
set -eu
mock=$(dirname -- "$0")/../mock
if [[ ${*: -1} == */.complete && $(<"$mock/mode") == marker_failed ]]; then
    exit 1
fi
exec /bin/mkdir "$@"
SH

cat > "$temp/bin/restic" <<'PY'
#!/usr/bin/env python3
import json, os, pathlib, shutil, sys

root = pathlib.Path(__file__).resolve().parent.parent / "mock"
mode = (root / "mode").read_text().strip()
args = sys.argv[1:]
# Fail closed before running the optional actual binary.
expected = ["--no-cache", "--repo", (root / "expected-repo").read_text().strip(),
            "--password-file", (root / "expected-access").read_text().strip()]
if args[:5] != expected or any(key.startswith("RESTIC_") for key in os.environ):
    sys.exit(90)
flags = {"--no-lock", "--json", "--quiet"}
remaining = [arg for arg in args[5:] if arg not in flags]
command, *params = remaining
if command not in ("version", "cat", "snapshots", "backup", "dump", "ls"):
    sys.exit(90)

def event(message):
    with (root / "actions").open("a") as log:
        print(message, file=log)

if command == "backup":
    if (root / "actions").read_text().splitlines()[-1:] != ["database-finished"]:
        sys.exit(90)
    event("snapshot")

if (command, mode) in (("backup", "cancel_backup"), ("ls", "cancel_verification")):
    os.execv(sys.executable, [sys.executable, str(root / "hold.py")])

if mode == "real":
    if command == "ls":
        event("actual-media-list")
    binary = (root / "real-restic").read_text().strip()
    os.execv(binary, [binary, *args])

snapshots = root / "snapshots"
if command == "version":
    print("restic 0.16.4 compiled for synthetic test")
elif command == "cat" and params == ["config"]:
    if mode == "missing_repo":
        sys.exit(1)
    print(json.dumps({"id": "f" * 64 if mode == "wrong_repo" else (root / "repo-id").read_text().strip(),
                      "version": 2}))
elif command == "snapshots" and params[:1] == ["--host"]:
    print("[]")
elif command == "snapshots":
    identity = params[0]
    if not (snapshots / identity / "info").exists():
        print("[]")
    else:
        print(json.dumps([json.loads((snapshots / identity / "info").read_text())]))
elif command == "backup":
    identity = f"{len(list(snapshots.iterdir())) + 1:064x}"
    destination = snapshots / identity
    destination.mkdir()
    media, capture = params[-2:]
    for source in (media, capture):
        shutil.copytree(source, destination / source.lstrip("/"))
    saved_media = destination / media.lstrip("/")
    if mode in ("missing_media_dir", "wrong_media_dir_type"):
        directory = saved_media / "library"
        shutil.rmtree(directory)
        if mode == "wrong_media_dir_type":
            directory.touch()
    marker = saved_media / "profile/.immich"
    if mode in ("missing_marker", "wrong_marker_type"):
        marker.unlink()
        if mode == "wrong_marker_type":
            marker.mkdir()
    if mode == "marker_changed":
        marker.write_text("changed marker")
    tags = [params[index + 1] for index, arg in enumerate(params) if arg == "--tag"]
    info = {"id": identity, "hostname": "immich", "paths": [media, capture], "tags": tags}
    if mode == "wrong_scope":
        info["paths"] = [media]
    if mode == "wrong_tag":
        info["tags"] = ["immich"]
    (destination / "info").write_text(json.dumps(info))
    if mode == "missing_summary":
        sys.exit(0)
    if mode == "wrong_summary":
        identity = "f" * 64
    summary = json.dumps({"message_type": "summary", "snapshot_id": identity})
    print(summary)
    if mode == "ambiguous_summary":
        print(summary)
    # Restic diagnostics may include private names. The job must keep them private.
    print("private-fixture-name.jpg protected-fixture-value", file=sys.stderr)
    if mode == "partial":
        sys.exit(3)
    if mode == "failed_with_id":
        sys.exit(1)
elif command == "ls":
    if mode == "media_inspection_failed":
        print("private-fixture-name.jpg", file=sys.stderr)
        sys.exit(1)
    identity, *paths = params
    snapshot = snapshots / identity
    info = json.loads((snapshot / "info").read_text())
    assert paths == [info["paths"][0], *(info["paths"][0] + "/" + name for name in
        ("upload", "library", "profile", "thumbs", "encoded-video", "backups"))]
    print(json.dumps({"struct_type": "snapshot", "id": identity}))
    entries = set()
    for name in paths:
        node = snapshot / name.lstrip("/")
        if node.exists():
            entries.add(node)
        if node.is_dir():
            entries.update(node.iterdir())
    for node in sorted(entries):
        print(json.dumps({"struct_type": "node", "path": "/" + str(node.relative_to(snapshot)),
                          "type": "dir" if node.is_dir() else "file"}))
    event("media-verified")
elif command == "dump":
    identity, filename = params
    data = (snapshots / identity / filename.lstrip("/")).read_bytes()
    if ((mode == "bad_metadata" and filename.endswith("/capture.json")) or
            (mode == "bad_readback" and filename.endswith("/environment.env"))):
        data += b"changed"
    sys.stdout.buffer.write(data)
else:
    sys.exit(90)
PY
chmod +x -- "$temp/bin/"*

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
reset_case() {
    printf '%s\n' "$1" > "$temp/mock/mode"
    : > "$temp/mock/actions"
    : > "$temp/mock/log"
    rm -f -- "$temp/mock/"{ready,actors,operation-terminated,descendant-terminated}
}
check_run_cleanup() {
    if grep -Eq 'protected-fixture-value|synthetic-repository-passphrase|private-fixture-name' "$temp/mock/log"; then
        fail 'backup exposed a sensitive fixture'
    fi
    [[ ! -e $IM_STAGE_ROOT/capture-work ]] || fail 'local capture staging leaked'
    local -a stages
    shopt -s nullglob
    stages=("$IM_STAGE_ROOT"/.control-* "$IM_RECORD_ROOT"/.stage-*)
    shopt -u nullglob
    [[ ${#stages[@]} == 0 ]] || fail 'staging leaked'
}
run_status() {
    local expected=$1 actual=0
    bash "$script" > "$temp/mock/log" 2>&1 || actual=$?
    [[ $actual == "$expected" ]] || fail "$(<"$temp/mock/mode"): expected $expected, got $actual"
    check_run_cleanup
}
no_event() {
    if grep -qx "$1" "$temp/mock/actions"; then fail "unexpected event $1"; fi
}
complete_count() {
    local -a markers
    shopt -s nullglob
    markers=("$IM_RECORD_ROOT"/*/.complete)
    shopt -u nullglob
    [[ ${#markers[@]} == "$1" ]] || fail "expected $1 completed records"
}
no_success() {
    if grep -q 'outcome=validated ' "$temp/mock/log"; then fail 'unexpected backup success'; fi
}

export RESTIC_REPOSITORY=/forbidden RESTIC_PASSWORD=synthetic-inherited RESTIC_PASSWORD_COMMAND=false
for test in missing_media wrong_source wrong_destination wrong_repo missing_repo nested_media unknown_volume wrong_bind storage_override; do
    reset_case "$test"
    run_status 64
    no_event database-finished
    no_event snapshot
done
reset_case missing_destination
run_status 75
no_event database-finished
reset_case low_capacity
run_status 74
no_event database-finished
reset_case ok
rm -- "$IM_UPLOAD_ROOT/library/.immich"
run_status 64
no_event database-finished
touch -- "$IM_UPLOAD_ROOT/library/.immich"
rm -- "$IM_UPLOAD_ROOT/backups/.immich"
rmdir -- "$IM_UPLOAD_ROOT/backups"
run_status 64
mkdir -- "$IM_UPLOAD_ROOT/backups"
touch -- "$IM_UPLOAD_ROOT/backups/.immich"
ln -s -- "$temp/local" "$IM_UPLOAD_ROOT/redirect"
run_status 64
rm -- "$IM_UPLOAD_ROOT/redirect"
rmdir -- "$IM_REPOSITORY/data"
ln -s -- "$temp/local" "$IM_REPOSITORY/data"
run_status 64
no_event database-finished
rm -- "$IM_REPOSITORY/data"
mkdir -- "$IM_REPOSITORY/data"
(
    flock -x 9
    run_status 73
) 9>>"$IM_LOCK_FILE"
no_event database-finished
printf 'PASS: source and destination preflight, persistence, identity, capacity and locking\n'

for test in missing_db_version malformed_db_version metadata_query_failed; do
    reset_case "$test"
    run_status 64
    grep -qx database-metadata "$temp/mock/actions" || fail 'database metadata query was not exercised'
    no_event database-finished
    no_event snapshot
    no_success
    [[ -z $(find "$IM_RECORD_ROOT" -mindepth 1 -print -quit) ]] || fail 'unexpected recovery record'
done
printf 'PASS: missing or malformed server version and metadata query failure prevent database capture and publication\n'

for test in dump_failed empty_dump corrupt_dump source_disappears; do
    reset_case "$test"
    run_status 74
    no_event snapshot
    no_success
done
for test in partial failed_with_id missing_summary ambiguous_summary wrong_summary wrong_scope wrong_tag bad_metadata bad_readback destination_disappears marker_failed; do
    reset_case "$test"
    run_status 74
    grep -qx snapshot "$temp/mock/actions" || fail 'snapshot fault not exercised'
    no_success
    complete_count 0
done
printf 'PASS: database ordering, artifact validation, exact snapshot verification and failed publication\n'
unmarked_record=$(find "$IM_RECORD_ROOT" -name recovery-point.txt -print)
unregistered=$(sed -n 's/^snapshot_id=//p' "$unmarked_record")
[[ -f $temp/mock/snapshots/$unregistered/info && ! -e ${unmarked_record%/*}/.complete ]] ||
    fail 'marker failure lost the snapshot or made the record eligible'

reset_case ok
run_status 0
complete_count 1
grep -q 'outcome=validated ' "$temp/mock/log" || fail 'missing success'
record=$(find "$IM_RECORD_ROOT" -name .complete -printf '%h\n')/recovery-point.txt
snapshot=$(sed -n 's/^snapshot_id=//p' "$record")
saved=$temp/mock/snapshots/$snapshot
for dir in upload library profile thumbs encoded-video backups; do
    [[ -f $saved$IM_UPLOAD_ROOT/$dir/.immich ]] || fail "missing media scope $dir"
done
capture=$saved$IM_STAGE_ROOT/capture-work/capture
for pair in "compose.yaml:$IM_COMPOSE_FILE" "config.yml:$IM_CONFIG_FILE" "environment.env:$IM_ENV_FILE"; do
    cmp -s -- "$capture/${pair%%:*}" "${pair#*:}" || fail 'configuration readback mismatch'
done
grep -q '"repo_digest": "synthetic/image@sha256:' "$capture/capture.json" || fail 'missing retrievable image identity'
python3 -I - "$capture/capture.json" "$temp/mock/db-extensions" <<'PY'
import json
from pathlib import Path
import sys

metadata = json.loads(Path(sys.argv[1]).read_text())
assert type(metadata["postgres_server_version_num"]) is int and metadata["postgres_server_version_num"] == 140019
assert metadata["extensions"] == Path(sys.argv[2]).read_text().splitlines()
PY
gzip -dc -- "$capture/database.sql.gz" | grep -q private-fixture-name.jpg || fail 'missing logical database fixture'
[[ ! -e $saved$IM_DB_DATA_ROOT && ! -e $saved$IM_REPO_CREDENTIAL_FILE ]] || fail 'excluded data captured'
grep -q '^validation=exact_snapshot_media_structure_and_capture_readback$' "$record" || fail 'missing validation record'
grep -qx media-verified "$temp/mock/actions" || fail 'snapshot media listing did not run'
[[ $(<"$IM_CIFS_MOUNT/legacy-mirror/original") == 'historical mirror' &&
    $(<"$IM_CIFS_MOUNT/legacy-dumps/old") == 'historical dump' &&
    $(<"$temp/mock/snapshots/history") == 'previous simulated snapshot' ]] || fail 'historical data changed'
printf 'PASS: numeric PostgreSQL server version, complete extension inventory, exact readback and preserved history\n'

verify_previous_record() {
    [[ -d ${record%/*}/.complete ]] || fail 'previous completed record was removed'
    (cd -- "${record%/*}" && sha256sum -c --status SHA256SUMS) || fail 'previous record was changed'
    [[ -f $temp/mock/snapshots/$first_snapshot/info ]] || fail 'previous snapshot was removed'
}
first_snapshot=$snapshot
for test in missing_media_dir missing_marker wrong_media_dir_type wrong_marker_type marker_changed media_inspection_failed; do
    reset_case "$test"
    run_status 74
    grep -qx snapshot "$temp/mock/actions" || fail 'media verification fault not exercised'
    no_success
    complete_count 1
    verify_previous_record
done
printf 'PASS: actual media structure, empty marker readback and fail-closed media checks\n'

for test in cancel_database cancel_backup cancel_verification; do
    reset_case "$test"
    bash "$script" > "$temp/mock/log" 2>&1 &
    worker=$!
    for ((attempt=0; attempt<250; attempt++)); do
        [[ ! -f $temp/mock/ready ]] || break
        sleep 0.02
    done
    [[ -f $temp/mock/ready ]] || fail "$test did not reach the held operation"
    read -r operation_pid descendant_pid < "$temp/mock/actors"
    kill -TERM "$worker"
    for ((attempt=0; attempt<250; attempt++)); do
        kill -0 "$worker" 2>/dev/null || break
        sleep 0.02
    done
    if kill -0 "$worker" 2>/dev/null; then fail "$test did not cancel promptly"; fi
    status=0
    wait "$worker" || status=$?
    worker=
    [[ $status == 143 ]] || fail "$test returned $status after interruption"
    [[ -f $temp/mock/operation-terminated && -f $temp/mock/descendant-terminated ]] ||
        fail "$test lost staging or released the lock before child termination"
    for pid in "$operation_pid" "$descendant_pid"; do
        if kill -0 "$pid" 2>/dev/null; then fail "$test left a child process"; fi
    done
    check_run_cleanup
    no_success
    complete_count 1
    verify_previous_record
    flock -n "$IM_LOCK_FILE" true || fail "$test left the lock held"
done
printf 'PASS: prompt signal cancellation, child termination, owned cleanup and lock handoff\n'

reset_case non_atomic
run_status 0
complete_count 2
records=()
while IFS= read -r item; do records+=("$item/recovery-point.txt"); done < <(find "$IM_RECORD_ROOT" -name .complete -printf '%h\n')
for item in "${records[@]}"; do
    if [[ $item != "$record" ]]; then
        snapshot=$(sed -n 's/^snapshot_id=//p' "$item")
    fi
done
saved=$temp/mock/snapshots/$snapshot
[[ ! -e $saved$IM_UPLOAD_ROOT/upload/private-fixture-name.jpg ]] || fail 'non-atomic race not reproduced'
gzip -dc -- "$saved$IM_STAGE_ROOT/capture-work/capture/database.sql.gz" |
    grep -q private-fixture-name.jpg || fail 'missing pre-deletion database reference'
printf 'PASS: database-first ordering still allows a database-to-media race\n'

if [[ -n $real_restic && $("$real_restic" version) == 'restic 0.16.4 '* ]]; then
    export IM_REPOSITORY=$IM_CIFS_MOUNT/disposable-real-repo IM_RECORD_ROOT=$IM_CIFS_MOUNT/real-records
    mkdir -- "$IM_REPOSITORY" "$IM_RECORD_ROOT"
    printf '%s\n' "$IM_REPOSITORY" > "$temp/mock/expected-repo"
    real() {
        env -i PATH=/usr/bin:/bin HOME="$temp" "$real_restic" --no-cache \
            --repo "$IM_REPOSITORY" --password-file "$IM_REPO_CREDENTIAL_FILE" "$@"
    }
    real init >/dev/null
    IM_REPOSITORY_ID=$(real cat config | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["id"])')
    printf 'retained original\n' > "$IM_UPLOAD_ROOT/upload/private-fixture-name.jpg"
    printf 'nonempty synthetic storage marker\n' > "$IM_UPLOAD_ROOT/upload/.immich"
    reset_case real
    run_status 0
    complete_count 1
    grep -qx actual-media-list "$temp/mock/actions" || fail 'actual Restic media listing did not run'
    first_record=$(find "$IM_RECORD_ROOT" -name .complete -printf '%h\n')/recovery-point.txt
    first=$(sed -n 's/^snapshot_id=//p' "$first_record")
    rm -- "$IM_UPLOAD_ROOT/upload/private-fixture-name.jpg"
    reset_case real
    run_status 0
    complete_count 2
    second=
    while IFS= read -r item; do
        if [[ $item != "$first_record" ]]; then
            second=$(sed -n 's/^snapshot_id=//p' "$item")
        fi
    done < <(find "$IM_RECORD_ROOT" -name recovery-point.txt -print)
    [[ -n $second && $second != "$first" ]] || fail 'missing second snapshot identity'
    real --json snapshots "$second" | python3 -I -c '
import json, sys
items = json.load(sys.stdin)
assert len(items) == 1 and items[0]["parent"] == sys.argv[1]
' "$first"
    if real dump "$second" "$IM_UPLOAD_ROOT/upload/private-fixture-name.jpg" >/dev/null 2>&1; then
        fail 'deleted original still appears in the second snapshot'
    fi
    [[ $(real dump "$first" "$IM_UPLOAD_ROOT/upload/private-fixture-name.jpg") == 'retained original' ]] ||
        fail 'deleted original unavailable in retained snapshot'
    real dump "$first" "$IM_STAGE_ROOT/capture-work/capture/environment.env" |
        cmp -s -- "$IM_ENV_FILE" - || fail 'actual repository config recovery failed'
    real dump "$first" "$IM_STAGE_ROOT/capture-work/capture/database.sql.gz" | gzip -dc |
        grep -q 'fixture PostgreSQL export' || fail 'actual repository database recovery failed'
    printf 'PASS: disposable Restic 0.16.4 encrypted snapshots and deleted-original recovery\n'
else
    printf 'SKIP: compatible Restic 0.16.4 unavailable for disposable repository test\n'
fi
