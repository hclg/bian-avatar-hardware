"""One authenticated outbound Hub connection. No generic PC RPC or URL proxy."""
import asyncio
import hmac
import os
import time
import uuid

from aiohttp import WSMsgType, web


def secret(name):
    value = os.environ.get(name, "")
    if not value.isascii() or len(value) < 32 or not value.isprintable():
        raise ValueError("missing or invalid credential: " + name)
    return value


def authenticated(request, token):
    header = request.headers.get("Authorization", "")
    return (not request.headers.get("Origin") and header.isascii() and
            hmac.compare_digest(header, "Bearer " + token))


class Broker:
    def __init__(self, token):
        self.token = token
        self.socket = None
        self.pending = {}

    async def connect(self, request):
        if not self.token or not authenticated(request, self.token):
            raise web.HTTPUnauthorized()
        if self.socket is not None:
            raise web.HTTPConflict()
        ws = web.WebSocketResponse(heartbeat=15, max_msg_size=128_000, compress=False)
        self.socket = ws
        try:
            await ws.prepare(request)
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    break
                data = msg.json()
                future = self.pending.get(data["id"])
                if future and not future.done() and isinstance(data["result"], dict):
                    future.set_result(data["result"])
        except (ValueError, KeyError, TypeError):
            await ws.close()
        finally:
            self.socket = None
            for future in self.pending.values():
                if not future.done():
                    future.set_result({})
        return ws

    async def call(self, device, op, **fields):
        ws = self.socket
        if ws is None or ws.closed:
            return {}
        key = uuid.uuid4().hex
        future = self.pending[key] = asyncio.get_running_loop().create_future()
        try:
            async with asyncio.timeout(4 if op == "app" else 1):
                await ws.send_json(dict(id=key, device=device, op=op, **fields,
                                        expires=time.time() + 2))
                return await future
        except (TimeoutError, ConnectionError, RuntimeError):
            return {}
        finally:
            self.pending.pop(key, None)
