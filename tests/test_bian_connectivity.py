"""Service checks use fake responses and processes, without touching a running Hub."""
import importlib.util
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch


def load_script(name):
    path = Path(__file__).resolve().parents[1] / "server" / (name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"winreg": Mock(), "psutil": Mock(Error=Exception)}), \
            patch.object(Path, "mkdir"):
        spec.loader.exec_module(module)
    return module


class ConnectivityTest(unittest.TestCase):
    def setUp(self):
        self.switch = load_script("bian_server_switch")
        self.daemon = load_script("bian_server_daemon")

    def test_both_supervisor_and_switch_require_v4(self):
        for service, opener in ((self.switch, self.switch._OPENER), (self.daemon, self.daemon._HTTP)):
            for payload, expected in (
                (b'{"ok": true, "agent": "Bian-Hub-V4"}', True),
                (b'{"ok": false, "agent": "Bian-Hub-V4"}', False),
                (b'{"ok": true, "agent": "legacy"}', False),
                (b'<html>', False), (b'[]', False),
            ):
                with patch.object(opener, "open", return_value=io.BytesIO(payload)):
                    self.assertEqual(service.hub_ready(), expected)
            with patch.object(opener, "open", side_effect=TimeoutError):
                self.assertFalse(service.hub_ready())

    def test_forwarder_alone_is_not_a_voice_server(self):
        self.switch.get_lan_ip = lambda: "192.0.2.1"
        ota = b"ws://192.0.2.1:8000/xiaozhi/v1/"
        for ws, route, expected in (
            (TimeoutError(), io.BytesIO(ota), (False, True)),
            (io.BytesIO(b"Server is running\n"), io.BytesIO(ota), (True, True)),
            (io.BytesIO(b"Server is running"), io.BytesIO(b"ws://localhost:8000/"), (True, False)),
        ):
            with patch.object(self.switch._OPENER, "open", side_effect=[ws, route]):
                self.assertEqual(self.switch.voice_services(), expected)

    def test_recovery_ignores_other_processes(self):
        proc = Mock(pid=1234)
        proc.poll.return_value = None
        root = self.daemon.psutil.Process.return_value
        script = str(self.daemon.BASE_DIR / "pc_control_agent.py")
        root.ppid.return_value = -1
        root.cmdline.return_value = ["python.exe", script]
        self.daemon.retire_unready_hub(proc)
        root.ppid.return_value = self.daemon.os.getpid()
        root.cmdline.return_value = ["python.exe", script + ".other"]
        self.daemon.retire_unready_hub(proc)
        root.children.assert_not_called()
        proc.terminate.assert_not_called()
        proc.wait.assert_not_called()

        root.cmdline.return_value = ["python.exe", "-u", script]
        hub, other = Mock(), Mock()
        hub.name.return_value = other.name.return_value = "python.exe"
        hub.cmdline.return_value = root.cmdline.return_value
        other.cmdline.return_value = ["python.exe", "other.py"]
        root.children.return_value = [hub, other]
        self.daemon.retire_unready_hub(proc)
        hub.terminate.assert_called_once()
        other.terminate.assert_not_called()
        proc.wait.assert_called_once()
