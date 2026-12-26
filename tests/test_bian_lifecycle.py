"""Paired devices, local approval and bridge order on temporary loopback endpoints."""
import asyncio
import csv
import os
import re
import secrets
import time
import unittest
from unittest.mock import patch

from aiohttp import web, WSServerHandshakeError

import test_bian_runtime as rt
from bian_identity import enroll
from bian_hub import Hub
from bian_gateway import Gateway
import bian_condition


async def wait(check):
    async with asyncio.timeout(2):
        while not check():
            await asyncio.sleep(.01)


class Lifecycle(unittest.IsolatedAsyncioTestCase):
    client, text, post = rt.Offline.client, rt.Offline.text, rt.Offline.post
    answer, pair = rt.Offline.answer, rt.Offline.pair
    async def asyncSetUp(self):
        await rt.Offline.asyncSetUp(self)
        self.root = self.journal.parent
        self.db = self.root / "registry.db"
        self.sent = []

        async def mirror(request):
            self.sent.append(request.method)
            return web.Response(status=503)

        app = web.Application()
        app.router.add_route("*", "/{path:.*}", mirror)
        self.sink = await self.client(app)
        self.identity = dict(device=rt.ROVER["Device-Id"], client="first",
                             ws="wss://fixture.invalid/xiaozhi/v1/", ota="https://fixture.invalid/xiaozhi/ota/")
        await self.gateway()

    def credential(self, op):
        out = self.root/secrets.token_hex(8)
        enroll(self.db, op, self.identity, out)
        with out.open() as stream:
            token = next(v[3] for v in csv.reader(stream) if v[0]=="token")
        self.headers = {"Device-Id":self.identity["device"], "Client-Id":self.identity["client"],
                        "Authorization":"Bearer "+token}

    async def gateway(self):
        os.environ["BIAN_CLIENT_ID"] = self.identity["client"]
        self.credential("enroll")
        self.g = Gateway(dict(self.cfg,registry=str(self.db),agent=True))
        self.server = await self.client(self.g.application())

    async def desktop(self):
        self.hub = Hub(dict(database=str(self.root/"hub.db"), profile="trial", agent=True,
                            apps=["qqmusic"], share_context=True,
                            bridge_url=str(self.server.make_url("/bian/hub")).replace("http:","ws:"),
                            hindsight=str(self.sink.make_url("/")).rstrip("/")),
                       launch=lambda item:self.launches.append(item), probe=lambda item:item in self.launches)
        self.pc = await self.client(self.hub.application())
        await wait(lambda:self.hub.connected and self.g.link.socket is not None)

    async def rover(self):
        self.ws = await self.server.ws_connect(rt.VOICE,headers=self.headers)
        await self.ws.send_json(dict(rt.HELLO, uplink="button-half-v1"))
        self.sid = (await self.ws.receive_json(timeout=2))["session_id"]
        await wait(lambda:self.g.active and self.g.active.session==self.sid)
        await self.g.active.discovery

    async def setup_pair(self):
        await self.desktop()
        await self.rover()
        await self.pair()

    async def say(self, message):
        await self.text(self.ws, "彼岸"+message, event_id=secrets.token_hex(16))
        return await self.answer(self.ws)

    async def chat(self, message):
        return (await self.post("stream",message=message,event_id=secrets.token_hex(16)))["reply"]

    async def offer(self, message):
        self.assertIn("待确认",await self.say(message))
        detail = await self.chat("查看任务")
        return re.search(r"确认任务[0-9]{6}", detail)[0]

    async def test_retired_identity_is_not_an_authority_for_the_next_client(self):
        await self.setup_pair()
        await self.chat("记住我叫测试甲")
        self.assertEqual(await self.say("我叫什么"), "测试甲")
        retired = self.g.alias
        enroll(self.db,"revoke",self.identity)
        await self.ws.receive(timeout=2)
        await self.pc.close()
        await self.server.close()
        self.identity["client"] = "second"
        await self.gateway()
        await self.desktop()
        await self.rover()
        self.assertNotIn("测试甲", await self.say("我叫什么"))
        self.assertNotEqual(retired,self.g.alias)
        self.assertEqual(self.hub.session.pending,self.g.alias)
        self.assertIn("配对",await self.say("安排听歌并核对"))
        await self.pair()
        self.assertEqual(await self.say("我叫什么"),"测试甲")

    async def test_revoked_between_offer_and_first_watch_poll(self):
        await self.setup_pair()
        await self.chat("开启记忆对照")
        code = await self.offer("记住我的饮品是水然后核对")
        enroll(self.db, "revoke", self.identity)
        result = await self.chat(code)
        self.assertIsNone(self.hub.agent.fact("饮品"))
        self.assertNotIn("已保存", result)
        self.assertEqual(self.sent,[])
        await self.ws.receive(timeout=2)
        await wait(lambda:self.g.active is None)
        self.assertFalse(self.hub.agent.setting()["enabled"])

    async def test_revoked_while_bridge_stays_open_then_restart(self):
        await self.setup_pair()
        await self.chat("开启记忆对照")
        code = await self.offer("记住我的颜色是蓝色并核对")
        enroll(self.db, "revoke", self.identity)
        await self.ws.receive(timeout=2)
        await wait(lambda:self.g.active is None)
        self.assertTrue(self.hub.connected)
        self.assertEqual((await self.server.get("/xiaozhi/ota/",headers=self.headers)).status,403)
        self.assertNotIn("已保存",await self.chat(code))
        self.assertFalse(self.hub.agent.setting()["enabled"])
        await self.pc.close()
        await wait(lambda:self.g.link.socket is None)
        await self.desktop()
        self.assertNotIn("已保存", await self.chat(code))
        self.assertIsNone(self.hub.agent.fact("颜色"))
        self.assertEqual(self.sent, [])

    async def test_rotation_rejects_old_code_and_requires_new_consent(self):
        await self.setup_pair()
        code = await self.offer("记住我的颜色是紫色并核对")
        old = self.headers
        self.credential("rotate")
        await self.ws.receive(timeout=2)
        self.assertNotIn("已保存",await self.chat(code))
        with self.assertRaises(WSServerHandshakeError):
            await self.server.ws_connect(rt.VOICE,headers=old)
        await self.rover()
        await self.pair()
        self.assertNotIn("已保存",await self.chat(code))
        self.assertIsNone(self.hub.agent.fact("颜色"))
        fresh = await self.offer("记住我的颜色是绿色并核对")
        self.assertIn("已保存",await self.chat(fresh))
        self.assertEqual(self.hub.agent.fact("颜色"),"绿色")
        self.assertNotIn("已保存",await self.chat(fresh))
        self.assertEqual(self.sent,[])
        await self.chat("开启记忆对照")
        approved = await self.offer("更正我的颜色是蓝色并核对")
        self.assertIn("对照写入未确认",await self.chat(approved))
        self.assertEqual(self.hub.agent.fact("颜色"),"蓝色")
        await self.chat(approved)
        self.assertEqual(self.sent,["POST"])

    async def test_reconnect_invalidates_app(self):
        await self.setup_pair()
        code = await self.offer("安排听歌并核对")
        await self.ws.close()
        await self.rover()
        await self.chat(code)
        self.assertEqual(self.launches, [])
        fresh = await self.offer("安排听歌并核对")
        await self.chat(fresh)
        await self.chat(fresh)
        self.assertEqual(self.launches,["qqmusic"])

    async def test_reconnect_invalidates_reminder(self):
        await self.setup_pair()
        await self.chat("开启本机提醒")
        code = await self.offer("5分钟后提醒我喝水")
        previous = self.ws
        await self.rover()
        await previous.close()
        await self.chat(code)
        self.assertEqual(self.hub.agent.recent()["state"],"expired")
        new = await self.offer("5分钟后提醒我喝水")
        self.assertIn("已安排",await self.chat(new))
        self.assertEqual(self.hub.agent.recent()["state"],"scheduled")

    async def test_health_rechecks_credential_before_first_watch_poll(self):
        await self.setup_pair()
        enroll(self.db, "revoke", self.identity)
        for path in ("/health", "/ready"):
            resp = await self.server.get(path)
            state = await resp.json()
            self.assertFalse(state["device"])
            self.assertFalse(state["ready"])
            self.assertEqual(state["uplink"],"disconnected")
            self.assertEqual(resp.status, 503 if path == "/ready" else 200)

    async def test_client_close_clears_health_and_peer(self):
        await self.setup_pair()
        await self.ws.close()
        await wait(lambda:self.g.active is None)
        state = await (await self.server.get("/health")).json()
        self.assertFalse(state["device"])
        self.assertEqual(state["uplink"], "disconnected")
        self.assertIsNone(self.g.link.control)
        self.assertEqual((await self.post("revoke"))["outcome"],"unknown")

    async def test_late_hub_gets_only_the_live_candidate(self):
        await self.rover()
        await self.desktop()
        self.assertEqual(await self.say("你好"), "我在。")
        await wait(lambda:self.hub.session.pending)
        self.assertEqual(self.hub.session.pending,self.g.alias)
        await self.ws.close()
        await wait(lambda:self.hub.session.pending is None)
        r = await self.pc.post("/api/v4/update",headers=rt.DESKTOP,json=dict(op="pair",value=self.g.alias))
        self.assertEqual(r.status,400)
        self.assertFalse(self.hub.session.prefs["paired"])

    async def test_delayed_proof_rechecks_registry_before_reply(self):
        await self.slow_proof(revoke=True)

    async def test_slow_confirmation_cannot_outlive_its_session(self):
        await self.slow_proof(revoke=False)

    async def slow_proof(self, revoke):
        await self.setup_pair()
        await self.chat("开启记忆对照")
        code = await self.offer("记住我的饮品是水然后核对")
        entered, release = asyncio.Event(),asyncio.Event()
        answer = bian_condition.answer

        async def delayed(*args):
            reply = await answer(*args)
            entered.set()
            await release.wait()
            return reply

        with patch.object(bian_condition, "answer", delayed):
            job = asyncio.create_task(self.chat(code))
            try:
                await asyncio.wait_for(entered.wait(),1)
                if revoke:
                    enroll(self.db, "revoke", self.identity)
                else:
                    await self.ws.close()
                    await self.rover()
            finally:
                release.set()
                reply = await job
        self.assertNotIn("已保存",reply)
        self.assertIsNone(self.hub.agent.fact("饮品"))
        self.assertFalse(self.sent)

    async def test_delayed_bridge_command_from_old_peer_is_rejected(self):
        await self.setup_pair()
        data = dict(id=secrets.token_hex(16),op="agent",device=self.g.alias,
                    epoch=self.hub.session.epoch,peer_session=self.sid,
                    cmd="安排听歌并核对",trace=secrets.token_hex(16))
        await self.ws.close()
        await self.rover()
        self.assertEqual(await self.hub.dispatch(dict(data,expires=time.time()+2)),{})
        self.assertIsNone(self.hub.agent.recent())
