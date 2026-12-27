"""Explicit local binaries or opt-in OpenAI-compatible providers. No autodiscovery."""

import asyncio
from contextlib import contextmanager
import errno
import json
import os
import re
from pathlib import Path
import stat
import struct
import sys
import unicodedata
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


class ProviderRejected(Unavailable):
    def __init__(self, status):
        self.status = status


class BudgetDenied(Unavailable):
    """No admission, no outbound request."""


class ChatDeadline(Unavailable):
    """A local, text-only inference exceeded its budget. Never retry it."""


class IncompleteAnswer(Unavailable):
    """The local text endpoint did not return a complete displayable answer."""


class PartialAnswer(IncompleteAnswer):
    def __init__(self, visible):
        # Never put a response body in exception messages or logs.
        self.visible = visible
        super().__init__()


class UnverifiedAction(Unavailable):
    """A text model tried to report an effect without a tool receipt."""


def text_answer(answer, text_only):
    if text_only and bian_dialogue.claims_action(answer):
        raise UnverifiedAction()
    return answer


INTERNAL_TAGS = (
    "think", "thinking", "thought", "reasoning", "analysis",
    "system-instruction", "system_instruction", "system-prompt", "system_prompt",
    "system-reminder", "system_reminder", "system-message", "system_message", "system",
    "developer-instruction", "developer_instruction",
    "internal-instruction", "internal_instruction",
    "internal-thought", "internal_thought", "internal",
)


def scan_internal_markup(text, *, final=False):
    """Return (disallowed, pending) for relay/model internal tags outside Markdown code.

    Fenced code blocks and closed inline code spans are preserved as code examples.
    During streaming (final=False), a trailing internal-tag prefix or unclosed inline
    code span containing '<' sets pending=True so no internal tag fragment is emitted.
    """
    n = len(text)
    i = 0
    fence_char = ""
    fence_len = 0
    pending = False
    line_start = True

    while i < n:
        ch = text[i]
        if fence_char:
            if line_start:
                j = i
                while j < n and j - i < 3 and text[j] == " ":
                    j += 1
                k = j
                while k < n and text[k] == fence_char:
                    k += 1
                if k - j >= fence_len:
                    m = k
                    while m < n and text[m] in " \t":
                        m += 1
                    if m == n or text[m] in "\r\n":
                        fence_char = ""
                        fence_len = 0
                        i = m + 1 if m < n else m
                        if i < n and text[m] == "\r" and text[i] == "\n":
                            i += 1
                        line_start = True
                        continue
            line_start = ch == "\n"
            i += 1
            continue

        if line_start:
            j = i
            while j < n and j - i < 3 and text[j] == " ":
                j += 1
            if j < n and text[j] in ("`", "~"):
                fc = text[j]
                k = j
                while k < n and text[k] == fc:
                    k += 1
                run = k - j
                if run >= 3:
                    nl = text.find("\n", k)
                    info = text[k:n if nl == -1 else nl]
                    if fc == "~" or "`" not in info:
                        fence_char = fc
                        fence_len = run
                        if nl == -1:
                            return False, False
                        i = nl + 1
                        line_start = True
                        continue
                elif not final and k == n:
                    return False, True

        if ch == "`":
            k = i
            while k < n and text[k] == "`":
                k += 1
            ticks = k - i
            pos = k
            closed = False
            while pos < n:
                if text[pos] == "\n" and pos + 1 < n and text[pos + 1] == "\n":
                    break
                if text[pos] == "`":
                    end = pos
                    while end < n and text[end] == "`":
                        end += 1
                    if end - pos == ticks:
                        i = end
                        line_start = False
                        closed = True
                        break
                    pos = end
                    continue
                pos += 1
            if closed:
                continue
            if not final and pos == n and ("<" in text[k:] or k == n):
                return False, True
            i = k
            line_start = False
            continue

        if ch == "<":
            if i + 1 == n:
                if not final:
                    pending = True
                i += 1
                line_start = False
                continue
            nxt = text[i + 1]
            if nxt == "|":
                return True, False
            j = i + 2 if nxt == "/" else i + 1
            if j == n:
                if not final:
                    pending = True
                i = n
                line_start = False
                continue
            k = j
            while k < n and (text[k].isalnum() or text[k] in "-_"):
                k += 1
            name = text[j:k].lower()
            if k == n:
                if name and any(tag.startswith(name) for tag in INTERNAL_TAGS):
                    if final and name in INTERNAL_TAGS:
                        return True, False
                    if not final:
                        pending = True
            else:
                if name in INTERNAL_TAGS and text[k] in "> \t\r\n/":
                    return True, False

        line_start = ch == "\n"
        i += 1

    return False, pending


def companion_answer(choice, *, limit=300):
    """This is a plain text channel. No thinking trace, tool call or silent cut."""
    msg = choice["message"]
    if msg.get("tool_calls") or msg.get("function_call"):
        raise UnverifiedAction()
    answer = msg.get("content")
    if (msg.get("role")!="assistant" or choice.get("finish_reason")!="stop"
            or msg.get("reasoning_content") or not isinstance(answer,str)
            or not 0<len(answer.strip())<=limit
            or scan_internal_markup(answer, final=True)[0]):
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


async def request(cfg, path, on_event=None, *, attempt=None, bearer=None, **kwargs):
    base = endpoint(cfg)
    headers = {}
    if bearer is not None:
        headers["Authorization"] = "Bearer " + bearer
    elif cfg.get("key_env"):
        headers["Authorization"] = "Bearer " + os.environ[cfg["key_env"]]
    async with aiohttp.ClientSession(trust_env=False, trace_configs=traces(attempt)) as client:
        async with client.post(base + path, headers=headers, allow_redirects=False, **kwargs) as r:
            if r.status != 200:
                raise ProviderRejected(r.status)
            if on_event:
                size = 0
                async for line in r.content:
                    size += len(line)
                    if size > 1_000_000:
                        raise Unavailable()
                    if not line.startswith(b"data:"):
                        continue
                    data = line[5:].strip()
                    if not data:
                        continue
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


@contextmanager
def _relay_fd(directory, uid, name="BIAN_AG_KEY"):
    """Pin each component. Do not follow links, block on FIFOs or reopen by name."""
    if (name not in ("BIAN_AG_KEY","BIAN_QWEN_KEY") or directory.anchor != "/"
            or ".." in directory.parts or len(directory.parts) < 2):
        raise ValueError()
    flags = os.O_NOFOLLOW | os.O_CLOEXEC
    search = flags | os.O_DIRECTORY | getattr(os, "O_PATH", os.O_RDONLY)
    parent = os.open("/", search)
    try:
        for part in directory.parts[1:]:
            child = os.open(part, search, dir_fd=parent)
            os.close(parent)
            parent = child
        info = os.fstat(parent)
        if info.st_uid not in (0, uid) or info.st_mode & 0o022:
            raise ValueError()
        fd = os.open(name, flags | os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY, dir_fd=parent)
        try:
            yield fd
        finally:
            os.close(fd)
    finally:
        os.close(parent)


def _systemd_read_acl(uid):
    # Linux UAPI posix_acl_xattr v2. Compare the entire canonical ACL, including
    # undefined IDs, so even extra masked, duplicate or malformed entries fail.
    undefined = 0xffffffff
    entries = (
        (0x01, 4, undefined),  # owner (root)
        (0x02, 4, uid),        # named service user
        (0x04, 0, undefined),  # owning group
        (0x10, 4, undefined),  # group class mask, reflected in st_mode
        (0x20, 0, undefined),  # other
    )
    return struct.pack("<I", 2) + b"".join(struct.pack("<HHI", *entry) for entry in entries)


def _relay_metadata(fd, uid):
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 16 <= info.st_size <= 4098:
        raise ValueError()
    mode = stat.S_IMODE(info.st_mode)
    private = mode in (0o400, 0o600) and info.st_uid == uid
    if not private and not (sys.platform == "linux" and mode == 0o440 and 0 < uid < 0xffffffff
                            and info.st_uid == info.st_gid == 0):
        raise ValueError()
    if sys.platform == "linux":
        try:
            acl = os.getxattr(fd, "system.posix_acl_access")
        except OSError as exc:
            if not private or exc.errno != errno.ENODATA:
                raise
        else:
            if private or acl != _systemd_read_acl(uid):
                raise ValueError()
    # Exclude atime, which the read itself may change.
    return info.st_size, (info.st_dev, info.st_ino, info.st_mode, info.st_uid, info.st_gid,
                          info.st_ctime_ns, info.st_mtime_ns)


def relay_secret(name="BIAN_AG_KEY"):
    """Read the dedicated credential only after checking the open file itself."""
    try:
        uid = os.geteuid()
        with _relay_fd(Path(os.getenv("CREDENTIALS_DIRECTORY", "")), uid, name) as fd:
            size, version = _relay_metadata(fd, uid)
            raw = os.read(fd, 4099)
            if len(raw) != size or _relay_metadata(fd, uid) != (size, version):
                raise ValueError()
        value = raw.removesuffix(b"\n").removesuffix(b"\r")
        if not re.fullmatch(rb"[!-~]{16,4096}",value):
            raise ValueError()
        return value.decode("ascii")
    except (ValueError, OSError, TypeError, AttributeError, NotImplementedError):
        raise ValueError("missing or invalid dedicated relay credential") from None


LEGACY_FAST_MODEL = "Qwen/Qwen2.5-7B-Instruct"
# Exact domestic catalog IDs. A change requires a reviewed capability and
# a fresh page approval (the binding includes the full case-sensitive ID).
FAST_MODELS = {
    LEGACY_FAST_MODEL: "none",
    "THUDM/GLM-4-9B-0414": "none",
    "Qwen/Qwen3-8B": "disable",
    "Pro/Qwen/Qwen2.5-7B-Instruct": "none",
    "Qwen/Qwen2.5-14B-Instruct": "none",
    "Qwen/Qwen3-30B-A3B-Instruct-2507": "none",
}


def page_profile(cfg):
    """Mutually exclusive profiles. Transition only reuses an existing HTTP loopback."""
    if (cfg.get("role")!="gateway" or cfg.get("software_only") is not True
            or cfg.get("software_owner") is not True or {"fallback","voice_stock","asr","tts"} & cfg.keys()):
        raise ValueError("page grants require a standalone software gateway")
    if cfg["gateway_inference"]=="off" and "llm" not in cfg:
        return
    llm=cfg.get("llm")
    if (cfg["gateway_inference"]!="transition_ag"
            or not isinstance(llm,dict) or not isinstance(llm.get("url"),str)
            or llm.get("cloud",False) is not False or "binary" in llm or "engine" in llm
            or not re.fullmatch(r"http://(?:127\.0\.0\.1|\[::1\]):[1-9][0-9]{0,4}/v1",endpoint(llm))
            or not urlsplit(llm["url"]).port
            or llm.get("key_env") in ("BIAN_AG_KEY","BIAN_QWEN_KEY")
            or not isinstance(llm.get("display_name","local"),str)
            or not re.fullmatch(r"[A-Za-z0-9 ._/-]{1,64}",llm.get("display_name","local"))
            or {"qwen","qwen_calls_per_day","qwen_budget_database"} & cfg.keys()
            or cfg.get("share_context",False) is not False):
        raise ValueError("model-free requires off and no llm; transition_ag requires only an existing loopback primary")


def remote_config(cfg):
    page_profile(cfg)
    channels = {}
    for name,credential in (("qwen","BIAN_QWEN_KEY"),("ag","BIAN_AG_KEY")):
        item=cfg.get(name,{"enabled":False})
        if not isinstance(item,dict) or type(item.get("enabled")) is not bool:
            raise ValueError("expected explicit "+name+".enabled")
        if not item["enabled"]:
            continue
        options = {"thinking","include_usage"} if name=="qwen" else set()
        if (item.keys()-{"enabled","cloud","url","model","credential","stream","max_tokens"}-options
                or item.get("cloud") is not True or item.get("credential")!=credential
                or not isinstance(item.get("url"),str) or type(item.get("stream",False)) is not bool
                or type(item.get("max_tokens")) is not int or not 64<=item["max_tokens"]<=1024
                or not isinstance(item.get("model"),str)
                or not re.fullmatch(r"[A-Za-z0-9._/-]{1,128}",item["model"])
                or not re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?/v1",endpoint(item))
                or urlsplit(item["url"]).port==0):
            raise ValueError("invalid "+name+" endpoint, model, output limit or dedicated credential reference")
        if name=="qwen":
            synthetic=(urlsplit(item["url"]).hostname=="127.0.0.1"
                       and urlsplit(cfg["owner_origin"]).hostname in ("localhost","127.0.0.1","companion.invalid"))
            # Keep the existing channel/grant/ledger name. The administrator
            # supplies the exact catalog ID with a verified capability, never a
            # client-selected model, implicit alias or speculative retry.
            model=item["model"]
            if (endpoint(item)!="https://api.siliconflow.cn/v1" and not synthetic
                    or model not in FAST_MODELS
                    or item.get("thinking",FAST_MODELS[model])!=FAST_MODELS[model]
                    or type(item.get("include_usage",False)) is not bool
                    or item.get("include_usage") and not item.get("stream")):
                raise ValueError("check SiliconFlow domestic endpoint, exact model and non-thinking capability")
        elif (not item["model"].startswith("gemini-") or urlsplit(item["url"]).hostname=="api.siliconflow.cn"
              or "qwen" in channels and endpoint(item)==endpoint(channels["qwen"])):
            raise ValueError("use a separate approved Gemini endpoint and model")
        channels[name]=item.copy()
    return channels


def relay_config(cfg):
    """A separate software-only channel. Never used by primary/fallback dispatch."""
    if "ag" not in cfg:
        return
    relay = cfg["ag"]
    if not isinstance(relay,dict) or type(relay.get("enabled")) is not bool:
        raise ValueError("expected explicit ag.enabled")
    if not relay["enabled"]:
        return
    if (cfg.get("role") != "gateway" or cfg.get("software_only") is not True
            or cfg.get("software_owner") is not True or not cfg.get("cloud_calls_per_day")
            or not cfg.get("llm") or cfg["llm"].get("cloud") or cfg.get("fallback")
            or relay.keys() - {"enabled","url","cloud","model","credential","max_tokens","task_mode","local_on_limit","stream"}
            or relay.get("cloud") is not True or relay.get("credential") != "BIAN_AG_KEY"
            or type(relay.get("max_tokens")) is not int or not 64 <= relay["max_tokens"] <= 1024
            or not isinstance(relay.get("model"), str) or not re.fullmatch(r"[A-Za-z0-9._/-]{1,128}",relay["model"])
            or not isinstance(relay.get("url"),str)
            or not isinstance(cfg["llm"].get("display_name"),str)
            or not re.fullmatch(r"[A-Za-z0-9 ._/-]{1,64}",cfg["llm"]["display_name"])
            or any(type(relay.get(k,False)) is not bool for k in ("task_mode","local_on_limit","stream"))):
        raise ValueError("invalid software chat relay configuration")
    base = endpoint(relay)
    if not re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?/v1",base) or urlsplit(base).port == 0:
        raise ValueError("expected approved HTTPS v1 base")
    relay_secret()
    return relay.copy()


def visible_text(text):
    return any(not c.isspace() and unicodedata.category(c)[0] not in "CM" for c in text)


class RelayStream:
    """Only assistant content can be previewed. Completion still requires [DONE]."""
    def __init__(self,turn,key,preview=None):
        self.turn,self.key = turn,key
        self.preview = preview
        self.text = ""
        self.sent = 0
        self.finish = None

    async def receive(self, frame):
        self.turn.tokens(self.key,frame.get("usage"))
        choices = frame.get("choices",[])
        if not choices:
            if choices!=[] or not frame.get("usage") and "choices" not in frame:
                raise IncompleteAnswer()
            return
        if len(choices)!=1 or self.finish is not None or choices[0].get("index",0)!=0:
            raise IncompleteAnswer()
        delta = choices[0]["delta"]
        if delta.get("tool_calls") or delta.get("function_call"):
            raise UnverifiedAction()
        content = delta.get("content")
        if delta.get("role","assistant")!="assistant" or content is not None and not isinstance(content,str):
            raise IncompleteAnswer()
        if content:
            self.text+=content
            if len(self.text)>8192:
                raise IncompleteAnswer()
            if "first_content_ms" not in self.turn.events[self.key] and visible_text(content):
                self.turn.events[self.key]["first_content_ms"]=self.turn.elapsed()
            # Bounded deltas. Do not delay the first visible character for a
            # full sentence, [DONE], usage frame or another model request.
            if (self.preview and visible_text(self.text[self.sent:])
                    and (not self.sent or len(self.text)-self.sent>=16 or content.endswith(("。","！","？","\n")))):
                if await self.preview(self.text,self.sent):
                    self.sent=len(self.text)
        self.finish = choices[0].get("finish_reason")

    def choice(self):
        return dict(finish_reason=self.finish,message=dict(role="assistant",content=self.text))


class Providers:
    def __init__(self, cfg):
        self.cfg = cfg
        llm = cfg.get("llm",{})
        if "text_profile" in llm and not companion_channel(cfg):
            raise ValueError("companion requires local non-streaming software chat or standalone PC")
        if "harness" in llm:
            if type(llm["harness"]) is not bool:
                raise ValueError("llm.harness must be boolean")
            if llm["harness"]:
                if (cfg.get("role") != "hub" or llm.get("cloud") is True
                        or "text_profile" in llm or not llm.get("url")
                        or not endpoint(llm).startswith(("http://127.0.0.1", "http://[::1]"))):
                    raise ValueError("harness requires a local loopback hub llm")
                for opt, lo, hi in (("max_tokens", 64, 4096), ("max_chars", 180, 8000)):
                    if opt in llm and (type(llm[opt]) is not int or not lo <= llm[opt] <= hi):
                        raise ValueError(f"invalid llm.{opt} for harness")
        self.budget = DailyLimit(cfg)
        self.page_remote = "gateway_inference" in cfg
        self.model_free = cfg.get("gateway_inference")=="off"
        self.transition = cfg.get("gateway_inference")=="transition_ag"
        if not self.model_free and ("qwen" in cfg or "qwen_calls_per_day" in cfg or "qwen_budget_database" in cfg):
            raise ValueError("Qwen requires explicit gateway_inference off")
        self.remote = remote_config(cfg) if self.page_remote else {}
        self.relay = None if self.page_remote else relay_config(cfg)
        self.external_limits = {"ag":self.budget}
        if "qwen" in self.remote:
            self.external_limits["qwen"]=DailyLimit(dict(cloud_calls_per_day=cfg.get("qwen_calls_per_day",0),
                                                         budget_database=cfg.get("qwen_budget_database")))
        for name in self.remote:
            if not self.external_limits[name].limit:
                raise ValueError("configure a separate positive "+name+" daily limit and database")
        self.unavailable = set()
        for name,item in self.remote.items():
            try:
                relay_secret(item["credential"])
            except ValueError:
                self.unavailable.add(name)
        if len(self.remote)==2 and not self.unavailable and relay_secret()==relay_secret("BIAN_QWEN_KEY"):
            raise ValueError("independent provider credentials required")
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

    async def relay_chat(self, text, history, turn, authorized, *, provider=None, emit=None):
        """One attempt. A preview cannot advance the thread or execute anything."""
        cfg = self.remote.get(provider) if provider else self.relay
        if not cfg or provider in self.unavailable or not authorized():
            raise Unavailable()
        messages = [dict(role="system", content=(
            "用自然的中文回应，遵循用户最新的要求和纠正。倾诉时先倾听。"
            "排查时结合已尝试的步骤，给用户能做的检查和判断依据。"
            "你只能对话，不能查看屏幕或私有资料，不能执行操作、安排提醒或声称已执行。"))]
        for pair in history[-2:]:
            messages.extend([dict(role="user",content=pair["user"]),dict(role="assistant",content=pair["reply"])])
        messages.append(dict(role="user",content=text))
        if provider:
            receipt = {}
            if not await self.external_limits[provider].admit(receipt):
                turn.budget_denied += 1
                raise BudgetDenied()
            key = turn.attempt("llm","primary",budget=receipt)
            turn.events[key]["external_provider"]=provider
        else:
            key = await self.begin(turn, "llm", "primary", True)
        if key is None:
            raise BudgetDenied()
        event = turn.events[key]
        event["wire"] = "not_sent"
        try:
            bearer = relay_secret(cfg["credential"])
            if not authorized():
                raise Unavailable()
            payload = dict(model=cfg["model"], messages=messages, max_tokens=cfg["max_tokens"],
                           stream=cfg.get("stream",False))
            if provider=="qwen" and FAST_MODELS[cfg["model"]]=="disable":
                payload["enable_thinking"]=False
            async with asyncio.timeout(min(25, self.text_timeout)):
                if payload["stream"]:
                    if provider!="qwen" or cfg.get("include_usage"):
                        payload["stream_options"] = dict(include_usage=True)

                    async def preview(value,sent):
                        # Never forward raw SSE. Hold possible split internal markup or
                        # secret prefixes, including a key split over chunks.
                        if not authorized() or bearer in value:
                            raise Unavailable()
                        disallowed, pending = scan_internal_markup(value)
                        if disallowed:
                            raise Unavailable()
                        if pending or bearer[0] in value and any(
                                value.endswith(bearer[:i]) for i in range(1,min(len(value)+1,len(bearer)))):
                            return False
                        text_answer(value,True)
                        await emit(provider,value[sent:])
                        return True

                    stream = RelayStream(turn,key,preview if provider and emit else None)
                    await request(cfg, "/chat/completions", attempt=event, bearer=bearer,
                                  json=payload, on_event=stream.receive)
                    choice = stream.choice()
                else:
                    raw = await request(cfg, "/chat/completions", attempt=event, bearer=bearer, json=payload)
                    data = json.loads(raw, object_pairs_hook=unique)
                    turn.tokens(key, data.get("usage"))
                    if len(data["choices"]) != 1:
                        raise IncompleteAnswer()
                    choice = data["choices"][0]
            # A separate reasoning field is intentionally discarded. Unknown
            # stop causes, inline thinking, relay wrapper tags and action claims fail closed.
            message = dict(choice["message"])
            message.pop("reasoning_content", None)
            partial = choice["finish_reason"] == "length"
            answer = companion_answer(dict(message=message,finish_reason="stop" if partial else choice["finish_reason"]),
                                      limit=8192)
            if (bearer in answer or not visible_text(answer) or not authorized()
                    or scan_internal_markup(answer, final=True)[0]):
                raise Unavailable()
            if partial:
                raise PartialAnswer(answer)
            return answer
        except TimeoutError:
            raise ChatDeadline() from None
        except (aiohttp.ClientError, OSError, ValueError, KeyError, TypeError, IndexError, AttributeError,RecursionError):
            raise Unavailable() from None
        finally:
            if event["ms"] is None:
                turn.record(key,"missing")
            # Generic primary rates may describe a different provider. This
            # opt-in relay has no verified unit price, even when usage is known.
            event["cost"] = None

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

    async def chat(self, text, history, turn, sentence=None, *, primary_only=False, companion=False, session_id=None):
        llm_cfg = self.cfg.get("llm", {})
        harness_mode = (
            primary_only
            and not companion
            and sentence is None
            and self.cfg.get("role") == "hub"
            and llm_cfg.get("harness") is True
            and not llm_cfg.get("cloud")
        )
        max_chars = int(llm_cfg.get("max_chars", 1600)) if harness_mode else 180
        req_max_tokens = int(llm_cfg.get("max_tokens", 700)) if harness_mode else 128
        instruction="中文简短回答。只有对话权限，不能声称已执行任何操作。"
        if companion:
            if not primary_only or sentence is not None or not companion_channel(self.cfg):
                raise Unavailable()
            instruction="你只能用文字交流。请结合上下文，用自然、具体的中文简短回应，尊重用户最新的要求。"
        messages = [] if harness_mode else [dict(role="system", content=instruction)]
        hist_cap = max_chars if harness_mode else 300
        for old in history[-2:]:
            messages.extend(
                [
                    dict(role="user", content=old["user"][:hist_cap]),
                    dict(role="assistant", content=old["reply"][:hist_cap]),
                ]
            )
        messages.append(dict(role="user", content=bian_dialogue.prompt(text,history) if primary_only and not harness_mode else text))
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
            text_only = primary_only and not cloud and sentence is None and not harness_mode
            limit = self.text_timeout if (primary_only and not cloud and sentence is None) else self.timeout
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
                            part = part[: max_chars - len(answer)]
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

                    body = dict(
                        model=cfg["model"],
                        messages=messages,
                        max_tokens=req_max_tokens,
                        stream=True,
                        stream_options={"include_usage": True},
                    )
                    if harness_mode and session_id:
                        body["user"] = session_id
                    async with asyncio.timeout(limit):
                        await request(
                            cfg,
                            "/chat/completions",
                            on_event=receive,
                            attempt=turn.events[key],
                            json=body,
                        )
                    if not answer.strip():
                        raise Unavailable()
                    if sentence and pending.strip():
                        emitted = True
                        await sentence(pending.strip())
                    return text_answer(answer.strip(), text_only)
                body = dict(
                    model=cfg["model"], messages=messages, max_tokens=req_max_tokens, stream=False
                )
                if harness_mode and session_id:
                    body["user"] = session_id
                async with asyncio.timeout(limit):
                    data = json.loads(
                        await request(
                            cfg,
                            "/chat/completions",
                            attempt=turn.events[key],
                            json=body,
                        ), object_pairs_hook=unique
                    )
                turn.tokens(key, data.get("usage"))
                if companion:
                    return companion_answer(data["choices"][0])
                answer = data["choices"][0]["message"]["content"]
                if isinstance(answer, str) and answer.strip():
                    return text_answer(answer.strip()[:max_chars], text_only)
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
