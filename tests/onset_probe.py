"""Compare delayed digital starts. Endpoints come from Segment, not the annotations."""
import argparse
import asyncio
from collections import Counter
import hashlib
import json
from pathlib import Path

from native_probe import CONTROL, Codec, audit
from decoder_reference import KWS, spotter
from bian_media import Segment
from bian_keyword import Window

NEGATIVE = ("听一下", "电视说停车", "不要停车", "挺好", "客厅")


async def window(library, model, signal):
    enc = Codec(library,60,device=True)
    dec = Codec(library,60)
    search = Window(model)
    segment = Segment(fine=True,weak_stop=True)
    try:
        frames = list(enc.encode(signal))
        for packet in frames:
            data = dec.decode(packet)
            search.feed(data)
            if segment.push(data):
                break
        else:
            search.job.cancel()
            await asyncio.gather(search.job,return_exceptions=True)
            return "no_endpoint",frames
        search.feed(b"")
        result, = await asyncio.gather(search.job,return_exceptions=True)
        if isinstance(result,asyncio.CancelledError):
            return "cancelled",frames
        if isinstance(result,BaseException):
            raise result
        return result,frames
    finally:
        enc.close()
        dec.close()


async def run(args):
    import sherpa_onnx as so
    source = audit.Source(args.vits)
    model = spotter(so,args.wake,args.wake,KWS)
    counts = {ms:[Counter(),Counter()] for ms in (0,270,3160)}
    digest = hashlib.sha256()
    for sid in (7,27,12):
        for i,word in enumerate((*CONTROL,*NEGATIVE)):
            raw = source.audio(word,sid)
            for ms,group in counts.items():
                signal = bytes(ms*32)+raw+bytes(500*32)
                verdict,frames = await window(str(args.opus),model,signal)
                info = audit.describe(signal,frames)
                for key in ("pcm_sha","opus_sha"):
                    digest.update(bytes.fromhex(info[key]))
                group[int(i>=len(CONTROL))][verdict] += 1
    lock = json.loads(Path(__file__).with_name("flow_inputs.json").read_text())
    if digest.hexdigest()!=lock["onset"]:
        raise ValueError("onset inputs changed")
    print(json.dumps(dict(digest=digest.hexdigest(),positive_negative=counts)))
    if args.strict and any(pos["stop"]!=30 or neg["stop"] for pos,neg in counts.values()):
        raise SystemExit("onset quality check failed")


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    for name in ("opus","vits","wake"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--strict",action="store_true")
    asyncio.run(run(parser.parse_args()))
