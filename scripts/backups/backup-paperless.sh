#!/usr/bin/env bash
set -euo pipefail
umask 077

script_dir=$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=scripts/backups/lib/backup-common.sh
source "$script_dir/lib/backup-common.sh"

work= work_identity= operation_pid= interrupted=0
operation_starting=false recovering=false recovery_done=false
rdb_checker= broker_prefix= watched_since= app_phase= coordination_deadline=
transition_known=false
declare -A ids=() original=() pending=() supervised=()
producers=(svc-webserver svc-consumer svc-scheduler)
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

docker_timed() {
    local seconds=$1
    shift
    DOCKER_CONTEXT= DOCKER_HOST= timeout --foreground --kill-after=2s "${seconds}s" \
        docker --host "unix://$PL_DOCKER_SOCKET" "$@" </dev/null
}

docker_local() {
    docker_timed "$@" 2>/dev/null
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

preflight_destination() {
    local status=0
    check_destination || status=$?
    (( status == 75 )) || return "$status"

    # Confirm the configured identity independently of a failed automount.
    # A reachable listener, permission error or unknown error is inconclusive.
    local unit identity
    unit=$(systemd-escape --path --suffix=mount "$PL_CIFS_MOUNT") || return 64
    identity=$(timeout 5s systemctl show "$unit" --value --property=What --property=Type 2>/dev/null) ||
        return 64
    [[ $identity == "$PL_CIFS_SOURCE"$'\n'cifs ]] || return 64
    identity=$(timeout 5s findmnt --kernel --nocanonicalize --mountpoint "$PL_CIFS_MOUNT" \
        --raw --noheadings --output FSTYPE,SOURCE 2>/dev/null) || return 64
    local row
    while IFS= read -r row; do
        [[ $row == 'autofs systemd-1' || $row == "cifs $PL_CIFS_SOURCE" ]] || return 64
    done <<< "$identity"
    timeout --kill-after=2s 8s python3 -I - "$PL_CIFS_MOUNT" "$PL_CIFS_SOURCE" "$identity" 2>/dev/null <<'PY'
import errno
import os
import socket
import sys

mount, source, mount_table = sys.argv[1:]
host = source.split("/")[2].strip("[]")
transport_errors = {errno.ECONNREFUSED, errno.ECONNRESET, errno.EHOSTDOWN,
                    errno.EHOSTUNREACH, errno.ENETUNREACH, errno.ETIMEDOUT}
try:
    os.stat(mount + "/.")
except OSError as error:
    # A cold systemd automount reports ENODEV to the caller when the
    # configured CIFS mount could not be established. Confirm TCP below.
    cold_failure = mount_table == "autofs systemd-1" and error.errno == errno.ENODEV
    if error.errno not in transport_errors and not cold_failure:
        sys.exit(64)
else:
    sys.exit(64)
try:
    with socket.create_connection((host, 445), timeout=3):
        pass
except OSError as error:
    if error.errno in transport_errors or isinstance(error, TimeoutError):
        sys.exit(75)
sys.exit(64)
PY
    status=$?
    [[ $status == 75 ]] && return 75
    return 64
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
    [[ -O $PL_ENV_FILE && $(stat -c '%a' -- "$PL_ENV_FILE" 2>/dev/null) =~ ^[46]00$ ]] || return 64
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
require(re.fullmatch(r"(?:docker\.io/)?valkey/valkey(?::9[.\w-]*(?:@sha256:[a-f0-9]{64})?|@sha256:[a-f0-9]{64})",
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
    for role in app db broker; do
        is_running "${original[$role]}" || return 64
    done
    image=$(docker_local 10 image inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' \
        "$(python3 -I -c 'import json,sys; print(json.load(sys.stdin)["image_id"])' < "$work/app.json")") ||
        return 64
    [[ $'\n'$image$'\n' == *$'\n'"$PL_APP_IMAGE_DIGEST"$'\n'* ]] || return 64
    state=$(docker_local 5 inspect --type container --format \
        '{{.Path}} {{json .Args}} {{with index .Config "StopSignal"}}{{.}}{{end}} {{.HostConfig.LogConfig.Type}}' \
        "${ids[app]}") ||
        return 64
    case "$state" in
        '/init []  json-file'|'/init [] SIGTERM json-file'|'/init []  local'|'/init [] SIGTERM local') ;;
        *) return 64 ;;
    esac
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
    template+='{{if or (eq $key "PAPERLESS_DBURL") (eq $key "PAPERLESS_DBSLAVE") (eq $key "PAPERLESS_EMPTY_TRASH_DIR") (eq $key "PAPERLESS_TRASH_DIR") (eq $key "PAPERLESS_CONFIGURATION_PATH") (eq $key "PAPERLESS_CONSUMER_DISABLE") (eq $key "PAPERLESS_ENABLE_FLOWER") (eq $key "REMAP_SIGTERM") (eq $key "GRANIAN_WORKERS_KILL_TIMEOUT") (eq $key "S6_KILL_GRACETIME")}}{{println "unsupported"}}{{end}}{{end}}'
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

app_exec() {
    local seconds=$1
    shift
    docker_local "$seconds" exec "${ids[app]}" "$@"
}

worker_probe() {
    app_exec "$1" /command/with-contenv /command/s6-setuidgid paperless \
        /usr/local/bin/python3 -c '
import http.client
import os
import re
import socket
import sys

import celery
import kombu

sys.path.insert(0, "/usr/src/paperless/src")
from paperless.celery import app
from django.conf import settings

mode = sys.argv[1]
node = "celery@" + socket.gethostname()

def request(name):
    # Inspect flattens duplicate node names. Check the raw replies first.
    replies = app.control.broadcast(name, reply=True, timeout=0.65)
    if len(replies) != 1 or set(replies[0]) != {node}:
        sys.exit(2)
    return replies[0][node]

if mode == "topology":
    connection = app.connection_for_read()
    options = app.conf.broker_transport_options
    prefix = options.get("global_keyprefix", "")
    if (celery.__version__ != "5.7.0" or kombu.__version__ != "5.7.0"
        or connection.transport_cls != "redis" or connection.hostname != "broker"
        or connection.port != 6379 or connection.virtual_host not in (None, "/", "0", 0)
        or connection.userid or connection.password or set(options) - {"global_keyprefix"}
        or not isinstance(prefix, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{0,64}", prefix)
        or app.conf.task_default_queue != "celery" or not app.conf.worker_enable_remote_control
        or str(settings.SCRATCH_DIR) != "/tmp/paperless"):
        sys.exit(2)
    if [queue["name"] for queue in request("active_queues")] != ["celery"]:
        sys.exit(2)
    print("prefix=" + prefix)
elif mode == "drain":
    # Signed inspection replies for real documents reference Django models.
    import django
    django.setup()
    groups = [request(name) for name in ("active", "reserved", "scheduled")]
    if any(not isinstance(group, list) for group in groups):
        sys.exit(2)
    print("busy" if any(groups) else "idle")
elif mode == "ready":
    http = http.client.HTTPConnection("localhost", 8000, timeout=1)
    http.request("GET", "/")
    if http.getresponse().status not in (200, 302):
        sys.exit(2)
    http.close()
    if request("ping") != {"ok": "pong"}:
        sys.exit(2)
    print("ready")
elif mode == "frozen":
    # A pending API input can exist outside the captured binds even after
    # early acknowledgement or a failed task. Keep it intact for review.
    def fail(error):
        raise error
    for path, directories, files in os.walk(settings.SCRATCH_DIR, onerror=fail):
        if files or any(os.path.islink(os.path.join(path, name)) for name in directories):
            sys.exit(2)
    print("empty")
else:
    sys.exit(2)
' "$2"
}

supervisor_state() {
    app_exec "$1" /command/s6-svstat -o up,wantedup,ready,exitcode,signum,pid,updownsince \
        "/run/service/$2"
}

app_services_up() {
    local seconds=$1 name state
    for name in "${producers[@]}" svc-worker; do
        state=$(supervisor_state "$seconds" "$name") && [[ $state == 'true true '* ]] || return 1
    done
    state=$(supervisor_state "$seconds" svc-flower) && [[ $state == 'false false '* ]]
}

check_app_topology() {
    local graph result name
    # These reverse dependencies include the overlay legacy-services oneshot.
    for name in svc-webserver svc-worker; do
        graph=$(app_exec 5 /command/s6-rc -d listall "$name" | LC_ALL=C sort) || return 64
        case "$name:$graph" in
            $'svc-webserver:legacy-services\nsvc-webserver'|\
            $'svc-worker:legacy-services\nsvc-flower\nsvc-scheduler\nsvc-webserver\nsvc-worker') ;;
            *) return 64 ;;
        esac
    done
    graph=$(app_exec 5 /command/s6-rc -d listall "${producers[@]}" | LC_ALL=C sort) || return 64
    [[ $graph == $'legacy-services\nsvc-consumer\nsvc-flower\nsvc-scheduler\nsvc-webserver' ]] || return 64
    graph=$(app_exec 5 /command/s6-rc-db list longruns | LC_ALL=C sort) || return 64
    [[ $graph == $'s6rc-fdholder\ns6rc-oneshot-runner\nsvc-consumer\nsvc-flower\nsvc-scheduler\nsvc-webserver\nsvc-worker' ]] ||
        return 64
    app_exec 5 /bin/sh -ec 'test ! -d /etc/services.d || test -z "$(ls -A /etc/services.d)"' || return 64
    app_services_up 5 && app_probe_ready 5 || return 64
    result=$(worker_probe 8 topology) && [[ $result =~ ^prefix=([A-Za-z0-9_.:-]{0,64})$ ]] || return 64
    broker_prefix=${BASH_REMATCH[1]}
}

app_probe_ready() { [[ $(worker_probe "$1" ready) == ready ]]; }

broker_deliveries() {
    local count
    count=$(broker_cli "$1" -n 0 EVAL_RO '
        local prefix = ARGV[1]
        local count = redis.call("HLEN", prefix .. "unacked") + redis.call("ZCARD", prefix .. "unacked_index")
        for _, priority in ipairs({0, 3, 6, 9}) do
            local queue = prefix .. "celery"
            if priority ~= 0 then queue = queue .. string.char(6, 22) .. priority end
            count = count + redis.call("LLEN", queue)
        end
        return count
    ' 0 "$broker_prefix") || return 74
    [[ $count =~ ^[0-9]+$ ]] || return 74
    printf '%s\n' "$count"
}

remaining_millis() {
    local now
    now=$(monotonic_ticks) && (( $1 > now )) || return 74
    printf '%s\n' "$((($1 - now) * 10))"
}

transition() {
    local deadline=$1 direction=$2 milliseconds
    shift 2
    milliseconds=$(remaining_millis "$deadline") || return 74
    # The in-container bound expires before the Docker client. Let s6 report
    # completion or timeout even when the launcher requests cancellation.
    app_exec "$(( (milliseconds + 999) / 1000 + 3 ))" /command/s6-rc \
        -t "$milliseconds" "$direction" change "$@" >/dev/null
}

flower_disabled() {
    local state
    state=$(supervisor_state "$1" svc-flower) && [[ $state == 'false false '* ]]
}

verify_service_exit() {
    local name=$1 state up wanted ready exitcode signum pid changed
    state=$(supervisor_state 2 "$name") || return 74
    read -r up wanted ready exitcode signum pid changed <<< "$state"
    [[ $up == false && $wanted == false && $pid == -1 && $changed == @* &&
        $changed != "${supervised[$name]##* }" ]] || return 74
    if [[ $name == svc-consumer ]]; then
        [[ $exitcode == -1 && $signum == 15 ]]
    else
        [[ $exitcode == 0 && $signum == -1 ]]
    fi
}

phase_log() {
    local ticks
    ticks=$(monotonic_ticks) || return 0
    printf 'job=paperless event=%s monotonic_cs=%s\n' "$1" "$ticks" >&2
}

pause_services() {
    local phase=$1 status=0
    shift
    operation_starting=true
    pending[app]=yes
    app_phase=$phase
    transition_known=false
    transition "$coordination_deadline" -d "$@" || status=$?
    case $status in 0|1|2) transition_known=true ;; esac
    operation_starting=false
    (( interrupted == 0 )) || return "$interrupted"
    (( status == 0 )) || return 74
}

coordinate_writers() {
    local name now result deliveries millis status=0 busy_reported=false
    now=$(monotonic_ticks) || return 74
    coordination_deadline=$((now + PL_COORDINATION_TIMEOUT * 100))
    for name in "${producers[@]}" svc-worker; do
        supervised[$name]=$(supervisor_state 2 "$name") &&
            [[ ${supervised[$name]} == 'true true '* ]] || return 74
    done
    phase_log coordination_started
    pause_services producers "${producers[@]}" || return "$?"
    for name in "${producers[@]}"; do verify_service_exit "$name" || return 74; done
    flower_disabled 2 || return 74
    phase_log producers_fenced
    while millis=$(remaining_millis "$coordination_deadline"); do
        (( millis >= 8000 )) || return 74
        result=$(worker_probe 8 drain) || return 74
        deliveries=$(broker_deliveries 2) || return 74
        case "$result:$deliveries" in
            idle:0) break ;;
            idle:*|busy:*)
                if [[ $busy_reported == false ]]; then
                    phase_log worker_busy
                    busy_reported=true
                fi
                sleep 0.5 ;;
            *) return 74 ;;
        esac
    done
    remaining_millis "$coordination_deadline" >/dev/null || return 74
    phase_log worker_drained
    result=$(supervisor_state 2 svc-worker) && [[ $result == "${supervised[svc-worker]}" ]] || return 74
    pause_services worker svc-worker || return "$?"
    verify_service_exit svc-worker || return 74
    for name in "${producers[@]}"; do verify_service_exit "$name" || return 74; done
    [[ $(broker_deliveries 2) == 0 && $(worker_probe 5 frozen) == empty ]] || return 74
    result=$(pg_local 5 psql -XAt --set=ON_ERROR_STOP=on --command \
        "SELECT EXISTS (SELECT 1 FROM documents_paperlesstask WHERE status IN ('pending', 'started'));") ||
        return 74
    [[ $result == f ]] || return 74
    # Capture both Docker log streams privately. Task failures with an ordinary
    # terminal result are allowed if no unfinished delivery or scratch remains.
    docker_timed 5 logs --since "$watched_since" "${ids[app]}" > "$work/worker.log" 2>&1 || return 74
    grep -Fq 'Warm shutdown (MainProcess)' "$work/worker.log" || return 74
    grep -Eiq 'WorkerLostError|Hard time limit|TimeLimitExceeded|exited with.*signal|Cold Shutdown|Restoring [1-9][0-9]* unacknowledged' \
        "$work/worker.log" || status=$?
    [[ $status == 1 ]] && remaining_millis "$coordination_deadline" >/dev/null || return 74
    phase_log worker_stopped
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
    version=$(broker_cli 5 INFO server) || return 64
    [[ $version =~ (^|[[:space:]])valkey_version:9\.2\.2([[:space:]]|$) ]] || return 64
    # Whole-file compression adds a wrapper outside the supported RDB header.
    reply=$(broker_cli 5 CONFIG GET dir dbfilename save appendonly rdbchecksum rdbcompression) || return 64
    python3 -I -c '
import sys
lines = sys.argv[1].splitlines()
config = dict(zip(lines[::2], lines[1::2]))
sys.exit(len(lines) != 12 or set(config) != {"dir", "dbfilename", "save", "appendonly", "rdbchecksum", "rdbcompression"}
         or config["dir"] != "/data" or config["dbfilename"] != "dump.rdb"
         or config["appendonly"] != "no" or config["rdbchecksum"] != "yes" or not config["save"].strip()
         or config["rdbcompression"] not in {"yes", "no", "lzf"})
' "$reply" 2>/dev/null || return 64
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
    local role=$1 state status=0
    state=$(service_state "$role") && [[ $state == "${original[$role]}" ]] || return 74
    if is_running "$state"; then
        operation_starting=true
        pending[$role]=stopping
        if [[ $role == app ]]; then app_phase=stopping; fi
        # A failed client does not prove that the daemon dropped the request.
        # Recovery won't start the container while that stop is still ambiguous.
        docker_local "$((PL_STOP_TIMEOUT + 10))" stop --time "$PL_STOP_TIMEOUT" "${ids[$role]}" >/dev/null ||
            status=74
        if (( status == 0 )); then pending[$role]=stopped; fi
        operation_starting=false
        (( interrupted == 0 )) || return "$interrupted"
        (( status == 0 )) || return "$status"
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

service_exited() {
    local state
    state=$(service_state "$2") && [[ $state == exited\ * ]]
}

app_exited() { service_exited "$1" app; }
broker_exited() { service_exited "$1" broker; }

app_transition_settled() {
    local seconds=$1 name state
    local -a affected=("${producers[@]}")
    if [[ $app_phase == worker ]]; then affected+=(svc-worker); fi
    flower_disabled "$seconds" || return 1
    app_exec "$seconds" /bin/sh -ec '
        for path in /proc/[0-9]*/comm; do
            if read -r name 2>/dev/null < "$path"; then
                case "$name" in s6-rc|s6-svc|s6-svwait) exit 1 ;; esac
            fi
        done
    ' || return 1
    for name in "${affected[@]}"; do
        state=$(supervisor_state "$seconds" "$name") || return 1
        if [[ $state == 'false false '*' -1 @'* ]]; then continue; fi
        # After a known s6-rc exit, an unchanged supervisor that still wants
        # its original process up was never sent a down transition.
        [[ $transition_known == true && $state == "${supervised[$name]}" ]] || return 1
    done
}

restore_service() {
    local role=$1 state
    [[ -n ${pending[$role]-} ]] || return 0
    if [[ ${pending[$role]} == stopping ]]; then
        wait_ready "${role}_exited" "$PL_STOP_TIMEOUT" || return 70
    fi
    state=$(service_state "$role") || state=
    if [[ -z $state ]] && (( interrupted != 0 )); then state=$(service_state "$role") || state=; fi
    if [[ $state == exited\ * ]]; then
        docker_local 20 start "${ids[$role]}" >/dev/null || return 70
        state=$(service_state "$role") || return 70
    fi
    is_running "$state" || return 70
}

recover_app() {
    local state now deadline
    local -a affected=("${producers[@]}")
    state=$(service_state app) || return 70
    if [[ $app_phase != stopping ]] && is_running "$state"; then
        now=$(monotonic_ticks) || return 70
        deadline=$((now + PL_APP_READY_DEADLINE * 100))
        if [[ $app_phase == worker ]]; then affected+=(svc-worker); fi
        # Complete the down transition once old helpers and target processes
        # settle. After an s6-rc timeout its database can still mark an exited
        # service as up, so an up request alone can skip restarting it.
        wait_ready app_transition_settled "$PL_APP_READY_DEADLINE" &&
            transition "$deadline" -d "${affected[@]}" &&
            transition "$deadline" -u legacy-services || return 70
    else
        restore_service app || return 70
    fi
    wait_ready app_probe_ready "$PL_APP_READY_DEADLINE" && app_services_up 3 || return 70
    unset 'pending[app]'
    phase_log application_ready
}

recover_services() {
    local broker_ok=true status=0
    [[ $recovery_done == false ]] || return 0
    recovering=true
    if [[ -n ${pending[broker]-} || -n ${pending[app]-} ]]; then
        if restore_service broker && wait_ready broker_ready "$PL_BROKER_READY_DEADLINE"; then
            unset 'pending[broker]'
        else
            backup_log paperless-broker service_recovery_failed
            broker_ok=false
            status=70
        fi
    fi
    if [[ -n ${pending[app]-} ]]; then
        if [[ $broker_ok == true ]] && ! wait_ready database_ready "$PL_DB_READY_DEADLINE"; then
            backup_log paperless-db service_recovery_failed
            status=70
        fi
        if (( status != 0 )) || ! recover_app; then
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
    local size status=0
    coordinate_writers || status=$?
    if (( status != 0 )); then
        phase_log coordination_failed
        return "$status"
    fi
    stop_service app || return "$?"
    run_operation broker_cli "$PL_OP_TIMEOUT" SAVE > "$work/redis-save" || return 74
    [[ $(<"$work/redis-save") == OK ]] || return 74
    stop_service broker || return "$?"
    check_rdb || return 74
    verify_quiescence || return 74

    capture_started=$(date -u +%FT%TZ) || return 74
    phase_log capture_started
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
    phase_log capture_ended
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
    watched_since=$(date -u +%Y-%m-%dT%H:%M:%S.%NZ) || return 74
    check_source || return 64
    enough_space "$PL_STAGE_ROOT" "$((2 * (PL_CAPTURE_BUDGET + PL_DB_BUDGET) + 16777216))" || return 74

    work=$(mktemp -d -- "$PL_STAGE_ROOT/.paperless-XXXXXXXXXX") || return 74
    work_identity=$(stat -Lc '%d:%i' -- "$work") || return 74
    mkdir -- "$work/artifacts" || return 74
    if ! { check_services && check_app_config && check_broker && check_app_topology; }; then
        phase_log unsupported_topology
        return 64
    fi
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
    preflight_destination || return "$?"
    enough_space "$PL_RECORD_ROOT" "$((PL_CAPTURE_BUDGET + PL_DB_BUDGET + PL_DEST_RESERVE + 16777216))" ||
        return 74
    # A real create proves write access before interrupting the application.
    backup_begin_set "$PL_RECORD_ROOT" || return 74
    check_destination && on_mount "$BACKUP_STAGE_DIR" "$PL_CIFS_MOUNT" || return 74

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
    for name in PL_COORDINATION_TIMEOUT PL_APP_READY_DEADLINE; do
        [[ ${!name-} =~ ^[1-9][0-9]{0,2}$ ]] && (( ${!name} <= 300 )) || return 64
    done
    [[ ( ${PL_EXECUTION-} == scheduled || ${PL_WRITERS_PAUSED-} == yes ) &&
        ${PL_APP_IMAGE_DIGEST-} == 'ghcr.io/paperless-ngx/paperless-ngx@sha256:1b19c2776eac9188d3ce2dde9795ef97260c190ba8ad5abf77a3f8a74e2125d0' &&
        ${PL_SOURCE_FSTYPE-} =~ ^(ext4|xfs|btrfs|zfs)$ &&
        -n ${PL_SOURCE_DEVICE-} && ${PL_CIFS_SOURCE-} == //* && -S $PL_DOCKER_SOCKET &&
        $PL_STORAGE_ROOT == "${PL_SOURCE_MOUNT%/}/"* && $PL_COMPOSE_FILE == "$PL_STORAGE_ROOT/compose.yaml" &&
        $PL_ENV_FILE == "$PL_STORAGE_ROOT/.env" && $PL_RECORD_ROOT == "$PL_CIFS_MOUNT/"* &&
        $PL_STAGE_ROOT != "$PL_STORAGE_ROOT" && $PL_STAGE_ROOT != "$PL_STORAGE_ROOT/"* &&
        $PL_STORAGE_ROOT != "$PL_STAGE_ROOT/"* && $PL_LOCK_FILE == "$PL_STAGE_ROOT/"* &&
        ${PL_LOCK_FILE##*/} =~ ^[A-Za-z0-9_.-]+\.lock$ &&
        ${PL_LOCK_FILE#"$PL_STAGE_ROOT/"} != */* && ! -L $PL_LOCK_FILE &&
        ( ! -e $PL_LOCK_FILE || ( -f $PL_LOCK_FILE && -O $PL_LOCK_FILE ) ) ]] || return 64
    for name in docker python3 timeout findmnt mountpoint realpath df du stat flock ps sleep awk \
        date head tar gzip sha256sum cmp wc cp mkdir mktemp mv rm rmdir sort grep systemctl systemd-escape; do
        command -v "$name" >/dev/null || return 64
    done
    rdb_checker=$(command -v valkey-check-rdb) || return 64
    [[ $rdb_checker == /* && -x $rdb_checker &&
        $(sha256sum -- "$rdb_checker") == '052861caa2c7304b396b62f25b9996e5acd65c6ed913b97ca8dc8cfeec1b4f24  '* ]] ||
        return 64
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
