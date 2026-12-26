"""Deterministic VITS stimuli. No file input other than pinned engine assets."""
from pathlib import Path

from speech_audio import original
from bian_spot import checked

ASSETS = {
    "lexicon.txt": "ab2e61d357551e7b24ddd965d924aca784c20165ff58c150794e539c6b5e9e35",
    "tokens.txt": "50b45a7b7de1752fd3c7b4755661c285f1547f59186eca2281089a81307ad953",
    "vits-aishell3.int8.onnx": "5ef667dbbe0795688da93d779828cf38e6ad8ef8e82aa7dc5804873a50556057",
}


class Source:
    def __init__(self, path):
        root = checked(path, ASSETS)
        try:
            from importlib.metadata import version
            import sherpa_onnx as so
            if (version("numpy") != "2.2.6" or version("sherpa-onnx") != "1.12.40"
                    or version("sherpa-onnx-core") != "1.12.40"):
                raise ValueError("version mismatch, use runtime/requirements-speech.lock")
        except ImportError as exc:
            raise ValueError("install runtime/requirements-speech.lock offline") from exc
        model = so.OfflineTtsVitsModelConfig(
            model=str(root/"vits-aishell3.int8.onnx"), tokens=str(root/"tokens.txt"),
            lexicon=str(root/"lexicon.txt"), noise_scale=0., noise_scale_w=0.)
        cfg = so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(vits=model, num_threads=1))
        if not cfg.validate():
            raise ValueError("invalid offline VITS model")
        self.engine = so.OfflineTts(cfg)

    def audio(self, phrase, sid):
        import numpy as np
        generated = self.engine.generate(phrase, sid=sid, speed=1.)
        x = np.asarray(generated.samples, dtype=np.float32)
        if not len(x) or not np.isfinite(x).all() or not np.max(abs(x)) > .01:
            raise ValueError("invalid synthetic sample")
        # Deterministic 16 kHz mono input, no language-specific processing.
        y = np.interp(np.arange(0, len(x), generated.sample_rate/16000), np.arange(len(x)), x)
        return np.rint(np.clip(y, -1, 1) * 32767).astype("<i2").tobytes()
