"""Credential-free loopback tests for the local pairing UI and its two-step recovery."""
import asyncio
import hashlib
import hmac
import os
import secrets
import time
from unittest.mock import patch
import unittest

from aiohttp import web

import test_bian_runtime as rt
import test_bian_lifecycle as life
import bian_condition
from bian_identity import active, enroll


class Pairing(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = life.Lifecycle.asyncSetUp
    gateway, credential = life.Lifecycle.gateway, life.Lifecycle.credential
    client, post, pair = rt.Offline.client, rt.Offline.post, rt.Offline.pair
    desktop, rover, setup_pair = life.Lifecycle.desktop, life.Lifecycle.rover, life.Lifecycle.setup_pair
    say, chat, offer = life.Lifecycle.say, life.Lifecycle.chat, life.Lifecycle.offer
    text, answer = rt.Offline.text, rt.Offline.answer

    async def state(self):
        resp = await self.pc.get("/api/v4/state", headers=rt.DESKTOP)
        self.assertEqual(resp.status,200)
        return await resp.json()

    async def reject(self, **payload):
        resp = await self.pc.post("/api/v4/update", headers=rt.DESKTOP, json=payload)
        self.assertIn(resp.status,(400,409,503))

    async def test_legacy_hello_cannot_turn_historical_binding_into_connected_state(self):
        sent = asyncio.Event()
        old = "a"*12
        async def legacy(request):
            ws = web.WebSocketResponse()
            await ws.prepare(request)
            await sent.wait()
            await ws.send_json(dict(id=secrets.token_hex(16), op="hello", device=old, expires=time.time()+2))
            async for packet in ws:
                self.assertEqual(packet.json()["result"], {})
            return ws
        app = web.Application()
        app.router.add_get("/bian/hub", legacy)
        self.server = await self.client(app)
        self.hub = life.Hub(dict(database=":memory:", bridge_url=str(
            self.server.make_url("/bian/hub")).replace("http:", "ws:")))
        self.hub.session.bridge(dict(op="hello",device=old))
        self.hub.session.update(dict(op="pair",value=old))
        self.pc = await self.client(self.hub.application())
        await life.wait(lambda:self.hub.connected)
        sent.set()
        await life.wait(lambda:self.hub.seen)
        state = await self.state()
        self.assertEqual(state["prefs"]["paired"],"")
        self.assertIsNone(state["candidate"])
        self.assertEqual(state["pairing"]["stored"],"legacy")
        self.assertEqual(state["pairing"]["status"],"upgrade_required")
        self.assertIn("成套升级",state["pairing"]["message"])
        self.assertFalse(state["pairing"]["authorized"])
        self.assertEqual((await self.pc.get("/ready")).status,503)
        await self.reject(op="pair",value=old)
        await self.reject(op="discover")

    async def test_new_gateway_distinguishes_old_hub_from_working_bridge(self):
        async with self.server.ws_connect("/bian/hub",headers={
                "Authorization":"Bearer "+os.environ["BIAN_LINK_TOKEN"]}) as old:
            await self.rover()
            health = await (await self.server.get("/health")).json()
            self.assertTrue(health["device"] and health["bridge"])
            self.assertFalse(health["ready"])
            self.assertEqual(health["pairing_protocol"],"upgrade_required")
            self.assertEqual((await self.server.get("/ready")).status,503)
            await old.send_json(dict(manual=True,op="stop",id=secrets.token_hex(16)))
            self.assertFalse((await old.receive_json(timeout=1))["manual_result"].get("ok"))
        await life.wait(lambda:self.g.link.socket is None)
        await self.desktop()
        await life.wait(lambda:self.hub.session.pending)
        self.assertEqual((await self.state())["pairing"]["status"],"candidate")

    async def test_unbind_requires_explicit_discovery_and_new_consent(self):
        await self.desktop()
        await self.rover()
        initial = (await self.state())["candidate"]
        await self.pair()
        await self.chat("开启记忆对照")
        code = await self.offer("记住我的颜色是绿色并核对")
        await self.post("update",op="pair",value="")
        await self.reject(op="pair",value=initial)
        await self.reject(op="pair",value=self.g.alias)
        self.assertIsNone((await self.state())["candidate"])
        self.assertEqual(await self.say("你好"),"我在。")
        self.assertIn("配对",await self.say("安排听歌并核对"))
        self.assertIsNone((await self.state())["candidate"])
        await self.post("update",op="discover")
        state = await self.state()
        self.assertEqual(state["prefs"]["paired"],"")
        self.assertFalse(state["pairing"]["authorized"])
        self.assertNotEqual(initial,state["candidate"])
        await self.reject(op="pair",value=initial)
        await self.pair()
        self.assertTrue((await self.state())["pairing"]["authorized"])
        self.assertNotIn("已保存",await self.chat(code))
        self.assertIsNone(self.hub.agent.fact("颜色"))
        self.assertFalse(self.hub.agent.setting()["enabled"])
        self.assertFalse(self.sent or self.launches)

    async def test_revoked_before_probe_rejects_candidate_without_waiting_for_poll(self):
        await self.desktop()
        await self.rover()
        stale = (await self.state())["candidate"]
        enroll(self.db,"revoke",self.identity)
        await self.reject(op="pair",value=stale)
        self.assertFalse(self.hub.session.prefs["paired"])
        self.assertFalse(self.launches or self.sent)

    async def test_unnegotiated_32_digit_binding_also_needs_fresh_consent(self):
        previous = hmac.new(active(self.db,self.g.ident).encode("ascii"),
                            ("pair-v2:"+self.g.ident).encode("ascii"), hashlib.sha256).hexdigest()[:32]
        await self.desktop()
        self.hub.session.bridge(dict(device=previous,op="hello"))
        self.hub.session.update(dict(op="pair",value=previous))
        await self.chat("记住我叫测试乙")
        await self.rover()
        state = await self.state()
        self.assertFalse(state["pairing"]["authorized"])
        self.assertEqual(state["pairing"]["status"],"candidate")
        await self.reject(op="pair",value=previous)
        self.assertNotIn("测试乙",await self.say("我叫什么"))
        await self.pair()
        self.assertEqual(await self.say("我叫什么"),"测试乙")

    async def test_saved_binding_is_not_authority_while_offline(self):
        await self.setup_pair()
        await self.ws.close()
        await life.wait(lambda:self.hub.peer is None)
        state = await self.state()
        self.assertFalse(state["prefs"]["paired"])
        self.assertEqual(state["pairing"]["stored"],"saved")
        self.assertEqual(state["pairing"]["status"],"device_offline")
        self.assertFalse(state["pairing"]["online"] or state["pairing"]["authorized"])
        await self.reject(op="discover")
        await self.rover()
        self.assertTrue((await self.state())["pairing"]["authorized"])

    async def test_outdated_candidate_is_invalid_on_new_socket(self):
        await self.desktop()
        await self.rover()
        stale = (await self.state())["candidate"]
        await self.ws.close()
        await self.rover()
        await self.reject(op="pair",value=stale)
        await self.pair()
        self.assertTrue((await self.state())["pairing"]["authorized"])

    async def test_delayed_discovery_cannot_undo_second_unbind(self):
        await self.setup_pair()
        await self.post("update",op="pair",value="")
        started, resume = asyncio.Event(),asyncio.Event()
        original = bian_condition.answer
        async def hold(*args):
            reply = await original(*args)
            started.set()
            await resume.wait()
            return reply
        with patch.object(bian_condition,"answer",hold):
            request = asyncio.create_task(self.pc.post("/api/v4/update",headers=rt.DESKTOP,
                                                      json=dict(op="discover")))
            try:
                await asyncio.wait_for(started.wait(),1)
                await self.post("update",op="pair",value="")
            finally:
                resume.set()
                response = await request
            self.assertEqual(response.status,409)
        self.assertIsNone((await self.state())["candidate"])
        self.assertFalse(self.hub.session.prefs["paired"])

    async def test_discovery_requires_local_auth_and_no_other_parameters(self):
        await self.setup_pair()
        await self.post("update",op="pair",value="")
        resp = await self.pc.post("/api/v4/update",json=dict(op="discover"))
        self.assertEqual(resp.status,401)
        await self.reject(op="discover",value=self.g.alias)
        await self.reject(op="pair",value=None)
        self.assertIsNone((await self.state())["candidate"])
