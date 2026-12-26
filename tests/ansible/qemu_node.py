"""Run a disposable Ubuntu SSH node in the foreground on codex-lab."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import tempfile
import time

BASE = Path.home() / "labs/aut01-validation/images/ubuntu-24.04-server-cloudimg-amd64.img"
SHA = "ce8aacfc51dca2628edf87901336f21d0443bb9961d8523e727f33d76c2c77e2"
HOST = "127.0.0.1"
PORT = 22222
GUEST = "10.0.2.15"
MAC = "52:54:00:01:22:22"


def verify_image():
    if BASE.stat().st_mode & 0o222:
        raise RuntimeError("Expected a read-only base image")
    with BASE.open("rb") as image:
        if hashlib.file_digest(image, "sha256").hexdigest() != SHA:
            raise RuntimeError("Ubuntu image digest mismatch")
    print("Verified base SHA256", SHA, flush=True)


def run(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, timeout=60, **kwargs)


def prepare(work):
    key = work / "id_ed25519"
    run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "lab", "-f", key)
    public = key.with_suffix(".pub").read_text().strip()
    (work / "meta-data").write_text("instance-id: aut01-node\nlocal-hostname: aut01-node\n")
    (work / "network-config").write_text(f"""version: 2
ethernets:
  lab:
    match:
      macaddress: "{MAC}"
    dhcp4: false
    dhcp6: false
    accept-ra: false
    link-local: []
    addresses: [{GUEST}/24]
""")
    (work / "user-data").write_text(f"""#cloud-config
disable_root: true
ssh_pwauth: false
package_update: false
package_upgrade: false
users:
  - name: ansible-lab
    shell: /bin/bash
    lock_passwd: true
    ssh_authorized_keys:
      - "{public}"
runcmd:
  - |
    set -eu
    export LC_ALL=C
    passwd -S ansible-lab | grep -q '^ansible-lab L '
    # Listing another user's privileges can exit zero even on denial.
    sudo -n -l -U ansible-lab 2>&1 | grep -Fx 'User ansible-lab is not allowed to run sudo on aut01-node.'
    echo "NODE_KEY $(cut -d' ' -f1,2 /etc/ssh/ssh_host_ed25519_key.pub)" >/dev/ttyS0
""")
    run("genisoimage", "-quiet", "-output", "seed.iso", "-volid", "cidata",
        "-joliet", "-rock", "user-data", "meta-data", "network-config", cwd=work)
    run("qemu-img", "create", "-q", "-f", "qcow2", "-F", "qcow2", "-b",
        BASE, "disk.qcow2", "6G", cwd=work)
    (work / "ssh_config").write_text(f"""Host *
    HostName {HOST}
    Port {PORT}
    User ansible-lab
    IdentityFile {key}
    IdentityAgent none
    IdentitiesOnly yes
    BatchMode yes
    StrictHostKeyChecking yes
    GlobalKnownHostsFile /dev/null
    UserKnownHostsFile {work}/known_hosts
    UpdateHostKeys no
    ForwardAgent no
    ConnectTimeout 10
""")


def listeners():
    return run("ss", "-Hlntp", f"sport = :{PORT}", capture_output=True).stdout.splitlines()


def ready(vm, work):
    console = work / "console"
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        if vm.poll() is not None:
            raise RuntimeError("QEMU exited during startup")
        if console.exists():
            log = console.read_text(errors="replace")
            match = re.search(r"NODE_KEY (ssh-ed25519 [A-Za-z0-9+/=]+)\r?\n", log)
            if match:
                break
            if "Failed to start cloud-final.service" in log or "Failed to run module scripts_user" in log:
                raise RuntimeError("Guest bootstrap failed")
        time.sleep(1)
    else:
        raise RuntimeError("Timed out waiting for the guest host key")
    rows = listeners()
    if (len(rows) != 1 or rows[0].split()[3] != f"{HOST}:{PORT}"
            or f"pid={vm.pid}," not in rows[0]):
        raise RuntimeError("Unexpected SSH listener or owner")
    (work / "known_hosts").write_text(f"[{HOST}]:{PORT} {match[1]}\n")
    print("Verified loopback listener and pinned serial host key", flush=True)
    ssh = ["ssh", "-F", work / "ssh_config"]
    run(*ssh, "node", """set -eu
cloud-init status --wait
test "$(id -un)" = ansible-lab
test "$(hostname)" = aut01-node
python3 --version
ip -4 -br address
ip -4 route
test "$(ip -4 -o addr show scope global | awk '{print $4}')" = 10.0.2.15/24
test -z "$(ip -4 route show default)"
test -z "$(ip -6 route show default)"
resolvectl dns
if resolvectl dns | grep -Eq ': +[^ ]'; then exit 1; fi
echo "Verified ansible-lab, password lock, sudo denial and static networking"
""")
    return ssh


def self_test(ssh, work):
    wrong = work / "wrong"
    run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", wrong)
    # An explicit identity is additive in ssh_config, so isolate the bad key.
    config = (work / "ssh_config").read_text()
    (work / "reject").write_text(config.replace(str(work / "id_ed25519"), str(wrong)))
    for args, reason in [
        (["ssh", "-F", work / "reject"], "Permission denied (publickey)"),
        ([*ssh, "-o", "UserKnownHostsFile=/dev/null"], "Host key verification failed"),
    ]:
        result = subprocess.run([*args, "node", "true"], capture_output=True,
                                text=True, timeout=30)
        if result.returncode != 255 or reason not in result.stderr:
            raise RuntimeError(f"Expected SSH rejection: {reason}")
        print("Verified", reason, flush=True)

    # Only probe a temporary loopback canary via the user network's host alias.
    # Route lookups send no traffic to the documentation-only addresses.
    with socket.socket() as canary:
        canary.bind((HOST, 0))
        canary.listen()
        port = canary.getsockname()[1]
        with socket.create_connection((HOST, port), timeout=2):
            canary.accept()[0].close()
        run(*ssh, "node", f"""set -eu
export LC_ALL=C
for addr in 192.0.2.1 2001:db8::1; do
    ip route get "$addr" 2>&1 | grep -F 'Network is unreachable'
done
python3 - <<'CHECK'
import socket
with socket.socket() as client:
    client.settimeout(3)
    if client.connect_ex(('10.0.2.2', {port})) == 0:
        raise SystemExit("Unexpected host access")
CHECK
echo "Verified isolation and authenticated SSH after rejection tests"
""")


def node(work, test):
    prepare(work)
    print("Booting disposable Ubuntu node...", flush=True)
    vm = subprocess.Popen([
        "qemu-system-x86_64", "-machine", "q35,accel=tcg", "-cpu", "max",
        "-smp", "2", "-m", "2048", "-display", "none", "-no-reboot",
        "-monitor", "stdio", "-serial", "file:console", "-cdrom", "seed.iso",
        "-drive", "file=disk.qcow2,format=qcow2,if=virtio",
        "-nic", f"user,model=virtio-net-pci,mac={MAC},restrict=on,ipv6=off,"
                f"hostfwd=tcp:{HOST}:{PORT}-{GUEST}:22",
    ], cwd=work, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, start_new_session=True)
    try:
        ssh = ready(vm, work)
        if test:
            self_test(ssh, work)
        else:
            print(f"Ready. In another terminal run: ssh -F {work}/ssh_config node\n"
                  f"Key: {work}/id_ed25519\nHost pin: {work}/known_hosts\n"
                  "Press Ctrl+C here to destroy the node.", flush=True)
            try:
                vm.wait()
            except KeyboardInterrupt:
                pass  # Normal foreground stop.
    finally:
        # A second terminal interrupt must not abandon the child during shutdown.
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, signal.SIG_IGN)
        if vm.poll() is None:
            print("Requesting guest poweroff...", flush=True)
            try:
                vm.communicate(b"system_powerdown\n", timeout=90)
            except subprocess.TimeoutExpired:
                vm.kill()
                vm.wait()
                raise RuntimeError("Poweroff timed out, stopped QEMU")
        if vm.returncode:
            raise RuntimeError(f"QEMU exited with status {vm.returncode}")


def interrupt(signum, frame):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="validate and shut down")
    args = parser.parse_args()
    if not os.getuid() or not os.geteuid():
        parser.error("Use an unprivileged account")
    for tool in ("qemu-system-x86_64", "qemu-img", "genisoimage", "ssh", "ssh-keygen", "ss"):
        if not shutil.which(tool):
            parser.error(f"Missing {tool}")
    os.umask(0o077)
    verify_image()
    if listeners():
        parser.error(f"TCP port {PORT} already in use")
    signal.signal(signal.SIGTERM, interrupt)
    signal.signal(signal.SIGHUP, interrupt)
    try:
        with tempfile.TemporaryDirectory(prefix="aut01-node-", dir="/tmp") as path:
            node(Path(path), args.self_test)
    finally:
        verify_image()
    if listeners():
        raise RuntimeError("Port still occupied after teardown")
    print("Node removed", flush=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Interrupted, temporary workspace removed")
        raise SystemExit(130)
