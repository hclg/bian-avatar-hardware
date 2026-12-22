#!/usr/bin/env python3
"""Launcher compiled into Bian_Jarvis_App.exe — auto-starts Bian Hub (:8010) and opens same-origin Jarvis HUD."""

if __name__ == "__main__":
    import os
    if os.environ.get("BIAN_LEGACY_OPT_IN") != "1":
        raise SystemExit("Legacy entry disabled. Use server/bian_runtime.py and docs/OPERATIONS.md")

import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HUB_URL = "http://127.0.0.1:8010/"
DAEMON_SCRIPT = Path(r"C:\Users\HCLG\Projects\xiaozhi-server\bian_server_daemon.py")
VENV_PYW = Path(r"C:\Users\HCLG\Projects\xiaozhi-server\.venv\Scripts\pythonw.exe")
VENV_PY = Path(r"C:\Users\HCLG\Projects\xiaozhi-server\.venv\Scripts\python.exe")
CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def hub_alive() -> bool:
    try:
        with _OPENER.open(f"{HUB_URL}health", timeout=1.2) as r:
            return r.status == 200
    except Exception:
        return False


if not hub_alive() and DAEMON_SCRIPT.exists():
    py = str(VENV_PYW if VENV_PYW.exists() else VENV_PY)
    subprocess.Popen(
        [py, str(DAEMON_SCRIPT)],
        cwd=str(DAEMON_SCRIPT.parent),
        creationflags=CREATE_NO_WINDOW | DETACHED_PROCESS,
        close_fds=True,
    )
    for _ in range(12):
        if hub_alive():
            break
        time.sleep(0.5)

for browser in (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
):
    if os.path.exists(browser):
        subprocess.Popen([browser, f"--app={HUB_URL}", "--window-size=1220,820"])
        sys.exit(0)

os.startfile(HUB_URL)
