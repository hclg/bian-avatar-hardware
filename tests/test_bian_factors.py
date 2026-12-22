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

    def test_composition_holdout(self):
        import acoustic_cases as a
        import speech_cases, uplink_cases, name_cases, short_cases, composition_cases as new
        previous = [*speech_cases.GROUPS.values(), a.DEV, a.TEST, uplink_cases.HELD,
                    *name_cases.DIALOGS, *short_cases.DIALOGS, *f.DIALOGS]
        old = {compact(p.text) for group in previous for p in group}
        phrases = [compact(p.text) for group in new.DIALOGS for p in group]
        self.assertEqual(len(set(phrases)), 16)
        self.assertFalse(old.intersection(phrases))
        self.assertFalse(set(new.VOICES) & {*a.DEV_IDS, *a.TEST_IDS, *uplink_cases.SPEAKERS,
                                          *name_cases.VOICES, *short_cases.VOICES, *f.VOICES})

    def test_full_imperatives_only_no_effect_grants(self):
        from addressee_detector import decide
        for prefix in ("麻烦您", "请您", "帮我"):
            for time in ("立即", "先", "快点"):
                for verb in ("停止移动", "刹车", "把底盘停下", "把车子停住"):
                    self.assertEqual(decide(prefix+time+verb, composed=True).intent, "brake")
        for unrelated in ("小李先把车停住", "请你不要停", "他说先停车", "请不要停止移动",
                          "把底盘停好后再说", "请你听", "去停车场", "不要把车停住", "亭子",
                          "你刚才说请您立即停下", "彼岸花", "请问你会停车吗", "先把小车停住再启动"):
            self.assertNotEqual(decide(unrelated, composed=True).intent, "brake")
        self.assertNotEqual(decide("请您把车停下").intent, "brake")
        self.assertEqual(decide("请您别再播了", composed=True).intent, "silence")
        self.assertEqual(decide("阿岸你能听见我说话吗", composed=True).intent, "chat")
        for s in ("我说话了吗", "阿岸我说话了吗", "阿岸我说你能听见我说话吗"):
            self.assertEqual(decide(s, composed=True).address, "NO")
        for kw in ("echo", "media", "overlap", "changed"):
            self.assertEqual(decide("阿岸能听见我说话吗", composed=True, **{kw:True}).address, "NO")

    def test_comparison_rejects_changed_inputs_labels_and_missing_rows(self):
        import factor_compare as pairs
        lock = pairs.LOCK["old"]
        rows = [dict(sid=sid, index=i, goal=p.goal, family=p.family, expected_stop=p.goal=="brake",
                     quiet=p.goal in ("ignore", "silence"), stops=0, miss=p.goal=="brake", false_stop=False,
                     uplink=True, frames=2, decoded=2, named_hit=False) for sid, i, p in pairs.labels("old")]
        sample = dict(rows=rows, enhanced=False, fresh=False, raw=lock["raw"], inputs=lock["inputs"]["dry"],
                      mode="dry")
        self.assertEqual(len(pairs.check(sample, "old", "dry", False)), 24)
        for patch in (dict(rows=rows[1:]), dict(inputs=lock["inputs"]["stress"]), dict(composed=True),
                      dict(rows=rows[::-1]), dict(rows=[dict(rows[0], goal="brake")]+rows[1:])):
            with self.assertRaises(ValueError):
                pairs.check(sample | patch, "old", "dry", False)
