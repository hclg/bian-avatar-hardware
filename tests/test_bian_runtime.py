"""Loopback-only, real HTTP/WS, synthetic Opus, fake devices and fake Windows launcher."""

import asyncio
import json
import os
import struct
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from aiohttp import WSMsgType, WSServerHandshakeError, web
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from bian_gateway import Gateway
from bian_hub import Hub
from bian_media import Codec, frame, unframe, wav
from bian_meter import Meter, summarize
from bian_providers import Providers, Unavailable
from bian_runtime import applications

ENV = {
    k: uuid.uuid4().hex
    for k in (
        "BIAN_ROVER_TOKEN",
        "BIAN_DESKTOP_TOKEN",
        "BIAN_LINK_TOKEN",
        "BIAN_CLIENT_ID",
        "BIAN_DEVICE_ID",
    )
}
DESKTOP = {"Authorization": "Bearer " + ENV["BIAN_DESKTOP_TOKEN"]}
ROVER = {"Device-Id": ENV["BIAN_DEVICE_ID"], "Client-Id": ENV["BIAN_CLIENT_ID"]}
OPUS = os.getenv("BIAN_TEST_OPUS")
VOICE = "/xiaozhi/v1/"
HELLO = dict(
    type="hello",
    transport="websocket",
    audio_params=dict(format="opus", sample_rate=16000, channels=1, frame_duration=60),
)


class RegistryStorage(unittest.TestCase):
    def test_offline_registry_does_not_need_writable_parent(self):
        import sqlite3
        from bian_runtime import storage
        with tempfile.TemporaryDirectory() as folder:
            registry = Path(folder) / "registry.sqlite"
            with self.assertRaises(ValueError):
                storage({"registry": registry})
            db = sqlite3.connect(registry)
            db.execute("CREATE TABLE rover (id TEXT PRIMARY KEY, fingerprint TEXT)")
            db.close()
            with patch("bian_runtime.os.access", side_effect=lambda p, mode: mode == os.R_OK):
                storage({"registry": registry})
                with self.assertRaises(ValueError):
                    storage({"database": registry})


class Offline(unittest.IsolatedAsyncioTestCase):
    async def client(self, app):
        c = TestClient(TestServer(app, host="127.0.0.1"))
        await c.start_server()
        self.addAsyncCleanup(c.close)
        return c

    async def asyncSetUp(self):
        env = patch.dict(os.environ, ENV, BIAN_MEMORY_TOKEN="")
        env.start()
        self.addCleanup(env.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.journal = Path(tmp.name) / "turns"
        self.cfg = dict(
            role="gateway",
            advertise="ws://127.0.0.1:8000/xiaozhi/v1/",
            libopus=OPUS,
            journal=self.journal,
            text_input=True,
            move=True,
            app=True,
            share_context=True,
            bridge=True,
        )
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

    async def add_hub(self, **options):
        def launch(app):
            self.launches.append(app)
            return 200, {"ok": True, "running": True}

        address = str(self.server.make_url("/bian/hub")).replace("http:", "ws:")
        self.hub = Hub(
            dict(
                database=":memory:", bridge_url=address, move=True, apps=["qqmusic"], share_context=True, **options
            ),
            launch,
        )
        self.pc = await self.client(self.hub.application())
        async with asyncio.timeout(2):
            while self.g.link.socket is None:
                await asyncio.sleep(0.01)

    async def pair(self):
        async with asyncio.timeout(2):
            while not self.hub.session.pending:
                await asyncio.sleep(0.01)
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

    async def test_standalone_clock_does_not_need_a_model(self):
        from unittest.mock import AsyncMock
        self.g.providers.chat = AsyncMock(side_effect=AssertionError("unexpected model call"))
        sock = await self.connect()
        await self.text(sock, "彼岸，请问现在几点了？")
        self.assertIn("北京时间", await self.answer(sock))
        self.g.providers.chat.assert_not_awaited()
        self.assertFalse(self.launches)
        await sock.close()

    async def test_real_entry_and_auth(self):
        for port, app in applications(self.cfg):
            client = await self.client(app)
            if port == 8003:
                self.assertEqual((await client.get("/xiaozhi/ota/")).status, 403)
                resp = await client.post("/xiaozhi/ota/", headers=ROVER, json={})
                self.assertEqual(
                    (await resp.json())["websocket"], {"url": self.cfg["advertise"], "version": 1}
                )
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
        self.assertEqual(
            (await self.pc.get("/api/v4/state", headers=dict(DESKTOP, Origin="null"))).status, 401
        )
        with self.assertRaises(ValueError):
            Gateway(dict(self.cfg, advertise="ws://gateway.invalid/x"))
        with self.assertRaises(ValueError):
            Providers(dict(llm={"url": "https://provider.invalid/v1"}))

    async def test_voice_agent_requires_local_review_and_never_relaunches(self):
        self.g.cfg["agent"] = True
        await self.add_hub(agent=True,profile="account01")
        sock = await self.connect()
        await self.text(sock, "彼岸安排听歌并核对")
        self.assertIn("配对",await self.answer(sock))
        await self.pair()
        await self.text(sock, "彼岸安排听歌并核对")
        trace = (await self.answer(sock)).split()[1]
        review = await self.post("stream",message="查看任务")
        self.assertTrue(review["private"])
        detail = review["reply"]
        self.assertIn(trace,detail)
        self.assertIn("QQ音乐",detail)
        consent = "确认任务"+detail.split("确认任务")[1][:6]
        await self.text(sock, "彼岸"+consent)
        self.assertIn("本机",await self.answer(sock))
        self.assertFalse(self.launches)
        checks = []
        self.hub.agent.probe = lambda app: checks.append(app) or False
        self.assertIn("未知",(await self.post("chat",message=consent))["reply"])
        self.assertEqual(checks,["qqmusic","qqmusic"])
        await self.post("chat",message=consent)
        self.hub.agent.probe = lambda app: True
        self.assertIn("正在运行",(await self.post("chat",message="继续任务"))["reply"])
        self.assertEqual(self.launches,["qqmusic"])
        await self.text(sock,"彼岸记住我的饮品是茉莉茶然后核对")
        self.assertIn("待确认",await self.answer(sock))
        detail = (await self.post("chat",message="查看任务"))["reply"]
        self.assertIn("茉莉茶",detail)
        consent = "确认任务"+detail.split("确认任务")[1][:6]
        await self.post("update",op="pair",value="")
        self.assertIn("有效",(await self.post("chat",message=consent))["reply"])
        self.assertIsNone(self.hub.agent.fact("饮品"))
        await self.g.meter.drain()
        self.assertNotIn("茉莉茶",self.journal.read_text())

    async def test_reconnect_without_condition_sensor_revokes_memory_grant(self):
        self.g.cfg["agent"] = True
        await self.add_hub(agent=True, profile="offline", hindsight="http://127.0.0.1:9")
        sock = await self.connect()
        await self.pair()
        await self.post("chat", message="开启记忆对照")
        await self.text(sock, "彼岸记住我的饮品是果汁并核对")
        self.assertIn("待确认", await self.answer(sock))
        detail = (await self.post("stream", message="查看任务"))["reply"]
        code = "确认任务" + detail.split("确认任务")[1][:6]
        await sock.close()
        async with asyncio.timeout(2):
            while self.g.active:
                await asyncio.sleep(.01)
        await self.connect()
        await self.g.active.discovery
        self.assertFalse(self.hub.agent.setting()["enabled"])
        self.assertIsNone(self.hub.sensor_session)
        self.assertIn("有效", (await self.post("chat", message=code))["reply"])
        self.assertIsNone(self.hub.agent.fact("饮品"))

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
        await self.g.meter.drain()
        rows = self.journal.read_text()
        for value in ("蓝莓", "打开", ENV["BIAN_CLIENT_ID"], ENV["BIAN_ROVER_TOKEN"]):
            self.assertNotIn(value, rows)

    async def mcp(self, sock, method, result):
        request = (await sock.receive_json(timeout=2))["payload"]
        self.assertEqual(request["method"], method)
        await sock.send_json(
            dict(type="mcp", payload=dict(jsonrpc="2.0", id=request["id"], result=result))
        )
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
        self.assertIn("授权已关闭", await self.answer(sock))
        await self.text(sock, "停止播报")
        await self.text(sock, "停车")
        params = await self.mcp(sock, "tools/call", dict(isError=True))
        self.assertEqual(params["arguments"]["action"], "brake")
        self.assertIn("现场停机", await self.answer(sock))

    async def test_brake_and_reconnect_invalidate_motion_grants(self):
        await self.add_hub()
        sock = await self.connect()
        await self.pair()
        self.assertIn("授权已关闭", (await self.post("stream", message="仅授权一次前进"))["reply"])
        await self.text(sock, "停车")
        self.assertIn("现场停机", await self.answer(sock))
        self.assertEqual(
            await self.hub.dispatch(
                dict(id=uuid.uuid4().hex, op="permit", device=self.g.alias, expires=time.time() + 1)
            ),
            {"allow": False},
        )
        self.assertIn("授权已关闭", (await self.post("stream", message="仅授权一次前进"))["reply"])
        await sock.close()
        new = await self.connect(mcp=True)
        await self.mcp(new, "initialize", dict(protocolVersion="2024-11-05"))
        await self.mcp(new, "tools/list", dict(tools=[dict(name="self.chassis.move")]))
        await self.text(new, "彼岸前进")
        self.assertIn("授权", await self.answer(new))
        self.assertEqual(
            await self.hub.dispatch(
                dict(id=uuid.uuid4().hex, op="permit", device=self.g.alias, expires=time.time() + 1)
            ),
            {"allow": False},
        )

    async def test_brake_telemetry_does_not_prove_stationary(self):
        sock = await self.connect(mcp=True)
        await self.mcp(sock, "initialize", dict(protocolVersion="2024-11-05"))
        await self.mcp(
            sock,
            "tools/list",
            dict(tools=[dict(name="self.chassis.move"), dict(name="self.chassis.get_status")]),
        )
        for moving, off in ((False, None), (False, True), (True, True), (False, False)):
            await self.text(sock, "彼岸先停一下")

            def result(**data):
                return dict(content=[dict(type="text", text=json.dumps(data))])

            op = await self.mcp(sock, "tools/call", result(ok=True, action="brake"))
            self.assertEqual(op["arguments"]["action"], "brake")
            read = await self.mcp(
                sock, "tools/call", result(moving=moving, cur_left_pct=0, cur_right_pct=0, **({} if off is None else {"pwm_off": off}))
            )
            self.assertEqual(read["name"], "self.chassis.get_status")
            text = await self.answer(sock)
            self.assertEqual("输出均为零" in text, not moving and off is not False)
            self.assertEqual("寄存器" in text, not moving and off is True)
            self.assertNotIn("已停止", text)

    async def test_no_brake_ack_is_not_success(self):
        sock = await self.connect(mcp=True)
        await self.mcp(sock, "initialize", dict(protocolVersion="2024-11-05"))
        await self.mcp(sock, "tools/list", dict(tools=[dict(name="self.chassis.move")]))
        await self.text(sock, "急停")
        request = (await sock.receive_json(timeout=1))["payload"]
        self.assertEqual(request["params"]["arguments"]["action"], "brake")
        message = await asyncio.wait_for(self.answer_slow(sock), 4)
        self.assertIn("现场停机", message)
        self.assertIn("未确认", message)

    async def answer_slow(self, sock):
        self.assertEqual((await sock.receive_json())["state"], "start")
        msg = await sock.receive_json()
        self.assertEqual((await sock.receive_json())["state"], "stop")
        return msg["text"]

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
        await self.g.meter.drain()
        stats = summarize(self.journal.read_text().splitlines())
        self.assertGreaterEqual(stats["outcomes"]["cancelled"], 3)
        self.assertEqual(stats["first_audio_samples"], 3)

    async def test_abort_closes_input_until_explicit_restart_and_disconnect_discards_audio(self):
        sock = await self.connect()
        peer = self.g.active
        codec = Codec(OPUS,60,device=True)
        self.addCleanup(codec.close)
        packet = next(iter(codec.encode(b"".join(struct.pack("<h",(n%60-30)*400)
                                                 for n in range(960)))))
        async def count(car,expected):
            async with asyncio.timeout(1):
                while car.rx_frames < expected:
                    await asyncio.sleep(.005)

        start = dict(type="listen",state="start",mode="manual")
        await sock.send_json(start)
        await sock.send_bytes(packet)
        await count(peer,1)
        self.assertGreater(peer.segment.voice_ms,0)
        await sock.send_json(dict(type="abort"))
        await sock.send_bytes(packet)  # in flight after cancellation
        await count(peer,2)
        self.assertEqual(peer.decoded_frames,1)
        self.assertFalse(peer.listening or peer.manual or peer.segment.audio)
        await sock.send_json(start)
        await sock.send_bytes(packet)
        await count(peer,3)
        self.assertEqual(peer.decoded_frames,2)
        await sock.close()
        fresh = await self.connect()
        new = self.g.active
        self.assertNotEqual(new.session,peer.session)
        await fresh.send_json(dict(start,session_id=peer.session))
        await fresh.send_bytes(packet)
        await count(new,1)
        self.assertFalse(new.listening or new.segment.audio or new.decoded_frames)
        self.assertFalse(peer.segments or new.segments or peer.stops or new.stops)

    async def test_abort_does_not_wait_for_native_decoder(self):
        import threading
        from unittest.mock import Mock

        entered, unblock = threading.Event(), threading.Event()

        def slow(pcm):
            entered.set()
            unblock.wait(5)

        stream = Mock()
        stream.feed.side_effect = slow
        self.g.providers.recognizer = Mock()
        self.g.providers.recognizer.stream.return_value = stream
        sock = await self.connect()
        codec = Codec(OPUS, 60, device=True)
        try:
            await sock.send_json(dict(type="listen", state="start", mode="manual"))
            pcm = b"".join(struct.pack("<h", (n % 60 - 30) * 400) for n in range(4800))
            for pkt in codec.encode(pcm):
                await sock.send_bytes(pkt)
            self.assertTrue(await asyncio.to_thread(entered.wait, 1))
            await sock.send_json(dict(type="listen", state="stop"))
            await sock.send_json(dict(type="abort"))
            await self.text(sock, "彼岸你好")
            async with asyncio.timeout(1):
                self.assertIn("我在", await self.answer(sock))
        finally:
            unblock.set()
            codec.close()
        stream.finish.assert_not_called()
        self.assertFalse(self.launches)

    async def test_native_streaming_boundaries(self):
        from unittest.mock import Mock

        recognizer = Mock()
        recognizer.finish.return_value = "彼岸，能举例吗"
        self.g.providers.recognizer = Mock()
        self.g.providers.recognizer.stream.return_value = recognizer
        sock = await self.connect()
        await sock.send_json(dict(type="listen", state="start", mode="auto"))
        codec = Codec(OPUS, 60)
        try:
            pcm = b"".join(struct.pack("<h", (n % 60 - 30) * 400) for n in range(7200))
            for pkt in codec.encode(pcm + bytes(24 * 2 * 840)):
                await sock.send_bytes(pkt)
            self.assertIn("本地指令", await self.answer(sock))
            self.assertGreater(recognizer.feed.call_count, 3)
            recognizer.finish.assert_called_once()
        finally:
            codec.close()

    async def test_timeout_no_external_model(self):
        async def slow(request):
            await asyncio.sleep(0.08)
            return web.json_response({})

        app = web.Application()
        app.router.add_post("/chat/completions", slow)
        backend = await self.client(app)
        provider = Providers(dict(timeout=0.02, llm=dict(model="fake", url=str(backend.make_url("/")))))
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
        self.assertFalse(
            await self.hub.dispatch(
                dict(
                    id=uuid.uuid4().hex,
                    op="app",
                    device=self.g.alias,
                    expires=time.time() - 1,
                    app="qqmusic",
                )
            )
        )
        self.assertFalse(self.launches)

    async def test_cross_device_history_and_fallback(self):
        seen = []

        async def model(request):
            body = await request.json()
            self.assertNotIn("tools", body)
            if body["model"] == "primary":
                return web.json_response({}, status=503)
            seen.append(body["messages"])
            return web.json_response(
                dict(
                    choices=[dict(message=dict(content="短答"))],
                    usage=dict(
                        prompt_tokens=123,
                        completion_tokens=7,
                        prompt_tokens_details=dict(cached_tokens=23),
                    ),
                )
            )

        app = web.Application()
        app.router.add_post("/chat/completions", model)
        backend = await self.client(app)
        url = str(backend.make_url("/"))
        self.cfg.update(llm=dict(model="primary", url=url), fallback=dict(model="backup", url=url))
        await self.add_hub()
        sock = await self.connect()
        await self.pair()
        self.hub.provider = Providers(self.cfg)
        self.assertEqual((await self.post("stream", message="虚构暗号是松果"))["reply"], "短答")
        await self.text(sock, "彼岸，暗号是什么")
        self.assertEqual("短答", await self.answer(sock))
        self.assertIn("虚构暗号是松果", [m["content"] for m in seen[-1]])
        self.assertEqual(self.hub.session.messages[-1]["source"], "rover")
        await self.g.meter.drain()
        self.assertNotIn("松果", self.journal.read_text())
        stats = summarize(self.journal.read_text().splitlines())
        self.assertEqual(stats["costs_and_counts"]["fallbacks"], 1)
        self.assertEqual(stats["units"]["cached"], 23)

    async def test_speaker_switch_and_background(self):
        await self.add_hub()
        sock = await self.connect()
        await self.pair()

        async def inject(label, **meta):
            async def asr(pcm, turn):
                return label, meta

            self.g.providers.transcribe = asr
            peer = self.g.active
            await peer.submit(audio=b"\0\0")
            await peer.task

        await inject("彼岸你在吗", speaker="a")
        self.assertEqual("我在。", await self.answer(sock))
        await inject("彼岸打开QQ音乐", echo=True)
        await inject("彼岸打开QQ音乐", overlap=True)
        await inject("彼岸打开QQ音乐", media=True)
        await inject("彼岸打开QQ音乐", speaker="b")
        self.assertIn("没有执行", await self.answer(sock))
        self.assertFalse(self.launches)

    async def test_duplicate_and_cancelled_bridge_requests(self):
        await self.add_hub()
        sock = await self.connect()
        await self.pair()
        request = dict(
            id=uuid.uuid4().hex,
            device=self.g.alias,
            epoch=self.hub.session.epoch,
            peer_session=self.g.active.session,
            op="app",
            app="qqmusic",
            expires=time.time() + 3,
        )
        await self.hub.dispatch(request)
        await self.hub.dispatch(request)
        self.assertEqual(self.launches, ["qqmusic"])
        await self.post("update", op="pair", value="")
        request["id"] = uuid.uuid4().hex
        self.assertEqual(await self.hub.dispatch(request), {})
        await sock.close()

    async def test_new_socket_replaces_inflight_turn(self):
        started, cancelled = asyncio.Event(), asyncio.Event()

        async def wait(*args):
            started.set()
            try:
                await asyncio.sleep(10)
            finally:
                cancelled.set()

        self.g.providers.chat = wait
        old = await self.connect()
        await self.text(old, "彼岸，解释一下大海")
        await asyncio.wait_for(started.wait(), 1)
        new = await self.connect()
        self.assertEqual((await old.receive(timeout=2)).type, WSMsgType.CLOSE)
        await asyncio.wait_for(cancelled.wait(), 1)
        await self.text(new, "彼岸在吗")
        self.assertEqual("我在。", await self.answer(new))

    async def test_short_missing_dependency(self):
        with self.assertRaises(OSError):
            Codec(str(self.journal.parent / "missing-opus"), 60)
        with self.assertRaises(ValueError):
            Codec(OPUS, 42)
        with self.assertRaises(Unavailable):
            await Providers({}).transcribe(b"\0\0", Meter().turn())
        with self.assertRaises(ValueError):
            Hub(dict(database=":memory:", bridge_url="ws://gateway.invalid/bian/hub"))
