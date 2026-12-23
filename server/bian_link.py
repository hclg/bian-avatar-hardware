"""One authenticated outbound Hub connection. No generic PC RPC or URL proxy."""

import asyncio
import hmac
import json
import os
import time
import uuid

from aiohttp import WSMsgType, web

import bian_condition

PAIRING_PROTOCOL = "bian-pair-v2"


def record(raw):
    """Never take the last of two contradictory fields in an authenticated envelope."""
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("conflicting message fields")
        return result

    try:
        value = json.loads(raw, object_pairs_hook=unique)
    except RecursionError:
        raise ValueError("invalid message nesting") from None
    if not isinstance(value, dict):
        raise ValueError("object expected")
    return value


def secret(name):
    value = os.environ.get(name, "")
    if not value.isascii() or len(value) < 32 or not value.isprintable():
        raise ValueError("missing or invalid credential: " + name)
    return value


def authenticated(request, token):
    header = request.headers.get("Authorization", "")
    return (
        not request.headers.get("Origin")
        and header.isascii()
        and hmac.compare_digest(header, "Bearer " + token)
    )


class Broker:
    def __init__(self, token):
        self.token = token
        self.generation = uuid.uuid4().hex
        self.socket = None
        self.pending = {}
        self.control = None

    @property
    def compatible(self):
        ws = self.socket
        return bool(ws and not ws.closed and ws.ws_protocol == PAIRING_PROTOCOL)

    async def connect(self, request):
        if not self.token or not authenticated(request, self.token):
            raise web.HTTPUnauthorized()
        if self.socket is not None:
            raise web.HTTPConflict()
        ws = web.WebSocketResponse(protocols=(PAIRING_PROTOCOL,), heartbeat=15, max_msg_size=128_000, compress=False)
        self.generation = uuid.uuid4().hex
        self.socket = ws
        jobs = set()

        async def probe(control, data):
            try:
                reply = await bian_condition.answer(control, ws, data)
                # Reading a sensor or a slow authorization check can span a
                # replacement, disconnect or revocation. Recheck at emission.
                if reply and (not control or self.control is not control or self.socket is not ws
                              or control.voice.ws.closed or not control.voice.valid()):
                    reply = {}
                await ws.send_json(dict(id=data["id"], probe_result=reply))
            except (TypeError, KeyError, ValueError, OSError, RuntimeError):
                await ws.close()

        sensor = None

        async def manual(control, data):
            try:
                result = await control.handle(ws, data) if control else {}
                await ws.send_json(dict(id=data["id"], manual_result=result))
            except (TypeError, KeyError, ValueError, OSError, RuntimeError):
                await ws.close()

        try:
            await ws.prepare(request)
            # The device may have finished discovery before the Hub started. Read
            # replies immediately, including stop ACKs, while announcing the peer.
            if self.control and self.compatible:
                notice = asyncio.create_task(self.control.voice.sync_hub())
                jobs.add(notice)
                notice.add_done_callback(jobs.discard)
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    break
                data = record(msg.data)
                if not self.compatible and not (
                    data.get("manual") is True and data.get("op") == "stop" and "probe" not in data
                ):
                    continue
                if "probe" in data:
                    if sensor is None or sensor.done():
                        sensor = asyncio.create_task(probe(self.control, data))
                    continue
                if data.get("manual") is True:
                    if len(jobs) >= 8:
                        break
                    job = asyncio.create_task(manual(self.control, data))
                    jobs.add(job)
                    job.add_done_callback(jobs.discard)
                    continue
                future = self.pending.get(data["id"])
                if future and not future.done() and isinstance(data["result"], dict):
                    future.set_result(data["result"])
        except (ValueError, KeyError, TypeError):
            await ws.close()
        finally:
            self.socket = None
            control = self.control
            if control:
                control.invalidate()
            if sensor is not None:
                jobs.add(sensor)
            for job in jobs:
                job.cancel()
            for future in self.pending.values():
                if not future.done():
                    future.set_result({})
            if control and control.mode:
                await control.stop()
            await asyncio.gather(*jobs, return_exceptions=True)
        return ws

    async def call(self, device, op, **fields):
        ws = self.socket
        if not self.compatible:
            return {}
        key = uuid.uuid4().hex
        future = self.pending[key] = asyncio.get_running_loop().create_future()
        try:
            async with asyncio.timeout(6 if op in ("agent", "owner_chat", "software_chat") else 4 if op == "app" else 1):
                await ws.send_json(dict(id=key, device=device, op=op, **fields,
                                        expires=time.time() + (6 if op in ("owner_chat","software_chat") else 2)))
                return await future
        except (TimeoutError, ConnectionError, RuntimeError):
            return {}
        finally:
            self.pending.pop(key, None)
