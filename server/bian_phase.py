"""Optional, volatile voice diagnostics. Never store client/session IDs, audio or text."""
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
""".split())


class Timeline:
    """One WS connection. Frame numbers are local counters and 0 denotes no known origin."""
    def __init__(self, clock=time.monotonic_ns):
        self.clock = clock
        self.start = clock()
        self.events = deque(maxlen=8192)
        self.total = 0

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
                    dropped=max(0,self.total-len(events)),events=events)
