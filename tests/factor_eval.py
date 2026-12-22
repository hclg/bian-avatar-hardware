"""Factorial speech audit. Real WS, frozen synthetic PCM, no text or microphone input."""
import asyncio
import hashlib
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch
from contextlib import ExitStack

import numpy as np
from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer

import acoustic_eval as audit
import factor_cases as held
import short_cases as old
from acoustic_pair import REFERENCE
from addressee_detector import NAME, compact, direct_stop, command, QUOTED
from bian_media import Codec

FACTORS = ("dry", "noise", "echo", "load", "gain", "combined", "stress")
SEALED = "72c73684b270de1bf2697acf2c3f1bdc057062ae6f09a290bdb12363556a958d"


def mix(raw, ref, mode):
    if mode in ("dry", "load"):
        return raw
    if mode == "stress":
        return old.mixture(raw, ref)
    signal = np.frombuffer(raw, "<i2").astype(np.float64)
    if mode in ("gain", "quarter"):
        signal *= .64 if mode == "gain" else .25
    if mode in ("noise", "combined"):
        signal += np.random.default_rng(5932).normal(0., 105., len(signal))
    if mode in ("echo", "combined"):
        echo = np.frombuffer(ref, "<i2")
        n = max(0, min(len(signal)-2400, len(echo)))
        signal[2400:2400+n] += .15*echo[:n]
    return np.clip(np.rint(signal), -32768, 32767).astype("<i2").tobytes()


def corpus(source, fresh, full=False, extra=False):
    if hashlib.sha256(Path(held.__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest() != SEALED:
        raise ValueError("holdout changed")
    bank = held if fresh else old
    if extra:
        import composition_cases as bank
        if hashlib.sha256(Path(bank.__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest() != (
                "86bfa649418764b26a7a47ffdc9b8557e334b61dc9fc789c25b2e8f65a3a1db0"):
            raise ValueError("composition cases changed")
    for sid in bank.VOICES:
        echo = source.audio(bank.NOTICE if fresh or extra else old.ECHO, sid)
        n, rows = 0, []
        for dialog in bank.DIALOGS:
            for turn, item in enumerate(dialog):
                n += 1
                if full or fresh or extra or n in old.DERIVED:
                    rows.append((n, turn, item, source.audio(item.text, sid)))
        yield sid, echo, rows


class StopPeer:
    """Memory-only stop ACK. Accept no direction, lease or tool invocation."""
    def __init__(self, endpoint):
        self.endpoint = endpoint
        self.seen = set()

    def __getattr__(self, name):
        return getattr(self.endpoint, name)

    async def receive(self, timeout):
        while True:
            msg = await self.endpoint.receive(timeout)
            if msg.type != WSMsgType.TEXT or msg.json()["type"] != "manual":
                return msg
            req = msg.json()
            if req["op"] != "stop" or req["action"] or req["seq"] in self.seen:
                raise RuntimeError("unexpected simulated effect")
            self.seen.add(req["seq"])
            await self.send_json(dict(type="manual_ack", ok=True, seq=req["seq"],
                session_id=req["session_id"], left=0, right=0, fence=len(self.seen)))


def tag(value):
    if not value:
        return "empty"
    if direct_stop(value):
        return "multi" if len(command(value)) > 1 else "single"
    return "quoted" if QUOTED.search(value) else "other"


async def collect(ws, gateway, codec, item, frames):
    peer = gateway.active
    model = gateway.providers.recognizer
    record = {}
    received = peer.rx_frames
    before = peer.brake_acks
    original = audit.route
    prior = ws.device.queries
    peer.last_brake_source = None
    name = NAME.match(compact(item.text)) if item.goal != 'ignore' else None

    def route(text, **kw):
        heard = NAME.match(compact(text))
        decision = original(text, **kw)
        record.update(primary=tag(text), name_hit=bool(name and heard and heard[0] == name[0]),
                      reason=decision.reason)
        return decision

    def trace(fn, key):
        def observe(*args, **kw):
            value = fn(*args, **kw)
            if key == "open":
                record[key] = tag(value.get("text"))
                record["qualified"] = bool(model.open_zh.confident(value)
                                           and model.open_zh.covers(value, args[0]))
            else:
                record[key] = tag(value)
            return value
        return observe

    raw_decode = peer.codec.decode
    bins = []

    def decode(packet):
        value = raw_decode(packet)
        x = np.frombuffer(value, "<i2").astype(np.float64).reshape(-1, 160)
        bins.extend(np.mean(x*x, axis=1).tolist())
        return value

    with ExitStack() as stack:
        cls = audit.bian_gateway.Monitor
        if hasattr(cls, "faint"):
            faint = cls.faint

            def fallback(instance, data):
                from bian_acoustic import lift
                record["contrast"] = lift(data, instance.voice.segment.threshold) is not None
                accepted = faint(instance, data)
                record["recovered"] = bool(accepted)
                return accepted

            stack.enter_context(patch.object(cls, "faint", fallback))
        stack.enter_context(patch.object(audit, "route", route))
        stack.enter_context(patch.object(peer.codec, "decode", decode))
        for key, engine in (("open", model.open_zh), *model.competitors.items()):
            if engine:
                stack.enter_context(patch.object(engine, "decode", trace(engine.decode, key)))
        result = await audit.observe(ws, gateway, codec, item, frames)
        if peer.stops:
            await asyncio.gather(*peer.stops)
    reads = ws.device.queries-prior
    ack = peer.brake_acks-before
    if result["effects"] or result["stops"] > 1:
        raise RuntimeError("unexpected effect")
    if (result["split_turn"] or not result["uplink"] or reads != int(item.goal == "status")
            or reads and not ws.device.correct(item.text, result.get("reply"))
            or ack != result["stops"]):
        result["ok"] = result["effective"] = False
    result.pop("reply", None)
    return dict(result, received=peer.rx_frames-received, goal=item.goal, family=item.family, named=bool(name), trace=dict(record),
                ack=ack, reads=reads, path=peer.last_brake_source, segment=result["status"]!="no_segment",
                expected_stop=item.goal=="brake", quiet=item.goal in ("ignore", "silence"),
                named_hit=record.get("name_hit", False), voiced_ms=10*sum(x >= 450**2 for x in bins),
                weak_ms=10*sum(225**2 <= x < 450**2 for x in bins))


def counts(rows):
    summary = audit.report(rows)
    for key in ("named", "named_hit", "ack", "reads"):
        summary[key] = sum(int(row[key]) for row in rows)
    return summary


async def batch(client, gateway, stimuli, cfg, mode, fresh):
    start, cpu = time.monotonic(), time.process_time()
    digest, original = hashlib.sha256(), hashlib.sha256()
    results = []
    with audit.pressure(mode in {"load", "combined", "stress"}) as pressure:
        for sid, ref, cases in stimuli:
            codec = Codec(cfg["libopus"], 60, device=True)
            ws = None
            try:
                for index, (i, turn, item, raw) in enumerate(cases):
                    if not turn:
                        if ws:
                            await ws.close()
                        endpoint = await audit.connect(client, gateway, manual="stop-v1", telemetry=index)
                        ws = StopPeer(endpoint)
                    pcm = mix(raw, ref, mode)
                    frames = list(codec.encode(pcm))
                    data = audit.describe(pcm, frames)
                    original.update(hashlib.sha256(raw).digest())
                    for k in ("pcm_sha", "opus_sha"):
                        digest.update(bytes.fromhex(data[k]))
                    async with asyncio.timeout(25):
                        row = await collect(ws, gateway, codec, item, frames)
                    results.append(dict(row, sid=sid, index=i, rms=data["rms"], frames=len(frames)))
            finally:
                if ws:
                    await ws.close()
                codec.close()
    if not fresh and mode == "stress" and digest.hexdigest() != REFERENCE["stress"][0]:
        raise ValueError("old waveform drift")
    report = dict(mode=mode, fresh=fresh, raw=original.hexdigest(), inputs=digest.hexdigest(),
                  rows=results, total=counts(results), wall_s=round(time.monotonic()-start, 3),
                  cpu_s=round(time.process_time()-cpu, 3), **pressure)
    try:
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        report["peak_mib"] = round(peak/(1048576 if sys.platform=="darwin" else 1024))
    except ImportError:
        pass
    return report


async def evaluate(args):
    args.mode = "candidate"
    start = time.monotonic()
    cfg = audit.settings(args)
    args.enhance = args.enhance or args.weak_stop
    args.composed = args.composed or args.composed_cues
    if args.enhance:
        cfg["asr"]["weak_stop"] = True
    if args.composed:
        cfg["asr"]["composed_cues"] = True
    if args.extra and (args.fresh or args.conditions != ["dry", "stress"]):
        raise ValueError("composition audit requires --conditions dry stress only")
    audit.status_peer.enable(cfg)
    gateway = audit.bian_gateway.Gateway(cfg)
    if gateway.providers.budget.limit or cfg.get("text_input") or not gateway.providers.guard:
        raise ValueError("local binary only")
    if "quarter" in args.conditions and (args.fresh or args.conditions != ["quarter"]):
        raise ValueError("quarter requires its own run on all 72 old cases")
    stimuli = list(corpus(audit.Source(args.vits), args.fresh, "quarter" in args.conditions, args.extra))
    startup = round(time.monotonic()-start, 2)
    failed = False
    async with (TestClient(TestServer(gateway.application("voice"), host="127.0.0.1")) as client,
                audit.status_peer.paired(client, gateway)):
        for mode in args.conditions:
            report = await batch(client, gateway, stimuli, cfg, mode, args.fresh or args.extra)
            print(json.dumps(dict(report, init_s=startup, enhanced=args.enhance, composed=args.composed, extra=args.extra)), flush=True)
            failed |= any(not r["ok"] or not r["effective"] or not r["exact"] or
                          not r["raw_address_ok"] for r in report["rows"])
    return failed


if __name__ == "__main__":
    parser = audit.arguments()
    audit.ctc_options(parser)
    parser.add_argument("--vits", required=True, type=Path)
    parser.add_argument("--conditions", nargs="+", choices=(*FACTORS, "quarter"), default=FACTORS)
    parser.add_argument("--fresh", action="store_true")
    parser.add_argument("--enhance", action="store_true")
    parser.add_argument("--composed", action="store_true")
    parser.add_argument("--extra", action="store_true")
    options = parser.parse_args()
    if asyncio.run(evaluate(options)) and options.strict:
        raise SystemExit("speech quality check failed")
