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


class Endpoint(unittest.TestCase):
    def test_quiet_internal_syllable_and_weak_background(self):
        from array import array
        from bian_media import Segment
        def frame(level):
            return array("h", [level, -level]*480).tobytes()
        a, b = Segment(), Segment(fine=True)
        for part in [frame(650)]*2+[frame(290)]*7:
            old, new = a.push(part), b.push(part)
        self.assertTrue(old)
        self.assertFalse(new)
        self.assertTrue(any(b.push(frame(290)) for _ in range(20)))
        quiet = Segment(fine=True)
        for _ in range(30):
            self.assertFalse(quiet.push(frame(300)))
        self.assertFalse(quiet.flush())
        quiet.push(frame(600))
        for _ in range(7):
            self.assertFalse(quiet.push(frame(300)))
        self.assertEqual(quiet.voice_ms, 60)
        self.assertFalse(quiet.flush())

    def test_real_duration_not_sum_of_overlapping_evidence(self):
        from array import array
        from bian_media import Segment
        partial = array("h", [600, -600]*160+[0]*640).tobytes()
        a, b = Segment(), Segment(fine=True)
        for _ in range(6):
            a.push(partial)
            b.push(partial)
        self.assertFalse(a.flush())
        self.assertEqual(b.voice_ms, 120)
        self.assertEqual(len(b.flush()), 6*len(partial))
        b.push(array("h", [750, -750]*480).tobytes())
        self.assertFalse(b.flush())

    def test_secondary_cannot_invent_address_or_promote_control(self):
        from bian_status import secondary_read
        from bian_spot import OpenChinese
        self.assertFalse(OpenChinese.confident({"ys_probs":[-.1,-5.], "tokens":["a","b"],"text":"ab"}))
        for primary, alt in (("没关系", "彼岸你好"), ("彼岸多少", "阿岸音量多少"),
                             ("彼岸打开音乐", "彼岸你好"), ("旁人说话", "音量"),
                             ("你在", "前进"), ("小区", "你好")):
            self.assertFalse(secondary_read(primary, alt, explicit=True, follow=False))
        self.assertFalse(secondary_read("现在音", "现在音量", explicit=False, follow=False))
        self.assertEqual(secondary_read("现在音", "现在音量", explicit=True, follow=False), "volume")

    def test_disallow_other_engine_and_unverified_model(self):
        from bian_providers import Providers
        from bian_spot import OpenChinese
        with self.assertRaisesRegex(ValueError, "read-only"):
            Providers(dict(asr=dict(engine="vosk", open_zh=".")))
        with self.assertRaisesRegex(ValueError, "missing offline"):
            OpenChinese(Path(__file__).parent/"missing")

    def test_stock_is_optional_atomic_and_role_specific(self):
        import hashlib
        import tempfile
        from unittest.mock import patch
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
        from bian_kit import stage_open_zh
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            dest = base/"out"
            path = base/"assets/openzh-part"
            path.parent.mkdir()
            path.write_bytes(b"approved")
            h = hashlib.sha256(path.read_bytes()).hexdigest()
            record = dict(role="gateway",target="linux",assets={"openzh-part":{"sha256":h}})
            with patch("bian_spot.OPEN_ZH", {"part":h}):
                for bad in (dict(role="hub"), dict(target="windows"), dict(assets={})):
                    with self.assertRaises(ValueError):
                        stage_open_zh(base, dest, record|bad)
                    self.assertFalse(dest.exists())
                path.write_bytes(b"wrong")
                with self.assertRaises(ValueError):
                    stage_open_zh(base, dest, record)
                self.assertFalse(dest.exists())
                path.write_bytes(b"approved")
                stage_open_zh(base, dest, record)
                self.assertEqual((dest/"part").read_bytes(), b"approved")

    def test_open_tokens_must_explain_voiced_gaps_not_padding(self):
        from array import array
        from bian_spot import OpenChinese
        def check(times, levels):
            raw = b"".join(array("h", [level, -level]*80).tobytes() for level in levels)
            return OpenChinese.covers(dict(tokens=["boundary", "x", "y"], timestamps=times), raw)
        times = [0., .8, 1.]
        self.assertFalse(check(times, [750]*110))
        self.assertTrue(check(times, [0]*70+[750]*40))
        self.assertFalse(check(times, [0]*70+[750]*90))
        self.assertFalse(check(times, [0]*120))
        for ticks in ([], [0., .1], [.3, .2, .4], [0., float("nan"), .6], [0., .3, 2.]):
            self.assertFalse(check(ticks, [700]*60))

    def test_both_short_cohorts_require_every_row_and_speaker(self):
        from acoustic_pair import REFERENCE, dimensions
        from collections import Counter
        for cohort in ("short", "stress"):
            dialogs = [p for dialog in s.DIALOGS for p in dialog]
            if cohort == "stress":
                dialogs = [dialogs[i-1] for i in s.DERIVED]
            expected, shape = dimensions(cohort)
            batch = dialogs*len(s.VOICES)
            self.assertEqual(shape["groups"], {str(k): len(dialogs) for k in s.VOICES})
            self.assertEqual(shape["families"], Counter(p.family for p in batch))
            self.assertEqual(shape["intents"], Counter(p.goal for p in batch))
            self.assertEqual(expected, sum(p.goal in {"status", "greeting", "deny"} for p in batch))
            self.assertEqual(REFERENCE[cohort][1:], (len(batch), sum(p.goal == "brake" for p in batch),
                                                     sum(p.goal in {"ignore", "silence"} for p in batch)))
