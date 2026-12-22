"""Optional Vosk 0.3.45 native streaming recognizer, no network or shared voice state."""

import asyncio
import ctypes as c
import json
import os
from pathlib import Path


class PendingSpeech:
    """One bounded Segment, decoded in order without stalling the WS control reader."""

    def __init__(self, model, trace=None, first=0):
        self.trace, self.first = trace, first
        self.native_cancel = None
        # At most 15 seconds with the shortest supported frame, and a final sentinel.
        self.greeting = self.brake = False
        self.readback = ""
        self.frames = asyncio.Queue(maxsize=1501)
        self.worker = asyncio.create_task(self._decode(model))
        self.worker.add_done_callback(lambda job: None if job.cancelled() else job.exception())

    def feed(self, pcm):
        self.frames.put_nowait(pcm)

    async def _decode(self, model):
        from bian_worker import Lane
        if isinstance(model,Lane):
            if model.streaming:
                text,self.greeting,self.brake,self.readback = await model.infer(self.frames)
                return text
            frames = []
            size = 0
            while (pcm := await self.frames.get()) is not None:
                size += len(pcm)
                if size>480000 or len(frames)>=1500:
                    raise ValueError("local ASR over 15 seconds")
                frames.append(pcm)
            text,self.greeting,self.brake,self.readback = await model.infer(frames)
            return text
        stream = await asyncio.to_thread(model.stream)
        from bian_spot import Buffered
        if isinstance(stream,Buffered):
            self.native_cancel = stream.cancelled
            stream.trace,stream.first = self.trace,self.first
        while (pcm := await self.frames.get()) is not None:
            await asyncio.to_thread(stream.feed, pcm)
        text = await asyncio.to_thread(stream.finish)
        self.greeting = getattr(stream, "greeting", False) is True
        self.brake = getattr(stream, "brake", False) is True
        self.readback = getattr(stream, "readback", "")
        return text

    async def finish(self):
        self.frames.put_nowait(None)
        return await self.worker

    def cancel(self):
        if self.native_cancel is not None:
            self.native_cancel.set()
        self.worker.cancel()


class Vosk:
    def __init__(self, cfg):
        lib_path, model_path = Path(cfg["library"]), Path(cfg["model"])
        if (
            not lib_path.is_absolute()
            or not model_path.is_absolute()
            or not (model_path / "am/final.mdl").is_file()
        ):
            raise ValueError("invalid offline ASR asset")
        self.lib = lib = c.CDLL(str(lib_path))
        ptr, text = c.c_void_p, c.c_char_p
        for name, result, args in (
            ("set_log_level", None, [c.c_int]),
            ("model_new", ptr, [text]),
            ("model_free", None, [ptr]),
            ("recognizer_new", ptr, [ptr, c.c_float]),
            ("recognizer_free", None, [ptr]),
            ("recognizer_accept_waveform", c.c_int, [ptr, text, c.c_int]),
            ("recognizer_result", text, [ptr]),
            ("recognizer_final_result", text, [ptr]),
        ):
            func = getattr(lib, "vosk_" + name)
            func.restype, func.argtypes = result, args
        lib.vosk_set_log_level(-1)
        self.model = lib.vosk_model_new(os.fsencode(model_path))
        if not self.model:
            raise RuntimeError("cannot load offline ASR model")

    def __del__(self):
        if getattr(self, "model", None):
            self.lib.vosk_model_free(self.model)

    def stream(self):
        return Stream(self)


class Stream:
    """One utterance. Only finalized text is actionable."""

    def __init__(self, model):
        self.model = model
        self.state = model.lib.vosk_recognizer_new(model.model, 16000.0)
        if not self.state:
            raise RuntimeError("cannot start ASR")
        self.parts = []

    def feed(self, pcm):
        lib = self.model.lib
        status = lib.vosk_recognizer_accept_waveform(self.state, pcm, len(pcm))
        if status < 0:
            raise ValueError("recognition failed")
        if status:
            self.parts.append(json.loads(lib.vosk_recognizer_result(self.state))["text"])

    def finish(self):
        self.parts.append(json.loads(self.model.lib.vosk_recognizer_final_result(self.state))["text"])
        return "".join(self.parts).strip()

    def __del__(self):
        if getattr(self, "state", None):
            self.model.lib.vosk_recognizer_free(self.state)
