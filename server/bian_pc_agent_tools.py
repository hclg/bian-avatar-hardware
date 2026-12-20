"""
Bian OS V3.0 — Native LLM Tools for PC Full Control, Screen Vision & Self-Awareness.
Works seamlessly from both local WSL xiaozhi-server (192.168.1.6:8010) and
cloud gcp-tokyo xiaozhi-server (via SSH reverse tunnel 127.0.0.1:18010).
"""

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from plugins_func.register import register_function, ToolType, ActionResponse, Action

_HUB_CANDIDATES = [
    os.environ.get("BIAN_HUB_URL", "").strip(),
    "http://192.168.1.6:8010",
    "http://127.0.0.1:18010",
    "http://127.0.0.1:8010",
]
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _get_token() -> str:
    env_tok = os.environ.get("BIAN_PC_TOKEN", "").strip()
    if env_tok:
        return env_tok
    for p in (
        Path("/mnt/c/Users/HCLG/Projects/xiaozhi-server/data/pc_agent_token.txt"),
        Path("data/pc_agent_token.txt"),
        Path("/opt/bian-xiaozhi-server/data/pc_agent_token.txt"),
    ):
        if p.exists():
            return p.read_text(encoding="utf-8").strip()
    raise RuntimeError("Bian Hub 尚未配对")


def _call_hub(path: str, payload: dict | None = None, timeout: int = 25) -> dict:
    tok = _get_token()
    last_err = "hub_unreachable"
    for base in _HUB_CANDIDATES:
        if not base:
            continue
        url = f"{base.rstrip('/')}{path}"
        data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {"Authorization": f"Bearer {tok}"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, method="GET" if data is None else "POST", headers=headers)
        try:
            with _OPENER.open(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            # A Hub rejection is a response. Retrying a second endpoint can
            # duplicate actions and mask an unsupported app as a network error.
            with error:
                if payload and payload.get("action") == "open_app":
                    try:
                        reason = json.load(error).get("error")
                    except (ValueError, OSError, AttributeError):
                        reason = None
                    if reason in {"unknown_app", "app_not_found", "launch_failed", "unauthorized"}:
                        return {"ok": False, "error": reason}
                if payload is not None or 400 <= error.code < 500:
                    return {"ok": False, "error": f"hub_http_{error.code}"}
                last_err = f"HTTP {error.code}"
        except Exception as e:
            last_err = str(e)
            continue
    return {"ok": False, "error": f"无法连接电脑中枢: {last_err}"}


# 1. See PC Screen (Multimodal Vision)
pc_see_screen_desc = {
    "type": "function",
    "function": {
        "name": "pc_see_screen",
        "description": "截取并查看用户当前电脑屏幕的画面，分析上面显示的内容、窗口、代码或报错信息。当用户问'看看我屏幕'、'我现在在看什么'、'这个报错什么意思'时调用。",
        "parameters": {
            "type": "object",
            "properties": {
                "question": {
                    "type": "string",
                    "description": "用户想了解屏幕上什么内容，例如'屏幕上有什么报错'或'概括当前画面'",
                }
            },
            "required": [],
        },
    },
}


@register_function("pc_see_screen", pc_see_screen_desc, ToolType.WAIT)
def pc_see_screen(question="请简洁描述当前电脑屏幕上显示的内容与重点信息。"):
    res = _call_hub("/api/pc", {"action": "see_screen", "question": question}, timeout=30)
    if res.get("ok"):
        txt = f"当前前台窗口：{res.get('active_window')}。屏幕视觉分析：{res.get('analysis')}"
        return ActionResponse(Action.REQLLM, txt, None)
    return ActionResponse(Action.REQLLM, f"查看电脑屏幕失败：{res.get('error')}", None)


# 2. Control Mouse & Keyboard
pc_control_mouse_keyboard_desc = {
    "type": "function",
    "function": {
        "name": "pc_control_mouse_keyboard",
        "description": "控制用户电脑的鼠标和键盘。支持移动鼠标、左键/右键/双击、滚轮滚动、输入中文或英文文字、以及按快捷键(如 ctrl+c, ctrl+v, alt+tab, win+d, enter, esc)。",
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "description": "操作类型：mouse_move, mouse_click, mouse_scroll, type_text, hotkey",
                },
                "x": {"type": "integer", "description": "鼠标 X 坐标（可选）"},
                "y": {"type": "integer", "description": "鼠标 Y 坐标（可选）"},
                "button": {"type": "string", "description": "left 或 right（mouse_click 时使用）"},
                "double": {"type": "boolean", "description": "是否双击"},
                "delta": {"type": "integer", "description": "滚轮滚动量，正数向上、负数向下，如 240 或 -240"},
                "text": {"type": "string", "description": "要输入的文字（type_text 时使用）"},
                "press_enter": {"type": "boolean", "description": "输入文字后是否按回车"},
                "keys": {"type": "string", "description": "快捷键组合，如 alt+tab, win+d, ctrl+s, enter"},
            },
            "required": ["action"],
        },
    },
}


@register_function("pc_control_mouse_keyboard", pc_control_mouse_keyboard_desc, ToolType.WAIT)
def pc_control_mouse_keyboard(
    action, x=None, y=None, button="left", double=False, delta=-240, text="", press_enter=False, keys=""
):
    payload = {"action": action, "button": button, "double": double, "delta": delta, "text": text, "press_enter": press_enter, "keys": keys}
    if x is not None and y is not None:
        payload["x"] = int(x)
        payload["y"] = int(y)
    res = _call_hub("/api/pc", payload, timeout=10)
    return ActionResponse(Action.REQLLM, json.dumps(res, ensure_ascii=False), None)


# 3. Manage Apps & URLs
pc_manage_app_desc = {
    "type": "function",
    "function": {
        "name": "pc_manage_app",
        "description": "在用户的电脑上打开软件、打开网页，或者关闭指定软件进程。例如打开微信、VS Code、浏览器、B站、记事本、贾维斯控制台，或关闭某个程序。",
        "parameters": {
            "type": "object",
            "properties": {
                "mode": {
                    "type": "string",
                    "description": "open_app(打开软件/常用网站), open_url(打开网址), close_app(关闭进程), open_bian_app(打开贾维斯桌面端)",
                },
                "target": {
                    "type": "string",
                    "description": "软件名(如 QQ音乐/WeGame/微信/vscode/edge/notepad/b站)、网址或进程名(如 notepad.exe)",
                },
            },
            "required": ["mode"],
        },
    },
}


@register_function("pc_manage_app", pc_manage_app_desc, ToolType.WAIT)
def pc_manage_app(mode, target=""):
    if mode == "open_app":
        payload = {"action": "open_app", "app": target}
    elif mode == "open_url":
        payload = {"action": "open_url", "url": target}
    elif mode == "close_app":
        payload = {"action": "close_app", "process": target}
    else:
        payload = {"action": "open_bian_app"}
    res = _call_hub("/api/pc", payload, timeout=10)
    return ActionResponse(Action.REQLLM, json.dumps(res, ensure_ascii=False), None)


# 4. Run Shell / Find Files
pc_run_shell_desc = {
    "type": "function",
    "function": {
        "name": "pc_run_shell",
        "description": "在用户电脑上执行 PowerShell 命令或搜索本地文件，用于查看系统信息、查找文件、管理任务等。",
        "parameters": {
            "type": "object",
            "properties": {
                "mode": {"type": "string", "description": "run_cmd(执行PowerShell) 或 find_files(搜索文件)"},
                "command": {"type": "string", "description": "PowerShell 命令或文件名通配符(如 *.pdf)"},
                "root": {"type": "string", "description": "搜索根目录（可选，默认 C:\\Users\\HCLG\\Projects）"},
            },
            "required": ["mode", "command"],
        },
    },
}


@register_function("pc_run_shell", pc_run_shell_desc, ToolType.WAIT)
def pc_run_shell(mode, command, root=r"C:\Users\HCLG\Projects"):
    if mode == "find_files":
        payload = {"action": "find_files", "pattern": command, "root": root}
    else:
        payload = {"action": "run_cmd", "command": command}
    res = _call_hub("/api/pc", payload, timeout=22)
    return ActionResponse(Action.REQLLM, json.dumps(res, ensure_ascii=False), None)


# 5. PC Power & Volume Control
pc_power_control_desc = {
    "type": "function",
    "function": {
        "name": "pc_power_control",
        "description": "控制用户电脑的电源状态与音量/媒体播放：锁屏、睡眠、关机、重启、取消关机、调大/调小音量、静音、播放/暂停。",
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "description": "lock_screen, sleep_pc, shutdown_pc, reboot_pc, cancel_shutdown, vol_up, vol_down, vol_mute, play_pause",
                }
            },
            "required": ["action"],
        },
    },
}


@register_function("pc_power_control", pc_power_control_desc, ToolType.WAIT)
def pc_power_control(action):
    if action in ("vol_up", "vol_down", "vol_mute", "play_pause"):
        rep = 5 if action in ("vol_up", "vol_down") else 1
        res = _call_hub("/api/pc", {"action": "hotkey", "keys": action, "repeat": rep}, timeout=8)
    else:
        res = _call_hub("/api/pc", {"action": action, "delay_s": 10}, timeout=8)
    return ActionResponse(Action.REQLLM, json.dumps(res, ensure_ascii=False), None)


# 6. Full Self-Awareness (PC + Rover + Local/Cloud Server Telemetry)
bian_self_awareness_desc = {
    "type": "function",
    "function": {
        "name": "bian_self_awareness",
        "description": "查询彼岸自己以及用户电脑的全部实时状态：电脑 CPU/内存/C盘剩余空间/当前窗口、小车固件版本/OTA槽位/Wi-Fi信号/PCA9685驱动状态、本地与东京云端服务器连通状态。",
        "parameters": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
}


@register_function("bian_self_awareness", bian_self_awareness_desc, ToolType.WAIT)
def bian_self_awareness():
    res = _call_hub("/api/overview", None, timeout=8)
    return ActionResponse(Action.REQLLM, json.dumps(res, ensure_ascii=False), None)
