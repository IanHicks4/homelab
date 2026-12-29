"""Offline P360 management link. Run only under separate lab authorization."""
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

BR, HOST, PEER = "vmbr1", "bl-host", "bl-ns"
NS = "backup-lab-access"
ADDR = ipaddress.ip_interface("10.50.10.30/24")
HANDLE = Path("/run/netns") / NS
STATE = Path("/run/backup-lab-network.json")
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


# Set all after creating the peer so it covers both lo and bl-ns.
POLICY = {
    "net.ipv4.ip_forward": 0,
    "net.ipv6.conf.all.forwarding": 0,
    "net.ipv6.conf.default.disable_ipv6": 1,
    "net.ipv6.conf.all.disable_ipv6": 1,
}


def links(inside=False):
    return {item["ifname"]: item for item in
            rows("-d", "link", "show", inside=inside)}


def bridge():
    inventory = links()
    link = inventory.get(BR, {})
    require(link.get("linkinfo", {}).get("info_kind") == "bridge"
            and "UP" in link.get("flags", []) and not link.get("master"),
            "Expected an independent, active vmbr1 bridge")
    require(setting(f"net.ipv6.conf.{BR}.disable_ipv6") == "1",
            "Apply and verify the approved bridge IPv6 policy first")
    require(not rows("address", "show", "dev", BR)[0]["addr_info"],
            "Unexpected address on vmbr1")
    require(link["linkinfo"]["info_data"]["stp_state"] == 0, "Unexpected bridge STP")
    # Only recognized guest-facing virtual ports may coexist on this offline bridge.
    for name, port in inventory.items():
        if port.get("master") != BR or name == HOST:
            continue
        kind = port.get("linkinfo", {}).get("info_kind")
        require((kind == "tun" and re.fullmatch(r"tap15[01]i[0-9]+", name)) or
                (kind == "veth" and re.fullmatch(r"fwpr15[01]p[0-9]+", name)),
                f"Unexpected vmbr1 port: {name}")
    return link["ifindex"]


def check_routes(routes):
    for route in routes:
        dest = route.get("dst", "default")
        if dest != "default":
            require(not ipaddress.ip_network(dest, strict=False).overlaps(ADDR.network),
                    f"Host route overlaps backup subnet: {dest}")


def namespace_id():
    info = HANDLE.lstat()
    require(stat.S_ISREG(info.st_mode), "Unexpected namespace handle")
    return [info.st_dev, info.st_ino]


def check_idle(owner):
    require(namespace_id() == owner["namespace"], "Namespace identity changed")
    require(not ip("netns", "pids", NS), "Namespace in use; drain clients first")


def pair_id():
    outer, inner = links()[HOST], links(True)[PEER]
    for item in (outer, inner):
        require(item["linkinfo"]["info_kind"] == "veth", "Unexpected link type")
    require(int((SYS / HOST / "iflink").read_text()) == inner["ifindex"]
            and int(ip("netns", "exec", NS, "/usr/bin/cat",
                       str(SYS / PEER / "iflink"))) == outer["ifindex"],
            "Veth peer mismatch")
    return [outer["ifindex"], inner["ifindex"]]


def verify(owner):
    require(namespace_id() == owner["namespace"], "Unrecognized namespace")
    require(bridge() == owner["bridge"], "Unexpected bridge identity")
    require(pair_id() == owner["pair"], "Veth identity changed")
    outer, inner = links()[HOST], links(True)
    require(set(inner) == {"lo", PEER} and outer.get("master") == BR
            and not inner[PEER].get("master") and PEER not in links(),
            "Unexpected namespace or bridge attachment")
    for item in [outer, inner[PEER], inner["lo"]]:
        require("UP" in item["flags"], "Interface is down")
    require(not rows("addr", "show", "dev", HOST)[0]["addr_info"],
            "Unexpected host veth address")
    addresses = rows("addr", "show", "dev", PEER, inside=True)[0]["addr_info"]
    require([(a["local"], a["prefixlen"]) for a in addresses] ==
            [(str(ADDR.ip), ADDR.network.prefixlen)], "Unexpected peer addresses")
    for key, value in POLICY.items():
        require(setting(key, inside=True) == str(value), f"Unexpected {key}")
    for dev in ("lo", PEER):
        require(setting(f"net.ipv6.conf.{dev}.disable_ipv6", inside=True) == "1",
                f"IPv6 enabled on {dev}")
    require(setting(f"net.ipv6.conf.{HOST}.disable_ipv6") == "1",
            "Unexpected IPv6 on host veth")
    routes = rows("-4", "route", "show", "table", "all", inside=True)
    require(all(r.get("dst", "default") != "default" for r in routes),
            "Unexpected default route")
    active = [r for r in routes if r.get("table") != "local"]
    require(len(active) == 1 and active[0].get("dst") == str(ADDR.network)
            and active[0].get("dev") == PEER and not active[0].get("gateway")
            and active[0].get("scope") == "link" and active[0].get("protocol") == "kernel"
            and active[0].get("prefsrc") == str(ADDR.ip)
            and active[0].get("table", "main") == "main",
            "Expected only the directly connected backup subnet")
    require(not rows("-6", "route", "show", "table", "all", inside=True),
            "Unexpected IPv6 route")
    check_routes(rows("-4", "route", "show", "table", "all"))


def remove(owner):
    # Never infer ownership from names alone, including on failed start.
    check_idle(owner)
    require(links()[BR]["ifindex"] == owner["bridge"], "Bridge identity changed")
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
    require(not os.path.lexists(HANDLE)
            and not {HOST, PEER}.intersection(links()), "Resource collision")
    check_routes(rows("-4", "route", "show", "table", "all"))
    ip("netns", "add", NS)
    owner["namespace"] = namespace_id()
    try:
        ip("link", "add", HOST, "type", "veth", "peer", "name", PEER, "netns", NS)
        owner["pair"] = pair_id()
        setting(f"net.ipv6.conf.{HOST}.disable_ipv6", 1)
        for key, value in POLICY.items():
            setting(key, value, inside=True)
        ip("link", "set", HOST, "master", BR)
        ip("addr", "add", str(ADDR), "dev", PEER, inside=True)
        ip("link", "set", "lo", "up", inside=True)
        ip("link", "set", PEER, "up", inside=True)
        ip("link", "set", HOST, "up")
        verify(owner)
        with STATE.open("x") as marker:
            json.dump(owner, marker)
    except Exception:
        print("Start failed. Checking ownership before cleanup.", file=sys.stderr)
        remove(owner)
        raise


def read_owner():
    # Failed starts may hold partial state in memory. Disk records must be complete.
    try:
        owner = json.loads(STATE.read_text(encoding="utf-8"))
    except (ValueError, RecursionError, OSError) as error:
        raise RuntimeError("Invalid ownership marker: cannot read JSON") from error

    def positive(value):
        return type(value) is int and value > 0

    def identity(value):
        return isinstance(value, list) and len(value) == 2 and all(map(positive, value))

    if not (isinstance(owner, dict) and set(owner) == {"bridge", "namespace", "pair"}
            and positive(owner["bridge"]) and identity(owner["namespace"])
            and identity(owner["pair"])):
        raise RuntimeError("Invalid ownership marker: expected complete resource identities")
    return owner


def operate(action):
    require(not os.path.lexists("/etc/netns/" + NS), "Unexpected namespace overrides")
    if os.path.lexists(STATE):
        info = STATE.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_uid == 0
                and info.st_mode & 0o077 == 0, "Untrusted ownership marker")
        owner = read_owner()
        verify(owner)
        if action == "stop":
            remove(owner)
            STATE.unlink()
    elif action == "start":
        start()
    else:
        require(action == "stop" and not os.path.lexists(HANDLE)
                and not {HOST, PEER}.intersection(links()), "No ownership marker; inspect manually")


if __name__ == "__main__":
    require(len(sys.argv) == 2 and sys.argv[1] in ("start", "verify", "stop"),
            "Expected start, verify or stop")
    require(os.geteuid() == 0, "Requires separately authorized host administration")
    os.umask(0o077)
    with open("/run/backup-lab-network.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            operate(sys.argv[1])
        except (RuntimeError, OSError, subprocess.SubprocessError, KeyError, ValueError) as error:
            sys.exit(str(error))
        print(f"{NS}: {sys.argv[1]} successful")
