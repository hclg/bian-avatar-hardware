"""Compile the same C++ board policies on a host without running firmware."""

import subprocess
import tempfile
import unittest
from pathlib import Path


class Board(unittest.TestCase):
    def test_host_policies(self):
        root = Path(__file__).resolve().parents[1]
        main = root / "rover/main"
        with tempfile.TemporaryDirectory() as tmp:
            for source in ("rover_trial.cc", "rover_guards.cc", "rover_manual.cc", "rover_fixture.cc"):
                with self.subTest(source=source):
                    binary = Path(tmp) / "test"
                    subprocess.run(
                        [
                            "c++",
                            "-std=c++17",
                            "-Wall",
                            "-Wextra",
                            "-Werror",
                            "-I",
                            str(main),
                            "-I",
                            str(main / "boards/bread-compact-wifi-lcd"),
                            str(root / "tests" / source),
                            "-o",
                            str(binary),
                        ],
                        check=True,
                    )
                    subprocess.run([str(binary)], cwd=tmp, timeout=5, check=True)

    def test_board_advertises_only_brake_chassis_and_read_only_status(self):
        import re
        main = Path(__file__).resolve().parents[1] / "rover/main"
        board = main / "boards/bread-compact-wifi-lcd/compact_wifi_board_lcd.cc"
        code = board.read_text()
        self.assertCountEqual(re.findall(r'mcp\.AddTool\(\s*"([^"]+)"', code), [
            "self.chassis.move", "self.chassis.get_status", "self.get_device_status"])
        self.assertNotIn("AddCommonTools(", (main / "application.cc").read_text())
        self.assertIn("bian::SpeakerStatus(GetAudioCodec())", code)
