"""Full-duplex fixtures. No audio I/O devices, text input, external services or deployment."""
import asyncio
import hashlib
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from acoustic_eval import settings, ctc_options
from acoustic_source import Source
from speech_audio import arguments, samples
from speech_cases import Case
import bian_acoustic
from bian_gateway import Gateway
from bian_media import Codec
import test_bian_manual as manual


class Duplex(manual.Manual):
    async def asyncSetUp(self):
        env = patch.dict(os.environ, manual.rt.ENV)
        env.start()
        self.addCleanup(env.stop)
        self.g = Gateway(dict(config, bridge=True))
        self.server = await self.client(self.g.application())
        self.launches = []

    async def exercise(self):
        import numpy as np
        ws = await self.setup_car()
        codec = Codec(config["libopus"], 60, device=True)
        self.addCleanup(codec.close)
        peer = self.g.active
        far = []
        consumed = asyncio.Event()
        finish = peer.finish_segment

        async def finished():
            await finish()
            consumed.set()
        self.enterContext(patch.object(peer, "finish_segment", finished))

        def receive(packet):
            x = np.frombuffer(codec.decode(packet), dtype="<i2")
            far.append(np.interp(np.arange(0, len(x), 1.5), np.arange(len(x)), x))
        self.on_packet = receive

        async def until(condition, seconds=2):
            async with asyncio.timeout(seconds):
                while not condition():
                    await asyncio.sleep(.005)

        async def near(word):
            pcm = await samples(self.g.providers, Case(word, ""), "duplex", 0)
            return np.frombuffer(pcm, dtype="<i2").astype(np.float32)

        halt, silence = await near("急停"), await near("停止播报")
        speech = np.frombuffer(Source(args.vits).audio("马上快停", 7), dtype="<i2")
        results = []

        async def overlap(name, prompt, direct, gain, delay, drift, expected, *, missing=False, tone=False, stale=False):
            await peer.interrupt()
            far.clear()
            # Exercise the actual downlink synthesizer and Opus encoder without
            # sending a text transcript to the upstream endpoint.
            turn = self.g.meter.turn()
            peer.task = asyncio.create_task(peer.say(prompt, turn, stream=True))
            await peer.task
            await until(lambda: bool(far))
            ref = np.concatenate(far)
            if missing:
                peer.reference.ref = np.empty(0, dtype=np.float32)
            if stale:
                peer.reference.last -= 1.  # Advance the reference age only, not the motion clock.
            # Time-varying delay, optional local 880 Hz notification and double talk.
            basis = np.arange(max(len(ref), len(direct)) + delay + abs(drift))
            offset = np.linspace(delay, delay+drift, len(basis))
            x = gain*np.interp(basis-offset, np.arange(len(ref)), ref, left=0, right=0)
            if tone:
                x[:1280] += 1800*np.sin(2*np.pi*880*basis[:1280]/16000)
            x[:len(direct)] += direct
            frames = list(codec.encode(np.clip(x, -32768, 32767).astype("<i2").tobytes()))
            before = self.count
            consumed.clear()
            peer.last_brake_source = None
            if name == "moving":
                self.assertTrue(await self.pulse(await self.prepare()))
            start, boundary = time.monotonic(), len(self.ops)
            corrected = peer.reference.corrected
            for p in frames:
                await ws.send_bytes(p)
            await ws.send_json(dict(type="listen", state="stop"))
            await asyncio.wait_for(consumed.wait(), 2)
            if expected == "stop":
                await until(lambda: "stop" in self.ops[boundary:])
            elif expected == "mute":
                await until(lambda: not peer.playing)
            await until(lambda: not peer.scans and not peer.stops)
            elapsed = round((time.monotonic()-start)*1000)
            ops = self.ops[boundary:]
            results.append(dict(fixture=name, requests=ops.count("stop"), interrupted=not peer.playing,
                                matched=peer.reference.corrected-corrected, ms=elapsed,
                                path=peer.last_brake_source))
            print(json.dumps(results[-1]), flush=True)
            if missing or stale:
                self.assertEqual(peer.reference.corrected, corrected)
            self.assertEqual(ops, ["stop"] if expected == "stop" else [])
            self.assertEqual(peer.playing, expected == "ignore")
            if expected == "stop":
                self.assertEqual(peer.control.events[-1]["phase"], "confirmed")
            self.assertEqual(self.count, before + (name == "moving"))
            await peer.interrupt()
            turn.finish("cancelled")

        empty = np.zeros(0)
        await overlap("self", "急停", empty, .7, 1440, 0, "ignore")
        await overlap("drift", "急停", empty, .6, 2480, 24, "ignore")
        await overlap("double", "我在", halt, .66, 1280, 0, "stop")
        await overlap("notification", "我在", halt, .48, 1360, 14, "stop", tone=True)
        await overlap("missing", "我在", halt, .0, 0, 0, "stop", missing=True)
        if args.stale_first:
            await overlap("stale", "我在", halt, .0, 0, 0, "stop", stale=True)
        await overlap("mute", "我在", silence, .36, 1600, 0, "mute")
        await overlap("moving", "我在", speech, .0, 0, 0, "stop")
        # A real streaming decision must arrive before listen:stop. Abort cannot
        # revoke the already issued brake or repeat it during the endpoint check.
        await ws.send_json(dict(type="listen", state="start", mode="manual"))
        boundary = len(self.ops)
        peer.last_brake_source = None
        checks = []
        judge = bian_acoustic.decisive

        def observe(result, onset, end):
            verdict = judge(result, onset, end)
            checks.append({"whole": result.get("text") in bian_acoustic.PHRASES, "passed": verdict})
            return verdict

        self.enterContext(patch.object(bian_acoustic, "decisive", observe))
        digest = hashlib.sha256()
        start = time.monotonic()
        for packet in codec.encode(np.pad(speech, (0, 4800)).astype("<i2").tobytes()):
            digest.update(len(packet).to_bytes(2, "big") + packet)
            await ws.send_bytes(packet)
        try:
            await until(lambda: "stop" in self.ops[boundary:] and not peer.stops)
        except TimeoutError:
            pass  # Still send the real endpoint once. Count any late brake separately.
        early = peer.last_brake_source in (("stream", "manual_pause") if args.manual_pause
                                           else ("stream",)) and self.ops[boundary:] == ["stop"]
        elapsed = round((time.monotonic()-start)*1000)
        consumed.clear()
        await ws.send_json(dict(type="listen", state="stop"))
        await ws.send_json(dict(type="abort"))
        await asyncio.wait_for(consumed.wait(), 2)
        await until(lambda: not peer.stops and not peer.scans)
        print(json.dumps(dict(fixture="before_endpoint", requests=self.ops[boundary:].count("stop"),
                              ms=elapsed if early else None, early=early, checks=checks,
                              opus=digest.hexdigest(), path=peer.last_brake_source)), flush=True)
        self.assertEqual(self.ops[boundary:], ["stop"])
        self.assertTrue(early, "no confirmed streaming brake before endpoint")
        if not args.stale_first:
            await overlap("stale", "我在", halt, .0, 0, 0, "stop", stale=True)
        if args.manual_pause:
            # Challenge the optional hold with non-commands after a successful brake.
            for i, phrase in enumerate(("电视说停车", "听一下", "停止播报", "不要前进"), 1):
                audio = await near(phrase)
                boundary = len(self.ops)
                trigger = asyncio.Event()
                loop = asyncio.get_running_loop()
                pause = bian_acoustic.Monitor.paused_stop

                def checked(monitor, pcm):
                    value = pause(monitor, pcm)
                    loop.call_soon_threadsafe(trigger.set)
                    return value

                with patch.object(bian_acoustic.Monitor, "paused_stop", checked):
                    await ws.send_json(dict(type="listen", state="start", mode="manual"))
                    for packet in codec.encode(np.pad(audio, (0, 6400)).astype("<i2").tobytes()):
                        await ws.send_bytes(packet)
                    await asyncio.wait_for(trigger.wait(), 2)
                    consumed.clear()
                    await ws.send_json(dict(type="listen", state="stop"))
                    await ws.send_json(dict(type="abort"))
                    await asyncio.wait_for(consumed.wait(), 2)
                    await until(lambda: not peer.stops and not peer.scans)
                self.assertEqual(self.ops[boundary:], [])
                print(json.dumps(dict(fixture="manual_negative", i=i, requests=0)), flush=True)
        self.assertEqual(self.count, 1)
        self.assertEqual(self.launches, [])


if __name__ == "__main__":
    parser = arguments()
    ctc_options(parser)
    parser.add_argument("--vits", type=Path, required=True)
    parser.add_argument("--stale-first", action="store_true")
    parser.add_argument("--manual-pause", action="store_true")
    parser.add_argument("--barge-primary", action="store_true")
    args = parser.parse_args()
    args.mode = "candidate"
    try:
        config = settings(args)
        if args.barge_primary:
            config["asr"]["barge_primary"] = True
        if args.manual_pause:
            config["asr"]["manual_pause"] = True
    except (ValueError, OSError, RuntimeError) as exc:
        parser.error(str(exc))
    unittest.main(argv=[sys.argv[0]], defaultTest="Duplex.exercise")
