"""ESP32 Opus packets, mono PCM16LE and bounded utterance segmentation."""

import ctypes as c
import ctypes.util
import io
import math
import struct
import sys
import wave
from array import array


def frame(version, payload, timestamp=0):
    if version == 2:
        return struct.pack("!HHIII", 2, 0, 0, timestamp, len(payload)) + payload
    if version == 3:
        return struct.pack("!BBH", 0, 0, len(payload)) + payload
    if version == 1:
        return payload
    raise ValueError("unsupported protocol")


def unframe(version, packet):
    if version == 2 and len(packet) >= 16:
        v, kind, _, _, size = struct.unpack_from("!HHIII", packet)
        if v != 2 or kind or size != len(packet) - 16:
            raise ValueError("invalid v2 audio")
        packet = packet[16:]
    elif version == 3 and len(packet) >= 4:
        kind, _, size = struct.unpack_from("!BBH", packet)
        if kind or size != len(packet) - 4:
            raise ValueError("invalid v3 audio")
        packet = packet[4:]
    elif version != 1:
        raise ValueError("short packet")
    if not 0 < len(packet) <= 1500:
        raise ValueError("bad size")
    return packet


def wav(pcm, rate=16000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams((1, 2, rate, 0, "NONE", ""))
        w.writeframes(pcm)
    return buf.getvalue()


def mono24(data):
    with wave.open(io.BytesIO(data), "rb") as w:
        rate = w.getframerate()
        if not (w.getnchannels() == 1 and w.getsampwidth() == 2 and 8000 <= rate <= 48000):
            raise ValueError("expected 16-bit mono WAV")
        samples = array("h", w.readframes(rate * 31))
    if not 0 < len(samples) <= rate * 30:
        raise ValueError("invalid speech length")
    if rate == 24000:
        return samples.tobytes()
    resampled = array("h")
    for i in range(len(samples) * 24000 // rate):
        pos, rem = divmod(i * rate, 24000)
        a, b = samples[pos], samples[min(pos + 1, len(samples) - 1)]
        resampled.append(a + (b - a) * rem // 24000)
    return resampled.tobytes()


class Codec:
    def __init__(self, library, duration, *, device=False):
        if duration not in (10, 20, 40, 60) or sys.byteorder != "little":
            raise ValueError("unsupported format")
        path = library or ctypes.util.find_library("opus")
        if not path:
            raise RuntimeError("libopus unavailable")
        self.lib = lib = c.CDLL(path)
        self.duration = duration
        ptr, num = c.c_void_p, c.c_int
        lib.opus_decoder_create.argtypes = [num, num, c.POINTER(num)]
        lib.opus_encoder_create.argtypes = [num, num, num, c.POINTER(num)]
        lib.opus_decoder_create.restype = lib.opus_encoder_create.restype = ptr
        lib.opus_encode.argtypes = [ptr, ptr, num, ptr, num]
        lib.opus_decode.argtypes = [ptr, ptr, num, ptr, num, num]
        for destroy in (lib.opus_encoder_destroy, lib.opus_decoder_destroy):
            destroy.argtypes, destroy.restype = [ptr], None
        err = num()
        self.rx, self.tx = (24, 16) if device else (16, 24)
        self.dec = lib.opus_decoder_create(self.rx * 1000, 1, c.byref(err))
        self.enc = lib.opus_encoder_create(self.tx * 1000, 1, 2048, c.byref(err))
        if not self.dec or not self.enc:
            self.close()
            raise RuntimeError("opus init failed")

    def close(self):
        if self.dec:
            self.lib.opus_decoder_destroy(self.dec)
            self.dec = None
        if self.enc:
            self.lib.opus_encoder_destroy(self.enc)
            self.enc = None

    def decode(self, packet):
        samples = self.duration * self.rx
        out = c.create_string_buffer(samples * 2)
        count = self.lib.opus_decode(self.dec, packet, len(packet), out, samples, 0)
        if count != samples:
            raise ValueError("unexpected Opus frame duration")
        return out.raw

    def encode(self, pcm):
        size = self.duration * self.tx * 2
        out = c.create_string_buffer(1500)
        for i in range(0, len(pcm), size):
            part = pcm[i : i + size].ljust(size, b"\0")
            n = self.lib.opus_encode(self.enc, part, size // 2, out, len(out))
            if n <= 0:
                raise ValueError("Opus encoding failed")
            yield out.raw[:n]


class UtteranceTooLong(ValueError):
    pass


class Segment:
    """Energy endpointing only. No speaker recognition or acoustic echo cancellation."""

    def __init__(self, threshold=450, *, fine=False, weak_stop=False):
        self.threshold = threshold
        self.fine = fine
        self.weak_stop = weak_stop
        self.clear()

    def clear(self):
        self.levels = []
        self.first_voiced_frame = 0
        self.audio = bytearray()
        self.weak = bytearray() if self.weak_stop else None
        self.voice_ms = self.silent_ms = 0
        self.strong_ms = self.subframe_ms = self.since_strong = 0

    def returned_to_background(self, ms):
        # The board can have a steady noise floor above the fixed silence
        # threshold. Require a clear preceding burst and a full quiet tail.
        tail = 420 // ms
        if len(self.levels) < tail + 120 // ms:
            return False
        quiet = sorted(self.levels[-tail:])
        floor = max(self.threshold, quiet[tail // 2])
        if quiet[-1] > floor * 1.5 or quiet[0] < floor * .45:
            return False
        return sum(x >= floor * 3 for x in self.levels[:-tail]) * ms >= 120

    def push(self, pcm, *, relative=False):
        samples = array("h", pcm)
        rms = math.sqrt(sum(s * s for s in samples) / len(samples))
        ms = len(samples) // 16
        # A weak syllable can contain clear 10 ms voiced regions even when the
        # average of a whole Opus packet misses them. Keep the original threshold,
        # duration floor and silence horizon. Never count an entire packet twice.
        active = 0
        if self.fine and len(samples) % 160 == 0:
            energy = self.threshold**2 * 160
            active = 10 * sum(sum(v*v for v in samples[i:i+160]) >= energy
                              for i in range(0, len(samples), 160))
            self.subframe_ms += active
        if rms >= self.threshold:
            self.strong_ms += ms
        self.voice_ms = max(self.strong_ms, self.subframe_ms)
        if rms >= self.threshold or active >= min(20, ms):
            self.silent_ms = self.since_strong = 0
        else:
            self.since_strong += ms
            # Release hysteresis only after an above-threshold onset. A quiet internal
            # syllable can bridge a gap, but cannot start or qualify a turn.
            if (self.fine and self.voice_ms > 0 and self.since_strong <= 900
                    and rms >= self.threshold/2):
                self.silent_ms = 0
            else:
                self.silent_ms += ms
        # The normal 200 ms pre-roll may already have discarded a quiet onset.
        # Preserve only an entire short utterance. Never classify a detached suffix.
        if self.weak is not None:
            if self.voice_ms >= 120 or len(self.weak)+len(pcm) > 96000:
                self.weak = None
            else:
                self.weak.extend(pcm)
        self.audio.extend(pcm)
        if not self.voice_ms:
            self.audio = self.audio[-6400:]
        if len(self.audio) > 16000 * 2 * 15:
            self.clear()
            raise UtteranceTooLong("utterance too long")
        if relative and ms in (10, 20, 60) and self.voice_ms:
            self.levels.append(rms)
            self.levels = self.levels[-(2400 // ms):]
            if self.returned_to_background(ms):
                return True
        return self.voice_ms and self.silent_ms >= 420

    def flush(self):
        audio = bytes(self.audio) if self.voice_ms >= 120 else b""
        self.clear()
        return audio
