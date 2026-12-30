"""Offline P360 management link. Run only under separate lab authorization."""
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

BR, HOST, PEER = "vmbr2", "al-host", "al-ns"
NS = "automation-lab-access"
ADDR = ipaddress.ip_interface("10.50.20.30/24")
HANDLE = Path("/run/netns") / NS
STATE = Path("/run/automation-lab-network.json")
SYS = Path("/sys/class/net")
IP = "/usr/sbin/ip"
SYSCTL = "/usr/sbin/sysctl"


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def run(*args):
    return subprocess.run(args, text=True, stdout=subprocess.PIPE, check=True,
                          timeout=8, env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                                          "LC_ALL": "C"}).stdout.strip()


def ip(*args, inside=False):
    prefix = ["-n", NS] if inside else []
    return run(IP, *prefix, *args)


def rows(*args, inside=False):
    return json.loads(ip("-j", *args, inside=inside))


def setting(name, value=None, inside=False):
    prefix = [IP, "netns", "exec", NS] if inside else []
    if value is not None:
        run(*prefix, SYSCTL, "-w", f"{name}={value}")
    return run(*prefix, SYSCTL, "-n", name)


def disable_ipv6(dev, inside=False):
    return setting(f"net.ipv6.conf.{dev}.disable_ipv6", 1, inside)


def links(inside=False):
    return {item["ifname"]: item for item in
            rows("-d", "link", "show", inside=inside)}


def bridge():
    link = links().get(BR, {})
    require(link.get("linkinfo", {}).get("info_kind") == "bridge"
            and "UP" in link.get("flags", []) and not link.get("master"),
            "Expected an independent, active vmbr2 bridge")
    require(setting(f"net.ipv6.conf.{BR}.disable_ipv6") == "1",
            "Apply and verify the approved bridge IPv6 policy first")
    require(not rows("address", "show", "dev", BR)[0]["addr_info"],
            "Unexpected address on vmbr2")
    return link["ifindex"]


def ports():
    return {entry.name for entry in (SYS / BR / "brif").iterdir()}


def members(inventory):
    attached = {name for name, link in inventory.items() if link.get("master") == BR}
    require(attached == ports(), "Inconsistent vmbr2 membership")
    return attached


def check_membership(inventory, creating):
    attached = members(inventory)
    if attached == {HOST}:
        return
    require(not creating and HOST in attached and len(attached) == 2,
            "Unexpected vmbr2 membership")
    # Only an existing management link may coexist with VM 160 net0.
    name, = attached - {HOST}
    info = inventory[name].get("linkinfo", {})
    kind = info.get("info_kind")
    data = info.get("info_data", {})
    require((name == "tap160i0" and kind == "tun"
             and ("type" not in data or data["type"] == "tap"))
            or (name == "fwpr160p0" and kind == "veth"),
            f"Unexpected vmbr2 port: {name}")


def check_routes(routes):
    for route in routes:
        dest = route.get("dst", "default")
        if dest != "default":
            require(not ipaddress.ip_network(dest, strict=False).overlaps(ADDR.network),
                    f"Host route overlaps automation subnet: {dest}")


def namespace_id():
    info = HANDLE.lstat()
    require(stat.S_ISREG(info.st_mode), "Unexpected namespace handle")
    return [info.st_dev, info.st_ino]


def check_idle(owner):
    require(namespace_id() == owner["namespace"], "Namespace identity changed")
    require(not ip("netns", "pids", NS), "Namespace in use; drain clients first")


def pair_id():
    outer, inner = links().get(HOST, {}), links(True).get(PEER, {})
    for item in (outer, inner):
        require(item.get("linkinfo", {}).get("info_kind") == "veth",
                "Missing or unexpected management veth")
    require(int((SYS / HOST / "iflink").read_text()) == inner["ifindex"]
            and int(ip("netns", "exec", NS, "/usr/bin/cat",
                       str(SYS / PEER / "iflink"))) == outer["ifindex"],
            "Veth peer mismatch")
    return [outer["ifindex"], inner["ifindex"]]


def verify(owner, *, creating=False):
    require(namespace_id() == owner["namespace"], "Unrecognized namespace")
    require(bridge() == owner["bridge"], "Unexpected bridge identity")
    check_membership(links(), creating)
    require(pair_id() == owner["pair"], "Veth identity changed")
    outer, inner = links()[HOST], links(True)
    require(set(inner) == {"lo", PEER} and outer.get("master") == BR,
            "Unexpected namespace or bridge attachment")
    for item in [outer, inner[PEER], inner["lo"]]:
        require("UP" in item["flags"], "Interface is down")
    require(not rows("addr", "show", "dev", HOST)[0]["addr_info"],
            "Unexpected host veth address")
    addresses = rows("addr", "show", "dev", PEER, inside=True)[0]["addr_info"]
    require([(a["local"], a["prefixlen"]) for a in addresses] ==
            [(str(ADDR.ip), ADDR.network.prefixlen)], "Unexpected peer addresses")
    for key, value in [("net.ipv4.ip_forward", "0"),
                       ("net.ipv6.conf.all.forwarding", "0"),
                       (f"net.ipv6.conf.{PEER}.disable_ipv6", "1")]:
        require(setting(key, inside=True) == value, f"Unexpected {key}")
    require(setting(f"net.ipv6.conf.{HOST}.disable_ipv6") == "1",
            "Unexpected IPv6 on host veth")
    routes = rows("-4", "route", "show", "table", "all", inside=True)
    active = [r for r in routes if r.get("table") != "local"]
    require(len(active) == 1 and active[0].get("dst") == str(ADDR.network)
            and active[0].get("dev") == PEER and not active[0].get("gateway"),
            "Expected only the directly connected automation subnet")
    require(all(r.get("dev") == "lo" for r in
                rows("-6", "route", "show", "table", "all", inside=True)),
            "Unexpected IPv6 route")
    check_routes(rows("-4", "route", "show", "table", "all"))


def remove(owner):
    # Never infer ownership from names alone, including on failed start.
    check_idle(owner)
    inventory = links()
    require(inventory[BR]["ifindex"] == owner["bridge"]
            and members(inventory) <= {HOST}, "Bridge changed or has other members")
    devices = set(links(True))
    if "pair" in owner:
        require(devices == {"lo", PEER} and pair_id() == owner["pair"]
                and links()[HOST].get("master") in (None, BR),
                "Refusing to delete unexpected devices")
        ip("link", "delete", HOST)
    require(set(links(True)) == {"lo"} and HOST not in links(),
            "Unexpected links remain")
    check_idle(owner)
    ip("netns", "delete", NS)
    require(not os.path.lexists(HANDLE), "Namespace handle remains")


def start():
    owner = {"bridge": bridge()}
    inventory = links()
    require(not members(inventory) and not os.path.lexists(HANDLE)
            and not {HOST, PEER}.intersection(inventory), "Resource collision")
    check_routes(rows("-4", "route", "show", "table", "all"))
    ip("netns", "add", NS)
    owner["namespace"] = namespace_id()
    try:
        setting("net.ipv4.ip_forward", 0, True)
        setting("net.ipv6.conf.all.forwarding", 0, True)
        ip("link", "add", HOST, "type", "veth", "peer", "name", PEER, "netns", NS)
        owner["pair"] = pair_id()
        disable_ipv6(HOST)
        disable_ipv6(PEER, True)
        ip("link", "set", HOST, "master", BR)
        ip("addr", "add", str(ADDR), "dev", PEER, inside=True)
        ip("link", "set", "lo", "up", inside=True)
        ip("link", "set", PEER, "up", inside=True)
        ip("link", "set", HOST, "up")
        verify(owner, creating=True)
        with STATE.open("x") as marker:
            json.dump(owner, marker)
    except Exception:
        print("Start failed. Checking ownership before cleanup.", file=sys.stderr)
        remove(owner)
        raise


class MarkerError(RuntimeError):
    pass


def read_owner():
    # Failed starts may hold partial state in memory. Disk records must be complete.
    try:
        owner = json.loads(STATE.read_text(encoding="utf-8"))
    except (ValueError, RecursionError, OSError) as error:
        raise MarkerError("Invalid ownership marker: cannot read JSON") from error

    def positive(value):
        return type(value) is int and value > 0

    def identity(value):
        return isinstance(value, list) and len(value) == 2 and all(map(positive, value))

    if not (isinstance(owner, dict) and set(owner) == {"bridge", "namespace", "pair"}
            and positive(owner["bridge"]) and identity(owner["namespace"])
            and identity(owner["pair"])):
        raise MarkerError("Invalid ownership marker: expected complete resource identities")
    return owner


def operate(action):
    if os.path.lexists(STATE):
        info = STATE.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_uid == 0
                and info.st_mode & 0o077 == 0, "Untrusted ownership marker")
        owner = read_owner()
        if action == "stop":
            remove(owner)
            STATE.unlink()
        else:
            verify(owner)
    elif action == "start":
        start()
    else:
        require(action == "stop" and not os.path.lexists(HANDLE)
                and HOST not in links(), "No ownership marker; inspect manually")


if __name__ == "__main__":
    require(len(sys.argv) == 2 and sys.argv[1] in ("start", "verify", "stop"),
            "Expected start, verify or stop")
    require(os.geteuid() == 0, "Requires separately authorized host administration")
    os.umask(0o077)
    with open("/run/automation-lab-network.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            operate(sys.argv[1])
        except MarkerError as error:
            sys.exit(str(error))
        print(f"{NS}: {sys.argv[1]} successful")
