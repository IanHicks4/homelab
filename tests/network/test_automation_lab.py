"""Repository-only unit tests. All network and process operations are doubles."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

source = Path(__file__).resolve().parents[2] / "scripts/network/automation-lab-network.py"
spec = importlib.util.spec_from_file_location("automation_lab", source)
lab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lab)


class Lifecycle(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.calls = []
        self.members = set()
        self.hosts = {"vmbr2": {"ifindex": 77, "flags": ["UP"],
                                "linkinfo": {"info_kind": "bridge"}}}
        self.inner = {"lo": {"flags": ["UP"]}}
        self.busy = False
        self.route = {"dst": "10.50.20.0/24", "dev": "al-ns"}
        self.patch = patch.multiple(
            lab, HANDLE=root / "handle", STATE=root / "marker", SYS=root,
            links=lambda inside=False: self.inner if inside else self.hosts,
            ports=lambda: self.members, rows=self.rows, ip=self.ip,
            setting=lambda name, *a, **kw: "0" if "forward" in name else "1",
            run=Mock(side_effect=AssertionError("No command execution allowed")))
        self.patch.start()
        self.addCleanup(self.patch.stop)
        (root / "al-host").mkdir()
        (root / "al-host/iflink").write_text("2")

    def rows(self, *args, inside=False):
        if args[0] in ("addr", "address"):
            addresses = [{"local": "10.50.20.30", "prefixlen": 24}] if inside else []
            return [{"addr_info": addresses}]
        return [self.route] if inside and args[0] == "-4" else []

    def ip(self, *args, inside=False):
        self.calls.append(args)
        if args[:2] == ("netns", "add"):
            lab.HANDLE.touch()
        elif args[:2] == ("netns", "exec"):
            return "78"
        elif args[:2] == ("netns", "pids"):
            return "123" if self.busy else ""
        elif args[:2] == ("netns", "delete"):
            lab.HANDLE.unlink()
        elif args[:2] == ("link", "add"):
            for group, name, index in [(self.hosts, lab.HOST, 78), (self.inner, lab.PEER, 2)]:
                group[name] = {"ifindex": index, "flags": [], "linkinfo": {"info_kind": "veth"}}
        elif args[:2] == ("link", "set"):
            item = (self.inner if inside else self.hosts)[args[2]]
            if args[3] == "master":
                item["master"] = args[4]
                self.members.add(args[2])
            else:
                item["flags"] = ["UP"]
        elif args[:2] == ("link", "delete"):
            self.members.discard(args[2])
            del self.hosts[args[2]], self.inner[lab.PEER]
        elif args[:2] != ("addr", "add"):
            raise AssertionError(args)

    def launch(self):
        lab.start()
        # Simulate root ownership of the private marker without requiring root.
        lab.STATE.chmod(0o600)
        original = Path.lstat

        def simulated(path):
            info = original(path)
            if path == lab.STATE:
                return Mock(st_mode=info.st_mode, st_uid=0)
            return info
        mock = patch.object(Path, "lstat", simulated)
        mock.start()
        self.addCleanup(mock.stop)

    def test_invalid_persisted_markers(self):
        self.launch()
        original = lab.STATE.read_text()
        owner = json.loads(original)
        invalid = ["{", "null", "[]", "{}"]
        for key in owner:
            invalid.append(json.dumps({k: v for k, v in owner.items() if k != key}))
        for fields in ({"bridge": True}, {"bridge": 0}, {"namespace": [1]},
                       {"namespace": ["1", 2]}, {"pair": [1, False]},
                       {"pair": [1, 2.0]}, {"pair": None}, {"extra": 1}):
            invalid.append(json.dumps({**owner, **fields}))
        before = self.calls.copy()
        for raw in invalid:
            lab.STATE.write_text(raw)
            for action in ("start", "verify", "stop"):
                with self.subTest(raw=raw, action=action):
                    with self.assertRaisesRegex(lab.MarkerError, "Invalid ownership marker"):
                        lab.operate(action)
                    self.assertEqual(self.calls, before)
                    self.assertEqual(lab.STATE.read_text(), raw)
        lab.STATE.write_text(original)
        lab.operate("verify")
        lab.operate("stop")

    def test_round_trip(self):
        self.launch()
        lab.operate("start")
        lab.operate("verify")
        self.assertEqual(self.calls.count(("netns", "add", lab.NS)), 1)
        lab.operate("stop")
        lab.operate("stop")
        self.assertEqual(set(self.hosts), {lab.BR})
        self.assertFalse(lab.STATE.exists() or lab.HANDLE.exists())

    def test_policy_gate(self):
        with patch.object(lab, "setting", return_value="0"):
            with self.assertRaisesRegex(RuntimeError, "IPv6 policy"):
                lab.start()
        self.assertFalse(self.calls)

    def test_foreign_member(self):
        self.members.add("tap160i0")
        with self.assertRaisesRegex(RuntimeError, "collision"):
            lab.start()
        self.assertFalse(self.calls)

    def test_foreign_handle(self):
        lab.HANDLE.touch()
        with self.assertRaises(RuntimeError):
            lab.start()
        self.assertFalse(self.calls)

    def test_route_conflict(self):
        lab.check_routes([{"dst": "default"}, {"dst": "10.50.10.0/24"}])
        for network in ("10.50.20.0/24", "10.50.20.10", "10.0.0.0/8"):
            with self.assertRaises(RuntimeError):
                lab.check_routes([{"dst": network}])

    def test_failed_start_unwinds(self):
        self.route["dst"] = "default"
        with self.assertRaisesRegex(RuntimeError, "connected"):
            lab.start()
        self.assertFalse(lab.HANDLE.exists() or lab.STATE.exists())
        self.assertEqual(set(self.hosts), {lab.BR})

    def test_refuse_busy_or_replaced_links(self):
        self.launch()
        self.busy = True
        with self.assertRaisesRegex(RuntimeError, "drain"):
            lab.operate("stop")
        self.busy = False
        self.members.add("tap160i0")
        with self.assertRaisesRegex(RuntimeError, "other members"):
            lab.operate("stop")
        self.members.remove("tap160i0")
        self.inner[lab.PEER]["ifindex"] = 5
        with self.assertRaisesRegex(RuntimeError, "peer mismatch"):
            lab.operate("stop")
        self.assertTrue(lab.STATE.exists() and lab.HANDLE.exists())

    def test_repeated_start_detects_drift(self):
        self.launch()
        self.route["gateway"] = "10.50.20.1"
        with self.assertRaisesRegex(RuntimeError, "connected"):
            lab.operate("start")
        self.assertTrue(lab.STATE.exists() and lab.HANDLE.exists())


if __name__ == "__main__":
    unittest.main()
