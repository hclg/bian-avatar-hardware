"""Stage evidence for the two pinned synthetic dialogues. No user input or free text output."""
import bisect
import hashlib
from pathlib import Path
import time
from unittest.mock import patch

import clock_eval as clock
import turn_cases
from bian_phase import origin

LABELS = "ab172a16103108c0dc71f43a9458a7573ec0ca41bc54ed32524b15e7c75eb02c"
INPUTS = "a4d2cbb74237c368c283537d24c436355898077c7804fb6a27d2bb28f8a81862"


def fresh():
    if hashlib.sha256(Path(turn_cases.__file__).read_bytes().replace(b"\r\n",b"\n")).hexdigest()!=LABELS:
        raise ValueError("changed independent cases")
    return turn_cases,turn_cases.SID,INPUTS


class Turns(clock.Clock):
    def install(self,peer,stack):
        super().install(peer,stack)
        gateway = clock.audit.bian_gateway
        original,route,receive = peer.process,gateway.route,peer.receive_audio
        self.routes,self.frames = {},[]
        async def observe(*a,**kw):
            first = origin.get()
            now = time.monotonic()
            row = self.routes[first] = dict(entry=now,until=kw['read'].until)
            monitor = a[6] if len(a)>6 else kw.get("monitor")
            row["input_ms"] = len(a[0] if a else kw["audio"]) // 32
            try:
                return await original(*a,**kw)
            finally:
                row["window_after"] = peer.read_until>time.monotonic()
                row["incomplete"] = bool(monitor and monitor.incomplete)
                if monitor and monitor.window:
                    row["keyword_ms"] = monitor.window.size // 32
                    row["keyword_cancelled"] = monitor.window.job.cancelled()

        def decision(text,**kw):
            result = route(text,**kw)
            row = self.routes.get(origin.get())
            if row is not None:
                now = time.monotonic()
                row.update(reason=result.reason,wake=bool(kw.get("wake")),
                           route_ms=round((now-row["entry"])*1000),
                           remaining_ms=round((row["until"]-now)*1000) if row["until"] else None)
            return result

        def audio(payload,segment,playback=None):
            self.frames.append((peer.rx_frames,segment is peer.barge,peer.playing))
            return receive(payload,segment,playback)

        for obj,key,fn in ((peer,"process",observe),(gateway,"route",decision),(peer,"receive_audio",audio)):
            stack.enter_context(patch.object(obj,key,fn))

    def finish(self,rows,start):
        super().finish(rows,start)
        def owner(n):
            return max(0,bisect.bisect_right(self.bounds,n*60-1)-1)
        for i,row in enumerate(rows):
            actual = [f for f in self.frames if owner(f[0])==i]
            row["rx"] = len(actual)
            row["tail"] = sum(overlap and not playing for _,overlap,playing in actual)
            row["ordinary"] = [n for n,is_barge,_ in actual if not is_barge]
            row["ordinary"] = row["ordinary"][:1]+row["ordinary"][-1:]
            row["origins"] = []
        for first,entry in self.routes.items():
            if not first:
                raise ValueError("unknown process origin")
            rows[owner(first)]["origins"].append(dict(first=first,
                **{k:v for k,v in entry.items() if k not in ("entry","until")}))
        self.edges = [[stage,first,packet,round((self.peer.trace.start*1e-9+us*1e-6-start)*1000)]
                      for us,stage,first,packet in self.peer.trace.report()["events"]
                      if stage.startswith("read_") or stage in {"onset","overlap","edge","playback_on","playback_off",
                                   "cancel_playback","cut_sent","normal_start","normal_done"}]


def breakdown(results):
    records = []
    for result in results:
        for r in result["rows"]:
            # Output only numeric evidence and closed routing/status classes. Ground
            # truth, model strings, playback contents and device values stay local.
            records.append({k:r[k] for k in ("flow","index","goal","rx","ordinary","barge_frames",
                            "playback_frames","tail","events","origins","exact","raw_address_ok",
                            "named","named_hit","status","reads","packets","ok","false_reply",
                            "stops","miss","false_stop","effects")})
    groups = {}
    for goal in ("greeting","status","brake","ignore"):
        group = [r for r in records if r["goal"]==goal]
        groups[goal] = dict(n=len(group),turn=sum(r["events"]==1 for r in group),
            origin=sum(len(r["origins"])==1 for r in group),
            exact=sum(r["exact"] for r in group),address=sum(r["raw_address_ok"] for r in group),
            query=sum(r["reads"] for r in group),
            verified=sum(r["reads"]==1 and r["status"]=="verified" for r in group),
            audible=sum(r["packets"]>0 for r in group),correct=sum(r["ok"] for r in group))
    return dict(groups=groups,records=records,edges=[result["edges"] for result in results])


class Edge(Turns):
    """Counterfactual in the original dialogue only. Hold the first TTS-end
    control through packet 60. Never change audio, timing of inputs or decisions.
    """
    def install(self,peer,stack):
        import asyncio
        super().install(peer,stack)
        ready = asyncio.Event()
        receive,send = peer.receive_audio,peer.send
        def observe(*a,**kw):
            value = receive(*a,**kw)
            if peer.rx_frames>=60:
                ready.set()
            return value
        async def barrier(kind,**fields):
            if kind=="tts" and fields["state"]=="stop" and not ready.is_set():
                await asyncio.wait_for(ready.wait(),4)
            return await send(kind,**fields)
        stack.enter_context(patch.object(peer,"receive_audio",observe))
        stack.enter_context(patch.object(peer,"send",barrier))


class Start(Turns):
    """Same first response start, free-running output packets. Record late admission."""
    def install(self,peer,stack):
        import asyncio
        super().install(peer,stack)
        ready = asyncio.Event()
        receive,render = peer.receive_audio,peer.g.providers.synthesize
        def observe(*a,**kw):
            value = receive(*a,**kw)
            if peer.rx_frames>=45:
                ready.set()
            return value
        async def delay(*a,**kw):
            pcm = await render(*a,**kw)
            if not ready.is_set():
                await asyncio.wait_for(ready.wait(),4)
            return pcm
        stack.enter_context(patch.object(peer,"receive_audio",observe))
        stack.enter_context(patch.object(peer.g.providers,"synthesize",delay))
