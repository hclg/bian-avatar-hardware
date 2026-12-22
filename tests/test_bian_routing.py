"""Real loopback paths and counted local-only proposals. No model, robot or app required."""
import json
import operator
import re
from pathlib import Path
import secrets
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import test_bian_runtime as rt
import bian_condition as cond
import bian_plan
from routing_offline import Comparison
from compound_cases import CASES, HOLDOUT
from routing_cases import TASKS, CORRECT


class Routing(unittest.IsolatedAsyncioTestCase):
    def test_frozen_comparisons_follow_spoken_order(self):
        operators = {"<":operator.lt, ">":operator.gt, "<=":operator.le, ">=":operator.ge}
        for _, _, _, terms, _, _, battery, volume, flags in TASKS+CORRECT:
            sample = dict(battery=battery, volume=volume)
            for term, expected in zip(terms, flags, strict=True):
                name, op, number = re.fullmatch(r"(battery|volume)([<>]=?)([0-9]+)", term).groups()
                self.assertEqual(operators[op](sample[name], int(number)), expected, term)

    async def start(self, **options):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        loop = Comparison(root, rt.OPUS, "ordinary", dict(url="http://127.0.0.1:1", model="local"))
        original = loop.configure

        def configure(config):
            original(config)
            config["planner"].update(calls_per_day=1)
            config.update(options)

        loop.configure = configure
        await self.enterAsyncContext(loop.opened())
        self.propose = self.enterContext(patch("bian_plan.request", new_callable=AsyncMock))
        self.chat = self.enterContext(patch("bian_providers.Providers.chat", new_callable=AsyncMock,
                                           return_value="unexpected"))
        self.addCleanup(self.chat.assert_not_awaited)
        return loop

    def test_bounded_source_choices_cannot_authorize_an_incomplete_predicate(self):
        for goal, span, _, _, _, field, *_ in CASES+HOLDOUT:
            values = cond.source_spans(goal)
            self.assertEqual(len(values), 4)
            self.assertEqual(values[-1], "unknown")
            self.assertIn(span, values)
            rule = cond.parse_pair(goal)
            for value in values:
                if value != "unknown":
                    self.assertIn(value, goal)
                if value != span:
                    with self.assertRaises(ValueError):
                        cond.bind(dict(condition=value,field=field), rule, goal)
        for text in ("若音量高于25就查饮品", "若音量超过30%且电量少于70就开游戏"):
            with self.assertRaises(ValueError):
                cond.source_spans(text)

    def test_diagnostics_do_not_convert_partial_choices_to_success(self):
        from compound_offline import span_issue
        goal, span, *_ = CASES[0]
        first, _, second, _ = cond.source_spans(goal)
        for choice, label in ((first, "incomplete"), (second, "incomplete"), (None, "missing"),
                              (goal, "surrounding"), (span+"!", "added"), (first+second, "join_or_order"),
                              (first+"或其他", "right_changed_or_missing")):
            self.assertEqual(span_issue(choice, span, goal), label)

    def test_invalid_or_misplaced_switches(self):
        from bian_runtime import check
        with self.assertRaises(ValueError):
            check(dict(role="gateway", prefer_rules=True))
        for bad in (dict(prefer_rules=True), dict(prefer_rules="true", rule_conditions=True)):
            with self.assertRaises(ValueError):
                bian_plan.check(dict(agent=True, **bad))
        for flag in (True, "true"):
            with self.assertRaises(ValueError):
                bian_plan.check(dict(agent=True, planner=dict(
                    url="http://127.0.0.1:1", model="local", calls_per_day=1,
                    constrained=True, paired_conditions=False, condition_candidates=flag)))

    async def test_partial_choice_is_not_a_rule_fallback_or_a_second_attempt(self):
        loop = await self.start()
        loop.agent.planner.cfg["condition_candidates"] = True
        goal, _, _, _, _, field, *_ = CASES[0]
        spans = cond.source_spans(goal)
        self.propose.return_value = response(spans[0], field)
        result = await loop.say("彼岸规划按模型"+goal)
        self.assertIn("未生成", result)
        self.propose.assert_awaited_once()
        schema = self.propose.await_args.kwargs["json"]["response_format"]["schema"]
        self.assertEqual(schema["properties"]["condition"], {"enum":spans})
        self.assertIn("unknown", schema["properties"]["field"]["enum"])
        self.assertEqual(loop.agent.recent()["state"], "failed")
        self.assertEqual(loop.device.queries, 0)
        loop.read.assert_not_called()

    async def test_available_or_spent_chat_cannot_change_conditional_admission(self):
        from bian_meter import combined
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        loop = Comparison(root, rt.OPUS, "ordinary", None)
        def configure(cfg):
            cfg.update(llm=dict(url="https://count.invalid", model="count", cloud=True),
                       budget_database=str(root/"budget"), cloud_calls_per_day=1, prices=dict(input=2, output=4))
        loop.configure = configure
        await self.enterAsyncContext(loop.opened())
        # Count at the transport boundary. Never resolve a host or open a cloud socket.
        counted = self.enterContext(patch("bian_providers.request", new_callable=AsyncMock))
        counted.return_value = json.dumps(dict(choices=[dict(message=dict(content="本地计数替身"))],
                                               usage=dict(prompt_tokens=10, completion_tokens=2)))
        goal = CASES[0][0]
        for i in range(2):
            self.assertIn("待确认", await loop.desktop(goal))
            self.assertIn("已取消", await loop.desktop("取消任务"))
            self.assertIn("待确认", await loop.say("彼岸"+goal))
            self.assertIn("已取消", await loop.desktop("取消任务"))
            self.assertIn("明确", await loop.desktop("若电量低就核对称呼"))
            self.assertEqual(counted.await_count, i)
            reply = await loop.desktop("做个计算")
            self.assertIn("本地计数替身" if i == 0 else "未配置", reply)
        counted.assert_awaited_once()
        await loop.gateway.meter.drain()
        summary = combined(loop.journals)["by_stage"]
        self.assertNotIn("llm.agent", summary)
        self.assertEqual(summary["llm.primary"]["known_cost"], 28/1_000_000)
        self.assertEqual(loop.device.queries, 0)

    async def test_no_inference_or_chat_on_either_entry(self):
        loop = await self.start()
        for channel, prefix in (("stream", False), ("gateway", False), ("stream", True), ("gateway", True)):
            goal = "如果音量不超过30%或电量高于百分之六十就检查颜色"
            reply, private = await loop.submit(channel, goal, prefix)
            self.assertIn("待确认", reply)
            self.assertIsNot(private, False)
            self.assertIn("已取消", await loop.desktop("取消任务"))
        self.propose.assert_not_awaited()
        self.assertEqual(loop.device.queries, 0)
        self.assertFalse(loop.hub.session.messages)

    async def test_compatibility_and_disabled_rules_never_fall_through(self):
        loop = await self.start(prefer_rules=False)
        goal, literal, _, _, _, field, *_ = CASES[0]
        self.assertNotIn("待确认", await loop.desktop(goal))
        self.propose.assert_not_awaited()
        self.propose.return_value = response(literal, field)
        self.assertIn("待确认", await loop.desktop("规划"+goal))
        await loop.desktop("取消任务")
        self.assertIn("待确认", await loop.desktop("规划按规则"+goal))
        self.propose.assert_awaited_once()
        await loop.desktop("取消任务")
        loop.agent.planner.rules = False
        self.assertNotIn("待确认", await loop.desktop("规划按规则"+goal))
        self.propose.assert_awaited_once()

    async def test_rejected_proposal_and_spent_budget_cannot_select_rules(self):
        loop = await self.start()
        goal, literal, _, _, _, field, *_ = CASES[0]
        self.propose.return_value = response(literal.split("且")[0], field)
        for _ in range(2):
            self.assertIn("未生成", await loop.desktop("规划按模型"+goal))
            self.assertEqual(loop.agent.recent()["state"], "failed")
        self.propose.assert_awaited_once()
        self.assertEqual(loop.device.queries, 0)
        self.assertIn("待确认", await loop.desktop(goal))
        self.propose.assert_awaited_once()
        self.assertEqual(loop.agent.db.execute("select sum(calls) from plan_budget").fetchone()[0], 1)

    async def test_gateway_literal_and_unsupported_clauses_never_infer(self):
        loop = await self.start()
        for goal in ("若音量小于5，6就查饮品", "若音量超过六就查颜色然后打开QQ音乐",
                     "如果电池电量不低于9就别核对音乐", "若温度高于30就查颜色",
                     "如果固件构建通过且桌面构建失败再检查饮品", "若湿度不大就不要核对称呼",
                     "若电量小于3.5%才查称呼", "若电量低于三十就检查我的颜色和饮品",
                     "如果室温低于二十就告诉我饮品偏好", "若今天晴天就读出我的称呼",
                     "若音量超过五且电量低于十一则检查音乐并记住我的颜色是绿"):
            for channel in ("stream", "gateway"):
                reply, private = await loop.submit(channel, goal)
                self.assertNotIn("待确认", reply)
                self.assertIsNot(private, False)
        self.propose.assert_not_awaited()
        self.assertIsNone(loop.agent.recent())
        loop.read.assert_not_called()
        self.assertFalse(loop.gateway.active.history)

    async def test_reconnect_between_build_offer_and_confirmation(self):
        loop = await self.start()
        ident = secrets.token_hex(16)
        for op in ("begin", "end"):
            fields = dict(kind="desktop") if op == "begin" else dict(code=0)
            r = await loop.pc.post("/api/v4/build", headers=loop.auth(), json=dict(id=ident, op=op, **fields))
            r.raise_for_status()
        goal = "检查最近一次桌面构建，若通过再查颜色"
        self.assertIn("待确认", await loop.desktop(goal))
        key = "确认任务"+loop.agent.recent()["code"]
        await loop.ws.close()
        await loop.connect()
        self.assertIn("重新发起", await loop.desktop(key))
        loop.read.assert_not_called()
        self.propose.assert_not_awaited()

    async def test_marker_inside_preference_is_not_a_condition(self):
        loop = await self.start()
        self.assertIn("确认", await loop.desktop("记住我的称呼是小若并核对"))
        self.assertEqual(loop.agent.recent()["field"], "称呼")
        self.assertIn("已取消", await loop.desktop("取消任务"))
        self.propose.assert_not_awaited()

    async def test_disabled_or_changed_capability_during_inference(self):
        loop = await self.start()
        goal = "若音量超过三就查称呼"
        before = loop.hub.sensor_session
        loop.hub.sensor_session = None
        self.assertNotIn("待确认", await loop.desktop("规划按模型"+goal))
        self.propose.assert_not_awaited()
        loop.hub.sensor_session = before

        async def switch(*args, **kwargs):
            loop.hub.sensor_session = secrets.token_hex(16)
            return response("音量超过三", "称呼")

        self.propose.side_effect = switch
        self.assertIn("未生成", await loop.desktop("规划按模型"+goal))
        self.propose.assert_awaited_once()
        loop.read.assert_not_called()
        self.assertEqual(loop.device.queries, 0)


def response(span, field):
    doc = json.dumps(dict(condition=span, field=field))
    return json.dumps(dict(choices=[dict(message=dict(content=doc))]))
