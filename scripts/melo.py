"""Local single-utterance Mandarin synthesizer for the V5 binary/WAV adapter."""
import argparse
import io
from pathlib import Path
import sys
import wave

import numpy as np
import sherpa_onnx as so


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True, type=Path)
    args = parser.parse_args()
    root = args.model.parent
    vits = so.OfflineTtsVitsModelConfig(
        model=str(args.model), lexicon=str(root / "lexicon.txt"),
        tokens=str(root / "tokens.txt"), noise_scale=0.55, noise_scale_w=0.65)
    config = so.OfflineTtsConfig(
        model=so.OfflineTtsModelConfig(vits=vits, num_threads=2),
        rule_fsts=",".join(str(root / (name + ".fst")) for name in ("phone", "date", "number")),
        max_num_sentences=1)
    tts = so.OfflineTts(config)
    import socketserver

    class Handler(socketserver.StreamRequestHandler):
        timeout = 4

        def handle(self):
            try:
                text = self.rfile.read(2049).decode().strip()
                if 0 < len(text) <= 512:
                    self.wfile.write(synthesize(tts, text))
            except Exception:
                # No utterances or exception details in the journal.
                return

    with socketserver.UnixStreamServer("/run/bian-melo/voice.sock", Handler) as server:
        server.serve_forever()


def synthesize(tts, text):
    audio = tts.generate(text, sid=0, speed=1.02)
    samples = np.asarray(audio.samples, dtype=np.float32)
    peak = np.max(np.abs(samples))
    if not 0.001 < peak < 10 or len(samples) > audio.sample_rate * 30:
        raise ValueError("invalid speech")
    pcm = (samples * min(16000 / peak, 220000)).astype("<i2")
    data = io.BytesIO()
    with wave.open(data, "wb") as stream:
        stream.setparams((1, 2, audio.sample_rate, 0, "NONE", ""))
        stream.writeframes(pcm.tobytes())
    return data.getvalue()


if __name__ == "__main__":
    main()
