"""Compare the tracked Bian V4 source mirrors and the installed local runtime."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT.parent / "xiaozhi-server"
APP = ROOT.parent / "bian-app"


def mapping():
    for name in ("bian_legacy.py", "bian_meter.py", "addressee_detector.py", "bian_apps.py", "bian_session.py", "pc_control_agent.py", "bian_server_daemon.py", "bian_server_switch.py"):
        yield ROOT / "server" / name, SERVER / name
    for name in ("bian_voice.py", "rover_fast_cmd.py"):
        yield ROOT / "server" / name, SERVER / "core/utils" / name
    yield ROOT/"server/openai_llm.py", SERVER/"core/providers/llm/openai/openai.py"
    yield ROOT/"server/helloHandle.py", SERVER/"core/handle/helloHandle.py"
    yield ROOT/"server/receiveAudioHandle.py", SERVER/"core/handle/receiveAudioHandle.py"
    yield ROOT/"server/bian_pc_agent_tools.py", SERVER/"plugins_func/functions/bian_pc_agent_tools.py"
    for name in ("App.xaml", "App.xaml.cs", "Bian.csproj", "DesktopClient.cs",
                 "MainWindow.xaml", "MainWindow.xaml.cs", "Orbit.cs", "companion.py"):
        yield ROOT/"bian-app/native"/name, APP/"native"/name
    for name in ("index.html", "bian_desktop.py", "requirements-desktop.txt", "desktop/index.html",
                 "desktop/package.json", "desktop/package-lock.json", "desktop/tsconfig.json",
                 "desktop/vite.config.ts", "desktop/src/Orbit.tsx", "desktop/src/api.ts",
                 "desktop/src/main.tsx", "desktop/src/style.css", "desktop/dist/index.html"):
        yield ROOT/"bian-app"/name, APP/name


def check():
    missing = []
    for source, installed in mapping():
        if not source.exists() or not installed.exists() or source.read_text("utf-8") != installed.read_text("utf-8"):
            missing.append(source.relative_to(ROOT))
    for path in missing:
        print("Missing or different:", path)
    if not missing:
        print("All Bian V4 source mirrors and desktop bundle match.")
    return int(bool(missing))


if __name__ == "__main__":
    raise SystemExit(check())
