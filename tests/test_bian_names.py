"""Policy tests never count as speech evidence."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from acoustic_cases import DEV, DEV_IDS, TEST, TEST_IDS
from addressee_detector import compact
from name_cases import DIALOGS, VOICES
from speech_cases import GROUPS
from uplink_cases import HELD, SPEAKERS


class Calls(unittest.TestCase):
    def test_holdout_identity(self):
        old = {compact(x.text) for group in (*GROUPS.values(), TEST, DEV, HELD) for x in group}
        new = [compact(x.text) for group in DIALOGS for x in group]
        self.assertEqual(len(set(new)), 30)
        self.assertEqual(len(new), 30)
        self.assertTrue(old.isdisjoint(new))
        self.assertEqual(len(set(VOICES)), 3)
        self.assertTrue(set(VOICES).isdisjoint((*DEV_IDS, *TEST_IDS, *SPEAKERS)))
