# Guest only. Installed by the offline NoCloud seed.
set -Eeuo pipefail
[[ $EUID == 0 && $0 == /root/aut01.sh && $(hostname) == aut01 &&
   $(systemd-detect-virt) == qemu ]] || exit 1
exec >/dev/ttyS0 2>&1
trap 'echo "AUT01 FAIL $LINENO $BASH_COMMAND"; systemctl --no-block poweroff' ERR
boot=$(cat /proc/sys/kernel/random/boot_id)
if [[ $1 != prepare ]]; then
    echo "AUT01 BOOT $boot"
fi
uname -r
unit=automation-lab-network.service
state=/run/automation-lab-network.json
ns=automation-lab-access
handle=/run/netns/$ns
policy=/etc/sysctl.d/90-automation-lab.conf
helper() { python3 -I /usr/local/sbin/automation-lab-network.py "$@"; }
inside() { ip netns exec "$ns" "$@"; }
pass() { echo "AUT01 PASS $1"; }
bridge() {
    ip link add vmbr2 type bridge stp_state 0 forward_delay 200
    sysctl -p "$policy"
    ip link set vmbr2 up
}
baseline() {
    ip -j addr show lo
    ip -j addr show guard0
    ip -4 route show table all
    ip -6 route show table all
    ip rule
    sysctl -n net.ipv4.ip_forward net.ipv6.conf.all.forwarding net.ipv6.conf.default.disable_ipv6
    cat /sys/class/net/vmbr2/ifindex
}
clean() {
    [[ ! -e $state && ! -e $handle && ! -e /sys/class/net/al-host &&
       ! -e /sys/class/net/al-ns && -z $(ls /sys/class/net/vmbr2/brif) ]]
    baseline | diff /run/before -
}
topology() {
    helper verify
    [[ $(stat -c %u:%g:%a "$state") == 0:0:600 ]]
    [[ $(ls /sys/class/net/vmbr2/brif) == al-host ]]
    [[ $(inside ip -o -4 addr show dev al-ns | awk '{print $4}') == 10.50.20.30/24 ]]
    [[ $(inside ip -4 route show) == "10.50.20.0/24 dev al-ns proto kernel scope link src 10.50.20.30"* ]]
    [[ $(inside sysctl -n net.ipv4.ip_forward net.ipv6.conf.all.forwarding) == $'0\n0' ]]
    [[ $(inside sysctl -n net.ipv6.conf.al-ns.disable_ipv6) == 1 ]]
    [[ $(sysctl -n net.ipv6.conf.al-host.disable_ipv6 net.ipv6.conf.vmbr2.disable_ipv6) == $'1\n1' ]]
    baseline | diff /run/before -
}
reject() {
    local reason=$1
    shift
    if "$@" >/run/rejection 2>&1; then
        echo "Unexpected success: $*"
        return 1
    fi
    cat /run/rejection
    grep -Fq "$reason" /run/rejection
}
if [[ $1 != second ]]; then
    [[ $(ls /sys/class/net) == lo ]]
    ip link add guard0 type dummy
fi
case $1 in
normal)
    mkdir -p /root/scripts/network
    ln -s /usr/local/sbin/automation-lab-network.py /root/scripts/network/
    python3 -IB /root/tests/network/test_automation_lab.py -v
    pass mocks
    bridge
    baseline >/run/before
    clean
    helper start
    pass capabilities
    topology
    pass topology
    cp "$state" /run/original
    helper start
    helper verify
    helper verify
    cmp "$state" /run/original
    topology
    pass repeat
    helper stop
    helper stop
    clean
    pass cleanup
    helper start
    topology
    helper stop
    clean
    pass recreate
    ;;
failure)
    reject "active vmbr2" helper start
    bridge
    sysctl -w net.ipv6.conf.vmbr2.disable_ipv6=0
    reject "IPv6 policy" helper start
    sysctl -p "$policy"
    ip addr add 192.0.2.1/24 dev vmbr2
    reject "Unexpected address" helper start
    ip -4 addr show vmbr2 | grep -F 192.0.2.1/24
    ip addr del 192.0.2.1/24 dev vmbr2
    ip link set guard0 master vmbr2
    reject "Resource collision" helper start
    [[ $(ls /sys/class/net/vmbr2/brif) == guard0 ]]
    ip link set guard0 nomaster
    ip route add blackhole 10.50.20.0/24 table 123
    reject "overlaps" helper start
    ip route del blackhole 10.50.20.0/24 table 123
    baseline >/run/before
    clean
    pass bridge
    ip netns add "$ns"
    identity=$(stat -c %d:%i "$handle")
    reject "collision" helper start
    reject "No ownership" helper stop
    [[ $(stat -c %d:%i "$handle") == "$identity" ]]
    ip netns del "$ns"
    for dev in al-host al-ns; do
        ip link add "$dev" type dummy
        index=$(cat "/sys/class/net/$dev/ifindex")
        reject "collision" helper start
        [[ $(cat "/sys/class/net/$dev/ifindex") == "$index" ]]
        ip link del "$dev"
    done
    clean
    pass collisions
    helper start
    mv "$state" /run/original
    reject "No ownership" helper stop
    reject "collision" helper start
    cp /run/original "$state"
    chmod 644 "$state"
    reject "Untrusted" helper stop
    chmod 600 "$state"
    for invalid in '{' '{}' '{"bridge":true,"namespace":[1,2],"pair":[3,4]}'; do
        printf '%s\n' "$invalid" >"$state"
        for action in start verify stop; do
            reject "Invalid ownership marker" helper "$action"
            if grep -Fq Traceback /run/rejection; then
                exit 1
            fi
            [[ $(cat "$state") == "$invalid" ]]
        done
    done
    mv /run/original "$state"
    topology
    pass markers
    # Owned but detached pair, then an interrupted creation without a marker.
    ip link set al-host nomaster
    reject "membership" helper verify
    helper stop
    clean
    ip netns add "$ns"
    ip link add al-host type veth peer name al-ns netns "$ns"
    index=$(cat /sys/class/net/al-host/ifindex)
    reject "collision" helper start
    reject "No ownership" helper stop
    [[ $(cat /sys/class/net/al-host/ifindex) == "$index" ]]
    inside ip link show al-ns
    ip link del al-host
    ip netns del "$ns"
    clean
    pass partial
    helper start
    inside ip route add default dev al-ns
    reject "directly connected" helper verify
    reject "directly connected" helper start
    inside ip route del default dev al-ns
    inside ip link add extra0 type dummy
    reject "unexpected devices" helper stop
    inside ip link show extra0
    inside ip link del extra0
    topology
    ip netns exec "$ns" sleep 60 &
    client=$!
    for attempt in {1..50}; do
        if [[ $(ip netns pids "$ns") == "$client" ]]; then break; fi
        sleep 0.1
    done
    reject "drain clients" helper stop
    kill "$client"
    wait "$client" || [[ $? == 143 ]]
    topology
    pass drift
    helper stop
    clean
    helper start
    topology
    helper stop
    clean
    pass recovery
    ;;
service)
    systemctl daemon-reload
    systemd-analyze verify "/etc/systemd/system/$unit"
    bridge
    baseline >/run/before
    systemctl start "$unit"
    systemctl is-active "$unit"
    systemctl reload "$unit"
    topology
    pass unit
    inside ip route add default dev al-ns
    reject "failed" systemctl reload "$unit"
    [[ $(systemctl show -p ReloadResult --value "$unit") == exit-code ]]
    inside ip route del default dev al-ns
    systemctl reload "$unit"
    systemctl stop "$unit"
    clean
    ip link del vmbr2
    reject "failed" systemctl start "$unit"
    systemctl is-failed "$unit"
    journalctl -b -u "$unit" --no-pager
    pass propagation
    bridge
    baseline >/run/before
    systemctl start "$unit"
    cp "$state" /run/original
    systemctl restart "$unit"
    topology
    [[ $(cat "$state") != "$(cat /run/original)" ]]
    pass restart
    echo "$boot" >/root/first-boot
    cat >/etc/systemd/system/aut01-bridge.service <<EOF
[Unit]
After=systemd-sysctl.service
Before=$unit
[Service]
Type=oneshot
ExecStart=/bin/bash /root/aut01.sh prepare
[Install]
WantedBy=multi-user.target
EOF
    cat >/etc/systemd/system/aut01-check.service <<EOF
[Unit]
After=$unit cloud-final.service
[Service]
Type=oneshot
ExecStart=/bin/bash /root/aut01.sh second
[Install]
WantedBy=cloud-init.target
EOF
    systemctl enable aut01-bridge.service "$unit" aut01-check.service
    systemctl is-enabled "$unit"
    pass enabled
    systemctl --no-block reboot
    exit 0
    ;;
prepare)
    bridge
    baseline >/run/before
    exit 0
    ;;
second)
    systemctl is-active cloud-final.service
    [[ $(cat /root/first-boot) != "$boot" ]]
    systemctl is-enabled "$unit"
    systemctl is-active "$unit"
    journalctl -b -u "$unit" --no-pager
    topology
    pass reboot
    systemctl stop "$unit"
    clean
    pass cleanup
    set -- service
    ;;
esac
echo "AUT01 COMPLETE $1"
systemctl --no-block poweroff
