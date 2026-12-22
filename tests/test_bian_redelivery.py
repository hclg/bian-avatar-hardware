"""Bounded delivery semantics. All devices, desktop launches and priced calls are substitutes."""
import asyncio
from contextlib import closing
import json
import sqlite3
import unittest
from unittest.mock import AsyncMock, patch

import test_bian_runtime as rt
from bian_gateway import Gateway
from bian_hub import Hub
from bian_limits import Deliveries
from bian_meter import combined
from dialogue_offline import wait_for


class Redelivery(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = rt.Offline.asyncSetUp
    client, connect, text = rt.Offline.client, rt.Offline.connect, rt.Offline.text
    answer, post, pair = rt.Offline.answer, rt.Offline.post, rt.Offline.pair

    async def test_half_open_window_same_process_and_restart(self):
        path = self.journal.with_name("events")
        with patch("bian_limits.time") as clock:
            for storage in (None, path):
                clock.monotonic.return_value = 8
                clock.time.return_value = 900
                guard = Deliveries(storage, "profile")
                self.assertEqual(await guard.admit("request"), "new")
                clock.monotonic.return_value = 127.999
                clock.time.return_value = 1019.999
                self.assertEqual(await guard.admit("request"), "duplicate")
                if storage:
                    guard = Deliveries(storage, "profile")
                    self.assertEqual(await guard.admit("request"), "duplicate")
                clock.monotonic.return_value = 128
                clock.time.return_value = 1020
                self.assertEqual(await guard.admit("request"), "new")

    async def test_deleted_storage_or_table_cannot_grant_a_second_delivery(self):
        for fault in ("removed", "dropped", "deleted"):
            with self.subTest(fault=fault):
                path = self.journal.with_name(fault)
                guard = Deliveries(path, "profile")
                self.assertEqual(await guard.admit("first"), "new")
                if fault == "removed":
                    path.unlink()
                else:
                    with closing(sqlite3.connect(path)) as db, db:
                        db.execute("DROP TABLE delivered" if fault == "dropped" else "DELETE FROM delivered")
                self.assertNotEqual(await guard.admit("first"), "new")
                if fault != "deleted":
                    self.assertEqual(await guard.admit("other"), "unavailable")
                if fault == "removed":
                    self.assertFalse(path.exists())

    async def test_live_process_refuses_clock_jump_and_ignored_insert(self):
        path = self.journal.with_name("jump")
        guard = Deliveries(path, "profile")
        self.assertEqual(await guard.admit("original"), "new")
        with patch("bian_limits.time.time",return_value=4_000_000_000):
            self.assertEqual(await guard.admit("original"), "duplicate")
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TRIGGER discard BEFORE INSERT ON delivered BEGIN SELECT RAISE(IGNORE); END")
        self.assertEqual(await guard.admit("other"), "unavailable")

    async def test_lost_app_receipt_then_both_roles_restart(self):
        db = self.journal.with_name("hub")
        def launch(app):
            self.launches.append(app)
            return 200, dict(ok=True, running=True)
        for i in range(2):
            self.g = Gateway(self.cfg)
            self.server = await self.client(self.g.application())
            address = str(self.server.make_url("/bian/hub")).replace("http:", "ws:")
            self.hub = hub = Hub(dict(database=str(db), profile="p", bridge_url=address, apps=["qqmusic"],
                           journal=str(self.journal.with_name("hub-log"))), launch=launch)
            self.pc = await self.client(hub.application())
            await wait_for(lambda: self.g.link.socket is not None)
            sock = await self.connect()
            if not i:
                await self.pair()
                original = hub.dispatch
                async def lose(data):
                    reply = await original(data)
                    if data["op"] == "app":
                        await hub.control.socket.close()  # effect completed, reply never transmitted
                    return reply
                hub.dispatch = lose
            await self.text(sock, "彼岸打开QQ音乐", event_id="original")
            reply = await self.answer(sock)
            self.assertEqual(self.launches, ["qqmusic"])
            self.assertNotIn("正在运行", reply)
            await sock.close()
            await self.pc.close()
            await self.server.close()
        summary = combined([self.journal.with_name("hub-log")])
        self.assertEqual(summary["by_stage"]["tool.desktop"]["calls"], 1)
        self.assertNotIn("original", str(db.read_bytes()))

    async def test_timeout_after_effect_no_success_or_resubmit(self):
        def timeout(app):
            self.launches.append(app)
            raise TimeoutError()
        hub = Hub(dict(database=str(self.journal.with_name("hub")), apps=["qqmusic"],
                       journal=str(self.journal)), launch=timeout)
        self.pc = await self.client(hub.application())
        data = dict(message="打开QQ音乐",event_id="lost")
        reply = (await self.post("chat",**data))["reply"]
        self.assertIn("未确认",reply)
        r = await self.pc.post("/api/v4/stream",headers=rt.DESKTOP,json=data)
        self.assertEqual(r.status,409)
        self.assertEqual(self.launches,["qqmusic"])
        report = combined([self.journal])
        self.assertEqual(report["by_stage"]["tool.desktop"]["calls"],1)
        self.assertNotIn("verified",report["outcomes"])

    async def test_quota_different_content_same_id_and_new_events(self):
        cfg = dict(database=str(self.journal.with_name("hub")), journal=str(self.journal),
                   budget_database=str(self.journal.with_name("budget")), cloud_calls_per_day=2,
                   llm=dict(url="https://count.invalid",model="fixture",cloud=True),
                   prices=dict(input=1, output=2))
        hub = Hub(cfg)
        self.pc = await self.client(hub.application())
        value = json.dumps(dict(choices=[dict(message=dict(content="答复"))],
                                usage=dict(prompt_tokens=4,completion_tokens=1)))
        with patch("bian_providers.request",return_value=value) as model:
            async def send(event,text="第一个问题"):
                r = await self.pc.post("/api/v4/chat",headers=rt.DESKTOP,
                                       json=dict(event_id=event,message=text))
                return r.status
            statuses = await asyncio.gather(*(send("same") for _ in range(8)))
            self.assertEqual(sorted(statuses),[200]+[409]*7)
            self.assertEqual(await send("same","另一句"),409)
            self.assertEqual(await send("new"),200)
            self.assertEqual(await send("third"),200)
            self.assertEqual(model.await_count,2)
        summary = combined([self.journal])
        self.assertEqual(summary["costs_and_counts"]["llm_attempts"],2)
        self.assertEqual(summary["units"]["input"],8)
        self.assertAlmostEqual(summary["costs_and_counts"]["known_cost"],.000012)
        with closing(sqlite3.connect(cfg["budget_database"])) as db:
            self.assertEqual(db.execute("select sum(calls) from usage_days").fetchone(),(2,))

    async def test_stops_and_revocation_bypass_unavailable_storage(self):
        hub = Hub(dict(database=":memory:"))
        self.pc = await self.client(hub.application())
        hub.delivery.admit = AsyncMock(return_value="unavailable")
        hub.control.call = AsyncMock(return_value={})
        for message in ("急停","撤销运动授权"):
            self.assertIn("未确认",(await self.post("stream",message=message,event_id="same"))["reply"])
        hub.delivery.admit.assert_not_called()
        self.assertEqual(hub.control.call.await_count,2)
