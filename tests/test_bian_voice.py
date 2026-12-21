"""WSL bridge and voice fast path tests with fake transports. No device commands."""
import asyncio
from pathlib import Path
import importlib.util
import io
import sys
import urllib.error
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

SERVER = Path(__file__).resolve().parents[1] / "server"
sys.path.insert(0, str(SERVER))


def module(name):
    spec = importlib.util.spec_from_file_location(name, SERVER / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {
        "core.providers.tools.device_mcp.mcp_handler": SimpleNamespace(call_mcp_tool=AsyncMock()),
        "core.handle.sendAudioHandle": SimpleNamespace(send_stt_message=AsyncMock()),
        "core.utils.dialogue": SimpleNamespace(Message=SimpleNamespace),
        "plugins_func.register": SimpleNamespace(register_function=lambda *args: lambda fn: fn,
            ToolType=Mock(), ActionResponse=Mock(), Action=Mock()),
    }):
        spec.loader.exec_module(mod)
    return mod


class TestVoice(unittest.TestCase):
    def setUp(self):
        self.fast = module("rover_fast_cmd")
        self.voice = module("bian_voice")
        self.conn = SimpleNamespace(device_id="fake", client_abort=False,
            bian_authenticated=True, bian_grants={"move", "app"}, client_listen_mode="manual",
            mcp_client=SimpleNamespace(has_tool=lambda name: True),
            websocket=SimpleNamespace(send=AsyncMock()), session_id="test",
            dialogue=SimpleNamespace(dialogue=[]),logger=Mock())
        self.conn.dialogue.put = self.conn.dialogue.dialogue.append

    def test_negative_and_stop(self):
        for text in ["别前进", "不要往前走", "如果我说关机会怎样", "他刚才说打开微信", "她说后退", "左转吗？"]:
            self.assertTrue(self.fast.unsafe_reference(text),text)
            self.assertIsNone(self.fast._match_rover_command(text))
            self.assertIsNone(self.fast._match_pc_command(text))
        for stop in ["急停", "停车", "彼岸，别动！"]:
            self.assertTrue(self.fast.direct_stop(stop))
            self.assertEqual(self.fast._match_rover_command(stop)[1]["action"],"brake")

    def test_fast_path_ack(self):
        self.assertFalse(asyncio.run(self.fast.try_handle_rover_fast_command(self.conn,"前进",Mock())))
        self.fast.call_mcp_tool.assert_not_awaited()
        for outcome in ('{"ok":false}', 'n/a', TimeoutError(), '{"ok":true,"action":"brake"}'):
            speak = Mock()
            call = self.fast.call_mcp_tool
            call.side_effect = outcome if isinstance(outcome, Exception) else None
            call.return_value = outcome
            asyncio.run(self.fast.try_handle_rover_fast_command(self.conn, "急停", speak))
            self.assertEqual("刹车已受理" in speak.call_args.args[1],outcome=='{"ok":true,"action":"brake"}')

    def test_app_voice_requests(self):
        for text, target in (("帮我打开QQ音乐。😡", "qqmusic"), ("帮我打开Vgam。", "wegame"),
                             ("彼岸，请帮我打开 We Game！", "wegame"), ("启动 QQ Music", "qqmusic")):
            speak = Mock()
            self.fast._call_pc_agent = Mock(return_value='{"ok":true,"running":true}')
            self.assertTrue(asyncio.run(self.fast.try_handle_rover_fast_command(self.conn, text, speak)))
            self.fast._call_pc_agent.assert_called_once_with({"action": "open_app", "app": target})
            self.assertIn("正在运行", speak.call_args.args[1])
        for text in ("别打开QQ音乐", "他说打开WeGame", "能打开QQ音乐吗", "打开Vgam然后关机",
                     "打开QQ音乐安装包", "为什么打不开WeGame", "打开Vgam？"):
            self.assertIsNone(self.fast._match_pc_command(text))

    def test_hub_rejection_is_not_retried_or_reported_as_offline(self):
        tool = module("bian_pc_agent_tools")
        tool._get_token = lambda: "test"
        tool._HUB_CANDIDATES = ["http://localhost:1", "http://localhost:2"]
        error = urllib.error.HTTPError("http://localhost:1", 400, "bad request", {},
                                       io.BytesIO(b'{"ok":false,"error":"unknown_app"}'))
        with patch.object(tool._OPENER, "open", side_effect=error) as call:
            result = tool._call_hub("/api/pc", {"action": "open_app", "app": "other"})
            call.assert_called_once()
            self.assertEqual(result, {"ok": False, "error": "unknown_app"})

    def test_temporary_context_only(self):
        def chat(text):
            self.assertEqual(self.conn.dialogue.dialogue[-1].content, "回复")
            self.conn.dialogue.put(SimpleNamespace(role="user",content=text))
            self.conn.dialogue.put(SimpleNamespace(role="assistant",content="在这",is_temporary=False))
            return True
        self.conn.chat = chat
        self.voice.request = Mock(return_value={})
        self.voice.shared_chat(self.conn, "在吗", dict(paired=True,epoch="e",
            history=[dict(source="pc",user="问题",reply="回复")]))
        self.assertEqual([m.content for m in self.conn.dialogue.dialogue], ["在吗", "在这"])
        self.assertEqual(self.voice.request.call_args.kwargs["reply"], "在这")

    def test_unpaired_does_not_export(self):
        self.voice.request = Mock()
        self.conn.chat = Mock()
        self.voice.shared_chat(self.conn, "在吗", {})
        self.voice.request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
