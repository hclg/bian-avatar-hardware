"""Reproduce PHASES on one loop or with a separate pacer, device, Hub and gateway."""
import asyncio
import hashlib
import json
from pathlib import Path
import sys
import time
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer
import phase_eval as phase
from phase_eval import flow, audit, settings, phase_cases
from bian_acoustic import Monitor
from bian_spot import Buffered
import clock_peers


class Clock(phase.Observer):
    def install(self,peer,stack):
        super().install(peer,stack)
        self.control = []
        original = peer.send
        async def send(kind,**fields):
            if kind=="manual":
                self.control.append([fields["seq"],peer.rx_frames])
            return await original(kind,**fields)
        stack.enter_context(patch.object(peer,"send",send))
        if self.scenario=="busy":
            # Contention control, not a substitute verdict. Hold the real lock
            # used by ordinary utterance processing before it can run.
            finish = Buffered.finish
            def busy(normal):
                with normal.model.lock.hold("pressure",normal.trace,normal.first):
                    time.sleep(2.25)
                return finish(normal)
            stack.enter_context(patch.object(Buffered,"finish",busy))
        if self.scenario=="slow":
            natural = Monitor.natural
            def delay(monitor,pcm):
                time.sleep(2.25)
                return natural(monitor,pcm)
            stack.enter_context(patch.object(Monitor,"natural",delay))

    def gateway(self,start):
        snap = self.peer.trace.report()
        rx = [round((self.peer.trace.start*1e-9-start)*1000+us/1000-frame*60,3)
              for us,stage,_,frame in snap["events"] if stage=="rx"]
        if snap["lock_dropped"]:
            raise ValueError("truncated lock audit")
        return dict(locks=snap["locks"],loop=snap["loop"],queue=snap["max_pending"],control=self.control,
                    compute=snap["compute"],rx_offset=rx,active=len(self.peer.scans))

    def finish(self,rows,start):
        super().finish(rows,start)
        self.stats = self.gateway(start)
        if self.sent:
            self.wire_skew = [round((t-start)*1000-n*60,3) for n,t in enumerate(self.sent,1)]


def exercise(model, pcm, done):
    # One ordinary worker, no artificial sleep in the model, no routing, no grants.
    passes = 0
    begin = time.thread_time()
    while not done.is_set():
        stream = model.stream()
        stream.feed(pcm)
        stream.finish()
        passes += 1
    return dict(passes=passes,cpu_s=round(time.thread_time()-begin,3))


def endurance(cycles):
    return ["focus"]+["ordinary","quiet","late","ordinary"]*cycles+["focus"]


async def run(args):
    for module,expected in ((flow.held,flow.PIN),(phase_cases,phase.HELD)):
        if hashlib.sha256(Path(module.__file__).read_bytes().replace(b"\r\n",b"\n")).hexdigest()!=expected:
            raise ValueError("changed fixtures")
    begin = time.monotonic()
    cfg = settings(args)
    cfg["voice_timing"] = True
    cfg["asr"]["barge_primary"] = True
    if args.isolated_stop:
        cfg["asr"]["isolated_stop"] = True
    gateway = audit.bian_gateway.Gateway(cfg)
    if gateway.providers.budget.limit or cfg.get("text_input") or not gateway.providers.guard:
        raise ValueError("offline only")
    ready = clock_peers.elapsed(begin)
    source = audit.Source(args.vits)
    failed = False
    session = 0
    split = args.layout=="split"
    pairing = clock_peers.paired if split else audit.status_peer.paired
    async with (TestClient(TestServer(gateway.application("voice"),host="127.0.0.1")) as client,
                pairing(client,gateway) as hub):
        load = source.audio(flow.held.FLOWS[2][0].text,14) if args.cycles else None
        for scenario in endurance(args.cycles) if args.cycles else args.runs:
            bank = phase_cases if scenario=="held" else flow.held
            results = []
            for sid in bank.VOICES:
                for i,items in enumerate(bank.FLOWS):
                    if scenario not in ("full","held") and (sid,i)!=(76,2 if scenario=="quiet" else 1):
                        continue
                    pcm,bounds = flow.waveform(source,sid,items,bank)
                    observer = Clock(bounds,scenario)
                    wire = clock_peers.Split(observer,scenario) if split else None
                    before,cpu = time.monotonic(),time.process_time()
                    if args.cycles and scenario!="focus":
                        done = threading.Event()
                        with ThreadPoolExecutor(max_workers=1) as pool:
                            worker = pool.submit(exercise,gateway.providers.recognizer,load,done)
                            try:
                                record = await flow.measure(client,gateway,cfg,pcm,bounds,items,sid,i,observer,wire)
                            finally:
                                done.set()
                            record["load"] = await asyncio.wrap_future(worker)
                    else:
                        record = await flow.measure(client,gateway,cfg,pcm,bounds,items,sid,i,observer,wire)
                    session += 1
                    record.update(scenario=scenario,layout=args.layout,session=session,barge_primary=True,
                                  isolated_stop=args.isolated_stop,
                                  ready_ms=ready,gateway=observer.stats,cpu_s=round(time.process_time()-cpu,2),
                                  wall_s=round(time.monotonic()-before,2))
                    if split:
                        hub.pipe.send("stats")
                        record.update(hub=await hub.receive(),source=wire.source,device=wire.result,
                                      bracket_ms=wire.bracket)
                        seqs = [seq for seq,frame in observer.control]
                        if (seqs!=[x[0] for x in wire.result["events"]] or len(set(seqs))!=len(seqs)):
                            raise ValueError("inconsistent stop sequences")
                    record["device_skew"] = observer.wire_skew
                    if sys.platform!="win32":
                        import resource
                        record["peak_mib"]=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/
                                                  (1048576 if sys.platform=="darwin" else 1024))
                    results.append(record)
                    print(json.dumps(record),flush=True)
                    failed |= (record["received"]!=record["frames"] or record["decoded"]!=record["frames"]
                               or not record["confirmed"] or any(
                                not(r["exact"] and r["raw_address_ok"] and r["ok"] and r["effective"])
                                or r["source_miss"] or r["source_false"] or r["by_source"]!=r["ack"]
                                or r["by_source"]!=r["stops"] for r in record["rows"]))
            if scenario in ("full","held"):
                phase.digest("phase" if scenario=="held" else "flow",results,("pcm","opus"))
    if args.strict and failed:
        raise SystemExit("clock quality check failed")


if __name__=="__main__":
    parser = audit.arguments()
    audit.ctc_options(parser)
    parser.add_argument("--vits",required=True,type=Path)
    parser.add_argument("--isolated-stop",action="store_true")
    parser.add_argument("--layout",choices=("shared","split"),required=True)
    parser.add_argument("--runs",nargs="+",choices=("full","held","focus","busy","slow","congest","late","off","shift"),
                        default=["full","held"])
    parser.add_argument("--cycles",type=int,choices=range(1,11),help="fixed endurance workload")
    args = parser.parse_args()
    if args.cycles and args.layout!="split":
        parser.error("endurance requires independent peers")
    if args.layout=="shared" and set(args.runs)&{"congest","late"}:
        parser.error("device faults require split")
    asyncio.run(run(args))
