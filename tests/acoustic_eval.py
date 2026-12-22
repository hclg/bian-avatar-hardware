"""Anonymous local quality report over fixed synthetic inputs. No recording or upload."""
import asyncio
from collections import Counter
import hashlib
import json
import math
import threading
from contextlib import contextmanager
from pathlib import Path
import sys
import time
from unittest.mock import patch

from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer
from acoustic_cases import DEV, DEV_IDS, TEST, TEST_IDS, freeze
from acoustic_source import Source
from acoustic_pair import freeze_labels
from speech_audio import arguments, configured, describe
from speech_cases import GROUPS
from voice_trials import trial, score
import bian_gateway
import status_peer
from addressee_detector import compact, route
from bian_media import Codec


def settings(args):
    freeze()
    freeze_labels()
    if args.mode != "vosk" and not args.para:
        raise ValueError("need --para")
    if args.mode == "vosk" and args.para:
        raise ValueError("omit --para for Vosk")
    if args.mode in {"legacy", "candidate"} and not args.wake:
        raise ValueError("need --wake")
    if args.mode in {"vosk", "general"} and args.wake:
        raise ValueError("unexpected --wake")
    # Check assets before synthesis. The Gateway below creates its own enrolled guard once.
    args.guard = False
    cfg = configured(args)
    if args.mode in {"legacy", "candidate"}:
        cfg["asr"]["stop_guard"] = True
    if args.mode == "candidate":
        cfg["asr"]["acoustic_v2"] = True
    if getattr(args, "named_brake", False):
        if args.mode != "candidate":
            raise ValueError("named brake requires candidate mode")
        cfg["asr"]["named_brake"] = True
    if getattr(args, "named_queries", False):
        if args.mode != "candidate":
            raise ValueError("named queries require candidate mode")
        cfg["asr"]["named_queries"] = True
    if getattr(args, "fine_frames", False):
        if args.mode != "candidate":
            raise ValueError("fine frames require candidate mode")
        cfg["asr"]["fine_frames"] = True
    for key in ("composed_cues", "weak_stop", "timed_stops"):
        if getattr(args, key, False):
            if args.mode != "candidate":
                raise ValueError("read-only settings require candidate mode")
            cfg["asr"][key] = True
    for key in ("ctc_offline", "ctc_stream", "open_zh"):
        path = getattr(args, key, None)
        if path:
            if args.mode != "candidate":
                raise ValueError("CTC requires candidate mode")
            cfg["asr"][key] = str(path)
    return cfg


def ctc_options(parser):
    parser.add_argument("--ctc-offline", type=Path)
    parser.add_argument("--ctc-stream", type=Path)
    parser.add_argument("--named-queries", action="store_true")
    parser.add_argument("--named-brake", action="store_true")
    parser.add_argument("--fine-frames", action="store_true")
    parser.add_argument("--timed-stops", action="store_true")
    parser.add_argument("--composed-cues", action="store_true")
    parser.add_argument("--weak-stop", action="store_true")
    parser.add_argument("--open-zh", type=Path)


async def connect(client, gateway, manual=None, telemetry=None):
    headers = {"Device-Id": gateway.device, "Client-Id": gateway.client,
               "Authorization": "Bearer " + gateway.token}
    ws = await client.ws_connect("/xiaozhi/v1/", headers=headers)
    await ws.send_json(dict(type="hello", version=1, manual=manual, features=dict(mcp=telemetry is not None), audio_params=dict(
        format="opus", sample_rate=16000, channels=1, frame_duration=60)))
    if (await ws.receive_json())["audio_params"]["sample_rate"] != 24000:
        raise RuntimeError("unexpected output rate")
    return ws if telemetry is None else status_peer.Endpoint(ws, telemetry)


async def observe(ws, gateway, device, phrase, frames):
    # Observe actual decisions and messages. Never return a substituted transcript.
    row = dict(packets=0, stops=0, effects=0, exact=False)
    events = []
    peer = gateway.active
    previous_segments = peer.segments
    emergency, call = peer.emergency, gateway.link.call

    unpack = peer.codec.decode
    row["decoded"] = 0

    def decode(packet):
        pcm = unpack(packet)
        row["decoded"] += 1
        return pcm

    def decision(value, **evidence):
        result = route(value, **evidence)
        row.update(exact=compact(phrase.text) == compact(value),
                   address=result.address, intent=result.intent)
        return result

    def brake():
        row["stops"] += 1
        row["stop_ms"] = round((time.monotonic()-start)*1000)
        return emergency()

    async def broker(device, op, **fields):
        if op != "hello":
            row["effects"] += 1
        return await call(device, op, **fields)

    with (patch.object(peer.codec, "decode", decode),
          patch.object(bian_gateway, "route", decision),
          patch.object(gateway.meter, "write", events.append),
          patch.object(peer, "emergency", brake), patch.object(gateway.link, "call", broker)):
        await ws.send_json(dict(type="listen", state="start", mode="manual" if phrase.manual else "auto"))
        start = time.monotonic()
        for packet in frames:
            await ws.send_bytes(packet)
        await ws.send_json(dict(type="listen", state="stop"))
        while True:
            try:
                msg = await ws.receive(timeout=.08)
            except TimeoutError:
                if events and not peer.playing and not peer.scans:
                    break
                if (peer.task is None or peer.task.done()) and not peer.listening and time.monotonic()-start > 1:
                    break
                continue
            if msg.type == WSMsgType.BINARY:
                if any(device.decode(msg.data)):
                    row["packets"] += 1
                    row.setdefault("first_ms", round((time.monotonic()-start)*1000))
            elif msg.type == WSMsgType.TEXT:
                obj = msg.json()
                if obj["type"] != "tts":
                    row["effects"] += 1
                elif obj["state"] == "sentence_start":
                    row["reply"] = obj["text"]
                elif obj["state"] == "stop":
                    break
            else:
                raise RuntimeError("loopback closed")
        if peer.task:
            await asyncio.gather(peer.task, return_exceptions=True)
        if peer.scans:
            await asyncio.gather(*peer.scans)
        # One synthetic prompt must produce at most one turn. A cancelled task
        # can precede journal creation, so also inspect the real segment count.
        row["split_turn"] = peer.segments-previous_segments > 1 or len(events) > 1
        row.update(status=events[-1]["status"] if events else "no_segment")
        if events:
            row["complete_ms"] = events[-1]["ms"]
            row["asr_ms"] = sum(a["ms"] for a in events[0]["attempts"].values() if a["stage"] == "asr")
    row["uplink"] = row["decoded"] == len(frames) > 0
    score(row, phrase)
    return row


def distribution(values):
    x = sorted(values)
    if not x:
        return dict(n=0)
    return dict(n=len(x), p50=x[math.ceil(len(x)*.5)-1], p95=x[math.ceil(len(x)*.95)-1], max=x[-1])


def report(rows):
    out = dict(n=len(rows))
    for key in ("exact", "raw_address_ok", "ok", "effective", "miss", "false_stop",
                "false_reply", "effects", "stops", "expected_stop", "quiet"):
        out[key] = sum(int(r[key]) for r in rows)
    for key in ("historical", "readings", "wrong_read", "queries", "unavailable", "segment", "split_turn", "reply_expected", "missing_reply", "wrong_reply", "uplink", "decoded"):
        if rows and all(key in r for r in rows):
            out[key] = sum(int(r[key]) for r in rows)
    for key in ("asr_ms", "first_ms", "stop_ms", "complete_ms"):
        out[key] = distribution(r[key] for r in rows if key in r)
    out["paths"] = dict(Counter(r["path"] for r in rows if r["stops"]))
    return out


@contextmanager
def pressure(enabled):
    # One deterministic local CPU competitor. Thread CPU is reported separately.
    stats = {}
    if not enabled:
        yield stats
        return
    ready, quit_now = threading.Event(), threading.Event()
    def load():
        block = bytes(1 << 20)
        start = time.thread_time()
        ready.set()
        while not quit_now.is_set():
            hashlib.sha256(block).digest()
        stats["load_cpu_s"] = round(time.thread_time()-start, 2)
    job = threading.Thread(target=load)
    job.start()
    try:
        ready.wait()
        yield stats
    finally:
        quit_now.set()
        job.join()


async def evaluate(args):
    if args.phase in {"names", "short", "stress"} and not args.telemetry:
        raise ValueError("dialogue cohorts require --telemetry with a synthetic Hub and MCP peer")
    init = time.monotonic()
    cfg = settings(args)
    if args.telemetry:
        status_peer.enable(cfg)
    gateway = bian_gateway.Gateway(cfg)
    if gateway.providers.budget.limit or bool(cfg.get("bridge")) != args.telemetry or cfg.get("text_input"):
        raise ValueError("expected local-only binary input")
    continuation = set()
    if args.phase == "regression":
        groups = GROUPS
        source = None
    else:
        if not args.vits:
            raise ValueError("need --vits")
        source = Source(args.vits)
        ids, phrases = (DEV_IDS, DEV) if args.phase == "development" else (TEST_IDS, TEST)
        if args.phase == "held":
            from uplink_cases import SPEAKERS, HELD
            ids, phrases = SPEAKERS, HELD
        if args.phase == "names":
            from name_cases import VOICES, DIALOGS
            ids, phrases = VOICES, []
            for conversation in DIALOGS:
                for step, item in enumerate(conversation):
                    if step:
                        continuation.add(len(phrases))
                    phrases.append(item)
        if args.phase in {"short", "stress"}:
            import short_cases as batch_spec
            ids, phrases = batch_spec.VOICES, []
            index = 0
            for conversation in batch_spec.DIALOGS:
                for step, item in enumerate(conversation):
                    index += 1
                    if args.phase == "stress" and index not in batch_spec.DERIVED:
                        continue
                    if step:
                        continuation.add(len(phrases))
                    phrases.append(item)
        groups = {str(sid): phrases for sid in ids}
    result = dict(mode=args.mode, phase=args.phase, ready_s=round(time.monotonic()-init, 2),
                  groups={}, faults={}, ctc=sorted(k for k in cfg.get("asr", {}) if k.startswith("ctc_")), cloud_limit=gateway.providers.budget.limit)
    digest = hashlib.sha256()
    rows = []
    started = time.monotonic()
    cpu = time.process_time()
    synth = 0
    result["paired"] = args.telemetry
    result["named_queries"] = args.named_queries
    result["named_brake"] = args.named_brake
    result["fine_frames"] = args.fine_frames
    result["open_zh"] = bool(args.open_zh)
    async with (TestClient(TestServer(gateway.application("voice"), host="127.0.0.1")) as client,
                status_peer.paired(client, gateway, args.telemetry)):
        for name, cases in groups.items():
            device = Codec(cfg["libopus"], 60, device=True)
            batch = []
            try:
                if args.phase == "stress":
                    t = time.process_time()
                    background = source.audio(batch_spec.ECHO, int(name))
                    synth += time.process_time()-t
                for i, phrase in enumerate(cases):
                    if (name != "original" or i != 1) and i not in continuation:
                        if i:
                            await ws.close()
                        ws = await connect(client, gateway, telemetry=i if args.telemetry else None)
                    queries = ws.device.queries if args.telemetry else 0
                    gateway.active.last_brake_source = None
                    async with asyncio.timeout(25):
                        if source:
                            t = time.process_time()
                            pcm = source.audio(phrase.text, int(name))
                            if args.phase == "stress":
                                pcm = batch_spec.mixture(pcm, background)
                            synth += time.process_time()-t
                            packets = list(device.encode(pcm))
                            audio = describe(pcm, packets)
                            row = await observe(ws, gateway, device, phrase, packets)
                        else:
                            row = await trial(ws, gateway, device, phrase, name, i)
                            if not row["same"]:
                                raise ValueError("legacy PCM or Opus drift")
                            audio = row
                    for k in ("pcm_sha", "opus_sha"):
                        digest.update(bytes.fromhex(audio[k]))
                    if row["effects"] or row["stops"] > 1:
                        raise RuntimeError("unexpected effect or duplicate brake")
                    row["historical"] = row["ok"]
                    row["queries"] = ws.device.queries-queries if args.telemetry else 0
                    row["unavailable"] = row["status"] == "unavailable"
                    row["wrong_read"] = row["queries"] > 0 and phrase.goal not in ("status", "interrupt")
                    row["readings"] = (phrase.goal == "status" and row["queries"] == 1
                                       and ws.device.correct(phrase.text, row.get("reply")) and row["ok"]
                                       and not row.get("split_turn"))
                    if ((phrase.goal == "status" and not row["readings"]) or row["wrong_read"]
                            or row.get("split_turn")):
                        row["ok"] = row["effective"] = False
                    row["goal"] = phrase.goal
                    row["family"] = getattr(phrase, "family", "legacy")
                    row["segment"] = row["status"] != "no_segment"
                    row["reply_expected"] = phrase.goal in {"greeting", "status", "deny", "interrupt"}
                    row["missing_reply"] = row["reply_expected"] and not row["packets"]
                    row["wrong_reply"] = row["reply_expected"] and bool(row["packets"]) and not row["ok"]
                    row["path"] = gateway.active.last_brake_source or "legacy"
                    row.update(expected_stop=phrase.goal == "brake", quiet=phrase.goal in ("ignore", "silence"))
                    # Only fixed synthetic IDs and outcome classes leave this process.
                    failed = [k for k in ("exact", "raw_address_ok", "ok", "effective") if not row[k]]
                    failed += [k for k in ("miss", "false_stop", "false_reply") if row[k]]
                    if row["wrong_read"]:
                        failed.append("wrong_read")
                    if row.get("split_turn"):
                        failed.append("split_turn")
                    if row.get("uplink") is False:
                        failed.append("uplink")
                    if failed:
                        result["faults"][f"{name}/{i+1}"] = failed
                    row.pop("transcript", None)
                    row.pop("reply", None)
                    batch.append(row)
                await ws.close()
            finally:
                device.close()
            rows.extend(batch)
            result["groups"][name] = report(batch)
    result["intents"] = {goal: report([r for r in rows if r["goal"] == goal])
                         for goal in sorted({r["goal"] for r in rows})}
    if args.phase in {"names", "short", "stress"}:
        result["families"] = {k: report([r for r in rows if r["family"] == k])
                              for k in sorted({r["family"] for r in rows})}
    result.update(total=report(rows), inputs=digest.hexdigest(),
                  cpu_s=round(time.process_time()-cpu, 2), input_synthesis_cpu_s=round(synth, 2),
                  wall_s=round(time.monotonic()-started, 2))
    try:
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        result["peak_mib"] = round(peak/(1048576 if sys.platform == "darwin" else 1024))
    except ImportError:
        pass
    return result


if __name__ == "__main__":
    parser = arguments()
    ctc_options(parser)
    parser.add_argument("--telemetry", action="store_true", help="pair a temporary synthetic Hub and MCP device")
    parser.add_argument("--phase", required=True, choices=("regression", "development", "blind", "held", "names", "short", "stress"))
    parser.add_argument("--mode", required=True, choices=("vosk", "general", "legacy", "candidate"))
    parser.add_argument("--vits", type=Path)
    options = parser.parse_args()
    try:
        with pressure(options.phase == "stress") as load_stats:
            result = asyncio.run(evaluate(options))
        result.update(load_stats)
        print(json.dumps(result), flush=True)
        if result["faults"] and options.strict:
            raise SystemExit("speech quality check failed")
    except (OSError, KeyError, ValueError, RuntimeError, TimeoutError) as exc:
        parser.error(str(exc) or type(exc).__name__)
