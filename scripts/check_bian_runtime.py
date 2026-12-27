"""Audit the standalone kit by default. Legacy mirror comparison is explicit."""

import argparse
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def mapping(directory):
    SERVER = directory / "xiaozhi-server"
    APP = directory / "bian-app"
    for name in (
        "bian_legacy.py",
        "bian_meter.py",
        "addressee_detector.py",
        "bian_apps.py",
        "bian_session.py",
        "pc_control_agent.py",
        "bian_server_daemon.py",
        "bian_server_switch.py",
    ):
        yield ROOT / "server" / name, SERVER / name
    for name in ("bian_voice.py", "rover_fast_cmd.py"):
        yield ROOT / "server" / name, SERVER / "core/utils" / name
    yield ROOT / "server/openai_llm.py", SERVER / "core/providers/llm/openai/openai.py"
    yield ROOT / "server/helloHandle.py", SERVER / "core/handle/helloHandle.py"
    yield (
        ROOT / "server/receiveAudioHandle.py",
        SERVER / "core/handle/receiveAudioHandle.py",
    )
    yield (
        ROOT / "server/bian_pc_agent_tools.py",
        SERVER / "plugins_func/functions/bian_pc_agent_tools.py",
    )
    for name in (
        "App.xaml",
        "App.xaml.cs",
        "Bian.csproj",
        "DesktopClient.cs",
        "MainWindow.xaml",
        "MainWindow.xaml.cs",
        "Orbit.cs",
        "companion.py",
    ):
        yield ROOT / "bian-app/native" / name, APP / "native" / name
    for name in (
        "index.html",
        "bian_desktop.py",
        "requirements-desktop.txt",
        "desktop/index.html",
        "desktop/package.json",
        "desktop/package-lock.json",
        "desktop/tsconfig.json",
        "desktop/vite.config.ts",
        "desktop/src/Orbit.tsx",
        "desktop/src/api.ts",
        "desktop/src/main.tsx",
        "desktop/src/style.css",
        "desktop/dist/index.html",
    ):
        yield ROOT / "bian-app" / name, APP / name


def check_legacy(directory):
    missing = []
    for source, installed in mapping(directory):
        if (
            not source.exists()
            or not installed.exists()
            or source.read_text("utf-8") != installed.read_text("utf-8")
        ):
            missing.append(source.relative_to(ROOT))
    for path in missing:
        print("Missing or different:", path)
    if not missing:
        print("All Bian V4 source mirrors and desktop bundle match.")
    return int(bool(missing))


def check():
    from bian_kit import MODULES

    declared = {"bian_" + name for name in MODULES} | {"addressee_detector"}
    pending = ["bian_runtime", "bian_harness"]
    visited = set()
    while pending:
        name = pending.pop()
        if name in visited:
            continue
        visited.add(name)
        path = ROOT / "server" / (name + ".py")
        tree = ast.parse(path.read_text("utf8"))
        for node in ast.walk(tree):
            imports = []
            if isinstance(node, ast.Import):
                imports = [alias.name for alias in node.names]
            if isinstance(node, ast.ImportFrom):
                imports = [node.module or ""]
            for item in imports:
                top = item.split(".")[0]
                if top in declared:
                    pending.append(top)
                elif name in {"bian_acoustic", "bian_keyword"} and top == "numpy":
                    continue
                elif name == "bian_spot" and top in {"numpy", "sherpa_onnx"}:
                    # Only this explicitly selected provider may load the optional wheel set.
                    continue
                elif top not in sys.stdlib_module_names and top not in (
                    "aiohttp",
                    "psutil",
                ):
                    raise ValueError("undeclared runtime import: " + top)
    print("Checked standalone runtime source closure:", len(visited), "local modules")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--legacy-root",
        type=Path,
        help="explicit legacy directory for a read-only mirror comparison",
    )
    opts = parser.parse_args()
    raise SystemExit(check_legacy(opts.legacy_root) if opts.legacy_root else check())
