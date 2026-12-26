"""Pure synthetic WS crossover. The labels never enter the server or segmenter."""
import asyncio
import bisect
import hashlib
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer
import flow_eval as flow
import phase_cases
from flow_compare import digest
from native_probe import audit, settings

HELD = "21c164553999d5d31dc10104264b0daca778fe4637efc786117c9ec088a37027"


class Observer:
    """Inject only sender or playback delays, never transcripts, cues, status or grants."""
    def __init__(self,bounds,scenario):
        self.bounds = bounds
        self.scenario = scenario
        self.sent = []

    def install(self,peer,stack):
        self.peer = peer
        say = peer.say
        async def playback(*args,**kwargs):
            if self.scenario=="off":
                return
            if self.scenario=="shift":
                await asyncio.sleep(.40)
            await say(*args,**kwargs)
        if self.scenario in ("off","shift"):
            stack.enter_context(patch.object(peer,"say",playback))

    async def produce(self,j,due):
        # Fixed counterfactual. The historical log has a maximum but no packet index.
        if self.scenario=="stall" and j==self.bounds[-1]//60:
            await asyncio.sleep(3.815)
        self.sent.append(time.monotonic())

    def finish(self,rows,start):
        report = self.peer.trace.report()
        if report["dropped"]:
            raise ValueError("trace overrun")
        def owner(frame):
            if not 0<frame<=len(getattr(self, "wire_skew",self.sent)):
                raise ValueError("unknown audio origin")
            return max(0,bisect.bisect_right(self.bounds,frame*60-1)-1)
        for row in rows:
            row.update(stages=[],by_source=0,ack=0,send_late_ms=0,wire_ms=0,decode_ms=0)
        arrived = {}
        for us,stage,first,packet in report["events"]:
            t = self.peer.trace.start*1e-9+us*1e-6
            if stage in ("rx","decoded"):
                row = rows[owner(packet)]
                if stage=="rx":
                    arrived[packet]=t
                    if hasattr(self, "wire_skew"):
                        # No clock subtraction across processes. These are local
                        # offsets from the device's own reference schedule.
                        row["wire_ms"] = None
                        row["send_late_ms"] = max(row["send_late_ms"],self.wire_skew[packet-1])
                        continue
                    sent = self.sent[packet-1]
                    row["send_late_ms"]=max(row["send_late_ms"],round((sent-start-.06*packet)*1000))
                    row["wire_ms"]=max(row["wire_ms"],round((t-sent)*1000,2))
                else:
                    row["decode_ms"]=max(row["decode_ms"],round((t-arrived[packet])*1000,2))
                continue
            if not first:
                if stage in ("stop_request","stop_send","ack_ok","ack_unknown"):
                    raise ValueError("unattributed stop")
                continue
            row = rows[owner(first)]
            elapsed = round((t-start)*1000-self.bounds[row["index"]],2)
            row["stages"].append([stage,first,packet,elapsed])
            if stage=="stop_request":
                row["by_source"]+=1
                row["request_ms"]=elapsed
                row["arrival_index"]=owner(packet)
            if stage=="ack_ok":
                row["ack"]+=1
                row["ack_ms"]=elapsed
        for row in rows:
            row["source_miss"]=row["expected_stop"] and not row["by_source"]
            row["source_false"]=not row["expected_stop"] and bool(row["by_source"])
        if (sum(r["by_source"] for r in rows)!=self.peer.brake_requests
                or sum(r["ack"] for r in rows)!=self.peer.brake_acks):
            raise ValueError("trace missing requests or acknowledgements")


async def trial(args):
    for module,expected in ((flow.held,flow.PIN),(phase_cases,HELD)):
        if hashlib.sha256(Path(module.__file__).read_bytes().replace(b"\r\n",b"\n")).hexdigest()!=expected:
            raise ValueError("changed fixtures")
    started = time.monotonic()
    cfg = settings(args)
    cfg["voice_timing"] = True
    if args.barge_primary:
        cfg["asr"]["barge_primary"] = True
    gateway = audit.bian_gateway.Gateway(cfg)
    if gateway.providers.budget.limit or cfg.get("text_input") or not gateway.providers.guard:
        raise ValueError("local synthetic only")
    ready = round(time.monotonic()-started,2)
    source = audit.Source(args.vits)
    failed = False
    async with (TestClient(TestServer(gateway.application("voice"),host="127.0.0.1")) as client,
                audit.status_peer.paired(client,gateway)):
        for scenario in args.runs:
            bank = phase_cases if scenario=="held" else flow.held
            results = []
            for sid in bank.VOICES:
                for number,items in enumerate(bank.FLOWS):
                    if scenario not in ("full","held") and number!=1:
                        continue
                    if scenario=="stall" and sid!=128:
                        continue
                    pcm,bounds = flow.waveform(source,sid,items,bank)
                    observer = Observer(bounds,scenario)
                    before,cpu = time.monotonic(),time.process_time()
                    record = await flow.measure(client,gateway,cfg,pcm,bounds,items,sid,number,observer)
                    record.update(scenario=scenario,barge_primary=args.barge_primary,ready_s=ready,
                                  cpu_s=round(time.process_time()-cpu,2),wall_s=round(time.monotonic()-before,2))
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
            if scenario=="full":
                digest("flow",results,("pcm","opus"))
            if scenario=="held":
                digest("phase",results,("pcm","opus"))
    if args.strict and failed:
        raise SystemExit("phase quality check failed")


if __name__=="__main__":
    parser = audit.arguments()
    audit.ctc_options(parser)
    parser.add_argument("--vits",required=True,type=Path)
    parser.add_argument("--barge-primary",action="store_true")
    parser.add_argument("--runs",nargs="+",choices=("full","held","brakes","off","shift","stall"),
                        default=["full","held"])
    asyncio.run(trial(parser.parse_args()))
