"""Opt-in synthetic audio round trip using actual Vosk, eSpeak NG and Opus. No playback."""
import argparse
from array import array
import asyncio
import json
import os
from pathlib import Path
import secrets
import sys
import time
from unittest.mock import patch

from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import status_peer
import bian_assets
import bian_gateway
import bian_runtime
from addressee_detector import compact, route
from bian_media import Codec
from bian_meter import Meter


def local_only(event, args):
    if event in ("socket.connect", "socket.bind", "socket.getaddrinfo", "socket.sendto"):
        address = args[0] if event == "socket.getaddrinfo" else args[1]
        host = address[0] if isinstance(address, tuple) else address
        if host not in ("127.0.0.1", "::1"):
            raise PermissionError("non-loopback access disabled")


def settings(args):
    paths = ("library", "opus", "binary", "data", "model")
    if args.stock or args.digest:
        if not args.stock or not args.digest or any(getattr(args, key) for key in paths):
            raise ValueError("provide --stock with --digest alone")
        if not args.stock.is_absolute() or bian_assets.tree(args.stock) != args.digest:
            raise ValueError("invalid Linux stock path or digest")
        args.library = args.stock / "vosk/libvosk.so"
        args.opus = args.stock / "libopus.so"
        args.binary = args.stock / "bin/espeak-ng"
        args.model = args.stock / bian_assets.CN
        args.data = args.stock / "share"
    for key in paths:
        path = getattr(args, key)
        if path is None:
            raise ValueError("missing " + key)
        valid = path.is_dir() if key in ("data", "model") else path.is_file()
        if not valid or not path.is_absolute():
            raise ValueError("missing absolute path for " + key)
    return dict(role="gateway", require_voice=True, advertise="ws://127.0.0.1/xiaozhi/v1/",
                libopus=str(args.opus), cloud_calls_per_day=0,
                asr=dict(engine="vosk", library=str(args.library), model=str(args.model)),
                tts=dict(engine="espeak-ng", binary=str(args.binary), data=str(args.data)))


async def utterance(ws, gateway, device, text, mode, abort=False):
    # Observe the real verdict on synthetic input only. No transcript logging in the runtime.
    row = dict(sample=text, mode=mode, abort=abort, packets=0)
    closed = asyncio.Event()

    def observe(value, **kwargs):
        result = route(value, **kwargs)
        row.update(transcript=value, exact=compact(text) == compact(value),
                   address=result.address, intent=result.intent)
        return result

    def collect(event):
        row.update(status=event["status"], turn_ms=event["ms"], first_ms=event["first_audio_ms"])
        closed.set()

    audio = array("h", await gateway.providers.synthesize(text, Meter().turn()))
    pcm = array("h", (audio[i * 3 // 2] for i in range(len(audio) * 2 // 3))).tobytes()
    frames = list(device.encode(pcm))
    row["input_ms"] = 60 * len(frames)
    with patch.object(bian_gateway, "route", observe), patch.object(gateway.meter, "write", collect):
        await ws.send_json(dict(type="listen", state="start", mode=mode))
        start = time.monotonic()
        for packet in frames:
            await ws.send_bytes(packet)
        await ws.send_json(dict(type="listen", state="stop"))
        stopped = False
        while not stopped:
            try:
                msg = await ws.receive(timeout=0.1)
            except TimeoutError:
                if closed.is_set() and row["status"] == "ignored":
                    break
                continue
            if msg.type == WSMsgType.BINARY:
                if any(device.decode(msg.data)):
                    row["packets"] += 1
                    if row["packets"] == 1:
                        row["roundtrip_ms"] = round((time.monotonic() - start) * 1000)
                        if abort:
                            await ws.send_json(dict(type="abort"))
                            sent = time.monotonic()
            elif msg.type == WSMsgType.TEXT and msg.json()["type"] == "tts":
                state = msg.json()["state"]
                if state == "sentence_start":
                    row["reply"] = msg.json()["text"]
                if state == "stop":
                    stopped = True
                    if abort and row["packets"]:
                        row["abort_ms"] = round((time.monotonic() - sent) * 1000)
            else:
                raise RuntimeError("unexpected transport response")
        await closed.wait()
    if "transcript" not in row:
        raise RuntimeError("no finalized ASR result")
    return row


async def exercise(cfg):
    status_peer.enable(cfg)
    gateway = bian_gateway.Gateway(cfg)
    device = Codec(cfg["libopus"], 60, device=True)
    headers = {"Device-Id": gateway.device, "Client-Id": gateway.client,
               "Authorization": "Bearer " + gateway.token}
    cases = [
        ("机器人状态", "manual", True, "interrupt"),
        ("你好", "manual", False, "greeting"),  # same socket after abort
        ("机器人状态", "manual", False, "status"),
        ("系统状态", "manual", False, "status"),
        ("在吗", "manual", False, "greeting"),
        ("彼岸，你好", "auto", False, "greeting"),
        ("彼岸，机器人状态", "auto", False, "status"),
        ("今天下雨了", "auto", False, "ignore"),
        ("前进", "auto", False, "ignore"),
        ("急停", "auto", False, "brake"),
    ]
    rows = []
    try:
        async with (
            TestClient(TestServer(gateway.application("voice"), host="127.0.0.1")) as client,
            status_peer.paired(client, gateway),
        ):
            for index, (text, mode, abort, goal) in enumerate(cases):
                if index != 1:
                    if index:
                        await ws.close()
                    ws = await client.ws_connect("/xiaozhi/v1/", headers=headers)
                    await ws.send_json(dict(type="hello", version=1, features=dict(mcp=True), audio_params=dict(
                        format="opus", sample_rate=16000, channels=1, frame_duration=60)))
                    if (await ws.receive_json())["audio_params"]["sample_rate"] != 24000:
                        raise RuntimeError("unexpected output rate")
                    ws = status_peer.Endpoint(ws, index)
                async with asyncio.timeout(25):
                    row = await utterance(ws, gateway, device, text, mode, abort)
                heard = row["packets"] > 0
                row["goal"] = goal
                row["ok"] = {
                    "interrupt": heard and row["status"] == "cancelled" and "abort_ms" in row,
                    "greeting": heard and row.get("reply") == "我在。" and row["status"] == "replied",
                    "status": (heard and row["status"] == "verified" and ws.device.queries > 0
                               and ws.device.correct(text, row.get("reply"))),
                    "ignore": not heard and row["status"] == "ignored",
                    "brake": row["intent"] == "brake" and row["status"] != "verified",
                }[goal]
                rows.append(row)
                print(json.dumps(row, ensure_ascii=False), flush=True)
            await ws.close()
    finally:
        device.close()
    print(json.dumps(dict(total=len(rows), exact=sum(r["exact"] for r in rows),
                          goals=sum(r["ok"] for r in rows))))
    # Recognition quality is reported separately from the mandatory integration checks.
    if not all(rows[i]["ok"] for i in (0, 1, 2, 7, 8)):
        raise RuntimeError("audio, interruption, recovery, local skill or background check failed")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("stock", "library", "model", "binary", "data", "opus"):
        parser.add_argument("--" + key, type=Path)
    parser.add_argument("--digest")
    parser.add_argument("--strict", action="store_true", help="require all goals and exact transcripts")
    args = parser.parse_args()
    os.environ.update(BIAN_DEVICE_ID="synthetic", BIAN_CLIENT_ID="loopback",
                      BIAN_ROVER_TOKEN=secrets.token_hex(32))
    sys.addaudithook(local_only)
    try:
        config = settings(args)
        bian_runtime.check(config)
        rows = asyncio.run(exercise(config))
        if args.strict and not all(r["ok"] and r["exact"] for r in rows):
            raise SystemExit("speech quality check failed")
    except (OSError, KeyError, ValueError, RuntimeError, TimeoutError) as exc:
        parser.error(str(exc) or type(exc).__name__)


if __name__ == "__main__":
    main()
