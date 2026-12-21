"""Loopback-only, real HTTP/WS, synthetic Opus, fake devices and fake Windows launcher."""
import asyncio
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import uuid

from aiohttp import web, WSServerHandshakeError, WSMsgType
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from bian_gateway import Gateway
from bian_hub import Hub
from bian_link import Broker
from bian_media import Codec, frame, unframe, wav
from bian_meter import Meter, summarize
from bian_providers import Providers, Unavailable
from bian_runtime import applications

ENV = {k: uuid.uuid4().hex for k in ("BIAN_ROVER_TOKEN", "BIAN_DESKTOP_TOKEN",
                                     "BIAN_LINK_TOKEN", "BIAN_CLIENT_ID", "BIAN_DEVICE_ID")}
DESKTOP = {"Authorization": "Bearer " + ENV["BIAN_DESKTOP_TOKEN"]}
ROVER = {"Device-Id": ENV["BIAN_DEVICE_ID"], "Client-Id": ENV["BIAN_CLIENT_ID"]}
OPUS = os.getenv("BIAN_TEST_OPUS")
VOICE = "/xiaozhi/v1/"
HELLO = dict(type="hello", transport="websocket",
             audio_params=dict(format="opus", sample_rate=16000, channels=1, frame_duration=60))


class Offline(unittest.IsolatedAsyncioTestCase):
    async def client(self, app):
        c = TestClient(TestServer(app, host="127.0.0.1"))
        await c.start_server()
        self.addAsyncCleanup(c.close)
        return c

    async def asyncSetUp(self):
        env = patch.dict(os.environ, ENV)
        env.start()
        self.addCleanup(env.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.journal = Path(tmp.name) / "turns"
        self.cfg = dict(role="gateway", advertise="ws://127.0.0.1:8000/xiaozhi/v1/",
                        libopus=OPUS, journal=self.journal, text_input=True, move=True,
                        app=True, share_context=True, bridge=True)
        self.g = Gateway(self.cfg)
        self.server = await self.client(self.g.application())
        self.launches = []

    async def connect(self, version=1, mcp=False):
        headers = dict(ROVER, Authorization="Bearer " + ENV["BIAN_ROVER_TOKEN"])
        headers["Protocol-Version"] = str(version)
        sock = await self.server.ws_connect(VOICE, headers=headers)
        self.addAsyncCleanup(sock.close)
        await sock.send_json(dict(HELLO, version=version, features=dict(mcp=mcp)))
        hello = await sock.receive_json(timeout=2)
        self.assertEqual(hello["type"], "hello")
        self.assertEqual(hello["audio_params"]["sample_rate"], 24000)
        return sock

    async def add_hub(self):
        def launch(app):
            self.launches.append(app)
            return 200, {"ok": True, "running": True}
        address = str(self.server.make_url("/bian/hub")).replace("http:", "ws:")
        self.hub = Hub(dict(database=":memory:", bridge_url=address, move=True,
                            apps=["qqmusic"], share_context=True), launch)
        self.pc = await self.client(self.hub.application())
        async with asyncio.timeout(2):
            while self.g.link.socket is None:
                await asyncio.sleep(.01)

    async def pair(self):
        async with asyncio.timeout(2):
            while not self.hub.session.pending:
                await asyncio.sleep(.01)
        state = await (await self.pc.get("/api/v4/state", headers=DESKTOP)).json()
        self.assertTrue(state["local"])
        await self.post("update", op="pair", value=state["candidate"])

    async def post(self, path, **data):
        res = await self.pc.post("/api/v4/" + path, headers=DESKTOP, json=data)
        self.assertEqual(res.status, 200)
        return await res.json()

    async def text(self, sock, text, **kwargs):
        await sock.send_json(dict(type="listen", state="text", text=text, **kwargs))

    async def answer(self, sock):
        result = []
        for phase in ("start", "sentence_start", "stop"):
            msg = await sock.receive_json(timeout=2)
            self.assertEqual(msg["state"], phase)
            result.append(msg.get("text", ""))
        return "".join(result)

    async def test_real_entry_and_auth(self):
        for port, app in applications(self.cfg):
            client = await self.client(app)
            if port == 8003:
                self.assertEqual((await client.get("/xiaozhi/ota/")).status, 403)
                resp = await client.post("/xiaozhi/ota/", headers=ROVER, json={})
                self.assertEqual((await resp.json())["websocket"],
                                 {"url": self.cfg["advertise"], "version": 1})
                data = await resp.text()
                self.assertNotIn("firmware", data)
                self.assertNotIn(ENV["BIAN_ROVER_TOKEN"], data)
            else:
                with self.assertRaises(WSServerHandshakeError):
                    await client.ws_connect(VOICE, headers=ROVER)
                with self.assertRaises(WSServerHandshakeError):
                    await client.ws_connect("/bian/hub", headers=DESKTOP)
        await self.add_hub()
        self.assertEqual((await self.pc.get("/api/v4/state")).status, 401)
        self.assertEqual((await self.pc.get("/api/v4/state", headers=dict(DESKTOP, Origin="null"))).status, 401)
        with self.assertRaises(ValueError):
            Gateway(dict(self.cfg, advertise="ws://gateway.invalid/x"))
        with self.assertRaises(ValueError):
            Providers(dict(llm={"url": "https://provider.invalid/v1"}))

    async def test_pairing_app_dedupe_reconnect_and_forget(self):
        await self.add_hub()
        sock = await self.connect()
        await self.text(sock, "彼岸打开QQ音乐")
        self.assertIn("未执行", await self.answer(sock))
        self.assertFalse(self.launches)
        await self.pair()
        await self.post("stream", message="记住我叫蓝莓")
        await self.text(sock, "彼岸我叫什么")
        self.assertEqual("蓝莓", await self.answer(sock))
        await self.text(sock, "他们说彼岸打开QQ音乐")
        await self.text(sock, "彼岸打开QQ音乐", event_id="one")
        self.assertIn("正在运行", await self.answer(sock))
        await sock.close()
        sock = await self.connect()
        await self.text(sock, "彼岸打开QQ音乐", event_id="one")
        await self.text(sock, "彼岸打开QQ音乐", event_id="two")
        self.assertIn("重复", await self.answer(sock))
        self.assertEqual(self.launches, ["qqmusic"])
        await self.post("stream", message="忘掉我的称呼")
        self.assertFalse(self.hub.session.prefs["alias"])
        await self.post("update", op="pair", value="")
        await self.text(sock, "彼岸我叫什么")
        self.assertNotIn("蓝莓", await self.answer(sock))
        rows = self.journal.read_text()
        for value in ("蓝莓", "打开", ENV["BIAN_CLIENT_ID"], ENV["BIAN_ROVER_TOKEN"]):
            self.assertNotIn(value, rows)

    async def mcp(self, sock, method, result):
        request = (await sock.receive_json(timeout=2))["payload"]
        self.assertEqual(request["method"], method)
        await sock.send_json(dict(type="mcp", payload=dict(jsonrpc="2.0", id=request["id"],
                                                           result=result)))
        return request["params"]

    async def test_only_authorized_motion_and_stop(self):
        await self.add_hub()
        sock = await self.connect(mcp=True)
        await self.mcp(sock, "initialize", dict(protocolVersion="2024-11-05"))
        await self.mcp(sock, "tools/list", dict(tools=[], nextCursor="more"))
        await self.mcp(sock, "tools/list", dict(tools=[dict(name="self.chassis.move")]))
        await self.pair()
        await self.text(sock, "彼岸左转")
        self.assertIn("授权", await self.answer(sock))
        await self.post("stream", message="仅授权一次前进")
        await self.text(sock, "彼岸不要前进")
        self.assertIn("没有执行", await self.answer(sock))
        await self.text(sock, "彼岸前进")
        result = dict(content=[dict(type="text", text=json.dumps(dict(ok=True, action="forward")))])
        params = await self.mcp(sock, "tools/call", result)
        self.assertEqual(params["arguments"], dict(action="forward", speed=35, duration_ms=300))
        self.assertIn("收到", await self.answer(sock))
        self.assertIsNone(self.hub.arm)
        await self.text(sock, "停止播报")
        await self.text(sock, "停车")
        params = await self.mcp(sock, "tools/call", dict(isError=True))
        self.assertEqual(params["arguments"]["action"], "brake")
        self.assertIn("现场停机", await self.answer(sock))

    async def test_audio_wire_and_abort(self):
        requests = []
        async def transcribe(request):
            requests.append("asr")
            form = await request.post()
            self.assertTrue(form["file"].file.read().startswith(b"RIFF"))
            return web.json_response(dict(text="彼岸你在吗"))
        async def tts(request):
            requests.append("tts")
            return web.Response(body=wav(b"\0\0" * 24000, 24000))
        app = web.Application()
        app.router.add_post("/audio/transcriptions", transcribe)
        app.router.add_post("/audio/speech", tts)
        backend = await self.client(app)
        cfg = dict(url=str(backend.make_url("/")), model="fixture", voice="fixture")
        self.g.cfg.update(asr=cfg, tts=cfg)
        for version in (1, 2, 3):
            sock = await self.connect(version)
            await sock.send_json(dict(type="listen", state="start", mode="manual"))
            codec = Codec(OPUS, 60)
            try:
                pcm = struct.pack("<hh", 12000, -12000) * 360
                payload = b"".join(struct.pack("<h", (n % 60 - 30) * 400) for n in range(7200))
                for pkt in codec.encode(payload):
                    await sock.send_bytes(frame(version, pkt))
                await sock.send_json(dict(type="listen", state="stop"))
                self.assertEqual((await sock.receive_json(timeout=3))["state"], "start")
                self.assertEqual((await sock.receive_json(timeout=2))["text"], "我在。")
                raw = await sock.receive_bytes(timeout=2)
                self.assertEqual(len(codec.decode(unframe(version, raw))), 1920)
                await sock.send_json(dict(type="abort"))
                while True:
                    msg = await sock.receive(timeout=1)
                    if msg.type == WSMsgType.TEXT:
                        self.assertEqual(msg.json()["state"], "stop")
                        break
                await self.text(sock, "彼岸停止播报")
            finally:
                codec.close()
                await sock.close()
        self.assertEqual(requests, ["asr", "tts"] * 3)
        stats = summarize(self.journal.read_text().splitlines())
        self.assertGreaterEqual(stats["outcomes"]["cancelled"], 3)
        self.assertEqual(stats["first_audio_samples"], 3)

    async def test_timeout_no_external_model(self):
        async def slow(request):
            await asyncio.sleep(.08)
            return web.json_response({})
        app = web.Application()
        app.router.add_post("/chat/completions", slow)
        backend = await self.client(app)
        provider = Providers(dict(timeout=.02, llm=dict(model="fake", url=str(backend.make_url("/")))))
        with self.assertRaises(Unavailable):
            await provider.chat("在吗", [], Meter().turn())
        sock = await self.connect()
        await self.text(sock, "彼岸，解释一下潮汐")
        self.assertIn("本地指令", await self.answer(sock))

    async def test_bad_packets_and_expired_authority(self):
        for version in (1, 2, 3):
            with self.assertRaises(ValueError):
                unframe(version, b"")
        await self.add_hub()
        self.assertFalse(await self.hub.dispatch(dict(id=uuid.uuid4().hex, op="app",
                         device=self.g.alias, expires=time.time()-1, app="qqmusic")))
        self.assertFalse(self.launches)
