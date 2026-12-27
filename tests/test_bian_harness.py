"""Offline unit & loopback integration tests for Bian Independent Agent Harness."""

import asyncio
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import unittest
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import AioHTTPTestCase, TestClient, TestServer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))

import bian_harness as bh
import bian_harness_tools as bht
import bian_hub
import bian_owner
import bian_providers


class FakeUpstreamLLM:
    """Deterministic OpenAI-compatible mock server that simulates tool calling and multi-turn chat."""

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.script: list[dict] = []

    def push_reply(self, content: str, *, usage: dict | None = None) -> None:
        self.script.append(
            {
                "choices": [
                    {"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}
                ],
                "usage": usage or {"prompt_tokens": 20, "completion_tokens": 12, "total_tokens": 32},
            }
        )

    def push_tool_call(self, name: str, arguments: dict, call_id: str = "call_1") -> None:
        self.script.append(
            {
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": call_id,
                                    "type": "function",
                                    "function": {
                                        "name": name,
                                        "arguments": json.dumps(arguments, ensure_ascii=False),
                                    },
                                }
                            ],
                        },
                        "finish_reason": "tool_calls",
                    }
                ],
                "usage": {"prompt_tokens": 25, "completion_tokens": 15, "total_tokens": 40},
            }
        )

    def push_status(self, status: int, body: str = "upstream error") -> None:
        self.script.append({"_status": status, "_body": body})

    def application(self) -> web.Application:
        async def completions(request: web.Request) -> web.Response:
            payload = await request.json()
            self.calls.append(payload)
            if not self.script:
                return web.json_response(
                    {
                        "choices": [
                            {
                                "index": 0,
                                "message": {"role": "assistant", "content": "默认模拟回复"},
                                "finish_reason": "stop",
                            }
                        ]
                    }
                )
            item = self.script.pop(0)
            if "_status" in item:
                return web.Response(status=item["_status"], text=item["_body"])
            return web.json_response(item)

        app = web.Application()
        app.router.add_post("/v1/chat/completions", completions)
        return app


class HarnessTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.servers: list[TestServer] = []
        self.clients: list[TestClient] = []

        self.primary_llm = FakeUpstreamLLM()
        self.fallback_llm = FakeUpstreamLLM()
        self.primary_url = await self._start_app(self.primary_llm.application())
        self.fallback_url = await self._start_app(self.fallback_llm.application())

        # Create a sample skill dir
        skill_dir = self.root / "skills" / "demo-skill"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            "---\nname: demo-skill\ndescription: Demo skill for unit tests\n---\nFollow step 1 and step 2.\n",
            encoding="utf-8",
        )

        # Fake Orca CLI runner
        self.orca_commands: list[list[str]] = []
        self.orca_bin = self.root / "fake-orca.exe"
        self.orca_bin.write_text("stub", encoding="utf-8")

        async def fake_orca_runner(argv, timeout=12.0, cwd=None, env_extra=None):
            self.orca_commands.append(list(argv))
            args = argv[1:]
            if args[:2] == ["bot", "list"]:
                return (
                    0,
                    json.dumps(
                        {
                            "ok": True,
                            "result": {
                                "bots": [
                                    {
                                        "id": "bot-1",
                                        "name": "bian-avatar 管家",
                                        "agent": "antigravity",
                                        "paused": False,
                                        "specialty": "管理彼岸机器人项目",
                                        "chats": {"count": 1, "home": True},
                                    },
                                    {
                                        "id": "bot-2",
                                        "name": "服务管理管家",
                                        "agent": "antigravity",
                                        "paused": False,
                                        "specialty": "服务巡检",
                                        "chats": {"count": 1, "home": True},
                                    },
                                ]
                            },
                        },
                        ensure_ascii=False,
                    ),
                    "",
                )
            if args[:2] == ["worktree", "ps"]:
                return (
                    0,
                    json.dumps(
                        {
                            "ok": True,
                            "result": {
                                "worktrees": [
                                    {
                                        "workspaceKind": "folder",
                                        "bot": "bian-avatar 管家",
                                        "displayName": "bian-avatar 管家",
                                        "status": "active",
                                        "agents": [
                                            {
                                                "address": "orca_session_id:11111111-2222-3333-4444-555555555555",
                                                "conversationName": "bian-avatar 管家",
                                                "state": "done",
                                                "agentType": "antigravity",
                                            }
                                        ],
                                    }
                                ]
                            },
                        },
                        ensure_ascii=False,
                    ),
                    "",
                )
            if args[:2] == ["agent", "send"]:
                return (
                    0,
                    json.dumps(
                        {"ok": True, "result": {"requestId": "req-abc-123", "accepted": True}},
                        ensure_ascii=False,
                    ),
                    "",
                )
            if args[:2] == ["agent", "wait"]:
                return (
                    0,
                    json.dumps({"ok": True, "result": {"status": "done", "outcome": "success"}}),
                    "",
                )
            if args[:2] == ["agent", "read"]:
                return (
                    0,
                    json.dumps(
                        {
                            "ok": True,
                            "result": {
                                "state": "done",
                                "messages": [{"role": "assistant", "text": "已收到并处理完成。"}],
                            },
                        },
                        ensure_ascii=False,
                    ),
                    "",
                )
            return 1, "", "unsupported fake command"

        self.fake_orca_runner = fake_orca_runner

    async def asyncTearDown(self) -> None:
        for c in reversed(self.clients):
            await c.close()
        for s in reversed(self.servers):
            await s.close()
        self.tmp.cleanup()

    async def _start_app(self, app: web.Application) -> str:
        server = TestServer(app)
        await server.start_server()
        self.servers.append(server)
        return str(server.make_url("/")).rstrip("/")

    async def _start_harness(self, extra_cfg: dict | None = None) -> tuple[bh.BianHarness, TestClient, str]:
        cfg = {
            "host": "127.0.0.1",
            "port": 18115,
            "model_alias": "bian-harness",
            "database": str(self.root / "harness.sqlite"),
            "skill_dirs": [str(self.root / "skills")],
            "primary": {
                "url": self.primary_url + "/v1",
                "model": "Qwen/Qwen3-8B",
                "daily_limit": 20,
                "extra_body": {"enable_thinking": False},
            },
            "fallback": {
                "url": self.fallback_url + "/v1",
                "model": "gemini-4-hydrogen-low",
                "daily_limit": 10,
            },
            "orca": {"enabled": True, "binary": str(self.orca_bin)},
            "wol": {
                "enabled": False,
                "hosts": [
                    {"name": "workstation", "mac": "AA:BB:CC:DD:EE:FF", "broadcast": "192.168.1.255", "port": 9}
                ],
            },
        }
        if extra_cfg:
            cfg.update(extra_cfg)
        harness = bh.BianHarness(cfg, base_dir=self.root, orca_runner=self.fake_orca_runner)
        server = TestServer(harness.application())
        client = TestClient(server)
        await client.start_server()
        self.clients.append(client)
        return harness, client, str(server.make_url("/")).rstrip("/")

    async def test_health_models_and_openai_tool_loop_with_orca_and_session_continuity(self) -> None:
        harness, client, _ = await self._start_harness()
        health = await (await client.get("/health")).json()
        self.assertTrue(health["ok"])
        self.assertEqual(health["service"], "bian-agent-harness")
        self.assertTrue(health["orca_available"])
        self.assertIn("demo-skill", health["skills_loaded"])
        self.assertIn("orca_bot_list", health["tools_by_tier"]["L1"])
        self.assertIn("orca_agent_send", health["tools_by_tier"]["L2"])
        self.assertIn("wol_wake_host", health["tools_by_tier"]["L3"])

        models = await (await client.get("/v1/models")).json()
        self.assertEqual(models["data"][0]["id"], "bian-harness")

        # Turn 1: model triggers L1 orca_bot_list then synthesizes final answer
        self.primary_llm.push_tool_call("orca_bot_list", {}, call_id="call_bots")
        self.primary_llm.push_reply("当前有 2 个 Orca Bot：bian-avatar 管家和服务管理管家。")

        r1 = await client.post(
            "/v1/chat/completions",
            headers={"X-Bian-Session": "sess-1"},
            json={"model": "bian-harness", "messages": [{"role": "user", "content": "查一下有哪些 Orca Bot"}]},
        )
        self.assertEqual(r1.status, 200)
        d1 = await r1.json()
        self.assertIn("bian-avatar 管家", d1["choices"][0]["message"]["content"])
        self.assertEqual(d1["harness"]["tools_used"], ["orca_bot_list"])
        # Verify extra_body enable_thinking=False was passed
        self.assertIs(self.primary_llm.calls[0].get("enable_thinking"), False)

        # Turn 2: follow-up turn verifies persistent SQLite session history is sent to upstream
        self.primary_llm.push_reply("刚才提到的是 bian-avatar 管家和服务管理管家。")
        r2 = await client.post(
            "/v1/chat/completions",
            headers={"X-Bian-Session": "sess-1"},
            json={"model": "bian-harness", "messages": [{"role": "user", "content": "第一个叫什么？"}]},
        )
        self.assertEqual(r2.status, 200)
        last_msgs = self.primary_llm.calls[-1]["messages"]
        self.assertTrue(any("查一下有哪些 Orca Bot" in m.get("content", "") for m in last_msgs))
        self.assertTrue(any("bian-avatar 管家" in m.get("content", "") for m in last_msgs))

    async def test_l2_orca_agent_send_pins_long_session_and_reuses_alias(self) -> None:
        harness, client, _ = await self._start_harness()
        self.primary_llm.push_tool_call(
            "orca_agent_send",
            {"target": "bian-avatar 管家", "message": "汇报进度", "wait_reply": True},
            call_id="call_send_1",
        )
        self.primary_llm.push_reply("已发给 bian-avatar 管家，它回复：已收到并处理完成。")

        r = await client.post(
            "/v1/chat/completions",
            headers={"X-Bian-Session": "sess-pin"},
            json={"model": "bian-harness", "messages": [{"role": "user", "content": "让 bian-avatar 管家汇报进度"}]},
        )
        self.assertEqual(r.status, 200)
        pinned = harness.store.get_pinned_session("bian-avatar 管家")
        self.assertEqual(pinned, "orca_session_id:11111111-2222-3333-4444-555555555555")

        # Second call to same alias should resolve directly from SQLite without needing worktree ps again
        ps_count_before = sum(1 for c in self.orca_commands if c[1:3] == ["worktree", "ps"])
        self.primary_llm.push_tool_call(
            "orca_agent_send",
            {"target": "bian-avatar 管家", "message": "继续下一步"},
            call_id="call_send_2",
        )
        self.primary_llm.push_reply("已继续向固定会话发送下一步指令。")
        r2 = await client.post(
            "/v1/chat/completions",
            headers={"X-Bian-Session": "sess-pin"},
            json={"model": "bian-harness", "messages": [{"role": "user", "content": "让它继续下一步"}]},
        )
        self.assertEqual(r2.status, 200)
        ps_count_after = sum(1 for c in self.orca_commands if c[1:3] == ["worktree", "ps"])
        self.assertEqual(ps_count_before, ps_count_after)

    async def test_l3_confirmation_gate_and_wol_magic_packet(self) -> None:
        # Pure magic packet validation
        pkt = bht.build_wol_magic_packet("AA:BB:CC:DD:EE:FF")
        self.assertEqual(len(pkt), 102)
        self.assertEqual(pkt[:6], b"\xff" * 6)
        with self.assertRaises(ValueError):
            bht.build_wol_magic_packet("INVALID")

        harness, client, _ = await self._start_harness()
        # Trigger L3 wol_wake_host -> must NOT execute directly, must return pending_confirmation code
        self.primary_llm.push_tool_call("wol_wake_host", {"host": "workstation"}, call_id="call_wol")
        self.primary_llm.push_reply("已暂停唤醒 workstation，请回复确认码放行。")

        r1 = await client.post(
            "/v1/chat/completions",
            headers={"X-Bian-Session": "sess-l3"},
            json={"model": "bian-harness", "messages": [{"role": "user", "content": "帮我唤醒 workstation"}]},
        )
        self.assertEqual(r1.status, 200)
        # Extract generated confirmation code from tool response sent back to LLM
        tool_msgs = [m for m in self.primary_llm.calls[-1]["messages"] if m.get("role") == "tool"]
        tool_result = json.loads(tool_msgs[-1]["content"])
        self.assertEqual(tool_result["status"], "pending_confirmation")
        code = tool_result["confirmation_code"]
        self.assertEqual(len(code), 6)

        # Wrong session cannot confirm
        r_wrong = await client.post(
            "/v1/chat/completions",
            headers={"X-Bian-Session": "other-session"},
            json={"model": "bian-harness", "messages": [{"role": "user", "content": f"确认执行 {code}"}]},
        )
        d_wrong = await r_wrong.json()
        self.assertIn("不属于当前会话", d_wrong["choices"][0]["message"]["content"])

        # Right session confirms deterministically without needing upstream LLM
        calls_before = len(self.primary_llm.calls)
        r_ok = await client.post(
            "/v1/chat/completions",
            headers={"X-Bian-Session": "sess-l3"},
            json={"model": "bian-harness", "messages": [{"role": "user", "content": f"确认执行 {code}"}]},
        )
        d_ok = await r_ok.json()
        self.assertEqual(len(self.primary_llm.calls), calls_before)
        self.assertIn("stub_dry_run", d_ok["choices"][0]["message"]["content"])
        self.assertIn("102", d_ok["choices"][0]["message"]["content"])

        # Replaying same code must fail cleanly
        r_dup = await client.post(
            "/v1/chat/completions",
            headers={"X-Bian-Session": "sess-l3"},
            json={"model": "bian-harness", "messages": [{"role": "user", "content": f"确认执行 {code}"}]},
        )
        d_dup = await r_dup.json()
        self.assertIn("已处理", d_dup["choices"][0]["message"]["content"])

    async def test_fallback_routing_budget_and_sse_streaming(self) -> None:
        harness, client, _ = await self._start_harness(
            {
                "primary": {"url": self.primary_url + "/v1", "model": "Qwen/Qwen3-8B", "daily_limit": 1},
                "fallback": {"url": self.fallback_url + "/v1", "model": "gemini-4-hydrogen-low", "daily_limit": 2},
            }
        )
        # Primary fails with HTTP 503 -> automatically falls back to fallback provider
        self.primary_llm.push_status(503, "busy")
        self.fallback_llm.push_reply("来自备选模型的 SSE 流式答复。")

        r = await client.post(
            "/v1/chat/completions",
            json={"model": "bian-harness", "stream": True, "messages": [{"role": "user", "content": "测试备选与流式"}]},
        )
        self.assertEqual(r.status, 200)
        raw_sse = await r.text()
        self.assertIn("来自备选模型的 SSE 流式答复。", raw_sse)
        self.assertIn("data: [DONE]", raw_sse)

        # Next call: primary budget exhausted (limit=1 already spent), fallback succeeds (2nd call)
        self.fallback_llm.push_reply("备选模型第二次答复。")
        r2 = await client.post(
            "/v1/chat/completions",
            json={"model": "bian-harness", "messages": [{"role": "user", "content": "再问一句"}]},
        )
        self.assertEqual(r2.status, 200)
        d2 = await r2.json()
        self.assertIn("fallback:", d2["harness"]["provider"])

        # Third call: both budgets exhausted -> HTTP 429
        r3 = await client.post(
            "/v1/chat/completions",
            json={"model": "bian-harness", "messages": [{"role": "user", "content": "超限"}]},
        )
        self.assertEqual(r3.status, 429)

    async def test_mcp_http_discovery_and_skill_tools(self) -> None:
        # Mock JSON-RPC 2.0 MCP HTTP server
        async def mcp_endpoint(request: web.Request) -> web.Response:
            req = await request.json()
            if req["method"] == "tools/list":
                return web.json_response(
                    {
                        "jsonrpc": "2.0",
                        "id": req["id"],
                        "result": {
                            "tools": [
                                {
                                    "name": "ping_node",
                                    "description": "Ping a managed node",
                                    "inputSchema": {
                                        "type": "object",
                                        "properties": {"node": {"type": "string"}},
                                        "required": ["node"],
                                    },
                                }
                            ]
                        },
                    }
                )
            if req["method"] == "tools/call":
                return web.json_response(
                    {
                        "jsonrpc": "2.0",
                        "id": req["id"],
                        "result": {"reachable": True, "node": req["params"]["arguments"]["node"]},
                    }
                )
            return web.json_response({"jsonrpc": "2.0", "id": req["id"], "error": {"code": -32601, "message": "unknown"}})

        mcp_app = web.Application()
        mcp_app.router.add_post("/mcp", mcp_endpoint)
        mcp_url = await self._start_app(mcp_app)

        harness, client, _ = await self._start_harness(
            {
                "mcp_servers": [
                    {"name": "ops", "transport": "http", "url": mcp_url + "/mcp", "tier": "L2", "enabled": True}
                ]
            }
        )
        tools_res = await (await client.get("/v1/harness/tools")).json()
        tool_names = {t["name"] for t in tools_res["tools"]}
        self.assertIn("mcp_ops_ping_node", tool_names)
        self.assertIn("skill_read", tool_names)

        # Call both skill_read and mcp_ops_ping_node through tool loop
        self.primary_llm.push_tool_call("skill_read", {"name": "demo-skill"}, call_id="c1")
        self.primary_llm.push_tool_call("mcp_ops_ping_node", {"node": "home-pc"}, call_id="c2")
        self.primary_llm.push_reply("技能已读取，节点 home-pc 可达。")

        r = await client.post(
            "/v1/chat/completions",
            json={"model": "bian-harness", "messages": [{"role": "user", "content": "读一下技能并检查 home-pc"}]},
        )
        self.assertEqual(r.status, 200)
        d = await r.json()
        self.assertEqual(d["harness"]["tools_used"], ["skill_read", "mcp_ops_ping_node"])

    async def test_hub_local_endpoint_integrates_with_harness_and_preserves_non_harness_safety(self) -> None:
        _, _, harness_url = await self._start_harness()
        desktop_token = secrets.token_urlsafe(32)

        # 1. Hub configured with harness=True on loopback [llm]
        hub_cfg = {
            "role": "hub",
            "hub_port": 18110,
            "database": str(self.root / "hub.sqlite"),
            "profile": "local01",
            "share_context": True,
            "move": False,
            "agent": True,
            "apps": [],
            "llm": {
                "url": harness_url + "/v1",
                "model": "bian-harness",
                "harness": True,
                "max_tokens": 800,
                "max_chars": 1600,
            },
        }
        self.assertTrue(bian_owner.local(hub_cfg, "llm"))

        with patch.dict(os.environ, {"BIAN_DESKTOP_TOKEN": desktop_token}):
            hub = bian_hub.Hub(hub_cfg)
            hub_server = TestServer(hub.application())
            hub_client = TestClient(hub_server)
            await hub_client.start_server()
            self.clients.append(hub_client)

            headers = {"Authorization": f"Bearer {desktop_token}"}
            st = await (await hub_client.get("/api/v4/state", headers=headers)).json()
            self.assertTrue(st["local_model"])
            self.assertTrue(st["agent_enabled"])

            # Round 1: Ask capabilities -> no "没有本机主模型"
            self.primary_llm.push_reply("我是彼岸独立智能体，可以查 Orca Bot、续接固定长会话、调用技能与 MCP 工具。")
            r1 = await hub_client.post(
                "/api/v4/local",
                headers=headers,
                json={"message": "你能做什么", "event_id": secrets.token_hex(16)},
            )
            self.assertEqual(r1.status, 200)
            d1 = await r1.json()
            self.assertNotIn("没有本机主模型", d1["reply"])
            self.assertIn("Orca Bot", d1["reply"])

            # Round 2: Orca read-only query via /api/v4/local -> invokes orca_bot_list and returns >180 char reply intact
            self.primary_llm.push_tool_call("orca_bot_list", {}, call_id="hub_orca_1")
            long_reply = "已为你查询当前本机运行的 Orca Bot：1) bian-avatar 管家（负责彼岸机器人项目开发与会话续接）；2) 服务管理管家（负责本机与云端服务巡检）。" + "详细信息完整保留。" * 15
            self.primary_llm.push_reply(long_reply)
            r2 = await hub_client.post(
                "/api/v4/local",
                headers=headers,
                json={"message": "帮我查一下当前有哪些 Orca Bot 在运行", "event_id": secrets.token_hex(16)},
            )
            self.assertEqual(r2.status, 200)
            d2 = await r2.json()
            self.assertGreater(len(d2["reply"]), 180)
            self.assertIn("bian-avatar 管家", d2["reply"])

            # Round 3: Follow-up turn maintains session context in Harness
            self.primary_llm.push_reply("第一个是 bian-avatar 管家，负责彼岸机器人项目。")
            r3 = await hub_client.post(
                "/api/v4/local",
                headers=headers,
                json={"message": "刚才查到的第一个 Bot 负责什么？", "event_id": secrets.token_hex(16)},
            )
            self.assertEqual(r3.status, 200)
            d3 = await r3.json()
            self.assertIn("bian-avatar 管家", d3["reply"])

        # 2. Verify non-harness Hub STILL rejects cloud harness flag and preserves claims_action guard
        with self.assertRaises(ValueError):
            bian_providers.Providers(
                {"role": "hub", "llm": {"url": "https://example.com/v1", "model": "x", "cloud": True, "harness": True}}
            )


if __name__ == "__main__":
    unittest.main()
