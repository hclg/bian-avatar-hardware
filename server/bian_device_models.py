"""Device text adapter to the existing web provider config and daily ledgers."""
import asyncio
import os
from pathlib import Path
import pwd
import socket
import struct
import sys
import tomllib

from aiohttp import web
from bian_meter import Meter
from bian_cosy import audio
from bian_providers import relay_secret
from bian_providers import Providers, BudgetDenied, Unavailable

SOCKET = "/run/bian-models/chat.sock"


def service(config):
    original = config.read_bytes()
    cfg = tomllib.loads(original.decode())
    providers = Providers(cfg)
    uid = pwd.getpwnam("bian-device").pw_uid
    meter = Meter(role="gateway")
    lock = asyncio.Lock()

    def check_peer(request):
        transport = request.transport
        peer = transport.get_extra_info("socket")
        if struct.unpack("3i", peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1] != uid:
            raise web.HTTPForbidden()
        return transport

    async def speech(request):
        check_peer(request)
        if os.getenv("BIAN_DEVICE_SPEECH") != "claire" or config.read_bytes() != original:
            raise web.HTTPForbidden()
        text = (await request.json())["text"]
        if not isinstance(text, str) or not 0 < len(text) <= 160:
            raise web.HTTPBadRequest()
        output = web.StreamResponse(headers={"Content-Type": "audio/pcm", "Cache-Control": "no-store"})
        try:
            async for chunk in audio(text, relay_secret("BIAN_QWEN_KEY")):
                if not output.prepared:
                    await output.prepare(request)
                await output.write(chunk)
        except Exception:
            if output.prepared:
                request.transport.close()
                return output
            raise web.HTTPBadGateway() from None
        await output.write_eof()
        return output

    async def chat(request):
        transport = check_peer(request)
        data = await request.json()
        name, text = data["provider"], data["text"]
        if name not in ("ag", "qwen") or not isinstance(text, str) or not 0 < len(text) <= 512:
            raise web.HTTPBadRequest()
        history = data.get("history", [])
        if (not isinstance(history, list) or len(history) > 2 or any(
                not isinstance(p, dict) or set(p) != {"user", "reply"} or
                any(not isinstance(v, str) or len(v) > 512 for v in p.values()) for p in history)):
            raise web.HTTPBadRequest()
        if lock.locked():
            raise web.HTTPServiceUnavailable()

        def active():
            return not transport.is_closing() and config.read_bytes() == original

        async with lock:
            try:
                reply = await providers.relay_chat(
                    "请用口语简短回答，最多两句，六十字以内，不用列表。用户说：" + text,
                    history, meter.turn(), active, provider=name)
            except BudgetDenied:
                raise web.HTTPTooManyRequests() from None
            except Unavailable:
                raise web.HTTPBadGateway() from None
        return web.json_response({"reply": reply[:160]})

    app = web.Application(client_max_size=8192)
    app.router.add_post("/chat", chat)
    app.router.add_post("/speech", speech)
    return app


if __name__ == "__main__":
    os.umask(0o007)
    web.run_app(service(Path(sys.argv[1])), path=SOCKET, access_log=None,
                print=None, handler_cancellation=True)
