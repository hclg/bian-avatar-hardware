"""Diagnostic only. Same frozen synthetic packets, no microphone, text injection or tool calls."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"server"))
from acoustic_source import Source
from acoustic_pair import REFERENCE, freeze_labels
from addressee_detector import compact, direct_stop, NAME
from bian_media import Segment, Codec
from bian_spot import OpenChinese, Paraformer
from name_cases import VOICES, DIALOGS
from speech_audio import arguments, describe


def split(chunks, manual, fine):
    seg = Segment(fine=fine)
    utterances = []
    discarded = 0
    for chunk in chunks:
        if seg.push(chunk) and not manual:
            captured = seg.flush()
            if captured:
                utterances.append(captured)
            else:
                discarded += 1
    tail = seg.flush()
    if tail:
        utterances.append(tail)
    return utterances, discarded


def probe(args):
    import numpy as np
    freeze_labels()
    if not (args.vits and args.para and args.opus and args.open_zh):
        raise ValueError("need --vits --para --opus --open-zh")
    src = Source(args.vits)
    engine = Paraformer(dict(model=args.para))
    other = OpenChinese(args.open_zh)
    total = Counter()
    rows = {}
    digest = hashlib.sha256()
    for voice in VOICES:
        index = 0
        encoder = Codec(str(args.opus), 60, device=True)
        try:
            for dialog in DIALOGS:
                codec = Codec(str(args.opus), 60)
                try:
                    for case in dialog:
                        index += 1
                        raw = src.audio(case.text, voice)
                        packets = list(encoder.encode(raw))
                        signature = describe(raw, packets)
                        for k in ("pcm_sha", "opus_sha"):
                            digest.update(bytes.fromhex(signature[k]))
                        chunks = [codec.decode(p) for p in packets]
                        wire = b"".join(chunks)
                        data = dict(pcm=[raw], wire=[wire])
                        row = dict(frames=len(chunks))
                        for label in ("base", "fine"):
                            clips, discard = split(chunks, case.manual, label=="fine")
                            row[label+"_segments"] = len(clips)
                            row[label+"_discard"] = discard
                            row[label+"_shortened"] = sum(map(len, clips)) < len(wire)
                            data[label] = clips
                        # Evaluate full emissions individually. Never concatenate disjoint turns.
                        memo = {}
                        for stage, clips in data.items():
                            for clip in clips:
                                if clip not in memo:
                                    x = np.frombuffer(clip, dtype="<i2").astype(np.float32)/32768
                                    decoded = other.decode(clip)
                                    memo[clip] = (engine.decode(x), decoded.get("text", ""),
                                                  other.confident(decoded) and other.covers(decoded, clip))
                            for j, name in enumerate(("primary", "open")):
                                key = stage+"_"+name
                                texts = [memo[x][j] for x in clips]
                                row[key+"_exact"] = len(texts)==1 and compact(texts[0])==compact(case.text)
                                row[key+"_name"] = bool(len(texts)==1 and NAME.match(compact(texts[0])))
                                row[key+"_stop"] = any(direct_stop(v) for v in texts)
                                if case.goal == "brake":
                                    total[key+"_hits"] += row[key+"_stop"]
                                else:
                                    total[key+"_false"] += row[key+"_stop"]
                                total[key+"_exact"] += row[key+"_exact"]
                            row[stage+"_accepted"] = bool(len(clips)==1 and memo[clips[0]][2])
                        rows[f"{voice}/{index}"] = row
                finally:
                    codec.close()
        finally:
            encoder.close()
    if digest.hexdigest()!=REFERENCE["names"][0]:
        raise ValueError("different PCM or Opus batch")
    print(json.dumps(dict(n=len(rows), inputs=digest.hexdigest(), totals=total, rows=rows)))


if __name__ == "__main__":
    parser = arguments()
    parser.add_argument("--vits", type=Path)
    parser.add_argument("--open-zh", type=Path)
    try:
        probe(parser.parse_args())
    except (RuntimeError, OSError, ImportError, ValueError) as error:
        parser.error(str(error))
