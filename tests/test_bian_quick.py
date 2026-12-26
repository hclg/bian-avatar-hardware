"""Exercise the deployed voice entry point with no model, sockets or actuators."""
import asyncio
from datetime import datetime, timezone
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

SERVER = Path(__file__).resolve().parents[1] / "server"


sys.path.insert(0, str(SERVER))


def load(name):
    spec = importlib.util.spec_from_file_location(name, SERVER / f"{name}.py")
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


class QuickVoice(unittest.TestCase):
    def setUp(self):
        self.speak = Mock()
        self.intent = AsyncMock(return_value=False)
        self.address = AsyncMock(return_value=("YES", "test"))
        self.bridge = Mock(return_value={"paired": True, "epoch": "initial"})
        mods = {
            "core.utils.dialogue": NS(Message=NS),
            "core.utils.util": NS(audio_to_data=Mock()),
            "core.handle.abortHandle": NS(handleAbortMessage=AsyncMock()),
            "core.handle.intentHandler": NS(handle_user_intent=self.intent, speak_txt=self.speak),
            "core.utils.rover_fast_cmd": NS(try_handle_rover_fast_command=self.intent, direct_stop=lambda t: t == "停车",
                                             unsafe_reference=lambda t: t == "照做"),
            "core.utils.output_counter": NS(check_device_output_limit=Mock()),
            "core.handle.sendAudioHandle": NS(send_stt_message=AsyncMock(), SentenceType=Mock()),
            "core.utils.addressee_detector": NS(check_addressed_to_bian=self.address),
        }
        with patch.dict(sys.modules, mods):
            self.voice = load("bian_voice")
            sys.modules["core.utils"] = NS(bian_voice=self.voice)
            self.receiver = load("receiveAudioHandle")
        def route(conn, text, turn):
            intent = {"停车": "brake", "照做": "unsafe", "打开Vgam": "app"}.get(text, "chat")
            address = "YES" if intent == "brake" else self.address.return_value[0]
            return NS(intent=intent, address=address, allowed=True)
        self.receiver.on_connection = route
        self.voice._notices = AsyncMock()
        self.voice.request = self.bridge
        self.conn = NS(need_bind=False, max_output_size=0, client_is_speaking=False,
                       introduced_speakers=set(), device_id="test", dialogue=Mock(), logger=Mock(), executor=Mock(),
                       stop_event=Mock(is_set=lambda: True), websocket=NS(send=AsyncMock()))

    def ask(self, text):
        asyncio.run(self.receiver.startToChat(self.conn, text))

    def test_beijing_date_rollover(self):
        moment = datetime(2026, 12, 31, 16, 5, tzinfo=timezone.utc)
        for query in ("现在几点了？", "彼岸，请问现在是几点钟了", "北京时间几点", "几点啦"):
            self.assertEqual(self.voice.quick_reply(query, moment), ("clock", "现在是北京时间0点05分。"))
        self.assertEqual(self.voice.quick_reply("今天几号", moment), ("date", "今天是1月1日，星期五。"))
        self.assertEqual(self.voice.quick_reply("今天星期几？", moment), ("weekday", "今天星期五。"))
        self.assertIn("0点整", self.voice.quick_reply("报时", moment.replace(minute=0))[1])

    def test_polite_and_repeated_time_question(self):
        for query in ("现在能看一下现在的时间吗？", "你能帮我查一下现在几点了吗？",
                      "彼岸，现在可以告诉我现在的时间吗", "报一下时间", "请告诉我北京时间",
                      "麻烦你帮我看看现在几点了", "你能告诉我现在是几点吗"):
            with self.subTest(query=query):
                self.assertEqual(self.voice.quick_reply(query)[0], "clock")

    def test_exact_only(self):
        for query in ("帮我看看现在的时间，再打开音乐", "现在能看一下纽约的时间吗", "过十分钟报时",
                      "你好彼岸，打开QQ音乐", "你好彼岸停车", "几点提醒我", "我说几点了",
                      "今天几号再打开微信", "嘿，你好呀，关闭", "明天几点起床", None):
            self.assertIsNone(self.voice.quick_reply(query))

    def test_wake_no_model_or_history(self):
        self.conn.just_woken_up = True
        self.ask("嘿，你好呀")
        self.intent.assert_not_awaited()
        self.speak.assert_called_once_with(self.conn, "我在，你说。")
        self.conn.executor.submit.assert_not_called()
        self.bridge.assert_called_with("test", "context", text="嘿，你好呀")
        self.assertEqual(self.bridge.call_count, 2)

    def test_queue_before_bridge_and_record_with_epoch(self):
        order = []
        self.speak.side_effect = lambda *_: order.append("speech")
        def bridge(device, op, **kw):
            order.append(op)
            return {"paired": True, "epoch": "initial"}
        self.bridge.side_effect = bridge
        self.ask('{"speaker":"user","content":"现在几点了？"}')
        self.assertEqual(order, ["speech", "hello", "context", "record"])
        self.conn.dialogue.put.assert_called_once_with(NS(role="user", content="现在几点了？"))
        self.assertEqual(self.bridge.call_args.kwargs["epoch"], "initial")
        self.assertEqual(self.bridge.call_args.kwargs["text"], "现在几点了？")
        self.conn.executor.submit.assert_not_called()

    def test_offline_bridge(self):
        self.bridge.return_value = {}
        self.ask("现在几点了？")
        self.speak.assert_called_once()
        self.bridge.assert_called_once()
        self.conn.executor.submit.assert_not_called()

    def test_address_and_stop_take_priority(self):
        self.address.return_value = ("NO", "other")
        self.ask("现在几点了")
        self.ask("停车")
        self.intent.assert_awaited_once_with(self.conn, "停车", self.speak)
        self.speak.assert_not_called()
        self.bridge.assert_not_called()

    def test_normal_paths(self):
        self.ask("照做")
        self.speak.assert_called_once_with(self.conn, "未执行，请在控制台确认。")
        self.intent.return_value = True
        self.ask("打开Vgam")
        self.intent.assert_awaited_once_with(self.conn, "打开Vgam", self.speak)
        self.conn.executor.submit.assert_not_called()
        self.intent.return_value = False
        self.ask("今天的天气怎么样")
        self.conn.executor.submit.assert_called_once()


if __name__ == "__main__":
    unittest.main()
