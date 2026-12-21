"""Zero-LLM-latency voice fast-path for Bian Rover V1.5 physical commands."""

import asyncio
import json
import os
import re
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, Optional, Tuple
from urllib.parse import urlparse

import bian_apps
from addressee_detector import direct_stop, on_connection
from bian_meter import current
from core.handle.sendAudioHandle import send_stt_message
from core.providers.tools.device_mcp.mcp_handler import call_mcp_tool

if TYPE_CHECKING:
    from core.connection import ConnectionHandler

TAG = __name__

def unsafe_reference(text):
    return bool(re.search(r"(不|别|没有|如果|假如|刚才|他说|她说|比如|举例|能否|怎么|为什么|吗|[?“”「」?])", text)
                and re.search(r"(前进|后退|向前|向后|往前|往后|向左|向右|往左|往右|转|过来|巡逻|关机|休眠|升级|锁屏|点击|打开|开微信|重启|停止|停下|走|移动|跳舞|扭|删除|发送)", text)
                and not direct_stop(text))


def _match_rover_command(text: str) -> Optional[Tuple[str, Dict[str, Any], str, str]]:
    """
    Returns (mcp_tool_name, args, emotion, cute_reply) if text is a clear direct Rover command,
    else None (fall through to normal LLM chat).
    """
    from addressee_detector import MOVES, command
    action = "brake" if direct_stop(text) else MOVES.get(command(text))
    if action:
        return ("self_chassis_move", {"action": action, "duration_ms": 300,
                                      "speed": 35}, "happy", "")


def _match_pc_command(text):
    app = bian_apps.requested_app(text)
    if app:
        return ({"action": "open_app", "app": app}, "happy", bian_apps.NAMES[app])


def _call_pc_agent(payload: Dict[str, Any]) -> str:
    base = os.environ.get("BIAN_LEGACY_HUB", "").rstrip("/")
    url = urlparse(base)
    if not (url.scheme == "https" or (url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1"))):
        raise ValueError("configure a trusted Hub URL")
    req = urllib.request.Request(
        base + "/",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + (Path(__file__).resolve().parents[2] / "data/pc_agent_token.txt").read_text("utf-8").strip(),
        },
    )
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=6) as resp:
            return resp.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        with error:
            return json.dumps({"ok": False, "error": json.load(error).get("error")})


async def try_handle_rover_fast_command(conn: "ConnectionHandler", text: str, speak_fn) -> bool:
    """Only a scoped, authenticated legacy host may enable non-stop effects."""
    verdict = on_connection(conn, text)
    if not verdict.allowed or verdict.intent not in ("move", "app", "brake"):
        return False
    turn = current.get()
    key = turn.attempt("tool", "local") if turn else None
    conn.client_abort = False
    conn.sentence_id = uuid.uuid4().hex
    emotion, reply = "neutral", "没有确认执行结果，请检查设备。"
    try:
        if verdict.intent == "app":
            payload, _, _ = _match_pc_command(text)
            res = json.loads(await asyncio.to_thread(_call_pc_agent, payload))
            reply = bian_apps.report(payload["app"], res)
        else:
            tool_name, args, mood, _ = _match_rover_command(text)
            client = getattr(conn, "mcp_client", None)
            if client and client.has_tool(tool_name):
                raw = await call_mcp_tool(conn, client, tool_name, args, timeout=2)
                res = json.loads(raw) if isinstance(raw, str) else raw
                if res.get("ok") is True:
                    emotion = mood
                    reply = "收到刹车回执。" if args["action"] == "brake" else "底盘收到指令了。"
    except Exception as exc:
        conn.logger.bind(tag=TAG).warning(f"直通操作未确认: {type(exc).__name__}")
    if turn:
        turn.record(key, "local", calls=1)
        turn.attempt("tts")
    if not conn.client_abort:
        await send_stt_message(conn, text)
        await conn.websocket.send(json.dumps({"type": "llm", "text": reply,
            "emotion": emotion, "session_id": conn.session_id}))
        speak_fn(conn, reply)
    return True
