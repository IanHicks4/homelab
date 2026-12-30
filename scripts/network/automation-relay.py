#!/usr/bin/python3 -IS
"""Forced command for the automation transport account."""
import os
import sys


def main():
    if len(sys.argv) != 1 or os.environb.get(b"SSH_ORIGINAL_COMMAND") != b"automation":
        print("Invalid relay request", file=sys.stderr)
        return 64
    sudo = "/usr/bin/sudo"
    try:
        os.execve(sudo, [sudo, "-n", "--", "/usr/local/libexec/lab-relay/automation-connect"], {})
    except OSError:
        print("Relay unavailable", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
