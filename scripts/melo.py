"""Local single-utterance Mandarin synthesizer for the V5 binary/WAV adapter."""
import argparse
import io
from pathlib import Path
import sys
import wave

import numpy as np
import sherpa_onnx as so


def load_model(model):
    root = model.parent
    return make_engine(model, root)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True, type=Path)
    args = parser.parse_args()
    tts = load_model(args.model)
    serve(tts)


def make_engine(model, root):
    vits = so.OfflineTtsVitsModelConfig(
        model=str(model), lexicon=str(root / "lexicon.txt"),
        tokens=str(root / "tokens.txt"), noise_scale=0.55, noise_scale_w=0.65)
    config = so.OfflineTtsConfig(
        model=so.OfflineTtsModelConfig(vits=vits, num_threads=2),
        rule_fsts=",".join(str(root / (name + ".fst")) for name in ("phone", "date", "number")),
        max_num_sentences=1)
    return so.OfflineTts(config)


def serve(tts):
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


def render24(samples, rate):
    # Windowed sinc with 80 fractional phases for 44.1 -> 24 kHz.
    if rate != 44100:
        raise ValueError("expected Melo 44.1 kHz")
    taps = np.arange(-32, 33)
    offset = taps - np.arange(80)[:, None] / 80
    kernel = np.sinc(offset * (21400 / rate)) * np.kaiser(65, 7)
    kernel = (kernel / kernel.sum(axis=1, keepdims=True)).astype(np.float32)
    views = np.lib.stride_tricks.sliding_window_view(np.pad(samples, 32), 65)
    out = np.empty(len(samples) * 80 // 147, np.float32)
    for i in range(80):
        start = i * 147 // 80
        target = out[i::80]
        target[:] = np.einsum("ij,j->i", views[start::147][:len(target)], kernel[i * 147 % 80])
    peak = np.max(np.abs(out))
    # Bound gain and keep headroom for the codec and small speaker.
    gain = min(16500 / peak, 2700 / max(1e-5, np.sqrt(np.mean(out * out))), 220000)
    return (out * gain).astype("<i2")


def synthesize(tts, text):
    audio = tts.generate(text, sid=0, speed=0.98)
    samples = np.asarray(audio.samples, dtype=np.float32)
    peak = np.max(np.abs(samples))
    if not 0.001 < peak < 10 or len(samples) > audio.sample_rate * 30:
        raise ValueError("invalid speech")
    pcm = render24(samples, audio.sample_rate)
    data = io.BytesIO()
    with wave.open(data, "wb") as stream:
        stream.setparams((1, 2, 24000, 0, "NONE", ""))
        stream.writeframes(pcm.tobytes())
    return data.getvalue()


if __name__ == "__main__":
    main()
