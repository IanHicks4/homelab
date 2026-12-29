"""Private systemd entry points for the exclusive inet lab_relay table."""
import argparse
import hashlib
from pathlib import Path
import re
import subprocess

RULES = Path("/etc/lab-relay.nft")
# A syntactically valid empty or broader ruleset must never authorize startup.
SHA256 = "3c0f3dc80274ab45e0941f9f6e725bf1f4329008fb94cba638d5d97016aae6d6"
STATE = Path("/run/lab-relay-guard/table")


def nft(*args, data=None):
    return subprocess.run(
        ["/usr/sbin/nft", *args], input=data, stdout=subprocess.PIPE, check=True
    ).stdout


def snapshot():
    # Include handles to detect replacement, but exclude changing counter values.
    listing = nft("-n", "-a", "-s", "list", "table", "inet", "lab_relay")
    match = re.match(rb"table inet lab_relay \{\s*# handle ([0-9]+)\n", listing)
    if not match:
        raise SystemExit("Cannot identify lab_relay table handle")
    return listing, match[1].decode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "verify", "stop"))
    action = parser.parse_args().action
    if action == "start":
        rules = RULES.read_bytes()
        if hashlib.sha256(rules).hexdigest() != SHA256:
            raise SystemExit("Unreviewed relay guard configuration")
        nft("-c", "-f", "-", data=rules)
        nft("-f", "-", data=rules)
        listing, _ = snapshot()
        with STATE.open("xb") as record:
            record.write(listing)
        return

    listing, handle = snapshot()
    if listing != STATE.read_bytes():
        raise SystemExit("Relay guard ownership or rules changed")
    if action == "stop":
        nft("delete", "table", "inet", "handle", handle)


if __name__ == "__main__":
    main()
