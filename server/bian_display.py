"""Optional, display-only Bian V3 cues over the existing authenticated Hub pairing.

Only outbound TTS is metered. The controller stores no audio or transcripts.
It never sends movement, device tools, wake commands or inbound mic data.
"""
import asyncio
import hashlib
import json
import math
import time
from array import array
from collections import deque
from pathlib import Path

MARKER = Path(__file__).resolve().parents[2] / "data/bian_display_v1.json"
PROFILE = "star-27-mouth-3"
MOODS = frozenset("""
    neutral relaxed sleepy happy confident delicious laughing funny cool winking silly
    loving kissy embarrassed thinking confused surprised shocked crying sad angry
    listening speaking greeting cheering bored nodding
""".split())
MOUTHS = ("mouth_rest", "mouth_round", "mouth_wide")
ALLOWED = MOODS.union(MOUTHS)


def enabled(device_id, marker=MARKER):
    """A local capability record is required in addition to Hub pairing."""
    try:
        data = json.loads(marker.read_text("utf-8"))
        key = hashlib.sha256(device_id.lower().encode()).hexdigest()[:12]
        return (isinstance(data, dict) and data.get("profile") == PROFILE
                and data.get("device") == key)
    except (OSError, ValueError, AttributeError):
        return False


async def speaker_level(conn):
    """Read one scalar from the paired device, without setting volume or delaying TTS."""
    client = getattr(conn, "mcp_client", None)
    if not client or not getattr(conn, "_bian_display", None) or conn.need_bind:
        return None
    try:
        for _ in range(40):
            if conn.stop_event.is_set() or not conn.websocket:
                return None
            if await client.is_ready():
                break
            await asyncio.sleep(0.1)
        else:
            return None
        # Only the device's actual status tool is permitted. Never match by description.
        name = next((key for key, raw in client.name_mapping.items()
                     if raw == "self.get_device_status"), None)
        if not name or not client.has_tool(name):
            return None
        from core.providers.tools.device_mcp.mcp_handler import call_mcp_tool
        response = await call_mcp_tool(conn, client, name, {}, timeout=2)
        status = json.loads(response) if isinstance(response, str) else response
        level = status["audio_speaker"]["volume"]
        if type(level) is int and 0 <= level <= 100:
            return level
    except Exception:
        pass
    return None


async def discover(conn, request):
    state = await asyncio.to_thread(request, conn.device_id, "hello")
    if (not state.get("paired") or conn.need_bind or getattr(conn, "conn_from_mqtt_gateway", False)
            or not enabled(conn.device_id) or conn.stop_event.is_set()):
        return
    if getattr(conn, "_bian_display", None) is None:
        conn._bian_display = Display(conn)
        conn._bian_display.start("greeting")
        conn.logger.bind(tag=__name__).info("[bian-display] paired profile ready")
        volume = await speaker_level(conn)
        if volume is not None:
            conn.logger.bind(tag=__name__).info(f"[bian-audio] speaker_volume={volume}")


class Envelope:
    """Adaptive RMS with silence hysteresis. One value per decoded Opus packet."""
    def __init__(self):
        self.peak = 1200
        self.silent = 0
        self.level = 0

    def measure(self, pcm):
        samples = array("h", pcm)
        rms = math.sqrt(sum(x*x for x in samples) / max(1, len(samples)))
        self.peak = max(650, rms, self.peak * 0.97)
        if rms < max(100, self.peak * 0.06):
            self.silent += len(samples)
            if self.silent >= 1440:  # 90 ms at 16 kHz
                self.level = 0
        else:
            self.silent = 0
            self.level = 2 if rms >= self.peak * (0.46 if self.level == 2 else 0.63) else 1
        return MOUTHS[self.level]


class Display:
    def __init__(self, conn):
        self.conn = conn
        self.task = None
        self.last = None
        self.last_sent = -1.0
        self.frames = deque(maxlen=24)  # only timestamps and names, never raw Opus
        self.decoder = None
        self.tracker = Envelope()
        self.mode = "idle"
        self.since = time.monotonic()
        self.mood = None
        self.emitted = 0
        self.packets = 0
        self.levels = set()
        self.audio_sid = None
        self.next_due = 0
        self.last_packet = 0
        self.pose = MOUTHS[0]
        self.fallback = False

    def start(self, mode="thinking"):
        self._reset()
        self.mode = mode
        self.since = time.monotonic()
        self.mood = None
        self.packets = self.emitted = 0
        self.levels.clear()
        self._ensure()

    def _ensure(self):
        if self.task is None or self.task.done():
            self.task = asyncio.create_task(self._animate())

    def _reset(self):
        self.frames.clear()
        self.decoder = None
        self.next_due = self.last_packet = 0
        self.tracker = Envelope()
        self.pose = MOUTHS[0]
        self.audio_sid = None
        self.fallback = False

    def cue(self, emotion):
        if emotion in MOODS and self.mode in ("greeting", "thinking", "talk"):
            self.mood = emotion

    def feed(self, packet, sid):
        if self.conn.client_abort or sid != self.conn.sentence_id or not packet:
            return
        now = time.monotonic()
        if self.mode != "talk" or self.audio_sid != sid:
            self._reset()
            self.mode = "talk"
            self.audio_sid = sid
            self.since = now
            self._ensure()
        self.packets += 1
        self.last_packet = now
        if self.fallback:
            return
        try:
            if self.decoder is None:
                import opuslib_next
                self.decoder = opuslib_next.Decoder(16000, 1)
            pcm = self.decoder.decode(bytes(packet), 1920)
            pose = self.tracker.measure(pcm)
            # The first five packets can be flushed at once. Preserve their
            # playback spacing, with bounded catch-up after a stalled stream.
            due = max(now + 0.055, min(self.next_due, now + 0.45))
            self.next_due = due + len(pcm) / 32000
            self.frames.append((due, pose))
        except Exception:
            self.fallback = True
            self.frames.clear()
            self.conn.logger.bind(tag=__name__).warning("[bian-display] using timed speaking animation")

    def finish(self, aborted=False):
        if self.mode == "talk" and not aborted and self.audio_sid != self.conn.sentence_id:
            return
        if self.packets:
            self.conn.logger.bind(tag=__name__).info(
                f"[bian-display] packets={self.packets} mouth_changes={self.emitted} "
                f"poses={len(self.levels)} fallback={int(self.fallback)} aborted={int(aborted)}")
        self._reset()
        self.mode = "abort" if aborted else "settle"
        self.since = time.monotonic()
        self._ensure()

    def desired(self, now):
        elapsed = now - self.since
        if self.mode == "talk":
            if self.conn.client_abort or self.audio_sid != self.conn.sentence_id:
                return "neutral"
            while self.frames and self.frames[0][0] <= now:
                self.pose = self.frames.popleft()[1]
            if now > max(self.next_due, self.last_packet) + 0.21:
                return "mouth_rest"
            return "speaking" if self.fallback else self.pose
        if self.mode == "thinking" and elapsed < 25:
            return "thinking"
        if self.mode == "greeting" and elapsed < 1.4:
            return "greeting"
        if self.mode == "settle" and elapsed < 1.15:
            return self.mood or "nodding"
        if self.mode == "abort":
            return "neutral"
        if elapsed < 6:
            return "listening"
        if elapsed < 13:
            return "relaxed"
        # The long idle GIF handles glances and blinks on the device itself.
        # No background traffic is needed when idle.
        return "neutral"

    async def _animate(self):
        try:
            while self.conn.websocket and not self.conn.stop_event.is_set():
                now = time.monotonic()
                pose = self.desired(now)
                if pose not in ALLOWED:
                    return
                if pose != self.last and now - self.last_sent >= 0.14:
                    await asyncio.wait_for(self.conn.websocket.send(json.dumps(
                        {"type": "llm", "emotion": pose, "session_id": self.conn.session_id})), 0.45)
                    self.last = pose
                    self.last_sent = time.monotonic()
                    if pose in MOUTHS:
                        self.emitted += 1
                        self.levels.add(pose)
                if self.mode != "talk" and self.last == "neutral" and pose == "neutral":
                    return
                await asyncio.sleep(0.032 if self.mode == "talk" else 0.075)
        except Exception:
            # Display failure must never block audio delivery, nor suppress the
            # server's regular emotion messages for the rest of this session.
            self.conn._bian_display = None
            self.conn.logger.bind(tag=__name__).warning("[bian-display] disabled for this session")
