"""Deterministic local speech for the frozen protocol cohorts. No device I/O."""
from array import array
import hashlib
import math
import random
import struct

import voice_offline as original
from bian_media import mono24
from bian_meter import Meter
from bian_providers import run


async def samples(tts, case, group, index):
    if group == "original":
        # Exactly the original provider, sample indices and 60 ms zero-padded frames.
        audio = array("h", await tts.synthesize(case.text, Meter().turn()))
    else:
        cfg = tts.cfg["tts"]
        raw = await run([cfg["binary"], "--path=" + cfg["data"], "--stdout", "-D",
                         "-v", case.voice, "-s", str(case.speed), "--stdin"],
                        (case.text + "\n").encode())
        audio = array("h", mono24(raw))
    pcm = array("h", (audio[i * 3 // 2] for i in range(len(audio) * 2 // 3)))
    if case.gain != 1 or case.noise:
        rng = random.Random(f"{group}/{index}")
        pcm = array("h", (max(-32768, min(32767, round(s * case.gain) +
                              rng.randint(-case.noise, case.noise))) for s in pcm))
    return pcm.tobytes()


def describe(pcm, packets):
    x = array("h", pcm)
    return dict(pcm_sha=hashlib.sha256(pcm).hexdigest(),
                opus_sha=hashlib.sha256(b"".join(struct.pack("!H", len(p)) + p for p in packets)).hexdigest(),
                ms=round(len(x) / 16), rms=round(math.sqrt(sum(s*s for s in x) / len(x))),
                peak=max(map(abs, x)), clipped=sum(abs(s) >= 32767 for s in x))


def arguments():
    import argparse
    from pathlib import Path
    parser = argparse.ArgumentParser()
    for key in ("stock", "library", "model", "binary", "data", "opus", "para", "wake"):
        parser.add_argument("--" + key, type=Path)
    parser.add_argument("--digest")
    parser.add_argument("--guard", action="store_true")
    parser.add_argument("--strict", action="store_true")
    return parser


def configured(args):
    import os
    import secrets
    import sys
    from speech_cases import frozen
    frozen()
    os.environ.update(BIAN_DEVICE_ID="synthetic", BIAN_CLIENT_ID="loopback",
                      BIAN_ROVER_TOKEN=secrets.token_hex(32))
    sys.addaudithook(original.local_only)
    if args.para and not (args.stock or args.digest):
        for key in ("binary", "data", "opus"):
            path = getattr(args, key)
            if not path or not path.is_absolute() or not (path.is_dir() if key == "data" else path.is_file()):
                raise ValueError("missing absolute path for " + key)
        cfg = dict(role="gateway", require_voice=True, advertise="ws://127.0.0.1/xiaozhi/v1/",
                   libopus=str(args.opus), cloud_calls_per_day=0,
                   tts=dict(engine="espeak-ng", binary=str(args.binary), data=str(args.data)))
    else:
        cfg = original.settings(args)
    if args.para:
        cfg["asr"] = dict(engine="paraformer-small", model=str(args.para), stop_guard=args.guard)
        if args.wake:
            cfg["asr"]["wake_model"] = str(args.wake)
    elif args.wake or args.guard:
        raise ValueError("--wake and --guard require --para")
    original.bian_runtime.check(cfg)
    return cfg


async def fingerprints(cfg):
    from speech_cases import GROUPS
    from bian_media import Codec
    from bian_providers import Providers
    tts = Providers(dict(tts=cfg["tts"]))
    result = {}
    for group, cases in GROUPS.items():
        device = Codec(cfg["libopus"], 60, device=True)
        try:
            result[group] = []
            for i, case in enumerate(cases):
                pcm = await samples(tts, case, group, i)
                values = describe(pcm, list(device.encode(pcm)))
                result[group].append([values["pcm_sha"], values["opus_sha"]])
        finally:
            device.close()
    return result


if __name__ == "__main__":
    import asyncio
    import json
    parser = arguments()
    try:
        data = asyncio.run(fingerprints(configured(parser.parse_args())))
        print(json.dumps(data, indent=2))
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))
