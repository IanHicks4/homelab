# Guest only. All traffic stays inside this disposable system.
set -Eeuo pipefail
[[ $EUID == 0 && $0 == /root/aut01.sh && $1 == guard && $(hostname) == aut01 &&
   $(systemd-detect-virt) == qemu && $(ls /sys/class/net) == lo ]] || exit 1
systemctl mask --runtime --now serial-getty@ttyS0.service
exec >/dev/ttyS0 2>&1
guard=lab-relay-guard.service
relay=lab-relay.service
trap 'echo "AUT01 FAIL line $LINENO"; journalctl -b -u "$guard" -u "$relay" -n 15 --no-pager || true; systemctl --no-block poweroff' ERR
echo "AUT01 BOOT $(cat /proc/sys/kernel/random/boot_id)"
nft --version
systemctl daemon-reload
systemd-analyze verify "/etc/systemd/system/$guard" "/etc/systemd/system/$relay"
nft -c -f /etc/lab-relay.nft
# The later filter rejects one source port and accepts everything else.
nft -f - <<'NFT'
table inet neighbor {
    chain input {
        type filter hook input priority 0; policy accept;
        tcp sport 31001 counter drop
        tcp dport 2222 counter accept
    }
}
NFT
neighbor() { nft -nas list table inet neighbor; }
before=$(neighbor)
# Exercise interface-independent creation before the veth exists.
systemctl start "$guard"
systemctl is-active "$guard"
original=$(nft -nas list table inet lab_relay)
systemctl start "$guard"
[[ $(nft -nas list table inet lab_relay) == "$original" ]]
systemctl restart "$guard"
nft list table inet lab_relay
echo 'AUT01 PASS F1'

ip netns add client
ip link add tailscale0 type veth peer name peer netns client
ip link set tailscale0 up
ip -n client link set peer up
ip addr add 100.91.173.7/32 dev tailscale0
ip addr add 192.0.2.8/32 dev tailscale0
ip -n client addr add 100.84.204.79/32 dev peer
ip -n client addr add 192.0.2.9/32 dev peer
ip -n client route add default dev peer
ip route add 100.84.204.79/32 dev tailscale0
ip route add 192.0.2.9/32 dev tailscale0
ip addr add 2001:db8::1/64 dev tailscale0 nodad
ip -n client addr add 2001:db8::2/64 dev peer nodad
# Wildcard sockets make every prohibited destination a real listening endpoint.
python3 -I - <<'PY'
import socket
import subprocess

def run(*args):
    return subprocess.check_output(args, text=True)

def counts(table):
    import re
    return [int(n) for n in re.findall(r"counter packets (\d+)", run("nft", "list", "table", "inet", table))]

def probe(label, expected, src="100.84.204.79", dst="100.91.173.7", port=2222, sport=0):
    before = counts("lab_relay")
    later = counts("neighbor")
    prefix = [] if label == "loopback" else ["ip", "netns", "exec", "client"]
    result = run(*prefix, "python3", "-I", "-c", """
import socket, sys
src, dst, port, sport = sys.argv[1:]
with socket.socket(socket.AF_INET6 if ':' in dst else socket.AF_INET) as sock:
    sock.settimeout(1)
    sock.bind((src, int(sport)))
    try:
        sock.connect((dst, int(port)))
        print('connected')
    except TimeoutError:
        print('timeout')
""", src, dst, str(port), str(sport)).strip()
    after = counts("lab_relay")
    final = counts("neighbor")
    print(label, result, before, after, later, final, flush=True)
    if expected == "guard":
        assert result == "timeout" and after[1] > before[1] and later == final
    elif expected == "later":
        assert result == "timeout" and after[0] > before[0] and final[0] > later[0]
    elif port == 2222:
        assert result == "connected" and after[0] > before[0] and final[1] > later[1]
    else:
        assert result == expected and before == after

sockets = [socket.create_server(("0.0.0.0", 2222)), socket.create_server(("::", 2222), family=socket.AF_INET6),
           socket.create_server(("0.0.0.0", 2223))]
probe("approved", "connected")
print("AUT01 PASS F2", flush=True)
probe("source", "guard", src="192.0.2.9")
probe("destination", "guard", dst="192.0.2.8")
probe("ipv6", "guard", src="2001:db8::2", dst="2001:db8::1")
probe("loopback", "guard", src="127.0.0.1", dst="127.0.0.1")
run("ip", "link", "set", "tailscale0", "down")
run("ip", "link", "set", "tailscale0", "name", "other0")
run("ip", "link", "set", "other0", "up")
for ip in ("100.84.204.79", "192.0.2.9"):
    run("ip", "route", "replace", ip + "/32", "dev", "other0")
probe("interface", "guard")
print("AUT01 PASS F3", flush=True)
probe("unrelated", "connected", port=2223)
run("ip", "link", "set", "other0", "down")
run("ip", "link", "set", "other0", "name", "tailscale0")
run("ip", "link", "set", "tailscale0", "up")
run("ip", "route", "replace", "100.84.204.79/32", "dev", "tailscale0")
probe("later denial", "later", sport=31001)
PY
[[ $(neighbor) == "$before" ]]
echo 'AUT01 PASS F4'

# Check the actual listener with a guest-generated host key and no login keys.
mkdir -p /etc/ssh/lab-relay /run/systemd/system/$relay.d
ssh-keygen -q -t ed25519 -N '' -f /etc/ssh/lab-relay/host_ed25519
cat >"/run/systemd/system/$relay.d/order.conf" <<'UNIT'
[Service]
ExecStartPre=/usr/bin/touch /run/listener-attempt
ExecStopPost=/usr/sbin/nft list table inet lab_relay
ExecStopPost=/usr/bin/touch /run/listener-stopped
UNIT
systemctl daemon-reload
socket() { ss -Hlnt 'sport = :2222'; }
systemctl start "$relay"
for i in {1..30}; do if [[ -n $(socket) ]]; then break; fi; sleep 1; done
[[ $(socket) == *100.91.173.7:2222* && -e /run/listener-attempt ]]
rm /run/listener-attempt
systemctl stop "$guard"
[[ -f /run/listener-stopped && -z $(socket) && $(systemctl show -P ActiveState "$relay") == inactive ]]
absent() { [[ $(nft list tables) != *"table inet lab_relay"* ]]; }
absent
blocked() {
    if systemctl start "$relay"; then return 1; fi
    systemctl is-failed "$guard"
    [[ ! -e /run/listener-attempt && -z $(socket) ]]
    systemctl reset-failed
}
mv /etc/lab-relay.nft /root/valid
echo 'invalid rule' >/etc/lab-relay.nft
blocked
absent
mv /root/valid /etc/lab-relay.nft
nft create table inet lab_relay
foreign=$(nft -nas list table inet lab_relay)
blocked
[[ $(nft -nas list table inet lab_relay) == "$foreign" && $(neighbor) == "$before" ]]
nft delete table inet lab_relay
nft delete table inet neighbor
ip netns del client
echo 'AUT01 PASS F5'
echo 'AUT01 COMPLETE guard'
systemctl --no-block poweroff
