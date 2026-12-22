"""Pinned synthetic-only comparison. No audio capture, text injection, action or remote client."""
import asyncio
from contextlib import ExitStack
import hashlib
import json
import math
from pathlib import Path
import sys
import time
from unittest.mock import patch

import numpy as np
from aiohttp.test_utils import TestClient, TestServer
import detection_cases as held
import factor_eval as factors
from factor_eval import audit, Codec, StopPeer
from acoustic_cases import Phrase
from addressee_detector import compact, NAME

PIN = "a0250736b2a24a69013406eb2ebd7d7f7a03871140252890902a5be0968e8b36"
PREVIOUS = ("dry", "noise", "stress")
FRESH = ("dry", "colored", "echo", "series")


def pcm(x):
    return np.clip(np.rint(x), -32768, 32767).astype("<i2").tobytes()


def signal(x):
    return np.frombuffer(x, "<i2").astype(np.float64)


def snr(clean, noisy):
    diff = np.linalg.norm(noisy-clean)
    return round(20*math.log10(np.linalg.norm(clean)/diff), 2) if diff and np.any(clean) else None


def mix(raw, far, mode, fresh):
    x = signal(raw)
    scale = .64 if mode == "stress" else .8 if mode == "colored" else 1.
    base = x*scale
    y = base.copy()
    if mode in ("noise", "stress"):
        y += np.random.default_rng(5932).normal(0., 105., len(y))
    if mode == "colored":
        v = np.random.default_rng(held.SEED).normal(size=len(y))
        v = np.convolve(v, np.exp(-np.arange(48)/8.), mode="same")
        y += v * (np.linalg.norm(base)/np.linalg.norm(v)) * 10**(-held.SNR_DB/20)
    noise_db = snr(base, y)
    if mode in ("stress", "colored", "echo"):
        ref = signal(far)
        lag = held.ECHO_MS*16 if fresh else 2400
        n = max(0, min(len(y)-lag, len(ref)))
        y[lag:lag+n] += ref[:n]*(held.ECHO_GAIN if fresh else .15)
    data = pcm(y)
    if not fresh and data != factors.mix(raw, far, mode):
        raise ValueError("mixture drift")
    return data, pcm(base), dict(gain=scale, noise_db=noise_db, mix_db=snr(base, signal(data)),
        clipped=int(np.count_nonzero((np.rint(y)>32767) | (np.rint(y)<-32768))),
        sample_count=len(y), rms=round(np.sqrt(np.mean(y*y)), 2))


def cases(source, fresh, full):
    if not fresh:
        yield from factors.corpus(source, False, full)
        return
    if hashlib.sha256(Path(held.__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest() != PIN:
        raise ValueError("holdout changed")
    for sid in held.VOICES:
        rows = [(j, item, source.audio(item.text, sid)) for dialog in held.DIALOGS for j,item in enumerate(dialog)]
        yield sid, source.audio(held.NOTICE, sid), [(i, *row) for i,row in enumerate(rows,1)]


def sequence(rows, mode):
    if mode != "series":
        return rows
    block = rows[-10:]
    if any(item.goal != "ignore" for _,_,item,_ in block):
        raise ValueError("need a negative stream")
    gap = bytes(19200)
    audio = gap.join(raw for *_, raw in block)
    return [(0, 0, Phrase("".join(item.text for _,_,item,_ in block), "ignore", "series"), audio)]


def name_view(model, audio):
    """Independent acoustic metric only. Never submit an address or a transcript."""
    x = signal(audio).astype(np.float32)/32768
    if len(x) > 48000:
        return ""
    found = []
    for pad in (0, 4800):
        stream = model.create_stream()
        stream.accept_waveform(16000, np.pad(x, (pad, 9600)))
        stream.input_finished()
        hit = ""
        while model.is_ready(stream):
            model.decode_stream(stream)
            result = model.keyword_spotter.get_result(stream)
            key = result.keyword.strip()
            if key:
                stamps = result.timestamps
                if (hit or key not in {"彼岸", "小彼岸", "阿岸"} or not stamps
                        or not -.1 <= stamps[0]-pad/16000 <= .72
                        or stamps[-1]-pad/16000 > 1.05):
                    return ""
                hit = key
                model.reset_stream(stream)
        found.append(hit)
    return found[0] if found[0] == found[1] else ""


async def run_group(client, gateway, cfg, stimuli, mode, fresh, full, timed):
    digest, originals = hashlib.sha256(), hashlib.sha256()
    total_cpu, total_wall = time.process_time(), time.monotonic()
    outputs = []
    names = gateway.providers.recognizer.names.spot
    with audit.pressure(mode in ("stress", "colored")) as pressure:
        for sid, far, rows in stimuli:
            with ExitStack() as stack:
                def codec(device=False):
                    instance = Codec(cfg["libopus"], 60, device=device)
                    stack.callback(instance.close)
                    return instance
                encoder, clean_encoder = codec(True), codec(True)
                ws = None
                try:
                    for i, turn, item, raw in sequence(rows, mode):
                        if not turn:
                            if ws:
                                await ws.close()
                            ws = StopPeer(await audit.connect(client, gateway, manual="stop-v1", telemetry=i))
                            dec, ref = codec(), codec()
                        data, base, levels = mix(raw, far, mode, fresh)
                        frames = list(encoder.encode(data))
                        heard = [dec.decode(p) for p in frames]
                        clean = b"".join(ref.decode(p) for p in clean_encoder.encode(base))
                        whole = b"".join(heard)
                        levels["decoded_db"] = snr(signal(clean), signal(whole))
                        desc = audit.describe(data, frames)
                        originals.update(hashlib.sha256(raw).digest())
                        for tag in ("pcm_sha", "opus_sha"):
                            digest.update(bytes.fromhex(desc[tag]))
                        live = []
                        with ExitStack() as observe:
                            if timed:
                                cls = audit.bian_gateway.Monitor
                                original = cls.keyword_done

                                def completed(instance, task):
                                    original(instance, task)
                                    live.append("cancelled" if task.cancelled() else task.result())

                                observe.enter_context(patch.object(cls, "keyword_done", completed))
                            async with asyncio.timeout(35):
                                row = await factors.collect(ws, gateway, encoder, item, frames)
                        # Always replay independently after the live result, including
                        # cases where another detector interrupted the streaming job.
                        mark = time.process_time()
                        name = name_view(names, whole)
                        target = NAME.match(compact(item.text)) if item.goal != "ignore" else None
                        correct = bool(target and name and target[0].endswith(name)
                                       and ("小彼岸" in target[0]) == (name == "小彼岸"))
                        watch, cost, spans = "off", 0., []
                        if timed:
                            from bian_keyword import Search
                            search = Search(gateway.providers.recognizer.keywords)
                            begin = time.process_time()
                            for packet in (*heard, b""):
                                watch = search.push(packet)
                                if watch:
                                    break
                            cost = round(1000*(time.process_time()-begin), 2)
                            spans = [[round(t*1000) for t in hit[1]] if hit else [] for hit in search.hits]
                        outputs.append(dict(row, sid=sid, index=i, frames=len(frames), **levels,
                            name_view=correct, name_false=bool(name and not correct), keyword=watch,
                            live=live, spans=spans, detector_ms=cost, audit_s=time.process_time()-mark))
                finally:
                    if ws:
                        await ws.close()
    summary = factors.counts(outputs)
    summary.update(kw_stop=sum(r["keyword"]=="stop" for r in outputs),
                   kw_false=sum(r["keyword"]=="stop" and not r["expected_stop"] for r in outputs),
                   kw_miss=sum(r["keyword"]!="stop" and r["expected_stop"] for r in outputs) if timed else None)
    for k in ("name_view","name_false","clipped","sample_count"):
        summary[k] = sum(int(r[k]) for r in outputs)
    if not fresh and not full:
        old = json.loads(Path(__file__).with_name("factor_inputs.json").read_text())["old"]
        if old["raw"] != originals.hexdigest() or old["inputs"][mode] != digest.hexdigest():
            raise ValueError("old waveform mismatch")
    if full and digest.hexdigest() != factors.REFERENCE["short"][0]:
        raise ValueError("old short waveform mismatch")
    result = dict(mode=mode, fresh=fresh, full=full, timed=timed, inputs=digest.hexdigest(),
                  raw=originals.hexdigest(), rows=outputs, total=summary, **pressure,
                  wall_s=round(time.monotonic()-total_wall, 2),cpu_s=round(time.process_time()-total_cpu,2))
    if sys.platform != "win32":
        import resource
        result["peak_mib"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/
                                   (1048576 if sys.platform=="darwin" else 1024))
    return result


async def evaluate(args):
    args.timed |= getattr(args, "timed_stops", False)
    args.mode = "candidate"
    cfg = audit.settings(args)
    cfg["asr"].update(weak_stop=True, composed_cues=True)
    if args.timed:
        cfg["asr"]["timed_stops"] = True
    audit.status_peer.enable(cfg)
    start = time.monotonic()
    gateway = audit.bian_gateway.Gateway(cfg)
    if gateway.providers.budget.limit or cfg.get("text_input") or not gateway.providers.guard:
        raise ValueError("local synthetic only")
    ready = round(time.monotonic()-start, 2)
    source = audit.Source(args.vits)
    failed = False
    async with (TestClient(TestServer(gateway.application("voice"), host="127.0.0.1")) as client,
                audit.status_peer.paired(client, gateway)):
        for group in args.groups:
            fresh, full = group == "fresh", group == "short"
            stimuli = list(cases(source, fresh, full))
            for mode in (FRESH if fresh else ("dry",) if full else PREVIOUS):
                data = await run_group(client, gateway, cfg, stimuli, mode, fresh, full, args.timed)
                print(json.dumps(dict(data,ready_s=ready)), flush=True)
                failed |= any(not (r["exact"] and r["raw_address_ok"] and r["ok"] and r["effective"])
                              for r in data["rows"])
    return failed


if __name__ == "__main__":
    parser = audit.arguments()
    audit.ctc_options(parser)
    parser.add_argument("--vits", required=True, type=Path)
    parser.add_argument("--groups", choices=("old","short","fresh"), nargs="+", default=["old"])
    parser.add_argument("--timed", action="store_true")
    args = parser.parse_args()
    if asyncio.run(evaluate(args)) and args.strict:
        raise SystemExit("speech quality check failed")
