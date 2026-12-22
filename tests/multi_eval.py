"""Frozen continuous WS comparison. Only the child owned by this test may be faulted."""
import asyncio
import hashlib
import json
from pathlib import Path
import time
from unittest.mock import patch

import psutil
from aiohttp.test_utils import TestClient, TestServer
import clock_eval as clock
from flow_compare import totals
from recovery_eval import configure
from worker_probe import elapsed, until
from bian_phase import distribution

PIN = "89a0ea42079fa8b6fb5fab2521750219a14e116f33398e2df3a2b354e50e65c6"


def assert_source():
    module = Path(clock.flow.held.__file__)
    if hashlib.sha256(module.read_bytes().replace(b"\r\n",b"\n")).hexdigest()!=clock.flow.PIN:
        raise ValueError("changed labels")


def dialogue_stages(rows):
    """Frozen dialogue only. Count observations, never export text, IDs or stage logs."""
    result = {}
    for goal in ("greeting","status"):
        group = [r for r in rows if r["goal"]==goal]
        result[goal] = dict(
            n=len(group),during_playback=sum(r["playback_frames"]>0 for r in group),
            listening_frames=sum(r["listening_frames"] for r in group),
            barge_frames=sum(r["barge_frames"] for r in group),
            absent=sum(not r["events"] for r in group),
            routed=sum("intent" in r for r in group),
            exact=sum(r["exact"] for r in group),
            addressed=sum(r["raw_address_ok"] for r in group),
            unavailable=sum(r["status"]=="unavailable" for r in group),
            queried=sum(r["reads"]>0 for r in group),
            with_audio=sum(r["packets"]>0 for r in group),
            wrong_audio=sum(r["packets"]>0 and not r["ok"] for r in group),
            correct=sum(r["ok"] for r in group))
    return result


def aggregate(rows,sid=76):
    result = totals("v2","continuous",rows,sid)
    for key in ("source_miss","source_false","ack","by_source"):
        result[key] = sum(int(r[key]) for r in rows)
    for key in ("request_ms","ack_ms","stop_ms","first_ms"):
        result[key] = distribution(r[key] for r in rows if key in r)
    result["dialogue"] = dialogue_stages(rows)
    result["absent"] = sum(not r["events"] for r in rows)
    result["multiple"] = sum(r["events"]>1 for r in rows)
    return result


class Usage:
    """Sample owned processes only. Short-lived synthesis and exit tails may be missed."""
    def __init__(self,workers):
        self.workers = workers
        self.peak = self.cpu = 0
        self.last = {}
        self.sample()

    def sample(self):
        rss = 0
        for key,proc in [("host",psutil.Process())]+[(w.starts,w.proc) for w in self.workers.values()]:
            if proc is None:
                continue
            try:
                p = psutil.Process(proc.pid)
                rss += p.memory_info().rss
                t = p.cpu_times()
            except psutil.NoSuchProcess:
                continue
            stamp = key,proc.pid
            now = t.user+t.system
            if stamp in self.last:
                self.cpu += max(0,now-self.last[stamp])
            self.last[stamp] = now
        self.peak = max(self.peak,rss/2**20)

    async def run(self):
        while True:
            await asyncio.sleep(.2)
            self.sample()


async def measure(client,g,cfg,source,index,fault,bank,sid,trace):
    items = bank.FLOWS[index]
    pcm,bounds = clock.flow.waveform(source,sid,items,bank)
    observer = trace(bounds,"speech")
    async def run():
        r = await clock.flow.measure(client,g,cfg,pcm,bounds,items,sid,index,observer)
        if hasattr(observer,"edges"):
            r["edges"] = observer.edges
        return r
    if not fault:
        return await run(),None
    lane = g.providers.workers[fault]
    first = lane.proc
    exchange = lane._exchange
    original = lane.fault
    log = {}
    async def fail(*params):
        nonlocal began
        if not log:
            if not first or lane.proc is not first:
                raise RuntimeError("missing disposable decoder")
            began = time.monotonic()
            log["sequence"] = lane.requests
            first.kill()
        return await exchange(*params)
    def event():
        log.setdefault("detected_ms",elapsed(began))
        original()
    async def ready():
        await until(lambda:"detected_ms" in log,20)
        await until(lambda:lane.available and lane.proc is not first,20)
        log["ready_ms"] = elapsed(began)
        log["additional_before_ready"] = lane.requests-log["sequence"]
    began = None
    with patch.object(lane,"_exchange",fail),patch.object(lane,"fault",event):
        watch = asyncio.create_task(ready())
        try:
            record = await run()
            await watch
        finally:
            watch.cancel()
            await asyncio.gather(watch,return_exceptions=True)
    if first.returncode is None or log["additional_before_ready"]:
        raise RuntimeError("failed recovery or replay")
    return record,log


async def evaluate(args):
    assert_source()
    bank,sid,pin,trace = clock.flow.held,76,PIN,clock.Clock
    if args.dialogue:
        import turn_audit
        trace = turn_audit.Turns
        if args.dialogue=="fresh":
            if args.mode not in ("thread","isolated"):
                raise ValueError("independent cohort excludes injected exits")
            bank,sid,pin = turn_audit.fresh()
    args.isolate = args.mode!="thread"
    args.guard = True
    if not args.para or not args.wake:
        raise ValueError("need Paraformer and wake models")
    cfg = configure(args)
    if args.compact_tail:
        cfg["tts"]["compact_tail"] = True
    cfg["asr"].update(acoustic_v2=True,barge_primary=True,weak_stop=True,composed_cues=True,
                      timed_stops=True,fine_frames=True,named_queries=True,named_brake=True,
                      manual_pause=True,ctc_offline=str(args.ctc_offline),ctc_stream=str(args.ctc_stream),
                      open_zh=str(args.open_zh))
    if args.guard_bank or args.guard_digest:
        cfg["asr"].update(guard_bank=args.guard_bank,guard_digest=args.guard_digest)
    source = clock.audit.Source(args.vits)
    start = time.monotonic()
    g = clock.audit.bian_gateway.Gateway(cfg)
    if g.providers.budget.limit or cfg.get("text_input") or not g.providers.guard:
        raise ValueError("offline only")
    workers = g.providers.workers
    results,rows = [],[]
    sha = hashlib.sha256()
    fault = args.mode if args.mode not in ("thread","isolated") else None
    report = dict(mode=args.mode,compact_tail=args.compact_tail,dialogue=args.dialogue)
    failed = False
    async with (TestClient(TestServer(g.application("voice"),host="127.0.0.1")) as client,
                clock.audit.status_peer.paired(client,g)):
        for w in workers.values():
            await w.started.wait()
            if not w.available:
                raise RuntimeError("worker not available")
        report["startup_ms"] = elapsed(start)
        report["startup_retries"] = sum(w.failures for w in workers.values())
        failed |= bool(report["startup_retries"])
        usage = Usage(workers)
        sampler = asyncio.create_task(usage.run())
        start = time.monotonic()
        try:
            for i in range(len(bank.FLOWS)):
                observer = trace
                if args.dialogue in ("edge","start") and i==0:
                    observer = turn_audit.Edge if args.dialogue=="edge" else turn_audit.Start
                r,log = await measure(client,g,cfg,source,i,fault if i==1 else None,bank,sid,observer)
                if log:
                    report["fault"] = log
                sha.update(bytes.fromhex(r["pcm"]+r["opus"]))
                results.append(r)
                rows.extend(r["rows"])
                failed |= r["frames"]!=r["received"] or r["decoded"]!=r["frames"] or not r["confirmed"]
        finally:
            sampler.cancel()
            await asyncio.gather(sampler,return_exceptions=True)
            usage.sample()
        if sha.hexdigest()!=pin:
            raise RuntimeError("different input")
        report.update(wall_ms=elapsed(start),sample_mib=round(usage.peak,2),cpu_s=round(usage.cpu,3),
                      frames=sum(r["frames"] for r in results),received=sum(r["received"] for r in results),
                      decoded=sum(r["decoded"] for r in results),inputs=pin,total=aggregate(rows,sid))
        if args.dialogue:
            report["turns"] = turn_audit.breakdown(results)
            if args.dialogue in ("edge","start"):
                stage,target = ("playback_off",60) if args.dialogue=="edge" else ("playback_on",45)
                actual = next((r[2] for r in results[0]["edges"] if r[0]==stage),None)
                report["aligned"] = target==actual
                failed |= not report["aligned"]
    report["workers"] = {k:w.report() for k,w in workers.items()}
    if any(w.reaped!=w.starts or w.proc is not None for w in workers.values()):
        raise RuntimeError("worker not reaped")
    failed |= any(not(r["exact"] and r["raw_address_ok"] and r["ok"] and r["effective"])
                  or r["source_miss"] or r["source_false"] or r["by_source"]!=r["ack"]
                  or r["by_source"]!=r["stops"] or r["effects"] for r in rows)
    failed |= any(w.failures!=int(k==fault) or w.refused for k,w in workers.items())
    report["strict"] = not failed
    print(json.dumps(report,sort_keys=True))
    if failed:
        raise SystemExit("speech quality check failed")


if __name__=="__main__":
    parser = clock.audit.arguments()
    parser.add_argument("--mode",required=True,choices=("thread","isolated","asr","stream","natural"))
    parser.add_argument("--dialogue",choices=("original","fresh","edge","start"))
    parser.add_argument("--compact-tail",action="store_true")
    parser.add_argument("--guard-bank")
    parser.add_argument("--guard-digest")
    for option in ("ctc-offline","ctc-stream","open-zh","vits"):
        parser.add_argument("--"+option,type=Path,required=True)
    asyncio.run(evaluate(parser.parse_args()))
