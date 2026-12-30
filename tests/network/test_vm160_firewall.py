"""Static VM 160 policy invariants only. Proxmox must validate native syntax."""

import configparser
from pathlib import Path
import unittest


POLICY = Path(__file__).resolve().parents[2] / "configs/proxmox/p360/firewall/160.fw"


class VM160Firewall(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = configparser.ConfigParser(
            delimiters=(":",), allow_no_value=True, interpolation=None, comment_prefixes=("#",)
        )
        cls.policy.optionxform = str
        cls.policy.read_string(POLICY.read_text(encoding="utf-8"))

    def test_guest_controls(self):
        self.assertFalse(self.policy.defaults())
        self.assertCountEqual(self.policy.sections(), ["OPTIONS", "IPSET ipfilter-net0", "RULES"])
        self.assertEqual(dict(self.policy["OPTIONS"]), {
            "enable": "1", "policy_in": "DROP", "policy_out": "DROP",
            "ipfilter": "1", "macfilter": "1", "layer2_protocols": "ARP",
            "dhcp": "0", "ndp": "0", "radv": "0",
        })

    def test_single_guest_source(self):
        self.assertEqual(dict(self.policy["IPSET ipfilter-net0"]), {"10.50.20.10/32": None})

    def test_only_management_ssh_before_terminal_drops(self):
        rules = self.policy["RULES"]
        self.assertTrue(all(value is None for value in rules.values()))
        permit, *rest = [rule.split() for rule in rules]
        self.assertEqual(rest, [["IN", "DROP"], ["OUT", "DROP"]])
        self.assertEqual(permit[:2], ["IN", "ACCEPT"])
        # Match option pairs regardless of order, retaining duplicate flags.
        self.assertCountEqual(list(zip(permit[2::2], permit[3::2], strict=True)), [
            ("-i", "net0"), ("-source", "10.50.20.30/32"),
            ("-dest", "10.50.20.10/32"), ("-p", "tcp"), ("-dport", "22"),
        ])


if __name__ == "__main__":
    unittest.main()
