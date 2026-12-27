import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock, patch

from bian_cosy import reserve
from bian_gateway import Voice


class CloudSpeech(unittest.IsolatedAsyncioTestCase):
    def test_atomic_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.sqlite"
            for _ in range(20):
                self.assertTrue(reserve(1000, path))
            self.assertFalse(reserve(1, path))

    async def test_odd_chunks_and_no_duplicate(self):
        async def audio(_):
            yield b"a" * 17
            yield b"b" * 28784
            yield b"c" * 3

        v = NS(codec=NS(duration=60), stages={}, playing=False,
               speak_answer=AsyncMock(), say=AsyncMock(return_value=10))
        with patch("bian_gateway.UnixConnector"), patch("bian_gateway.ClientSession") as factory:
            client = MagicMock()
            factory.return_value.__aenter__.return_value = client
            response = NS(status=200, content_type="audio/pcm", content=NS(iter_chunked=audio))
            client.post.return_value.__aenter__.return_value = response
            turn = NS(first_audio_ms=None)
            await Voice.cloud_answer(v, "测试", turn)
            calls = v.say.await_args_list
            self.assertEqual([len(c.kwargs["prepared"]) for c in calls], [28800, 4])
            self.assertTrue(calls[0].kwargs["more"])
            self.assertEqual(v.stages["cloud_ok"], 1)
            response.status = 502
            await Voice.cloud_answer(v, "测试", turn)
            v.speak_answer.assert_awaited_once()
            turn.first_audio_ms = 40
            from bian_providers import Unavailable
            with self.assertRaises(Unavailable):
                await Voice.cloud_answer(v, "测试", turn)
            v.speak_answer.assert_awaited_once()
