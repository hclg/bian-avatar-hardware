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

    def test_complete_stop_or_no_ctc_evidence(self):
        from bian_spot import ChineseCTC
        for text in ("停", "附近停车场", "急停按钮", "电视说刹车", "快艇", "停止朗读",
                     "请别播报", "小彼岸你好", "前进", "她说停车", ""):
            self.assertIsNone(ChineseCTC.cue(text))
        for text in ("停车", "别动", "彼岸请停车"):
            self.assertEqual(ChineseCTC.cue(text), "stop")

    def test_optional_ctc_assets_and_wrong_engine(self):
        from bian_spot import ChineseCTC, CTC_FILES
        from bian_providers import Providers
        for key in CTC_FILES:
            with self.assertRaisesRegex(ValueError, "read-only"):
                Providers(dict(asr={"engine": "vosk", key: "/missing"}))
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                with self.assertRaisesRegex(ValueError, "missing offline"):
                    ChineseCTC(key, root)
                (root/"model.int8.onnx").write_bytes(b"corrupt")
                with self.assertRaisesRegex(ValueError, "digest mismatch"):
                    ChineseCTC(key, root)

    def test_what_exact_status_text_means(self):
        from bian_gateway import status_question
        from addressee_detector import route
        for query in ("小彼岸机器人状态", "嘿彼岸硬件状态", "彼岸，请问系统状态如何？"):
            self.assertTrue(status_question(query))
            self.assertEqual(route(query).address, "YES")
            self.assertEqual(route(query).intent, "chat")
        for query in ("别人说系统状态", "彼岸花状态", "系统状态并前进", "比安硬件状态", "查个状态"):
            self.assertFalse(status_question(query))
        for query in ("请问系统状态如何", "机器人状态", "阿案你好"):
            self.assertEqual(route(query).address, "NO")

    def test_held_report_requires_all_speakers_and_intents(self):
        from acoustic_pair import REFERENCE, compare
        def counts(samples):
            return dict(n=len(samples), exact=0, raw_address_ok=0, ok=0, effective=0,
                        miss=sum(x.goal == "brake" for x in samples), false_stop=0,
                        false_reply=0, effects=0, stops=0, uplink=0, segment=0, decoded=0,
                        expected_stop=sum(x.goal == "brake" for x in samples),
                        quiet=sum(x.goal in ("ignore", "silence") for x in samples),
                        reply_expected=sum(x.goal in ("deny", "greeting", "status") for x in samples),
                        missing_reply=sum(x.goal in ("deny", "greeting", "status") for x in samples),
                        wrong_reply=0)

        all_cases = HELD*len(SPEAKERS)
        row = dict(phase="held", inputs=REFERENCE["held"][0], total=counts(all_cases),
                   groups={str(s): counts(HELD) for s in SPEAKERS},
                   intents={g: counts([x for x in all_cases if x.goal == g])
                            for g in {x.goal for x in HELD}})
        self.assertTrue(compare(row, row)["reference"])
        for change in (dict(groups={}), dict(intents={}), dict(total=row["total"] | {"uplink": 84})):
            with self.assertRaises(ValueError):
                compare(row, row | change)
