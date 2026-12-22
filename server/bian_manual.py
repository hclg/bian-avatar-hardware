"""One explicit desktop preparation, one simulated pulse. No speech or model API."""

import asyncio
import time
import uuid

DIRECTIONS = {"forward": (1, 1), "backward": (-1, -1),
              "turn_left": (-1, 1), "turn_right": (1, -1)}


class BoardControl:
    def __init__(self, voice):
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

    def invalidate(self):
        self.generation += 1
        self.ticket = None
        for future in self.pending.values():
            if not future.done():
                future.set_result({})

    async def frame(self, op, action="", fence=0):
        self.seq += 1
        seq = self.seq
        result = self.pending[seq] = asyncio.get_running_loop().create_future()
        try:
            async with asyncio.timeout(.25):
                await self.voice.send("manual", op=op, action=action, fence=fence, seq=seq)
                ack = await result
                if (ack.get("ok") is True and type(ack.get("fence")) is int
                        and 0 <= ack["fence"] <= 0xffffffff
                        and all(type(ack.get(k)) is int for k in ("left", "right"))
                        and (ack["left"], ack["right"]) == (DIRECTIONS[action] if op == "pulse" else (0, 0))):
                    return ack
        except (TimeoutError, OSError, RuntimeError):
            pass
        finally:
            self.pending.pop(seq, None)
        return {}

    async def stop(self):
        self.invalidate()
        confirmed = bool(self.mode and await self.frame("stop"))
        return dict(ok=confirmed, revoked=confirmed)

    async def handle(self, ws, msg):
        if msg.get("op") == "stop":
            return await self.stop()
        g = self.voice.g
        if (self.busy or self.mode != "sim-v1" or msg.get("device") != g.alias
                or ws is not g.link.socket or self.voice is not g.active
                or type(msg.get("expires")) not in (float, int)
                or not time.time() < msg["expires"] <= time.time() + 1):
            return {}
        generation = self.generation
        self.busy = True

        def live():
            return (generation == self.generation and ws is g.link.socket and not ws.closed
                    and g.active is self.voice and self.voice.valid() and time.time() < msg["expires"])
        try:
            ticket, self.ticket = self.ticket, None
            if msg["op"] == "prepare":
                ack = await self.frame("prepare")
                if ack and live():
                    key = uuid.uuid4().hex
                    self.ticket = (key, ws, time.monotonic() + 2.8, ack["fence"])
                    return dict(ok=True, ticket=key, mode="sim-v1")
            elif (ticket and msg["op"] == "pulse" and msg.get("ticket") == ticket[0]
                  and ws is ticket[1] and time.monotonic() < ticket[2]
                  and msg.get("action") in DIRECTIONS):
                action, fence = msg["action"], ticket[3]
                ack = await self.frame("arm", action, fence)
                if ack and ack["fence"] == fence and live() and time.monotonic() < ticket[2]:
                    ack = await self.frame("pulse", action, fence)
                    if ack and ack["fence"] == fence and live():
                        return dict(ok=True, mode="sim-v1", left=ack["left"], right=ack["right"])
            if generation == self.generation:
                await self.stop()
            return {}
        finally:
            self.busy = False


class DesktopControl:
    def __init__(self, hub, enabled):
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
            return {}
        elif op == "pulse":
            self.ticket = None
            if (not ticket or ticket != (data.get("ticket"), epoch)
                    or data.get("action") not in DIRECTIONS or set(data) != {"op", "action", "ticket"}):
                return {}
        elif data != {"op": "prepare"}:
            return {}
        else:
            self.invalidate()
        generation = self.generation
        ws = self.socket
        if not ws or ws.closed:
            return {}
        ident = uuid.uuid4().hex
        result = self.pending[ident] = asyncio.get_running_loop().create_future()
        try:
            async with asyncio.timeout(.85):
                await ws.send_json(dict(data, id=ident, manual=True, device=device, expires=time.time()+.8))
                reply = await result
                if op == "stop":
                    return reply
                if (generation == self.generation and ws is self.socket and s.epoch == epoch
                        and reply.get("ok") is True and reply.get("mode") == "sim-v1"):
                    if op == "prepare":
                        self.ticket = (reply["ticket"], epoch)
                    return reply
        except (TimeoutError, OSError, RuntimeError):
            pass
        finally:
            self.pending.pop(ident, None)
        if op != "stop" and generation == self.generation:
            await self.call({"op": "stop"})
        return {}
