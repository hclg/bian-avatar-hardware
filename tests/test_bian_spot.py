"""Asset and policy boundaries without requiring the optional speech wheels."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from bian_spot import Guard, Paraformer, checked, KWS
from bian_providers import Providers
from addressee_detector import decide
from speech_cases import frozen, GROUPS


class SpeechPolicy(unittest.TestCase):
    def test_reference_cohorts(self):
        frozen()
        self.assertEqual([len(g) for g in GROUPS.values()], [10, 16, 20, 24])
        self.assertTrue(set(x.text for x in GROUPS["holdout"]).isdisjoint(
            x.text for g in ["original", "dev"] for x in GROUPS[g]))

    def test_digest_before_native_loading(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "missing offline speech file"):
                Paraformer(dict(model=directory))
            (Path(directory)/"model_int8.onnx").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                Paraformer(dict(model=directory))
            with self.assertRaisesRegex(ValueError, "missing offline speech file"):
                checked(directory, KWS)
            with self.assertRaisesRegex(ValueError, "variant"):
                Guard(dict(engine="espeak-ng", binary=sys.executable, data=directory))

    def test_no_implicit_fallback(self):
        for extra in (dict(url="https://example.invalid"), dict(cloud=True), dict(library="other")):
            with self.assertRaisesRegex(ValueError, "unexpected"):
                Paraformer(dict(model="/missing", **extra))
        with self.assertRaisesRegex(ValueError, "read-only"):
            Providers(dict(asr=dict(engine="vosk", stop_guard=True)))
        with self.assertRaisesRegex(ValueError, "local TTS"):
            Providers(dict(asr=dict(engine="paraformer-small")))

    def test_bystander_quotes_and_soundalikes(self):
        for text in ("电视说急停", "有人说停车", "他说别动", "彼岸花开了", "比安你好", "几天", "吉林", "几瓶"):
            self.assertEqual(decide(text, moving=True).address, "NO", text)
        for text in ("停车", "马上刹车", "快停下"):
            verdict = decide(text, moving=True, changed=True, overlap=True)
            self.assertEqual((verdict.intent, verdict.allowed), ("brake", True))
        for text in ("停止播报", "别念了"):
            self.assertEqual(decide(text, moving=True).intent, "silence")
        for text in ("彼岸禁止移动", "彼岸不要向前走", "彼岸别再左转"):
            self.assertEqual(decide(text, grants={"move"}).intent, "deny")
        self.assertFalse(decide("前进", wake=True, grants={"move"}).allowed)
