"""Experimental local-only receive path. Acoustic evidence cannot create a user command."""
import asyncio
import json
import math
import threading
import time

from addressee_detector import direct_stop, command, SILENCE, spoken_cue, QUOTED, SIDE
from bian_media import Codec
from bian_keyword import Window
from bian_phase import origin
from bian_decoder import lease
from bian_worker import Lane, SpeechUnavailable


class Playback:
    """Short ring of the actual downlink after Opus, never the microphone signal."""

    def __init__(self, library, duration, clock=time.monotonic):
        import numpy as np
        self.clock = clock
        self.codec = Codec(library, duration, device=True)
        self.ref = np.empty(0, dtype=np.float32)
        self.last = -math.inf
        self.corrected = 0

    def close(self):
        self.codec.close()
        self.ref = self.ref[:0].copy()

    def begin(self):
        # Do not subtract a previous answer from a new near-end utterance.
        self.ref = self.ref[:0].copy()

    def sent(self, packet):
        import numpy as np
        x = np.frombuffer(self.codec.decode(packet), dtype="<i2").astype(np.float32)
        low = np.interp(np.arange(0, len(x), 1.5), np.arange(len(x)), x).astype(np.float32)
        now = self.clock()
        if now-self.last > .85:
            self.ref = self.ref[:0]
        self.last = now
        self.ref = np.concatenate((self.ref, low))[-24000:]

    def residual(self, pcm):
        """Estimate a fractional echo path over the complete double-talk segment."""
        import numpy as np
        ref = self.ref.astype(np.float64)
        if not len(ref) or self.clock()-self.last > .85:
            return pcm, "echo_stale" if len(ref) else "echo_missing"
        x = np.frombuffer(pcm, dtype="<i2").astype(np.float64)
        n = 1 << (len(x)+len(ref)-2).bit_length()
        cross = np.fft.irfft(np.fft.rfft(x, n)*np.fft.rfft(ref[::-1], n), n)
        i = int(np.argmax(abs(cross)))
        score = abs(cross[i])/max(1., np.linalg.norm(ref)*np.linalg.norm(x))
        if score < .18:
            return pcm, "echo_near" if np.any(ref) else "echo_missing"
        aligned = np.interp(np.arange(len(x))-(i-len(ref)+1), np.arange(len(ref)),
                            ref, left=0, right=0)
        # Short, regularized FIR; independent excitation is retained.
        taps = np.lib.stride_tricks.sliding_window_view(np.pad(aligned, (8, 8)), 17)
        regularizer = .005*max(1., aligned@aligned)
        h = np.linalg.solve(taps.T@taps + np.eye(17)*regularizer, taps.T@x)
        residual = x - taps@h
        dominant = score >= .8 and residual@residual < .3*(x@x)
        return np.clip(np.rint(residual), -32768, 32767).astype("<i2").tobytes(), ("echo_mixed" if not dominant else "echo_dominant")

    def clean(self, pcm):
        """Estimate lag and a single tap each frame. Never hard-mute the microphone."""
        import numpy as np
        if self.clock()-self.last > .85 or len(self.ref) < len(pcm)//2:
            return pcm
        x = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
        energy = np.dot(x, x)
        if energy < 80**2*len(x):
            return pcm
        # Search bounded delay, including partial first packets. Residual near speech
        # remains live even when the far end dominates.
        ref = np.pad(self.ref, (len(x), 0))
        dots = np.correlate(ref, x, mode="valid")
        sums = np.concatenate(([0.], np.cumsum(ref*ref, dtype=np.float64)))
        power = sums[len(x):] - sums[:-len(x)]
        corr = dots / np.sqrt(energy*np.maximum(1., power))
        i = int(np.argmax(abs(corr)))
        if abs(corr[i]) < .42 or power[i] < 100**2*len(x):
            return pcm
        scale = dots[i]/power[i]
        if not .025 <= abs(scale) <= 2.:
            return pcm
        self.corrected += 1
        residual = x - scale*ref[i:i+len(x)]
        return np.clip(np.rint(residual), -32768, 32767).astype("<i2").tobytes()


# Greedy transducer over the complete tone lexicon. Never use a keyword-only grammar.
_STOPS = {"jítíng", "tíngchē", "tíngxià", "kuàitíng", "kuàitíngxià",
          "shāchē", "biédòng", "búyàodòng", "bùyàodòng", "lìkètíngxià",
          "lìkètíngchē", "tíngzhǐyídòng", "tíngyíxià", "xiāntíngyíxià"}
PHRASES = {p+s for p in ("", "qǐng", "mǎshàng", "gǎnjǐn", "bǐàn", "xiǎobǐàn")
           for s in _STOPS}


def decisive(result, onset, end):
    """Reject weak tokens, clipped prefixes and a keyword embedded in a longer phrase."""
    if result.get("text") not in PHRASES:
        return False
    scores, stamps = result.get("ys_probs", []), result.get("timestamps", [])
    if len(scores) < 4 or len(scores) != len(stamps) or len(scores) != len(result.get("tokens", [])):
        return False
    return (all(math.isfinite(v) and -2.4 <= v <= 0 for v in scores)
            and sum(scores)/len(scores) >= -.95
            and -.12 <= stamps[0]-onset <= .24 and -.16 <= end-stamps[-1] <= .32)


def lift(pcm, threshold):
    """16 kHz, short full turns only. No gain on the conversation channel."""
    import numpy as np
    if not 3840 <= len(pcm) <= 96000 or len(pcm) % 320:
        return None
    x = np.frombuffer(pcm, "<i2").astype(np.float32)
    level = np.sqrt(np.mean(x.reshape(-1, 160)**2, axis=1))
    # Recover at most 12 dB. Require both foreground contrast and the normal
    # minimum duration above the normal threshold on the recovered copy.
    floor = np.quantile(level, .20)
    gain = min(4., 30000./max(1., np.max(np.abs(x))))
    if gain <= 1 or np.count_nonzero((level > 2*floor) & (gain*level >= threshold)) < 12:
        return None
    return x*(gain/32768.)


def cue(value,composed):
    if direct_stop(value):
        return "stop"
    if command(value) in SILENCE:
        return "silence"
    if composed:
        return spoken_cue(value)
    return None


def raw_views(decode,x,composed,play,obsolete,mark):
    """Unshifted views and optional playback view. No transcript leaves this pass."""
    cues = []
    for pad in (0,1280):
        if obsolete():
            return None
        result = cue(decode(x,1.,pad),composed)
        if result=="stop":
            return "stop"
        if result=="silence":
            cues.append(result)
    if not cues and play and not obsolete():
        mark("play_view")
        value = decode(x)
        if (len(command(value))>1 and not QUOTED.search(value) and not SIDE.search(value)
                and cue(value,composed)=="stop"):
            mark("view_stop")
            return "barge_primary"
        mark("view_reject")
    return "silence" if len(cues)==2 else None


class StreamPass:
    """Identical pause check in the local monitor and the isolated stream."""
    def __init__(self):
        self.time = 0.
        self.onset = self.end = self.stream = None
        self.brake = self.decided = False

    def step(self, engine, frame):
        import numpy as np
        if self.decided or self.brake:
            return False
        x = np.frombuffer(frame, dtype="<i2").astype(np.float32)
        start = self.time
        self.time += len(x)/16000
        if np.mean(x*x) >= 450**2:
            self.onset = start if self.onset is None else self.onset
            self.end = self.time
        self.stream.accept_waveform(16000, x/32768)
        while engine.is_ready(self.stream):
            engine.decode_stream(self.stream)
        if self.end is None or self.time-self.end < .15:
            return False
        # One bounded lookahead at a pause; do not detach and classify a suffix
        # after a quoted prefix. If this fails, full-utterance decoders remain live.
        self.decided = True
        self.stream.accept_waveform(16000, np.zeros(8000, dtype=np.float32))
        self.stream.input_finished()
        while engine.is_ready(self.stream):
            engine.decode_stream(self.stream)
        result = json.loads(engine.get_result_as_json_string(self.stream))
        return decisive(result, self.onset, self.end)


class Monitor(StreamPass):
    """One segment, one brake. Only completed decisions survive an ordinary abort."""

    def __init__(self, voice, playback=None):
        self.voice = voice
        self.capture_id = voice.capture_id
        self.first = 0
        self.echo = None
        self.play_view = False
        self.playback = playback
        self.model = voice.g.providers.recognizer
        self.guard = voice.g.providers.guard
        self.isolated = isinstance(self.model,Lane)
        self.endpoint = asyncio.get_running_loop().create_future() if self.isolated else None
        self.incomplete = False
        self.generation = self.model.generation() if self.isolated else None
        self.stream = None
        self.frames = asyncio.Queue(maxsize=302)
        self.size = 0
        self.time = 0.
        self.onset = self.end = self.brake = None
        self.source = None
        self.secondary = ""
        self.weak = None
        self.window = None
        self.retired = threading.Event()
        self.decided = False
        self.pause_pending = self.model.manual_pause and not playback and voice.manual
        self.job = asyncio.create_task(self.run())
        voice.scans.add(self.job)
        self.job.add_done_callback(self._done)

    def mark(self,stage):
        if self.voice.trace:
            self.voice.trace.add(stage,self.voice.rx_frames,self.first)

    def obsolete(self):
        return (self.retired.is_set() or self.capture_id != self.voice.capture_id
                or self.brake is not None or self.voice.g.active is not self.voice)

    def _done(self, task):
        self.retired.set()
        self.voice.scans.discard(task)
        if self.window and not self.window.job.done():
            self.window.job.cancel()
        if not task.cancelled():
            task.exception()

    def stop(self, source="primary"):
        if (self.brake is None and self.voice.g.active is self.voice and not self.voice.ws.closed
                and self.capture_id == self.voice.capture_id):
            self.source = source
            self.voice.last_brake_source = source
            token = origin.set(self.first)
            try:
                self.brake = self.voice.emergency()
                # The receive watermark can already belong to the next utterance.
                # Attribute this one winning detector only after revocation.
                self.mark("via_"+source)
            finally:
                origin.reset(token)
        elif self.brake is None:
            self.mark("stop_stale")
        return self.brake

    def feed(self, pcm):
        self.size += len(pcm)
        if not self.job.done() and self.size <= 96000:
            self.frames.put_nowait(pcm)
            if self.voice.trace:
                self.voice.trace.depth = max(self.voice.trace.depth, self.frames.qsize())

    def start_keywords(self, model):
        if not self.playback:
            self.window = Window(model, self.voice.keyword_until)
            self.voice.pending_keyword = self.window.job
            self.window.job.add_done_callback(self.keyword_done)

    def keyword_done(self, task):
        if task.cancelled() or task.exception() or self.job.done() or self.job.cancelling():
            return
        if task.result() == "stop" and self.voice.valid():
            self.stop("keyword")

    def finish(self, pcm):
        if self.window and not self.job.done():
            self.window.feed(b"")
        if not self.job.done():
            self.mark("queued")
            self.frames.put_nowait((pcm,))
            if self.endpoint is not None and not self.endpoint.done():
                self.endpoint.set_result(pcm)
        return self.job

    def partial(self, frame):
        if self.decided or self.brake:
            return False
        with self.model.online_lock.hold("partial",self.voice.trace,self.first,retired=self.obsolete) as ok:
            if not ok or self.obsolete():
                return False
            if self.stream is None:
                self.stream = self.model.online.create_stream()
            return self.step(self.model.online,frame)

    def cue(self,value):
        return cue(value,getattr(self.model,"composed",False))

    def alternate(self, pcm):
        # Full, never partial, endpoint result. No cue may issue a positive command.
        engine = self.model.open_zh
        result = engine.decode(pcm)
        if engine.confident(result) and engine.covers(result, pcm):
            value = result["text"]
            if self.cue(value) == "stop" and len(command(value)) > 1:
                return "stop"
            self.secondary = value
        return None

    def natural(self, pcm):
        # Unshifted open decoding. This pass can only request a brake or silence.
        import numpy as np
        x = np.frombuffer(pcm, dtype="<i2").astype(np.float32)/32768
        decoder = self.model.stop_decoder or self.model
        self.mark("natural_wait")
        with lease(decoder.lock,"natural",self.voice.trace,self.first,urgent=True,retired=self.obsolete) as ok:
            if not ok:
                return None
            self.mark("natural_enter")
            play = self.playback and self.model.barge_primary and self.echo in ("echo_near","echo_mixed")
            result = raw_views(decoder.decode,x,getattr(self.model,"composed",False),
                               play,self.obsolete,self.mark)
            self.play_view = result=="barge_primary"
            return "stop" if self.play_view else result

    def paused_stop(self, pcm):
        # The button may stay held after a rejected pinyin stream. One independent,
        # full-buffer pass, never a substring and never a conversation or grant.
        import numpy as np
        with lease(self.model.lock,"pause",self.voice.trace,self.first,urgent=True,blocking=False) as ok:
            if not ok:
                return False
            x = np.frombuffer(pcm, dtype="<i2").astype(np.float32)/32768
            return any(self.cue(self.model.decode(x, 1., pad)) == "stop" for pad in (0, 1280))

    def faint(self, pcm):
        x = lift(pcm, self.voice.segment.threshold)
        if x is None:
            return False
        with lease(self.model.lock,"weak",self.voice.trace,self.first,urgent=True,blocking=False) as ok:
            if not ok:
                return False
            # Require agreement across raw tempo and the existing primary decoder.
            # No keyword fragments, text substitution or delivery to the agent.
            return direct_stop(self.model.decode(x, 1., 0)) and direct_stop(self.model.decode(x))

    async def independent(self):
        """Frame decoding, keywords and final-only competitors start independently."""
        peers = self.model.peers

        async def live():
            result = await peers["stream"].infer(self.frames)
            if result=="stop":
                self.mark("stream")
                return "stream","stop"
            if (result=="pause" and self.pause_pending and self.frames.empty()
                    and self.voice.monitor is self and self.voice.segment.silent_ms>=240
                    and 0<len(self.voice.segment.audio)<=96000 and not self.obsolete()):
                match = await peers["natural"].infer([bytes(self.voice.segment.audio)],option="pause")
                if match=="stop":
                    return "manual_pause","stop"
            return "stream",None

        async def keywords():
            # The callback handles successful stops even while this coroutine
            # is waiting for an endpoint. A retired or failed search never grants anything.
            outcome, = await asyncio.gather(self.window.job,return_exceptions=True)
            if isinstance(outcome,BaseException) or outcome in ("expired","unavailable"):
                self.incomplete = True
            if outcome=="stop" and self.voice.valid():
                return "keyword","stop"
            return "keyword",None

        async def detect(key,pcm,option=None):
            self.mark("guard_submit")
            try:
                cue = await peers[key].infer([pcm],option=option)
                if key=="open_zh":
                    cue,self.secondary = cue
                if key=="natural" and cue=="barge_primary":
                    if option!="play":
                        raise SpeechUnavailable()
                    return "barge_primary","stop"
                return key,cue
            finally:
                self.mark("natural_done" if key=="natural" else "guard_done")

        async def endpoint():
            pcm = await self.endpoint
            self.mark("finish")
            if self.obsolete():
                return "endpoint",None
            if not pcm and self.weak and not self.playback:
                return "weak",(await peers["natural"].infer([self.weak],
                                  option=["weak",self.voice.segment.threshold]))
            if not pcm or len(pcm)>96000:
                # The ordinary recognizer accepts up to 15 s, but the endpoint
                # competitors cannot verify a segment outside the short window.
                # Still accept an independently confirmed stop, never a reply.
                self.incomplete = True
                return "endpoint",None
            if self.playback:
                try:
                    pcm,self.echo = await self.voice.g.stop_work(self.voice.reference.residual,pcm)
                    self.mark(self.echo)
                except (ValueError,ArithmeticError,RuntimeError):
                    self.mark("echo_error")
                    self.incomplete = True
            play = (self.playback and self.model.barge_primary and
                    self.echo in ("echo_near","echo_mixed"))
            work = [detect("natural",pcm,"play" if play else "listen"),detect("spectral",pcm)]
            for name in ("ctc_offline","ctc_stream","open_zh"):
                if name in peers:
                    work.append(detect(name,pcm))
            if self.echo=="echo_mixed":
                work.append(detect("residual",pcm))
            return await race(work)

        async def race(work):
            jobs = [asyncio.create_task(fn) for fn in work]
            mute = False
            try:
                for result in asyncio.as_completed(jobs):
                    try:
                        source,cue = await result
                    except (SpeechUnavailable,TimeoutError,ValueError,OSError):
                        self.incomplete = True
                        continue
                    if cue=="stop":
                        # Commit immediately. Keep already-admitted native calls
                        # under their original deadline, with no consumer for
                        # losing results. Explicit abort still cancels them.
                        await self.signal(cue,source)
                        return source,cue
                    mute |= cue=="silence"
                return "mute","silence" if mute else None
            finally:
                if (not self.brake or asyncio.current_task().cancelling()
                        or not self.endpoint.done()):
                    for job in jobs:
                        job.cancel()
                await asyncio.gather(*jobs,return_exceptions=True)

        work = [live(),endpoint()]
        if self.window:
            work.append(keywords())
        name,result = await race(work)
        if self.brake or result=="stop":
            return await self.signal("stop",name)
        if result=="silence":
            return await self.signal(result,name)
        self.mark("guard_reject")
        return None,None

    async def run(self):
        if self.isolated:
            return await self.independent()
        result = await self.scan()
        if self.window and not self.brake:
            # Other detectors call stop immediately. Never wait for a keyword
            # to validate a brake or let a keyword enter conversation.
            await asyncio.gather(self.window.job, return_exceptions=True)
        return ("stop", self.brake) if self.brake else result

    async def scan(self):
        while True:
            frame = await self.frames.get()
            if isinstance(frame, tuple):
                pcm, = frame
                self.mark("finish")
                break
            try:
                match = await self.voice.g.stop_work(self.partial, frame)
            except (OSError, RuntimeError, ValueError, TypeError):
                self.decided = True
                continue
            if match:
                self.mark("stream")
                return await self.signal("stop", "stream")
            if (self.pause_pending and self.decided and not self.brake and self.frames.empty()
                    and self.voice.monitor is self and self.voice.segment.silent_ms >= 240
                    and 0 < len(self.voice.segment.audio) <= 96000):
                self.pause_pending = False
                try:
                    if await asyncio.to_thread(self.paused_stop, bytes(self.voice.segment.audio)):
                        return await self.signal("stop", "manual_pause")
                except (OSError, RuntimeError, ValueError, TypeError):
                    pass  # The normal endpoint is still active.
        if self.brake:
            return "stop", self.brake
        if not pcm and self.weak and not self.playback:
            try:
                if await asyncio.to_thread(self.faint, self.weak):
                    return await self.signal("stop", "weak")
            except (OSError, RuntimeError, ValueError, TypeError):
                pass
            finally:
                self.weak = None
        if not pcm or len(pcm) > 96000:
            return None, None
        # Compete rather than gating the first brake on the slower recognizer.
        async def detect(name, fn):
            try:
                def work():
                    self.mark("guard_start")
                    try:
                        if name != "natural" or not self.voice.trace:
                            return fn(pcm)
                        started = time.thread_time_ns()
                        try:
                            cue = fn(pcm)
                            self.mark("natural_retired" if self.obsolete() else "natural_"+(cue or "reject"))
                            return cue
                        except Exception:
                            self.mark("natural_error")
                            raise
                        finally:
                            self.voice.trace.cpu(self.first,(time.thread_time_ns()-started)//1000)
                    finally:
                        self.mark("natural_done" if name=="natural" else "guard_done")
                self.mark("guard_submit")
                run = self.voice.g.stop_work if name=="natural" else asyncio.to_thread
                return name, await run(work)
            except (OSError, RuntimeError, ValueError, TypeError):
                return name, None
        robust = False
        if self.playback:
            try:
                pcm, self.echo = await self.voice.g.stop_work(self.voice.reference.residual, pcm)
                robust = self.echo == "echo_mixed"
                self.mark(self.echo)
            except (ValueError, ArithmeticError, RuntimeError):
                self.mark("echo_error")  # Keep the near-end input.
        jobs = [asyncio.create_task(detect("natural", self.natural)),
                asyncio.create_task(detect("spectral", self.guard.detect))]
        for key, recognizer in self.model.competitors.items():
            jobs.append(asyncio.create_task(detect(key, recognizer.detect)))
        if getattr(self.model, "open_zh", None):
            jobs.append(asyncio.create_task(detect("open_zh", self.alternate)))
        if robust:
            jobs.append(asyncio.create_task(detect("residual", lambda x: self.guard.detect(x, True))))
        mute = False
        try:
            for task in asyncio.as_completed(jobs):
                name, cue = await task
                if cue == "stop":
                    if name=="natural" and self.play_view:
                        name="barge_primary"
                    return await self.signal(cue, name)
                mute |= cue == "silence"
            if mute:
                return await self.signal("silence", "mute")
            self.mark("guard_reject")
            return None, self.brake
        finally:
            for job in jobs:
                job.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)

    async def signal(self, cue, name):
        if cue == "stop":
            self.stop(name)
        if (self.capture_id == self.voice.capture_id and self.playback
                and self.voice.task is self.playback and self.voice.playing):
            token = origin.set(self.first)
            try:
                await self.voice.interrupt(playback_only=True)
            finally:
                origin.reset(token)
        return cue, self.brake
