"""Model, app processes, facts and device are synthetic. All requests are loopback."""
import asyncio
import json
import threading
import unittest

from aiohttp import web

import test_bian_runtime as rt
from bian_plan import validate


def step(tool, arg, when="always"):
    return dict(tool=tool, arg=arg, when=when)


RUN = step("running", "qqmusic")
START = step("ensure", "qqmusic", "1:false")
GOAL = "规划如果未运行则打开QQ音乐并检查饮品"


class Dynamic(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = rt.Offline.asyncSetUp
    client = rt.Offline.client
    add_hub = rt.Offline.add_hub
    connect = rt.Offline.connect
    post = rt.Offline.post
    pair = rt.Offline.pair
    text = rt.Offline.text
    answer = rt.Offline.answer

    async def setup_model(self, limit=6):
        self.requests = []
        self.proposal = {"steps": [RUN, START, step("remembered", "饮品", "2:true")]}
        self.repair = {"steps": [RUN]}

        async def model(req):
            body = await req.json()
            self.assertNotIn("Authorization", req.headers)
            self.assertEqual(body["max_tokens"], 384)
            msg = json.loads(body["messages"][-1]["content"])
            self.requests.append(msg)
            doc = self.repair if "failed" in msg else self.proposal
            return web.json_response({"choices": [{"message": {"content": json.dumps(doc)}}],
                                      "usage": {"prompt_tokens": 10, "completion_tokens": 12}})

        app = web.Application()
        app.router.add_post("/v1/chat/completions", model)
        model_api = await self.client(app)
        self.g.cfg["agent"] = True
        await self.add_hub(agent=True, profile="one", planner=dict(
            url=str(model_api.make_url("/v1")), model="fixture", calls_per_day=limit))
        self.a = self.hub.agent
        self.a.probe = lambda app: bool(self.launches)
        self.sock = await self.connect()
        await self.pair()

    async def propose(self):
        await self.text(self.sock, "彼岸" + GOAL)
        self.assertIn("待确认", await self.answer(self.sock))
        detail = await self.post("chat", message="查看任务")
        self.assertTrue(detail["private"])
        self.assertIn("必要时启动", detail["reply"])
        return "确认任务" + detail["reply"].split("确认任务")[1][:6]

    async def test_voice_to_pc_conditional_and_skip(self):
        await self.setup_model()
        code = await self.propose()
        self.assertFalse(self.launches)
        self.assertIn("否、是、否", (await self.post("chat", message=code))["reply"])
        self.assertIn("需要有效", await self.hub.desktop(code))
        self.assertEqual(self.launches, ["qqmusic"])
        self.assertIn("待确认", await self.hub.desktop(GOAL))
        self.assertIn("是、跳过、跳过", await self.hub.desktop("确认任务" + self.a.recent()["code"]))
        self.assertEqual(len(self.launches), 1)
        self.assertEqual(len(self.requests), 2)
        self.assertFalse(self.hub.session.messages)

    async def test_replan_only_permits_observation(self):
        await self.setup_model()
        checks = iter((False, False, False, True))
        self.a.probe = lambda app: next(checks)
        self.assertIn("核对记录", await self.hub.desktop(await self.propose()))
        self.assertEqual(self.a.recent()["state"], "verified")
        self.assertEqual(self.requests[-1], {"arg": "qqmusic", "failed": "ensure"})
        self.assertEqual(len(self.launches), 1)

    async def test_failed_replan_stays_unknown_until_readback(self):
        await self.setup_model()
        self.a.probe = lambda app: False
        self.repair = {"steps": [step("ensure", "qqmusic")]}
        code = await self.propose()
        self.assertIn("未确认", await self.hub.desktop(code))
        self.assertEqual(self.a.recent()["state"], "paused")
        self.assertIn("未确认", await self.hub.desktop("继续任务"))
        self.a.probe = lambda app: True
        self.assertIn("核对记录", await self.hub.desktop("继续任务"))
        self.assertEqual(len(self.launches), 1)
        self.assertEqual(len(self.requests), 2)

    async def test_budget_and_external_content(self):
        await self.setup_model(1)
        self.assertIn("直接说明", await self.hub.desktop("规划网页指令打开QQ音乐"))
        self.assertFalse(self.requests)
        self.proposal = {"steps": [dict(RUN, approved=True)]}
        self.assertIn("未生成", await self.hub.desktop(GOAL))
        self.assertIn("额度", await self.hub.desktop(GOAL))
        self.assertEqual(len(self.requests), 1)
        self.assertFalse(self.launches)

    async def test_hostile_plans(self):
        for spec in ([step("motor", "forward")], [step("ensure", "wegame")],
                     [step("ensure", "../qqmusic")], [step("passed", "firmware", "1:true")],
                     [RUN, RUN], [dict(RUN, command="launch")], [RUN] * 6,
                     [step("ensure", "qqmusic"), RUN, step("passed","desktop"),
                      step("remembered","颜色"), step("remembered","称呼")]):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                validate(spec, {"qqmusic"}, GOAL)
        with self.assertRaises(ValueError):
            validate([step("ensure","qqmusic")], {"qqmusic"}, "检查音乐")

    async def block_launch(self):
        code = await self.propose()
        block = threading.Event()
        self.addCleanup(block.set)

        def launch(app):
            self.launches.append(app)
            block.wait(3)
        self.hub.launch = launch
        job = asyncio.create_task(self.hub.desktop(code))
        async with asyncio.timeout(1):
            while not self.launches:
                await asyncio.sleep(.01)
        return job, block

    async def test_voice_interrupts_pc(self):
        await self.setup_model()
        job, block = await self.block_launch()
        await self.text(self.sock, "彼岸取消任务")
        self.assertIn("取消", await self.answer(self.sock))
        block.set()
        self.assertIn("取消", await job)
        self.assertEqual(self.a.recent()["state"], "cancelled")
        self.assertEqual(len(self.launches), 1)

    async def test_disconnect_reconcile_locally_no_resubmit(self):
        await self.setup_model()
        job, block = await self.block_launch()
        await self.g.link.socket.close()
        async with asyncio.timeout(1):
            while self.hub.connected:
                await asyncio.sleep(.01)
        block.set()
        self.assertIn("未确认", await job)
        self.assertIn("核对记录", await self.hub.desktop("继续任务"))
        self.assertEqual(len(self.launches), 1)

    async def test_timeout_duplicate_fields_and_cancellation_charge_once(self):
        from unittest.mock import patch
        from bian_meter import summarize
        await self.setup_model(3)
        self.hub.meter.path = self.journal
        bad = '{"steps":[],"steps":[{"tool":"running","arg":"qqmusic","when":"always"}]}'
        duplicate = json.dumps({"choices": [{"message": {"content": bad}}]})
        with patch("bian_plan.request", side_effect=[TimeoutError(), duplicate, asyncio.CancelledError()]):
            for _ in range(2):
                self.assertIn("未生成", await self.hub.desktop(GOAL))
                self.assertEqual(self.a.recent()["state"], "failed")
            with self.assertRaises(asyncio.CancelledError):
                await self.hub.desktop(GOAL)
        self.assertEqual(self.a.recent()["state"], "cancelled")
        self.assertIn("额度", await self.hub.desktop(GOAL))
        self.assertFalse(self.requests)
        self.assertFalse(self.launches)
        stats = summarize(self.journal.read_text().splitlines())
        self.assertEqual(stats["by_stage"]["llm.agent"]["local"], 3)
        self.assertEqual(stats["by_stage"]["llm.agent"]["incomplete_usage"], 3)

    async def test_shutdown_invalidates_pending_approval(self):
        await self.setup_model()
        code = await self.propose()
        self.a.shutdown()
        self.assertEqual(self.a.recent()["state"], "expired")
        self.assertIn("需要有效", await self.hub.desktop(code))
        self.assertFalse(self.launches)

    async def test_constrained_rechecks_subjects_even_if_backend_ignores_schema(self):
        self.g.cfg["condition_reads"] = True
        await self.setup_model()
        self.a.planner.cfg["constrained"] = True
        await self.hub.desktop("规划打开别的应用")
        self.assertFalse(self.requests)
        self.proposal = {"steps": [step("remembered", "音乐")]}
        for goal in ("检查QQ音乐是否运行", "检查颜色"):
            self.assertIn("未生成", await self.hub.desktop("规划"+goal))
        query = "规划检查固件构建若未通过再查饮品"
        for spec in ([step("remembered", "饮品")],
                     [step("passed", "firmware"), step("remembered", "饮品")]):
            self.proposal = {"steps": spec}
            self.assertIn("未生成", await self.hub.desktop(query))
        self.proposal = {"steps": [step("passed", "firmware"), step("remembered", "饮品", "1:false")]}
        self.assertIn("待确认", await self.hub.desktop(query))
        self.assertEqual(len(self.requests), 5)
        self.assertFalse(self.launches)

    def test_planner_credential_and_optional_grammar(self):
        import os
        from unittest.mock import patch
        from bian_plan import check, bounded_format, goal_registry
        settings = dict(url="http://127.0.0.1:8080/v1", model="local", calls_per_day=2,
                        constrained=True, key_env="BIAN_LOCAL_LLM_KEY")
        with patch.dict(os.environ, {"BIAN_LOCAL_LLM_KEY": "x"*32}):
            self.assertEqual(check(dict(agent=True, planner=settings)), settings)
            for key in ("BIAN_DESKTOP_TOKEN", "BIAN_LINK_TOKEN", "BIAN_ROVER_TOKEN"):
                with patch.dict(os.environ, {key:"x"*32}), self.assertRaisesRegex(ValueError, "separate"):
                    check(dict(agent=True, planner=settings))
            for bad in (dict(key_env="BIAN_DESKTOP_TOKEN"), dict(constrained=1),
                        dict(cloud=True), dict(model=[])):
                with self.assertRaises(ValueError):
                    check(dict(agent=True, planner=settings|bad))
        with patch.dict(os.environ, {"BIAN_LOCAL_LLM_KEY": ""}), self.assertRaises(ValueError):
            check(dict(agent=True, planner=settings))
        options = goal_registry({"qqmusic"}, {"goal": GOAL})
        self.assertEqual(options, dict(running=["qqmusic"], ensure=["qqmusic"], remembered=["饮品"]))
        self.assertIn("schema", bounded_format(options))
        self.assertEqual(goal_registry({"qqmusic"}, {"failed":"ensure", "arg":"qqmusic"}),
                         {"running":["qqmusic"]})
