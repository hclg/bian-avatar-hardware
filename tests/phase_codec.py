"""10 ms synthetic source blocks, 60 ms packet boundaries. No audio I/O or sleeps."""
import argparse
import json
from pathlib import Path
from time import monotonic_ns

from flow_eval import waveform,held,Codec,audit
from flow_compare import digest
import phase_cases


def probe(library,pcm,stats):
    device = Codec(library,60,device=True)
    decoder = Codec(library,60)
    packets = []
    pending = bytearray()
    try:
        for i in range(0,len(pcm),320):
            t = monotonic_ns()
            pending.extend(pcm[i:i+320])
            stats["copy_us"].append((monotonic_ns()-t)/1000)
            if len(pending)==1920 or i+320>=len(pcm):
                t = monotonic_ns()
                packet, = device.encode(bytes(pending))
                stats["packet_us"].append((monotonic_ns()-t)/1000)
                packets.append(packet)
                pending.clear()
                t = monotonic_ns()
                if len(decoder.decode(packet))!=1920:
                    raise ValueError("lost PCM samples")
                stats["decode_us"].append((monotonic_ns()-t)/1000)
        row = audit.describe(pcm,packets)
        return dict(pcm=row["pcm_sha"],opus=row["opus_sha"])
    finally:
        device.close()
        decoder.close()


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--opus",type=Path,required=True)
    p.add_argument("--vits",type=Path,required=True)
    args = p.parse_args()
    source = audit.Source(args.vits)
    for name,bank in (("flow",held),("phase",phase_cases)):
        stats = dict(copy_us=[],packet_us=[],decode_us=[])
        trials = []
        for sid in bank.VOICES:
            for items in bank.FLOWS:
                pcm,_ = waveform(source,sid,items,bank)
                trials.append(probe(str(args.opus),pcm,stats))
        digest(name,trials,("pcm","opus"))
        print(json.dumps(dict(group=name,**{k:audit.distribution(v) for k,v in stats.items()})),flush=True)
