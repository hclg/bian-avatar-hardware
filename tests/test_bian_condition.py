"""Synthetic condition evidence over the real Hub/bridge/MCP. No applications."""
import asyncio
import json
import secrets
import time
import unittest
from unittest.mock import patch

import test_bian_runtime as rt
import bian_condition as cond
import bian_plan
from status_peer import Device


class Plan(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = rt.Offline.asyncSetUp
    client, connect = rt.Offline.client, rt.Offline.connect
    post, pair, add_hub = rt.Offline.post, rt.Offline.pair, rt.Offline.add_hub

    async def start(self):
        self.g.cfg["condition_reads"] = True
        await self.add_hub(agent=True, profile="one", planner=dict(
            url="http://127.0.0.1:1/v1", model="fixture", calls_per_day=40,
            paired_conditions=True, constrained=True))
        self.device = Device()
        self.sock = await self.connect(mcp=True)
        for _ in range(2):
            await self.sock.send_json(self.device.reply(await self.sock.receive_json(timeout=2)))
        await self.g.active.discovery
        await self.pair()
        self.a = self.hub.agent
        self.read = self.enterContext(patch.object(self.a, "fact", wraps=self.a.fact))
        self.addCleanup(self.assertEqual, self.launches, [])

    async def offer(self, goal="若电量低于47就检查颜色", source="电量", field="颜色", ok=True):
        result = dict(source=source, field=field)
        raw = json.dumps(dict(choices=[dict(message=dict(content=json.dumps(result)))]))
        with patch("bian_plan.request", return_value=raw):
            reply = await self.hub.desktop("规划"+goal)
        row = self.a.recent()
        self.assertEqual(row["state"] == "pending", ok, reply)
        if ok:
            return "确认任务"+row["code"]

    async def sensor(self, level, fault=None):
        self.read.reset_mock()
        code = await self.offer()
        pending = asyncio.create_task(self.hub.desktop(code))
        msg = self.device.reply(await self.sock.receive_json(timeout=2))
        result = msg["payload"]["result"]
        state = dict(battery=dict(level=level), sampled_at=time.time())
        if fault == "stale":
            state["sampled_at"] -= 8
        if fault == "no_stamp":
            state.pop("sampled_at")
        if fault == "missing":
            state.pop("battery")
        if fault == "conflict":
            result["structuredContent"] = dict(state, battery=dict(level=88))
        if fault == "duplicate":
            state["battery"] = dict(level=4)
        if fault == "cancel":
            await self.hub.desktop("取消任务")
        result["content"][0]["text"] = json.dumps(state)
        if fault == "duplicate":
            result["content"][0]["text"] = result["content"][0]["text"].replace('"level":', '"level":98,"level":')
        if fault != "timeout":
            await self.sock.send_json(msg)
        reply = await asyncio.wait_for(pending, 4)
        self.assertIn("需要有效", await self.hub.desktop(code))
        self.assertFalse(self.hub.probe.pending)
        return reply, self.a.recent()["state"]

    async def test_true_false_equality_and_live_approval(self):
        await self.start()
        for level in (0, 46, 47, 100):
            reply, state = await self.sensor(level)
            self.assertEqual(state, "verified", reply)
            self.assertIn("是、否" if level < 47 else "否、跳过", reply)
            self.assertEqual(self.read.call_count, int(level < 47))

    async def test_unknown_cancel_conflict_do_not_run_or_resume(self):
        await self.start()
        for fault in ("no_stamp", "stale", "missing", "conflict", "duplicate", "cancel", "timeout", None):
            reply, state = await self.sensor(21 if fault else True, fault)
            self.assertEqual(state, "cancelled" if fault == "cancel" else "failed", reply)
            self.assertNotIn("核对记录", await self.hub.desktop("继续任务"))
            self.read.assert_not_called()

    async def test_scope_and_changed_spec(self):
        await self.start()
        await self.offer(field="饮品", ok=False)
        await self.offer(source="音量", ok=False)
        await self.offer("如果电量低于47就启动QQ音乐", ok=False)
        code = await self.offer()
        with self.a.db:
            self.a.db.execute("UPDATE plan_steps SET spec=replace(spec,'<47','<99')")
        await self.hub.desktop(code)
        self.assertEqual(self.a.recent()["state"], "denied")
        self.g.cfg["condition_reads"] = False
        await self.hub.desktop(await self.offer())
        self.assertEqual(self.a.recent()["state"], "failed")
        self.assertEqual(self.device.queries, 0)
        self.read.assert_not_called()

    async def test_paired_build_receipt_polarity_and_freshness(self):
        await self.start()
        async def check(code, fault=None):
            self.read.reset_mock()
            ident = secrets.token_hex(16)
            await self.post("build", op="begin", kind="desktop", id=ident)
            await self.post("build", op="end", id=ident, code=code)
            receipts = self.hub.receipts.recent
            if fault == "old":
                a, b, c, d, e = receipts["desktop"]
                receipts["desktop"] = (a, b, c-61, d, e)
            elif fault == "conflict":
                await self.post("build", op="end", id=ident, code=0)
            elif fault == "new":
                await self.post("build", op="begin", kind="desktop", id=secrets.token_hex(16))
            key = await self.offer("如果桌面构建失败则查颜色", source="桌面")
            reply = await self.hub.desktop(key)
            self.assertEqual(self.a.recent()["state"], "failed" if fault else "verified", reply)
            self.assertEqual(self.read.call_count, int(bool(code) and not fault))

        await check(0)
        await check(1)
        for issue in ("old", "conflict", "new"):
            await check(1, issue)

    def test_condition_cannot_be_dropped_or_added(self):
        unconditional = [dict(tool="remembered", arg="颜色", when="always")]
        for goal in ("电量充足就检查颜色", "当电量不足时检查颜色", "假如昨天失败则检查颜色"):
            with self.assertRaises(ValueError):
                bian_plan.verify_dependencies(goal, unconditional)
        for bad in ("电量低于101就检查颜色", "若电量高于0就检查颜色再启动应用", "若电量低于0.9就检查颜色"):
            self.assertIsNone(cond.parse(bad))
        with self.assertRaises(ValueError):
            cond.bind({"source":"音量", "field":"颜色", "value":12}, cond.parse("音量大于4才查颜色"))
