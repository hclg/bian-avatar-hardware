"""Optional, volatile voice diagnostics. Never store client/session IDs, audio or text."""
import asyncio
from math import ceil
from threading import Lock
from collections import deque
from contextvars import ContextVar
import time

if __name__=="__main__" and __package__ is None:
    import sys
    from pathlib import Path
    sys.path.insert(0,str(Path(__file__).resolve().parent))
from bian_decoder import KINDS, PASSES

origin = ContextVar("first_voiced_frame", default=0)
TRIGGERS = frozenset("via_"+name for name in (
    "primary","named_brake","natural","barge_primary","keyword","stream","manual_pause",
    "weak","open_zh","ctc_stream","ctc_offline","spectral","residual"))
STAGES = TRIGGERS | frozenset("""
listen abort rx decoded onset overlap edge queued stream finish
echo_missing echo_stale echo_near echo_mixed echo_dominant echo_error
natural_wait natural_enter natural_done primary_start primary_done
guard_submit guard_start guard_done guard_reject playback_on playback_off
read_open read_follow read_unbound read_expired read_changed read_overlap
read_sent read_verified read_unavailable read_stale read_complete
cancel_playback cut_sent stop_request stop_send stop_sent ack_ok ack_unknown
stop_stale normal_start normal_done play_view view_reject view_stop
natural_stop natural_reject natural_silence natural_error natural_retired
""".split())


def distribution(samples):
    ordered = sorted(samples)
    n = len(ordered)
    if not n:
        return dict(n=0)
    return dict(n=n,p50=ordered[ceil(n*.5)-1],p95=ordered[ceil(n*.95)-1],worst=ordered[-1])


class LoopProbe:
    """Local timer delay. No polling of system processes, persisted IDs or network I/O."""
    def __init__(self):
        self.values = deque(maxlen=8192)
        self.timer = None

    def start(self):
        loop = asyncio.get_running_loop()
        def tick(due):
            now = loop.time()
            self.values.append(round(max(0,now-due)*1000,3))
            self.timer = loop.call_at(now+.02,tick,now+.02)
        self.timer = loop.call_later(.02,tick,loop.time()+.02)
        return self

    __enter__ = start

    def close(self):
        if self.timer:
            self.timer.cancel()

    def __exit__(self,*args):
        self.close()

    def report(self):
        return distribution(self.values)


class HubProbe:
    """Independent Hub intervals, rolling window since the last connection."""
    def __init__(self):
        self.loop = LoopProbe()
        self.dispatch = deque(maxlen=512)
        self.control = deque(maxlen=512)
        self.depth = 0

    def report(self):
        return dict(loop=self.loop.report(), dispatch=distribution(self.dispatch),
                    control=distribution(self.control), max_pending=self.depth,
                    physical_stop_verified=False)


class Timeline:
    """One WS connection. Frame numbers are local counters and 0 denotes no known origin."""
    def __init__(self, clock=time.monotonic_ns):
        self.lock = Lock()
        self.clock = clock
        self.start = clock()
        self.events = deque(maxlen=8192)
        self.total = 0
        self.loop = LoopProbe()
        self.depth = 0
        self.compute = deque(maxlen=512)
        self.locks = deque(maxlen=2048)
        self.lock_count = 0

    def add(self, stage, frame=0, turn=None):
        turn = origin.get() if turn is None else turn
        # No free-form metadata. Recording must never throw into a brake path.
        if (type(stage) is not str or stage not in STAGES or type(frame) is not int
                or type(turn) is not int or min(turn,frame)<0):
            return
        with self.lock:
            self.total += 1
            self.events.append(((self.clock()-self.start)//1000,stage,turn,frame))

    def decoder(self, sample):
        # No text, persistent ids or native thread handles. Only internal passes.
        if (len(sample)!=12 or sample[0] not in KINDS or sample[1] not in PASSES
                or sample[3] not in PASSES|{"free"}
                or any(type(n) is not int or n<0 for i,n in enumerate(sample) if i not in (0,1,3))):
            return
        with self.lock:
            self.lock_count += 1
            self.locks.append(sample)

    def cpu(self, first, us):
        if type(first) is int and type(us) is int and first>0 and us>=0:
            with self.lock:
                self.compute.append((first,us))

    def report(self):
        with self.lock:
            events = list(self.events)
            total = self.total
            compute = list(self.compute)
            locks = list(self.locks)
            lost = self.lock_count-len(locks)
        return dict(columns=["us","stage","first_voiced_frame","frame"],
                    dropped=max(0,total-len(events)),events=events,
                    loop=self.loop.report(),max_pending=self.depth,compute=compute,
                    locks=locks,lock_dropped=lost)


def count(value):
    if type(value) is not int or not 0<=value<2**63:
        raise ValueError("bad counter")
    return value


def summary(values):
    n = count(values["n"])
    out = dict(n=n)
    if n:
        prior = 0
        for key in ("p50","p95","worst"):
            value = values[key]
            if type(value) not in (int,float) or not prior<=value<2**63:
                raise ValueError("bad interval")
            prior = out[key] = value
    if values.keys()!=out.keys():
        raise ValueError("unexpected metric")
    return out


def hub_report(data):
    expected = {"loop","dispatch","control","max_pending","physical_stop_verified"}
    if data.keys()!=expected or data["physical_stop_verified"] is not False:
        raise ValueError("not a Hub diagnostic")
    return dict(ms={k:summary(data[k]) for k in ("loop","dispatch","control")},
                max_pending=count(data["max_pending"]),physical_stop_verified=False)


def decoder_summary(report):
    data = report.get("locks",[])
    if (report.get("lock_dropped",0)!=0 or not isinstance(data,list) or len(data)>2048):
        raise ValueError("truncated decoder window")
    holds = {}
    for kind,stage,first,owner,other,depth,wait,overlap,wall,cpu,inspect,offset in data:
        if (kind not in KINDS or stage not in PASSES or owner not in PASSES|{"free"}
                or any(type(n) is not int or not 0<=n<2**63
                       for n in (first,other,depth,wait,overlap,wall,cpu,inspect,offset))
                or overlap>wait or (owner=="free" and (overlap or other))):
            raise ValueError("bad decoder sample")
        group = holds.setdefault(f"{kind}/{stage}/{owner}",{})
        for key,value in (("wait",wait),("initial_holder",overlap),("hold",wall),
                          ("thread_cpu",cpu),("inspect",inspect)):
            group.setdefault(key,[]).append(value/1000)
    return {label:{k:distribution(v) for k,v in metrics.items()} for label,metrics in holds.items()}


def aggregate(report):
    """Accept only the numeric and enum schema. No inference, files, auth or outbound I/O."""
    from collections import Counter
    events = report.get("events")
    if (report.get("columns")!=["us","stage","first_voiced_frame","frame"]
            or report.get("dropped")!=0 or not isinstance(events,list) or len(events)>8192):
        raise ValueError("missing or truncated window")
    observed,turns = Counter(),{}
    last = 0
    for stamp,stage,first,frame in events:
        if (stage not in STAGES or any(type(v) is not int or not 0<=v<2**63 for v in (stamp,first,frame))
                or first>frame or stamp<last):
            raise ValueError("invalid event")
        last = stamp
        if first or stage in ("listen","abort","rx","decoded","stop_request"):
            observed[stage] += 1
        if first:
            row = turns.setdefault(first,{})
            if stage in TRIGGERS|{"stop_request","ack_ok","ack_unknown"} and stage in row:
                raise ValueError("duplicate response")
            row.setdefault(stage,stamp)
    intervals = {}
    for key,begin,end in (
        ("segment","voice","edge"),("monitor_queue","queued","finish"),
        ("executor","guard_submit","guard_start"),("lock","natural_wait","natural_enter"),
        ("natural","natural_enter","natural_done"),("normal","normal_start","normal_done"),("playback_cancel","cancel_playback","cut_sent"),
        ("read_response","read_sent","read_verified"),("read_playback","read_verified","read_complete"),
        ("endpoint_to_request","edge","stop_request"),("voice_to_request","voice","stop_request"),
        ("request_to_write","stop_request","stop_sent"),("request_to_ack","stop_request","ack_ok"),
        ("voice_to_ack","voice","ack_ok")):
        samples = []
        for row in turns.values():
            row["voice"] = row.get("onset",row.get("overlap"))
            if row.get(begin) is not None and end in row and row[end]>=row[begin]:
                samples.append(round((row[end]-row[begin])/1000,3))
        intervals[key] = distribution(samples)
    for row in turns.values():
        sources = TRIGGERS.intersection(row)
        if len(sources)>1 or sources and "stop_request" not in row:
            raise ValueError("inconsistent stop source")
        if (("ack_ok" in row or "ack_unknown" in row) and "stop_request" not in row
                or "ack_unknown" in row and row["ack_unknown"]<row["stop_request"]
                or "ack_ok" in row and ("ack_unknown" in row or row["ack_ok"]<row["stop_request"])):
            raise ValueError("unmatched receipt")
    if "loop" in report:
        intervals["loop"] = summary(report["loop"])
    compute = report.get("compute",[])
    if not isinstance(compute,list) or len(compute)>512:
        raise ValueError("invalid CPU window")
    samples = []
    for first,us in compute:
        if not count(first):
            raise ValueError("unknown CPU origin")
        samples.append(count(us)/1000)
    intervals["natural_cpu"] = distribution(samples)
    return dict(counts=dict(observed),ms=intervals,max_pending=count(report.get("max_pending",0)),
                decoder_ms=decoder_summary(report),
                unconfirmed=observed["stop_request"]-observed["ack_ok"],
                physical_stop_verified=False)


if __name__=="__main__":
    import json
    import sys
    try:
        data = sys.stdin.buffer.read(1048577)
        if len(data)>1048576:
            raise ValueError()
        if sys.argv[1:] not in ([],["--hub"]):
            raise ValueError()
        payload = json.loads(data)
        result = hub_report(payload) if sys.argv[1:] else aggregate(payload["timing"])
        print(json.dumps(result,sort_keys=True))
    except (KeyError,TypeError,ValueError,AttributeError,RecursionError):
        raise SystemExit("Missing, truncated or invalid timing snapshot")
