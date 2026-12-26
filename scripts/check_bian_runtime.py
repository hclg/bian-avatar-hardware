"""Compare the tracked Bian V4 source mirrors and the installed local runtime."""
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT.parent / "xiaozhi-server"
APP = ROOT.parent / "bian-app"


def mapping(native_voice=False):
    for name in ("bian_apps.py", "bian_session.py", "pc_control_agent.py", "bian_server_daemon.py", "bian_server_switch.py"):
        yield ROOT / "server" / name, SERVER / name
    yield ROOT/"server/openai_llm.py", SERVER/"core/providers/llm/openai/openai.py"
    for name in ("bian_voice.py", "rover_fast_cmd.py", "bian_display.py", "textUtils.py"):
        yield ROOT / "server" / name, SERVER / "core/utils" / name
    for name in ("helloHandle.py", "receiveAudioHandle.py", "sendAudioHandle.py", "abortHandle.py"):
        yield ROOT/"server"/name, SERVER/"core/handle"/name
    yield ROOT/"server/bian_pc_agent_tools.py", SERVER/"plugins_func/functions/bian_pc_agent_tools.py"
    for name in ("App.xaml", "App.xaml.cs", "Bian.csproj", "DesktopClient.cs",
                 "MainWindow.xaml", "MainWindow.xaml.cs", "Orbit.cs", "companion.py",
                 "CompanionWindow.cs", "OwnerClient.cs", "OwnerPanel.cs", "Art/star.png", "Art/pair.png"):
        yield ROOT/"bian-app/native"/name, APP/"native"/name
    if native_voice:
        return
    for name in ("index.html", "bian_desktop.py", "requirements-desktop.txt", "desktop/index.html",
                 "desktop/package.json", "desktop/package-lock.json", "desktop/tsconfig.json",
                 "desktop/vite.config.ts", "desktop/src/Orbit.tsx", "desktop/src/api.ts",
                 "desktop/src/main.tsx", "desktop/src/style.css", "desktop/dist/index.html"):
        yield ROOT/"bian-app"/name, APP/name


def matches(source, installed):
    if not source.is_file() or not installed.is_file():
        return False
    if source.suffix == ".png":
        return source.read_bytes() == installed.read_bytes()
    return source.read_text("utf-8") == installed.read_text("utf-8")


def check(native_voice=False):
    missing = []
    for source, installed in mapping(native_voice):
        if not matches(source, installed):
            missing.append(source.relative_to(ROOT))
    for path in missing:
        print("Missing or different:", path)
    if not missing:
        print("Native desktop and voice/Hub source mirrors match." if native_voice else
              "All Bian V4 source mirrors and desktop bundle match.")
    return int(bool(missing))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native-voice", action="store_true", help="Exclude the legacy web client and generated web bundle")
    raise SystemExit(check(parser.parse_args().native_voice))
