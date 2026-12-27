import unittest
import asyncio
from types import SimpleNamespace as NS
from unittest.mock import patch, MagicMock, AsyncMock
from bian_gateway import Voice, speech_parts
from bian_providers import Unavailable


class DeviceChat(unittest.IsolatedAsyncioTestCase):
    async def test_scope_and_routing(self):
        voice = NS(g=NS(registry=True), valid=lambda: True, ws=NS(closed=False),
                   history=[], stages={}, block_shared=False)
        voice.g.active = voice
        with patch("bian_gateway.UnixConnector"), patch("bian_gateway.ClientSession") as factory:
            client = MagicMock()
            factory.return_value.__aenter__.return_value = client
            response = NS(status=200, json=AsyncMock(return_value={"reply": "测试"}))
            client.post.return_value.__aenter__.return_value = response
            turn = NS(budget_denied=0)
            for prompt, name, count in [("讲个故事", "qwen", 0), ("再讲一个", "qwen", 1),
                                         ("深度思考这道题", "ag", 0)]:
                self.assertEqual(await Voice.model_reply(voice, prompt, turn), "测试")
                data = client.post.call_args.kwargs["json"]
                self.assertEqual((data["provider"], len(data["history"])), (name, count))
            response.status = 429
            with self.assertRaises(Unavailable):
                await Voice.model_reply(voice, "再来", turn)
            self.assertEqual(turn.budget_denied, 1)
            voice.valid = lambda: False
            with self.assertRaises(Unavailable):
                await Voice.model_reply(voice, "拒绝", turn)
            self.assertEqual(client.post.call_count, 4)

    async def test_pending_speech_is_cancelled_with_answer(self):
        phrase = "这时，小船轻轻靠了岸。小兔把背包放在树下。"
        parts = speech_parts(phrase)
        self.assertEqual(len(parts), 2)
        self.assertEqual("".join(parts), phrase)
        started = asyncio.Event()
        closed = asyncio.Event()

        async def synth(text, turn):
            if text == parts[0]:
                return b"pcm"
            started.set()
            try:
                await asyncio.Future()
            finally:
                closed.set()

        async def say(*a, **kw):
            await asyncio.Future()

        voice = NS(stages={}, g=NS(providers=NS(synthesize=synth)), say=say)
        task = asyncio.create_task(Voice.speak_answer(voice, phrase, NS()))
        await asyncio.wait_for(started.wait(), 1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(closed.is_set())
