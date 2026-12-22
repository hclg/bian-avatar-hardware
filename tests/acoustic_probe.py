"""Offline ablations on fixed synthetic input. No gateway, action, recording or transcript export."""
import asyncio
from collections import Counter
import hashlib
import json
from pathlib import Path

from acoustic_eval import settings, ctc_options
from acoustic_cases import DEV, DEV_IDS, TEST, TEST_IDS
from acoustic_source import Source
from speech_audio import arguments, describe, samples
from speech_cases import GROUPS
from addressee_detector import direct_stop
from bian_acoustic import decisive, PHRASES
from bian_media import Segment, Codec
from bian_providers import Providers


def stages(recognizer, guard, pcm, chunks, manual):
    import numpy as np
    def vector(data):
        return np.frombuffer(data, dtype="<i2").astype(np.float32)/32768

    segment = Segment()
    for chunk in chunks:
        if segment.push(chunk) and not manual:
            break
    rx = segment.flush()
    result = dict(raw=direct_stop(recognizer.decode(vector(pcm))),
                  opus=direct_stop(recognizer.decode(vector(b"".join(chunks)))),
                  no_segment=not rx, shortened=len(rx) < sum(map(len, chunks)))
    if not rx:
        return result
    x = vector(rx)
    if recognizer.names:
        from bian_status import candidate
        from addressee_detector import NAME
        value = recognizer.decode(x)
        raw, wire = recognizer.decode(vector(pcm)), recognizer.decode(vector(b"".join(chunks)))
        result.update(raw_name=bool(NAME.match(raw)), wire_name=bool(NAME.match(wire)),
                      primary_name=bool(NAME.match(value)), codec_changed=raw != wire,
                      vad_changed=wire != value, suffix=bool(candidate(value)),
                      keyword=bool(recognizer.names.keyword(x, 0)),
                      repeat=bool(recognizer.names.keyword(x, 4800)),
                      acoustic=recognizer.names.match(rx))
    result.update(primary=direct_stop(recognizer.decode(x)),
                  natural=any(direct_stop(recognizer.decode(x, 1., pad)) for pad in (0, 1280)),
                  spectral=guard.detect(rx) == "stop")
    for key, engine in recognizer.competitors.items():
        result[key] = engine.detect(rx) == "stop"
        result[key+"_full"] = engine.cue(engine.decode(rx, trim=False)) == "stop"
        result[key+"_pcm"] = engine.cue(engine.decode(pcm, trim=False)) == "stop"
    # Separate full-segment pinyin diagnostic. The live stream has a different
    # boundary and cannot take credit for these offline, padded predictions.
    engine = recognizer.online
    stream = engine.create_stream()
    voiced = []
    for i in range(0, len(x), 960):
        part = x[i:i+960]
        if np.mean(part*part) >= (450/32768)**2:
            voiced.append(i)
        stream.accept_waveform(16000, part)
        while engine.is_ready(stream):
            engine.decode_stream(stream)
    stream.accept_waveform(16000, np.zeros(8000, dtype=np.float32))
    stream.input_finished()
    while engine.is_ready(stream):
        engine.decode_stream(stream)
    decoded = json.loads(engine.get_result_as_json_string(stream))
    result.update(pinyin=decoded.get("text") in PHRASES,
                  confident=bool(voiced) and decisive(decoded, voiced[0]/16000,
                                                       min(len(x), voiced[-1]+960)/16000))
    return result


async def probe(args):
    args.mode = "candidate"
    cfg = settings(args)
    engines = Providers(cfg)
    if args.phase == "regression":
        groups = GROUPS
        source = None
    else:
        if not args.vits:
            raise ValueError("need --vits")
        source = Source(args.vits)
        ids, cases = (DEV_IDS, DEV) if args.phase == "development" else (TEST_IDS, TEST)
        if args.phase == "held":
            from uplink_cases import SPEAKERS, HELD
            ids, cases = SPEAKERS, HELD
        groups = {str(i): cases for i in ids}
    digest = hashlib.sha256()
    counts = {"brake": Counter(), "other": Counter()}
    observations = {}
    for group, cases in groups.items():
        device = Codec(cfg["libopus"], 60, device=True)
        codec = None
        try:
            for i, sample in enumerate(cases):
                if group != "original" or i != 1:
                    if codec:
                        codec.close()
                    codec = Codec(cfg["libopus"], 60)
                pcm = (source.audio(sample.text, int(group)) if source else
                       await samples(engines, sample, group, i))
                packets = list(device.encode(pcm))
                audio = describe(pcm, packets)
                for key in ("pcm_sha", "opus_sha"):
                    digest.update(bytes.fromhex(audio[key]))
                result = stages(engines.recognizer, engines.guard, pcm,
                                [codec.decode(p) for p in packets], sample.manual)
                # Check whether encoder history changes the primary outcome, without
                # disturbing the shared encoder or the digest for the reference cohort.
                if engines.recognizer.competitors:
                    fresh = Codec(cfg["libopus"], 60, device=True)
                    receiver = Codec(cfg["libopus"], 60)
                    try:
                        import numpy as np
                        raw = b"".join(receiver.decode(p) for p in fresh.encode(pcm))
                        x = np.frombuffer(raw, dtype="<i2").astype(np.float32)/32768
                        result["reset"] = direct_stop(engines.recognizer.decode(x))
                    finally:
                        fresh.close()
                        receiver.close()
                brake = sample.goal == "brake"
                counts["brake" if brake else "other"].update(n=1, **result)
                if brake or any(result.values()):
                    observations[f"{group}/{i+1}"] = [k for k, v in result.items() if v]
        finally:
            device.close()
            if codec:
                codec.close()
    print(json.dumps(dict(phase=args.phase, inputs=digest.hexdigest(), groups=counts,
                          observations=observations)))


if __name__ == "__main__":
    parser = arguments()
    ctc_options(parser)
    parser.add_argument("--phase", required=True, choices=("regression", "development", "blind", "held"))
    parser.add_argument("--vits", type=Path)
    try:
        asyncio.run(probe(parser.parse_args()))
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))
