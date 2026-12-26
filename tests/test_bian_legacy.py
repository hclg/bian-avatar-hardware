"""Isolate the real mirror from external Xiaozhi and provider packages."""

import importlib.util
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import MagicMock, Mock, patch

SERVER = Path(__file__).resolve().parents[1] / "server"
sys.path.insert(0, str(SERVER))
from bian_legacy import NoRedirect, legacy_url
from bian_meter import Meter, current


class Legacy(unittest.TestCase):
    def test_bridge_rejects_redirect_and_embedded_credentials(self):
        self.assertIsNone(
            NoRedirect().redirect_request(Mock(), None, 302, "", {}, "https://other.invalid")
        )
        for bad in (
            "http://bridge.invalid",
            "https://user@bridge.invalid",
            "https://bridge.invalid/?token=test",
        ):
            with patch.dict(os.environ, {"BIAN_LEGACY_HUB": bad}), self.assertRaises(ValueError):
                legacy_url()

    def test_model_routes_no_voice_tools_or_implicit_retries(self):
        first, agent = Mock(), Mock()
        for client in first, agent:
            client.with_options.return_value = client
        agent.chat.completions.create.side_effect = TimeoutError()
        stream = MagicMock()
        usage = Mock()
        usage.model_dump.return_value = dict(
            prompt_tokens=10, completion_tokens=2, prompt_tokens_details=dict(cached_tokens=4)
        )
        stream.__iter__.return_value = [
            Obj(choices=[Obj(delta=Obj(content="回答", tool_calls=["move"]))], usage=usage),
            Obj(choices=[], usage=usage),
        ]
        first.chat.completions.create.return_value = stream
        stubs = {
            "core.providers.llm.base": Obj(LLMProviderBase=object),
            "config.logger": Obj(setup_logging=Mock()),
            "core.utils.util": Obj(check_model_key=Mock(return_value=None)),
            "httpx": Mock(),
            "openai": Obj(OpenAI=Mock(side_effect=[first, agent])),
            "openai.types": Obj(CompletionUsage=type("Usage", (), {})),
        }
        with patch.dict(sys.modules, stubs):
            spec = importlib.util.spec_from_file_location("mirror", SERVER / "openai_llm.py")
            mirror = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mirror)
            provider = mirror.LLMProvider(
                dict(
                    model_name="default",
                    base_url="https://example.invalid",
                    bian_stream_usage=True,
                    agent_base_url="https://example.invalid",
                    agent_api_key="unused",
                    agent_model_name="agent",
                )
            )
        turn = Meter(prices=dict(input=1, cached=0.5, output=3)).turn()
        token = current.set(turn)
        try:
            answer = list(
                provider.response_with_functions(
                    "s", [dict(role="user", content="为什么")], functions=[dict(name="move")]
                )
            )
        finally:
            current.reset(token)
        self.assertEqual(answer, [("回答", None)])
        for client in first, agent:
            client.with_options.assert_called_once_with(max_retries=0)
            params = client.chat.completions.create.call_args.kwargs
            self.assertNotIn("tools", params)
            self.assertTrue(params["stream_options"]["include_usage"])
        self.assertEqual([e["route"] for e in turn.events.values()], ["agent", "retry_primary"])
        self.assertIsNone(turn.events["0"]["cost"])
        self.assertAlmostEqual(turn.events["1"]["cost"], 14 / 1_000_000)
        stream.close.assert_called_once()
