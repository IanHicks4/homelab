"""No host network operations. Exercise the backup helper's refusal paths."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, call, patch

source = Path(__file__).resolve().parents[2] / "scripts/network/backup-lab-network.py"
spec = importlib.util.spec_from_file_location("backup_lab", source)
lab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lab)


class BackupLifecycle(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        root = Path(work.name)
        self.ip = Mock(return_value="")
        self.host = {lab.BR: {"ifindex": 9}}
        self.inner = {"lo": {}}
        self.owner = {"bridge": 9, "namespace": [1, 2], "pair": [10, 3]}
        mocks = patch.multiple(
            lab, HANDLE=root / "handle", STATE=root / "state", ip=self.ip,
            run=Mock(side_effect=AssertionError("unexpected command")),
            links=lambda inside=False: self.inner if inside else self.host,
            namespace_id=Mock(return_value=[1, 2]), pair_id=Mock(return_value=[10, 3]),
            rows=Mock(return_value=[]), setting=Mock(return_value="1"))
        mocks.start()
        self.addCleanup(mocks.stop)

    def test_unexpected_bridge_member_or_host_route(self):
        self.host[lab.BR].update(flags=["UP"], linkinfo={"info_kind": "bridge",
                                                       "info_data": {"stp_state": 0}})
        self.host["uplink"] = {"master": lab.BR}
        lab.rows.return_value = [{"addr_info": []}]
        with self.assertRaisesRegex(RuntimeError, "Unexpected vmbr1 port"):
            lab.start()
        with self.assertRaisesRegex(RuntimeError, "overlaps"):
            lab.check_routes([{"dst": "10.50.10.1"}])
        self.ip.assert_not_called()

    def test_incomplete_marker(self):
        for raw in ("{", "{}", '{"bridge":true,"namespace":[1,2],"pair":[10,3]}'):
            lab.STATE.write_text(raw)
            with self.assertRaisesRegex(RuntimeError, "Invalid ownership"):
                lab.read_owner()
        self.ip.assert_not_called()

    def test_partial_failure_after_pair_creation(self):
        def simulate(*args, **kwargs):
            if args[:2] == ("link", "add"):
                self.inner[lab.PEER] = {}
                self.host[lab.HOST] = {}
            if args[:2] == ("link", "delete"):
                del self.host[lab.HOST], self.inner[lab.PEER]
            return ""

        self.ip.side_effect = simulate
        lab.setting.side_effect = RuntimeError("injected sysctl failure")
        with patch.object(lab, "bridge", return_value=9):
            with self.assertRaisesRegex(RuntimeError, "injected sysctl"):
                lab.start()
        self.assertIn(call("link", "delete", lab.HOST), self.ip.call_args_list)
        self.assertEqual(self.ip.call_args, call("netns", "delete", lab.NS))
        self.assertFalse(lab.STATE.exists())

    def test_unidentified_pair_left_for_review(self):
        self.inner[lab.PEER] = {}
        with self.assertRaisesRegex(RuntimeError, "Unexpected links"):
            lab.remove({"bridge": 9, "namespace": [1, 2]})
        self.ip.assert_called_once_with("netns", "pids", lab.NS)

    def test_busy_or_replaced_resources(self):
        self.inner[lab.PEER] = {}
        self.host[lab.HOST] = {"master": lab.BR}
        self.ip.return_value = "123"
        with self.assertRaisesRegex(RuntimeError, "drain"):
            lab.remove(self.owner)
        self.ip.return_value = ""
        lab.pair_id.return_value = [20, 3]
        with self.assertRaisesRegex(RuntimeError, "unexpected devices"):
            lab.remove(self.owner)
        lab.namespace_id.return_value = [1, 4]
        with self.assertRaisesRegex(RuntimeError, "identity changed"):
            lab.remove(self.owner)
        self.assertEqual(self.ip.call_args_list, [call("netns", "pids", lab.NS)] * 2)


if __name__ == "__main__":
    unittest.main()
