"""Optional Windows Hub bridge. The local Xiaozhi connection works without it."""
import asyncio
import os
from urllib.parse import urlparse
import hashlib
import json
from pathlib import Path
import time
import urllib.request
import uuid

from core.utils.dialogue import Message

_TOKEN = Path(__file__).resolve().parents[2] / "data/bian_bridge_token.txt"
_HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def request(device_id, op, **kwargs):
    if not device_id or not _TOKEN.is_file():
        return {}
    device = hashlib.sha256(device_id.lower().encode()).hexdigest()[:12]
    try:
        base = os.environ.get("BIAN_LEGACY_HUB", "").rstrip("/")
        url = urlparse(base)
        if not (url.scheme == "https" or (url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1"))):
            return {}
        req = urllib.request.Request(base + "/api/v4/bridge",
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
    hello = await asyncio.to_thread(request, conn.device_id, "hello")
    if not hello.get("paired"):
        return {}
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
