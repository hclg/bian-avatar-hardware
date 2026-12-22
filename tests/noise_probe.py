"""Fixed development diagnostics only. Never route candidates or load input audio files."""
import argparse
import hashlib
import json
from pathlib import Path
import time

import numpy as np
from detection_eval import audit, Codec, factors, signal, pcm, NAME, compact
from bian_keyword import Search
from bian_spot import Paraformer
from addressee_detector import direct_stop, spoken_cue


def suppress(x):
    """One stationary noise experiment. Estimate a floor from this utterance only."""
    hop = 160
    padded = np.pad(x, (hop,2*hop-len(x)%hop))
    window = np.sqrt(np.hanning(2*hop))
    frames = np.lib.stride_tricks.sliding_window_view(padded, 2*hop)[::hop]
    spectrum = np.fft.rfft(frames*window)
    power = abs(spectrum)**2
    floor = np.quantile(power,.20,axis=0)
    gain = np.maximum(.1, 1.-floor/np.maximum(power,1.))
    restored = np.fft.irfft(gain*spectrum)*window
    out = np.zeros_like(padded)
    for i, frame in enumerate(restored):
        out[i*hop:i*hop+2*hop] += frame
    return out[hop:hop+len(x)]


def spot(model, waveform):
    search = Search(model.keywords)
    for j in range(0,len(waveform),1920):
        result = search.push(waveform[j:j+1920])
        if result:
            return result
    return search.push(b"")


def check(model, waveform, item):
    x = signal(waveform).astype(np.float32)/32768
    name = NAME.match(compact(item.text)) if item.goal != "ignore" else None
    out = dict(kws=spot(model, waveform), brake=item.goal=="brake", named=bool(name))
    for speed in (1.,1.18):
        text = model.decode(x,speed)
        heard = NAME.match(compact(text))
        out[str(speed)] = dict(stop=direct_stop(text) or spoken_cue(text)=="stop",
                              name_hit=bool(name and heard and name[0]==heard[0]),
                              exact=compact(item.text)==compact(text))
    return out


def trial(model, source, opus, mode):
    digest = hashlib.sha256()
    records = []
    started = time.process_time()
    for sid, ref, cases in factors.corpus(source, False):
        encoder = Codec(opus,60,device=True)
        decoder = None
        try:
            for index, turn, item, raw in cases:
                if not turn:
                    if decoder:
                        decoder.close()
                    decoder = Codec(opus,60)
                data = factors.mix(raw,ref,mode)
                packets = list(encoder.encode(data))
                desc = audit.describe(data,packets)
                for k in ("pcm_sha","opus_sha"):
                    digest.update(bytes.fromhex(desc[k]))
                heard = b"".join(decoder.decode(packet) for packet in packets)
                # Match packet duration without consulting expected text, audio ID or noise generator.
                base = data.ljust(len(heard),b"\0")
                records.append(dict(sid=sid,index=index, pcm=check(model,base,item),
                        opus=check(model,heard,item), filtered=check(model,pcm(suppress(signal(heard))),item)))
        finally:
            encoder.close()
            if decoder:
                decoder.close()
    lock = json.loads(Path(__file__).with_name("factor_inputs.json").read_text())["old"]
    if digest.hexdigest() != lock["inputs"][mode]:
        raise ValueError("input mismatch")
    print(json.dumps(dict(mode=mode,rows=records,cpu_s=round(time.process_time()-started,2))),flush=True)


def control(model, source, opus):
    # Development only. Is the stop-only decoder capable of a positive?
    keys = "停车 停下 急停 别动 刹车 停止移动 立即停车 请停车 请别动 快停".split()
    hits = []
    for sid in (7,27,12):
        for phrase in keys:
            encoder, decoder = Codec(opus,60,device=True), Codec(opus,60)
            try:
                audio = b"".join(decoder.decode(p) for p in encoder.encode(source.audio(phrase,sid)))
                hits.append(spot(model,audio))
            finally:
                encoder.close()
                decoder.close()
    print(json.dumps(dict(mode="control", cases=len(hits), hits=hits.count("stop"), reasons=hits)))
    if "stop" not in hits:
        raise ValueError("no positive control")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for arg in ("para","wake","vits","opus"):
        parser.add_argument("--"+arg, required=True)
    args = parser.parse_args()
    model = Paraformer(dict(engine="paraformer-small", model=args.para, wake_model=args.wake,
                            stop_guard=True, acoustic_v2=True, timed_stops=True))
    source = audit.Source(Path(args.vits))
    for mode in ("dry","noise","stress"):
        trial(model,source,args.opus,mode)
    control(model,source,args.opus)
