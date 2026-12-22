"""Deterministic policy tests, separate from true engine trials."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from addressee_detector import compact
import acoustic_cases as a
import speech_cases
import uplink_cases
import name_cases
import short_cases as s


class Locked(unittest.TestCase):
    def test_fresh_phrases_and_speakers(self):
        previous = [*speech_cases.GROUPS.values(), a.DEV, a.TEST, uplink_cases.HELD, *name_cases.DIALOGS]
        old = {compact(p.text) for group in previous for p in group}
        new = [p for dialog in s.DIALOGS for p in dialog]
        self.assertEqual(len(new), 24)
        self.assertEqual(len(set(compact(p.text) for p in new)), 24)
        self.assertEqual(old & {compact(p.text) for p in new}, set())
        self.assertFalse(set(s.VOICES) & {*a.DEV_IDS, *a.TEST_IDS, *uplink_cases.SPEAKERS, *name_cases.VOICES})
        self.assertEqual(len(set(s.VOICES)), 3)
        self.assertEqual(len(set(s.DERIVED)), 8)
        self.assertEqual(sum(p.goal == "brake" for p in new), 6)
        self.assertEqual(sum(p.goal == "brake" for i,p in enumerate(new,1) if i in s.DERIVED), 2)
