# NoCloud guest only. Never source or execute on the controller.
set -Eeuo pipefail
[[ $EUID == 0 && $0 == /root/aut01.sh && $1 == automation-relay &&
   $(hostname) == aut01 && $(systemd-detect-virt) == qemu &&
   $(ls /sys/class/net) == lo ]] || exit 1
systemctl mask --runtime --now serial-getty@ttyS0.service
exec >/dev/ttyS0 2>&1 </dev/null
# A failing SSH probe may have both output streams redirected to guest files.
trap 'echo "AUT01 FAIL line $LINENO" >/dev/ttyS0; systemctl --no-block poweroff' ERR
echo "AUT01 BOOT $(cat /proc/sys/kernel/random/boot_id)"
cd /root
. /etc/os-release
[[ $ID == debian && $VERSION_ID == 13 ]]
dpkg-query -W sudo openssh-server openssh-client libpam-modules python3 iproute2
[[ $(dpkg-query -W -f='${Version}' sudo) == 1.9.16p2-3+deb13u5 ]]
mount -t iso9660 -o ro,nodev,nosuid,noexec /dev/sr0 /mnt
echo '890f4df01c8d753988a4a11a950a34f7e8537e5406605b5451f6293efa4f94af  /mnt/sudo.deb' | sha256sum -c -
[[ $(dpkg-deb -W --showformat='${Package} ${Version} ${Architecture}' /mnt/sudo.deb) == 'sudo 1.9.16p2-3+deb13u9 amd64' ]]
DEBIAN_FRONTEND=noninteractive dpkg -i /mnt/sudo.deb
umount /mnt
dpkg-query -W sudo
[[ $(dpkg-query -W -f='${Status} ${Version} ${Architecture}' sudo) == 'install ok installed 1.9.16p2-3+deb13u9 amd64' ]]
visudo -c
systemctl mask --now ssh.socket ssh.service
umask 022
export LC_ALL=C
role=automation-relay
backup=codex-relay
dir=/usr/local/libexec/lab-relay
connect=$dir/automation-connect
policy=/etc/sudoers.d/automation-relay
ns=automation-lab-access
marker=/run/automation-lab-network.json
keys=/etc/ssh/lab-relay/authorized_keys
config=/etc/ssh/sshd_config.relay
pass() { echo "AUT01 PASS $1"; }
expect() {
    local code=$1 message=$2 rc=0
    shift 2
    "$@" >out 2>err || rc=$?
    [[ $rc == "$code" && ! -s out ]] || { echo "unexpected status $rc (expected $code)"; return 1; }
    if [[ -n $message ]]; then grep -Fq "$message" err || { echo "missing diagnostic: $message"; return 1; }; fi
}
as_role() { timeout 25 runuser -u "$role" -- sudo -n -- "$@"; }
install -d -m755 "$dir" /var/empty "$keys" /run/sshd
install -m755 dispatcher "$dir/automation"
install -m755 connector "$connect"
install -m440 policy "$policy"
for user in "$role" "$backup" runner; do
    useradd -M -U -d /var/empty -s /bin/sh -p '!' "$user"
    passwd -S "$user" | grep -q "^$user L "
    ssh-keygen -q -t ed25519 -N '' -f "$user"
    if [[ $user != runner ]]; then printf 'restrict,from="127.0.0.1" ' >"$keys/$user"; fi
    cat "$user.pub" >>"$keys/$user"
done
# A real supplementary group makes the drop observable.
groupadd extra
usermod -aG extra "$role"
id "$role"
for path in / /usr /usr/local /usr/local/libexec "$dir" /etc /etc/sudoers.d /var/empty; do
    [[ ! -L $path && $(stat -c %u:%g "$path") == 0:0 &&
       $((8#$(stat -c %a "$path") & 022)) == 0 ]]
done
for path in "$connect" "$dir/automation" "$policy"; do
    mode=755
    if [[ $path == "$policy" ]]; then mode=440; fi
    [[ ! -L $path && $(stat -c %u:%g:%a "$path") == 0:0:$mode ]]
done
visudo -c
sudo -l -U "$role"
# Listing as root can succeed even when the named user has no grants.
LC_ALL=C sudo -l -U "$backup" 2>&1 | grep -Fx "User $backup is not allowed to run sudo on aut01."
for cmd in /usr/bin/id /bin/sh /usr/sbin/ip; do
    expect 1 sudo as_role "$cmd"
done
expect 1 sudo as_role "$connect" extra
expect 1 sudo timeout 15 runuser -u "$backup" -- sudo -n -- "$connect"

helper() { python3 -I network.py "$@"; }
ip netns add backup-test
snapshot() {
    stat -c %d:%i /run/netns/backup-test
    ip -n backup-test -o link
    ip -n backup-test route show table all
}
snapshot >before
ip link add vmbr2 type bridge
sysctl -qw net.ipv6.conf.vmbr2.disable_ipv6=1
ip link set vmbr2 up
(umask 077; helper start)
ip netns add endpoint
ip link add fwpr160p0 type veth peer name eth0 netns endpoint
ip link set fwpr160p0 master vmbr2 up
ip -n endpoint addr add 10.50.20.10/24 dev eth0
ip -n endpoint link set eth0 up
ip -n endpoint link set lo up
helper verify
endpoint() { ip netns exec endpoint "$@"; }
ssh-keygen -q -t ed25519 -N '' -f /etc/ssh/lab-relay/host_ed25519
ssh-keygen -q -t ed25519 -N '' -f guest-host
cat >guest.conf <<CFG
ListenAddress 10.50.20.10
HostKey /root/guest-host
PidFile /run/endpoint.pid
AllowUsers runner
UsePAM yes
AuthenticationMethods publickey
AuthorizedKeysFile $keys/%u
DisableForwarding yes
CFG
endpoint /usr/sbin/sshd -f /root/guest.conf
# Verify a real sudo invocation can read the fixed server's greeting.
as_role "$connect" >banner
grep -q '^SSH-2.0-OpenSSH' banner
pass G1

cp -p "$marker" trusted
reject_marker() { expect 1 "Automation transport failed" as_role "$connect"; }
# A fallback to the initial namespace would reach this listening canary.
ip addr add 10.50.20.30/32 dev lo
ip addr add 10.50.20.10/32 dev lo
python3 -IS - <<'PY' &
import socket
with socket.socket() as listener:
    listener.bind(("10.50.20.10", 22))
    listener.listen()
    open("ready", "x").close()
    with listener.accept()[0] as connection:
        open("fallback", "x").close()
        connection.sendall(b"unexpected fallback")
PY
canary=$!
for attempt in {1..50}; do
    if [[ -e ready ]]; then break; fi
    sleep .1
done
[[ -e ready ]]
mv "$marker" absent
reject_marker
ln -s /root/trusted "$marker"
reject_marker
unlink "$marker"
mv absent "$marker"
chmod 644 "$marker"
reject_marker
chmod 600 "$marker"
chown "$role" "$marker"
reject_marker
chown root "$marker"
echo '{' >"$marker"
reject_marker
echo '{"bridge":1,"namespace":[1,2],"pair":[3,4]}' >"$marker"
reject_marker
cp -p trusted "$marker"
kill "$canary"
wait "$canary" || [[ $? == 143 ]]
[[ ! -e fallback ]]
ip addr del 10.50.20.10/32 dev lo
ip addr del 10.50.20.30/32 dev lo
helper verify
# A separate instrumented run of the unchanged file records the instant
# before Python creates the IPv4 socket. The sudo/SSH runs use no hooks.
python3 -IS - "$connect" "$ns" >audit <<'PY'
import os, pwd, runpy, socket, sys
account = pwd.getpwnam("automation-relay")
target = os.stat("/run/netns/" + sys.argv[2])
assert not os.path.samestat(target, os.stat("/proc/self/ns/net"))
module = runpy.run_path(sys.argv[1])
sys.argv = sys.argv[1:2]
seen = []

def observe(event, args):
    if event != "socket.__new__" or args[1] != socket.AF_INET:
        return
    assert os.path.samestat(target, os.stat("/proc/self/ns/net"))
    assert os.getresuid() == (account.pw_uid,) * 3
    assert os.getresgid() == (account.pw_gid,) * 3
    assert not os.getgroups()
    for line in open("/proc/self/status"):
        if line.startswith(("CapEff:", "CapPrm:")):
            assert int(line.split()[1], 16) == 0
            seen.append(line.strip())
    print("before socket", os.getresuid(), os.getresgid(), os.getgroups(), seen, flush=True)

sys.addaudithook(observe)
assert module["main"]() == 0 and len(seen) == 2
PY
grep '^before socket' audit
pass G2

ip addr add 192.0.2.10/32 dev lo
sed -i 's/^ListenAddress 100.91.173.7$/ListenAddress 192.0.2.10/' "$config"
grep -Fxq 'ListenAddress 192.0.2.10' "$config"
# Backup substitute supports only its own inert selector.
cat >/usr/local/sbin/codex-relay-dispatch <<'SH'
#!/bin/sh
[ "$SSH_ORIGINAL_COMMAND" = validation ] || exit 64
echo substitute
SH
chmod 755 /usr/local/sbin/codex-relay-dispatch
/usr/sbin/sshd -t -f "$config"
/usr/sbin/sshd -f "$config"
awk '{print "[192.0.2.10]:2222",$1,$2}' /etc/ssh/lab-relay/host_ed25519.pub >known
awk '{print "10.50.20.10",$1,$2}' guest-host.pub >>known
cat >client <<CFG
Host *
    BatchMode yes
    IdentitiesOnly yes
    IdentityAgent none
    StrictHostKeyChecking yes
    UserKnownHostsFile /root/known
    GlobalKnownHostsFile /dev/null
    UpdateHostKeys no
    ConnectTimeout 20
Host 192.0.2.10
    BindAddress 127.0.0.1
CFG
relay() { timeout 45 ssh -F client -p 2222 -i "$role" "$role@192.0.2.10" "$@"; }
proxy="ssh -F /root/client -T -p 2222 -i /root/$role $role@192.0.2.10 automation"
via() { timeout 90 ssh -F client -o "ProxyCommand=$proxy" "$@"; }
guest() { via -i runner runner@10.50.20.10 "$@"; }
guest 'echo "$USER $SSH_CONNECTION"' >tuple
cat tuple
grep -Exq 'runner 10.50.20.30 [0-9]+ 10.50.20.10 22' tuple
expect 255 'Permission denied (publickey)' via -i "$role" runner@10.50.20.10 true
expect 255 'Permission denied (publickey)' timeout 30 ssh -F client -p 2222 -i "$backup" "$role@192.0.2.10" automation
expect 255 'Host key verification failed' via -o UserKnownHostsFile=/dev/null -i runner runner@10.50.20.10 true
expect 255 'Host key verification failed' timeout 30 ssh -F client -o UserKnownHostsFile=/dev/null -p 2222 -i "$role" "$role@192.0.2.10" automation
expect 64 'Invalid relay request' relay -T
for bad in validation target 'automation extra' 'automation;id'; do
    expect 64 'Invalid relay request' relay "$bad"
done
expect 255 'PTY allocation request failed' relay -tt automation
expect 255 'administratively prohibited' relay -W 10.50.20.10:22
journalctl -b -o cat --no-pager | grep -F 'pam_unix(sshd:session): session opened for user automation-relay' | tail -1
pass G3

drained() {
    for attempt in {1..40}; do
        if [[ -z $(ip netns pids "$ns") ]] && ! pgrep -u "$role" -f "$connect" >/dev/null; then return; fi
        sleep .25
    done
    return 1
}
head -c 1048576 /dev/urandom >input
guest 'cat > /tmp/payload && cat /tmp/payload' <input >output
cmp input output
drained
kill "$(cat /run/endpoint.pid)"
sleep 1
expect 1 'Automation transport failed' as_role "$connect"
# Force an unanswered SYN via a nonexistent MAC instead of a TCP refusal.
ip -n "$ns" neigh replace 10.50.20.10 lladdr 02:00:00:00:00:fe nud permanent dev al-ns
start=$SECONDS
expect 1 'Automation transport failed' as_role "$connect"
echo "unanswered SYN elapsed $((SECONDS-start)) seconds"
(( SECONDS - start >= 9 ))
ip -n "$ns" neigh del 10.50.20.10 dev al-ns
drained
# Bind a disposable TCP server inside endpoint, then start clients from
# the initial namespace. Only the listener FD stays in endpoint.
timeout 120 python3 -IS - "$connect" "$ns" <<'PY'
import os, pathlib, pwd, socket, subprocess, sys, time

connect, ns = sys.argv[1:]
account = pwd.getpwnam("automation-relay")
with open("/proc/self/ns/net", "rb") as original, open("/run/netns/endpoint", "rb") as target:
    os.setns(target.fileno(), os.CLONE_NEWNET)
    server = socket.socket()
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("10.50.20.10", 22))
    server.listen()
    server.settimeout(25)
    os.setns(original.fileno(), os.CLONE_NEWNET)

def observe():
    pids = subprocess.check_output(["ip", "netns", "pids", ns]).split()
    assert len(pids) == 1, pids
    proc = pathlib.Path("/proc", pids[0].decode())
    assert connect.encode() in (proc / "cmdline").read_bytes().split(b"\0")
    fields = dict(line.split(":", 1) for line in (proc / "status").read_text().splitlines())
    for field, value in (("Uid", account.pw_uid), ("Gid", account.pw_gid)):
        assert fields[field].split() == [str(value)] * 4
    assert not fields["Groups"].strip()
    assert int(fields["CapEff"], 16) == int(fields["CapPrm"], 16) == 0
    print("SSH connector", ns, "UID/GID", account.pw_uid, account.pw_gid,
          "groups empty, CapEff=CapPrm=0", flush=True)

ssh = ["ssh", "-F", "client", "-p", "2222", "-T", "-i", "automation-relay",
       "automation-relay@192.0.2.10", "automation"]
for case in ("pressure", "interrupt", "disconnect"):
    cmd = ["runuser", "-u", "automation-relay", "--", "sudo", "-n", "--", connect] if case == "pressure" else ssh
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, pipesize=4096) as client:
        peer, source = server.accept()
        with peer:
            assert source[0] == "10.50.20.30"
            peer.settimeout(20)
            if case == "pressure":
                data = bytes(range(256)) * 1024
                client.stdin.write(data)
                client.stdin.close()
                assert b"".join(iter(lambda: peer.recv(997), b"")) == data
                peer.sendall(data[::-1])
                peer.shutdown(socket.SHUT_WR)
                time.sleep(.25)
                assert b"".join(iter(lambda: client.stdout.read(503), b"")) == data[::-1]
            elif case == "interrupt":
                observe()
                client.kill()
                assert peer.recv(1) == b""
            else:
                peer.shutdown(socket.SHUT_WR)
                assert client.stdout.read() == b""
        assert client.wait(timeout=20) == (-9 if case == "interrupt" else 0)
        print("completed", case, flush=True)
PY
drained
pass G4
[[ $(timeout 30 ssh -F client -p 2222 -i "$backup" "$backup@192.0.2.10" validation) == substitute ]]
expect 64 '' timeout 30 ssh -F client -p 2222 -i "$backup" "$backup@192.0.2.10" automation
snapshot | diff before -
helper verify
pass G5
drained
ip link del fwpr160p0
ip netns delete endpoint
helper stop
ip link del vmbr2
ip netns delete backup-test
[[ -z $(ip netns list) && ! -e $marker ]]
pass G6
echo 'AUT01 COMPLETE automation-relay'
systemctl --no-block poweroff
