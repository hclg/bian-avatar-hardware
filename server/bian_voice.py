"""Optional Windows Hub bridge. The local Xiaozhi connection works without it."""
import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import re
import json
from pathlib import Path
import time
import urllib.request
import uuid

from core.utils.dialogue import Message

_TOKEN = Path(__file__).resolve().parents[2] / "data/bian_bridge_token.txt"
_HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


_BEIJING = timezone(timedelta(hours=8))


def quick_reply(text, now=None):
    """Only answer whole, unambiguous requests. Never parse a command suffix."""
    if not isinstance(text, str) or len(text) > 100:
        return None
    cmd = re.sub(r"[\s，,。！？!?、～~]", "", text)
    if cmd in {"嘿你好呀", "你好彼岸", "彼岸你好", "你好小彼岸", "彼岸在吗", "彼岸你在吗"}:
        return "wake", "我在，你说。"
    cmd = re.sub(r"^(?:你好)?(?:小彼岸|彼岸)", "", cmd)
    # Spoken forms often repeat "现在" and surround the question with a request.
    # Strip only a known request verb. Never search inside a longer instruction.
    cmd = re.sub(r"^(?:请问|麻烦你|麻烦|请)", "", cmd)
    cmd, requested = re.subn(
        r"^(?:现在)?(?:你)?(?:能不能|可不可以|可以|能否|能)?(?:帮我|给我|帮忙)?"
        r"(?:看一下|看看|看下|查一下|查查|查下|告诉我一下|告诉我|说一下|说说|说下|"
        r"播报一下|播报|报一下|报下|读一下|报(?!时$)|念一下)(?:这个|一下)?", "", cmd)
    cmd = re.sub(r"(?:可以吗|好吗|行吗|吗|么|嘛)$", "", cmd)
    if cmd in {"时间", "北京时间"} and not requested:
        return None
    dt = (now or datetime.now(_BEIJING)).astimezone(_BEIJING)
    if re.fullmatch(r"(?:现在(?:是)?)?(?:北京(?:时间)?)?几点(?:钟)?(?:了|啦|啊|呀|呢)?", cmd) or cmd in {
        "报时", "时间", "现在时间", "现在的时间", "现在是什么时间", "现在是什么时候",
        "现在时间是多少", "现在的时间是多少", "现在北京时间是多少", "当前时间",
        "北京时间", "现在的北京时间", "现在是北京时间多少", "现在几点几分"
    }:
        minute = f"{dt.minute:02d}分" if dt.minute else "整"
        return "clock", f"现在是北京时间{dt.hour}点{minute}。"
    weekday = "一二三四五六日"[dt.weekday()]
    if re.fullmatch(r"今天(?:是)?(?:星期几|周几|礼拜几)", cmd):
        return "weekday", f"今天星期{weekday}。"
    if re.fullmatch(r"今天(?:是)?(?:几月几[日号]|几号|什么日期)(?:星期几|周几)?", cmd):
        return "date", f"今天是{dt.month}月{dt.day}日，星期{weekday}。"
    return None


def request(device_id, op, **kwargs):
    if not device_id or not _TOKEN.is_file():
        return {}
    device = hashlib.sha256(device_id.lower().encode()).hexdigest()[:12]
    try:
        req = urllib.request.Request("http://192.168.1.6:8010/api/v4/bridge",
            data=json.dumps(dict(device=device, op=op, **kwargs)).encode(),
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer " + _TOKEN.read_text("utf-8").strip()})
        with _HTTP.open(req, timeout=0.65) as response:
            return json.load(response)
    except (OSError, ValueError):
        return {}


async def _notices(conn, speak):
    from core.handle.sendAudioHandle import send_stt_message
    while not conn.stop_event.is_set() and conn.websocket:
        await asyncio.sleep(2)
        if (conn.client_is_speaking or getattr(conn, "client_have_voice", False)
                or getattr(conn, "_bian_busy", False) or conn.close_after_chat
                or time.monotonic() - conn._bian_activity < 3):
            continue
        state = await asyncio.to_thread(request, conn.device_id, "claim")
        if state.get("notice") and not conn.client_is_speaking and not getattr(conn, "_bian_busy", False):
            conn.sentence_id = uuid.uuid4().hex
            conn.client_abort = False
            await send_stt_message(conn, "构建提醒")
            speak(conn, state["notice"])


async def context(conn, text, speak):
    conn._bian_activity = time.monotonic()
    state = await asyncio.to_thread(request, conn.device_id, "context", text=text[:2000])
    if not state.get("paired"):
        return {}
    old = getattr(conn, "_bian_notice", None)
    if not old or old.done():
        conn._bian_notice = asyncio.create_task(_notices(conn, speak))
    return state


def shared_chat(conn, text, state):
    if not state.get("paired"):
        return conn.chat(text)
    inserted = []
    for turn in state.get("history", []):
        if turn["source"] not in ("pc", "task"):
            continue
        if turn["user"]:
            inserted.append(Message(role="user", content=turn["user"], is_temporary=True))
        inserted.append(Message(role="assistant", content=turn["reply"], is_temporary=True))
    for message in inserted:
        conn.dialogue.put(message)
    start = len(conn.dialogue.dialogue)
    conn._bian_busy = True
    try:
        result = conn.chat(text)
        tail = conn.dialogue.dialogue[start:]
        if not conn.client_abort and len([m for m in tail if m.role == "user"]) == 1:
            reply = next((m.content for m in reversed(tail) if m.role == "assistant"
                          and m.content and not m.is_temporary), "")
            if reply:
                request(conn.device_id, "record", text=text[:2000], reply=reply[:3000], epoch=state["epoch"])
        return result
    finally:
        conn.dialogue.dialogue[:] = [m for m in conn.dialogue.dialogue if m not in inserted]
        conn._bian_busy = False
        conn._bian_activity = time.monotonic()
