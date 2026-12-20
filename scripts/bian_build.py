"""Run an explicit build target. Reports only build ID, target and exit status."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[1]
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def report(payload):
    try:
        token = (ROOT.parent / "xiaozhi-server/data/pc_agent_token.txt").read_text("utf-8").strip()
        req = urllib.request.Request("http://127.0.0.1:8010/api/v4/build",
            data=json.dumps(payload).encode(), headers={"Authorization": "Bearer " + token,
                                                       "Content-Type": "application/json"})
        with OPENER.open(req, timeout=3) as r:
            if not json.load(r)["ok"]:
                raise ValueError()
    except (OSError, ValueError, KeyError):
        print("Bian Hub unavailable. Check build result in this terminal.", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=["firmware", "desktop"])
    kind = parser.parse_args().kind
    if kind == "firmware":
        cwd = ROOT.parent / "xiaozhi-esp32"
        if not (cwd / "sdkconfig").exists():
            parser.error("Missing sdkconfig. Configure and verify the Rover board before building.")
        command = ["wsl", "-d", "Ubuntu", "bash", "-c",
                   "source /opt/esp/esp-idf/export.sh && idf.py build"]
    else:
        cwd = ROOT / "bian-app/desktop"
        command = [shutil.which("npm.cmd") or "npm", "run", "build"]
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
