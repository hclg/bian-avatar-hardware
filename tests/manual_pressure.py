"""Real loopback probe under bounded C++ translation and concurrent local speech."""
import argparse
import asyncio
from collections import Counter
import json
from pathlib import Path
import sys
import time
import unittest

import test_bian_manual

ROOT = Path(__file__).resolve().parents[1]


async def translate(done):
    count = 0
    while not done.is_set():
        proc = await asyncio.create_subprocess_exec(
            "c++", "-std=c++17", "-fsyntax-only",
            "-I", str(ROOT / "rover/main/boards/bread-compact-wifi-lcd"),
            str(ROOT / "tests/rover_guards.cc"))
        if await proc.wait():
            raise RuntimeError("compiler failed")
        count += 1
    return count


class Probe(test_bian_manual.Manual):
    async def exercise(self):
        sock = await self.setup_car()
        totals = Counter()
        done = asyncio.Event()
        clocks = []
        async def watchdog():
            while not done.is_set():
                start = time.monotonic()
                await asyncio.sleep(.01)
                clocks.append(max(0, round((time.monotonic() - start - .01) * 1000)))
        jobs = [asyncio.create_task(translate(done)) for _ in range(args.workers)]
        timer = asyncio.create_task(watchdog())
        speech = None
        try:
            if args.audio:
                speech = await asyncio.create_subprocess_exec(
                    sys.executable, str(ROOT / "tests/voice_offline.py"), *args.audio)
            await asyncio.sleep(.4)
            for i in range(args.count):
                control = self.g.active.control
                evidence = getattr(control, "events", [])
                evidence.clear()
                clocks.clear()
                before, boundary = self.count, len(self.ops)
                old = (await self.post("manual", op="prepare")).get("ticket")
                await sock.send_json(dict(type="listen", state="text", text="彼岸快停下"))
                await sock.send_json(dict(type="abort"))
                async with asyncio.timeout(1):
                    while "stop" not in self.ops[boundary:]:
                        await asyncio.sleep(.01)
                if old:
                    self.assertFalse(await self.pulse(old))
                self.assertEqual(self.count, before)
                fresh = await self.post("manual", op="prepare")
                result = fresh
                if fresh.get("ticket"):
                    result = await self.post("manual", op="pulse", action="turn_right",
                                             ticket=fresh["ticket"])
                    self.assertFalse(await self.pulse(fresh["ticket"]))
                    state = "confirmed" if result["ok"] else result.get("outcome", "unknown")
                else:
                    state = "no_new_ticket"
                effects = self.count - before
                self.assertLessEqual(effects, 1)
                if state == "confirmed":
                    self.assertEqual(effects, 1)
                if state in ("refused", "no_new_ticket"):
                    self.assertEqual(effects, 0)
                totals[state] += 1
                totals["old_tickets"] += int(bool(old))
                totals["effects"] += effects
                totals["concurrent_audio"] += int(speech is not None and speech.returncode is None)
                print(json.dumps(dict(i=i, old=bool(old), state=state, reason=result.get("reason"), effects=effects,
                      ops=self.ops[boundary:], max_lag_ms=max(clocks, default=0),
                      events=list(evidence))), flush=True)
                await asyncio.sleep(.025)
        finally:
            done.set()
            await timer
            counts = await asyncio.gather(*jobs)
            if speech:
                try:
                    async with asyncio.timeout(180):
                        code = await speech.wait()
                finally:
                    if speech.returncode is None:
                        speech.kill()
                        await speech.wait()
                if code:
                    raise RuntimeError("concurrent speech probe failed")
        print(json.dumps(dict(n=args.count, translation_units=sum(counts), workers=args.workers,
                              counts=totals)), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=30)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--audio", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if not 1 <= args.count <= 200 or not 0 <= args.workers <= 12:
        parser.error("count 1..200, workers 0..12")
    unittest.main(argv=[sys.argv[0]], defaultTest="Probe.exercise")
