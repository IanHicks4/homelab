"""Run from codex-lab as an ordinary user. No host network operations."""
import argparse
import base64
import hashlib
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
IMAGES = Path.home() / "labs/aut01-validation/images"
BASE = IMAGES / "ubuntu-24.04-server-cloudimg-amd64.img"
SHA = "ce8aacfc51dca2628edf87901336f21d0443bb9961d8523e727f33d76c2c77e2"
DEBIAN = IMAGES / "20261217-2695/debian-13-generic-amd64-20261217-2695.qcow2"
SUDO_SHA256 = "890f4df01c8d753988a4a11a950a34f7e8537e5406605b5451f6293efa4f94af"
DEBIAN_SHA512 = (
    "9f1a8c1fbca490070086a4c815400a9e6da6815aabe14cc855f295177feb51b4"
    "d24eb88beeafcd8979231f7b0571b03cea264aa4a1c4eb8e18fcbcf8fb953c96"
)
FILES = {
    "scripts/network/automation-lab-network.py": "/usr/local/sbin/automation-lab-network.py",
    "deploy/systemd/automation-lab-network.service": "/etc/systemd/system/automation-lab-network.service",
    "configs/proxmox/p360/sysctl.d/90-automation-lab.conf": "/etc/sysctl.d/90-automation-lab.conf",
    "tests/network/test_automation_lab.py": "/root/tests/network/test_automation_lab.py",
    "tests/network/guest.sh": "/root/aut01.sh",
}
BACKUP_FILES = {
    "scripts/network/backup-lab-network.py": "/usr/local/sbin/backup-lab-network.py",
    "deploy/systemd/backup-lab-network.service": "/etc/systemd/system/backup-lab-network.service",
    "tests/network/backup_namespace.sh": "/root/aut01.sh",
}
GUARD_UNIT = "deploy/systemd/lab-relay-guard.service"
GUARD_HELPER = "/usr/local/sbin/lab-relay-guard.py"
LISTENER_FILES = {
    GUARD_UNIT: "/etc/systemd/system/lab-relay-guard.service",
    "configs/proxmox/p360/ssh/sshd_config.relay": "/etc/ssh/sshd_config.relay",
    "deploy/systemd/lab-relay.service": "/etc/systemd/system/lab-relay.service",
}
RELAY_FILES = {
    **LISTENER_FILES,
    "tests/network/loopback_guard.py": GUARD_HELPER,
    "tests/network/relay.sh": "/root/aut01.sh",
    "tests/network/relay_fixture.py": "/root/relay_fixture.py",
}
AUTOMATION_RELAY_FILES = {
    "configs/proxmox/p360/ssh/sshd_config.relay": "/etc/ssh/sshd_config.relay",
    "configs/proxmox/p360/sudoers/automation-relay": "/root/policy",
    "scripts/network/automation-relay.py": "/root/dispatcher",
    "scripts/network/automation-connect.py": "/root/connector",
    "scripts/network/automation-lab-network.py": "/root/network.py",
    "tests/network/automation_relay.sh": "/root/aut01.sh",
}
GUARD_FILES = {
    **LISTENER_FILES,
    "configs/proxmox/p360/nftables/lab-relay.nft": "/etc/lab-relay.nft",
    "scripts/network/lab-relay-guard.py": GUARD_HELPER,
    "tests/network/relay_guard.sh": "/root/aut01.sh",
}
CASES = {
    "normal": "mocks capabilities topology repeat cleanup recreate",
    "failure": "bridge collisions markers partial drift recovery",
    "service": "unit propagation restart enabled reboot cleanup",
    "relay": (
        "tools unit policy absent delayed lifecycle missing-key invalid-config "
        "backup automation host-pins downstream-auth relay-auth admin-auth "
        "selectors terminal forwarding controls locked publickey-only expired "
        "source restricted stream pam-sessions withdrawn restored "
        "exhausted no-auto-restart manual reboot cleanup"
    ),
}
UBUNTU_CASES = tuple(CASES)
CASES["backup"] = "B1 B2 B3 B4"
CASES["guard"] = "F1 F2 F3 F4 F5"
CASES["debian"] = "D1 D2 D3 D4 D5 D6"
CASES["automation-relay"] = "G1 G2 G3 G4 G5 G6"
REBOOT_CASES = {"service", "relay"}


def check_base(base):
    algorithm, expected = ("sha512", DEBIAN_SHA512) if base == DEBIAN else ("sha256", SHA)
    with base.open("rb") as image:
        if hashlib.file_digest(image, algorithm).hexdigest() != expected:
            raise RuntimeError("Base image mismatch")
    print("Base", algorithm.upper(), "verified", expected, flush=True)


def scenario(name, evidence, base, sudo_deb=None):
    log = evidence / f"{name}.log"
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="aut01-") as work:
        seed = f"""#cloud-config
users: []
disable_root: true
ssh_pwauth: false
package_update: false
package_upgrade: false
write_files:
"""
        files = RELAY_FILES if name in {"relay", "debian"} else FILES
        if name == "guard":
            files = GUARD_FILES
        elif name == "automation-relay":
            files = AUTOMATION_RELAY_FILES
        elif name == "backup":
            files = BACKUP_FILES
        for src, dest in files.items():
            data = (ROOT / src).read_bytes()
            seed += f"""  - path: {dest}
    permissions: '0644'
    encoding: b64
    content: {base64.b64encode(data).decode()}
"""
        seed += f"runcmd:\n  - [/bin/bash, /root/aut01.sh, {name}]\n"
        Path(work, "user-data").write_text(seed)
        Path(work, "meta-data").write_text(f"instance-id: aut01-{name}\nlocal-hostname: aut01\n")
        artifacts = ["user-data", "meta-data"]
        if name == "automation-relay":
            package = sudo_deb.read_bytes()
            if hashlib.sha256(package).hexdigest() != SUDO_SHA256:
                raise RuntimeError("Unexpected sudo package")
            Path(work, "sudo.deb").write_bytes(package)
            artifacts.append("sudo.deb")
        subprocess.run(["genisoimage", "-quiet", "-output", "seed.iso", "-volid", "cidata",
                        "-joliet", "-rock", *artifacts], cwd=work, check=True, timeout=30)
        subprocess.run(["qemu-img", "create", "-f", "qcow2", "-F", "qcow2", "-b",
                        base, "disk.qcow2", "6G"], cwd=work, check=True, timeout=30)
        print(name, log, flush=True)
        subprocess.run(["qemu-system-x86_64", "-machine", "q35,accel=tcg", "-cpu", "max",
                        "-smp", "2", "-m", "1536", "-nic", "none", "-display", "none",
                        "-monitor", "none", "-serial", f"file:{log}", "-cdrom", "seed.iso",
                        "-drive", "file=disk.qcow2,format=qcow2,if=virtio"],
                       cwd=work, check=True, timeout=1200 if name in REBOOT_CASES else 900)
    check_results(name, log)


def check_results(name, log):
    lines = log.read_text(errors="replace").splitlines()
    if any("ordering cycle" in line.lower() for line in lines):
        raise RuntimeError(f"Boot ordering cycle in {log}")
    # The serial getty can leave its prompt on the same line as a boot ID.
    records = (line.removeprefix("aut01 login: ") for line in lines)
    results = [line for line in records if line.startswith("AUT01 ")]
    print(*results, sep="\n", flush=True)
    boots = [line for line in results if re.fullmatch(r"AUT01 BOOT [0-9a-f-]{36}", line)]
    expected = [f"AUT01 PASS {case}" for case in CASES[name].split()]
    if name in REBOOT_CASES:
        if len(boots) != 2 or boots[0] == boots[1]:
            raise RuntimeError("Expected two distinct boots")
        expected.insert(expected.index("AUT01 PASS reboot"), boots[1])
    if not boots or results != [boots[0], *expected, f"AUT01 COMPLETE {name}"]:
        raise RuntimeError(f"Missing or unexpected results in {log}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=[*CASES, "all"])
    parser.add_argument("--sudo-deb", type=Path, help="Authenticated offline Debian sudo package")
    args = parser.parse_args()
    choice = args.scenario
    if (choice == "automation-relay") != (args.sudo_deb is not None):
        parser.error("--sudo-deb is required exclusively for automation-relay")
    if os.getuid() == 0 or os.geteuid() == 0:
        parser.error("Use an unprivileged account")
    os.umask(0o077)
    base = DEBIAN if choice in {"debian", "automation-relay"} else BASE
    check_base(base)
    evidence = Path(tempfile.mkdtemp(dir="/tmp", prefix="aut01-evidence-"))
    try:
        for name in UBUNTU_CASES if choice == "all" else [choice]:
            scenario(name, evidence, base, args.sudo_deb)
    finally:
        check_base(base)
