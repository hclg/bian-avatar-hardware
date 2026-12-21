"""Run the actual mirrored receive/intent boundary with inert legacy dependencies."""

import importlib.util
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock, Mock, patch

SERVER = Path(__file__).resolve().parents[1] / "server"
sys.path.insert(0, str(SERVER))


class Receive(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.speak = Mock()
        self.tool = AsyncMock(return_value='{"ok":true}')
        self.bridge = AsyncMock(return_value={"reply": "收到"})
        self.abort = AsyncMock()
        self.stt = AsyncMock()
        self.modules = {
            "core.utils.util": Obj(audio_to_data=Mock()),
            "core.handle.abortHandle": Obj(handleAbortMessage=self.abort),
            "core.handle.intentHandler": Obj(speak_txt=self.speak),
            "core.utils": Obj(bian_voice=Obj(context=self.bridge)),
            "core.utils.output_counter": Obj(check_device_output_limit=Mock(return_value=True)),
            "core.handle.sendAudioHandle": Obj(send_stt_message=self.stt, SentenceType=Mock()),
            "core.providers.tools.device_mcp.mcp_handler": Obj(call_mcp_tool=self.tool),
        }
        with patch.dict(sys.modules, self.modules):
            import rover_fast_cmd

            sys.modules["core.utils.rover_fast_cmd"] = rover_fast_cmd
            spec = importlib.util.spec_from_file_location("receive", SERVER / "receiveAudioHandle.py")
            self.module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.module)
        self.conn = Obj(
            need_bind=False,
            client_is_speaking=False,
            client_listen_mode="auto",
            session_id="s",
            logger=Mock(),
            close=AsyncMock(),
            max_output_size=0,
            websocket=Obj(send=AsyncMock()),
            mcp_client=Obj(has_tool=lambda n: True),
        )

    async def test_wakeup_manual_and_bystander(self):
        c = self.conn
        c.just_woken_up = c.close_after_chat = True
        c.client_listen_mode = "manual"
        for text in ("妈妈，彼岸前进", "他说彼岸后退", "直播间里彼岸打开QQ音乐"):
            await self.module.startToChat(c, text)
        self.bridge.assert_not_called()
        self.tool.assert_not_called()
        self.speak.assert_not_called()
        await self.module.startToChat(c, "彼岸前进")
        self.tool.assert_not_called()
        self.assertIn("未执行", self.speak.call_args.args[1])

    async def test_emergency_before_quota_and_silence(self):
        c = self.conn
        c.max_output_size = 1
        c.client_is_speaking = True
        await self.module.startToChat(c, "停止播报")
        self.abort.assert_awaited_once()
        self.tool.assert_not_called()
        await self.module.startToChat(c, "急停")
        self.assertEqual(self.tool.await_args.args[3]["action"], "brake")
        self.bridge.assert_not_called()

    async def test_speaker_change_does_not_inherit_grant(self):
        c = self.conn
        c.bian_authenticated, c.bian_grants = True, {"move"}
        await self.module.startToChat(c, json.dumps(dict(speaker="a", content="彼岸，几点了")))
        self.assertEqual(self.bridge.await_args.args[1], "彼岸，几点了")
        await self.module.startToChat(c, json.dumps(dict(speaker="b", content="彼岸前进")))
        self.tool.assert_not_called()
        await self.module.startToChat(c, json.dumps(dict(speaker="b", content="彼岸前进")))
        self.tool.assert_not_called()
