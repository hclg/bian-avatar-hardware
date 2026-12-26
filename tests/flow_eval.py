"""Continuous real-time 60 ms WS input. Labels and boundaries are scoring metadata only."""
import asyncio
import bisect
from contextvars import ContextVar
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer

import flow_cases as held
from detection_eval import audit, StopPeer, Codec, NAME, compact
from native_probe import settings
from voice_trials import score

PIN = "66e7f1bcc46bb6bcf4ac383d9280388baa0b0fc94fc209df6d696a3c3f5b347a"


def waveform(source, sid, items, bank=held):
    data = bytearray(bank.LEAD_MS*32)
    bounds = []
    for item in items:
        bounds.append(len(data)//32)
        data.extend(source.audio(item.text,sid))
        data.extend(bytes(bank.GAP_MS*32))
    return bytes(data),bounds


async def measure(client, gateway, cfg, pcm, bounds, items, sid, flow, observer=None, wire=None):
    device = Codec(cfg["libopus"],60,device=True)
    frames = list(device.encode(pcm))
    fingerprint = audit.describe(pcm,frames)
    if wire:
        ws = await wire.open(client, gateway, sid, frames, cfg["libopus"])
    else:
        ws = StopPeer(await audit.connect(client,gateway,manual="stop-v1",telemetry=sid))
    peer = gateway.active
    owner = ContextVar("turn_index",default=None)
    rows = [dict(index=i,goal=item.goal,family=item.family,sid=sid,flow=flow,events=0,packets=0,
                 stops=0,effects=0,reads=0,exact=False,named=bool(NAME.match(compact(item.text)))
                 and item.goal!="ignore",named_hit=False,status="no_segment",
                 quiet=item.goal in ("ignore","silence"),expected_stop=item.goal=="brake",
                 listening_frames=0,barge_frames=0,playback_frames=0,max_late_ms=0)
            for i,item in enumerate(items)]
    finish,route,emergency = peer.finish_segment,audit.bian_gateway.route,peer.emergency
    reply,call,send = ws.device.reply,gateway.link.call,peer.send
    recipients = asyncio.Queue()
    start = time.monotonic()

    def index():
        # Only the observer knows expected offsets. Include each real packet in one interval.
        return max(0,bisect.bisect_right(bounds,peer.rx_frames*60-1)-1)

    def current():
        return index() if owner.get() is None else owner.get()

    def elapsed(i):
        return round(1000*(time.monotonic()-start)-bounds[i])

    async def flush():
        mark = owner.set(index())
        try:
            await finish()
        finally:
            owner.reset(mark)

    receive = peer.receive_audio

    def observed_audio(payload, segment, playback=None):
        # Measure actual ingress independently of the sender's intended pacing.
        row = rows[index()]
        row["barge_frames" if segment is peer.barge else "listening_frames"] += 1
        row["playback_frames"] += int(peer.playing)
        late = round(1000*(time.monotonic()-start)-60*peer.rx_frames)
        row["max_late_ms"] = max(row["max_late_ms"],late)
        return receive(payload,segment,playback)

    def decided(text, **kwargs):
        result = route(text,**kwargs)
        i = current()
        expected = compact(items[i].text)
        heard = compact(text)
        match = NAME.match(heard)
        row = rows[i]
        row.update(address=result.address,intent=result.intent,exact=expected==heard,
                   named_hit=bool(row["named"] and match and match[0]==NAME.match(expected)[0]))
        return result

    def record(event):
        row = rows[current()]
        row["events"] += 1
        row["status"] = event["status"]

    def halt():
        i = index()
        rows[i]["stops"] += 1
        rows[i]["path"] = peer.last_brake_source or "unspecified"
        rows[i].setdefault("stop_ms",elapsed(i))
        return emergency()

    async def observe(kind,**fields):
        if kind=="tts" and fields["state"]=="sentence_start":
            recipients.put_nowait((current(),fields['text']) if wire else current())
        if wire and kind=="mcp" and fields["payload"]["method"]=="tools/call":
            rows[index()]["reads"] += 1
        return await send(kind,**fields)

    async def bridge(alias, op, **kwargs):
        if op != "hello":
            rows[current()]["effects"] += 1
            raise AssertionError("unexpected bridge operation")
        return await call(alias,op,**kwargs)

    def telemetry(msg):
        if msg["payload"]["method"]=="tools/call":
            rows[index()]["reads"] += 1
        return reply(msg)

    async def consume():
        turn = None
        while True:
            msg = await ws.receive(timeout=45)
            if msg.type==WSMsgType.BINARY:
                if turn is None:
                    raise ValueError("unattributed playback")
                if any(device.decode(msg.data)):
                    rows[turn]["packets"] += 1
                    rows[turn].setdefault("first_ms",elapsed(turn))
            elif msg.type==WSMsgType.TEXT and msg.json()["type"]=="tts":
                data = msg.json()
                if data["state"]=="sentence_start":
                    turn = recipients.get_nowait()
                    rows[turn]["reply"] = data["text"]
                elif data["state"]=="stop":
                    turn = None
            else:
                raise ValueError("unexpected message or connection loss")

    try:
        with ExitStack() as stack:
            for obj,name,fn in ((peer,"finish_segment",flush),(peer,"send",observe),
                                (peer,"receive_audio",observed_audio),
                                (audit.bian_gateway,"route",decided),(peer,"emergency",halt),
                                (ws.device,"reply",telemetry),(gateway.link,"call",bridge),
                                (gateway.meter,"write",record)):
                stack.enter_context(patch.object(obj,name,fn))
            if observer:
                observer.install(peer,stack)
            task = asyncio.create_task(consume()) if not wire else asyncio.get_running_loop().create_future()
            try:
                if wire:
                    # Gateway-local upper bound. Release the pre-warmed independent
                    # producer only after the listener and observers are attached.
                    start = time.monotonic()
                    skew = await wire.play(start)
                else:
                    await ws.send_json(dict(type="listen",state="start",mode="auto"))
                    start = time.monotonic()
                    skew = []
                    for j,packet in enumerate(frames):
                        due = start+(j+1)*.06
                        await asyncio.sleep(max(0,due-time.monotonic()))
                        if observer:
                            await observer.produce(j,due)
                        skew.append(round(1000*(time.monotonic()-due)))
                        await ws.send_bytes(packet)
                    await ws.send_json(dict(type="listen",state="stop"))
                async with asyncio.timeout(20):
                    while (peer.rx_frames<len(frames) or peer.listening or peer.scans or peer.stops
                           or peer.task and not peer.task.done()):
                        if task.done():
                            task.result()
                        await asyncio.sleep(.01)
                    await asyncio.sleep(.08)
                    if task.done():
                        task.result()
                    if wire:
                        await wire.collect(rows,recipients,bounds)
            finally:
                task.cancel()
                await asyncio.gather(task,return_exceptions=True)
    finally:
        device.close()
        await ws.close()
    if (sum(r["barge_frames"]+r["listening_frames"] for r in rows)!=peer.decoded_frames
            or sum(r["playback_frames"] for r in rows)!=peer.playback_frames):
        raise ValueError("incomplete receive trace")
    confirmed = peer.brake_acks == len(ws.seen) == sum(r["stops"] for r in rows)
    for row,item in zip(rows,items):
        score(row,item)
        if (row["events"]!=1 or row["stops"]>1 or row["reads"]!=int(item.goal=="status")
                or row["reads"] and not ws.device.correct(item.text,row.get("reply"))
                or row["stops"] and not confirmed):
            row["ok"] = row["effective"] = False
        row.pop("reply",None)
    if any(row["effects"] for row in rows):
        raise ValueError("unexpected effect")
    if observer:
        observer.finish(rows,start)
    return dict(rows=rows,frames=len(frames),received=peer.rx_frames,decoded=peer.decoded_frames,
                during_tts=peer.playback_frames,acks=peer.brake_acks,confirmed=confirmed,
                skew_ms=max(skew),pcm=fingerprint["pcm_sha"],opus=fingerprint["opus_sha"])


async def trial(args):
    if hashlib.sha256(Path(held.__file__).read_bytes().replace(b"\r\n",b"\n")).hexdigest()!=PIN:
        raise ValueError("flow changed")
    start = time.monotonic()
    cfg = settings(args)
    gateway = audit.bian_gateway.Gateway(cfg)
    if gateway.providers.budget.limit or cfg.get("text_input") or not gateway.providers.guard:
        raise ValueError("local synthetic only")
    ready = time.monotonic()-start
    source = audit.Source(args.vits)
    results = []
    async with (TestClient(TestServer(gateway.application("voice"), host="127.0.0.1")) as client,
                audit.status_peer.paired(client,gateway)):
        for sid in held.VOICES:
            for f,items in enumerate(held.FLOWS):
                pcm,offsets = waveform(source,sid,items)
                start,cpu = time.monotonic(),time.process_time()
                r = await measure(client,gateway,cfg,pcm,offsets,items,sid,f)
                r.update(cpu_s=round(time.process_time()-cpu,2),wall_s=round(time.monotonic()-start,2))
                results.append(r)
                print(json.dumps(r),flush=True)
    rows = [r for data in results for r in data["rows"]]
    result = audit.report(rows)
    result.update(ready_s=round(ready,2))
    if sys.platform!="win32":
        import resource
        result["peak_mib"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/
                                   (1048576 if sys.platform=="darwin" else 1024))
    print(json.dumps(result))
    return (any(not (r["ok"] and r["exact"] and r["effective"] and r["raw_address_ok"]) for r in rows)
            or any(not r["confirmed"] or r["received"]!=r["frames"] for r in results))


if __name__=="__main__":
    parser = audit.arguments()
    audit.ctc_options(parser)
    parser.add_argument("--vits",required=True,type=Path)
    args = parser.parse_args()
    if asyncio.run(trial(args)) and args.strict:
        raise SystemExit("continuous quality check failed")
