"""Evidence, strict text binding and cancellation of a paired two-sensor query."""
import asyncio
import json
import time
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

import test_bian_runtime as rt
import bian_condition as cond
import bian_plan
import compound_offline as bench
from compound_cases import AMBIGUOUS, CASES, DENY


class Compound(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    async def start(self, model=False):
        cfg = dict(url="http://127.0.0.1:1",model="test") if model else None
        self.loopback = await self.enterAsyncContext(bench.Loop(self.root,rt.OPUS,cfg).opened())
        return self.loopback

    async def offer(self, index=0):
        loop = self.loopback
        self.assertIn("待确认", await loop.say(loop.prefix+CASES[index][0]))
        self.assertEqual(loop.device.queries,0)
        return "确认任务"+loop.agent.recent()["code"]

    async def test_all_truth_pairs_and_safe_rejections(self):
        data = await bench.run(self.root,rt.OPUS)
        self.assertEqual((data["passed"],data["attempts"],data["samples"],data["reads"]),(14,0,13,5))
        self.assertEqual(len(data["refused"]),12)
        self.assertTrue(all(r["answered"] for r in data["refused"]))

    def test_exact_semantics_and_strict_shape(self):
        for goal, span, a, b, join, field, *_ in CASES:
            rule = cond.parse_pair(goal)
            self.assertEqual(tuple(rule),(a,b,join,field,span))
            actual = cond.bind(dict(condition=span,field=field),rule,goal)
            self.assertEqual(bian_plan.validate(actual,set()),actual)
            for forged in (actual[1:], actual[::-1], [*actual[:2],dict(actual[2],tool="ensure",arg="qqmusic")],
                           [actual[0],dict(actual[1],when="1:true"),actual[2]]):
                with self.assertRaises(ValueError):
                    bian_plan.validate(forged,{"qqmusic"})
        for goal in (*AMBIGUOUS,*DENY,"音量不低于20%或电量高于40%就查询称呼",
                     "若电量低于零或音量小于101才查颜色","若电量低于2,5且音量高于33则查音乐"):
            self.assertIsNone(cond.parse_pair(goal))

    async def test_model_may_not_drop_negate_reorder_or_add(self):
        loop = await self.start(True)
        text, span, *_ = CASES[0]
        expected = dict(field="颜色",condition=span)
        responses = [dict(expected,condition=x) for x in (
            "电量不低于37%",span.replace("且","或"),span.replace("不",""),
            span.replace("37","38"),span.replace("%",""),"且".join(reversed(span.split("且"))))]
        responses += [dict(expected,field="称呼"),dict(expected,value=67),dict(steps=[])]
        for doc in responses:
            raw = json.dumps(dict(choices=[dict(message=dict(content=json.dumps(doc)))]))
            with patch("bian_plan.request",return_value=raw) as request:
                reply = await loop.say(loop.prefix+text)
                self.assertIn("未生成",reply)
                request.assert_awaited_once()
                self.assertEqual(loop.agent.recent()["state"],"failed")
        self.assertEqual(loop.device.queries,0)
        loop.read.assert_not_called()

    async def test_reconnect_even_same_device_invalidates_pending_plan(self):
        loop = await self.start()
        key = await self.offer()
        before = loop.hub.sensor_session
        await loop.ws.close()
        await loop.connect()
        self.assertNotEqual(before,loop.hub.sensor_session)
        self.assertIn("重新发起",await loop.desktop(key))
        self.assertEqual(loop.device.queries,0)
        self.assertIn("需要有效",await loop.desktop(key))
        loop.read.assert_not_called()

    async def test_threshold_approval_must_not_survive_sensor_reconnect(self):
        loop = await self.start()
        self.assertIn("待确认", await loop.desktop("规划按规则若电量低于50就检查称呼"))
        code = "确认任务"+loop.agent.recent()["code"]
        await loop.ws.close()
        await loop.connect()
        with patch.object(loop.hub.probe, "check", return_value=23) as probe:
            self.assertIn("重新发起", await loop.desktop(code))
            probe.assert_not_awaited()
        self.assertIn("需要有效", await loop.desktop(code))
        self.assertEqual(loop.device.queries, 0)
        loop.read.assert_not_called()

    async def test_cancel_during_read_blocks_late_result(self):
        loop = await self.start()
        key = await self.offer()
        async with asyncio.TaskGroup() as tasks:
            pending = tasks.create_task(loop.desktop(key))
            message = loop.device.reply(await loop.ws.receive_json(timeout=2))
            self.assertIn("已取消",await loop.desktop("取消任务"))
            await loop.ws.send_json(message)
        self.assertIn("取消",pending.result())
        self.assertEqual(loop.agent.recent()["state"],"cancelled")
        loop.read.assert_not_called()

    async def test_known_and_unknown_proofs_at_point_of_use(self):
        loop = await self.start()
        for sample in ((dict(battery=90,volume=42),time.monotonic()), None):
            key = await self.offer()
            check = loop.hub.probe.check
            async def read(source, *, session):
                if source == "live":
                    return await check(source, session=session)
                self.assertEqual(source, "levels")
                return sample
            with patch.object(loop.hub.probe,"check",side_effect=read):
                self.assertIn("未执行",await loop.desktop(key))
            self.assertEqual(loop.agent.recent()["state"],"failed")
        loop.read.assert_not_called()
        loop.device.level, loop.device.volume = 37, 61
        key = await self.offer()
        loop.read.return_value = "仅本机"
        reply = await loop.complete(key)
        self.assertIn("是、是、是",reply)
        self.assertNotIn("仅本机",reply)
        loop.read.assert_called_once_with("颜色")

    async def test_single_use_no_grant_carry_or_spec_replacement(self):
        loop = await self.start()
        key = await self.offer()
        self.assertIn("本机",await loop.say("彼岸"+key))
        self.assertIn("已有待处理",await loop.say(loop.prefix+CASES[1][0]))
        with loop.agent.db:
            loop.agent.db.execute("UPDATE plan_steps SET spec=replace(spec,'all','any')")
        self.assertIn("重新发起",await loop.desktop(key))
        self.assertEqual(loop.agent.recent()["state"],"denied")
        self.assertEqual(loop.device.queries,0)
        self.assertIsNone(loop.hub.control.ticket)
        loop.read.assert_not_called()

    async def test_incomplete_or_mismatched_envelope_does_not_admit_or(self):
        loop = await self.start()
        levels = dict(battery=99,volume=5)
        send = loop.hub.control.socket.send_json
        async def respond(request):
            if request["probe"] == "live":
                return await send(request)
            self.assertEqual(request["probe"], "levels")
            result = dict(ok=True,device=request["device"],epoch=request["epoch"],probe="levels",
                          session=request["session"],age=0,value=levels)
            result.update(fault)
            loop.hub.probe.receive(dict(id=request["id"],probe_result=result))
        for fault in (dict(value=dict(battery=99)),dict(session="other"),dict(age=2),
                      dict(value=dict(levels,volume=True)),dict(epoch="old"),dict(cached=True)):
            key = await self.offer(4)
            with patch.object(loop.hub.control.socket,"send_json",side_effect=respond):
                self.assertIn("未执行",await loop.desktop(key))
        loop.read.assert_not_called()
