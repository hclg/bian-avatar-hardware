"""Synthetic policy checks. Acoustic results require the separate real-engine trial."""
from array import array
import hashlib
import importlib.util
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from addressee_detector import compact
from bian_media import Segment
from bian_acoustic import lift, Monitor
import factor_cases as f


def pcm(level, ms):
    return array("h", [level, -level]*(ms*8)).tobytes()


class Factors(unittest.TestCase):
    def test_isolation(self):
        import acoustic_cases as a
        import speech_cases, uplink_cases, name_cases, short_cases
        previous = [*speech_cases.GROUPS.values(), a.DEV, a.TEST, uplink_cases.HELD,
                    *name_cases.DIALOGS, *short_cases.DIALOGS]
        old = {compact(p.text) for group in previous for p in group}
        new = [compact(p.text) for group in f.DIALOGS for p in group]
        self.assertEqual(len(set(new)), 18)
        self.assertEqual(old.intersection(new), set())
        self.assertFalse(set(f.VOICES) & {*a.DEV_IDS, *a.TEST_IDS, *uplink_cases.SPEAKERS,
                                         *name_cases.VOICES, *short_cases.VOICES})
        data = Path(f.__file__).read_bytes().replace(b"\r\n", b"\n")
        self.assertEqual(hashlib.sha256(data).hexdigest(),
                         "72c73684b270de1bf2697acf2c3f1bdc057062ae6f09a290bdb12363556a958d")

    def test_full_buffer_only_private_and_bounded(self):
        for enabled in (False, True):
            s = Segment(fine=True, weak_stop=enabled)
            for i in range(50):
                s.push(pcm(180, 60))
            self.assertEqual(bool(s.weak), enabled)
            self.assertEqual(len(s.audio), 6400)
            s.push(pcm(180, 60))
            self.assertIsNone(s.weak)
            self.assertFalse(s.flush())
            self.assertFalse(s.weak)
            s.push(pcm(700, 120))
            self.assertIsNone(s.weak)
            self.assertTrue(s.flush())
            s.push(pcm(160, 60))
            s.clear()
            self.assertFalse(s.weak)

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "speech extras")
    def test_reject_missing_contrast_short_and_disagreement(self):
        for sample in (pcm(180, 460), pcm(80, 320)+pcm(250, 110), pcm(10, 180)+pcm(90, 180)):
            self.assertIsNone(lift(sample, 450))
        full = pcm(0, 180)+pcm(180, 120)+pcm(0, 180)
        self.assertEqual(len(lift(full, 450)), len(full)//2)
        watcher = Mock()
        watcher.voice.segment.threshold = 450
        watcher.model.lock = threading.Lock()
        watcher.model.decode.side_effect = ["停车", "停车场", "停一下", "停一下"]
        self.assertFalse(Monitor.faint(watcher, full))
        self.assertTrue(Monitor.faint(watcher, full))
