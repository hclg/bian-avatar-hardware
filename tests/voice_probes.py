"""Ablate the original ten before routing. Never install n-best strings as commands."""
import asyncio
import ctypes as c
import json
from array import array

from speech_cases import ORIGINAL
from speech_audio import arguments, configured, describe, samples
from bian_providers import Providers
from bian_media import Codec, Segment


def decode(engine, pcm, nbest=False):
    stream = engine.stream()
    if nbest:
        lib = engine.lib
        f = lib.vosk_recognizer_set_max_alternatives
        f.argtypes, f.restype = [c.c_void_p, c.c_int], None
        f(stream.state, 6)
        for i in range(0, len(pcm), 1920):
            frame = pcm[i:i+1920]
            if lib.vosk_recognizer_accept_waveform(stream.state, frame, len(frame)) < 0:
                raise RuntimeError("Vosk failed")
        return [r["text"] for r in json.loads(lib.vosk_recognizer_final_result(stream.state))["alternatives"]]
    for i in range(0, len(pcm), 1920):
        stream.feed(pcm[i:i+1920])
    return stream.finish()


async def probe(cfg):
    tts = Providers(cfg)
    engine = tts.recognizer
    encoder = Codec(cfg["libopus"], 60, device=True)
    decoder = None
    try:
        for i, case in enumerate(ORIGINAL):
            if i != 1:
                if decoder:
                    decoder.close()
                decoder = Codec(cfg["libopus"], 60)
            pcm = await samples(tts, case, "original", i)
            packets = list(encoder.encode(pcm))
            info = describe(pcm, packets)
            decoded = [decoder.decode(p) for p in packets]
            segment, cuts = Segment(), []
            for n, frame in enumerate(decoded, 1):
                if segment.push(frame) and not case.manual:
                    cuts.append(n)
                    break
            info.update(cuts=cuts, voiced=segment.voice_ms)
            sent = segment.flush()
            full = b"".join(decoded)
            quiet = array("h", (v//2 for v in array("h", full))).tobytes()
            info.update(text=case.text, decoded_ms=len(full)//32, sent_ms=len(sent)//32,
                        pcm=decode(engine, pcm), opus=decode(engine, full),
                        vad=decode(engine, sent), half=decode(engine, quiet))
            if cfg["asr"]["engine"] == "vosk":
                info["nbest"] = decode(engine, sent, True)
            print(json.dumps(info, ensure_ascii=False), flush=True)
    finally:
        encoder.close()
        if decoder:
            decoder.close()


if __name__ == "__main__":
    parser = arguments()
    try:
        asyncio.run(probe(configured(parser.parse_args())))
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))
