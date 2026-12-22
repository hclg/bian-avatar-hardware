"""Synthetic PCM -> board gate -> host Opus -> board v3 framing -> WS -> RAM ACK."""
import asyncio
import json
import os
import secrets
from pathlib import Path
import struct
import subprocess
import tempfile
import time

from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer
from acoustic_eval import settings, ctc_options
from speech_audio import arguments, samples
from speech_cases import Case
from bian_gateway import Gateway

ROOT = Path(__file__).resolve().parents[1]


def compile_fixture(tmp, opus, include):
    main = ROOT/"rover/main"
    common = ["c++", "-std=c++17", "-Wall", "-Wextra", "-I", main]
    subprocess.run([*common, "-I", include, "-DBIAN_HOST_CODEC", ROOT/"tests/rover_voice.cc",
                    opus, "-o", tmp/"uplink"], check=True)
    subprocess.run([*common, "-I", main/"boards/bread-compact-wifi-lcd", ROOT/"tests/rover_manual.cc",
                    "-o", tmp/"board"], check=True)


def emit(tmp, mode, pcm):
    # Preserve real 10 ms input cadence in the gate clock, pad only the final partial Opus frame.
    pcm += bytes(-len(pcm) % 1920)
    p = subprocess.run([tmp/"uplink", mode], input=pcm, capture_output=True, check=True)
    name, *values = p.stderr.decode().split()
    counters = dict(zip(("capture", "errors", "encoded", "drop", "sent"), map(int, values), strict=True))
    pos, packets = 0, []
    while pos < len(p.stdout):
        kind, flags, n = struct.unpack_from("!BBH", p.stdout, pos)
        assert not kind and not flags and 0 < n <= 1500
        packets.append(p.stdout[pos:pos+4+n])
        pos += n+4
    assert pos == len(p.stdout) and len(packets) == counters["sent"]
    return name, counters, packets


async def one(tmp, client, gateway, mode, pcm):
    name, row, packets = emit(tmp, mode, pcm)
    headers = {"Device-Id": gateway.device, "Client-Id": gateway.client,
               "Protocol-Version": "3", "Authorization": "Bearer " + gateway.token}
    async with client.ws_connect("/xiaozhi/v1/", headers=headers) as ws:
        await ws.send_json(dict(type="hello", version=3, uplink=name, manual="stop-v1",
                                audio_params=dict(format="opus", sample_rate=16000,
                                                  channels=1, frame_duration=60)))
        hello = await ws.receive_json()
        assert hello["manual"] == "stop-v1"
        peer = gateway.active
        async with client.get("/health") as response:
            status = await response.json()
            assert status["uplink"] == name and status["voice_stop_protection"] is False
        assert "不收音" in peer.voice_status()
        # The simulated board must already exist before its 250 ms ACK deadline starts.
        board = await asyncio.create_subprocess_exec(tmp/"board", "peer", "ready",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
        try:
            board.stdin.write((hello["session_id"]+"\n").encode())
            assert await board.stdout.readline() == b"ready\n"
            if mode != "inactive":
                await ws.send_json(dict(type="listen", state="start", mode="auto"))
            start = time.monotonic()
            for data in packets:
                await ws.send_bytes(data)
            await ws.send_json(dict(type="listen", state="stop"))
            requests = 0
            while True:
                try:
                    msg = await ws.receive(timeout=.08)
                except TimeoutError:
                    if (not peer.listening and not peer.stops and not peer.scans
                            and (peer.task is None or peer.task.done())):
                        break
                    continue
                if msg.type == WSMsgType.BINARY:
                    continue
                if msg.type != WSMsgType.TEXT:
                    raise RuntimeError("closed before result")
                body = msg.json()
                if body["type"] == "tts":
                    continue
                assert body["type"] == "manual" and body["op"] == "stop"
                requests += 1
                row["request_ms"] = round((time.monotonic()-start)*1000)
                board.stdin.write(f"{body['seq']} {body['fence']} stop -\n".encode())
                ok, fence, left, right, pulses = map(int, (await board.stdout.readline()).split())
                assert ok and not (left or right or pulses)
                if mode == "lost_ack":
                    continue
                await ws.send_json(dict(type="manual_ack", session_id=hello["session_id"],
                                        seq=body["seq"], fence=fence, left=left, right=right, ok=True))
        finally:
            board.stdin.close()
            await board.wait()
        phases = [e["phase"] for e in peer.control.events if e.get("op") == "stop"]
        async with client.get("/bian/uplink") as response:
            assert response.status == 401
        auth = {"Authorization": "Bearer " + gateway.link.token}
        async with client.get("/bian/uplink", headers=auth) as response:
            assert response.headers["Cache-Control"] == "no-store"
            counters = await response.json()
            assert counters["voice_brakes"] == requests
            assert counters["board_acks"] == (mode == "live")
            assert not counters["voice_stop_protection"]
            assert counters["button"] == "advertised" and counters["battery"] == "unknown"
            assert counters["playback_uplink"] == "unavailable"
        row.update(counters, mode=mode, requests=requests, phases=phases)
        print(json.dumps(row), flush=True)
        assert row["sent"] == row["received"]
        if mode == "inactive":
            assert not requests and row["sent"] == row["skipped"] > 0
            return
        assert row["received"] == row["decoded"]
        if mode in ("live", "lost_ack"):
            assert row["sent"] and requests == 1
            assert phases == (["timeout"] if mode == "lost_ack" else ["confirmed"])
        elif mode == "aside":
            assert row["sent"] and not requests
        else:
            assert not requests and not row["sent"]
            if mode == "no_input":
                assert row["errors"] and not row["capture"]
            if mode in ("racing", "failed_send"):
                assert row["capture"] and row["encoded"] and row["drop"]


async def exercise(args, tmp):
    args.mode = "candidate"
    cfg = settings(args)
    compile_fixture(tmp, Path(cfg["libopus"]), args.opus_include)
    os.environ["BIAN_LINK_TOKEN"] = secrets.token_hex(32)
    gateway = Gateway(dict(cfg, bridge=True))
    stop = await samples(gateway.providers, Case("急停", ""), "wire", 0)
    other = await samples(gateway.providers, Case("天气真好", ""), "wire", 1)
    async with TestClient(TestServer(gateway.application("voice"), host="127.0.0.1")) as client:
        for mode in ("playback", "muted", "offline", "no_input", "racing", "failed_send",
                     "inactive", "aside", "live", "lost_ack"):
            async with asyncio.timeout(15):
                await one(tmp, client, gateway, mode, other if mode == "aside" else stop)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    parser = arguments()
    ctc_options(parser)
    parser.add_argument("--opus-include", type=Path, required=True)
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(exercise(parser.parse_args(), Path(tmp)))
