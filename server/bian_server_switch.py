#!/usr/bin/env python3
"""
Bian Rover V1.5 — Windows Server & Auto-Start Control Switch
Supports both interactive menu (double-click 彼岸服务器开关.bat) and CLI flags:
  --status | --start | --stop | --autostart-on | --autostart-off | --sleep | --wake
"""

if __name__ == "__main__":
    import os
    if os.environ.get("BIAN_LEGACY_OPT_IN") != "1":
        raise SystemExit("Legacy entry disabled. Use server/bian_runtime.py and docs/OPERATIONS.md")


import argparse
import http.client
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
import winreg
from pathlib import Path

BASE_DIR = Path(r"C:\Users\HCLG\Projects\xiaozhi-server")
TMP_DIR = BASE_DIR / "tmp"
TMP_DIR.mkdir(parents=True, exist_ok=True)
PID_FILE = TMP_DIR / "bian_daemon.pid"
STOP_FILE = TMP_DIR / "bian_daemon.stop"
DAEMON_SCRIPT = BASE_DIR / "bian_server_daemon.py"
VENV_PYTHONW = BASE_DIR / ".venv" / "Scripts" / "pythonw.exe"
VENV_PYTHON = BASE_DIR / ".venv" / "Scripts" / "python.exe"
RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_REG_NAME = "BianRoverServer"
ROBOT_IP = "192.168.1.144"
CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.168.1.1", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "192.168.1.6"


def is_port_open(port: int) -> bool:
    try:
        with socket.create_connection((get_lan_ip(), port), timeout=0.6):
            return True
    except Exception:
        return False


def is_autostart_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, RUN_REG_NAME)
            return bool(val)
    except FileNotFoundError:
        return False
    except Exception:
        return False


def set_autostart(enable: bool) -> None:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
        if enable:
            pyw = str(VENV_PYTHONW if VENV_PYTHONW.exists() else VENV_PYTHON)
            cmd = f'"{pyw}" "{DAEMON_SCRIPT}"'
            winreg.SetValueEx(key, RUN_REG_NAME, 0, winreg.REG_SZ, cmd)
            print("[OK] 已开启 Windows 开机自动启动（后台静默运行，免弹窗）")
        else:
            try:
                winreg.DeleteValue(key, RUN_REG_NAME)
            except FileNotFoundError:
                pass
            print("[OK] 已关闭 Windows 开机自动启动")


def hub_ready() -> bool:
    try:
        with _OPENER.open("http://127.0.0.1:8010/health", timeout=1.5) as response:
            data = json.load(response)
            return data.get("ok") is True and data.get("agent") == "Bian-Hub-V4"
    except (OSError, ValueError, AttributeError, http.client.HTTPException):
        return False


def voice_services() -> tuple[bool, bool]:
    # The forwarder accepts TCP before WSL is ready. Check the two read-only
    # handlers through the same LAN address the robot uses.
    host = get_lan_ip()

    def read(path: str) -> str:
        try:
            with _OPENER.open(f"http://{host}:{path}", timeout=1.5) as response:
                return response.read(4096).decode("utf-8").strip()
        except (OSError, ValueError, http.client.HTTPException):
            return ""

    socket_ok = read("8000/xiaozhi/v1/") == "Server is running"
    ota_ok = f"ws://{host}:8000/xiaozhi/v1/" in read("8003/xiaozhi/ota/")
    return socket_ok, ota_ok


def start_server() -> None:
    if hub_ready() and all(voice_services()):
        print("[OK] 彼岸服务器已经在运行中 (8000 / 8003 / 8010)")
        return
    if PID_FILE.exists():
        import psutil
        try:
            current = psutil.Process(int(PID_FILE.read_text("utf-8")))
            if any(Path(a).name == "bian_server_daemon.py" for a in current.cmdline()):
                print("[WARN] 现有守护进程尚未就绪，请检查日志")
                return
        except (ValueError, psutil.NoSuchProcess):
            pass
    STOP_FILE.unlink(missing_ok=True)
    pyw = str(VENV_PYTHONW if VENV_PYTHONW.exists() else VENV_PYTHON)
    subprocess.Popen(
        [pyw, str(DAEMON_SCRIPT)],
        cwd=str(BASE_DIR),
        creationflags=CREATE_NO_WINDOW | DETACHED_PROCESS,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        close_fds=True,
    )
    print("正在后台启动彼岸服务器 (WSL xiaozhi-server + Windows 端口转发)...", flush=True)
    for _ in range(15):
        if hub_ready() and all(voice_services()):
            print("[OK] 彼岸服务器启动成功！(端口 8000 / 8003 / Hub V4 就绪)")
            return
        time.sleep(1.0)
    print("[WARN] 启动超时，请检查 tmp\\bian_daemon.log")


def stop_server() -> None:
    if not PID_FILE.exists():
        print("[WARN] 未找到受管实例，请检查服务状态")
        return
    STOP_FILE.write_text("stop", encoding="utf-8")
    for _ in range(30):
        if not PID_FILE.exists() and not any(is_port_open(p) for p in (8000,8003,8010)):
            print("[OK] 彼岸服务器已停止")
            return
        time.sleep(1)
    print("[WARN] 停止尚未完成，请检查日志，不会终止其他 Python 服务")


def query_robot() -> dict | None:
    try:
        with _OPENER.open(f"http://{ROBOT_IP}/api/status", timeout=2.5) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


def set_robot_power(mode: str) -> None:
    try:
        req = urllib.request.Request(
            f"http://{ROBOT_IP}/api/power",
            data=json.dumps({"mode": mode}).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with _OPENER.open(req, timeout=4) as resp:
            print(f"[OK] 机器人电源指令 ({mode}): {resp.read().decode('utf-8')}")
    except Exception as e:
        print(f"[ERR] 无法连接机器人 {ROBOT_IP}: {e}")


def print_status() -> None:
    ws_ok, ota_ok = voice_services()
    hub_ok = hub_ready()
    auto_ok = is_autostart_enabled()
    rob = query_robot()

    print("\n==============================================")
    print("       彼岸本机服务与设备状态")
    print("==============================================")
    print("  语音服务 (8000)        " + ("[就绪]" if ws_ok else "[未就绪]"))
    print("  OTA 本地路由 (8003)    " + ("[就绪]" if ota_ok else "[未就绪或地址不匹配]"))
    print("  桌面 Hub V4 (8010)     " + ("[就绪]" if hub_ok else "[未就绪]"))
    print(f"  Windows 开机自动启动   : {'[已开启]' if auto_ok else '[已关闭]'}")
    if rob:
        pm = "休眠省电中" if rob.get("power_mode") == "sleep" else "正常运行中"
        print(
            f"  彼岸机器人 ({ROBOT_IP}) : [在线] v{rob.get('version')} | {pm} | 槽位 {rob.get('running_partition')}"
        )
    else:
        print(f"  彼岸机器人 ({ROBOT_IP}) : [离线 / 未开机]")
    print("==============================================")


def interactive_menu() -> None:
    while True:
        print_status()
        print("  [1] 启动彼岸服务器（后台无窗常驻）")
        print("  [2] 停止彼岸服务器")
        print("  [3] 切换「开机自动启动」开关（开 <-> 关）")
        print("  [4] 远程让彼岸「休眠省电」")
        print("  [5] 远程「唤醒」彼岸")
        print("  [6] 浏览器打开彼岸控制台 (http://192.168.1.144/)")
        print("  [0] 退出面板（不影响后台运行的服务）")
        choice = input("\n请输入数字并回车: ").strip()
        if choice == "1":
            start_server()
        elif choice == "2":
            stop_server()
        elif choice == "3":
            set_autostart(not is_autostart_enabled())
        elif choice == "4":
            set_robot_power("sleep")
        elif choice == "5":
            set_robot_power("wake")
        elif choice == "6":
            webbrowser.open(f"http://{ROBOT_IP}/")
        elif choice == "0":
            break
        time.sleep(0.8)


def main() -> None:
    parser = argparse.ArgumentParser(description="Bian Rover Server & Auto-Start Switch")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--start", action="store_true")
    parser.add_argument("--stop", action="store_true")
    parser.add_argument("--autostart-on", action="store_true")
    parser.add_argument("--autostart-off", action="store_true")
    parser.add_argument("--sleep", action="store_true")
    parser.add_argument("--wake", action="store_true")
    args = parser.parse_args()

    acted = False
    if args.autostart_on:
        set_autostart(True)
        acted = True
    if args.autostart_off:
        set_autostart(False)
        acted = True
    if args.stop:
        stop_server()
        acted = True
    if args.start:
        start_server()
        acted = True
    if args.sleep:
        set_robot_power("sleep")
        acted = True
    if args.wake:
        set_robot_power("wake")
        acted = True
    if args.status:
        print_status()
        acted = True

    if not acted:
        interactive_menu()


if __name__ == "__main__":
    main()
