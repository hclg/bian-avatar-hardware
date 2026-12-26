"""Windows tray and global hotkey companion. Uses the existing Hub and Edge app mode."""

if __name__ == "__main__":
    import os
    if os.environ.get("BIAN_LEGACY_OPT_IN") != "1":
        raise SystemExit("Legacy entry disabled. Use server/bian_runtime.py and docs/OPERATIONS.md")

import ctypes as c
from ctypes import wintypes as w
import math
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import urllib.request

import pystray
from PIL import Image, ImageDraw

BASE = Path.home() / "Projects" / "xiaozhi-server"
URL = "http://127.0.0.1:8010/"
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))
USER = c.WinDLL("user32", use_last_error=True)
KERNEL = c.WinDLL("kernel32", use_last_error=True)
KERNEL.CreateMutexW.restype = w.HANDLE
KERNEL.CreateMutexW.argtypes = [w.LPVOID, w.BOOL, w.LPCWSTR]
USER.SetWindowPos.argtypes = [w.HWND, w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.UINT]
USER.ShowWindow.argtypes = [w.HWND, c.c_int]
USER.SetForegroundWindow.argtypes = [w.HWND]
USER.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, c.c_int]
USER.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, c.c_int]
TITLE = "彼岸 · Bian OS"
MINI = "彼岸 · 悬浮陪伴"
STOP = threading.Event()


def artwork():
    image = Image.new("RGBA", (256, 256))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((4, 4, 252, 252), radius=65, fill="#101c32")
    for n, color in enumerate(("#ae9fff", "#80c4ff", "#72f4df")):
        angle = n * math.pi / 3
        points = []
        for j in range(201):
            x, y = 44 * math.sin(j * math.pi / 100), 99 * math.cos(j * math.pi / 100)
            points.append((128 + x * math.cos(angle) - y * math.sin(angle),
                           128 + x * math.sin(angle) + y * math.cos(angle)))
        draw.line(points, fill=color, width=11)
    draw.ellipse((112,112,144,144), fill="#83ffef")
    return image


def healthy():
    try:
        with HTTP.open(URL+"health", timeout=1) as r:
            return r.status == 200
    except OSError:
        return False


def ensure_hub():
    if healthy():
        return True
    daemon = BASE / "bian_server_daemon.py"
    py = BASE / ".venv/Scripts/pythonw.exe"
    pid = BASE / "tmp/bian_daemon.pid"
    if not pid.exists() and daemon.exists() and py.exists():
        subprocess.Popen([str(py), str(daemon)], cwd=BASE, close_fds=True,
                         creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS)
    for _ in range(20):
        time.sleep(.45)
        if healthy():
            return True
    return False


def find_window(title):
    found = []

    @c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def visit(hwnd, _):
        name = c.create_unicode_buffer(256)
        kind = c.create_unicode_buffer(80)
        USER.GetWindowTextW(hwnd, name, len(name))
        USER.GetClassNameW(hwnd, kind, len(kind))
        if kind.value == "Chrome_WidgetWin_1" and name.value == title:
            found.append(hwnd)
            return False
        return True

    USER.EnumWindows(visit, 0)
    return found[0] if found else None


def show(mini=False):
    name = MINI if mini else TITLE
    hwnd = find_window(name)
    if not hwnd:
        url = URL + ("#mini" if mini else "")
        for browser in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                        r"C:\Program Files\Google\Chrome\Application\chrome.exe"):
            if Path(browser).exists():
                size = "405,570" if mini else "1280,840"
                subprocess.Popen([browser, "--app="+url, "--window-size="+size])
                break
        else:
            os.startfile(url)
            return
        for _ in range(30):
            time.sleep(.15)
            hwnd = find_window(name)
            if hwnd:
                break
    if hwnd:
        USER.ShowWindow(hwnd, 9)
        if mini:
            USER.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 3)
        USER.SetForegroundWindow(hwnd)


def hotkeys(icon):
    keys = {1: ord("B"), 2: ord("J")}
    for key, code in keys.items():
        if not USER.RegisterHotKey(None, key, 0x4003, code):
            icon.notify(f"Ctrl + Alt + {chr(code)} 已被占用，请使用托盘菜单。")
    msg = w.MSG()
    try:
        while not STOP.wait(.055):
            while USER.PeekMessageW(c.byref(msg), None, 0x312, 0x312, 1):
                show(msg.wParam == 2)
    finally:
        for key in keys:
            USER.UnregisterHotKey(None, key)


def main():
    mutex = KERNEL.CreateMutexW(None, False, "Local\\BianDesktopV4")
    already = c.get_last_error() == 183
    if not ensure_hub():
        offline = BASE.parent / "bian-app/desktop/dist/index.html"
        if offline.is_file():
            os.startfile(str(offline))
        else:
            USER.MessageBoxW(None, "本机 Hub 暂未就绪，请检查服务守护日志。", TITLE, 0x30)
        return
    if already or not mutex:
        show()
        return

    def quit_tray(icon):
        STOP.set()
        icon.stop()

    def ready(icon):
        icon.visible = True
        threading.Thread(target=hotkeys, args=(icon,), daemon=True).start()
        show()

    item = pystray.MenuItem
    menu = pystray.Menu(
        item("打开彼岸    Ctrl+Alt+B", lambda: show(), default=True),
        item("置顶小窗    Ctrl+Alt+J", lambda: show(True)),
        pystray.Menu.SEPARATOR,
        item("退出托盘（保留本机服务）", quit_tray))
    pystray.Icon("BianDesktop", artwork(), TITLE, menu).run(ready)


if __name__ == "__main__":
    main()
