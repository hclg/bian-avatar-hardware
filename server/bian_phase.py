"""Optional, volatile voice diagnostics. Never store client/session IDs, audio or text."""
import asyncio
from math import ceil
from collections import deque
from contextvars import ContextVar
import time

origin = ContextVar("first_voiced_frame", default=0)
STAGES = frozenset("""
listen abort rx decoded onset overlap edge queued stream finish
echo_missing echo_stale echo_near echo_mixed echo_dominant echo_error
natural_wait natural_enter natural_done primary_start primary_done
guard_submit guard_start guard_done guard_reject playback_on playback_off
cancel_playback cut_sent stop_request stop_send stop_sent ack_ok ack_unknown
stop_stale normal_start normal_done play_view view_reject view_stop
natural_stop natural_reject natural_silence natural_error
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

    def __enter__(self):
        loop = asyncio.get_running_loop()
        def tick(due):
            now = loop.time()
            self.values.append(round(max(0,now-due)*1000,3))
            self.timer = loop.call_at(now+.02,tick,now+.02)
        self.timer = loop.call_later(.02,tick,loop.time()+.02)
        return self

    def __exit__(self,*args):
        if self.timer:
            self.timer.cancel()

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
        self.clock = clock
        self.start = clock()
        self.events = deque(maxlen=8192)
        self.total = 0
        self.loop = LoopProbe()
        self.depth = 0
        self.compute = deque(maxlen=512)

    def add(self, stage, frame=0, turn=None):
        turn = origin.get() if turn is None else turn
        # No free-form metadata. Recording must never throw into a brake path.
        if (type(stage) is not str or stage not in STAGES or type(frame) is not int
                or type(turn) is not int or min(turn,frame)<0):
            return
        self.total += 1
        self.events.append(((self.clock()-self.start)//1000,stage,turn,frame))

    def report(self):
        events = list(self.events)
        return dict(columns=["us","stage","first_voiced_frame","frame"],
                    dropped=max(0,self.total-len(events)),events=events,
                    loop=self.loop.report(),max_pending=self.depth,compute=list(self.compute))


def aggregate(report):
    """Accept only the numeric and enum schema. No inference, files, auth or outbound I/O."""
    from collections import Counter
    events = report.get("events")
    if (report.get("columns")!=["us","stage","first_voiced_frame","frame"]
            or report.get("dropped")!=0 or not isinstance(events,list) or len(events)>8192):
        raise ValueError("missing or truncated window")
    observed,turns = Counter(),{}
    for stamp,stage,first,frame in events:
        if (stage not in STAGES or any(type(v) is not int or not 0<=v<2**63 for v in (stamp,first,frame))
                or first>frame):
            raise ValueError("invalid event")
        if first or stage in ("listen","abort","rx","decoded"):
            observed[stage] += 1
        if first:
            row = turns.setdefault(first,{})
            if stage in {"stop_request","ack_ok","ack_unknown"} and stage in row:
                raise ValueError("duplicate response")
            row.setdefault(stage,stamp)
    intervals = {}
    for key,begin,end in (
        ("segment","voice","edge"),("monitor_queue","queued","finish"),
        ("executor","guard_submit","guard_start"),("lock","natural_wait","natural_enter"),
        ("natural","natural_enter","natural_done"),("normal","normal_start","normal_done"),("playback_cancel","cancel_playback","cut_sent"),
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
        if (("ack_ok" in row or "ack_unknown" in row) and "stop_request" not in row
                or "ack_ok" in row and ("ack_unknown" in row or row["ack_ok"]<row["stop_request"])):
            raise ValueError("unmatched receipt")
    return dict(counts=dict(observed),ms=intervals,
                unconfirmed=observed["stop_request"]-observed["ack_ok"],
                physical_stop_verified=False)


if __name__=="__main__":
    import json
    import sys
    try:
        data = sys.stdin.buffer.read(1048577)
        if len(data)>1048576:
            raise ValueError()
        print(json.dumps(aggregate(json.loads(data)["timing"]),sort_keys=True))
    except (KeyError,TypeError,ValueError,AttributeError,RecursionError):
        raise SystemExit("Missing, truncated or invalid timing snapshot")
