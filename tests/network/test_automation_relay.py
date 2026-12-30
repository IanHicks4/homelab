"""Offline only. Never invoke sudo, setns or an IP socket."""
import contextlib
import importlib.util
import io
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, call, patch

ROOT = Path(__file__).resolve().parents[2]
CONNECT = "/usr/local/libexec/lab-relay/automation-connect"


def load(name):
    path = ROOT / "scripts/network" / (name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


dispatcher = load("automation-relay")
connector = load("automation-connect")


class RelayTests(unittest.TestCase):
    def setUp(self):
        self.stdout = self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))
        self.enterContext(patch.object(sys, "argv", ["program"]))

    def tearDown(self):
        self.assertEqual(self.stdout.getvalue(), "")

    def test_selector(self):
        with patch.object(dispatcher.os, "execve", side_effect=OSError) as execute:
            for value in (None, b"", b"validation", b"target", b"test", b"backup",
                          b" automation", b"automation\n", b"automation host",
                          b"automation;id", b"automation\xff", b"10.50.20.10"):
                env = {} if value is None else {b"SSH_ORIGINAL_COMMAND": value}
                with patch.dict(os.environb, env, clear=True):
                    self.assertEqual(dispatcher.main(), 64)
            execute.assert_not_called()
            with patch.dict(os.environ, SSH_ORIGINAL_COMMAND="automation"):
                self.assertEqual(dispatcher.main(), 1)
            execute.assert_called_once_with("/usr/bin/sudo", ["/usr/bin/sudo", "-n", "--", CONNECT], {})

    def test_policy(self):
        policy = (ROOT / "configs/proxmox/p360/sudoers/automation-relay").read_text()
        self.assertEqual(policy.splitlines(), [
            'Defaults:automation-relay env_reset, !env_keep, !env_check, secure_path="/usr/sbin:/usr/bin:/sbin:/bin"',
            f'automation-relay ALL=(root:root) NOPASSWD: NOSETENV: {CONNECT} ""',
        ])

    def test_arguments(self):
        with patch.object(connector, "enter_network") as enter, patch.object(connector, "socket"):
            for arg in ("", "--", "backup-lab-access", "22"):
                sys.argv[:] = ["program", arg]
                self.assertEqual(connector.main(), 64)
            enter.assert_not_called()

    def test_network_boundary(self):
        with (patch.object(connector, "os") as system, patch.object(connector, "pwd") as users,
              patch.object(connector, "open", create=True) as marker,
              patch.object(connector, "socket") as net, patch.object(connector, "relay") as pump):
            marker.return_value.__enter__.return_value.read.return_value = '{"namespace":[1,2]}'
            users.getpwnam.return_value.pw_uid = 101
            users.getpwnam.return_value.pw_gid = 102
            system.fstat.return_value = os.stat_result((0, 2, 1, 0, 0, 0, 0, 0, 0, 0))
            system.path.samestat.return_value = False
            system.open.return_value = 9
            for operation in (system.open, system.setns, system.setresuid):
                operation.side_effect = OSError
                self.assertEqual(connector.main(), 1)
                operation.side_effect = None
            system.path.samestat.return_value = True
            self.assertEqual(connector.main(), 1)
            system.path.samestat.return_value = False
            marker.return_value.__enter__.return_value.read.return_value = '{"namespace":[1,3]}'
            self.assertEqual(connector.main(), 1)
            marker.return_value.__enter__.return_value.read.return_value = '{"namespace":[1,2]}'
            net.socket.assert_not_called()
            order = MagicMock()
            for name in ("setns", "setgroups", "setresgid", "setresuid"):
                order.attach_mock(getattr(system, name), name)
            order.attach_mock(net.socket, "socket")
            peer = net.socket.return_value.__enter__.return_value
            peer.connect.side_effect = TimeoutError
            self.assertEqual(connector.main(), 1)
            system.open.assert_called_with("/run/netns/automation-lab-access", system.O_RDONLY | system.O_NOFOLLOW)
            self.assertEqual(order.mock_calls[:5], [
                call.setns(9, system.CLONE_NEWNET), call.setgroups([]),
                call.setresgid(102, 102, 102), call.setresuid(101, 101, 101),
                call.socket(net.AF_INET, net.SOCK_STREAM)])
            peer.settimeout.assert_called_once_with(10)
            peer.bind.assert_called_once_with(("10.50.20.30", 0))
            peer.connect.assert_called_once_with(("10.50.20.10", 22))
            pump.assert_not_called()
            peer.connect.side_effect = None
            self.assertEqual(connector.main(), 0)
            pump.assert_called_once_with(peer)

    def test_binary_half_close(self):
        data = bytes(range(256)) * 512
        incoming = io.BytesIO(data)
        reply = io.BytesIO(data[::-1])
        output = io.BytesIO()
        sent = io.BytesIO()
        peer = MagicMock()

        def ready(readers, writers, errors):
            # Delay the reply until the client half-closes.
            return ([r for r in readers if r == 0 or peer.shutdown.called], writers, [])

        with patch.object(connector, "os") as system, patch.object(connector.select, "select", ready):
            system.read.side_effect = lambda fd, size: incoming.read(size)
            system.write.side_effect = lambda fd, chunk: output.write(chunk[:997])
            peer.send.side_effect = lambda chunk: sent.write(chunk[:509])
            peer.recv.side_effect = reply.read
            connector.relay(peer)
            peer.shutdown.assert_called_once_with(connector.socket.SHUT_WR)
            self.assertEqual(sent.getvalue(), data)
            self.assertEqual(output.getvalue(), data[::-1])


if __name__ == "__main__":
    unittest.main()
