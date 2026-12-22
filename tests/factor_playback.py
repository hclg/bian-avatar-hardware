"""Run identical old stress packets in the gateway's playback path. Synthetic input only."""
import asyncio
import hashlib
import json
from pathlib import Path
import time
from unittest.mock import patch

from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer
import numpy as np

import factor_eval as factors
from factor_eval import audit, Codec, StopPeer


async def sample(ws, peer, frames, far, keep):
    # Send the notification waveform as 24 kHz downlink Opus. Only the decoded
    # downlink goes to the reference. No injected transcript or mic signal there.
    await peer.interrupt()
    peer.reference.begin()
    peer.playing = True
    peer.task = asyncio.create_task(asyncio.sleep(0))
    x = np.frombuffer(far, "<i2")
    data = np.interp(np.arange(0, len(x), 2/3), np.arange(len(x)), x)
    for packet in peer.codec.encode(data.astype("<i2").tobytes()):
        await peer.ws.send_bytes(packet)
        peer.reference.sent(packet)
        received = await ws.receive(timeout=2)
        # Closing a previous simulated notification emits tts:stop.
        if (received.type == WSMsgType.TEXT and received.json().get("type") == "tts"
                and received.json().get("state") == "stop"):
            received = await ws.receive(timeout=2)
        if received.type != WSMsgType.BINARY or received.data != packet:
            raise RuntimeError("downlink mismatch")
    if not keep:
        peer.reference.begin()
    peer.last_brake_source = None
    before = peer.decoded_frames, peer.brake_requests, peer.brake_acks, peer.reference.corrected
    finish = peer.finish_segment
    done = asyncio.Event()
    times = []
    emergency = peer.emergency

    def measured():
        times.append(round((time.monotonic()-start)*1000))
        return emergency()

    async def boundary():
        await finish()
        done.set()

    start = time.monotonic()
    with patch.object(peer, "finish_segment", boundary), patch.object(peer, "emergency", measured):
        for packet in frames:
            await ws.send_bytes(packet)
        await ws.send_json(dict(type="listen", state="stop"))
        while not done.is_set() or peer.scans or peer.stops:
            try:
                event = await ws.receive(timeout=.05)
            except TimeoutError:
                continue
            if (event.type != WSMsgType.TEXT or event.json().get("type") != "tts"
                    or event.json().get("state") != "stop"):
                raise RuntimeError("unexpected reply or operation")
    sent = peer.brake_requests-before[1]
    if sent > 1 or sent != len(times) or peer.decoded_frames-before[0] != len(frames):
        raise RuntimeError("unexpected receive count or duplicate stop")
    return dict(corrected=peer.reference.corrected-before[3], interrupted=not peer.playing,
                frames=len(frames), stop_ms=times[0] if times else None, stop=sent,
                path=peer.last_brake_source, ack=peer.brake_acks-before[2])


async def trial(client, gateway, cfg, stimuli, keep):
    digest = hashlib.sha256()
    results = []
    start = time.process_time()
    with audit.pressure(True):
        for sid, ref, cases in stimuli:
            codec = Codec(cfg["libopus"], 60, device=True)
            ws = None
            try:
                for i, turn, item, raw in cases:
                    if not turn:
                        if ws:
                            await ws.close()
                        ws = StopPeer(await audit.connect(client, gateway, manual="stop-v1"))
                    pcm = factors.mix(raw, ref, "stress")
                    frames = list(codec.encode(pcm))
                    data = audit.describe(pcm, frames)
                    for k in ("pcm_sha", "opus_sha"):
                        digest.update(bytes.fromhex(data[k]))
                    async with asyncio.timeout(10):
                        row = await sample(ws, gateway.active, frames, ref, keep)
                    results.append(dict(row, sid=sid, index=i, expected=item.goal=="brake",
                                        mute=item.goal=="silence"))
            finally:
                if ws:
                    await ws.close()
                codec.close()
    if digest.hexdigest() != factors.REFERENCE["stress"][0]:
        raise ValueError("stress audio changed")
    miss = sum(row["expected"] and not row["stop"] for row in results)
    false = sum(row["stop"] and not row["expected"] for row in results)
    unconfirmed = sum(row["stop"] != row["ack"] for row in results)
    mute = sum(row["mute"] and row["interrupted"] and not row["stop"] for row in results)
    print(json.dumps(dict(reference=keep, n=len(results), miss=miss, false=false, unknown=unconfirmed,
                          mute=mute, cpu_s=round(time.process_time()-start, 3), rows=results)), flush=True)
    return miss or false or unconfirmed or mute != 3


async def run(args):
    args.mode = "candidate"
    cfg = audit.settings(args)
    cfg["asr"]["weak_stop"] = True
    gateway = audit.bian_gateway.Gateway(cfg)
    if gateway.providers.budget.limit or cfg.get("text_input") or not gateway.providers.guard:
        raise ValueError("real local binary only")
    stimuli = list(factors.corpus(audit.Source(args.vits), False))
    async with TestClient(TestServer(gateway.application("voice"), host="127.0.0.1")) as client:
        return any([await trial(client, gateway, cfg, stimuli, keep) for keep in (False, True)])


if __name__ == "__main__":
    parser = audit.arguments()
    audit.ctc_options(parser)
    parser.add_argument("--vits", required=True, type=Path)
    args = parser.parse_args()
    if asyncio.run(run(args)) and args.strict:
        raise SystemExit("playback quality check failed")
