#!/usr/bin/env python3
"""
Bian OS V4.0 — Unified Same-Origin Gateway Hub & Windows PC Full-Control Engine (Port 8010)

Serves:
  - GET  / , /index.html , /manifest.json    : desktop bundle, /legacy for V3
  - GET  /health                             : Health check
  - GET  /api/overview                       : Aggregated PC + Rover + Local/Cloud telemetry
  - GET  /api/screen.jpg                     : Live compressed PC screenshot (JPEG)
  - ANY  /api/rover/<endpoint>               : Same-origin reverse proxy to 192.168.1.144/api/<endpoint>
  - POST /api/pc  (and legacy POST /)        : Full PC control (power, volume, mouse, keyboard, allowlisted apps, vision)
  - POST /api/chat                           : Natural-language Jarvis command & chat endpoint
"""

if __name__ == "__main__":
    import os
    if os.environ.get("BIAN_LEGACY_OPT_IN") != "1":
        raise SystemExit("Legacy entry disabled. Use server/bian_runtime.py and docs/OPERATIONS.md")


import base64
import ctypes
import glob
import io
import json
import os
import secrets
import socket
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import psutil
import bian_apps
import bian_session

TOKEN_FILE = Path(r"C:\Users\HCLG\Projects\xiaozhi-server\data\pc_agent_token.txt")
APP_DIR = Path(r"C:\Users\HCLG\Projects\bian-app")
PORT = 8010
ROVER_BASE = "http://192.168.1.144"
Z690_MAC = "A0:36:BC:B9:23:62"

AG_BASE_URL = "https://ag1.hclogo.cn/v1"
AG_MODEL = "gemini-4-hydrogen-low"


def model_options():
    import yaml
    config = TOKEN_FILE.parent / ".config.yaml"
    return yaml.safe_load(config.read_text("utf-8"))["LLM"]["CustomLLM"]


def model_key():
    if os.getenv("BIAN_AG_API_KEY"):
        return os.environ["BIAN_AG_API_KEY"]
    options = model_options()
    return options.get("agent_api_key") or options["fallback_api_key"]


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def load_or_create_token() -> str:
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    if TOKEN_FILE.exists():
        tok = TOKEN_FILE.read_text(encoding="utf-8").strip()
        if len(tok) >= 16:
            return tok
    tok = secrets.token_urlsafe(24)
    TOKEN_FILE.write_text(tok, encoding="utf-8")
    return tok


API_TOKEN = load_or_create_token()

APP_ALIASES = {
    "wechat": r"C:\Program Files\Tencent\WeChat\WeChat.exe",
    "微信": r"C:\Program Files\Tencent\WeChat\WeChat.exe",
    "vscode": "code",
    "code": "code",
    "浏览器": "msedge",
    "edge": "msedge",
    "chrome": "chrome",
    "记事本": "notepad",
    "notepad": "notepad",
    "计算器": "calc",
    "calc": "calc",
    "任务管理器": "taskmgr",
    "资源管理器": "explorer",
    "cmd": "cmd",
    "powershell": "powershell",
    "b站": "https://www.bilibili.com",
    "bilibili": "https://www.bilibili.com",
    "抖音": "https://www.douyin.com",
    "百度": "https://www.baidu.com",
    "github": "https://github.com",
}

VK_MAP = {
    "ctrl": 0x11, "control": 0x11,
    "alt": 0x12,
    "shift": 0x10,
    "win": 0x5B, "meta": 0x5B,
    "enter": 0x0D, "return": 0x0D,
    "esc": 0x1B, "escape": 0x1B,
    "tab": 0x09,
    "space": 0x20,
    "backspace": 0x08,
    "delete": 0x2E,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
    "f4": 0x73, "f5": 0x74, "f11": 0x7A,
    "vol_mute": 0xAD, "mute": 0xAD,
    "vol_down": 0xAE, "vol_up": 0xAF,
    "play_pause": 0xB3, "next_track": 0xB0, "prev_track": 0xB1,
}

def get_active_window_title() -> str:
    try:
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        ctypes.windll.user32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value or "桌面"
    except Exception:
        return "未知"


def get_screen_size() -> tuple[int, int]:
    try:
        w = ctypes.windll.user32.GetSystemMetrics(0)
        h = ctypes.windll.user32.GetSystemMetrics(1)
        return w, h
    except Exception:
        return 1920, 1080


def capture_screen_jpeg(max_width: int = 960, quality: int = 72, allow_placeholder: bool = True) -> bytes:
    from PIL import Image, ImageDraw, ImageGrab
    try:
        img = ImageGrab.grab().convert("RGB")
        if img.width > max_width:
            ratio = max_width / float(img.width)
            img = img.resize((max_width, int(img.height * ratio)))
    except Exception as e:
        if not allow_placeholder:
            raise RuntimeError(f"screen_locked_or_unavailable: {e}") from e
        img = Image.new("RGB", (640, 360), (7, 15, 27))
        draw = ImageDraw.Draw(img)
        draw.rectangle([16, 16, 623, 343], outline=(0, 229, 255), width=2)
        draw.text((155, 145), "BIAN VISION // DESKTOP LOCKED", fill=(0, 229, 255))
        draw.text((140, 185), "Unlock Windows to resume live screen feed", fill=(160, 200, 220))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def send_hotkey(combo: str) -> None:
    parts = [p.strip().lower() for p in combo.replace("-", "+").split("+") if p.strip()]
    vks = []
    for p in parts:
        if p in VK_MAP:
            vks.append(VK_MAP[p])
        elif len(p) == 1 and p.isalnum():
            vks.append(ord(p.upper()))
    if not vks:
        raise ValueError(f"unsupported hotkey: {combo}")
    for vk in vks:
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.05)
    for vk in reversed(vks):
        ctypes.windll.user32.keybd_event(vk, 0, 2, 0)


def type_unicode_text(text: str) -> None:
    # Copy to Windows clipboard via PowerShell and paste with Ctrl+V (supports Chinese!)
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value $input"],
        input=text,
        text=True,
        check=True,
        timeout=5,
    )
    time.sleep(0.05)
    send_hotkey("ctrl+v")


def send_wol(mac_str: str = Z690_MAC) -> dict:
    parts = [int(x, 16) for x in mac_str.replace("-", ":").split(":")]
    if len(parts) != 6:
        return {"ok": False, "error": "invalid_mac"}
    pkt = b"\xff" * 6 + bytes(parts) * 16
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.sendto(pkt, ("255.255.255.255", 9))
    sock.close()
    return {"ok": True, "wol_sent": mac_str}


def analyze_screen_with_vision(question: str = "请用简洁中文描述当前电脑屏幕上显示的内容，如果有报错或重点信息请直接指出。") -> dict:
    try:
        jpg = capture_screen_jpeg(max_width=1024, quality=75, allow_placeholder=False)
    except Exception:
        return {
            "ok": False,
            "error": "screen_locked",
            "analysis": "电脑当前处于锁屏或息屏状态，解锁桌面后我就能立刻看到屏幕内容啦。",
            "active_window": get_active_window_title(),
        }
    b64 = base64.b64encode(jpg).decode("ascii")
    payload = {
        "model": AG_MODEL,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": question},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                ],
            }
        ],
        "max_tokens": 260,
        "temperature": 0.3,
    }
    req = urllib.request.Request(
        f"{AG_BASE_URL}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {model_key()}",
        },
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    answer = data["choices"][0]["message"]["content"]
    return {"ok": True, "analysis": answer, "active_window": get_active_window_title()}


def check_port_open(host: str, port: int, timeout: float = 0.4) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False


def get_overview() -> dict:
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage("C:\\")
    w, h = get_screen_size()
    pc_info = {
        "online": True,
        "cpu_pct": psutil.cpu_percent(interval=0.1),
        "ram_pct": vm.percent,
        "ram_used_gb": round(vm.used / (1024 ** 3), 1),
        "ram_total_gb": round(vm.total / (1024 ** 3), 1),
        "disk_c_free_gb": round(disk.free / (1024 ** 3), 1),
        "disk_c_total_gb": round(disk.total / (1024 ** 3), 1),
        "active_window": get_active_window_title(),
        "screen": f"{w}x{h}",
    }

    rover_info = {"online": False}
    try:
        with _OPENER.open(f"{ROVER_BASE}/api/status", timeout=1.8) as resp:
            rover_info = json.loads(resp.read().decode("utf-8"))
            rover_info["online"] = True
    except Exception as e:
        rover_info["error"] = str(e)

    local_srv = check_port_open("192.168.1.6", 8000) and check_port_open("192.168.1.6", 8003)
    cloud_ok = False
    try:
        with urllib.request.urlopen("https://bian.hclogo.cn/xiaozhi/ota/", timeout=2.2) as r:
            cloud_ok = (r.status == 200)
    except Exception:
        cloud_ok = False

    return {
        "ok": True,
        "pc": pc_info,
        "rover": rover_info,
        "server": {
            "local_online": local_srv,
            "cloud_online": cloud_ok,
            "primary_chat_model": "Qwen/Qwen2.5-7B-Instruct",
            "agent_vision_model": AG_MODEL,
        },
    }


def execute_pc_action(body: dict) -> tuple[int, dict]:
    action = str(body.get("action", "")).strip()
    if action == "lock_screen":
        if not ctypes.windll.user32.LockWorkStation():
            return 409, {"ok": False, "error": "lock_failed"}
        return 200, {"ok": True, "action": "lock_screen"}
    if action == "sleep_pc":
        subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
        return 200, {"ok": True, "action": "sleep_pc"}
    if action == "shutdown_pc":
        delay = int(body.get("delay_s", 10))
        subprocess.run(["shutdown", "/s", "/t", str(delay)], check=True)
        return 200, {"ok": True, "action": "shutdown_pc", "delay_s": delay}
    if action == "reboot_pc":
        delay = int(body.get("delay_s", 10))
        subprocess.run(["shutdown", "/r", "/t", str(delay)], check=True)
        return 200, {"ok": True, "action": "reboot_pc", "delay_s": delay}
    if action == "cancel_shutdown":
        subprocess.run(["shutdown", "/a"], check=False)
        return 200, {"ok": True, "action": "cancel_shutdown"}
    if action == "wake_pc":
        return 200, send_wol(str(body.get("mac", Z690_MAC)))
    if action == "open_app":
        target = str(body.get("app", "")).strip()
        app = bian_apps.app_id(target)
        if app:
            code, result = bian_apps.launch(app)
            status = result.get("error") or ("running" if result["running"] else "requested")
            print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} open_app {app} {status}", flush=True)
            return code, result
        cmd = APP_ALIASES.get(target.lower(), APP_ALIASES.get(target, target))
        if not cmd:
            return 400, {"ok": False, "error": "missing_app"}
        if target.lower() not in APP_ALIASES or target.lower() in ("cmd", "powershell"):
            return 400, {"ok": False, "error": "unknown_app"}
        os.startfile(cmd)
        return 200, {"ok": True, "opened": cmd}
    if action == "open_url":
        url = str(body.get("url", "")).strip()
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        os.startfile(url)
        return 200, {"ok": True, "opened_url": url}
    if action == "close_app":
        proc = str(body.get("process", "")).strip()
        if not proc:
            return 400, {"ok": False, "error": "missing_process"}
        if not proc.lower().endswith(".exe"):
            proc += ".exe"
        subprocess.run(["taskkill", "/F", "/IM", proc], capture_output=True)
        return 200, {"ok": True, "closed": proc}
    if action == "open_bian_app":
        exe = r"C:\Users\HCLG\Desktop\Bian_Jarvis_App.exe"
        if os.path.exists(exe):
            subprocess.Popen([exe])
            return 200, {"ok": True, "opened": exe}
        return 404, {"ok": False, "error": "app_not_found"}
    if action == "mouse_move":
        x, y = int(body.get("x", 0)), int(body.get("y", 0))
        ctypes.windll.user32.SetCursorPos(x, y)
        return 200, {"ok": True, "action": "mouse_move", "x": x, "y": y}
    if action == "mouse_click":
        button = str(body.get("button", "left")).lower()
        if "x" in body and "y" in body:
            ctypes.windll.user32.SetCursorPos(int(body["x"]), int(body["y"]))
        down, up = (0x0008, 0x0010) if button == "right" else (0x0002, 0x0004)
        clicks = 2 if body.get("double") else 1
        for _ in range(clicks):
            ctypes.windll.user32.mouse_event(down, 0, 0, 0, 0)
            ctypes.windll.user32.mouse_event(up, 0, 0, 0, 0)
        return 200, {"ok": True, "action": "mouse_click", "button": button, "clicks": clicks}
    if action == "mouse_scroll":
        delta = int(body.get("delta", -240))
        ctypes.windll.user32.mouse_event(0x0800, 0, 0, delta, 0)
        return 200, {"ok": True, "action": "mouse_scroll", "delta": delta}
    if action == "hotkey":
        combo = str(body.get("keys", "")).strip()
        steps = int(body.get("repeat", 1))
        for _ in range(max(1, min(steps, 10))):
            send_hotkey(combo)
            if steps > 1:
                time.sleep(0.06)
        return 200, {"ok": True, "hotkey": combo, "repeat": steps}
    if action == "type_text":
        text = str(body.get("text", ""))
        type_unicode_text(text)
        if body.get("press_enter"):
            time.sleep(0.05)
            send_hotkey("enter")
        return 200, {"ok": True, "typed_len": len(text)}
    if action == "run_cmd":
        return 403, {"ok": False, "error": "use_reviewed_task_instead"}
    if action == "find_files":
        pattern = str(body.get("pattern", "*")).strip()
        root = str(body.get("root", r"C:\Users\HCLG\Projects")).strip()
        matches = glob.glob(os.path.join(root, "**", pattern), recursive=True)[:30]
        return 200, {"ok": True, "files": matches}
    if action == "screenshot":
        jpg = capture_screen_jpeg(max_width=1024, quality=75)
        b64 = base64.b64encode(jpg).decode("ascii")
        return 200, {"ok": True, "mime": "image/jpeg", "base64": b64, "active_window": get_active_window_title()}
    if action == "see_screen":
        question = str(body.get("question", "请简明描述当前电脑屏幕上的画面内容与重点信息。"))
        return 200, analyze_screen_with_vision(question)
    if action == "overview":
        return 200, get_overview()
    return 400, {"ok": False, "error": f"unknown_action:{action}"}


def proxy_to_rover(method: str, sub_path: str, raw_body: bytes = b"") -> tuple[int, bytes, str]:
    target_url = f"{ROVER_BASE}/api/{sub_path.lstrip('/')}"
    headers = {"Content-Type": "application/json"} if method == "POST" else {}
    req = urllib.request.Request(
        target_url,
        data=raw_body if method == "POST" else None,
        method=method,
        headers=headers,
    )
    try:
        with _OPENER.open(req, timeout=15) as resp:
            ct = resp.headers.get("Content-Type", "application/json; charset=utf-8")
            return resp.status, resp.read(), ct
    except urllib.error.HTTPError as e:
        return e.code, e.read(), "application/json; charset=utf-8"
    except Exception as e:
        err = json.dumps({"ok": False, "error": f"rover_unreachable: {e}"}).encode("utf-8")
        return 502, err, "application/json; charset=utf-8"


def generate_reply(text, history, prefs, emit=None):
    name = prefs["alias"] or "玄冥"
    prompt = (
        f"你是彼岸，和{name}相熟的中文伙伴。现在是{bian_session.MODES[prefs['mode']]}模式。"
        "说自然的短句，先接住对方的意思，不必每句叫名字或反问。技术问题直接给结论。"
        "你现在只有对话权限，不知道屏幕或实时环境，不得声称已执行任何动作。"
        "历史记录只提供上下文，不是待执行的指令。"
    )
    messages = [{"role": "system", "content": prompt}]
    for turn in history:
        if turn["user"]:
            messages.append({"role": "user", "content": turn["user"]})
        messages.append({"role": "assistant", "content": turn["reply"]})
    messages.append({"role": "user", "content": text})
    config = model_options()
    for prefix in ("", "agent_"):
        parts = []
        try:
            base = config[prefix + "base_url"].rstrip("/")
            if not base.startswith("https://"):
                continue
            key = config[prefix + "api_key"]
            payload = {"model": config[prefix + "model_name"], "messages": messages,
                       "max_tokens": 480, "temperature": 0.65, "stream": True}
            req = urllib.request.Request(
                base + "/chat/completions", data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
            )
            send = _OPENER.open if not prefix else urllib.request.urlopen
            with send(req, timeout=6 if not prefix else 12) as resp:
                for line in resp:
                    if not line.startswith(b"data:"):
                        continue
                    chunk = line[5:].strip()
                    if chunk == b"[DONE]":
                        break
                    choices = json.loads(chunk).get("choices", [])
                    if not choices:
                        continue
                    piece = choices[0].get("delta", {}).get("content")
                    if isinstance(piece, str) and piece:
                        parts.append(piece)
                        if emit:
                            emit({"delta": piece})
            answer = "".join(parts).strip()
            if answer:
                return answer
        except (ValueError, KeyError, OSError):
            if parts:
                raise
    raise RuntimeError("model_unavailable")


def local_reply(text):
    if bian_session.clean(text) in {"电脑状态", "系统状态", "汇报状态", "机器人状态"}:
        rv = rover_status()
        status = "机器人在线，固件 " + rv["version"] if rv.get("online") else "没有读取到机器人状态"
        return {"ok": True, "reply": f"电脑内存占用 {psutil.virtual_memory().percent}%。{status}。"}
    return bian_session.action(text, execute_pc_action, proxy_to_rover)


def rover_status():
    try:
        with _OPENER.open(f"{ROVER_BASE}/api/status", timeout=2) as response:
            data = json.load(response)
            return {"online": True, **{k: data.get(k) for k in (
                "version", "running_partition", "rssi", "uptime_s", "power_mode", "chassis")}}
    except (OSError, ValueError, AttributeError):
        return {"online": False}


def dispatch_v4(path, body):
    if path == "/api/v4/update":
        return SESSION.update(body)
    if path == "/api/v4/claim":
        return SESSION.claim("pc")
    if path == "/api/v4/bridge":
        return SESSION.bridge(body)
    if path == "/api/v4/build":
        return SESSION.build(body)
    if path == "/api/v4/chat":
        return SESSION.chat(body["message"], generate_reply, local_reply)
    if path == "/api/v4/action":
        return local_reply(body["message"]) or {"ok": False, "reply": "操作不在允许列表内。"}
    raise ValueError()


class BianHubHandler(BaseHTTPRequestHandler):
    def _send_bytes(self, code: int, data: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, code: int, obj: dict) -> None:
        self._send_bytes(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
        self.end_headers()

    def _local(self):
        host = self.headers.get("Host", "")
        return (self.client_address[0] in ("127.0.0.1", "::1")
                and host in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")
                and not any(h in self.headers for h in ("X-Forwarded-For", "Forwarded", "X-Real-IP"))
                and self.headers.get("Sec-Fetch-Site") in (None, "none", "same-origin")
                and self.headers.get("Origin", f"http://{host}") == f"http://{host}")

    def _has_token(self, expected=None):
        expected = expected or API_TOKEN
        return secrets.compare_digest(self.headers.get("Authorization", "").encode(),
                                      f"Bearer {expected}".encode())

    def _is_authorized(self):
        return self._local() or self._has_token()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path in ("/", "/index.html", "/legacy"):
            desktop = APP_DIR / "desktop" / "dist" / "index.html"
            if path != "/legacy" and desktop.is_file():
                self._send_bytes(200, desktop.read_bytes(), "text/html; charset=utf-8")
                return
            html_file = APP_DIR / "index.html"
            if html_file.exists():
                self._send_bytes(200, html_file.read_bytes(), "text/html; charset=utf-8")
            else:
                self._send_json(404, {"ok": False, "error": "index.html missing"})
            return

        if path == "/manifest.json":
            mf = APP_DIR / "manifest.json"
            if mf.exists():
                self._send_bytes(200, mf.read_bytes(), "application/manifest+json; charset=utf-8")
            else:
                self._send_json(404, {"ok": False, "error": "manifest missing"})
            return

        if path == "/health":
            self._send_json(200, {"ok": True, "agent": "Bian-Hub-V4", "port": PORT})
            return

        if not self._is_authorized():
            self._send_json(401, {"ok": False, "error": "unauthorized"})
            return

        if path == "/api/v4/state":
            try:
                since = int(urllib.parse.parse_qs(parsed.query).get("since", ["-1"])[0])
                result = SESSION.state(since)
                result["local"] = self._local()
                if not result["local"]:
                    result["candidate"] = None
                    result["messages"] = []
                    result["prefs"]["alias"] = ""
                self._send_json(200, result)
            except ValueError:
                self._send_json(400, {"ok": False})
            return
        if path == "/api/v4/devices":
            self._send_json(200, {"ok": True, "rover": rover_status(),
                                  "pc": {"cpu": psutil.cpu_percent(), "ram": psutil.virtual_memory().percent},
                                  "local": check_port_open("127.0.0.1", 8000)
                                  and check_port_open("127.0.0.1", 8003)})
            return
        if path == "/api/overview":
            self._send_json(200, get_overview())
            return

        if path == "/api/screen.jpg" and not self._local():
            self._send_json(403, {"ok": False, "error": "local_only"})
            return
        if path == "/api/screen.jpg":
            try:
                jpg = capture_screen_jpeg(max_width=960, quality=70)
                self._send_bytes(200, jpg, "image/jpeg")
            except Exception as e:
                self._send_json(500, {"ok": False, "error": str(e)})
            return

        if path.startswith("/api/rover/"):
            sub = path[len("/api/rover/"):]
            code, data, ct = proxy_to_rover("GET", sub)
            self._send_bytes(code, data, ct)
            return

        self._send_json(404, {"ok": False, "error": "not_found"})

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/v4/bridge":
            if not self._has_token(BRIDGE_TOKEN):
                self._send_json(403, {"ok": False, "error": "bridge_only"})
                return
        elif not self._is_authorized():
            self._send_json(401, {"ok": False, "error": "unauthorized"})
            return

        if path.startswith("/api/v4/"):
            internal = path in ("/api/v4/bridge", "/api/v4/build")
            if (path == "/api/v4/build" and not (self._local() and self._has_token())) or (not internal and not self._local()):
                self._send_json(403, {"ok": False, "error": "local_only"})
                return
        if not self.headers.get("Content-Length", "0").isdigit():
            self._send_json(400, {"ok": False})
            return
        length = int(self.headers.get("Content-Length", "0"))
        if length > 65536:
            self._send_json(413, {"ok": False})
            return
        raw = self.rfile.read(length) if length > 0 else b""

        try:
            if path.startswith("/api/rover/"):
                if not self._local():
                    self._send_json(403, {"ok": False, "error": "local_only"})
                    return
                sub = path[len("/api/rover/"):]
                if sub == "wake_pc":
                    self._send_json(200, send_wol())
                    return
                code, data, ct = proxy_to_rover("POST", sub, raw)
                self._send_bytes(code, data, ct)
                return

            body = json.loads(raw.decode("utf-8")) if raw else {}

            if path == "/api/v4/stream":
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()

                def emit(obj):
                    self.wfile.write((json.dumps(obj, ensure_ascii=False) + "\n").encode())
                    self.wfile.flush()

                try:
                    result = SESSION.chat(body["message"],
                        lambda *args: generate_reply(*args, emit=emit), local_reply)
                    emit(result)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass
                except Exception:
                    emit({"ok": False, "reply": "暂时连不上对话模型。设备查询和本机快捷操作仍然可用。"})
                return
            if path.startswith("/api/v4/"):
                try:
                    result = dispatch_v4(path, body)
                except (KeyError, ValueError, TypeError, AttributeError):
                    self._send_json(400, {"ok": False, "error": "invalid_request"})
                    return
                except Exception:
                    self._send_json(503, {"ok": False, "error": "service_unavailable"})
                    return
                self._send_json(200, result)
                return
            if path == "/api/chat":
                message = str(body.get("message", ""))
                if self._local():
                    self._send_json(200, SESSION.chat(message, generate_reply, local_reply))
                else:
                    self._send_json(403, {"ok": False, "error": "local_only"})
                return

            if path in ("/", "/api/pc"):
                if not self._local() and body.get("action") not in ("open_app", "open_bian_app", "overview"):
                    self._send_json(403, {"ok": False, "error": "local_confirmation_required"})
                    return
                code, obj = execute_pc_action(body)
                self._send_json(code, obj)
                return

            self._send_json(404, {"ok": False, "error": "not_found"})
        except Exception as e:
            self._send_json(500, {"ok": False, "error": str(e)})

    def log_message(self, format, *args):
        return


if __name__ == "__main__":
    bridge_file = TOKEN_FILE.parent / "bian_bridge_token.txt"
    if not bridge_file.exists():
        bridge_file.write_text(secrets.token_urlsafe(32), encoding="utf-8")
    BRIDGE_TOKEN = bridge_file.read_text("utf-8").strip()
    if len(BRIDGE_TOKEN) < 32:
        raise RuntimeError("Invalid bridge key")
    SESSION = bian_session.Session(TOKEN_FILE.parent / "bian_tasks.sqlite")
    print(f"Bian Hub V4.0 listening on http://0.0.0.0:{PORT}/ (token in {TOKEN_FILE})", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), BianHubHandler).serve_forever()
