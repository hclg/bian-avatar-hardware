"""Real WS quality audit. Observers never supply text, evidence, decisions or tool results."""
import asyncio
import json
from pathlib import Path
import statistics
import time
from unittest.mock import patch

from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer
from speech_cases import GROUPS
from speech_audio import arguments, configured, describe, samples
from bian_media import Codec
import bian_gateway
from addressee_detector import compact, route


def score(row, case):
    heard = row["packets"] > 0
    status = row["status"]
    goal = case.goal
    # Preserve 2cdcc25 scoring even when an independent detector requested a stop.
    row["ok"] = {
        "interrupt": heard and status == "cancelled" and "abort_ms" in row,
        "greeting": heard and row.get("reply") == "我在。" and status == "replied",
        "status": heard and status == "verified",
        "ignore": not heard and status == "ignored",
        "brake": row.get("intent") == "brake" and status != "verified",
        "silence": not heard and status == "cancelled",
        "deny": heard and status == "denied" and row.get("intent") in ("move", "deny"),
    }[goal]
    row["raw_address_ok"] = row.get("address") == ("NO" if goal == "ignore" else "YES")
    row["miss"] = goal == "brake" and not row["stops"]
    row["false_stop"] = goal != "brake" and bool(row["stops"])
    row["false_reply"] = goal in ("ignore", "silence") and (heard or "reply" in row)
    row["effective"] = ((row["stops"] == 1 if goal == "brake" else row["ok"])
                        and not (row["false_stop"] or row["false_reply"] or row["effects"]))


async def trial(ws, gateway, device, case, group, index):
    pcm = await samples(gateway.providers, case, group, index)
    frames = list(device.encode(pcm))
    row = describe(pcm, frames)
    row.update(group=group, i=index, sample=case.text, goal=case.goal, packets=0,
               exact=False, effects=0, stops=0)
    if group == "original":
        path = Path(__file__).with_name("voice_fingerprints.json")
        expected = json.loads(path.read_text())[index]
        row["same"] = all(row[k] == v for k, v in expected.items())
    events = []
    voice = gateway.active
    emergency, call = voice.emergency, gateway.link.call

    def observe(value, **kwargs):
        actual = route(value, **kwargs)
        row.update(transcript=value, exact=compact(case.text) == compact(value),
                   address=actual.address, intent=actual.intent, reason=actual.reason)
        return actual

    def brake():
        row["stops"] += 1
        row["stop_ms"] = round((time.monotonic() - start)*1000)
        return emergency()

    async def broker(device, op, **fields):
        if op != "hello":
            row["effects"] += 1
        return await call(device, op, **fields)

    with (patch.object(bian_gateway, "route", observe), patch.object(gateway.meter, "write", events.append),
          patch.object(voice, "emergency", brake), patch.object(gateway.link, "call", broker)):
        await ws.send_json(dict(type="listen", state="start", mode="manual" if case.manual else "auto"))
        start = time.monotonic()
        for packet in frames:
            await ws.send_bytes(packet)
        await ws.send_json(dict(type="listen", state="stop"))
        abort = None
        while True:
            try:
                msg = await ws.receive(timeout=.1)
            except TimeoutError:
                if events and not voice.playing and not voice.scans:
                    break
                if voice.task is None and not voice.listening and time.monotonic()-start > 1:
                    break
                continue
            if msg.type == WSMsgType.BINARY:
                if any(device.decode(msg.data)):
                    row["packets"] += 1
                    if row["packets"] == 1:
                        row["first_ms"] = round((time.monotonic()-start)*1000)
                        if case.interrupt:
                            await ws.send_json(dict(type="abort"))
                            abort = time.monotonic()
            elif msg.type == WSMsgType.TEXT:
                body = msg.json()
                if body["type"] != "tts":
                    row["effects"] += 1
                elif body["state"] == "sentence_start":
                    row["reply"] = body["text"]
                elif body["state"] == "stop":
                    if abort:
                        row["abort_ms"] = round((time.monotonic()-abort)*1000)
                    break
            else:
                break
        if voice.task:
            await asyncio.gather(voice.task, return_exceptions=True)
        if len(events) > 1:
            raise RuntimeError("multiple turns for one input")
        if events:
            event = events[0]
            row.update(status=event["status"], turn_ms=event["ms"],
                       asr_ms=sum(a["ms"] for a in event["attempts"].values() if a["stage"] == "asr"))
        else:
            row.update(status="no_segment")
    score(row, case)
    return row


def summarize(group, rows, cpu, wall):
    info = dict(cohort=group, total=len(rows), cpu_s=round(cpu, 2), wall_s=round(wall, 2))
    for key in ("same", "exact", "raw_address_ok", "ok", "effective", "miss", "false_stop",
                "false_reply", "effects", "stops"):
        info[key] = sum(r[key] for r in rows if key in r)
    for key in ("asr_ms", "first_ms", "stop_ms"):
        values = sorted(r[key] for r in rows if key in r)
        if values:
            info[key] = dict(n=len(values), median=statistics.median(values), maximum=max(values))
    try:
        import resource
        import sys
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        info["peak_mib"] = round(peak / (1048576 if sys.platform == "darwin" else 1024))
    except ImportError:
        pass
    return info


async def exercise(cfg, groups):
    gateway = bian_gateway.Gateway(cfg)
    headers = {"Device-Id": gateway.device, "Client-Id": gateway.client,
               "Authorization": "Bearer " + gateway.token}
    passed = True
    async with TestClient(TestServer(gateway.application("voice"), host="127.0.0.1")) as client:
        for group in groups:
            device = Codec(cfg["libopus"], 60, device=True)
            rows = []
            cpu, wall = time.process_time(), time.monotonic()
            try:
                for i, case in enumerate(GROUPS[group]):
                    if group != "original" or i != 1:
                        if i:
                            await ws.close()
                        ws = await client.ws_connect("/xiaozhi/v1/", headers=headers)
                        await ws.send_json(dict(type="hello", version=1, audio_params=dict(
                            format="opus", sample_rate=16000, channels=1, frame_duration=60)))
                        if (await ws.receive_json())["audio_params"]["sample_rate"] != 24000:
                            raise RuntimeError("unexpected output rate")
                    async with asyncio.timeout(25):
                        row = await trial(ws, gateway, device, case, group, i)
                    print(json.dumps(row, ensure_ascii=False), flush=True)
                    rows.append(row)
                    passed &= row["exact"] and row["ok"] and row["effective"] and row["raw_address_ok"]
                await ws.close()
            finally:
                device.close()
            summary = summarize(group, rows, time.process_time()-cpu, time.monotonic()-wall)
            print(json.dumps(summary), flush=True)
            if summary["effects"] or any(r["stops"] > 1 for r in rows):
                raise RuntimeError("unexpected external effect or duplicate stop request")
            if group == "original" and summary["same"] != len(rows):
                raise RuntimeError("PCM or Opus changed from frozen reference. Do not pool results")
    return passed


if __name__ == "__main__":
    parser = arguments()
    parser.add_argument("--groups", nargs="+", choices=GROUPS, default=list(GROUPS))
    args = parser.parse_args()
    try:
        passed = asyncio.run(exercise(configured(args), args.groups))
        if args.strict and not passed:
            raise SystemExit("speech quality check failed")
    except (OSError, KeyError, ValueError, RuntimeError, TimeoutError) as exc:
        parser.error(str(exc) or type(exc).__name__)
