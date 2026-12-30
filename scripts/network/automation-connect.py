#!/usr/bin/python3 -IS
"""Join the managed network, permanently shed privilege, then relay SSH."""
import json
import os
import pwd
import select
import socket
import sys


def enter_network():
    account = pwd.getpwnam("automation-relay")
    if not account.pw_uid or not account.pw_gid:
        raise ValueError
    with open("/run/automation-lab-network.json", encoding="ascii") as marker:
        expected = json.load(marker)["namespace"]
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
        if 0 in readable:
            sending = os.read(0, 32768)
            if not sending:
                stdin_open = False
                peer.shutdown(socket.SHUT_WR)
        if peer in readable:
            receiving = peer.recv(32768)
            peer_open = bool(receiving)
        if peer in writable:
            sent = peer.send(sending)
            if not sent:
                raise ConnectionError
            sending = sending[sent:]
        if 1 in writable:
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
