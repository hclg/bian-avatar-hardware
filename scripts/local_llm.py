"""Start only a pinned, manually imported GGUF on loopback; no downloader."""

import argparse
import os
import sys
import subprocess
from pathlib import Path

from bian_kit import digest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from bian_assets import GGUF, SMALL_GGUF, inference_tree, tree


def command(binary, model, *, small=False, key_file=None, alias="bian-local", port=8080, context=4096):
    if (
        not binary.is_absolute()
        or not binary.is_file()
        or not os.access(binary, os.X_OK)
        or binary.is_symlink()
        or model.is_symlink()
        or not model.is_file()
        or digest(model) != (SMALL_GGUF if small else GGUF)
    ):
        raise ValueError("missing local inference assets or incorrect GGUF hash")
    auth = []
    if key_file is not None:
        if (not key_file.is_absolute() or key_file.is_symlink() or not key_file.is_file()
                or not 32 <= key_file.stat().st_size <= 258):
            raise ValueError("expected a protected local inference key file")
        key = key_file.read_bytes().removesuffix(b"\n").removesuffix(b"\r")
        if not 32 <= len(key) <= 256 or not all(33 <= b <= 126 for b in key):
            raise ValueError("invalid local inference key")
        auth = ["--api-key-file", str(key_file)]
    return [
        str(binary),
        "-m",
        str(model.resolve()),
        "--alias",
        alias,
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "-c",
        str(context),
        "-ngl",
        "0",
        "--no-webui",
        "--log-disable",
        *auth,
    ]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--small", action="store_true", help="pin Qwen2.5 0.5B Q4_K_M")
    parser.add_argument("--key-file", type=Path, help="private local key file, never include in media")
    pin = parser.add_mutually_exclusive_group()
    pin.add_argument("--inference-digest", help="bind both files to the target inference stock")
    pin.add_argument("--voice-digest", help="bind both files to an approved offline voice directory")
    args = parser.parse_args()
    if args.inference_digest:
        root = args.model.parent
        target = {"win32": "windows", "linux": "linux"}.get(sys.platform)
        expected = "llama-server.exe" if target == "windows" else "llama-server"
        if (not target or args.binary != root / expected or args.model.name != "model.gguf"
                or inference_tree(root, target, small=args.small) != args.inference_digest):
            parser.error("incorrect target or inference stock")
    if args.voice_digest:
        if args.small:
            parser.error("small model needs separate inference stock")
        root = args.model.parent
        if (args.binary != root / "bin/llama-server" or args.model.name != "model.gguf"
                or tree(root) != args.voice_digest):
            parser.error("incorrect voice stock")
    argv = command(args.binary, args.model, small=args.small, key_file=args.key_file)
    if not args.check:
        raise SystemExit(subprocess.call(argv))
