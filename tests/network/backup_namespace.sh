# Guest only. This script creates synthetic network resources.
set -Eeuo pipefail
[[ $EUID == 0 && $0 == /root/aut01.sh && $1 == backup && $(hostname) == aut01 &&
   $(systemd-detect-virt) == qemu && $(ls /sys/class/net) == lo ]] || exit 1
systemctl mask --runtime --now serial-getty@ttyS0.service
exec >/dev/ttyS0 2>&1
unit=backup-lab-network.service
ns=backup-lab-access
state=/run/backup-lab-network.json
handle=/run/netns/$ns
trap 'echo "AUT01 FAIL line $LINENO"; journalctl -b -u "$unit" -n 12 --no-pager || true; systemctl --no-block poweroff' ERR
echo "AUT01 BOOT $(cat /proc/sys/kernel/random/boot_id)"
helper() { python3 -I /usr/local/sbin/backup-lab-network.py "$@"; }
inside() { ip netns exec "$ns" "$@"; }
reject() {
    local reason=$1
    shift
    if helper "$@" >/run/refused 2>&1; then return 1; fi
    grep -F "$reason" /run/refused
}
baseline() {
    cat /sys/class/net/{vmbr1,fwpr150p0,unrelated}/ifindex
    readlink /sys/class/net/fwpr150p0/master
    stat -c %d:%i /run/netns/automation-lab-access
    ip -4 route show table all
    ip -6 route show table all
    sysctl -n net.ipv4.ip_forward net.ipv6.conf.all.forwarding net.ipv6.conf.all.disable_ipv6
}
clean() {
    [[ ! -e $handle && ! -e $state && ! -e /sys/class/net/bl-host &&
       ! -e /sys/class/net/bl-ns && $(ls /sys/class/net/vmbr1/brif) == fwpr150p0 ]]
    baseline | diff /run/before -
}
topology() {
    helper verify
    [[ $(stat -c %u:%g:%a "$state") == 0:0:600 ]]
    [[ $(ls /sys/class/net/vmbr1/brif) == $'bl-host\nfwpr150p0' ]]
    [[ $(inside ip -o -4 addr show dev bl-ns | awk '{print $4}') == 10.50.10.30/24 ]]
    inside ip -4 route show
    inside ip -j -4 route show | python3 -I -c '
import json, sys
route, = json.load(sys.stdin)
assert route["dst"] == "10.50.10.0/24" and route["dev"] == "bl-ns"
assert route["prefsrc"] == "10.50.10.30" and "gateway" not in route
assert route["protocol"] == "kernel" and route["scope"] == "link"
'
    [[ -z $(inside ip -6 addr show) && -z $(inside ip -6 route show table all) ]]
    [[ $(inside sysctl -n net.ipv4.ip_forward net.ipv6.conf.all.forwarding \
        net.ipv6.conf.all.disable_ipv6 net.ipv6.conf.default.disable_ipv6) == $'0\n0\n1\n1' ]]
    inside ip -br link
    baseline | diff /run/before -
}

systemctl daemon-reload
systemd-analyze verify "/etc/systemd/system/$unit"
reject 'active vmbr1' start
ip link add vmbr1 type bridge stp_state 0 forward_delay 200
sysctl -w net.ipv6.conf.vmbr1.disable_ipv6=1
ip link set vmbr1 up
ip link add fwpr150p0 type veth peer name unrelated
ip link set fwpr150p0 master vmbr1
ip netns add automation-lab-access
baseline >/run/before
systemctl start "$unit"
systemctl is-active "$unit"
topology
echo 'AUT01 PASS B1'

cp "$state" /run/original
helper start
systemctl reload "$unit"
cmp /run/original "$state"
topology
echo 'AUT01 PASS B2'

# A matching topology without a marker must remain unmanaged.
mv "$state" /run/owned
reject 'Resource collision' start
reject 'No ownership' stop
mv /run/owned "$state"
topology
inside ip route add default dev bl-ns
reject 'default route' start
reject 'default route' stop
inside ip route del default dev bl-ns
inside ip link add extra0 type dummy
reject 'attachment' stop
inside ip link show extra0
inside ip link del extra0
cmp /run/original "$state"
topology
echo 'AUT01 PASS B3'

systemctl stop "$unit"
helper stop
clean
ip link add bl-host type dummy
index=$(cat /sys/class/net/bl-host/ifindex)
reject 'Resource collision' start
[[ $(cat /sys/class/net/bl-host/ifindex) == "$index" ]]
ip link del bl-host
systemctl start "$unit"
topology
[[ $(cat "$state") != "$(cat /run/original)" ]]
systemctl stop "$unit"
clean
ip netns del automation-lab-access
ip link del fwpr150p0
ip link del vmbr1
echo 'AUT01 PASS B4'
echo 'AUT01 COMPLETE backup'
systemctl --no-block poweroff
