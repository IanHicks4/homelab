#!/usr/bin/python3 -IS
"""Join the managed network, permanently shed privilege, then relay SSH."""
from contextlib import suppress
import json
import os
import pwd
import select
import socket
import stat
import sys


def marker_namespace():
    def open_marker(path, flags):
        # Refuse symlinks and avoid blocking on a FIFO before checking its type.
        return os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY)

    with open("/run/automation-lab-network.json", encoding="ascii", opener=open_marker) as marker:
        info = os.fstat(marker.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077:
            raise ValueError
        owner = json.load(marker)

    # Match the complete on-disk record required by automation-lab-network.py.
    def positive(value):
        return type(value) is int and value > 0

    def identity(value):
        return isinstance(value, list) and len(value) == 2 and all(map(positive, value))

    if not (isinstance(owner, dict) and set(owner) == {"bridge", "namespace", "pair"}
            and positive(owner["bridge"]) and identity(owner["namespace"])
            and identity(owner["pair"])):
        raise ValueError
    return owner["namespace"]


def enter_network():
    account = pwd.getpwnam("automation-relay")
    if not account.pw_uid or not account.pw_gid:
        raise ValueError
    expected = marker_namespace()
    fd = os.open("/run/netns/automation-lab-access", os.O_RDONLY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        current = os.stat("/proc/self/ns/net")
        if expected != [info.st_dev, info.st_ino] or os.path.samestat(info, current):
            raise ValueError
        os.setns(fd, os.CLONE_NEWNET)
    finally:
        os.close(fd)
    os.setgroups([])
    os.setresgid(account.pw_gid, account.pw_gid, account.pw_gid)
    os.setresuid(account.pw_uid, account.pw_uid, account.pw_uid)


def relay(peer):
    # One bounded buffer per direction so backpressure cannot block reverse traffic.
    peer.setblocking(False)
    os.set_blocking(1, False)
    sending = receiving = b""
    stdin_open = peer_open = True
    while peer_open or sending:
        readers = []
        writers = []
        if sending:
            writers.append(peer)
        elif stdin_open and peer_open:
            readers.append(0)
        if receiving:
            writers.append(1)
        elif peer_open:
            readers.append(peer)
        readable, writable, _ = select.select(readers, writers, [])
        # Readiness can change. Retry only on the next select, keeping both buffers.
        if 0 in readable:
            try:
                sending = os.read(0, 32768)
            except BlockingIOError:
                pass
            else:
                if not sending:
                    stdin_open = False
                    peer.shutdown(socket.SHUT_WR)
        if peer in readable:
            with suppress(BlockingIOError):
                receiving = peer.recv(32768)
                peer_open = bool(receiving)
        if peer in writable:
            with suppress(BlockingIOError):
                sent = peer.send(sending)
                if not sent:
                    raise ConnectionError
                sending = sending[sent:]
        if 1 in writable:
            with suppress(BlockingIOError):
                written = os.write(1, receiving)
                if not written:
                    raise BrokenPipeError
                receiving = receiving[written:]


def main():
    if len(sys.argv) != 1:
        return 64
    try:
        enter_network()
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as peer:
            peer.settimeout(10)
            peer.bind(("10.50.20.30", 0))
            peer.connect(("10.50.20.10", 22))
            relay(peer)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        print("Automation transport failed", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
