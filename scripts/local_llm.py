"""Start only a pinned, manually imported GGUF on loopback; no downloader."""

import argparse
import os
import sys
import subprocess
from pathlib import Path

from bian_kit import digest

SHA256 = "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"


def command(binary, model):
    if (
        not binary.is_absolute()
        or not binary.is_file()
        or not os.access(binary, os.X_OK)
        or binary.is_symlink()
        or model.is_symlink()
        or not model.is_file()
        or digest(model) != SHA256
    ):
        raise ValueError("missing local inference assets or incorrect GGUF hash")
    return [
        str(binary),
        "-m",
        str(model.resolve()),
        "--alias",
        "bian-local",
        "--host",
        "127.0.0.1",
        "--port",
        "8080",
        "-c",
        "4096",
        "-ngl",
        "0",
        "--log-disable",
    ]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("--check", action="store_true")
    pin = parser.add_mutually_exclusive_group()
    pin.add_argument("--inference-digest", help="bind both files to the target inference stock")
    pin.add_argument("--voice-digest", help="bind both files to an approved offline voice directory")
    args = parser.parse_args()
    if args.inference_digest:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
        from bian_assets import inference_tree
        root = args.model.parent
        target = {"win32": "windows", "linux": "linux"}.get(sys.platform)
        expected = "llama-server.exe" if target == "windows" else "llama-server"
        if (not target or args.binary != root / expected or args.model.name != "model.gguf"
                or inference_tree(root, target) != args.inference_digest):
            parser.error("incorrect target or inference stock")
    if args.voice_digest:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
        from bian_assets import tree
        root = args.model.parent
        if (args.binary != root / "bin/llama-server" or args.model.name != "model.gguf"
                or tree(root) != args.voice_digest):
            parser.error("incorrect voice stock")
    argv = command(args.binary, args.model)
    if not args.check:
        raise SystemExit(subprocess.call(argv))
