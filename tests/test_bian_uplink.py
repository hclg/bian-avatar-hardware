"""Host tests use the same microphone and websocket gate as the ESP32-S3 app."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from acoustic_cases import DEV, DEV_IDS, TEST, TEST_IDS
from addressee_detector import compact
from speech_cases import GROUPS
from uplink_cases import SPEAKERS, HELD


class Holdout(unittest.TestCase):
    def test_no_duplicate_prompt_or_speaker(self):
        old = {compact(x.text) for xs in [*GROUPS.values(), TEST, DEV] for x in xs}
        new = {compact(x.text) for x in HELD}
        self.assertEqual(len(new), len(HELD))
        self.assertTrue(new.isdisjoint(old))
        self.assertTrue(set(SPEAKERS).isdisjoint((*DEV_IDS, *TEST_IDS)))
        self.assertEqual(len(set(SPEAKERS)), 3)

    def test_default_board_gate_and_ram_revocation(self):
        with tempfile.TemporaryDirectory() as folder:
            binary = Path(folder)/"voice"
            subprocess.run(["c++", "-std=c++17", "-Wall", "-Wextra", "-Werror",
                            "-I", ROOT/"rover/main", ROOT/"tests/rover_voice.cc", "-o", binary],
                           check=True)
            subprocess.run([binary], check=True)
