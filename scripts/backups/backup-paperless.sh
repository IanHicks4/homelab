#!/usr/bin/env bash
set -euo pipefail
umask 077

script_dir=$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=scripts/backups/lib/backup-common.sh
source "$script_dir/lib/backup-common.sh"

work= work_identity= operation_pid= interrupted=0
operation_starting=false recovering=false recovery_done=false
rdb_checker=
declare -A ids=() original=() pending=()
app_paths=(compose.yaml .env data media export consume)
artifacts=(application.tar.gz database.sql.gz broker.tar.gz capture.json)

outcome() {
    case $1 in
        64) backup_log paperless invalid_input ;;
        73) backup_log paperless lock_contended ;;
        75) backup_log paperless destination_unavailable ;;
        70) : ;; # The worker emits service-specific failures.
        *) backup_log paperless backup_failed ;;
    esac
}

docker_local() {
    local seconds=$1
    shift
    DOCKER_CONTEXT= DOCKER_HOST= timeout --foreground --kill-after=2s "${seconds}s" \
        docker --host "unix://$PL_DOCKER_SOCKET" "$@" 2>/dev/null </dev/null
}

handle_signal() {
    if [[ $operation_starting == true || $recovering == true ]]; then
        (( interrupted != 0 )) || interrupted=$1
    else
        exit "$1"
    fi
}

operation_alive() {
    local processes
    kill -0 -- "-$operation_pid" 2>/dev/null || return 1
    processes=$(ps -e -o pgid=,stat= 2>/dev/null) || return 0
    awk -v group="$operation_pid" '$1 == group && $2 !~ /^Z/ { live=1 } END { exit !live }' \
        <<< "$processes"
}

stop_operation() {
    local attempt
    [[ -n $operation_pid ]] || return 0
    if operation_alive; then
        kill -TERM -- "-$operation_pid" 2>/dev/null || :
        for ((attempt=0; attempt<20; attempt++)); do
            operation_alive || break
            sleep 0.1
        done
        if operation_alive; then kill -KILL -- "-$operation_pid" 2>/dev/null || :; fi
    fi
    wait "$operation_pid" 2>/dev/null || :
    while operation_alive; do sleep 0.1; done
    operation_pid=
}

run_operation() {
    local status=0
    operation_starting=true
    set -m
    (
        set +m
        trap ':' TERM
        "$@"
    ) &
    operation_pid=$!
    set +m
    operation_starting=false
    (( interrupted == 0 )) || exit "$interrupted"
    wait "$operation_pid" || status=$?
    if operation_alive; then (( status != 0 )) || status=74; fi
    stop_operation
    return "$status"
}

canonical() {
    [[ $(timeout --kill-after=2s 10s realpath -e -- "$1" 2>/dev/null) == "$1" ]]
}

on_mount() {
    local target
    canonical "$1" || return 64
    target=$(timeout --kill-after=2s 10s findmnt --kernel --target "$1" --uniq --noheadings --raw \
        --output TARGET 2>/dev/null) || return 64
    [[ $target == "$2" ]] || return 64
}

no_nested_mounts() {
    local mounts target
    mounts=$(backup_mount_targets 10 2>/dev/null) || return 64
    while IFS= read -r target; do
        [[ $target != "$1/"* ]] || return 64
    done <<< "$mounts"
}

check_destination() {
    backup_require_mount destination "$PL_CIFS_MOUNT" cifs "$PL_CIFS_SOURCE" || return "$?"
    on_mount "$PL_RECORD_ROOT" "$PL_CIFS_MOUNT" && no_nested_mounts "$PL_RECORD_ROOT" || return 64
    timeout --kill-after=2s 10s bash -c '[[ -d $1 && -w $1 && -x $1 ]]' \
        bash "$PL_RECORD_ROOT" 2>/dev/null || return 64
}

enough_space() {
    local available
    available=$(timeout --kill-after=2s 10s df -B1 --output=avail -- "$1" 2>/dev/null) || return 74
    [[ ${available##*$'\n'} =~ ^[[:space:]]*([0-9]+)$ ]] || return 74
    (( 10#${BASH_REMATCH[1]} >= $2 )) || return 74
}

check_source() {
    local file
    backup_require_mount source "$PL_SOURCE_MOUNT" "$PL_SOURCE_FSTYPE" "$PL_SOURCE_DEVICE" || return 64
    on_mount "$PL_STORAGE_ROOT" "$PL_SOURCE_MOUNT" && no_nested_mounts "$PL_STORAGE_ROOT" || return 64
    for file in data media export consume valkey postgres; do
        backup_require_source directory "$PL_STORAGE_ROOT/$file" &&
            on_mount "$PL_STORAGE_ROOT/$file" "$PL_SOURCE_MOUNT" || return 64
    done
    for file in "$PL_COMPOSE_FILE" "$PL_ENV_FILE"; do
        backup_require_source file "$file" && on_mount "$file" "$PL_SOURCE_MOUNT" &&
            [[ -s $file ]] || return 64
    done
    [[ $(stat -c '%a' -- "$PL_ENV_FILE" 2>/dev/null) =~ ^[46]00$ ]] || return 64
}

inspect_service() {
    docker_local 10 inspect --type container --format \
        '{"id":{{json .Id}},"image_id":{{json .Image}},"image_ref":{{json .Config.Image}},"project":{{json (index .Config.Labels "com.docker.compose.project")}},"service":{{json (index .Config.Labels "com.docker.compose.service")}},"mounts":{{json .Mounts}},"networks":{{json .NetworkSettings.Networks}}}' "$1"
}

check_services() {
    local role name identity state image
    for role in app db broker; do
        case $role in
            app) name=$PL_APP_CONTAINER ;;
            db) name=$PL_DB_CONTAINER ;;
            broker) name=$PL_BROKER_CONTAINER ;;
        esac
        inspect_service "$name" > "$work/$role.json" || return 64
    done
    identity=$(python3 -I - "$work" "$PL_STORAGE_ROOT" "$PL_COMPOSE_PROJECT" 2>/dev/null <<'PY'
import json
import pathlib
import re
import sys

work, root, project = sys.argv[1:]
mounts = {
    "app": {f"/usr/src/paperless/{name}": f"{root}/{name}"
            for name in ("data", "media", "export", "consume")},
    "db": {"/var/lib/postgresql": f"{root}/postgres"},
    "broker": {"/data": f"{root}/valkey"},
}

def require(condition):
    if not condition:
        sys.exit(1)

items = {role: json.loads((pathlib.Path(work) / f"{role}.json").read_text()) for role in mounts}
for role, item in items.items():
    require(item["project"] == project and item["service"] == ("paperless-ngx" if role == "app" else role))
    require(re.fullmatch(r"[a-f0-9]{64}", item["id"]))
    require(re.fullmatch(r"sha256:[a-f0-9]{64}", item["image_id"]))
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/@-]*", item["image_ref"]))
    require(len(item["mounts"]) == len(mounts[role]))
    require(all(m["Type"] == "bind" and m["RW"] is True for m in item["mounts"]))
    require({m["Destination"]: m["Source"] for m in item["mounts"]} == mounts[role])
require(len({item["id"] for item in items.values()}) == 3)
for role in ("db", "broker"):
    service = items[role]["networks"]
    require(any(role in (service[net].get("Aliases") or [])
                for net in service.keys() & items["app"]["networks"].keys()))
require(re.fullmatch(r"(?:docker\.io/)?valkey/valkey:9(?:[.\w-]*)(?:@sha256:[a-f0-9]{64})?",
                     items["broker"]["image_ref"]))
print(*(items[role]["id"] for role in ("app", "db", "broker")))
PY
    ) || return 64
    read -r 'ids[app]' 'ids[db]' 'ids[broker]' <<< "$identity" || return 64
    for role in app db broker; do
        state=$(service_state "$role") || return 64
        case $state in
            'running true false false 0 false'|'exited false false false 0 false') ;;
            *) return 64 ;;
        esac
        original[$role]=$state
        image=$(python3 -I -c 'import json,sys; print(json.load(sys.stdin)["image_id"])' \
            < "$work/$role.json" 2>/dev/null) || return 64
        docker_local 10 image inspect --format '{{if .RepoDigests}}{{index .RepoDigests 0}}{{end}}' "$image" \
            > "$work/$role.digest" || return 64
    done
    is_running "${original[db]}" || return 64
    if is_running "${original[app]}"; then is_running "${original[broker]}" || return 64; fi
}

check_app_config() {
    local pair key template result
    local -a expected=(PAPERLESS_DBENGINE=postgresql PAPERLESS_DBHOST=db
        "PAPERLESS_DBNAME=$PL_DB_NAME" "PAPERLESS_DBUSER=$PL_DB_USER"
        PAPERLESS_REDIS=redis://broker:6379 PAPERLESS_DBPORT=5432
        PAPERLESS_DATA_DIR=/usr/src/paperless/data PAPERLESS_MEDIA_ROOT=/usr/src/paperless/media
        PAPERLESS_CONSUMPTION_DIR=/usr/src/paperless/consume PAPERLESS_EXPORT_DIR=/usr/src/paperless/export
        PAPERLESS_MODEL_FILE=/usr/src/paperless/data/classification_model.pickle)
    # Compare inside the formatter. Emit only fixed keys/flags, even for a Redis URI.
    template='{{range .Config.Env}}{{$key := index (split . "=") 0}}'
    for pair in "${expected[@]}"; do
        key=${pair%%=*}
        template+="{{if eq \$key \"$key\"}}{{if eq . \"$pair\"}}{{println \"$key\"}}{{else}}{{println \"unsupported\"}}{{end}}{{end}}"
    done
    template+='{{if or (eq $key "PAPERLESS_DBURL") (eq $key "PAPERLESS_DBSLAVE") (eq $key "PAPERLESS_EMPTY_TRASH_DIR") (eq $key "PAPERLESS_TRASH_DIR") (eq $key "PAPERLESS_CONFIGURATION_PATH")}}{{println "unsupported"}}{{end}}{{end}}'
    result=$(docker_local 10 inspect --type container --format "$template" "${ids[app]}") || return 64
    [[ $result != *unsupported* ]] || return 64
    for key in PAPERLESS_DBENGINE PAPERLESS_DBHOST PAPERLESS_DBNAME PAPERLESS_DBUSER PAPERLESS_REDIS; do
        [[ $'\n'$result$'\n' == *$'\n'"$key"$'\n'* ]] || return 64
    done
}

service_state() {
    docker_local 5 inspect --type container --format \
        '{{.State.Status}} {{.State.Running}} {{.State.Paused}} {{.State.Restarting}} {{.State.ExitCode}} {{.State.OOMKilled}}' \
        "${ids[$1]}"
}

is_running() { [[ $1 == 'running true false false '* ]]; }

pg_local() {
    local seconds=$1 utility=$2
    shift 2
    docker_local "$seconds" exec "${ids[db]}" sh -ec '
        test "${POSTGRES_USER-}" = "$1" && test "${POSTGRES_DB-}" = "$2" || exit 1
        export PGPASSWORD="${POSTGRES_PASSWORD-}"
        unset PGSERVICE PGSERVICEFILE PGHOSTADDR PGOPTIONS
        role=$1 database=$2 utility=$3
        shift 3
        exec "$utility" --host=/var/run/postgresql --port=5432 --username="$role" \
            --dbname="$database" --no-password "$@"
    ' paperless-db "$PL_DB_USER" "$PL_DB_NAME" "$utility" "$@"
}

broker_cli() {
    local seconds=$1
    shift
    docker_local "$seconds" exec "${ids[broker]}" valkey-cli --raw "$@"
}

broker_ready() {
    local reply
    reply=$(broker_cli "$1" PING) && [[ $reply == PONG ]]
}

database_ready() {
    local reply
    reply=$(pg_local "$1" psql -XAt --set=ON_ERROR_STOP=on --command 'SELECT 1;') &&
        [[ $reply == 1 ]]
}

monotonic_ticks() {
    local uptime
    read -r uptime _ </proc/uptime || return 70
    [[ $uptime =~ ^([0-9]+)\.([0-9]{2})$ ]] || return 70
    printf '%s\n' "$((10#${BASH_REMATCH[1]} * 100 + 10#${BASH_REMATCH[2]}))"
}

wait_ready() {
    local probe=$1 budget=$2 now deadline remaining ticks duration
    now=$(monotonic_ticks) || return 70
    deadline=$((now + budget * 100))
    while (( now < deadline )); do
        remaining=$((deadline - now))
        ticks=$((PL_READINESS_PROBE_TIMEOUT * 100))
        (( ticks <= remaining )) || ticks=$remaining
        printf -v duration '%d.%02d' "$((ticks / 100))" "$((ticks % 100))"
        "$probe" "$duration" && return 0

        now=$(monotonic_ticks) || return 70
        remaining=$((deadline - now))
        (( remaining > 0 )) || break
        ticks=$((PL_READINESS_INTERVAL * 100))
        (( ticks <= remaining )) || ticks=$remaining
        printf -v duration '%d.%02d' "$((ticks / 100))" "$((ticks % 100))"
        sleep "$duration" || return 70
        now=$(monotonic_ticks) || return 70
    done
    return 70
}

check_broker() {
    local reply version
    if is_running "${original[broker]}"; then
        version=$(broker_cli 5 INFO server) || return 64
        [[ $version =~ (^|[[:space:]])valkey_version:9\.[0-9]+\.[0-9]+ ]] || return 64
        reply=$(broker_cli 5 CONFIG GET dir dbfilename save appendonly) || return 64
        python3 -I -c '
import sys
lines = sys.argv[1].splitlines()
config = dict(zip(lines[::2], lines[1::2]))
sys.exit(len(lines) != 8 or set(config) != {"dir", "dbfilename", "save", "appendonly"}
         or config["dir"] != "/data" or config["dbfilename"] != "dump.rdb"
         or config["appendonly"] != "no" or not config["save"].strip())
' "$reply" 2>/dev/null || return 64
    else
        [[ ${PL_STOPPED_BROKER_RDB_CONFIRMED-} == yes ]] || return 64
        check_rdb || return 64
    fi
    [[ ! -e $PL_STORAGE_ROOT/valkey/appendonlydir && ! -L $PL_STORAGE_ROOT/valkey/appendonlydir &&
        ! -e $PL_STORAGE_ROOT/valkey/appendonly.aof && ! -L $PL_STORAGE_ROOT/valkey/appendonly.aof ]] || return 64
}

check_rdb() {
    local file=$PL_STORAGE_ROOT/valkey/dump.rdb header
    [[ -f $file && ! -L $file ]] || return 74
    header=$(head -c 9 -- "$file" 2>/dev/null) || return 74
    [[ $header =~ ^(VALKEY[0-9]{3}|REDIS[0-9]{4})$ &&
        $(stat -c '%s' -- "$file") -ge 18 ]] || return 74
}

stop_service() {
    local role=$1 state
    state=$(service_state "$role") && [[ $state == "${original[$role]}" ]] || return 74
    if is_running "$state"; then
        pending[$role]=yes
        docker_local "$((PL_STOP_TIMEOUT + 10))" stop --time "$PL_STOP_TIMEOUT" "${ids[$role]}" >/dev/null ||
            return 74
    fi
    state=$(service_state "$role") && [[ $state == 'exited false false false 0 false' ]] || return 74
}

verify_quiescence() {
    local role state
    for role in app broker; do
        state=$(service_state "$role") && [[ $state == 'exited false false false 0 false' ]] || return 74
    done
    state=$(service_state db) && is_running "$state" || return 74
}

restore_service() {
    local role=$1 state
    [[ ${pending[$role]-} == yes ]] || return 0
    state=$(service_state "$role") || state=
    if [[ -z $state ]] && (( interrupted != 0 )); then state=$(service_state "$role") || state=; fi
    if [[ $state == exited\ * ]]; then
        docker_local 20 start "${ids[$role]}" >/dev/null || return 70
        state=$(service_state "$role") || return 70
    fi
    is_running "$state" || return 70
    if [[ $role == app ]]; then unset 'pending[app]'; fi
}

recover_services() {
    local broker_ok=true status=0
    [[ $recovery_done == false ]] || return 0
    recovering=true
    if [[ ${pending[broker]-} == yes || ${pending[app]-} == yes ]]; then
        if restore_service broker && wait_ready broker_ready "$PL_BROKER_READY_DEADLINE"; then
            unset 'pending[broker]'
        else
            backup_log paperless-broker service_recovery_failed
            broker_ok=false
            status=70
        fi
    fi
    if [[ ${pending[app]-} == yes ]]; then
        if [[ $broker_ok == true ]] && ! wait_ready database_ready "$PL_DB_READY_DEADLINE"; then
            backup_log paperless-db service_recovery_failed
            status=70
        fi
        if (( status != 0 )) || ! restore_service app; then
            backup_log paperless-app service_recovery_failed
            status=70
        fi
    fi
    recovery_done=true
    return "$status"
}

inventory() {
    python3 -I - "$PL_STORAGE_ROOT" "$@" 2>/dev/null <<'PY'
import json
import os
import stat
import sys

root, *paths = sys.argv[1:]
entries = {}
def visit(relative):
    path = os.path.join(root, relative)
    info = os.lstat(path)
    if stat.S_ISDIR(info.st_mode):
        entries[relative] = ["dir", stat.S_IMODE(info.st_mode), info.st_uid, info.st_gid, 0]
        with os.scandir(path) as children:
            for child in children:
                visit(os.path.join(relative, child.name))
    elif stat.S_ISREG(info.st_mode):
        entries[relative] = ["file", stat.S_IMODE(info.st_mode), info.st_uid, info.st_gid, info.st_size]
    else:
        sys.exit(1)
    if relative == ".env" and stat.S_IMODE(info.st_mode) not in (0o400, 0o600):
        sys.exit(1)
for relative in paths:
    visit(relative)
json.dump(entries, sys.stdout)
PY
}

raw_archive() (
    local budget=$1 target=$2
    shift 2
    (( budget >= 1024 )) || return 74
    ulimit -S -f "$((budget / 1024))" || return 74
    timeout --foreground --kill-after=2s "${PL_OP_TIMEOUT}s" tar --numeric-owner --hard-dereference \
        --one-file-system -cf "$target" -C "$PL_STORAGE_ROOT" -- "$@" 2>/dev/null
)

capture_sql() (
    ulimit -S -f "$((PL_DB_BUDGET / 1024))" || return 74
    pg_local "$PL_OP_TIMEOUT" pg_dump --format=plain --no-owner --no-privileges > "$work/database.sql"
)

verify_archive() {
    python3 -I - "$1" "$2" 2>/dev/null <<'PY'
import json
import sys
import tarfile

with open(sys.argv[2], encoding="utf-8") as manifest:
    expected = json.load(manifest)
with tarfile.open(sys.argv[1], "r|gz") as archive:
    for item in archive:
        kind = "dir" if item.isdir() else "file" if item.isfile() else None
        actual = [kind, item.mode, item.uid, item.gid, item.size if item.isfile() else 0]
        if expected.pop(item.name.rstrip("/"), None) != actual:
            sys.exit(1)
sys.exit(bool(expected))
PY
}

validate_captured_rdb() {
    local captured=$work/captured.rdb
    # Check the frozen archive member, never the possibly changed live broker file.
    timeout --foreground --kill-after=2s "${PL_OP_TIMEOUT}s" tar -xOf "$work/broker.tar" \
        -- valkey/dump.rdb > "$captured" 2>/dev/null || return 74
    timeout --foreground --kill-after=2s "${PL_OP_TIMEOUT}s" "$rdb_checker" "$captured" \
        >/dev/null 2>&1 || return 74
    rm -- "$captured" || return 74
}

assemble_artifacts() {
    local name
    validate_captured_rdb || return 74
    for name in application broker; do
        timeout --foreground --kill-after=2s "${PL_OP_TIMEOUT}s" gzip -c -- "$work/$name.tar" \
            > "$work/artifacts/$name.tar.gz" 2>/dev/null || return 74
        verify_archive "$work/artifacts/$name.tar.gz" "$work/$name.inventory" || return 74
    done
    timeout --foreground --kill-after=2s "${PL_OP_TIMEOUT}s" gzip -c -- "$work/database.sql" \
        > "$work/artifacts/database.sql.gz" 2>/dev/null || return 74
    backup_write_manifest "$work/artifacts" "${artifacts[@]}" || return 74
    backup_verify_manifest "$work/artifacts" "${artifacts[@]}"
}

write_capture() {
    python3 -I - "$work" "$PL_DB_NAME" "$PL_DB_USER" "$1" "$2" "$3" 2>/dev/null <<'PY'
import json
import pathlib
import re
import sys

root, database, role, start, db_start, end = sys.argv[1:]
root = pathlib.Path(root)
version, *extensions = (root / "db-details").read_text().splitlines()
if not re.fullmatch(r"18[0-9]{4}", version) or not all(
    re.fullmatch(r"[A-Za-z0-9_-]+=[A-Za-z0-9_.+-]+", extension) for extension in extensions):
    sys.exit(1)
images = {}
for service in ("app", "db", "broker"):
    item = json.loads((root / f"{service}.json").read_text())
    digest = (root / f"{service}.digest").read_text().strip()
    if digest and not re.fullmatch(r"[A-Za-z0-9._:/-]+@sha256:[a-f0-9]{64}", digest):
        sys.exit(1)
    images[service] = {"id": item["image_id"], "reference": item["image_ref"], "repo_digest": digest or None}
capture = {"format": 1, "capture_started_at_utc": start, "database_captured_at_utc": db_start,
           "capture_ended_at_utc": end, "consistency": "quiesced_application_and_broker",
           "database_format": "pg_dump_plain_sql_gzip_no_owner_no_acl",
           "database": database, "restore_role": role, "postgres_server_version_num": int(version),
           "extensions": extensions, "images": images,
           "persistence": {"application": ["compose.yaml", ".env", "data", "media", "export", "consume"],
                           "broker": "valkey/dump.rdb (RDB-only)"}}
(root / "artifacts/capture.json").write_text(json.dumps(capture, indent=2) + "\n")
PY
}

finish_job() {
    local status=$1
    trap - EXIT
    trap '' INT TERM HUP
    stop_operation
    recover_services || { (( status != 0 )) || status=70; }
    backup_cleanup_stage 2>/dev/null || { (( status != 0 )) || status=74; }
    if [[ -n $work ]]; then
        if [[ ! -L $work && -n $work_identity &&
            $(stat -Lc '%d:%i' -- "$work" 2>/dev/null) == "$work_identity" ]] &&
            rm -rf --one-file-system -- "$work" 2>/dev/null; then
            :
        else
            (( status != 0 )) || status=74
        fi
    fi
    rm -f -- "$control/worker" 2>/dev/null || { (( status != 0 )) || status=74; }
    exit "$status"
}

capture_quiesced() {
    local size
    stop_service app || return 74
    if is_running "${original[broker]}"; then
        run_operation broker_cli "$PL_OP_TIMEOUT" SAVE > "$work/redis-save" || return 74
        [[ $(<"$work/redis-save") == OK ]] || return 74
    fi
    stop_service broker || return 74
    check_rdb || return 74
    verify_quiescence || return 74

    capture_started=$(date -u +%FT%TZ) || return 74
    database_started=$(date -u +%FT%TZ) || return 74
    run_operation capture_sql || return 74
    [[ -s $work/database.sql ]] || return 74
    run_operation inventory "${app_paths[@]}" > "$work/application.inventory" || return 74
    run_operation inventory valkey > "$work/broker.inventory" || return 74
    run_operation raw_archive "$PL_CAPTURE_BUDGET" "$work/application.tar" "${app_paths[@]}" || return 74
    size=$(stat -c '%s' -- "$work/application.tar") || return 74
    run_operation raw_archive "$((PL_CAPTURE_BUDGET - size))" "$work/broker.tar" valkey || return 74
    verify_quiescence || return 74
    capture_ended=$(date -u +%FT%TZ) || return 74
}

run_backup() {
    local status=0 version estimated sizes published
    local capture_started= database_started= capture_ended=
    trap 'finish_job "$?"' EXIT
    trap 'handle_signal 143' TERM
    trap 'handle_signal 130' INT
    trap 'handle_signal 129' HUP
    printf '%s\n' "$BASHPID" > "$control/worker" || return 74
    [[ ! -e $control/cancel ]] || return 143
    check_source || return 64
    check_destination || return "$?"
    enough_space "$PL_STAGE_ROOT" "$((2 * (PL_CAPTURE_BUDGET + PL_DB_BUDGET) + 16777216))" &&
        enough_space "$PL_RECORD_ROOT" "$((PL_CAPTURE_BUDGET + PL_DB_BUDGET + PL_DEST_RESERVE + 16777216))" ||
        return 74

    work=$(mktemp -d -- "$PL_STAGE_ROOT/.paperless-XXXXXXXXXX") || return 74
    work_identity=$(stat -Lc '%d:%i' -- "$work") || return 74
    mkdir -- "$work/artifacts" || return 74
    check_services && check_app_config && check_broker || return 64
    version=$(docker_local 10 exec "${ids[db]}" pg_dump --version) || return 64
    [[ $version == 'pg_dump (PostgreSQL) 18.'* ]] || return 64
    pg_local 15 psql -XAt --set=ON_ERROR_STOP=on --command \
        "SELECT current_setting('server_version_num'); SELECT extname || '=' || extversion FROM pg_extension ORDER BY extname;" \
        > "$work/db-details" || return 64
    read -r version < "$work/db-details" && [[ $version =~ ^18[0-9]{4}$ ]] || return 64
    run_operation inventory "${app_paths[@]}" valkey >/dev/null || return 64
    sizes=$(cd -- "$PL_STORAGE_ROOT" && du -sB1 --apparent-size -- "${app_paths[@]}" valkey 2>/dev/null) ||
        return 74
    estimated=$(awk '{ total += $1 } END { printf "%.0f\n", total }' <<< "$sizes")
    [[ $estimated =~ ^[0-9]{1,16}$ ]] && (( estimated < PL_CAPTURE_BUDGET )) || return 74
    check_source || return 64
    check_destination || return "$?"

    capture_quiesced || status=$?
    recover_services || { (( status != 0 )) || status=70; }
    (( status == 0 )) || return "$status"
    recovering=false
    (( interrupted == 0 )) || return "$interrupted"

    write_capture "$capture_started" "$database_started" "$capture_ended" || return 74
    run_operation assemble_artifacts || return 74
    check_destination || return 74
    enough_space "$PL_RECORD_ROOT" "$((PL_CAPTURE_BUDGET + PL_DB_BUDGET + PL_DEST_RESERVE + 16777216))" ||
        return 74
    backup_begin_set "$PL_RECORD_ROOT" || return 74
    check_destination && on_mount "$BACKUP_STAGE_DIR" "$PL_CIFS_MOUNT" || return 74
    run_operation timeout --foreground --kill-after=2s "${PL_OP_TIMEOUT}s" cp -- \
        "${artifacts[@]/#/$work/artifacts/}" "$work/artifacts/SHA256SUMS" "$BACKUP_STAGE_DIR/" 2>/dev/null ||
        return 74
    check_destination && on_mount "$BACKUP_STAGE_DIR" "$PL_CIFS_MOUNT" || return 74
    backup_publish_set "${artifacts[@]}" || return 74
    TZ=UTC printf -v published '%(%FT%TZ)T' -1
    backup_log paperless validated "$BACKUP_RECOVERY_ID"
    printf 'job=paperless event=published recovery_id=%s published_at_utc=%s\n' \
        "$BACKUP_RECOVERY_ID" "$published" >&2
}

clear_control() {
    rm -f -- "$control/worker" "$control/cancel" && rmdir -- "$control"
}

interrupt_job() {
    local status=$1 pid worker_status=0
    trap '' INT TERM HUP
    : > "$control/cancel"
    if [[ -f $control/worker ]] && read -r pid < "$control/worker" && [[ $pid =~ ^[1-9][0-9]*$ ]]; then
        kill -TERM "$pid" 2>/dev/null || :
    fi
    if [[ -n $worker ]]; then
        wait "$worker" || worker_status=$?
        case $worker_status in 70|74) status=$worker_status ;; esac
    fi
    clear_control || :
    outcome "$status"
    exit "$status"
}

check_settings() {
    local name
    PL_BROKER_READY_DEADLINE=${PL_BROKER_READY_DEADLINE-60}
    PL_DB_READY_DEADLINE=${PL_DB_READY_DEADLINE-30}
    PL_READINESS_INTERVAL=${PL_READINESS_INTERVAL-2}
    PL_READINESS_PROBE_TIMEOUT=${PL_READINESS_PROBE_TIMEOUT-5}
    for name in PL_BROKER_READY_DEADLINE PL_DB_READY_DEADLINE PL_READINESS_INTERVAL PL_READINESS_PROBE_TIMEOUT; do
        [[ ${!name} =~ ^[1-9][0-9]{0,3}$ ]] && (( ${!name} <= 3600 )) || return 64
    done
    [[ -r /proc/uptime ]] || return 64
    for name in PL_DOCKER_SOCKET PL_SOURCE_MOUNT PL_STORAGE_ROOT PL_COMPOSE_FILE PL_ENV_FILE \
        PL_STAGE_ROOT PL_LOCK_FILE PL_CIFS_MOUNT PL_RECORD_ROOT; do
        [[ $name == PL_SOURCE_MOUNT && ${!name-} == / ]] && continue
        [[ ${!name-} =~ ^/[A-Za-z0-9._/-]+$ ]] || return 64
    done
    for name in PL_APP_CONTAINER PL_DB_CONTAINER PL_BROKER_CONTAINER PL_COMPOSE_PROJECT PL_DB_NAME PL_DB_USER; do
        [[ ${!name-} =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]] || return 64
    done
    for name in PL_CAPTURE_BUDGET PL_DB_BUDGET PL_DEST_RESERVE PL_OP_TIMEOUT PL_STOP_TIMEOUT; do
        [[ ${!name-} =~ ^[1-9][0-9]{0,14}$ ]] || return 64
    done
    (( PL_CAPTURE_BUDGET >= 1024 && PL_DB_BUDGET >= 1024 && PL_STOP_TIMEOUT <= 300 )) || return 64
    [[ ${PL_WRITERS_PAUSED-} == yes && ${PL_SOURCE_FSTYPE-} =~ ^(ext4|xfs|btrfs|zfs)$ &&
        -n ${PL_SOURCE_DEVICE-} && ${PL_CIFS_SOURCE-} == //* && -S $PL_DOCKER_SOCKET &&
        $PL_STORAGE_ROOT == "${PL_SOURCE_MOUNT%/}/"* && $PL_COMPOSE_FILE == "$PL_STORAGE_ROOT/compose.yaml" &&
        $PL_ENV_FILE == "$PL_STORAGE_ROOT/.env" && $PL_RECORD_ROOT == "$PL_CIFS_MOUNT/"* &&
        $PL_STAGE_ROOT != "$PL_STORAGE_ROOT" && $PL_STAGE_ROOT != "$PL_STORAGE_ROOT/"* &&
        $PL_STORAGE_ROOT != "$PL_STAGE_ROOT/"* && $PL_LOCK_FILE == "$PL_STAGE_ROOT/"* &&
        ${PL_LOCK_FILE##*/} =~ ^[A-Za-z0-9_.-]+\.lock$ &&
        ${PL_LOCK_FILE#"$PL_STAGE_ROOT/"} != */* && ! -L $PL_LOCK_FILE &&
        ( ! -e $PL_LOCK_FILE || ( -f $PL_LOCK_FILE && -O $PL_LOCK_FILE ) ) ]] || return 64
    for name in docker python3 timeout findmnt mountpoint realpath df du stat flock ps sleep awk \
        date head tar gzip sha256sum cmp wc cp mkdir mktemp mv rm rmdir; do
        command -v "$name" >/dev/null || return 64
    done
    rdb_checker=$(command -v valkey-check-rdb) || return 64
    [[ $rdb_checker == /* && -x $rdb_checker ]] || return 64
    canonical "$PL_DOCKER_SOCKET" &&
        backup_require_mount source "$PL_SOURCE_MOUNT" "$PL_SOURCE_FSTYPE" "$PL_SOURCE_DEVICE" &&
        on_mount "$PL_STAGE_ROOT" "$PL_SOURCE_MOUNT" && no_nested_mounts "$PL_STAGE_ROOT" || return 64
    [[ -d $PL_STAGE_ROOT && -O $PL_STAGE_ROOT &&
        $(stat -c '%a' -- "$PL_STAGE_ROOT") == 700 ]] || return 64
}

main() {
    local status=0 worker= control
    check_settings || { outcome 64; return 64; }
    control=$(mktemp -d -- "$PL_STAGE_ROOT/.control-XXXXXXXXXX") || { outcome 74; return 74; }
    trap 'interrupt_job 143' TERM
    trap 'interrupt_job 130' INT
    trap 'interrupt_job 129' HUP
    backup_with_lock "$PL_LOCK_FILE" run_backup &
    worker=$!
    wait "$worker" || status=$?
    trap - INT TERM HUP
    clear_control || { (( status != 0 )) || status=74; }
    if (( status != 0 )); then outcome "$status"; fi
    return "$status"
}

main "$@"
