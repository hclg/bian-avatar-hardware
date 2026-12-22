"""Explicit desktop app names shared by the voice service and Windows Hub."""
import os
from pathlib import Path
import re
import time


NAMES = {"qqmusic": "QQ音乐", "wegame": "WeGame"}
# The recognizer sometimes outputs "Vgam" for the pronounced name WeGame.
_ALIASES = {"qq音乐": "qqmusic", "qqmusic": "qqmusic",
            "wegame": "wegame", "wegam": "wegame", "vgam": "wegame", "vgame": "wegame"}
_REQUEST = re.compile(
    r"(?:你好[，,]?)?(?:彼岸[，,]?)?(?:请|麻烦)?(?:你)?(?:帮我|给我|替我)?"
    r"(?:在电脑上)?(?:打开|开启|启动|开一下)(?:一下)?(?:电脑上(?:的)?)?"
    r"([a-zA-Z音乐]+)(?:吧|谢谢)?[。！!.…~～\U0001f300-\U0001faff\ufe0f]*"
)


def app_id(name):
    return _ALIASES.get(re.sub(r"\s+", "", name).casefold())


def requested_app(text):
    match = _REQUEST.fullmatch(re.sub(r"\s+", "", text))
    return app_id(match[1]) if match else None


def _installed(app):
    # Only fixed installation locations. Never concatenate a spoken name with a path.
    for var in ("ProgramFiles(x86)", "ProgramFiles"):
        root = os.environ.get(var)
        if not root:
            continue
        if app == "wegame":
            yield Path(root) / "WeGame" / "wegame.exe"
        elif app == "qqmusic":
            base = Path(root) / "Tencent" / "QQMusic"
            builds = [p for p in base.glob("QQMusic*") if re.fullmatch(r"QQMusic\d+(?:\.\d+)*", p.name)]
            for directory in sorted(builds, key=lambda p: tuple(map(int, p.name[7:].split("."))), reverse=True):
                yield directory / "QQMusic.exe"
            yield base / "QQMusic.exe"


def _running(exe):
    import psutil
    return any(p.info["exe"] and Path(p.info["exe"]) == exe for p in psutil.process_iter(["exe"]))


def launch(app):
    try:
        exe = next((p for p in _installed(app) if p.is_file()), None)
        if not exe:
            return 404, {"ok": False, "error": "app_not_found"}
        os.startfile(str(exe), cwd=str(exe.parent))
    except OSError:
        return 409, {"ok": False, "error": "launch_failed"}
    deadline = time.monotonic() + 2
    while not _running(exe):
        if time.monotonic() >= deadline:
            return 200, {"ok": True, "opened": app, "running": False}
        time.sleep(0.15)
    return 200, {"ok": True, "opened": app, "running": True}


def report(app, result):
    name = NAMES[app]
    if result.get("ok") is True:
        if result.get("running") is True:
            return f"检测到{name}正在运行。"
        return f"已请求打开{name}，还没确认是否启动。"
    return {
        "unknown": "启动结果未确认，请在电脑核对，不会自动重试。",
        "app_not_found": f"在电脑的常用安装目录里没找到{name}。",
        "launch_failed": f"Windows 没能启动{name}。",
        "unknown_app": f"电脑中枢暂不支持打开{name}。",
        "unauthorized": "电脑中枢未通过身份验证。",
    }.get(result.get("error"), f"还没收到电脑打开{name}的确认。")


def probe(app):
    """Read-only reconciliation of an explicitly approved launch, including after restart."""
    if app not in NAMES:
        return False
    return any(exe.is_file() and _running(exe) for exe in _installed(app))
