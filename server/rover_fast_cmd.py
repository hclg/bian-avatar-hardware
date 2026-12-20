"""Zero-LLM-latency voice fast-path for Bian Rover V1.5 physical commands."""

import asyncio
import json
import re
import urllib.request
import uuid
from typing import Optional, Tuple, Dict, Any, TYPE_CHECKING

from core.providers.tools.device_mcp.mcp_handler import call_mcp_tool
from core.handle.sendAudioHandle import send_stt_message

if TYPE_CHECKING:
    from core.connection import ConnectionHandler

TAG = __name__

# Question words: if present, let the LLM answer conversationally instead of treating as a raw command
_QUESTION_MARKERS = ("为什么", "怎么", "能不能", "可以吗", "是什么", "啥意思", "会不会", "吗")


def _clean(text: str) -> str:
    return re.sub(r"[\s，。！？、,.!?~～…“”\"'：:;；\-—]+", "", text or "").strip()


def _match_rover_command(text: str) -> Optional[Tuple[str, Dict[str, Any], str, str]]:
    """
    Returns (mcp_tool_name, args, emotion, cute_reply) if text is a clear direct Rover command,
    else None (fall through to normal LLM chat).
    """
    cleaned = _clean(text)
    if not cleaned or len(cleaned) > 16:
        return None
    if any(q in cleaned for q in _QUESTION_MARKERS):
        return None

    # 1. Emergency stop (highest priority)
    if any(k in cleaned for k in ("停下", "停车", "急停", "别动", "立定", "停止")):
        return ("self_chassis_move", {"action": "brake", "speed": 80, "duration_ms": 200}, "surprised", "好嘞，马上刹车！")

    # 2. Power / Sleep / Deep-sleep
    if any(k in cleaned for k in ("远程关机", "彻底关机", "深度休眠", "关机休息", "关机吧")):
        return ("self_system_set_power_mode", {"mode": "deep_sleep"}, "sleepy", "晚安啦，我去深度休眠省电咯，按按键叫醒我！")
    if any(k in cleaned for k in ("休眠", "省电模式", "省电休眠", "睡一会", "去睡觉")):
        return ("self_system_set_power_mode", {"mode": "sleep"}, "sleepy", "好哒，我先休眠省电啦，手机网页随时叫醒我哦！")

    # 3. Remote OTA check
    if any(k in cleaned for k in ("检查更新", "系统更新", "远程更新", "升级系统", "升级固件")):
        return ("self_system_check_ota_update", {}, "thinking", "收到，我马上连服务器检查有没有新版本！")

    # 4. Choreographed emotes
    if any(k in cleaned for k in ("转圈", "转个圈", "转一圈", "原地转")):
        return ("self_chassis_perform", {"emote": "spin_happy"}, "laughing", "好呀，开心转圈圈给你看！")
    if any(k in cleaned for k in ("扭一扭", "扭动", "撒娇", "跳个舞", "跳舞")):
        return ("self_chassis_perform", {"emote": "wiggle"}, "loving", "嘿嘿，扭一扭撒个娇~")
    if any(k in cleaned for k in ("巡逻", "巡检", "转一转")):
        return ("self_chassis_perform", {"emote": "patrol"}, "thinking", "收到，开始巡逻桌面啦！")
    if any(k in cleaned for k in ("害羞", "躲起来")):
        return ("self_chassis_perform", {"emote": "shy_retreat"}, "embarrassed", "哎呀，害羞退退退~")
    if any(k in cleaned for k in ("凑近", "靠过来")):
        return ("self_chassis_perform", {"emote": "nod"}, "loving", "我凑近看看你呀~")

    # 5. Directional moves (parse slight distance cue)
    dur = 900
    if any(k in cleaned for k in ("一点", "一步", "一下")):
        dur = 650
    elif any(k in cleaned for k in ("多走", "远一点", "两步", "三步")):
        dur = 1400

    if any(k in cleaned for k in ("前进", "往前", "向前", "直走", "走过来", "过来吧", "走一步", "走一点")):
        return ("self_chassis_move", {"action": "forward", "speed": 80, "duration_ms": dur}, "happy", "好嘞，出发咯！")
    if any(k in cleaned for k in ("后退", "往后", "向后", "退后", "倒车", "退一点", "退一步")):
        return ("self_chassis_move", {"action": "backward", "speed": 80, "duration_ms": dur}, "winking", "收到，小心倒车啦！")
    if any(k in cleaned for k in ("左转", "向左", "往左")):
        return ("self_chassis_move", {"action": "turn_left", "speed": 80, "duration_ms": 550}, "happy", "好哒，向左转！")
    if any(k in cleaned for k in ("右转", "向右", "往右")):
        return ("self_chassis_move", {"action": "turn_right", "speed": 80, "duration_ms": 550}, "happy", "好哒，向右转！")

    return None


def _match_pc_command(text: str) -> Optional[Tuple[Dict[str, Any], str, str]]:
    cleaned = _clean(text)
    if not cleaned or len(cleaned) > 16 or any(q in cleaned for q in _QUESTION_MARKERS):
        return None
    if any(k in cleaned for k in ("锁屏", "锁定电脑")):
        return ({"action": "lock_screen"}, "winking", "好嘞，已帮你把电脑锁屏！")
    if any(k in cleaned for k in ("电脑睡眠", "让电脑休眠")):
        return ({"action": "sleep_pc"}, "sleepy", "收到，电脑马上进入睡眠模式！")
    if any(k in cleaned for k in ("关闭电脑", "电脑关机")):
        return ({"action": "shutdown_pc", "delay_s": 10}, "surprised", "好哒，10秒后关闭电脑！")
    if any(k in cleaned for k in ("打开微信", "开微信")):
        return ({"action": "open_app", "app": "wechat"}, "happy", "好嘞，正在帮你打开微信！")
    if any(k in cleaned for k in ("打开浏览器", "开浏览器")):
        return ({"action": "open_app", "app": "edge"}, "happy", "好哒，正在打开浏览器！")
    if any(k in cleaned for k in ("打开记事本", "开记事本")):
        return ({"action": "open_app", "app": "notepad"}, "happy", "好嘞，记事本已打开！")
    if any(k in cleaned for k in ("打开控制台", "打开桌面app", "打开jarvis")):
        return ({"action": "open_bian_app"}, "happy", "好哒，正在为你打开贾维斯控制台！")
    if any(k in cleaned for k in ("点一下鼠标", "鼠标左键", "点击左键")):
        return ({"action": "mouse_click", "button": "left"}, "winking", "好嘞，已点击鼠标左键！")
    if any(k in cleaned for k in ("鼠标右键", "点击右键")):
        return ({"action": "mouse_click", "button": "right"}, "winking", "好哒，已点击鼠标右键！")
    return None


def _call_pc_agent(payload: Dict[str, Any]) -> str:
    req = urllib.request.Request(
        "http://192.168.1.6:8010/",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer 3Sih3lqdNI7hVMFx7RBpeN5prbVTZdlE",
        },
    )
    with urllib.request.urlopen(req, timeout=3) as resp:
        return resp.read().decode("utf-8")


async def try_handle_rover_fast_command(conn: "ConnectionHandler", text: str, speak_fn) -> bool:
    """
    If `text` matches a clear Bian Rover physical/power/OTA or PC-control command,
    execute immediately (~15ms) without waiting for 2 LLM turns.
    """
    pc_matched = _match_pc_command(text)
    if pc_matched:
        payload, emotion, reply = pc_matched
        await send_stt_message(conn, text)
        conn.client_abort = False
        conn.sentence_id = str(uuid.uuid4().hex)
        try:
            res = await asyncio.to_thread(_call_pc_agent, payload)
            conn.logger.bind(tag=TAG).info(f"[电脑极速控制] {payload} -> {res}")
        except Exception as e:
            conn.logger.bind(tag=TAG).warning(f"[电脑极速控制] 失败: {e}")
        speak_fn(conn, reply)
        return True

    matched = _match_rover_command(text)
    if not matched:
        return False

    mcp_client = getattr(conn, "mcp_client", None)
    if not mcp_client or not getattr(mcp_client, "tools", None):
        return False

    tool_name, args, emotion, reply = matched
    if not mcp_client.has_tool(tool_name):
        return False

    conn.logger.bind(tag=TAG).info(
        f"[极速直通] 语音='{text}' -> {tool_name}({args}) (跳过LLM双轮等待)"
    )
    await send_stt_message(conn, text)
    conn.client_abort = False
    conn.sentence_id = str(uuid.uuid4().hex)

    # 1. Fire live emotion to LCD right away
    try:
        await conn.websocket.send(
            json.dumps(
                {
                    "type": "llm",
                    "text": reply,
                    "emotion": emotion,
                    "session_id": conn.session_id,
                }
            )
        )
    except Exception:
        pass

    # 2. Fire MCP tool directly over WebSocket (~15ms latency!)
    try:
        res = await call_mcp_tool(conn, mcp_client, tool_name, args, timeout=6)
        conn.logger.bind(tag=TAG).info(f"[极速直通] 执行结果: {res}")
    except Exception as e:
        conn.logger.bind(tag=TAG).warning(f"[极速直通] 执行异常: {e}")

    # 3. Speak snappy acknowledgment immediately via TTS
    speak_fn(conn, reply)
    return True
