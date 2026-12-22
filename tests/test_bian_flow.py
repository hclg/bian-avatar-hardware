"""Stream lifecycle and frozen inputs. No acoustic score comes from these policy tests."""
import asyncio
import hashlib
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"server"))
import flow_cases
import bian_gateway
from bian_keyword import Window
from addressee_detector import compact


class Flow(unittest.IsolatedAsyncioTestCase):
    def test_disjoint(self):
        import acoustic_cases as a
        import speech_cases, uplink_cases, name_cases, short_cases, composition_cases
        import detection_cases, factor_cases
        previous = [*speech_cases.GROUPS.values(),a.DEV,a.TEST,uplink_cases.HELD]
        voices = {*a.DEV_IDS,*a.TEST_IDS,*uplink_cases.SPEAKERS}
        for bank in (name_cases,short_cases,composition_cases,detection_cases,factor_cases):
            voices.update(bank.VOICES)
            previous.extend(bank.DIALOGS)
        now = {compact(p.text) for group in flow_cases.FLOWS for p in group}
        self.assertFalse(set(flow_cases.VOICES) & voices)
        self.assertFalse(now & {compact(p.text) for group in previous for p in group})
        self.assertEqual(len(now),16)
        self.assertEqual(hashlib.sha256(Path(flow_cases.__file__).read_bytes().replace(b"\r\n",b"\n")).hexdigest(),
                         "66e7f1bcc46bb6bcf4ac383d9280388baa0b0fc94fc209df6d696a3c3f5b347a")

    async def test_floor_is_bounded_and_nonzero_onset_preserved(self):
        worker = Window(Mock())
        frames = []
        def observe(frame):
            frames.append(frame)
            return "unknown" if not frame else None
        with patch.object(worker.search,"push",side_effect=observe):
            for _ in range(56):
                worker.feed(b"\x02\x00"*960)
            onset = b"\x03\x00"+bytes(1918)
            worker.feed(onset)
            worker.feed(bytes(1920))
            worker.feed(b"")
            self.assertEqual(await worker.job,"unknown")
        self.assertEqual(frames,[b"\x02\x00"*3200,onset,bytes(1920),b""])
        self.assertIsNone(worker.lead)

    async def test_no_rearm_inside_quote_or_after_timeout(self):
        for content in (False, True):
            worker = Window(Mock())
            if content:
                worker.feed(b"\x03\x00"*960)
            for _ in range(101):
                worker.feed(bytes(1920))
            with self.assertRaises(asyncio.CancelledError):
                await worker.job
        worker = Window(Mock(),time.monotonic()-.1)
        self.assertEqual(await worker.job,"expired")

    async def test_retire_detached_monitor_preserves_existing_stop(self):
        voice = bian_gateway.Voice.__new__(bian_gateway.Voice)
        stop = asyncio.create_task(asyncio.sleep(0,result=True))
        voice.stops = {stop}
        worker = Window(Mock())
        voice.pending_keyword = worker.job
        voice.retire_keyword()
        self.assertIsNone(voice.pending_keyword)
        with self.assertRaises(asyncio.CancelledError):
            await worker.job
        self.assertTrue(await stop)
