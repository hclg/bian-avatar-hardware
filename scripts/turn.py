"""Local-only end-of-turn score. No recording, network, transcription or actions."""
from pathlib import Path
import socketserver
import numpy as np
import onnxruntime as ort
from transformers import WhisperFeatureExtractor


class Endpoint:
    def __init__(self):
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = opts.inter_op_num_threads = 1
        self.model = ort.InferenceSession(str(Path(__file__).with_name("turn.onnx")),
                                          sess_options=opts, providers=["CPUExecutionProvider"])
        self.features = WhisperFeatureExtractor(chunk_length=8)

    def score(self, pcm):
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        padded = np.pad(audio, (128000-len(audio), 0))
        features = self.features(padded, sampling_rate=16000, return_tensors="np",
                                 padding="max_length", max_length=128000,
                                 truncation=True, do_normalize=True)
        probability = self.model.run(None, {"input_features": features.input_features})[0].item()
        if not 0 <= probability <= 1:
            raise ValueError("invalid score")
        return round(probability * 100)


if __name__ == "__main__":
    engine = Endpoint()

    class Request(socketserver.StreamRequestHandler):
        timeout = 1

        def handle(self):
            try:
                data = self.rfile.read(256001)
                if 12800 <= len(data) <= 256000 and len(data) % 2 == 0:
                    self.wfile.write(bytes([engine.score(data)]))
            except Exception:
                return

    with socketserver.UnixStreamServer("/run/bian-turn/score.sock", Request) as server:
        server.serve_forever()
