"""Aggregate-only local protocol audit. No real peer, microphone or external model."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
import time

# Inventory without a source is an explicit deferral. It must work in a
# minimal gateway kit before installing any optional acoustic dependencies.
if __name__ == "__main__" and sys.argv[1:] == ["--inventory"]:
    print(json.dumps(dict(status="not_evaluated",complete=False,groups=[],seconds=0)))
    raise SystemExit(0)

import psutil
from aiohttp.test_utils import TestClient,TestServer
import authorized_speech as local
import clock_eval as clock
from mandarin_eval import count
from acoustic_cases import Phrase,freeze
import speech_audio
from speech_cases import DEV
from bian_phase import distribution
from worker_probe import usage,elapsed,until


def configure(args):
    os.environ.update(BIAN_DEVICE_ID="synthetic",BIAN_CLIENT_ID="loopback",
                      BIAN_ROVER_TOKEN=secrets.token_hex(32))
    sys.addaudithook(speech_audio.original.local_only)
    if args.para:
        if args.stock or args.library or args.model or args.digest:
            raise ValueError("conflicting profiles")
        cfg = dict(role="gateway",require_voice=True,advertise="ws://127.0.0.1/xiaozhi/v1/",
                   libopus=str(args.opus),cloud_calls_per_day=0,
                   tts=dict(engine="espeak-ng",binary=str(args.binary),data=str(args.data)),
                   asr=dict(engine="paraformer-small",model=str(args.para),stop_guard=args.guard))
        if args.wake:
            cfg["asr"]["wake_model"] = str(args.wake)
    else:
        if args.wake or args.guard:
            raise ValueError("unexpected guard")
        cfg = speech_audio.original.settings(args)
    cfg["asr"]["process_isolation"] = args.isolate
    cfg["voice_timing"] = True
    clock.audit.status_peer.enable(cfg)
    return cfg


def summarize(records):
    info = count(records)
    rows = [r["rows"][0] for r in records]
    for field in ("expected_stop","miss","named","named_hit","quiet","source_miss","source_false"):
        info[field] = sum(int(r[field]) for r in rows)
    for field in ("request_ms","ack_ms","first_ms"):
        info[field] = distribution(r[field] for r in rows if field in r)
    samples = []
    for r in rows:
        began = {}
        for name,first,_,t in r["stages"]:
            if name=="normal_start":
                began[first] = t
            if name=="normal_done":
                samples.append(round(t-began.pop(first),2))
    info["asr_ms"] = distribution(samples)
    return info


async def evaluate(args):
    freeze()
    synthetic = args.synthetic
    if synthetic:
        if args.manifest or args.sha256 or args.split or args.inventory:
            raise ValueError("choose one source")
        # Pre-existing non-manual development set, connections reset per recording.
        entries = [(i,c) for i,c in enumerate(DEV) if not c.manual]
        fingerprints = json.loads(Path(__file__).with_name("voice_fingerprints.json").read_text())["dev"]
        coverage = {"complete":True}
    else:
        entries,coverage = local.inventory(args.manifest,args.sha256,args.split)
        if args.inventory:
            print(json.dumps(coverage))
            return
    if args.restart and not (args.isolate and synthetic):
        raise ValueError("recovery probe restricted to disposable synthetic runs")
    cfg = configure(args)
    start = time.monotonic()
    gateway = speech_audio.original.bian_runtime.check(cfg)
    if gateway.providers.budget.limit or cfg.get("text_input"):
        raise ValueError("offline only")
    workers = gateway.providers.workers
    processes = [psutil.Process()]
    info = dict(source="synthetic" if synthetic else args.split,coverage=coverage,
                engine=cfg["asr"]["engine"],isolated=args.isolate)
    failed = not coverage["complete"]
    groups = {}
    combined = []
    inputs = hashlib.sha256()
    async with (TestClient(TestServer(gateway.application("voice"),host="127.0.0.1")) as client,
                clock.audit.status_peer.paired(client,gateway)):
        for w in workers.values():
            await w.started.wait()
            if not w.available or w.failures:
                raise RuntimeError("initialization failed")
            processes.append(w.proc)
        info["startup_ms"] = elapsed(start)
        before = time.monotonic()
        peak,cpu = usage(processes)
        for entry in entries:
            if synthetic:
                i,c = entry
                phrase = Phrase(c.text,c.goal,c.goal)
                samples = await speech_audio.samples(gateway.providers,c,"dev",i)
                if local.digest(samples)!=fingerprints[i][0]:
                    raise ValueError("changed synthetic source")
            else:
                samples = local.pcm(args.manifest.parent,entry)
                phrase = Phrase(entry["reference"],local.GROUPS[entry["group"]],entry["group"])
            observer = clock.Clock([0],"speech")
            recording = await clock.flow.measure(client,gateway,cfg,samples,[0],[phrase],0,0,observer)
            row, = recording["rows"]
            if recording["frames"]!=recording["received"] or recording["frames"]!=recording["decoded"]:
                raise RuntimeError("missing audio")
            if synthetic:
                inputs.update(bytes.fromhex(recording["pcm"]+recording["opus"]))
            groups.setdefault(phrase.family,[]).append(recording)
            combined.append(recording)
            failed |= not (row["exact"] and row["raw_address_ok"] and row["ok"] and row["effective"]
                           and not row["effects"] and recording["confirmed"]
                           and row["by_source"]==row["ack"]==int(row["expected_stop"]))
            peak = max(peak,usage(processes)[0])
        info.update(wall_ms=elapsed(before),sample_mib=peak,cpu_s=round(usage(processes)[1]-cpu,3),
                    total=summarize(combined),groups={k:summarize(v) for k,v in groups.items()})
        if any(w.failures or w.refused or w.discarded for w in workers.values()):
            failed = True
        if synthetic:
            info["inputs"] = inputs.hexdigest()
        if args.restart:
            lane = workers["asr"]
            original = lane.proc
            initial = lane.requests
            began = time.monotonic()
            original.kill()  # Exact child owned by the loopback-only fixture.
            await until(lambda:lane.state=="backoff")
            detected = elapsed(began)
            await until(lambda:lane.available,20)
            if original.returncode is None or lane.reaped!=1 or lane.requests!=initial:
                raise RuntimeError("bad restart")
            restored = elapsed(began)
            # One new, explicit recognition, no routing or board.
            from bian_speech import PendingSpeech
            fresh = PendingSpeech(lane)
            for pos in range(0,len(samples),1920):
                fresh.feed(samples[pos:pos+1920])
            await fresh.finish()
            info["recovery"] = dict(detected_ms=detected,ready_ms=restored,probe_ms=elapsed(began),
                                    requests_after=lane.requests-initial)
    info["workers"] = {k:w.report() for k,w in workers.items()}
    if any(w.starts!=w.reaped for w in workers.values()):
        raise RuntimeError("incomplete cleanup")
    info["strict"] = not failed
    print(json.dumps(info,sort_keys=True))
    if failed:
        raise SystemExit("speech quality check failed")


if __name__=="__main__":
    parser = speech_audio.arguments()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--synthetic",action="store_true")
    group.add_argument("--manifest",type=Path)
    parser.add_argument("--sha256")
    parser.add_argument("--split",choices=("dev","test"))
    parser.add_argument("--isolate",action="store_true")
    parser.add_argument("--restart",action="store_true")
    parser.add_argument("--inventory",action="store_true")
    try:
        asyncio.run(evaluate(parser.parse_args()))
    except Exception as exc:
        raise SystemExit("Incomplete local evaluation ("+type(exc).__name__+"). Check materials, split and settings.") from None
