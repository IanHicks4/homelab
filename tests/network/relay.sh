# Guest only, installed by the offline NoCloud seed.
set -Eeuo pipefail
[[ $EUID == 0 && $0 == /root/aut01.sh && $(hostname) == aut01 &&
   $(systemd-detect-virt) == qemu && $(ls /sys/class/net) == lo ]] || exit 1
# Debian can start a serial login during cloud-final and hang up the script.
if [[ $1 == debian ]]; then
    systemctl mask --runtime --now serial-getty@ttyS0.service
    export SYSTEMD_COLORS=0 SYSTEMD_PAGER=cat
fi
exec >/dev/ttyS0 2>&1
scenario=$1
unit=lab-relay.service
config=/etc/ssh/sshd_config.relay
dir=/etc/ssh/lab-relay
keys=$dir/authorized_keys
backup=/usr/local/sbin/codex-relay-dispatch
automation=/usr/local/libexec/lab-relay/automation
addr=192.0.2.10
boot=$(cat /proc/sys/kernel/random/boot_id)
trap 'echo "AUT01 FAIL line $LINENO"; journalctl -b -u "$unit" -n 8 --no-pager || true; systemctl --no-block poweroff' ERR
pass() { echo "AUT01 PASS $1"; }
listeners() { ss -Hlnt "sport = :2222" | awk '{print $4}'; }
ready() {
    for attempt in {1..30}; do
        if [[ $(listeners) == "$addr:2222" ]]; then
            systemctl is-active "$unit"
            return
        fi
        sleep 1
    done
    return 1
}
stop() {
    systemctl stop "$unit"
    [[ -z $(listeners) ]]
}
echo "AUT01 BOOT $boot"
if [[ $1 == second ]]; then
    [[ $(cat /root/first-boot) != "$boot" ]]
    systemctl is-active cloud-final.service
    systemctl is-enabled "$unit"
    ready
    pass reboot
    stop
    pass cleanup
    echo 'AUT01 COMPLETE relay'
    systemctl --no-block poweroff
    exit 0
fi

for tool in sshd ssh ssh-keygen; do command -v "$tool"; done
dpkg-query -W openssh-server openssh-client systemd libpam-modules
# Record module names only. Leave the image's PAM policy untouched.
awk '/^(account|session)/ {print $1, $3} /^@include/ {print $1, $2}' /etc/pam.d/sshd
if [[ $scenario == debian ]]; then
    . /etc/os-release
    [[ $ID == debian && $VERSION_ID == 13 ]]
    echo "$PRETTY_NAME"
    dpkg-query -W cloud-init libpam0g libpam-systemd
    [[ $(dpkg-query -W -f='${Version}' openssh-server) == 1:10.0p1-* ]]
    grep -E '^[^#].*pam_(unix|systemd|motd|env)\.so' /etc/pam.d/{sshd,common-account,common-session}
    pass D1
else
    pass tools
fi
systemctl mask --now ssh.socket ssh.service
systemctl daemon-reload
systemd-analyze verify "/etc/systemd/system/$unit"
if [[ $scenario == relay ]]; then pass unit; fi

cd /root
umask 022
mkdir -p "$keys" /run/sshd
for user in codex-relay automation-relay operatorlab runner; do
    useradd -M -d /var/empty -s /bin/sh -p '*' "$user"
done
mkdir -p /var/empty
locked() {
    awk -F: '$1 == "codex-relay" && $2 ~ /^!/ {found=1} END {exit !found}' /etc/shadow
}
if [[ $scenario == debian ]]; then
    echo "Checking disposable account"
    usermod -L codex-relay
    locked
    [[ $(stat -c '%u:%g:%a' /var/empty) == 0:0:755 ]]
    [[ -z $(ls -A /var/empty) && ! -e /var/lib/systemd/linger/codex-relay ]]
fi
install -D -m 755 relay_fixture.py "$backup"
install -D -m 755 relay_fixture.py "$automation"
key() { ssh-keygen -q -t ed25519 -N '' -f "$1"; }
key "$dir/host_ed25519"
for id in codex-relay automation-relay operatorlab root invalid admin validation target test; do
    key "$id"
done
for user in codex-relay automation-relay operatorlab root; do
    cp "$user.pub" "$keys/$user"
done
# Check the original endpoint before replacing only the address.
sshd_check() { /usr/sbin/sshd -t -f "$config"; }
effective() { /usr/sbin/sshd -T -f "$config" -C "user=$1,host=local,addr=192.0.2.1"; }
sshd_check
[[ $(effective codex-relay | grep '^listenaddress ') == 'listenaddress 100.91.173.7:2222' ]]
sed -i 's/^ListenAddress 100\.91\.173\.7$/ListenAddress 192.0.2.10/' "$config"
for user in codex-relay automation-relay operatorlab root absent; do
    effective "$user" >policy
    case $user in
        codex-relay) command=$backup ;;
        automation-relay) command=$automation ;;
        *) command=/bin/false ;;
    esac
    echo "$user $command"
    for setting in "listenaddress $addr:2222" "forcecommand $command" \
        "authorizedkeysfile $keys/%u" "hostkey $dir/host_ed25519" \
        'authenticationmethods publickey' 'pubkeyauthentication yes' 'strictmodes yes' \
        'disableforwarding yes' 'permitrootlogin no' 'usepam yes' 'passwordauthentication no' \
        'kbdinteractiveauthentication no' 'permittty no' 'permituserrc no' \
        'permituserenvironment no' 'allowagentforwarding no' 'allowtcpforwarding no' \
        'allowstreamlocalforwarding no' 'x11forwarding no' 'permittunnel no'; do
        grep -Fxq "$setting" policy || { echo "missing $setting"; false; }
    done
    grep "^allowusers " policy
    [[ $(sed -n 's/^allowusers //p' policy | xargs) == 'codex-relay automation-relay' ]]
done

ubuntu_startup() {
    # Type=exec can report success before bind. Wait for an actual failed attempt.
    systemctl start "$unit"
    for attempt in {1..20}; do
        if [[ $(systemctl show -p SubState --value "$unit") == auto-restart ]]; then break; fi
        sleep 0.5
    done
    journalctl -b -u "$unit" --no-pager | grep -i 'cannot assign requested address'
    [[ -z $(listeners) ]]
    pass absent
    ip address add "$addr/32" dev lo
    ready
    pass delayed
    systemctl reset-failed
    systemctl start "$unit"
    systemctl restart "$unit"
    ready
    stop
    stop
    pass lifecycle

    bad_start() {
        systemctl reset-failed
        if systemctl start "$unit"; then return 1; fi
        journalctl -b -u "$unit" --no-pager | grep -i "$1"
        stop
    }
    mv "$dir/host_ed25519" saved
    bad_start 'no hostkeys available'
    mv saved "$dir/host_ed25519"
    pass missing-key
    cp "$config" original
    echo InvalidDirective >>"$config"
    bad_start 'bad configuration option'
    cp original "$config"
    pass invalid-config
    systemctl reset-failed
    systemctl start "$unit"
    ready
}

if [[ $scenario == debian ]]; then
    ip address add "$addr/32" dev lo
    systemctl start "$unit"
    ready
    pass D2
else
    pass policy
    ubuntu_startup
fi

# Separate guest-local servers. Give the admin fixture valid relay keys too,
# so the DenyUsers check cannot pass just because a key is missing.
pin() { awk -v name="$1" '{print name, $1, $2}' "$2.pub" >>known; }
pin "[$addr]:2222" "$dir/host_ed25519"
server() {
    local name=$1 ip=192.0.2.$2 auth=$keys/%u
    if [[ $name != admin ]]; then auth=$keys/$name; fi
    ip address add "$ip/32" dev lo
    key "host-$name"
    pin "$ip" "host-$name"
    cat >"$name.conf" <<CFG
ListenAddress $ip
HostKey /root/host-$name
PidFile /run/$name.pid
AuthenticationMethods publickey
AuthorizedKeysFile $auth
DisableForwarding yes
ForceCommand /bin/echo $name
CFG
    if [[ $name == admin ]]; then
        echo 'DenyUsers codex-relay automation-relay' >>"$name.conf"
    else
        echo 'AllowUsers runner' >>"$name.conf"
        cp "$name.pub" "$keys/$name"
    fi
    /usr/sbin/sshd -f "/root/$name.conf"
}
if [[ $scenario == relay ]]; then server admin 20; fi
server validation 11
server target 12
if [[ $scenario == relay ]]; then server test 13; fi

cat >client <<CFG
Host *
    BatchMode yes
    IdentityAgent none
    IdentitiesOnly yes
    StrictHostKeyChecking yes
    GlobalKnownHostsFile /dev/null
    UserKnownHostsFile /root/known
    UpdateHostKeys no
    ConnectTimeout 15
CFG
client() { timeout 40 ssh -F /root/client "$@" </dev/null; }
relay() { client -p 2222 -i "$1" "${@:3}" "$2@$addr"; }
via() {
    local proxy="ssh -F /root/client -T -p 2222 -i /root/$1 $1@$addr $2"
    client -o "ProxyCommand=$proxy" -i "$4" "runner@192.0.2.$3" identify
}
expect() {
    local code=$1 reason=$2 rc=0
    shift 2
    "$@" >stdout 2>stderr || rc=$?
    cat stderr
    [[ $rc == "$code" && ! -s stdout ]]
    grep -Fq "$reason" stderr
}
deny_auth() { expect 255 'Permission denied (publickey)' "$@"; }
# Compare the complete unauthenticated server greeting through each
# forced command with a direct guest-local connection using the same EOF.
# Normal nested SSH tolerates pre-banner lines, so login alone is insufficient.
stream() {
    local user=$1 selector=$2 ip=192.0.2.$3
    python3 -I - "$ip" >direct <<'PY'
import socket
import sys

with socket.create_connection((sys.argv[1], 22), timeout=10) as peer:
    peer.shutdown(socket.SHUT_WR)
    greeting = peer.makefile("rb").read()
    if not greeting.startswith(b"SSH-2.0-"):
        sys.exit("Missing direct SSH greeting")
    sys.stdout.buffer.write(greeting)
PY
    client -T -p 2222 -i "$user" "$user@$addr" "$selector" >stdout 2>stderr
    cmp direct stdout
    echo "$selector matched $(wc -c <stdout) bytes, stderr $(wc -c <stderr) bytes"
    if [[ $scenario == debian ]]; then [[ ! -s stderr ]]; fi
    via "$user" "$selector" "$3" "$selector" >stdout 2>stderr
    if [[ $scenario == debian ]]; then [[ ! -s stderr ]]; fi
    printf '%s\n' "$selector" | cmp - stdout
}

publickey_only() {
    for method in password keyboard-interactive; do
        deny_auth relay codex-relay codex-relay -T -o "PreferredAuthentications=$method"
    done
}
expire_backup() {
    # PAM account denial can close the connection after the key is accepted.
    chage -E 1 codex-relay
    rc=0
    relay codex-relay codex-relay -T >stdout 2>stderr || rc=$?
    cat stderr
    [[ $rc == 255 && ! -s stdout ]]
    journalctl -b -o cat --no-pager | grep -Ei 'account codex-relay has expired|denied for user codex-relay by PAM account configuration'
}

if [[ $scenario == debian ]]; then
    printf "Host %s\n    BindAddress 127.0.0.1\n" "$addr" >>client
    printf 'restrict,from="127.0.0.1" ' >"$keys/codex-relay"
    cat codex-relay.pub >>"$keys/codex-relay"
    uid=$(id -u codex-relay)
    backup_access() {
        locked
        [[ $(via codex-relay validation 11 validation) == validation ]]
        [[ $(via codex-relay target 12 target) == target ]]
    }
    backup_access
    publickey_only
    pass D3
    expire_backup
    locked
    chage -E -1 codex-relay
    backup_access
    pass D4

    # logind can keep the per-user manager alive after the last disconnect.
    drained() {
        local waited
        for waited in {0..60}; do
            if [[ ! -d /run/user/$uid ]] && ! pgrep -u "$uid" >/dev/null &&
                [[ $(systemctl show -P ActiveState "user@$uid.service") == inactive ]]; then
                echo "Relay cleanup after $waited polls"
                return
            fi
            sleep 1
        done
        ps -u "$uid" -o pid,comm
        return 1
    }
    command -v pgrep
    drained
    journalctl -b -o cat --no-pager >journal
    grep -F 'pam_unix(sshd:session)' journal >sessions
    opened=$(grep -Fcw 'session opened for user codex-relay' sessions)
    closed=$(grep -Fcw 'session closed for user codex-relay' sessions)
    echo "Relay sessions opened=$opened closed=$closed"
    [[ $opened == 4 && $closed == "$opened" ]]
    grep -E "^Started .*User Manager for UID $uid([.]|$)" journal
    grep -E "^Stopped .*User Manager for UID $uid([.]|$)" journal
    pass D5
    stream codex-relay validation 11
    stream codex-relay target 12
    drained
    locked
    stop
    pass D6
    echo 'AUT01 COMPLETE debian'
    systemctl --no-block poweroff
    exit 0
fi

controls() {
    [[ $(via codex-relay validation 11 validation) == validation ]]
    [[ $(via automation-relay test 13 test) == test ]]
    [[ $(client -i operatorlab operatorlab@192.0.2.20 identify) == admin ]]
}
controls
[[ $(via codex-relay target 12 target) == target ]]
pass backup
pass automation
cp known saved-pins
sed -i '1d' known
expect 255 'Host key verification failed' relay codex-relay codex-relay
cp saved-pins known
sed -i '/^192\.0\.2\.13 /d' known
expect 255 'Host key verification failed' via automation-relay test 13 test
cp saved-pins known
pass host-pins
expect 255 "runner@192.0.2.11: Permission denied (publickey)" via codex-relay validation 11 codex-relay
expect 255 "runner@192.0.2.13: Permission denied (publickey)" via automation-relay test 13 validation
pass downstream-auth
for user in operatorlab root absent; do
    deny_auth relay "${user/absent/invalid}" "$user"
done
deny_auth relay invalid codex-relay
deny_auth relay automation-relay codex-relay
deny_auth relay codex-relay automation-relay
pass relay-auth
for user in codex-relay automation-relay; do
    deny_auth client -i "$user" "$user@192.0.2.20"
done
pass admin-auth
deny_command() {
    expect 64 "denied by $2" client -i "$1" -p 2222 "$1@$addr" "${@:3}"
}
selectors() {
    deny_command codex-relay backup test
    deny_command automation-relay automation validation
    deny_command automation-relay automation target
    deny_command codex-relay backup id
    deny_command codex-relay backup 'validation extra'
    deny_command automation-relay automation 192.0.2.20
    deny_command codex-relay backup
}
selectors
pass selectors
terminal() {
    expect 255 'PTY allocation request failed' relay automation-relay automation-relay -tt
}
terminal
pass terminal
forwarding() {
    expect 255 'administratively prohibited' relay codex-relay codex-relay -W 192.0.2.11:22
    expect 255 'remote port forwarding failed' relay automation-relay automation-relay \
        -N -o ExitOnForwardFailure=yes -R 127.0.0.1:8888:192.0.2.13:22
}
forwarding
pass forwarding
controls
pass controls

# Keep the conventional password lock through expiry, key and recovery tests.
usermod -L codex-relay
locked
controls
[[ $(via codex-relay target 12 target) == target ]]
pass locked
publickey_only
pass publickey-only

expire_backup
[[ $(via automation-relay test 13 test) == test ]]
chage -E -1 codex-relay
controls
pass expired

# Both sources are local. Prove both work before narrowing key admission.
allowed=192.0.2.30
other=192.0.2.31
ip address add "$allowed/32" dev lo
ip address add "$other/32" dev lo
for source in "$allowed" "$other"; do
    expect 64 'denied by backup' relay codex-relay codex-relay -T -b "$source"
    expect 64 'denied by automation' relay automation-relay automation-relay -T -b "$source"
done
for user in codex-relay automation-relay; do
    printf 'restrict,from="%s" ' "$allowed" >"$keys/$user"
    cat "$user.pub" >>"$keys/$user"
done
# Bind only the first hop. A command-line -b overrides this default.
printf 'Host %s\n    BindAddress %s\n' "$addr" "$allowed" >>client
controls
[[ $(via codex-relay target 12 target) == target ]]
for user in codex-relay automation-relay; do
    deny_auth relay "$user" "$user" -T -b "$other"
done
deny_auth relay automation-relay codex-relay -T
deny_auth relay codex-relay automation-relay -T
pass source
selectors
terminal
forwarding
controls
pass restricted

stream codex-relay validation 11
stream codex-relay target 12
stream automation-relay test 13
pass stream

# pam_systemd can move sessions out of the service's journal scope.
journalctl -b -o cat --no-pager | grep -F 'pam_unix(sshd:session)' >sessions
for user in codex-relay automation-relay; do
    for event in opened closed; do
        grep -Fm1 "session $event for user $user" sessions
    done
done
pass pam-sessions

# A listening socket and an active unit are insufficient evidence of reachability.
relay_pid=$(systemctl show -p MainPID --value "$unit")
same_listener() {
    systemctl is-active "$unit"
    [[ $(systemctl show -p MainPID --value "$unit") == "$relay_pid" ]]
    [[ $(listeners) == "$addr:2222" ]]
    echo "relay pid=$relay_pid socket=$addr:2222"
}
same_listener
ip address del "$addr/32" dev lo
same_listener
expect 255 "connect to host $addr port 2222:" via codex-relay validation 11 validation
[[ $(client -i operatorlab operatorlab@192.0.2.20 identify) == admin ]]
same_listener
pass withdrawn
ip address add "$addr/32" dev lo
controls
same_listener
pass restored

# Observe the unmodified unit through its full start-limit interval.
stop
ip address del "$addr/32" dev lo
systemctl reset-failed
bind_log() {
    journalctl -b -u "$unit" -o short-monotonic --no-pager |
        grep -i "Bind to port 2222 on $addr failed: Cannot assign requested address"
}
previous=$(bind_log | wc -l)
started=$SECONDS
systemctl start "$unit"
while (( SECONDS - started < 122 )); do
    [[ -z $(listeners) ]]
    sleep 1
done
bind_log | tail -n "+$((previous + 1))" >attempts
cat attempts
[[ $(wc -l <attempts) == 6 ]]
journalctl -b -u "$unit" -o short-monotonic --no-pager | grep 'Start request repeated too quickly'
exhausted() {
    systemctl show "$unit" -p ActiveState -p Result -p NRestarts
    systemctl is-failed "$unit"
    [[ -z $(listeners) ]]
}
exhausted
pass exhausted
ip address add "$addr/32" dev lo
sleep 12
exhausted
expect 255 'Connection refused' relay codex-relay codex-relay -T
pass no-auto-restart
systemctl reset-failed "$unit"
systemctl start "$unit"
ready
controls
pass manual

echo "$boot" >/root/first-boot
cat >/etc/systemd/system/relay-address.service <<CFG
[Unit]
Before=$unit
[Service]
Type=oneshot
ExecStart=/usr/sbin/ip address add $addr/32 dev lo
[Install]
WantedBy=multi-user.target
CFG
cat >/etc/systemd/system/relay-check.service <<CFG
[Unit]
After=$unit cloud-final.service
[Service]
Type=oneshot
ExecStart=/bin/bash /root/aut01.sh second
[Install]
WantedBy=cloud-init.target
CFG
systemctl enable relay-address.service "$unit" relay-check.service
systemctl --no-block reboot
