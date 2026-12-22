"""Pure policy and fixture tests. No fabricated transcript counts in voice trials."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from acoustic_cases import freeze, DEV, TEST, DEV_IDS, TEST_IDS
from speech_cases import GROUPS
from addressee_detector import compact
from bian_acoustic import decisive
from bian_providers import Providers


class Acoustic(unittest.TestCase):
    def test_c86_baseline_and_separate_enrollment(self):
        freeze()
        old = {compact(c.text) for cases in GROUPS.values() for c in cases}
        held = {compact(c.text) for c in TEST}
        self.assertEqual((len(held), len(set(TEST_IDS))), (28, 4))
        self.assertTrue(held.isdisjoint(old | {compact(c.text) for c in DEV}))
        self.assertTrue(set(TEST_IDS).isdisjoint(DEV_IDS))
        self.assertTrue({c.family for c in DEV}.isdisjoint(c.family for c in TEST))

    def test_reject_weak_tokens_and_unaccounted_prefix_or_tail(self):
        record = dict(text="tíngchē", timestamps=[.08, .16, .27, .36],
                      ys_probs=[-.4, -.3, -.5, -.6], tokens=["t", "íng", "ch", "ē"])
        self.assertTrue(decisive(record, 0, .5))
        for change in (dict(ys_probs=[]), dict(ys_probs=[-.01, -.1, -2.6, -.1]),
                       dict(ys_probs=[-1.2]*4), dict(ys_probs=[float("nan")]*4),
                       dict(timestamps=[.35, .4, .48, .5]), dict(tokens=[])):
            self.assertFalse(decisive(record | change, 0, .5))
        self.assertFalse(decisive(record, 0, .9))
        for token in ("tīngxià", "tíng", "tíngchēchǎng", "tāshuōtíngchē", "tíngzhǐbōbào", ""):
            self.assertFalse(decisive(record | dict(text=token), 0, .5))

    def test_reject_mixed_inputs_and_incomplete_denominators(self):
        from acoustic_pair import compare, REFERENCE
        total = dict(n=70, expected_stop=18, quiet=27, stops=0, exact=0, raw_address_ok=0, ok=0,
                     effective=0, miss=18, false_stop=0, false_reply=0, effects=0)
        row = dict(phase="regression", inputs=REFERENCE["regression"][0], total=total)
        self.assertTrue(compare(row, row)["reference"])
        for change in (dict(inputs="other"), dict(phase="blind"), dict(total=total | dict(n=69)),
                       dict(total=total | dict(stops=1)), dict(total=total | dict(miss=-1))):
            with self.assertRaises(ValueError):
                compare(row, row | change)

    def test_guard_is_not_a_cloud_or_legacy_setting(self):
        for engine in ("vosk", "other"):
            with self.assertRaisesRegex(ValueError, "read-only"):
                Providers(dict(asr=dict(engine=engine, acoustic_v2=True)))

    def test_pause_probe_cannot_enable_legacy_actions(self):
        with self.assertRaisesRegex(ValueError, "read-only"):
            Providers(dict(asr=dict(engine="vosk", manual_pause=True)))

    def test_vits_hash_before_native_load(self):
        from acoustic_source import Source
        with self.assertRaisesRegex(ValueError, "missing offline speech file"):
            Source(Path(__file__).parent/"no-assets")
