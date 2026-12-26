"""Cross-process safety gate. No installed Hub, WPF UI or physical device."""

import unittest
from unittest.mock import AsyncMock, patch
from desktop_fixture import build_client, run_client

from aiohttp import web
import test_bian_runtime as runtime


class DesktopStop(runtime.Offline):
    async def test_desktop_pairing_is_two_explicit_operations(self):
        binary = await build_client(self)
        async def invoke(pc, mode):
            port = str(pc.port)
            return await run_client(binary, port, mode, BIAN_HUB_PORT=port,
                                    BIAN_ROVER_URL=str(self.server.make_url("/")))

        async def history(request):
            return web.json_response(dict(local=True,prefs=dict(paired="a"*12),
                                          candidate="c"*12,voiceActive=False))
        app = web.Application()
        app.router.add_get("/api/v4/state",history)
        legacy = await self.client(app)
        prompt = await invoke(legacy,"pair-state")
        self.assertIn("成套升级",prompt)
        self.assertNotIn("已配对",prompt)

        await self.add_hub()
        await self.connect()
        await self.pair()
        await self.post("update",op="pair",value="")
        self.assertIn("确认配对",await invoke(self.pc,"rediscover"))
        self.assertFalse(self.hub.authorized or self.hub.session.prefs["paired"])
        self.assertIn("已配对",await invoke(self.pc,"confirm"))
        self.assertTrue(self.hub.authorized)
        self.assertFalse(self.launches or self.hub.session.messages)

    async def test_native_owner_protocol_and_local_only(self):
        binary = await build_client(self)
        await self.add_hub(llm=dict(cloud=True, url="https://count.invalid", model="test"),
                           cloud_calls_per_day=1, budget_database=str(self.journal.with_name("local-quota")))
        port = str(self.pc.port)
        with patch.object(self.hub.provider, "chat") as model:
            result = await run_client(binary, port, "companion", BIAN_HUB_PORT=port,
                                      BIAN_ROVER_URL=str(self.server.make_url("/")))
        model.assert_not_called()
        self.assertIn("本机主模型", result)

    async def test_desktop_cost_is_owned_by_hub(self):
        from bian_meter import budget_snapshot, combined

        binary = await build_client(self)
        arrivals = []

        async def count(req):
            self.assertNotIn("Authorization", req.headers)
            arrivals.append(req.path)
            return web.json_response(dict(choices=[dict(message=dict(content="5"))],
                                          usage=dict(prompt_tokens=4, completion_tokens=1,
                                                     prompt_tokens_details=dict(cached_tokens=1))))
        app = web.Application()
        app.router.add_post("/chat/completions", count)
        fixture = await self.client(app)
        quota = self.journal.with_name("desktop-quota")
        log = self.journal.with_name("desktop-usage")
        await self.add_hub(journal=str(log), budget_database=str(quota), cloud_calls_per_day=1,
                           llm=dict(cloud=True, url="https://count.invalid", model="test"),
                           prices=dict(input=2, cached=.5, output=4))
        self.hub.delivery.admit = AsyncMock(wraps=self.hub.delivery.admit)
        port = str(self.pc.port)
        with patch("bian_providers.endpoint", return_value=str(fixture.make_url("/")).rstrip("/")):
            result = await run_client(binary, port, "meter", BIAN_HUB_PORT=port,
                                      BIAN_ROVER_URL=str(self.server.make_url("/")))
            event = self.hub.delivery.admit.await_args_list[0].args[0]
            repeat = await self.pc.post("/api/v4/chat", headers=runtime.DESKTOP,
                                        json=dict(message="算一下二加三", event_id=event))
        self.assertEqual(repeat.status,409)
        self.assertEqual(result.splitlines()[0], "5")
        self.assertIn("额度",result)
        self.assertIn("我在。",result)
        self.assertEqual(arrivals, ["/chat/completions"])
        report = combined([log], budgets=[budget_snapshot(quota)])
        self.assertEqual(report["turns"],3)
        self.assertEqual(report["budget"]["matched"],1)
        self.assertEqual(report["by_role"]["hub"]["budget_denied"],1)
        self.assertAlmostEqual(report["recorded_cost"],.0000105)
        self.assertFalse(self.launches)

    async def test_private_condition_and_cancel_have_distinct_delivery_ids(self):
        binary = await build_client(self)
        self.g.cfg.update(condition_reads=True, agent=True)
        await self.add_hub(agent=True, profile="one", rule_conditions=True)
        await self.connect()
        await self.pair()
        self.hub.delivery.admit = AsyncMock(wraps=self.hub.delivery.admit)
        port = str(self.pc.port)
        result = await run_client(binary, port, "routing", BIAN_ROVER_URL=str(self.server.make_url("/")),
                                  BIAN_HUB_PORT=port)
        self.assertIn("已取消", result)
        ids = [call.args[0] for call in self.hub.delivery.admit.await_args_list]
        self.assertIn("未配置本机对照服务", result)
        self.assertEqual(len(ids), 3)
        self.assertEqual(len(set(ids)), 3)
        for event in ids:
            self.assertRegex(event, r"^[0-9a-f]{32}$")
        self.assertIn("待确认", await self.hub.desktop("若电量小于19就检查饮品"))
        replay = await self.pc.post("/api/v4/chat", headers=runtime.DESKTOP,
                                    json=dict(message="取消任务", event_id=ids[1]))
        self.assertEqual(replay.status, 409)
        self.assertEqual(self.hub.agent.recent()["state"], "pending")
        self.assertFalse(self.hub.session.messages)
        self.assertFalse(self.launches)

    async def test_desktop_stop_fences_voice(self):
        binary = await build_client(self)
        await self.add_hub()
        sock = await self.connect(mcp=True)
        await self.mcp(sock, "initialize", dict(protocolVersion="2024-11-05"))
        await self.mcp(sock, "tools/list", dict(tools=[dict(name="self.chassis.move")]))
        await self.pair()
        calls = []

        async def car(req):
            self.assertNotIn("Authorization", req.headers)
            if req.path == "/api/move":
                calls.append((await req.json())["action"])
                return web.json_response(dict(ok=True))
            calls.append("read")
            return web.json_response(
                dict(chassis=dict(moving=False, cur_left_pct=0, cur_right_pct=0))
            )

        app = web.Application()
        app.router.add_post("/api/move", car)
        app.router.add_get("/api/status", car)
        rover = await self.client(app)

        self.hub.delivery.admit = AsyncMock(wraps=self.hub.delivery.admit)
        result = await run_client(binary, str(self.pc.port), BIAN_ROVER_URL=str(rover.make_url("/")),
                                  BIAN_HUB_PORT=str(self.pc.port))
        self.assertEqual(calls, ["brake", "read"])
        self.hub.delivery.admit.assert_awaited_once()
        self.assertRegex(self.hub.delivery.admit.await_args.args[0], r"^[0-9a-f]{32}$")
        self.assertIn("输出均为零", result)
        await self.text(sock, "彼岸前进")
        event = await sock.receive_json(timeout=3)
        self.assertNotEqual(
            event.get("payload", {})
            .get("params", {})
            .get("arguments", {})
            .get("action"),
            "forward",
            "desktop stop left the previous forward permission usable",
        )
        self.assertNotIn("已授权", result)


if __name__ == "__main__":
    unittest.main(defaultTest=["DesktopStop.test_native_owner_protocol_and_local_only",
                               "DesktopStop.test_desktop_pairing_is_two_explicit_operations",
                               "DesktopStop.test_desktop_stop_fences_voice",
                               "DesktopStop.test_desktop_cost_is_owned_by_hub",
                               "DesktopStop.test_private_condition_and_cancel_have_distinct_delivery_ids"])
