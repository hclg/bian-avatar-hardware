"""Serialize each native recognizer, yielding between complete recognition passes."""
from collections import deque
from contextlib import contextmanager
from threading import Condition
import time


KINDS = frozenset(("shared","isolated","online","wake"))
PASSES = frozenset(("primary","greeting","wake","alternate","named","natural",
                    "pause","weak","partial","pressure"))


class Gate:
    """Non-preemptive. Stop waiters take the next free slot before ordinary work.

    The condition protects only the queue, never inference. No asyncio or device
    operations are permitted while holding it. The runtime has two stop workers.
    """
    def __init__(self,kind="shared"):
        if kind not in KINDS:
            raise ValueError("invalid decoder")
        self.kind = kind
        self.changed = Condition()
        self.priority = deque()
        self.normal = deque()
        self.active = None

    @contextmanager
    def hold(self,stage,trace=None,first=0,*,urgent=False,blocking=True,retired=None):
        if stage not in PASSES:
            raise ValueError("invalid decoder pass")
        line = self.priority if urgent else self.normal
        item = object()
        begin = time.monotonic_ns()
        with self.changed:
            inspected = time.monotonic_ns()
            prior = self.active
            queued = len(self.priority)+len(self.normal)
            available = blocking or not (prior or queued)
            if available:
                if len(line) >= (4 if urgent else 32):
                    raise RuntimeError("decoder queue full")
                line.append(item)
                try:
                    while True:
                        # The event loop only sets a flag. It never has to acquire
                        # a decoder condition or wait for the native owner to exit.
                        if retired is not None and retired():
                            available = False
                            break
                        if self.active is None and line[0] is item and (urgent or not self.priority):
                            break
                        self.changed.wait(.02 if retired is not None else None)
                finally:
                    line.remove(item)
                    if not available:
                        self.changed.notify_all()
                if available:
                    entered = time.monotonic_ns()
                    cpu = time.thread_time_ns()
                    # A waiting caller keeps this exact owner record even after release.
                    self.active = owner = [stage,trace,first,0]
        if not available:
            yield False
            return
        try:
            yield True
        finally:
            cpu = time.thread_time_ns()-cpu
            with self.changed:
                end = owner[3] = time.monotonic_ns()
                self.active = None
                self.changed.notify_all()
            if trace is not None:
                # Never identify another connection. The remainder of the
                # acquisition interval is NOT attributed to this initial holder.
                overlap = max(0,prior[3]-inspected) if prior else 0
                trace.decoder((self.kind,stage,first,prior[0] if prior else "free",
                               prior[2] if prior and prior[1] is trace else 0,queued,
                               (entered-begin)//1000,overlap//1000,(end-entered)//1000,cpu//1000,
                               (inspected-begin)//1000, max(0,begin-trace.start)//1000))



@contextmanager
def lease(lock,stage,trace,first,**options):
    if isinstance(lock,Gate):
        with lock.hold(stage,trace,first,**options) as acquired:
            yield acquired
    elif lock.acquire(blocking=options.get("blocking",True)):
        try:
            yield True
        finally:
            lock.release()
    else:
        yield False
