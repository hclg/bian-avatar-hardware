"""Separate CPU-only reference, using float weights of the same model. Cannot control a device."""
import argparse
import hashlib
import json
from pathlib import Path
import time
from types import SimpleNamespace

from native_probe import audit, Codec, groups, native, guard
from bian_keyword import Keywords
from bian_spot import SUFFIX, KWS, checked

FLOAT = {part+SUFFIX.replace(".int8",""):digest for part,digest in (
    ("encoder","24af8573b2425ee2e707d57653d4697a31fdf3a6528fef6e8dc9452d28dc9750"),
    ("decoder","bb3d8640cc6a495088707173bc1707a8a4ffe014594fc9adcba8389e27d0339f"),
    ("joiner","d990f5b67ae9d740048709f5d5f3e777af442061896a8322d5c3ab3ec480f3cb"))}


def spotter(so, wake, folder, hashes):
    checked(folder,hashes)
    return Keywords(so,dict(tokens=str(wake/"tokens.txt"),num_threads=2,
                            **{n.split("-")[0]:str(folder/n) for n in hashes if n.endswith(".onnx")}))


def run(args):
    source = audit.Source(args.vits)
    import sherpa_onnx as so
    quant = spotter(so,args.wake,args.wake,KWS)
    model = spotter(so,args.wake,args.fp,FLOAT)
    for group,sid,rows in groups(source,SimpleNamespace(public=args.public,ffmpeg=args.ffmpeg,only_public=False)):
        encoder = Codec(str(args.opus),60,device=True)
        decoder = None
        try:
            for index,turn,item,raw in rows:
                if not turn:
                    if decoder:
                        decoder.close()
                    decoder = Codec(str(args.opus),60)
                packets = list(encoder.encode(raw))
                heard = b"".join(decoder.decode(packet) for packet in packets)
                start = time.process_time()
                event = native(model,heard)
                cpu = round(1000*(time.process_time()-start),2)
                branch,hits = guard(model,heard,1920)
                print(json.dumps(dict(group=group,sid=sid,index=index,brake=item.goal=="brake",
                        digest=hashlib.sha256(heard).hexdigest(),raw=hashlib.sha256(raw).hexdigest(),
                        encoded=audit.describe(raw,packets)["opus_sha"],cpu_ms=cpu,ref=event,
                        frame=native(model,heard,960),policy=branch,quant=native(quant,heard),
                        whole=guard(model,heard,len(heard))[0]),ensure_ascii=False),flush=True)
        finally:
            encoder.close()
            if decoder:
                decoder.close()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    for name in ("vits","fp","wake","opus","public","ffmpeg"):
        parser.add_argument("--"+name,type=Path,required=name not in ("public","ffmpeg"))
    run(parser.parse_args())
