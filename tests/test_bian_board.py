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
