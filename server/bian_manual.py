"""One explicit desktop preparation, one simulated pulse. No speech or model API."""

import asyncio
from collections import deque
import time
import uuid

DIRECTIONS = {"forward": (1, 1), "backward": (-1, -1),
              "turn_left": (-1, 1), "turn_right": (1, -1)}


def failed(reason, uncertain=False):
    return dict(ok=False, outcome="unknown" if uncertain else "refused", reason=reason)


class BoardControl:
    def __init__(self, voice, clock=time.monotonic):
        self.clock = clock
        self.events = deque(maxlen=64)
        self.stopping = 0
        self.voice = voice
        self.mode = None
        self.seq = self.generation = 0
        self.pending = {}
        self.ticket = None
        self.busy = False

    def negotiate(self, mode):
        if mode in ("sim-v1", "stop-v1"):
            self.mode = mode if self.voice.g.cfg.get("manual_sim") is True else "stop-v1"
        return self.mode

    def receive(self, msg):
        if msg.get("session_id") != self.voice.session or type(msg.get("seq")) is not int:
            return
        future = self.pending.get(msg["seq"])
        if future and not future.done():
            future.set_result(msg)
        else:
            self.events.append(dict(seq=msg["seq"], phase="orphan"))

    def invalidate(self):
        self.generation += 1
        self.ticket = None
        for future in self.pending.values():
            if not future.done():
                future.set_result({})

    async def frame(self, op, action="", fence=0, *, requested=None):
        self.seq += 1
        seq = self.seq
        result = self.pending[seq] = asyncio.get_running_loop().create_future()
        # Charge scheduler delay to the original receipt budget. A late
        # stop is still sent once, but never acknowledged as timely.
        start = self.clock() if requested is None else requested
        phase = "cancelled"
        trace = getattr(self.voice,"trace",None) if op=="stop" else None
        try:
            remaining = .25 - (self.clock() - start)
            async with asyncio.timeout(remaining if remaining > 0 else .25):
                if trace:
                    trace.add("stop_send", self.voice.rx_frames)
                await self.voice.send("manual", op=op, action=action, fence=fence, seq=seq)
                if trace:
                    trace.add("stop_sent", self.voice.rx_frames)
                if requested is not None and self.clock() - start >= .25:
                    phase = "late"
                    return None, phase
                ack = await result
                # A starved event loop may schedule an already-ready future before its timer.
                if self.clock() - start >= .25:
                    phase = "late"
                elif not ack:
                    phase = "invalidated"
                elif ack.get("ok") is False:
                    phase = "rejected"
                elif (ack.get("ok") is True and type(ack.get("fence")) is int
                      and 0 <= ack["fence"] <= 0xffffffff
                      and (op not in ("arm", "pulse") or ack["fence"] == fence)
                      and all(type(ack.get(k)) is int for k in ("left", "right"))
                      and (ack["left"], ack["right"]) == (DIRECTIONS[action] if op == "pulse" else (0, 0))):
                    phase = "confirmed"
                    return ack, phase
                else:
                    phase = "invalid_ack"
        except TimeoutError:
            phase = "timeout"
        except (OSError, RuntimeError):
            phase = "disconnect"
        finally:
            if trace:
                trace.add("ack_ok" if phase=="confirmed" else "ack_unknown",self.voice.rx_frames)
            self.pending.pop(seq, None)
            elapsed = round((self.clock() - start) * 1000)
            self.events.append(dict(op=op, seq=seq, phase=phase, elapsed_ms=elapsed))
        return None, phase

    async def stop(self, *, requested=None):
        self.invalidate()
        self.stopping += 1
        try:
            ack, phase = await self.frame("stop", requested=requested) if self.mode else (None, "unavailable")
            return dict(ok=True, revoked=True) if ack else failed(phase, True)
        finally:
            self.stopping -= 1

    async def handle(self, ws, msg):
        op = msg.get("op")
        if op == "stop":
            return await self.stop()
        g = self.voice.g
        if self.busy or self.stopping or self.voice.stops:
            return failed("busy")
        if (self.mode != "sim-v1" or msg.get("device") != g.alias
                or ws is not g.link.socket or ws.closed or self.voice is not g.active):
            return failed("unavailable")
        now = time.time()
        if type(msg.get("expires")) not in (float, int) or not now < msg["expires"] <= now + 1:
            return failed("expired")
        until = self.clock() + (msg["expires"] - now)
        generation = self.generation
        self.busy = True

        def invalid():
            if (generation != self.generation or ws is not g.link.socket or ws.closed
                    or g.active is not self.voice or not self.voice.valid()):
                return "invalidated"
            if (time.time() >= msg["expires"] or self.clock() >= until
                    or (op == "pulse" and ticket and self.clock() >= ticket[2])):
                return "expired"

        try:
            ticket, self.ticket = self.ticket, None
            sent = False
            reason = invalid()
            if not reason and op == "prepare":
                ack, reason = await self.frame("prepare")
                if ack and not (reason := invalid()):
                    key = uuid.uuid4().hex
                    self.ticket = (key, ws, self.clock() + 2.8, ack["fence"])
                    return dict(ok=True, ticket=key, mode="sim-v1")
            elif not reason and (not ticket or op != "pulse" or msg.get("ticket") != ticket[0]
                                 or ws is not ticket[1] or msg.get("action") not in DIRECTIONS):
                reason = "ticket"
            elif not reason:
                action, fence = msg["action"], ticket[3]
                ack, reason = await self.frame("arm", action, fence)
                if ack and not (reason := invalid()):
                    sent = True
                    ack, reason = await self.frame("pulse", action, fence)
                    if ack and not (reason := invalid()):
                        return dict(ok=True, mode="sim-v1", left=ack["left"], right=ack["right"])
            if generation == self.generation:
                await self.stop()
            return failed(reason, sent and reason != "rejected")
        finally:
            self.busy = False


class DesktopControl:
    def __init__(self, hub, enabled, clock=time.monotonic):
        self.clock = clock
        self.hub = hub
        self.enabled = enabled
        self.socket = self.ticket = None
        self.pending = {}
        self.generation = 0

    def invalidate(self):
        self.ticket = None
        self.generation += 1
        for future in self.pending.values():
            if not future.done():
                future.set_result({})

    def receive(self, msg):
        future = self.pending.get(msg["id"])
        if future and not future.done():
            future.set_result(msg["manual_result"])

    async def call(self, data):
        op = data["op"]
        s = self.hub.session
        device, epoch = s.prefs["paired"], s.epoch
        ticket = self.ticket
        if op == "stop":
            self.invalidate()
        elif not self.enabled or not device:
            return failed("disabled")
        elif op == "pulse":
            self.ticket = None
            if (not ticket or ticket != (data.get("ticket"), epoch)
                    or data.get("action") not in DIRECTIONS or set(data) != {"op", "action", "ticket"}):
                return failed("ticket")
        elif data != {"op": "prepare"}:
            return failed("invalid")
        else:
            self.invalidate()
        generation = self.generation
        ws = self.socket
        if not ws or ws.closed:
            return failed("bridge", op == "stop")
        ident = uuid.uuid4().hex
        result = self.pending[ident] = asyncio.get_running_loop().create_future()
        timing = getattr(self.hub,"timing",None)
        started = self.clock()
        deadline = started + .8
        reason = "invalidated"
        uncertain = op != "prepare"
        try:
            async with asyncio.timeout(.85):
                await ws.send_json(dict(data, id=ident, manual=True, device=device, expires=time.time()+.8))
                reply = await result
                if self.clock() >= deadline:
                    reason = "late"
                elif generation == self.generation and ws is self.socket and s.epoch == epoch:
                    if op == "stop":
                        # Only the exact paired acknowledgement is affirmative.
                        # Never treat a truthy field or conflicting status as revocation.
                        if (isinstance(reply,dict) and set(reply)=={"ok","revoked"}
                                and reply["ok"] is True and reply["revoked"] is True):
                            return reply
                        return failed("invalid_ack" if reply else "unavailable", True)
                    if reply.get("ok") is True and reply.get("mode") == "sim-v1":
                        if op == "prepare":
                            self.ticket = (reply["ticket"], epoch)
                        return reply
                    if reply.get("outcome") in ("refused", "unknown"):
                        reason = reply.get("reason", "unavailable")
                        uncertain = reply["outcome"] == "unknown"
        except TimeoutError:
            reason = "bridge_timeout"
        except (OSError, RuntimeError):
            reason = "disconnect"
        finally:
            if timing:
                timing.control.append(round((self.clock()-started)*1000,3))
            self.pending.pop(ident, None)
        if op != "stop" and generation == self.generation:
            await self.call({"op": "stop"})
        return failed(reason, uncertain)
