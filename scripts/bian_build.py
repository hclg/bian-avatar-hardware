"""Run an explicit build target. Reports only build ID, target and exit status."""

import argparse
import json
import os
import subprocess
import sys
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
from bian_kit import check_nuget


class LocalOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), LocalOnly())


def report(payload):
    try:
        token = os.getenv("BIAN_DESKTOP_TOKEN")
        if not token:
            return
        port = int(os.getenv("BIAN_HUB_PORT", "8010"))
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/v4/build",
            data=json.dumps(payload).encode(),
            headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
        )
        with OPENER.open(req, timeout=3) as r:
            if not json.load(r)["ok"]:
                raise ValueError()
    except (OSError, ValueError, KeyError):
        print("Bian Hub unavailable. Check build result in this terminal.", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=["firmware", "desktop"])
    parser.add_argument("--source", type=Path, help="offline NuGet folder")
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "desktop")
    options = parser.parse_args()
    kind = options.kind
    cwd = ROOT
    if kind == "firmware":
        command = [sys.executable, str(ROOT / "scripts" / "build_rover.py")]
        if not Path(command[1]).exists():
            parser.error("firmware build tool unavailable")
    else:
        command = [
            "dotnet",
            "publish",
            "bian-app/native/Bian.csproj",
            "-c",
            "Release",
            "-p:EnableWindowsTargeting=true",
            "--disable-build-servers",
            "-o",
            str(options.output.resolve()),
        ]
        if options.source:
            check_nuget(options.source)
            command.extend(["--source", str(options.source.resolve())])
    ident = uuid.uuid4().hex
    report({"op": "begin", "id": ident, "kind": kind})
    code = 1
    try:
        code = subprocess.run(command, cwd=cwd).returncode
    except KeyboardInterrupt:
        code = 130
    finally:
        report({"op": "end", "id": ident, "code": code})
    return code


if __name__ == "__main__":
    sys.exit(main())
