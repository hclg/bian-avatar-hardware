"""Compare pinned sherpa-onnx reference events, policy and real gateway on the same waveforms."""
import asyncio
import hashlib
import json
from pathlib import Path
import subprocess
import time

import numpy as np
from aiohttp.test_utils import TestClient, TestServer
from detection_eval import audit, cases, Codec, factors, StopPeer, Phrase
from bian_keyword import Search

PUBLIC = "aaef3e6ef9c5301e180e56933fe0983cd2d73e650fe1c529dcd833d4087826a6"
CONTROL = "停车 停下 急停 别动 刹车 停止移动 立即停车 请停车 请别动 快停".split()


def public_samples(folder, ffmpeg):
    # Shtooka Project, Wei Gao and Vion Nicolas. CC BY 2.0 France.
    # Input is limited to these nine reviewed public dictionary pronunciations.
    manifest = Path(__file__).with_name("public_syllables.json").read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(manifest).hexdigest() != PUBLIC or not ffmpeg.is_absolute():
        raise ValueError("need verified manifest and absolute FFmpeg path")
    for label,row in zip("停听挺急别动快下车", json.loads(manifest), strict=True):
        path = folder/row["file"]
        if (not path.is_file() or path.is_symlink() or path.stat().st_size > 50000
                or hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]):
            raise ValueError("missing or mismatched public sample "+row["file"])
        pcm = subprocess.run([ffmpeg,"-nostdin","-v","error","-protocol_whitelist","pipe",
                              "-f","ogg","-i","pipe:0","-ac","1","-ar","16000","-f","s16le","pipe:1"],
                             input=path.read_bytes(),stdout=subprocess.PIPE,timeout=10,check=True).stdout
        yield Phrase(label,"brake" if label=="停" else "ignore","isolated"), pcm


def native(model, data, chunk=None, tail=660, lead=0):
    # Same lifecycle as v1.12.40 python-api-examples/keyword-spotter.py.
    kws = model.engine
    stream = kws.create_stream()
    x = np.frombuffer(data,"<i2").astype(np.float32)/32768
    hits = []

    def drain():
        while kws.is_ready(stream):
            kws.decode_stream(stream)
            key = kws.get_result(stream)
            if key:
                hits.append(key)
                kws.reset_stream(stream)

    if lead:
        stream.accept_waveform(16000,np.zeros(lead*16,dtype=np.float32))
    if chunk:
        for j in range(0,len(x),chunk):
            stream.accept_waveform(16000,x[j:j+chunk])
            drain()
    else:
        stream.accept_waveform(16000,x)
    if tail:
        stream.accept_waveform(16000,np.zeros(tail*16,dtype=np.float32))
    stream.input_finished()
    drain()
    return hits


def guard(model, data, chunk):
    search = Search(model)
    verdict = None
    for offset in range(0,len(data),chunk):
        verdict = search.push(data[offset:offset+chunk])
        if verdict:
            break
    verdict = verdict or search.push(b"")
    return verdict, [[h[0], [round(t*1000) for t in h[1]]] if h else [] for h in search.hits]


def groups(source, args):
    if args.public:
        if not args.ffmpeg:
            raise ValueError("supply --ffmpeg for the optional public control")
        for i,(item,raw) in enumerate(public_samples(args.public,args.ffmpeg),1):
            yield "public",0,[(i,0,item,raw)]
    if args.only_public:
        if not args.public:
            raise ValueError("missing --public")
        return
    for sid in (7,27,12):
        for i,word in enumerate(CONTROL,1):
            yield "control",sid,[(i,0,Phrase(word,"brake","control"),source.audio(word,sid))]
    for sid,_,rows in cases(source,True,False):
        yield "known",sid,rows


def settings(args):
    args.mode = "candidate"
    cfg = audit.settings(args)
    cfg["asr"].update(weak_stop=True, composed_cues=True, timed_stops=True)
    audit.status_peer.enable(cfg)
    return cfg


async def run(args):
    cfg = settings(args)
    gateway = audit.bian_gateway.Gateway(cfg)
    if gateway.providers.budget.limit or cfg.get("text_input") or not gateway.providers.guard:
        raise ValueError("local synthetic benchmark only")
    model = gateway.providers.recognizer.keywords
    vocab = {l.split()[0] for l in (args.wake/"tokens.txt").read_text().splitlines() if l.strip()}
    if any(set(tokens)-vocab for tokens in model.tokens.values()):
        raise ValueError("keyword token outside model vocabulary")
    source = audit.Source(args.vits)
    digest = hashlib.sha256()
    count = 0
    failed = False
    print(json.dumps(dict(keys=len(model.tokens), source_hz=source.engine.sample_rate)),flush=True)
    async with (TestClient(TestServer(gateway.application("voice"), host="127.0.0.1")) as client,
                audit.status_peer.paired(client,gateway)):
        for group,sid,rows in groups(source,args):
            encoder = Codec(cfg["libopus"],60,device=True)
            ws = decoder = None
            try:
                for index,turn,item,raw in rows:
                    if not turn:
                        if ws:
                            await ws.close()
                            decoder.close()
                        ws = StopPeer(await audit.connect(client,gateway,manual="stop-v1",telemetry=index))
                        decoder = Codec(cfg["libopus"],60)
                    packets = list(encoder.encode(raw))
                    data = b"".join(decoder.decode(p) for p in packets)
                    info = audit.describe(raw,packets)
                    if group == "known":
                        for k in ("pcm_sha","opus_sha"):
                            digest.update(bytes.fromhex(info[k]))
                    async with asyncio.timeout(30):
                        row = await factors.collect(ws,gateway,encoder,item,packets)
                    start = time.process_time()
                    ref = native(model,data)
                    frame = native(model,data,960)
                    row["frame_ref"] = frame
                    verdict, hits = guard(model,data,1920)
                    whole = guard(model,data,len(data))
                    row["whole"], row["whole_hits"] = whole
                    row.update(group=group,sid=sid,index=index,frames=len(packets),raw=info["pcm_sha"],
                               encoded=info["opus_sha"],ms=len(data)//32,ref=ref,
                               before=native(model,raw), short_tail=native(model,data,960,0),
                               padded=native(model,data,960,800), lead=native(model,data,960,800,300),
                               verdict=verdict,hits=hits,cpu_ms=round((time.process_time()-start)*1000))
                    print(json.dumps(row,ensure_ascii=False),flush=True)
                    failed |= not (row["exact"] and row["raw_address_ok"] and row["ok"] and row["effective"])
                    count += 1
            finally:
                encoder.close()
                if decoder:
                    decoder.close()
                if ws:
                    await ws.close()
    if not args.only_public:
        lock = json.loads(Path(__file__).with_name("detection_inputs.json").read_text())
        if digest.hexdigest() != lock["fresh-dry"][1]:
            raise ValueError("changed DETECTION inputs")
    if count != (0 if args.only_public else 96)+(9 if args.public else 0):
        raise ValueError("missing cases")
    if args.strict and failed:
        raise SystemExit("native speech quality check failed")


if __name__ == "__main__":
    parser = audit.arguments()
    audit.ctc_options(parser)
    parser.add_argument("--vits", required=True, type=Path)
    parser.add_argument("--public", type=Path)
    parser.add_argument("--ffmpeg", type=Path)
    parser.add_argument("--only-public", action="store_true")
    asyncio.run(run(parser.parse_args()))
