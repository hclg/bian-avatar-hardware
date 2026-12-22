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
        if source in ("电量", "音量"):
            result = dict(condition=source+"低于47", field=field)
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
        if fault == "ambiguous_time":
            state["battery"]["timestamp"] = state["sampled_at"]-.3
        if fault == "no_stamp":
            state.pop("sampled_at")
        if fault == "missing":
            state.pop("battery")
        if fault == "unsupported":
            state["battery"]["supported"] = False
        if fault == "absent":
            state["has_battery"] = False
        if fault == "voltage":
            state["battery"]["unit"] = "mV"
        if fault == "percent":
            state["battery"]["percentage"] = level+1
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
        for fault in ("unsupported", "absent", "voltage", "percent", "no_stamp", "ambiguous_time", "stale", "missing", "conflict", "duplicate", "cancel", "timeout", None):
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

    async def test_explicit_local_rules_without_a_model(self):
        self.g.cfg["condition_reads"] = True
        await self.add_hub(agent=True, profile="rules", rule_conditions=True, prefer_rules=False)
        self.sock = await self.connect(mcp=True)
        device = Device()
        for _ in range(2):
            await self.sock.send_json(device.reply(await self.sock.receive_json(timeout=2)))
        await self.g.active.discovery
        await self.pair()
        agent = self.hub.agent
        text = "若音量超过50就核对是否记录了称呼"
        with patch("bian_plan.request", side_effect=AssertionError("no model")):
            await self.hub.desktop("规划"+text)
            await self.hub.desktop("规划按规则"+text+"然后启动WeGame")
            self.assertIsNone(agent.recent())
            await self.hub.desktop("规划按规则"+text)
            row = agent.recent()
            self.assertEqual(row["state"], "pending")
            answer = asyncio.create_task(self.hub.desktop("确认任务"+row["code"]))
            msg = device.reply(await self.sock.receive_json(timeout=2))
            data = dict(device.state(), sampled_at=time.time())
            msg["payload"]["result"]["content"][0]["text"] = json.dumps(data)
            await self.sock.send_json(msg)
            self.assertIn("是、否", await answer)
            self.assertEqual(device.queries, 1)
            self.assertEqual(self.launches, [])

    async def test_disabled_rules_cannot_fall_back_to_model_and_bridge_loss(self):
        await self.start()
        with patch("bian_plan.request", side_effect=AssertionError("no model")):
            await self.hub.desktop("规划按规则若电量低于47就检查颜色")
        self.assertIsNone(self.a.recent())
        key = await self.offer()
        await self.g.link.socket.close()
        async with asyncio.timeout(2):
            while self.hub.connected:
                await asyncio.sleep(.005)
        await self.hub.desktop(key)
        self.read.assert_not_called()
        self.assertEqual(self.device.queries, 0)
        self.assertNotEqual(self.a.recent()["state"], "verified")

    async def test_receipt_wrong_epoch_age_and_spoofed_value(self):
        from types import SimpleNamespace
        class Socket:
            closed = False
            async def send_json(sock, msg):
                reply = dict(ok=True, probe="battery", age=0, value=25, session=msg["session"],
                             device=msg["device"], epoch=msg["epoch"])
                reply.update(invalid)
                probe.receive(dict(id=msg["id"], probe_result=reply))
        hub = SimpleNamespace(connected=True, peer=("registered","active"), sensor_session="active", control=SimpleNamespace(socket=Socket()),
            session=SimpleNamespace(epoch="current", prefs=dict(paired="registered")))
        probe = cond.Probe(hub)
        invalid = {}
        self.assertEqual(await probe.check("battery", session="active"), 25)
        for invalid in (dict(session="old"), dict(epoch="old"), dict(device="other"), dict(age=2), dict(age=-1),
                        dict(stale=True), dict(value=True), dict(probe="volume"), dict(ok=1), dict(value=112)):
            self.assertIsNone(await probe.check("battery", session="active"))
        hub.session.prefs["paired"] = ""
        self.assertIsNone(await probe.check("battery"))

    async def test_conflicting_outer_receipt_rejected_before_sql_and_ws_dispatch(self):
        from bian_link import record
        await self.start()
        ident = secrets.token_hex(16)
        await self.post("build", op="begin", id=ident, kind="firmware")
        async with self.pc.post("/api/v4/build", headers=rt.DESKTOP,
                data='{"id":"'+ident+'","op":"end","code":1,"code":0}') as response:
            self.assertEqual(response.status, 400)
        self.assertIsNone(self.hub.receipts.passed("firmware"))
        with self.assertRaises(ValueError):
            record('{"id":"x","probe_result":{"value":76,"value":2}}')
        with self.assertRaises(ValueError):
            record('{"payload":{"result":{},"result":{}}}')

    def test_span_binding_units_and_negation(self):
        literal = "音量不低于百分之二十一"
        goal = "若"+literal+"就检查称呼"
        result = cond.parse(goal)
        self.assertEqual(result, ("volume",">=21",True,"称呼"))
        self.assertIn("音量不低于21%", bian_plan.describe(cond.steps(result)))
        for change in ("音量低于百分之二十一", "音量不低于百分之二十", "音量不低于二十一",
                       "音量不低于21%", "电量不低于百分之二十一", "unknown"):
            with self.assertRaises(ValueError):
                cond.bind(dict(condition=change,field="称呼"), result, goal)
        data = dict(condition=literal,field="称呼")
        self.assertEqual(cond.bind(data,result,goal),cond.steps(result))
        for forged in (dict(data,value=0), dict(data,field="音乐"), dict(data,source="音量")):
            with self.assertRaises(ValueError):
                cond.bind(forged,result,goal)
        for level in ("01", "0.5", "二十十", "101%", "百分之三%", "35毫伏", "5dB", "负一"):
            self.assertIsNone(cond.parse("如果电量不高于"+level+"则查询颜色"))
        for text in ("如果电量不足15%就不要查饮品", "如果电量不超过15%就检查音乐并打开应用",
                     "电量不少于15%或音量低于60%才查称呼", "若电量不是低于三十则核对称呼"):
            self.assertIsNone(cond.parse(text))

    async def test_ambiguous_numeric_never_spends_model_budget(self):
        await self.start()
        with patch("bian_plan.request", side_effect=AssertionError("model invoked")):
            for goal in ("如果电量不高于百分之三十%就检查颜色", "电量太低就核对颜色",
                         "音量小于30分贝就打开微信", "电量高于20%就不要查颜色"):
                await self.hub.desktop("规划"+goal)
        self.read.assert_not_called()
        self.assertFalse(self.device.queries)

    def test_condition_cannot_be_dropped_or_added(self):
        unconditional = [dict(tool="remembered", arg="颜色", when="always")]
        for goal in ("电量充足就检查颜色", "当电量不足时检查颜色", "假如昨天失败则检查颜色"):
            with self.assertRaises(ValueError):
                bian_plan.verify_dependencies(goal, unconditional)
        for bad in ("电量低于101就检查颜色", "若电量高于0就检查颜色再启动应用", "若电量低于0.9就检查颜色"):
            self.assertIsNone(cond.parse(bad))
        with self.assertRaises(ValueError):
            cond.bind({"source":"音量", "field":"颜色", "value":12}, cond.parse("音量大于4才查颜色"))
