"""Guarded speech on one WS with a real Hub, RAM-only C++ peer and no desktop actions."""
import asyncio
import json
import os
import sys
import time
import unittest
from unittest.mock import patch

from speech_audio import arguments, configured, samples
from speech_cases import Case
import bian_gateway
from bian_gateway import Gateway
from addressee_detector import route
from bian_media import Codec
import test_bian_manual as manual


class Dialogue(manual.Manual):
    async def asyncSetUp(self):
        env = patch.dict(os.environ, manual.rt.ENV)
        env.start()
        self.addCleanup(env.stop)
        self.timeline = {}
        self.origin = time.monotonic()
        def observe(text, **kwargs):
            decision = route(text, **kwargs)
            self.timeline["route_ms"] = round((time.monotonic()-self.origin)*1000)
            return decision
        self.enterContext(patch.object(bian_gateway, "route", observe))
        self.g = Gateway(dict(config, bridge=True))
        self.server = await self.client(self.g.application())
        self.launches = []

    async def exercise(self):
        from status_peer import Device
        self.readings = Device()
        ws = await self.setup_car()
        codec = Codec(config["libopus"], 60, device=True)
        self.addCleanup(codec.close)
        clips = {}
        for word in ("彼岸，你好", "机器人状态", "停止播报", "你好", "急停", "前进"):
            clips[word] = await samples(self.g.providers, Case(word, "", 175), "dialogue", 0)

        def first_packet(_packet):
            self.timeline.setdefault("first_packet_ms", round((time.monotonic()-self.origin)*1000))
        self.on_packet = first_packet

        async def send(word, mode="auto"):
            self.origin = time.monotonic()
            self.timeline = dict(wait_jitter_ms=0)
            if mode:
                await ws.send_json(dict(type="listen", state="start", mode=mode))
            for packet in codec.encode(clips[word]):
                await ws.send_bytes(packet)
            await ws.send_json(dict(type="listen", state="stop"))

        async def until(condition, seconds=2):
            last = time.monotonic()
            try:
                async with asyncio.timeout(seconds):
                    while not condition():
                        await asyncio.sleep(.005)
                        now = time.monotonic()
                        self.timeline["wait_jitter_ms"] = max(
                            self.timeline["wait_jitter_ms"], round((now-last)*1000)-5)
                        last = now
            except TimeoutError:
                self.timeline["timeout"] = True
                raise
            finally:
                elapsed = round((time.monotonic()-self.origin)*1000)
                peer = self.g.active
                print(json.dumps(dict(self.timeline, elapsed_ms=elapsed, deadline_s=seconds,
                                      playing=peer.playing if peer else None,
                                      pending_scans=len(peer.scans) if peer else None)), flush=True)

        # Paused greeting, then an unaddressed read-only follow-up, both over real Opus.
        await send("彼岸，你好")
        await until(lambda: self.tts and self.tts[-1]["state"] == "stop")
        self.assertEqual(self.tts[-2]["text"], "我在。")
        before = self.packets
        await send("机器人状态")
        await until(lambda: self.packets > before)
        self.assertTrue(self.readings.correct("机器人状态", self.tts[-1]["text"]))
        self.assertEqual(self.readings.queries, 1)
        self.assertEqual(self.g.active.read_until, 0)
        # No listen-start or protocol abort. Acoustic silence interrupts speech only.
        prior = len(self.ops)
        await send("停止播报", None)
        await until(lambda: self.tts[-1]["state"] == "stop")
        self.assertNotIn("stop", self.ops[prior:])
        before = self.packets
        await send("你好", "manual")
        await until(lambda: self.packets > before and self.tts[-1]["state"] == "stop")
        self.assertEqual(self.tts[-2]["text"], "我在。")
        # Exercise both unsolicited audio while speaking and immediate abort after listen:stop.
        for playback in (True, False):
            if playback:
                before = self.packets
                await send("机器人状态", "manual")
                await until(lambda: self.packets > before)
            ticket = await self.prepare()
            prior = len(self.ops)
            voice = self.g.active
            requests,revocations = voice.brake_requests,voice.abort_revocations
            start = time.monotonic()
            await send("急停", None if playback else "auto")
            if not playback:
                await ws.send_json(dict(type="abort"))
            await until(lambda: "stop" in self.ops[prior:] and not self.g.active.stops
                        and not self.g.active.scans and not self.g.active.playing)
            self.assertEqual(self.ops[prior:], ["stop"])
            self.assertEqual(self.g.active.control.events[-1]["phase"], "confirmed")
            recognized = voice.brake_requests - requests
            revoked = voice.abort_revocations - revocations
            self.assertEqual(recognized + revoked, 1)
            if playback:
                self.assertEqual(recognized, 1)
            print(json.dumps(dict(sim_ack_ms=round((time.monotonic()-start)*1000),
                                  playback=playback,voice_requests=recognized,abort_revocations=revoked)))
            self.assertFalse(await self.pulse(ticket))
        # A follow-up must not authorize motion, even with a separate pending manual ticket.
        await self.prepare()
        previous = self.g.active.task
        await send("前进", "manual")
        await until(lambda: self.g.active.task is not previous and self.g.active.task.done(), 8)
        self.assertNotIn("arm", self.ops)
        self.assertNotIn("pulse", self.ops)
        self.assertEqual((self.count, self.launches), (0, []))


if __name__ == "__main__":
    from acoustic_eval import settings, ctc_options
    parser = arguments()
    ctc_options(parser)
    args = parser.parse_args()
    if not (args.para and args.wake and args.guard):
        parser.error("need --para --wake --guard")
    try:
        if (args.ctc_offline or args.ctc_stream or args.named_queries or args.named_brake
                or args.open_zh or args.fine_frames):
            args.mode = "candidate"
            config = settings(args)
        else:
            config = configured(args)
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))
    unittest.main(argv=[sys.argv[0]], defaultTest="Dialogue.exercise")
