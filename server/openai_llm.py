from urllib.parse import urlparse

import time
import httpx
import openai
from bian_meter import current as current_turn
from config.logger import setup_logging
from core.providers.llm.base import LLMProviderBase
from core.utils.util import check_model_key
from openai.types import CompletionUsage


def _request(client, params, route="primary", *, include_usage=False):
    turn = current_turn.get()
    if turn is None:
        return client.chat.completions.create(**params)
    key = turn.attempt("llm", route)
    try:
        # Only the explicit, separately metered fallback may retry a voice request.
        if include_usage:
            params = dict(params, stream_options={"include_usage": True})
        client = client.with_options(max_retries=0)
        return ObservedStream(client.chat.completions.create(**params), turn, key)
    except Exception:
        turn.record(key, "missing")
        raise


class ObservedStream:
    def __init__(self, raw, turn, key):
        self.raw, self.turn, self.key = raw, turn, key

    def __iter__(self):
        for chunk in self.raw:
            usage = getattr(chunk, "usage", None)
            if usage and hasattr(usage, "model_dump"):
                self.turn.tokens(self.key, usage.model_dump())
            yield chunk

    def close(self):
        self.raw.close()


TAG = __name__
logger = setup_logging()

# 需要禁用思考模式的平台域名及其对应参数（默认关闭思考模式）
THINKING_DISABLED_DOMAINS = {
    "aliyuncs.com": {"enable_thinking": False},
    "deepseek.com": {"thinking": {"type": "disabled"}},
    "bigmodel.cn": {"thinking": {"type": "disabled"}},
    "moonshot.cn": {"thinking": {"type": "disabled"}},
    "volces.com": {"thinking": {"type": "disabled"}},
    "modelarts-maas.com": {"thinking": {"type": "disabled"}},
}

# 域名规则的模型名豁免表: 强制思考模型不接受该参数注入(如 MaaS glm-5.3 传 thinking 必 400)
THINKING_DISABLED_MODEL_EXCLUSIONS = {
    "modelarts-maas.com": ("glm-5.3",),
}


class LLMProvider(LLMProviderBase):
    def __init__(self, config):
        self.model_name = config.get("model_name")
        self.include_usage = config.get("bian_stream_usage", False) is True
        # 可选实例级思考强度: off/disabled/none/disable | low/medium/high | 空/其他=按域名默认
        self.thinking_mode = str(config.get("thinking") or "").strip().lower()
        self.api_key = config.get("api_key")
        if "base_url" in config:
            self.base_url = config.get("base_url")
        else:
            self.base_url = config.get("url")
        
        timeout_config = config.get("timeout")
        if isinstance(timeout_config, dict):
            # 细粒度超时配置
            custom_timeout = httpx.Timeout(
                pool=timeout_config.get("pool", 2.0),
                connect=timeout_config.get("connect", 3.0),
                write=timeout_config.get("write", 5.0),
                read=timeout_config.get("read", 60.0)
            )
        elif isinstance(timeout_config, (int, float)) and timeout_config > 0:
            # 兼容旧的单一超时配置（整数或浮点数）
            custom_timeout = httpx.Timeout(timeout_config)
        else:
            # 未配置或配置无效，使用默认值
            custom_timeout = httpx.Timeout(300)

        param_defaults = {
            "max_tokens": int,
            "temperature": lambda x: round(float(x), 1),
            "top_p": lambda x: round(float(x), 1),
            "frequency_penalty": lambda x: round(float(x), 1),
        }

        for param, converter in param_defaults.items():
            value = config.get(param)
            try:
                setattr(
                    self,
                    param,
                    converter(value) if value not in (None, "") else None,
                )
            except (ValueError, TypeError):
                setattr(self, param, None)

        logger.debug(
            f"意图识别参数初始化: {self.temperature}, {self.max_tokens}, {self.top_p}, {self.frequency_penalty}"
        )

        model_key_msg = check_model_key("LLM", self.api_key)
        if model_key_msg:
            logger.bind(tag=TAG).error("模型凭据配置无效")
        self.client = openai.OpenAI(api_key=self.api_key, base_url=self.base_url, timeout=custom_timeout)

        # Optional multi-model routing:
        # - chat_client (primary fast domestic Qwen) for casual conversation
        # - client (AG 4h-low) for complex agent tool-calling & thinking
        self.fallback_model_name = config.get("fallback_model_name")
        self.fallback_base_url = config.get("fallback_base_url")
        self.fallback_api_key = config.get("fallback_api_key")
        self.fallback_client = None
        if self.fallback_model_name and self.fallback_base_url and self.fallback_api_key:
            self.fallback_client = openai.OpenAI(
                api_key=self.fallback_api_key,
                base_url=self.fallback_base_url,
                timeout=custom_timeout,
            )

        self.agent_model_name = config.get("agent_model_name")
        self.agent_base_url = config.get("agent_base_url")
        self.agent_api_key = config.get("agent_api_key")
        self.agent_client = None
        if self.agent_model_name and self.agent_base_url and self.agent_api_key:
            self.agent_client = openai.OpenAI(
                api_key=self.agent_api_key,
                base_url=self.agent_base_url,
                timeout=custom_timeout,
            )

    @staticmethod
    def normalize_dialogue(dialogue):
        """自动修复 dialogue 中缺失 content 的消息"""
        for msg in dialogue:
            if "role" in msg and "content" not in msg:
                msg["content"] = ""
        return dialogue

    def _apply_thinking_disabled(self, request_params: dict):
        """思考模式控制: 实例配置(thinking)优先, 否则按域名默认表"""
        mode = getattr(self, "thinking_mode", "")
        if mode in ("keep", "passthrough", "default"):
            # 不干预: 既不发 thinking 参数也不查域名表(适用于强制思考/拒绝该参数的模型, 如 MaaS glm-5.3)
            return
        if mode in ("off", "disabled", "none", "disable"):
            request_params.setdefault("extra_body", {}).update({"thinking": {"type": "disabled"}})
            logger.bind(tag=TAG).info("思考强度=off: 已禁用思考模式(实例配置)")
            return
        if mode in ("low", "medium", "high"):
            request_params.setdefault("extra_body", {}).update(
                {"reasoning_effort": mode, "thinking": {"type": "enabled"}})
            logger.bind(tag=TAG).info(f"思考强度={mode}: reasoning_effort 已设置(实例配置)")
            return
        parsed_url = urlparse(self.base_url)
        domain = parsed_url.netloc
        model_name = (self.model_name or "").lower()
        for disabled_domain, params in THINKING_DISABLED_DOMAINS.items():
            if disabled_domain not in domain:
                continue
            exclusions = THINKING_DISABLED_MODEL_EXCLUSIONS.get(disabled_domain, ())
            if any(ex in model_name for ex in exclusions):
                logger.bind(tag=TAG).info(
                    "模型要求思考模式，跳过注入")
                break
            request_params.setdefault("extra_body", {}).update(params)
            logger.bind(tag=TAG).info("已按提供方设置禁用思考模式")
            break

    def response(self, session_id, dialogue, **kwargs):
        dialogue = self.normalize_dialogue(dialogue)

        request_params = {
            "model": self.model_name,
            "messages": dialogue,
            "stream": True,
        }

        # 添加可选参数,只有当参数不为None时才添加
        optional_params = {
            "max_tokens": kwargs.get("max_tokens", self.max_tokens),
            "temperature": kwargs.get("temperature", self.temperature),
            "top_p": kwargs.get("top_p", self.top_p),
            "frequency_penalty": kwargs.get("frequency_penalty", self.frequency_penalty),
        }

        for key, value in optional_params.items():
            if value is not None:
                request_params[key] = value

        # 禁用思考模式
        self._apply_thinking_disabled(request_params)

        try:
            responses = _request(self.client, request_params, include_usage=self.include_usage)
        except Exception as e:
            if self.fallback_client:
                logger.bind(tag=TAG).warning(f"主模型 {self.model_name} 异常 ({type(e).__name__})，自动切换兜底模型 {self.fallback_model_name}")
                fb_params = dict(request_params)
                fb_params["model"] = self.fallback_model_name
                fb_params.pop("extra_body", None)
                responses = _request(self.fallback_client, fb_params, "fallback", include_usage=self.include_usage)
            else:
                raise

        is_active = True
        try:            
            for chunk in responses:
                try:
                    delta = chunk.choices[0].delta if getattr(chunk, "choices", None) else None
                    content = getattr(delta, "content", "") if delta else ""
                except IndexError:
                    content = ""
                if content:
                    if "<think>" in content:
                        is_active = False
                        content = content.split("<think>")[0]
                    if "</think>" in content:
                        is_active = True
                        content = content.split("</think>")[-1]
                    if is_active:
                        yield content
        finally:
            responses.close()

    @staticmethod
    def _daily_client(client, seconds):
        """Bound stalls for this request only. Preserve stricter configured limits."""
        timeout = httpx.Timeout(client.timeout)
        for field, cap in (("connect", 3), ("read", seconds), ("write", 5), ("pool", 2)):
            current = getattr(timeout, field)
            if current is None or current > cap:
                setattr(timeout, field, cap)
        return client.with_options(timeout=timeout, max_retries=0)

    def _voice_stream(self, client, params, use_agent):
        # Only a new daily question with an existing fallback opts into short
        # timeouts. No new endpoint, no hedging and no replay after output.
        backup = self.client if use_agent else self.fallback_client
        model = self.model_name if use_agent else self.fallback_model_name
        daily = (not use_agent and backup is not None and bool(model)
                 and bool(params["messages"]) and params["messages"][-1].get("role") == "user")
        started = time.monotonic()
        # After two confirmed stalls, give the primary route a short rest.
        # The next ordinary turn probes it again when the window expires.
        prefer_backup = daily and started < getattr(self, "_daily_pause_until", 0)
        original = client, params
        primary_stalled = False
        if prefer_backup:
            logger.bind(tag=TAG).info("[bian-llm] starting with healthy fallback")
        for attempt in range(2):
            on_backup = bool(attempt) != prefer_backup
            if on_backup:
                client = backup
                params = dict(original[1], model=model)
                params.pop("extra_body", None)
            else:
                client, params = original
            stream = None
            committed = False
            try:
                target = self._daily_client(client, 10 if on_backup else 6) if daily else client
                stream = target.chat.completions.create(**params)
                for chunk in stream:
                    if getattr(chunk, "choices", None):
                        choice = chunk.choices[0]
                        delta = choice.delta
                        content = getattr(delta, "content", "")
                        calls = getattr(delta, "tool_calls", None)
                        if not committed and (content or calls or getattr(delta, "refusal", None)
                                              or getattr(choice, "finish_reason", None)):
                            committed = True
                            if daily and not on_backup:
                                self._daily_stalls = 0
                                self._daily_pause_until = 0
                            elif primary_stalled and (content or calls):
                                self._daily_stalls = getattr(self, "_daily_stalls", 0) + 1
                                if self._daily_stalls >= 2:
                                    self._daily_pause_until = time.monotonic() + 90
                            elapsed = int((time.monotonic() - started) * 1000)
                            logger.bind(tag=TAG).info(f"[bian-llm] attempt={attempt} first_ms={elapsed}")
                        yield content, calls
                    elif isinstance(getattr(chunk, "usage", None), CompletionUsage):
                        usage = chunk.usage
                        logger.bind(tag=TAG).info(
                            f"Token 消耗：输入 {getattr(usage, 'prompt_tokens', '未知')}，"
                            f"输出 {getattr(usage, 'completion_tokens', '未知')}，"
                            f"共计 {getattr(usage, 'total_tokens', '未知')}")
                return
            except Exception as error:
                stalled = isinstance(error, (httpx.TimeoutException, openai.APITimeoutError))
                if committed or (stream is not None and not (daily and stalled)):
                    raise
                if attempt or backup is None or not model:
                    if daily and stalled:
                        logger.bind(tag=TAG).warning("[bian-llm] both routes unavailable")
                        yield "这次连接有点慢，我还没收到回答。", None
                        return
                    raise
                elapsed = int((time.monotonic() - started) * 1000)
                logger.bind(tag=TAG).warning(
                    f"[bian-llm] fallback_ms={elapsed} error={type(error).__name__}")
                if prefer_backup:
                    self._daily_pause_until = 0
                    self._daily_stalls = 0
                elif daily and stalled:
                    primary_stalled = True
            finally:
                if stream is not None:
                    stream.close()

    def response_with_functions(self, session_id, dialogue, functions=None, **kwargs):
        dialogue = self.normalize_dialogue(dialogue)

        request_params = {
            "model": self.model_name,
            "messages": dialogue,
            "stream": True,
            **({"tools": functions} if current_turn.get() is None and functions else {}),
        }

        optional_params = {
            "max_tokens": kwargs.get("max_tokens", self.max_tokens),
            "temperature": kwargs.get("temperature", self.temperature),
            "top_p": kwargs.get("top_p", self.top_p),
            "frequency_penalty": kwargs.get("frequency_penalty", self.frequency_penalty),
        }

        for key, value in optional_params.items():
            if value is not None:
                request_params[key] = value

        # 禁用思考模式
        self._apply_thinking_disabled(request_params)

        # Smart dual-model routing: use AG model for agent tool/thinking turns, fast Qwen for casual chat
        use_agent = False
        if self.agent_client and dialogue:
            last_msg = dialogue[-1]
            last_role = last_msg.get("role", "")
            last_text = str(last_msg.get("content", ""))
            agent_hints = ("帮我", "查一下", "搜索", "天气", "新闻", "电脑", "打开", "关闭", "文件", "更新", "为什么", "怎么", "分析", "规划")
            if last_role == "tool" or len(last_text) > 28 or any(h in last_text for h in agent_hints):
                use_agent = True

        active_client = self.agent_client if use_agent else self.client
        if use_agent:
            request_params["model"] = self.agent_model_name
            logger.bind(tag=TAG).info(f"[双模型路由] 智能体/思考模式 -> {self.agent_model_name}")
        else:
            logger.bind(tag=TAG).info(f"[双模型路由] 极速日常对话 -> {self.model_name}")

        if current_turn.get() is None:
            yield from self._voice_stream(active_client, request_params, use_agent)
            return
        try:
            stream = _request(active_client, request_params, "agent" if use_agent else "primary",
                              include_usage=self.include_usage)
        except Exception as e:
            fb_client = self.client if use_agent else self.fallback_client
            fb_model = self.model_name if use_agent else self.fallback_model_name
            if fb_client and fb_model:
                logger.bind(tag=TAG).warning(f"模型 {request_params['model']} 工具调用异常 ({type(e).__name__})，自动切换兜底模型 {fb_model}")
                fb_params = dict(request_params)
                fb_params["model"] = fb_model
                fb_params.pop("extra_body", None)
                stream = _request(fb_client, fb_params, "retry_primary" if use_agent else "fallback",
                                  include_usage=self.include_usage)
            else:
                raise

        try:
            for chunk in stream:
                if getattr(chunk, "choices", None):
                    delta = chunk.choices[0].delta
                    content = getattr(delta, "content", "")
                    tool_calls = getattr(delta, "tool_calls", None) if current_turn.get() is None else None
                    yield content, tool_calls
                elif isinstance(getattr(chunk, "usage", None), CompletionUsage):
                    usage_info = getattr(chunk, "usage", None)
                    logger.bind(tag=TAG).info(
                        f"Token 消耗：输入 {getattr(usage_info, 'prompt_tokens', '未知')}，"
                        f"输出 {getattr(usage_info, 'completion_tokens', '未知')}，"
                        f"共计 {getattr(usage_info, 'total_tokens', '未知')}"
                    )
        finally:
            stream.close()
