"""Explicit local binaries or opt-in OpenAI-compatible providers. No autodiscovery."""

import asyncio
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp
import bian_dialogue
from bian_limits import DailyLimit
from bian_media import mono24, wav
from bian_meter import unique
from bian_speech import Vosk
from bian_worker import lanes
from bian_spot import Guard, Paraformer


class Unavailable(Exception):
    pass


class ChatDeadline(Unavailable):
    """A local, text-only inference exceeded its budget. Never retry it."""


class IncompleteAnswer(Unavailable):
    """The local text endpoint did not return a complete displayable answer."""


class UnverifiedAction(Unavailable):
    """A text model tried to report an effect without a tool receipt."""


def text_answer(answer, text_only):
    if text_only and bian_dialogue.claims_action(answer):
        raise UnverifiedAction()
    return answer


def companion_answer(choice):
    """This is a plain text channel. No thinking trace, tool call or silent cut."""
    msg = choice["message"]
    if msg.get("tool_calls") or msg.get("function_call"):
        raise UnverifiedAction()
    answer = msg.get("content")
    if (msg.get("role")!="assistant" or choice.get("finish_reason")!="stop"
            or msg.get("reasoning_content") or not isinstance(answer,str)
            or not 0<len(answer.strip())<=300
            or re.search(r"</?think>|<\|(?:im_start|im_end|endoftext)\|>",answer)):
        raise IncompleteAnswer()
    return text_answer(answer.strip(),True)


async def run(argv, data):
    if not Path(argv[0]).is_absolute():
        raise ValueError("use an absolute binary path")
    env = {
        k: v
        for k, v in os.environ.items()
        if k in ("SYSTEMROOT", "SystemRoot", "PATH", "TEMP", "TMP", "HOME", "USERPROFILE")
    }
    proc = await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env=env,
    )
    try:
        output, _ = await proc.communicate(data)
        if proc.returncode or len(output) > 4_000_000:
            raise Unavailable()
        return output
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


def endpoint(cfg):
    base = cfg["url"].rstrip("/")
    url = urlsplit(base)
    if url.username or url.password or url.query or url.fragment or not url.hostname:
        raise ValueError("invalid provider URL")
    if cfg.get("cloud") is True:
        if url.scheme != "https":
            raise ValueError("cloud requires HTTPS")
    elif url.scheme != "http" or url.hostname not in ("127.0.0.1", "::1"):
        raise ValueError("local provider must use loopback")
    return base


def traces(attempt):
    """Transport observations only, never URLs, headers or request contents."""
    if attempt is None:
        return []
    attempt["wire"] = "not_sent"
    trace = aiohttp.TraceConfig()

    async def sending(*_):
        attempt["wire"] = "sending"

    async def response(*_):
        attempt["wire"] = "response"

    trace.on_request_headers_sent.append(sending)
    trace.on_request_end.append(response)
    return [trace]


async def request(cfg, path, on_event=None, *, attempt=None, **kwargs):
    base = endpoint(cfg)
    headers = {}
    if cfg.get("key_env"):
        headers["Authorization"] = "Bearer " + os.environ[cfg["key_env"]]
    async with aiohttp.ClientSession(trust_env=False, trace_configs=traces(attempt)) as client:
        async with client.post(base + path, headers=headers, allow_redirects=False, **kwargs) as r:
            if r.status != 200:
                raise Unavailable()
            if on_event:
                size = 0
                async for line in r.content:
                    size += len(line)
                    if size > 1_000_000:
                        raise Unavailable()
                    if not line.startswith(b"data:"):
                        continue
                    data = line[5:].strip()
                    if data == b"[DONE]":
                        if attempt is not None:
                            attempt["wire"] = "complete"
                        return
                    await on_event(json.loads(data, object_pairs_hook=unique))
                raise Unavailable()
            buf = bytearray()
            async for chunk in r.content.iter_chunked(65536):
                buf.extend(chunk)
                if len(buf) > 4_000_000:
                    raise Unavailable()
            if attempt is not None:
                attempt["wire"] = "complete"
            return bytes(buf)


def companion_channel(cfg):
    """Only the independent software gateway or a standalone, unshared PC."""
    llm = cfg.get("llm", {})
    if llm.get("text_profile") != "companion" or llm.get("cloud") or llm.get("stream"):
        return False
    if cfg.get("role") == "hub":
        return not any(cfg.get(k) for k in ("bridge_url", "move", "share_context"))
    return cfg.get("software_only") is True


class Providers:
    def __init__(self, cfg):
        self.cfg = cfg
        llm = cfg.get("llm",{})
        if "text_profile" in llm and not companion_channel(cfg):
            raise ValueError("companion requires local non-streaming software chat or standalone PC")
        self.budget = DailyLimit(cfg)
        asr = cfg.get("asr", {})
        self.guard = None
        self.read_only = asr.get("engine") == "paraformer-small"
        tts = cfg.get("tts", {})
        compact = tts.get("compact_tail", False)
        if type(compact) is not bool or (compact and (
                not self.read_only or asr.get("acoustic_v2") is not True
                or tts.get("engine") != "espeak-ng" or tts.get("cloud"))):
            raise ValueError("compact_tail requires local acoustic_v2 and eSpeak NG")
        bank = {}
        if set(asr).intersection(("guard_bank","guard_digest")):
            if (not self.read_only or asr.get("acoustic_v2") is not True
                    or not isinstance(asr.get("guard_bank"),str)
                    or not isinstance(asr.get("guard_digest"),str)
                    or not re.fullmatch("[a-f0-9]{64}",asr["guard_digest"])
                    or not Path(asr["guard_bank"]).is_absolute()):
                raise ValueError("expected pinned local acoustic_v2 guard features")
            asr = dict(asr)
            bank = dict(path=asr.pop("guard_bank"),digest=asr.pop("guard_digest"))
        self.timeout = float(cfg.get("timeout", 10))
        if not 0 < self.timeout <= 60:
            raise ValueError("provider timeout must be in (0,60] seconds")
        # Keep ASR, TTS, the voice path and cloud budgets unchanged. Respect
        # explicitly configured deadlines, including on existing gateways.
        self.text_timeout = float(cfg.get("text_timeout", cfg.get("timeout", 34)))
        if not 0 < self.text_timeout <= 60:
            raise ValueError("text_timeout must be in (0,60] seconds")
        if cfg.get("role")=="hub":
            self.text_timeout=min(self.text_timeout,34)  # desktop HTTP deadline is 38 s
        supervised = asr.get("process_isolation",False)
        if type(supervised) is not bool:
            raise ValueError("process_isolation must be boolean")
        self.workers = {}
        if self.read_only:
            if (type(asr.get("stop_guard", False)) is not bool
                    or cfg.get("address", "enforce") != "enforce"
                    or cfg.get("tts", {}).get("engine") != "espeak-ng"):
                raise ValueError("read-only speech requires local TTS and enforce mode")
        if supervised:
            if (cfg.get("tts",{}).get("engine")!="espeak-ng"
                    or any(cfg.get(k,{}).get("cloud") for k in ("tts","llm","fallback"))
                    or cfg.get("address","enforce")!="enforce"):
                raise ValueError("process_isolation requires local speech and enforced addressing")
            self.recognizer,self.guard = lanes(asr,cfg["tts"],self.timeout,bank=bank)
            self.workers["asr"] = self.recognizer
            if hasattr(self.recognizer,"peers"):
                self.workers.update(self.recognizer.peers)
            elif self.guard:
                self.workers["guard"] = self.guard
        elif self.read_only:
            self.recognizer = Paraformer({k:v for k,v in asr.items() if k!="process_isolation"})
            if bank:
                from bian_spot import guard_bank
                self.guard = guard_bank(cfg["tts"],**bank)
            elif asr.get("stop_guard"):
                self.guard = Guard(cfg["tts"], enhanced=self.recognizer.online is not None)
        else:
            if set(asr).intersection({"stop_guard", "wake_model", "acoustic_v2", "manual_pause", "named_queries", "named_brake", "fine_frames", "weak_stop", "composed_cues", "timed_stops", "barge_primary", "isolated_stop", "open_zh",
                                       "ctc_offline", "ctc_stream"}):
                raise ValueError("acoustic cues require read-only local ASR")
            self.recognizer = Vosk(asr) if asr.get("engine") == "vosk" else None
        for section in ("asr", "tts", "llm", "fallback"):
            item = cfg.get(section, {})
            if item.get("url"):
                endpoint(item)
            if item.get("binary") and (
                item.get("cloud") or item.get("url") or section not in ("asr", "tts")
            ):
                raise ValueError("conflicting provider options")

    async def begin(self, turn, stage, route, cloud):
        receipt = {}
        if cloud and not await self.budget.admit(receipt):
            turn.budget_denied += 1
            return None
        return turn.attempt(stage, route, budget=receipt)

    async def transcribe(self, pcm, turn):
        cfg = self.cfg.get("asr")
        if not cfg:
            raise Unavailable()
        cloud = cfg.get("cloud") is True
        k = await self.begin(turn, "asr", "primary" if cloud else "local", cloud)
        if k is None:
            raise Unavailable()
        seconds = len(pcm) / 32000
        try:
            async with asyncio.timeout(self.timeout):
                evidence = {}
                if "binary" in cfg:
                    data = await run(
                        [cfg["binary"], "-m", cfg["model"], "-l", "zh", "-nt", "-np", "-f", "-"],
                        wav(pcm),
                    )
                    text = data.decode().strip()
                else:
                    form = aiohttp.FormData()
                    form.add_field("model", cfg["model"])
                    form.add_field("file", wav(pcm), filename="turn.wav", content_type="audio/wav")
                    result = json.loads(await request(cfg, "/audio/transcriptions", data=form,
                                                      attempt=turn.events[k]))
                    text = result["text"]
                    # Optional upstream evidence. Never interpret transcript content as metadata.
                    if cfg.get("evidence") is True:
                        evidence = {k: result.get(k) is True for k in ("media", "echo", "overlap")}
                        if isinstance(result.get("speaker"), str):
                            evidence["speaker"] = result["speaker"][:64]
                if not isinstance(text, str) or not 0 < len(text.strip()) <= 500:
                    raise Unavailable()
                return text.strip(), evidence
        finally:
            turn.record(k, "estimated" if cloud else "local", seconds=seconds)

    async def synthesize(self, text, turn):
        cfg = self.cfg.get("tts")
        if not cfg:
            raise Unavailable()
        cloud = cfg.get("cloud") is True
        k = await self.begin(turn, "tts", "primary" if cloud else "local", cloud)
        if k is None:
            raise Unavailable()
        n = sum(2 if "\u4e00" <= ch <= "\u9fff" and cfg.get("double_han") else 1 for ch in text)
        try:
            async with asyncio.timeout(self.timeout):
                if cfg.get("engine") == "espeak-ng":
                    data = await run(
                        [cfg["binary"], *(["--path=" + cfg["data"]] if cfg.get("data") else []),
                         "--stdout", "-v", "cmn", "--stdin"], (text + "\n").encode()
                    )
                elif "binary" in cfg:
                    data = await run(
                        [cfg["binary"], "--model", cfg["model"], "--output_file", "-"],
                        (text + "\n").encode(),
                    )
                else:
                    data = await request(
                        cfg,
                        "/audio/speech",
                        attempt=turn.events[k],
                        json=dict(
                            model=cfg["model"], input=text, voice=cfg["voice"], response_format="wav"
                        ),
                    )
                return mono24(data)
        finally:
            turn.record(k, "estimated" if cloud else "local", characters=n)

    async def chat(self, text, history, turn, sentence=None, *, primary_only=False, companion=False):
        instruction="中文简短回答。只有对话权限，不能声称已执行任何操作。"
        if companion:
            if not primary_only or sentence is not None or not companion_channel(self.cfg):
                raise Unavailable()
            instruction="你只能用文字交流。请结合上下文，用自然、具体的中文简短回应，尊重用户最新的要求。"
        messages = [dict(role="system", content=instruction)]
        for old in history[-2:]:
            messages.extend(
                [
                    dict(role="user", content=old["user"][:300]),
                    dict(role="assistant", content=old["reply"][:300]),
                ]
            )
        messages.append(dict(role="user", content=bian_dialogue.prompt(text,history) if primary_only else text))
        if companion and any(re.search(r"<\|(?:im_start|im_end|endoftext)\|>",m["content"]) for m in messages):
            raise Unavailable()
        attempted = None
        for name in (("llm",) if primary_only else ("llm", "fallback")):
            cfg = self.cfg.get(name)
            if not cfg:
                continue
            # A transport timeout does not prove that the provider did no work.
            # A second name for the same model and endpoint is not a fallback.
            identity = (endpoint(cfg), cfg["model"])
            if identity == attempted:
                continue
            cloud = cfg.get("cloud") is True
            key = await self.begin(turn, "llm", "fallback" if name == "fallback" else "primary", cloud)
            if key is None:
                continue
            attempted = identity
            text_only = primary_only and not cloud and sentence is None
            limit = self.text_timeout if text_only else self.timeout
            emitted = False
            try:
                if cfg.get("stream") is True:
                    answer = pending = ""

                    async def receive(event):
                        nonlocal answer, pending, emitted
                        turn.tokens(key, event.get("usage"))
                        for choice in event.get("choices", [])[:1]:
                            part = choice.get("delta", {}).get("content") or ""
                            if not isinstance(part, str):
                                raise Unavailable()
                            part = part[: 180 - len(answer)]
                            answer += part
                            pending += part
                            if (
                                sentence
                                and pending.strip()
                                and (re.search("[。！？!?\n]", pending) or len(pending) >= 50)
                            ):
                                emitted = True
                                await sentence(pending.strip())
                                pending = ""

                    async with asyncio.timeout(limit):
                        await request(
                            cfg,
                            "/chat/completions",
                            on_event=receive,
                            attempt=turn.events[key],
                            json=dict(
                                model=cfg["model"],
                                messages=messages,
                                max_tokens=128,
                                stream=True,
                                stream_options={"include_usage": True},
                            ),
                        )
                    if not answer.strip():
                        raise Unavailable()
                    if sentence and pending.strip():
                        emitted = True
                        await sentence(pending.strip())
                    return text_answer(answer.strip(), text_only)
                async with asyncio.timeout(limit):
                    data = json.loads(
                        await request(
                            cfg,
                            "/chat/completions",
                            attempt=turn.events[key],
                            json=dict(
                                model=cfg["model"], messages=messages, max_tokens=128, stream=False
                            ),
                        ), object_pairs_hook=unique
                    )
                turn.tokens(key, data.get("usage"))
                if companion:
                    return companion_answer(data["choices"][0])
                answer = data["choices"][0]["message"]["content"]
                if isinstance(answer, str) and answer.strip():
                    return text_answer(answer.strip()[:180], text_only)
            except (
                aiohttp.ClientError,
                TimeoutError,
                ValueError,
                IndexError,
                TypeError,
                KeyError,
                Unavailable,
                OSError,
                AttributeError,
            ) as exc:
                if isinstance(exc, (UnverifiedAction,IncompleteAnswer)):
                    raise
                if text_only and isinstance(exc, TimeoutError):
                    raise ChatDeadline() from None
                if emitted:
                    raise Unavailable() from None
                continue
            finally:
                if not cloud:
                    turn.record(key, "local", **turn.events[key]["units"])
                elif turn.events[key].get("wire") in ("not_sent", "sending", "response"):
                    turn.record(key, "missing", **turn.events[key]["units"])
        raise Unavailable()
