"""Optional local acoustic cues. Never create transcripts, tool calls or grants."""

from array import array
import hashlib
import itertools
import json
import math
from pathlib import Path
import subprocess
import threading

from bian_media import mono24
from bian_decoder import Gate, lease
from addressee_detector import NAME, command, BRAKES, SILENCE, CONTROL, NEGATIVE, QUOTED, direct_stop


PARA = {
    "model_int8.onnx": "3ef6c19369b912f7caf3cef8e545c5ccd1a33d9d7ec792a46668dc41c4b229ec",
    "vocab.txt": "4b2d964e18b9cf139b473003b6698fb2ed9a2a5ec55b93daa677b28f578897aa",
}
SUFFIX = "-epoch-12-avg-2-chunk-16-left-64.int8.onnx"
KWS = {
    "encoder" + SUFFIX: "017af32f2c0138f931d05fbc009ee864295e910aff304f77d2f563815fc834fb",
    "decoder" + SUFFIX: "fe53b8d6a07bc5373d1770649025a5a985c8fb3dab70323386a1b73aacba0546",
    "joiner" + SUFFIX: "431de10b554f134ef8af320feea2db337e641290449a3d3f6cb6e5f5fd2c9c3d",
    "tokens.txt": "72316508d9119696145abc6f1f8cdc46287535c34e5ce7e595f845cb1499cf2e",
}


def checked(folder, hashes):
    root = Path(folder)
    for name, expected in hashes.items():
        path = root / name
        if not root.is_absolute() or path.is_symlink() or not path.is_file():
            raise ValueError("missing offline speech file: " + name)
        with path.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != expected:
                raise ValueError("offline speech digest mismatch: " + name)
    return root


class LocalDecoder:
    """A single native session and mutex. Never enter one session concurrently."""
    def __init__(self,so,model,kind="shared"):
        self.lock = Gate(kind)
        self.engine = so.OfflineRecognizer.from_paraformer(
            paraformer=str(model / "model_int8.onnx"), tokens=str(model / "vocab.txt"), num_threads=1)

    def decode(self, x, rate=1.18, padding=2560):
        import numpy as np
        # Experimental fixed pitch/tempo shift on the recognition branch only.
        y = np.interp(np.arange(0, len(x), rate), np.arange(len(x)), x).astype(np.float32)
        stream = self.engine.create_stream()
        stream.accept_waveform(16000, np.pad(y, (padding, 1600)))
        self.engine.decode_stream(stream)
        return stream.result.text.strip()


class Paraformer(LocalDecoder):
    """Explicit opt-in, local, final-only decoding. Keep keyword evidence separate."""

    def __init__(self, cfg):
        if set(cfg) - {"engine", "model", "wake_model", "stop_guard", "acoustic_v2", "manual_pause", "named_queries", "named_brake", "fine_frames", "weak_stop", "composed_cues", "timed_stops", "barge_primary", "isolated_stop", "open_zh", *CTC_FILES}:
            raise ValueError("unexpected local ASR option")
        model = checked(cfg.get("model", ""), PARA)
        wake = checked(cfg["wake_model"], KWS) if "wake_model" in cfg else None
        try:
            import sherpa_onnx as so
            from importlib.metadata import version
            import numpy
            if (version("numpy") != "2.2.6" or version("sherpa-onnx") != "1.12.40"
                    or version("sherpa-onnx-core") != "1.12.40"):
                raise ValueError("version mismatch, use runtime/requirements-speech.lock")
        except ImportError as exc:
            raise ValueError("install runtime/requirements-speech.lock offline") from exc
        if set(CTC_FILES).intersection(cfg) and cfg.get("acoustic_v2") is not True:
            raise ValueError("CTC requires acoustic_v2")
        if ("fine_frames" in cfg and type(cfg["fine_frames"]) is not bool
                or (cfg.get("fine_frames") or "open_zh" in cfg) and cfg.get("acoustic_v2") is not True):
            raise ValueError("fine_frames (boolean) and open_zh require acoustic_v2")
        if (type(cfg.get("weak_stop", False)) is not bool
                or cfg.get("weak_stop") and cfg.get("fine_frames") is not True):
            raise ValueError("weak_stop requires fine_frames and a boolean")
        self.composed = cfg.get("composed_cues", False)
        if (type(self.composed) is not bool or self.composed and cfg.get("named_queries") is not True):
            raise ValueError("composed_cues requires named_queries and a boolean")
        self.competitors = {k: ChineseCTC(k, cfg[k]) for k in CTC_FILES if k in cfg}
        self.open_zh = OpenChinese(cfg["open_zh"]) if "open_zh" in cfg else None
        self.keywords = None
        if (type(cfg.get("timed_stops", False)) is not bool
                or cfg.get("timed_stops") and not cfg.get("acoustic_v2")):
            raise ValueError("timed_stops requires acoustic_v2 and a boolean")
        self.online = None
        if type(cfg.get("acoustic_v2", False)) is not bool:
            raise ValueError("acoustic_v2 must be boolean")
        if "manual_pause" in cfg and (type(cfg["manual_pause"]) is not bool or not cfg.get("acoustic_v2")):
            raise ValueError("manual_pause requires acoustic_v2 and a boolean")
        self.barge_primary = cfg.get("barge_primary",False)
        if type(self.barge_primary) is not bool or self.barge_primary and cfg.get("acoustic_v2") is not True:
            raise ValueError("barge_primary requires acoustic_v2 and a boolean")
        self.manual_pause = cfg.get("manual_pause", False)
        if cfg.get("acoustic_v2"):
            if not wake or cfg.get("stop_guard") is not True:
                raise ValueError("acoustic_v2 requires wake_model and stop_guard")
            if cfg.get("timed_stops"):
                from bian_keyword import Keywords
                self.keywords = Keywords(so, dict(
                    **{part: str(wake / (part+SUFFIX)) for part in ("encoder", "decoder", "joiner")},
                    tokens=str(wake/"tokens.txt"), num_threads=1))
            self.online = so.OnlineRecognizer.from_transducer(
                **{part: str(wake / (part + SUFFIX)) for part in ("encoder", "decoder", "joiner")},
                tokens=str(wake/"tokens.txt"), num_threads=1)
        self.named_brake = cfg.get("named_brake", False)
        if type(self.named_brake) is not bool or (self.named_brake and not self.online):
            raise ValueError("named_brake requires acoustic_v2 and a boolean")
        self.names = None
        if "named_queries" in cfg:
            if type(cfg["named_queries"]) is not bool or self.online is None:
                raise ValueError("named_queries requires acoustic_v2 and a boolean")
            if cfg["named_queries"]:
                self.names = NameGate(so, wake)
        isolated = cfg.get("isolated_stop",False)
        if type(isolated) is not bool or isolated and self.online is None:
            raise ValueError("isolated_stop requires acoustic_v2 and a boolean")
        super().__init__(so,model)
        self.stop_decoder = LocalDecoder(so,model,"isolated") if isolated else None
        self.wake_lock = Gate("wake")
        self.online_lock = Gate("online")
        self.kws = None
        if wake:
            words = Path(__file__).resolve().parents[1] / "runtime/wake.txt"
            if words.read_text("utf8").strip() != "b ǐ àn @彼岸":
                raise ValueError("unexpected wake token file")
            self.kws = so.KeywordSpotter(
                **{part: str(wake / (part + SUFFIX)) for part in ("encoder", "decoder", "joiner")},
                tokens=str(wake / "tokens.txt"), num_threads=1, keywords_file=str(words),
                keywords_score=1., keywords_threshold=.25)

    def stream(self):
        return Buffered(self)

    def greeting(self, x, turn):
        import numpy as np
        # Only an initial name, a pause and an independently decoded exact salutation.
        if not self.kws or len(x) > 48000:
            return False
        frames = x[:len(x)//320*320].reshape(-1, 320)
        loud = np.mean(frames**2, axis=1) >= .0001
        offset = 0
        for voiced, group in itertools.groupby(loud):
            size = len(list(group))
            if not voiced and size >= 4 and 10 <= offset < 50 and loud[offset+size:].sum() >= 6:
                split = (offset + size//2)*320
                # The keyword engine is separate. Never hold two sessions at once.
                with self.wake_lock.hold("wake",turn.trace,turn.first,retired=turn.cancelled.is_set) as ok:
                    if not ok or turn.cancelled.is_set():
                        return False
                    stream = self.kws.create_stream()
                    stream.accept_waveform(16000, np.pad(x[:split], (0, 9600)))
                    stream.input_finished()
                    while self.kws.is_ready(stream):
                        self.kws.decode_stream(stream)
                        if self.kws.get_result(stream) == "彼岸":
                            break
                    else:
                        return False
                return turn.view("greeting",x[split:]) in ("你好", "在吗", "你在吗")
            offset += size
        return False


class Buffered:
    def __init__(self, model):
        self.model = model
        self.audio = bytearray()
        self.trace, self.first = None, 0
        self.cancelled = threading.Event()
        self.greeting = self.brake = False
        self.readback = ""

    def feed(self, pcm):
        if len(self.audio) + len(pcm) > 480000:
            raise ValueError("local ASR over 15 seconds")
        self.audio.extend(pcm)

    def view(self,stage,*args):
        if self.cancelled.is_set():
            return ""
        with lease(self.model.lock,stage,self.trace,self.first,retired=self.cancelled.is_set) as ok:
            if not ok or self.cancelled.is_set():
                return ""
            return self.model.decode(*args)

    def finish(self):
        import numpy as np
        x = np.frombuffer(self.audio, dtype=np.int16).astype(np.float32)/32768
        text = self.view("primary",x)
        if self.cancelled.is_set() or self.model.online and direct_stop(text):
            return text
        if not (CONTROL.search(text) or NEGATIVE.search(text) or QUOTED.search(text)):
            self.greeting = self.model.greeting(x,self)
            # Each view is a complete independent native stream. Stop waiters
            # need not sit through the whole sequence of ordinary alternates.
            allowed = {"你好", "在吗", "你在吗", "系统状态", "机器人状态", "硬件状态"}
            if text and text not in allowed and not self.greeting and len(x) <= 48000:
                variants = [self.view("alternate",x,1.,pad) for pad in (0,1280)]
                if (self.model.named_brake and NAME.match(text) and not direct_stop(text)
                        and command(text) not in SILENCE and 2 <= len(command(text)) <= 5):
                    name = NAME.match(text)[0]
                    if all(v.startswith(name) and command(v) not in SILENCE for v in variants):
                        final = self.view("named",x,1.,3200)
                        self.brake = (final.startswith(name) and len(command(final)) >= 2
                                      and direct_stop(final))
                answers = set(variants) & allowed
                if len(answers) == 1:
                    self.readback = answers.pop()
        return text


def features(pcm, robust=False):
    """Whole-utterance normalized log mel spectra at a 15 ms stride."""
    import numpy as np
    x = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)/32768
    if len(x) < 800:
        return None
    frames = np.lib.stride_tricks.sliding_window_view(x, 400)[::240]
    power = abs(np.fft.rfft(frames * np.hanning(400), 512))**2
    edges = np.geomspace(740, 8400, 30) - 700
    f = np.fft.rfftfreq(512, 1/16000)[:, None]
    mel = np.maximum(0, np.minimum((f-edges[:-2]) / (edges[1:-1]-edges[:-2]),
                                  (edges[2:]-f) / (edges[2:]-edges[1:-1])))
    bands = power @ mel
    if robust:
        # Relative floor limits the influence of low-level residual echo and tones.
        log = np.log1p(bands / (.01*np.maximum(.001, bands.max(1, keepdims=True))))
    else:
        log = np.log(np.maximum(bands, .0001))
    energy = power.sum(1)
    keep = np.flatnonzero(energy > max(1, energy.max()*(.05 if robust else .002)))
    if len(keep) < 6:
        return None
    log = log[keep[0]:keep[-1]+1]
    log -= log.mean(1, keepdims=True)
    return log / np.maximum(.001, np.linalg.norm(log, axis=1, keepdims=True))


def distance(a, b):
    """Dynamic time warping. Penalize skipped frames, reject implausible lengths."""
    import numpy as np
    if a is None or b is None or not .55 < len(a)/len(b) < 1.8:
        return 2.
    cost = 1. - a @ b.T
    prev = np.full(len(b)+1, np.inf)
    prev[0] = 0
    for row in cost:
        step = np.minimum(prev[:-1], prev[1:] + .04) + row
        horizontal = (row + .04).cumsum()
        prev[1:] = np.minimum.accumulate(step - horizontal) + horizontal
        prev[0] = np.inf
    return float(prev[-1] / max(len(a), len(b)))


class Guard:
    """Independent endpoint detector. Unknown is always possible, no positive action."""

    VOCAB = {
        "stop": sorted(BRAKES),
        "silence": sorted(SILENCE),
        "reject": "几天 吉林 今天 几瓶 几点 电车 停电 听下 屏下 前进 听写 继续 启动".split(),
    }

    def __init__(self, tts, enhanced=False):
        if (tts.get("engine") != "espeak-ng" or not Path(tts.get("binary", "")).is_absolute()
                or not Path(tts.get("data", "")).is_absolute()):
            raise ValueError("stop guard requires local eSpeak NG with data")
        if not (Path(tts["data"]) / "espeak-ng-data/voices/!v/m3").is_file():
            raise ValueError("missing eSpeak NG cmn+m3 variant")
        voices = ("cmn+m3", "cmn+f4", "cmn") if enhanced else ("cmn+m3",)
        if enhanced and not (Path(tts["data"]) / "espeak-ng-data/voices/!v/f4").is_file():
            raise ValueError("missing eSpeak NG cmn+f4 variant")
        self.refs, self.playback_refs = [], []
        # Independent enrollment, no user audio and no fixture PCM or test lookup.
        for category, words in self.VOCAB.items():
            if enhanced and category == "reject":
                # Competing first-tone syllables rather than looser positive matching.
                hearing = {verb + duration for verb in ("听", "再听", "等")
                           for duration in ("下", "一下", "一会")}
                # "Stop doing X" and "X is prohibited" have different semantics.
                objects = {w[2:] for w in BRAKES | SILENCE if w.startswith("停止") and len(w)>2}
                policy = {prefix + obj for prefix in ("禁止", "不许", "不准") for obj in objects}
                words = sorted(set(words) | hearing | policy)
            prefixes = ("", "请", "彼岸", "马上", "赶紧") if category == "stop" else ("",)
            for word in (p + w for p in prefixes for w in words):
                for voice, rate in itertools.product(voices, (128, 216)):
                    try:
                        raw = subprocess.run(
                            [tts["binary"], "--path="+tts["data"], "--stdout", "-D", "-v", voice,
                             "-s", str(rate), "--stdin"], input=(word+"\n").encode(), stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, check=True, timeout=3, env={}).stdout
                    except subprocess.SubprocessError as exc:
                        raise ValueError("stop guard enrollment failed") from exc
                    audio = array("h", mono24(raw))
                    robust = voice == "cmn"
                    ref = features(array("h", (audio[i*3//2] for i in range(len(audio)*2//3))), robust)
                    if ref is None:
                        raise ValueError("empty stop guard enrollment")
                    (self.playback_refs if robust else self.refs).append((category, ref))

    def detect(self, pcm, robust=False):
        if not pcm or len(pcm) > 96000:
            return None
        x = features(pcm, robust)
        if x is None:
            return None
        scores = {name: 2. for name in self.VOCAB}
        for name, ref in (self.playback_refs if robust else self.refs):
            scores[name] = min(scores[name], distance(x, ref))
        (best, label), (other, _), *_ = sorted((v, k) for k, v in scores.items())
        if best < .18 and other - best > .025 and label != "reject":
            return label
        return None


CTC_FILES = {
    "ctc_stream": "68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a",
    "ctc_offline": "32e5f17cc9a77d480f8d94bda97b7cc7a40965b6651b35385813f561a74129c8",
}


class ChineseCTC:
    """Independent unrestricted Chinese recognition, no phrase grammar or hotword bias."""
    def __init__(self, key, path):
        root = checked(path, {"model.int8.onnx": CTC_FILES[key],
                              "tokens.txt": "6fed8c6c248516f38e7faa19404b57413e8ce259f1cbc1fa4aebc86eac32fdfd"})
        import sherpa_onnx as so
        self.lock = threading.Lock()
        self.online = key == "ctc_stream"
        factory = (so.OnlineRecognizer.from_zipformer2_ctc if self.online
                   else so.OfflineRecognizer.from_zipformer_ctc)
        self.engine = factory(model=str(root/"model.int8.onnx"), tokens=str(root/"tokens.txt"),
                              num_threads=1, provider="cpu", decoding_method="greedy_search")

    @staticmethod
    def edges(x):
        """Remove only the leading/trailing floor on the offline CTC copy.
        Keep interior pauses and a 20 ms margin. Never test a detached suffix.
        """
        import numpy as np
        frames = x[:len(x)//160*160].reshape(-1, 160)
        active = np.flatnonzero(np.sqrt((frames*frames).mean(axis=1)) > .002)
        if not len(active):
            return x[:0]
        return x[max(0, active[0]-2)*160:(active[-1]+3)*160]

    def decode(self, pcm, *, trim=True):
        import numpy as np
        x = np.frombuffer(pcm, dtype="<i2").astype(np.float32)/32768
        if not self.online and trim:
            x = self.edges(x)
        if len(x) < 1600 or not self.lock.acquire(blocking=False):
            return ""
        try:
            stream = self.engine.create_stream()
            if self.online:
                for i in range(0, len(x), 960):
                    stream.accept_waveform(16000, x[i:i+960])
                    while self.engine.is_ready(stream):
                        self.engine.decode_stream(stream)
                stream.accept_waveform(16000, np.zeros(8000, dtype=np.float32))
                stream.input_finished()
                while self.engine.is_ready(stream):
                    self.engine.decode_stream(stream)
                return self.engine.get_result(stream).strip()
            stream.accept_waveform(16000, x)
            self.engine.decode_stream(stream)
            return stream.result.text.strip()
        finally:
            self.lock.release()

    @staticmethod
    def cue(value):
        from addressee_detector import command
        # CTC is never an alternate text input or grant. Reject a single syllable.
        return "stop" if len(command(value)) > 1 and direct_stop(value) else None

    def detect(self, pcm):
        if not pcm or len(pcm) > 96000:
            return None
        return self.cue(self.decode(pcm))


class NameGate:
    """Rejectable onset evidence for a local question, never a transcript or wake event."""

    digest = "a5325c53b9aa456b3e619bd7599fe620ee76fb7f493596976a4d0d57539c96a3"

    def __init__(self, so, root):
        words = Path(__file__).resolve().parents[1] / "runtime/names.txt"
        if (words.is_symlink() or not words.is_file() or
                hashlib.sha256(words.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != self.digest):
            raise ValueError("missing or modified runtime/names.txt")
        cfg = {k: str(root / (k+SUFFIX)) for k in ("encoder", "decoder", "joiner")}
        cfg.update(tokens=str(root/"tokens.txt"), num_threads=1)
        # Separate sessions from the stop monitor. These two views share weights.
        self.spot = so.KeywordSpotter(**cfg, keywords_file=str(words))
        self.open = so.OnlineRecognizer.from_transducer(**cfg)
        self.lock = threading.Lock()

    @staticmethod
    def witness(result, pad, family):
        tokens = result["tokens"]
        stamps = result["timestamps"]
        scores = result["ys_probs"]
        key = ["b", "ǐ", "àn"] if family == "彼岸" else ["ā", "àn"]
        if len(tokens) != len(stamps) or len(tokens) != len(scores):
            return False
        for i in range(5):
            end = i+len(key)
            if tokens[i:end] != key or end >= len(tokens):
                continue
            start, last = stamps[i]-pad/16000, stamps[end-1]-pad/16000
            weights = scores[i:end]
            return (-.10 <= start <= .72 and start <= last <= 1.05
                    and all(math.isfinite(s) and -2.4 <= s <= 0 for s in weights)
                    and sum(weights) >= -1.3*len(weights))
        return False

    def keyword(self, x, pad):
        import numpy as np
        s = self.spot.create_stream()
        s.accept_waveform(16000, np.pad(x, (pad, 9600)))
        s.input_finished()
        hits = []
        while self.spot.is_ready(s):
            self.spot.decode_stream(s)
            key = self.spot.get_result(s)
            if key:
                if key not in {"彼岸", "小彼岸", "阿岸"} or hits:
                    return None
                hits.append(key.removeprefix("小"))
                self.spot.reset_stream(s)
        return hits[0] if hits else None

    def match(self, pcm):
        import numpy as np
        if not 9600 <= len(pcm) <= 96000 or not self.lock.acquire(False):
            return False
        try:
            x = np.frombuffer(pcm, dtype="<i2").astype(np.float32)/32768
            family = self.keyword(x, 0)
            if not family or self.keyword(x, 4800) != family:
                return False
            # Temporal alignment probes, not independent confidence votes.
            for pad in (0, 1600, 4800, 8000):
                s = self.open.create_stream()
                s.accept_waveform(16000, np.pad(x, (pad, 8000)))
                s.input_finished()
                while self.open.is_ready(s):
                    self.open.decode_stream(s)
                result = json.loads(self.open.get_result_as_json_string(s))
                if self.witness(result, pad, family):
                    return True
            return False
        finally:
            self.lock.release()


OPEN_ZH = {
    "encoder.int8.onnx": "5ac51e27981bb4dab01bb9be4958453ba50c3b61c063ddda0eab23fd3671aa4f",
    "decoder.onnx": "06522ad63cec0fdf6809f4e1db9bb4f7d710c34582e3b35db62ac60eccafac7e",
    "joiner.int8.onnx": "b34584dc6f561089e1d747fedebb3765f2caa72c927ef54d7ca55e5ae40a814b",
    "tokens.txt": "6193c7ea1c96d0d9a1e9652789b40d13a8a913b434a5451e93158f5a09fd6652",
}


class OpenChinese:
    """One additional unrestricted greedy transducer. No keyword graph or transcript edits."""

    def __init__(self, path):
        root = checked(path, OPEN_ZH)
        import sherpa_onnx as so
        self.lock = threading.Lock()
        self.engine = so.OnlineRecognizer.from_transducer(
            encoder=str(root/"encoder.int8.onnx"), decoder=str(root/"decoder.onnx"),
            joiner=str(root/"joiner.int8.onnx"), tokens=str(root/"tokens.txt"),
            num_threads=1, provider="cpu", decoding_method="greedy_search")

    def decode(self, pcm):
        import numpy as np
        if not pcm or len(pcm) > 96000 or not self.lock.acquire(False):
            return {}
        try:
            engine = self.engine
            s = engine.create_stream()
            x = np.frombuffer(pcm, dtype="<i2").astype(np.float32)/32768
            for i in range(0, len(x), 960):
                s.accept_waveform(16000, x[i:i+960])
                while engine.is_ready(s):
                    engine.decode_stream(s)
            s.accept_waveform(16000, np.zeros(8000, dtype=np.float32))
            s.input_finished()
            while engine.is_ready(s):
                engine.decode_stream(s)
            return json.loads(engine.get_result_as_json_string(s))
        finally:
            self.lock.release()

    @staticmethod
    def confident(result):
        # Scores are a rejection guard, never a probability of user identity.
        values = result.get("ys_probs", [])
        text = result.get("text", "")
        return bool(text and len(values) == len(result.get("tokens", [])) >= 2
                    and all(math.isfinite(p) and -2.4 <= p <= 0 for p in values)
                    and sum(values) >= -1.3*len(values))

    @staticmethod
    def covers(result, pcm):
        """Reject an endpoint horizon of speech without any aligned tokens.

        Transducers can emit a boundary at t=0 and only transcribe the end.
        Check internal gaps as well as both ends. Silence alone is not a gap.
        """
        ticks = result.get("timestamps")
        if (not isinstance(ticks, list) or not ticks or len(ticks) != len(result.get("tokens", []))
                or not pcm or len(pcm) % 2 or len(pcm) > 96000):
            return False
        samples = array("h", pcm)
        duration = len(samples)/16000
        if (any(type(t) not in (int, float) or not 0 <= t <= duration+.5 for t in ticks)
                or ticks != sorted(ticks)):
            return False
        start = 0
        voiced = 0
        for t in [*ticks, duration+.5]:
            end = min(len(samples), round(t*100)*160)
            active = sum(sum(x*x for x in samples[pos:pos+160]) >= 450**2*160
                         for pos in range(start, end-159, 160))
            if active*10 >= 420:
                return False
            voiced += active
            start = end
        return voiced > 0
