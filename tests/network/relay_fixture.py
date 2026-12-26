#!/usr/bin/python3 -I
"""Guest-only byte pump standing in for the two namespace dispatchers."""
import os
import select
import socket
import sys

targets = {
    "backup": {"validation": "192.0.2.11", "target": "192.0.2.12"},
    "automation": {"test": "192.0.2.13"},
}
role = os.path.basename(sys.argv[0])
if role == "codex-relay-dispatch":
    role = "backup"
address = targets[role].get(os.environ.get("SSH_ORIGINAL_COMMAND"))
if not address:
    print(f"denied by {role}", file=sys.stderr)
    sys.exit(64)

with socket.create_connection((address, 22), timeout=10) as peer:
    streams = [0, peer]
    while True:
        for source in select.select(streams, [], [], 30)[0]:
            if source == 0:
                data = os.read(0, 32768)
                if data:
                    peer.sendall(data)
                else:
                    streams.remove(0)
                    peer.shutdown(socket.SHUT_WR)
            else:
                data = peer.recv(32768)
                if not data:
                    sys.exit(0)
                sys.stdout.buffer.write(data)
                sys.stdout.buffer.flush()
