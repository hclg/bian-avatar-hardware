"""Optional local, stop-only streaming search. No audio files, transcript or action interface."""
import asyncio
import hashlib
import math
from pathlib import Path
import threading
import time
from array import array

DIGEST = "2f8d3a9d07968ffe53d09df451baa92740089c437587b147b83104465549cd63"
PADS = (0, 4800)


def aligned(hits, start, end):
    """Reject unknowns, embedded fragments, competitors and unstable alignments."""
    if len(hits) != len(PADS) or any(h is None for h in hits):
        return "unknown"
    key, first = hits[0]
    if not key.startswith("stop-") or any(other != key for other, _ in hits):
        return "competing"
    # A single ambiguous syllable has close homophones. Never elevate this
    # detector's two-token matches, even if both alignment views agree.
    if len(first) < 3:
        return "short"
    for _, t in hits:
        if (len(t) != len(first) or not all(math.isfinite(x) for x in t)
                or not all(a < b for a,b in zip(t, t[1:]))
                or any(abs(a-b) > .16 for a,b in zip(first, t))
                or not -.12 <= t[0]-start <= .24 or not -.16 <= end-t[-1] <= .32):
            return "coverage"
    return "stop"


class Keywords:
    def __init__(self, so, cfg):
        path = Path(__file__).resolve().parents[1]/"runtime/stop-keys.txt"
        if (path.is_symlink() or not path.is_file()
                or hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != DIGEST):
            raise ValueError("missing or modified runtime/stop-keys.txt")
        self.tokens = {line.split()[-1][1:]:line.split()[:-1] for line in path.read_text("utf8").splitlines()}
        self.engine = so.KeywordSpotter(**cfg, keywords_file=str(path), keywords_score=1.,
                                        keywords_threshold=.25, num_trailing_blanks=1)
        self.lock = threading.Lock()


class Search:
    """One Search per explicit listen window. Never restart on a suffix or during playback."""
    def __init__(self, model):
        self.model = model
        self.streams = []
        self.hits = [None]*len(PADS)
        self.energy = []
        self.length = 0
        self.rejected = False

    def push(self, pcm):
        import numpy as np
        if self.rejected:
            return "unknown"
        # Interleave the two views at least once per maximum Opus packet.
        # Otherwise an early duplicate in view zero can hide the first event
        # in view one when the exact same samples arrive as a whole buffer.
        if 1920 < len(pcm) <= 96000 and len(pcm)%320 == 0:
            for offset in range(0,len(pcm),1920):
                result = self.push(pcm[offset:offset+1920])
                if result:
                    return result
            return None
        self.length += len(pcm)
        if self.length > 96000 or len(pcm) % 320 or not self.model.lock.acquire(False):
            self.rejected = True
            return "unknown"
        try:
            engine = self.model.engine
            if not self.streams:
                for pad in PADS:
                    s = engine.create_stream()
                    if pad:
                        s.accept_waveform(16000, np.zeros(pad, dtype=np.float32))
                    self.streams.append(s)
            if pcm:
                x = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
                self.energy.extend(np.sqrt(np.mean(x.reshape(-1, 160)**2, axis=1)))
                x /= 32768
            else:
                x = np.zeros(12800, dtype=np.float32)
            for i, s in enumerate(self.streams):
                s.accept_waveform(16000, x)
                if not pcm:
                    s.input_finished()
                while engine.is_ready(s):
                    engine.decode_stream(s)
                    # In the pinned binding get_result consumes the event. Read
                    # tokens and timestamps atomically before the next decode.
                    r = engine.keyword_spotter.get_result(s)
                    key = r.keyword.strip()
                    if key:
                        if (self.hits[i] or self.model.tokens.get(key) != list(r.tokens)
                                or len(r.tokens) != len(r.timestamps)):
                            self.rejected = True
                            return "multiple"
                        self.hits[i] = (key, [t-PADS[i]/16000 for t in r.timestamps])
                        engine.reset_stream(s)  # any subsequent event on this view rejects the window
            return None if pcm else self.decision()
        finally:
            self.model.lock.release()

    def decision(self):
        import numpy as np
        if not self.energy:
            return "empty"
        energy = np.asarray(self.energy)
        voiced = np.flatnonzero(energy > max(112.5, 2*np.quantile(energy, .20)))
        if len(voiced) < 12:
            return "weak"
        return aligned(self.hits, voiced[0]*.01, (voiced[-1]+1)*.01)


class Window:
    """Bounded, cancellable, online KWS. Emit only after the complete segment."""
    def __init__(self, model, deadline=None):
        self.deadline = deadline if deadline is not None else time.monotonic()+6
        self.total = 0
        self.lead = bytearray()
        from bian_worker import Lane
        self.lane = model if isinstance(model,Lane) else None
        self.search = None if self.lane else Search(model)
        self.frames = asyncio.Queue(maxsize=302)
        self.size = 0
        self.job = asyncio.create_task(self.run())

    def feed(self, frame):
        if self.job.done() or self.job.cancelling():
            return
        self.total += len(frame)
        if (self.total > 192000 or len(frame)>1920 or len(frame)%320
                or time.monotonic() >= self.deadline):
            self.job.cancel()
            return
        if self.lead is not None:
            # Opus 1.5.2 digital zero decodes within two signed PCM16 units.
            # Preserve the ordinary 200 ms pre-roll. Once ANY non-floor
            # packet arrives, never trim the window again or classify a suffix.
            if frame and all(-2 <= x <= 2 for x in array("h",frame)):
                self.lead.extend(frame)
                del self.lead[:-6400]
                return
            if self.lead:
                self.frames.put_nowait(bytes(self.lead))
                self.size = len(self.lead)
            self.lead = None
        self.size += len(frame)
        if self.size > 96000:
            self.job.cancel()
        else:
            self.frames.put_nowait(frame)

    async def run(self):
        try:
            if self.lane:
                async with asyncio.timeout(self.deadline-time.monotonic()):
                    result = await self.lane.infer(self.frames)
                if time.monotonic()>=self.deadline:
                    return "expired"
                return result or "unknown"
            while True:
                frame = await asyncio.wait_for(self.frames.get(), self.deadline-time.monotonic())
                result = await asyncio.to_thread(self.search.push, frame)
                if result:
                    return result if time.monotonic()<self.deadline else "expired"
        except TimeoutError:
            return "expired"
        except (AttributeError, RuntimeError, OSError, ValueError, TypeError):
            return "unavailable"
        finally:
            self.lead = None
            while not self.frames.empty():
                self.frames.get_nowait()
