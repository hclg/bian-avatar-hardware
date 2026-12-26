"""Use the voice host's existing SDK with in-memory transports only."""
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

try:
    import httpx
    import openai
except ImportError:
    httpx = openai = None


@unittest.skipUnless(httpx and openai, "run under the existing voice service interpreter")
class DailyStream(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "server/openai_llm.py"
        spec = importlib.util.spec_from_file_location("offline_voice_model", path)
        mod = importlib.util.module_from_spec(spec)
        deps = {"config.logger": NS(setup_logging=Mock()),
                "core.utils.util": NS(check_model_key=Mock()),
                "core.providers.llm.base": NS(LLMProviderBase=object)}
        with patch.dict(sys.modules, deps):
            spec.loader.exec_module(mod)
        self.llm = object.__new__(mod.LLMProvider)
        self.primary, self.backup = Mock(), Mock()
        for client in (self.primary, self.backup):
            client.timeout = httpx.Timeout(300, connect=1)
            client.with_options.return_value = client
        self.llm.client = self.primary
        self.llm.fallback_client = self.backup
        self.llm.model_name = "primary"
        self.llm.fallback_model_name = "fallback"
        self.params = dict(messages=[{"role": "user", "content": "test"}], model="primary",
                           extra_body={"test": True}, stream=True)

    def events(self, *parts):
        def chunks():
            for value in parts:
                if isinstance(value, Exception):
                    raise value
                yield NS(choices=[NS(delta=NS(content=value if isinstance(value, str) else None,
                                              tool_calls=value if isinstance(value, list) else None))])
        stream = Mock()
        stream.__iter__ = Mock(return_value=chunks())
        return stream

    def read(self):
        return list(self.llm._voice_stream(self.primary, self.params, False))

    def test_first_chunk_stall(self):
        first = self.events("", httpx.ReadTimeout("test"))
        self.primary.chat.completions.create.return_value = first
        self.backup.chat.completions.create.return_value = self.events("ok")
        self.assertEqual(self.read()[-1], ("ok", None))
        first.close.assert_called_once()
        for client, limit in [(self.primary, 6), (self.backup, 10)]:
            options = client.with_options.call_args.kwargs
            self.assertEqual(options["max_retries"], 0)
            self.assertEqual(options["timeout"].read, limit)
            self.assertEqual(options["timeout"].connect, 1)
            self.assertEqual(client.timeout.read, 300)
        self.assertEqual(self.params["model"], "primary")
        self.assertNotIn("extra_body", self.backup.chat.completions.create.call_args.kwargs)

    def test_temporary_backup_preference_and_recovery(self):
        self.primary.chat.completions.create.side_effect = httpx.ReadTimeout("offline")
        for _ in range(3):
            self.backup.chat.completions.create.return_value = self.events("ok")
            self.assertEqual(self.read(), [("ok", None)])
        self.assertEqual(self.primary.chat.completions.create.call_count, 2)
        self.assertEqual(self.backup.chat.completions.create.call_count, 3)
        self.llm._daily_pause_until = 0
        self.primary.chat.completions.create.side_effect = None
        self.primary.chat.completions.create.return_value = self.events("primary")
        self.assertEqual(self.read(), [("primary", None)])
        self.assertEqual(self.llm._daily_stalls, 0)

    def test_backup_first_can_return_to_primary_without_losing_params(self):
        self.llm._daily_pause_until = float("inf")
        self.backup.chat.completions.create.side_effect = httpx.ReadTimeout("offline")
        self.primary.chat.completions.create.return_value = self.events("ok")
        self.assertEqual(self.read(), [("ok", None)])
        self.assertEqual(self.primary.chat.completions.create.call_args.kwargs, self.params)
        self.assertEqual(self.llm._daily_pause_until, 0)

    def test_tool_mode_never_skips_primary(self):
        self.llm._daily_pause_until = float("inf")
        self.params["messages"][-1]["role"] = "tool"
        self.primary.chat.completions.create.return_value = self.events("answer")
        self.assertEqual(self.read(), [("answer", None)])
        self.backup.chat.completions.create.assert_not_called()

    def test_no_replay(self):
        for part in ("first", ["tool call"]):
            self.primary.chat.completions.create.return_value = self.events(part, httpx.ReadTimeout("test"))
            with self.assertRaises(httpx.ReadTimeout):
                self.read()
            self.backup.chat.completions.create.assert_not_called()

    def test_both_unavailable(self):
        for client in (self.primary, self.backup):
            client.chat.completions.create.side_effect = httpx.ReadTimeout("test")
        self.assertIn("还没收到回答", self.read()[0][0])
        self.assertEqual(self.backup.chat.completions.create.call_count, 1)

    def test_no_alternate_and_tool_turns(self):
        self.primary.chat.completions.create.return_value = self.events("answer")
        self.params["messages"][-1]["role"] = "tool"
        self.assertEqual(self.read(), [("answer", None)])
        self.primary.with_options.assert_not_called()
        self.params["messages"][-1]["role"] = "user"
        self.llm.fallback_client = None
        self.primary.chat.completions.create.side_effect = httpx.ReadTimeout("test")
        with self.assertRaises(httpx.ReadTimeout):
            self.read()
        self.primary.with_options.assert_not_called()


if __name__ == "__main__":
    unittest.main()
