"""Only for the original offline SSH fixtures, which require loopback TCP 2222."""
from pathlib import Path
import socket
import subprocess
import sys

if (socket.gethostname() != "aut01" or socket.if_nameindex() != [(1, "lo")]
        or subprocess.check_output(["systemd-detect-virt"]).strip() != b"qemu"
        or sys.argv[1:] not in (["start"], ["verify"], ["stop"])):
    sys.exit("Expected isolated loopback-only SSH fixture")
if sys.argv[1] == "verify":
    lines = Path("/etc/ssh/sshd_config.relay").read_text().splitlines()
    if [line for line in lines if line.startswith("ListenAddress ")] != ["ListenAddress 192.0.2.10"]:
        sys.exit("Unexpected SSH fixture address")
