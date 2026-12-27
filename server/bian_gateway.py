"""Standalone Bian device gateway. The reader always stays free for abort and MCP."""

import asyncio
from collections import deque
from bian_dialogue import quick_reply
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
import hashlib
import hmac
import json
import os
import re
import sys
import time
import uuid
from urllib.parse import urlsplit

from bian_manual import BoardControl
from bian_phase import Timeline, origin
from bian_acoustic import Monitor, Playback
import bian_agent
import bian_apps
import bian_owner
import bian_status
import bian_identity as identity
from addressee_detector import device_address, guard_wake, NAME, command, compact, direct_stop, route
from aiohttp import ClientTimeout, ClientSession, UnixConnector, ClientError, WSMsgType, web
from bian_link import PAIRING_PROTOCOL, Broker, authenticated, record, secret
from bian_media import Codec, Segment, UtteranceTooLong, frame, unframe
from bian_meter import Meter
from bian_limits import Deliveries
from bian_speech import PendingSpeech
from bian_worker import Lane, SpeechUnavailable
from bian_providers import Providers, Unavailable

WS_HEARTBEAT = 10


def log_event(event, **fields):
    """Emit numeric/reason-only telemetry to stderr. Never log text, identity or credentials."""
    safe = {"event": str(event), "at": int(time.time())}
    for k, v in fields.items():
        if type(v) in (int, float, bool) or v is None:
            safe[k] = v
        elif isinstance(v, str) and k in ("reason", "status", "uplink", "firmware"):
            safe[k] = v
        elif isinstance(v, dict) and k in ("stages", "board"):
            safe[k] = {
                sk: sv for sk, sv in v.items()
                if type(sv) in (int, float, bool) or (sk == "firmware" and isinstance(sv, str))
            }
    try:
        sys.stderr.write("bian_event " + json.dumps(safe, separators=(",", ":"), sort_keys=True) + "\n")
        sys.stderr.flush()
    except OSError:
        pass


def status_question(text):
    """Only a complete read-only question. This never decides who was addressed."""
    return bool(bian_status.question(text))


def compact_tail(pcm, duration):
    """Keep every nonzero 24 kHz sample, plus at least 60 ms for encoder drain."""
    used = len(pcm.rstrip(b"\0"))
    if not used:
        return pcm
    size = duration * 48
    return pcm[:((used + 60 * 48 + size - 1) // size) * size]


def speech_parts(text):
    """Keep short openers attached. Split only at punctuation, never inside a word."""
    if len(text) <= 18:
        return [text]
    parts = []
    while len(text) > 18:
        cuts = [m.end() for m in re.finditer(r"[，。？！；、：!?;]+[”’」』]*", text)
                if 8 <= m.end() <= 20 and len(text) - m.end() >= 6]
        if not cuts:
            break
        cut = min(cuts, key=lambda i: abs(i - 14))
        parts.append(text[:cut])
        text = text[cut:]
    parts.append(text)
    # Avoid starting to play a very short clause before a much longer one is ready.
    for i in range(len(parts)-1, 0, -1):
        if len(parts[i]) > len(parts[i-1]) * 1.35:
            parts[i-1:] = ["".join(parts[i-1:])]
    return parts


class ReadTurn:
    """Consume a single conversational opportunity, never an action grant."""

    def __init__(self, voice):
        self.voice = voice
        self.until, previous = voice.read_until, voice.read_scope
        voice.forget_read()  # even a cancelled, malformed or saturated next turn consumes it
        self.revision = voice.read_revision
        self.scope = self.identity()
        self.prior = previous[1] if previous and self.matches(previous[0]) else None
        self.explicit_until = float("inf")
        self.epoch = None

    def mark(self, stage):
        if self.voice.trace:
            self.voice.trace.add(stage, self.voice.rx_frames)

    def identity(self):
        v = self.voice
        return (v.session, v.g.device, v.g.alias, v.speaker, v.g.link.socket)

    def matches(self, scope):
        return scope[-1] is self.scope[-1] and scope[:-1] == self.scope[:-1]

    def current(self):
        v = self.voice
        return (v.read_revision == self.revision and self.matches(self.identity())
                and time.monotonic() < self.explicit_until
                and v.g.active is v and not v.ws.closed and v.valid() and not v.block_shared)

    def available(self):
        return bool(self.prior and time.monotonic() < self.until and self.current())

    async def answer(self, kind, turn, *, inherit=False, open_window=True):
        v = self.voice

        def accept(epoch):
            self.epoch = None
            if not self.current() or (inherit and (not self.available() or epoch != self.prior)):
                self.mark("read_expired" if inherit and time.monotonic() >= self.until else "read_changed")
                return False
            self.epoch = epoch
            return True

        if not self.current() or (inherit and not self.available()):
            return "ignored"
        fresh_until = time.monotonic() + bian_status.MAX_AGE
        if kind == "greeting":
            # An explicit local greeting needs no bridge. Inheritance does.
            epoch = await bian_status.pairing(v)
            if not accept(epoch):
                return "ignored"
            reply, outcome = "我在。", "replied"
        else:
            def limit(seconds):
                nonlocal fresh_until
                fresh_until = min(fresh_until, time.monotonic() + seconds)

            reply, outcome = await bian_status.query(v, kind, turn, accept=accept, freshness=limit)
            self.mark("read_verified" if outcome == "verified" else "read_unavailable")
        if not self.current() or (inherit and (not self.available() or self.epoch != self.prior)):
            return "ignored"

        async def ready():
            # Speech synthesis can outlast both the read and its pairing. No
            # second device call, no replay and no blocking of the ACK reader.
            valid = self.available if inherit else self.current
            if not valid():
                self.mark("read_expired" if inherit and time.monotonic() >= self.until else "read_changed")
                return False
            if inherit or outcome == "verified":
                if await bian_status.pairing(v) != self.epoch or not valid():
                    self.mark("read_changed")
                    return False
            if outcome == "verified" and time.monotonic() >= fresh_until:
                self.mark("read_stale")
                return False
            return True

        await v.say(reply, turn, bound=ready)
        self.mark("read_complete")
        if (open_window and not inherit and outcome in ("verified", "replied") and self.epoch
                and self.current() and not v.barge.voice_ms and not v.segment.voice_ms):
            v.read_scope = self.scope, self.epoch
            v.read_until = time.monotonic() + 6
            self.mark("read_open")
        return outcome


class Gateway:
    def __init__(self, config):
        self.cfg = config
        if "turn_monitor" in config and (config["turn_monitor"] is not True or config.get("device_models") is not True):
            raise ValueError("turn monitoring requires registered voice mode")
        if "cloud_speech" in config and (config["cloud_speech"] != "claire" or config.get("voice_flow") is not True):
            raise ValueError("expected opt-in shared speech")
        if "voice_flow" in config and (config["voice_flow"] is not True or config.get("device_models") is not True):
            raise ValueError("voice_flow requires device_models")
        if "device_models" in config and (config["device_models"] is not True or
                not config.get("registry") or config.get("software_only") or config.get("text_input")
                or config.get("address") != "enforce" or config.get("share_context")
                or any(k in config for k in ("llm", "fallback", "ag", "qwen"))):
            raise ValueError("expected registered voice-only shared model route")
        if type(config.get("voice_timing",False)) is not bool:
            raise ValueError("voice_timing must be boolean")
        self.software_only = config.get("software_only", False)
        software = config.get("software_owner", False)
        if (type(self.software_only) is not bool or type(software) is not bool
                or software and not bian_owner.settings(config)):
            raise ValueError("software access requires owner settings")
        if self.software_only:
            if (not software or any(key in config for key in (
                    "registry", "advertise", "legacy_discovery", "offer_release", "asr", "tts",
                    "require_voice", "agent", "condition_reads", "fallback", "ota_port"))
                    or config.get("llm") and not bian_owner.local(config, "llm")):
                raise ValueError("use software_owner without board settings or a remote primary/fallback")
            self.registry = self.token = self.device = self.client = self.ident = self.alias = None
        else:
            self.registry = config.get("registry")
            if "registry" in config and not self.registry:
                raise ValueError("missing device registry")
            self.token = None if self.registry else secret("BIAN_ROVER_TOKEN")
            self.device = os.environ["BIAN_DEVICE_ID"].lower()
            self.client = os.environ["BIAN_CLIENT_ID"]
            if (
                not self.device
                or not self.client
                or not self.device.isascii()
                or not self.client.isascii()
            ):
                raise ValueError("empty rover identity")
            self.ident = identity.key(self.device, self.client)
            credential = (identity.active(self.registry, self.ident) if self.registry
                          else identity.digest(self.token))
            if not credential:
                raise ValueError("register the device before startup")
            self.alias = self.pair_id(credential)
            self.endpoint = config["advertise"]
            u = urlsplit(self.endpoint)
            if (
                not u.hostname
                or u.username
                or u.password
                or u.query
                or u.fragment
                or not (
                    u.scheme == "wss"
                    or (u.scheme == "ws" and u.hostname in ("127.0.0.1", "::1"))
                )
            ):
                raise ValueError("advertise a wss endpoint or ws loopback")
        self.link = Broker(
            secret("BIAN_LINK_TOKEN") if config.get("bridge") is True else None
        )
        if self.link.token and (
            self.link.token == self.token
            or (
                self.registry
                and identity.digest(self.link.token)
                == identity.active(self.registry, self.ident)
            )
        ):
            raise ValueError("use separate credentials")
        if config.get("offer_release"):
            if not self.registry or config.get("legacy_discovery"):
                raise ValueError("updates require signed-board registry mode")
            identity.route(config["offer_release"]["url"], "https")
            if not re.fullmatch(r"[0-9]{1,5}(?:[.][0-9]{1,5}){2}", config["offer_release"]["version"]):
                raise ValueError("invalid release version")
            offer = config["offer_release"]
            if "reboot_idle" in offer:
                v = offer["version"]
                if (type(offer["reboot_idle"]) is not bool
                        or not re.fullmatch(r"5(?:[.](?:0|[1-9][0-9]{0,4})){2}", v)
                        or offer["url"] != f"https://bian.hclogo.cn/bian/firmware/{v}.bin"):
                    raise ValueError("invalid V5 release route")
        self.version = config.get("version", 1)
        if self.version not in (1, 2, 3):
            raise ValueError("unsupported protocol")
        self.mode = config.get("address", "enforce")
        if self.mode not in ("legacy", "shadow", "enforce"):
            raise ValueError("invalid addressing mode")
        self.providers = Providers(config)
        budget = self.providers.budget
        self.delivery = Deliveries(budget.path, "gateway:" + (self.ident or "software")) if budget.limit else None
        self.meter = Meter(config.get("journal"), config.get("prices"), role="gateway")
        self.active = None
        # Per-process totals only. A rover can close its socket between utterances.
        self.last_disconnect = None
        self.rover_events = dict(discovery_auth=0, ws_auth=0, hello=0)
        self.software = bian_owner.Console(self, software=True) if software else None
        self.console = (self.software if self.software_only else
                        bian_owner.Console(self) if bian_owner.settings(config) else None)
        self.seen = {}
        self.stop_workers = None
        self.stop_slots = asyncio.BoundedSemaphore(2)

    def pair_id(self, credential):
        # Different client or rotated credential always requires a new desktop decision.
        # Send neither raw identifiers nor the registry fingerprint over the bridge.
        # A pre-negotiation Hub could also have persisted a 32-character digest.
        # A protocol upgrade requires consent, unlike a same-version reconnect.
        return hmac.new(credential.encode("ascii"), (PAIRING_PROTOCOL+":"+self.ident).encode("ascii"),
                        hashlib.sha256).hexdigest()[:32]

    def speech_fault(self):
        voice = self.active
        if not voice:
            return
        voice.forget_read()
        voice.wake_until = voice.wake_start = voice.wake_cap = 0
        self.revoke_simulation(voice)

    @staticmethod
    def revoke_simulation(voice):
        control = voice.control
        # No unprompted command to the legacy car. Invalidate the simulation
        # lease synchronously. Never replace an already outstanding stop/ACK.
        if (control.mode=="sim-v1" and (control.ticket or control.busy)
                and not control.stopping and not voice.stops):
            control.invalidate()
            job = asyncio.create_task(control.stop(requested=control.clock()))
            voice.fault_stop = voice.capture_id, job
            voice.stops.add(job)
            job.add_done_callback(voice.stops.discard)
            return True
        return False

    async def start_workers(self, app):
        for worker in self.providers.workers.values():
            worker.fault = self.speech_fault
            worker.start()

    async def check_workers(self):
        workers = self.providers.workers.values()
        try:
            await self.start_workers(None)
            await asyncio.gather(*(w.started.wait() for w in workers))
            if not all(w.available for w in workers):
                raise ValueError("local speech process failed to initialize")
        finally:
            await self.close_stop_workers(None)

    async def stop_work(self, fn, *args):
        # A saturated ordinary inference pool must not queue the independent
        # detector. One pair per gateway, shared across reconnects, lazy startup.
        if self.stop_workers is None:
            self.stop_workers = ThreadPoolExecutor(max_workers=2, thread_name_prefix="stop")
        # ThreadPoolExecutor queues are unbounded and cancelling an asyncio
        # waiter cannot interrupt native work. Reserve before submitting and
        # return the slot only when the worker really finishes.
        await self.stop_slots.acquire()
        try:
            job = asyncio.get_running_loop().run_in_executor(
                self.stop_workers, copy_context().run, fn, *args)
        except BaseException:
            self.stop_slots.release()
            raise

        def finished(result):
            self.stop_slots.release()
            if not result.cancelled():
                result.exception()

        job.add_done_callback(finished)
        return await asyncio.shield(job)

    async def close_stop_workers(self, app):
        if hasattr(self,"providers"):
            await asyncio.gather(*(w.close() for w in getattr(self.providers,"workers",{}).values()))
        if self.stop_workers:
            self.stop_workers.shutdown(wait=False, cancel_futures=True)
            self.stop_workers = None

    async def flush_usage(self, app):
        await self.meter.drain()

    def identify(self, request):
        device = request.headers.get("Device-Id", "").lower()
        client = request.headers.get("Client-Id", "")
        return (
            device.isascii()
            and client.isascii()
            and hmac.compare_digest(device, self.device)
            and hmac.compare_digest(client, self.client)
        )

    async def ota(self, request):
        if not self.identify(request):
            raise web.HTTPForbidden()
        proof = self.registry and identity.authorize(request, self.registry, self.ident)
        if self.registry and not proof and self.cfg.get("legacy_discovery") is not True:
            raise web.HTTPForbidden()
        await request.read()
        if proof:
            self.rover_events["discovery_auth"] += 1
        # Preserve the provisioned WS credential in NVS. OTA identifiers are not secrets.
        response = {
            "websocket": {"url": self.endpoint, "version": self.version},
            "server_time": {"timestamp": int(time.time() * 1000), "timezone_offset": 0},
        }
        if (
            self.registry
            and self.cfg.get("offer_release")
            and identity.authorize(request, self.registry, self.ident)
        ):
            item = self.cfg["offer_release"]
            response["firmware"] = {
                "version": item["version"],
                "url": identity.route(item["url"], "https"),
            }
        return web.json_response(response, headers={"Cache-Control": "no-store"})

    def duplicate(self, key, period):
        now = time.monotonic()
        self.seen = {k: exp for k, exp in self.seen.items() if exp > now}
        if key in self.seen or len(self.seen) >= 1024:
            return True
        self.seen[key] = now + period
        return False

    async def socket(self, request):
        proof = (
            identity.authorize(request, self.registry, self.ident)
            if self.registry
            else authenticated(request, self.token)
        )
        if not self.identify(request) or not proof:
            raise web.HTTPUnauthorized()
        version = request.headers.get("Protocol-Version", "1")
        if version not in ("1", "2", "3"):
            raise web.HTTPBadRequest()
        ws = web.WebSocketResponse(max_msg_size=65536, heartbeat=WS_HEARTBEAT, compress=False)
        await ws.prepare(request)
        peer = Voice(self, ws, int(version))
        self.rover_events["ws_auth"] += 1
        peer.proof = proof
        if peer.trace:
            peer.trace.loop.start()

        async def watch():
            while not ws.closed:
                await asyncio.sleep(0.5)
                if not peer.valid():
                    peer.cancel()
                    await ws.close(code=1008)
                    return

        watcher = asyncio.create_task(watch()) if self.registry else None
        try:
            await peer.hello(await ws.receive_json(timeout=6))
            if not peer.valid():
                raise ConnectionError("registration expired")
            self.alias = self.pair_id(proof if self.registry else identity.digest(self.token))
            previous, self.active = self.active, peer
            self.rover_events["hello"] += 1
            if self.registry:
                log_event("ws_hello", ws_auth=self.rover_events["ws_auth"],
                          hello=self.rover_events["hello"], uplink=peer.uplink, version=peer.version)
            self.link.control = peer.control
            if previous:
                previous.control.invalidate()
                previous.retire_keyword()
                previous.cancel()
                await previous.ws.close()
            await peer.read()
        except (ValueError, TypeError, KeyError, TimeoutError, AttributeError) as exc:
            if self.registry:
                log_event("ws_error", code=1002, reason=type(exc).__name__)
            await ws.close(code=1002)
        except (ConnectionError, OSError) as exc:
            if self.registry:
                log_event("ws_error", code=1011, reason=type(exc).__name__)
            await ws.close(code=1011)
        finally:
            if peer.trace:
                peer.trace.loop.close()
            # Handler cancellation can interrupt the very first await on a client close.
            # Detach synchronously. Never clear a replacement peer from the old handler.
            detached = self.active is peer
            if detached:
                self.active = self.link.control = None
                # One volatile numeric snapshot. Never store media, text or identity.
                self.last_disconnect = dict(at=int(time.time()), code=ws.close_code or 0,
                    received=peer.rx_frames, decoded=peer.decoded_frames, segments=peer.segments,
                    listens=peer.listens, replies=peer.replies, board=peer.board_stats,
                    stages=dict(peer.stages))
                if self.registry:
                    log_event("ws_disconnect", code=ws.close_code or 0,
                              listens=peer.listens, received=peer.rx_frames,
                              decoded=peer.decoded_frames, segments=peer.segments,
                              replies=peer.replies, stages=dict(peer.stages),
                              board=peer.board_stats or {})
            peer.control.invalidate()
            peer.cancel()
            if watcher:
                watcher.cancel()
            cleanup = [peer.close()]
            if watcher:
                cleanup.append(watcher)
            if detached and self.link.socket is not None:
                cleanup.append(self.link.call(self.alias, "offline", peer_session=peer.session))
            await asyncio.shield(asyncio.gather(*cleanup, return_exceptions=True))
        return ws

    def application(self, side="both", *, preview_token=None):
        async def health(request):
            if preview_token is not None and not authenticated(request,preview_token):
                raise web.HTTPUnauthorized()
            voice = bool(self.cfg.get("asr") and self.cfg.get("tts"))
            bridge = self.link.socket is not None and not self.link.socket.closed
            ready = (voice or not self.cfg.get("require_voice")) and (
                not self.link.token or self.link.compatible or self.console is not None
            )
            workers = self.providers.workers
            credential = identity.active(self.registry, self.ident) if self.registry else None
            peer = self.active
            if peer and (peer.ws.closed or self.registry and peer.proof != credential):
                peer = None
            if (self.registry and not credential
                    or any(not w.available for w in workers.values())):
                ready = False
            return web.json_response(
                dict(
                    ok=True,
                    ready=ready,
                    voice_configured=voice,
                    speech_workers={name:w.report() for name,w in workers.items()},
                    journal_ok=not self.meter.errors,
                    uplink=peer.uplink if peer else "disconnected",
                    voice_stop_protection=False,
                    bridge=bridge,
                    owner_enabled=self.console is not None,
                    pairing_protocol=("compatible" if self.link.compatible else
                                      "upgrade_required" if bridge else "offline"),
                    device=peer is not None,
                    rover_events=dict(self.rover_events),
                    motion=False,
                ),
                status=503 if request.path == "/ready" and not ready else 200,
            )

        async def uplink(request):
            if not self.link.token or not authenticated(request, self.link.token):
                raise web.HTTPUnauthorized()
            if request.query.get("last") == "1":
                return web.json_response({"last_disconnect": self.last_disconnect},
                                         headers={"Cache-Control": "no-store"})
            peer = self.active
            if not peer or peer.ws.closed or not peer.valid():
                raise web.HTTPServiceUnavailable()
            return web.json_response(peer.uplink_summary(), headers={"Cache-Control": "no-store"})

        app = web.Application(client_max_size=65536)
        app.router.add_get("/health", health)
        app.router.add_get("/ready", health)
        if preview_token is not None:
            # Short-lived offline kit only. No discovery, WS, bridge or pages.
            if not preview_token or not self.console or self.link.token:
                raise ValueError("isolated check requires separate credentials and no bridge")
            self.console.routes(app,api_only=True)
            app.on_cleanup.append(self.flush_usage)
            return app
        if side != "ota":
            if self.console:
                self.console.routes(app)
            app.on_startup.append(self.start_workers)
            app.on_cleanup.append(self.close_stop_workers)
            app.on_cleanup.append(self.flush_usage)
            if not self.software_only:
                app.router.add_get("/xiaozhi/v1/", self.socket)
            if self.link.token:
                app.router.add_get("/bian/hub", self.link.connect)
                if not self.software_only:
                    app.router.add_get("/bian/uplink", uplink)
        if side != "voice" and not self.software_only:
            for method in ("GET", "POST"):
                app.router.add_route(method, "/xiaozhi/ota/", self.ota)
        return app


class Voice:
    def __init__(self, gateway, ws, version):
        self.g, self.ws, self.version = gateway, ws, version
        self.session = uuid.uuid4().hex
        self.trace = Timeline() if gateway.cfg.get("voice_timing") is True else None
        self.uplink = "unknown"
        self.stages = dict(relative_end=0, overlong=0, empty=0, recognized=0, ignored=0, failed=0, synthesis_failed=0)
        self.discard_capture = False
        self.hinted = False
        self.board_stats = None
        self.listens = self.replies = 0
        self.rx_frames = self.decoded_frames = self.playback_frames = 0
        self.segments = self.brake_requests = self.brake_acks = self.abort_revocations = 0
        self.control = BoardControl(self)
        self.stops = set()
        self.fault_stop = None
        self.scans = set()
        self.reference = self.monitor = None
        self.last_brake_source = None
        self.keyword_start = False
        self.keyword_until = 0.
        self.pending_keyword = None
        self.capture_id = 0
        self.cut = None
        self.retired = set()
        self.barge = Segment(gateway.cfg.get("threshold", 450))
        self.recognition = None
        self.segment = Segment(gateway.cfg.get("threshold", 450),
                               fine=gateway.cfg.get("asr", {}).get("fine_frames") is True,
                               weak_stop=gateway.cfg.get("asr", {}).get("weak_stop") is True)
        self.codec = self.task = self.discovery = None
        self.serial = 0
        self.calls = {}
        self.status_calls = set()
        self.tools = set()
        self.history = []
        self.pending_segments = deque()
        self.speech_onset = None
        self.turn_probe = None
        self.epoch = self.speaker = None
        self.block_shared = False
        self.last_reply = self.wake_until = self.wake_start = self.wake_cap = self.read_until = self.read_revision = 0
        self.read_scope = None
        self.manual = self.playing = self.listening = False
        self.manual_until = 0

    def device_voice_enabled(self):
        return bool(not self.g.providers.read_only and self.uplink == "button-half-v1"
                    and self.g.cfg.get("device_models") and not self.g.providers.guard)

    def clear_pending(self):
        while self.pending_segments:
            item = self.pending_segments.popleft()
            if item["recognition"]:
                item["recognition"].cancel()

    def valid(self):
        return not self.g.registry or self.proof == identity.active(
            self.g.registry, self.g.ident
        )

    async def send(self, kind, **fields):
        if asyncio.current_task() in self.retired:
            raise asyncio.CancelledError()
        if not self.valid():
            raise ConnectionError("registration expired")
        await self.ws.send_json(dict(type=kind, session_id=self.session, **fields))

    async def hello(self, data):
        params = data["audio_params"]
        if (
            data["type"] != "hello"
            or data.get("transport", "websocket") != "websocket"
            or data.get("version", self.version) != self.version
            or params["format"] != "opus"
            or params["sample_rate"] != 16000
            or params["channels"] != 1
        ):
            raise ValueError("unsupported client")
        if data.get("uplink") == "button-half-v1":
            self.uplink = "button-half-v1"
        self.codec = Codec(self.g.cfg.get("libopus"), params["frame_duration"])
        if self.g.cfg.get("asr", {}).get("acoustic_v2") is True:
            self.reference = Playback(self.g.cfg.get("libopus"), self.codec.duration)
        await self.send(
            "hello",
            manual=self.control.negotiate(data.get("manual")),
            version=self.version,
            transport="websocket",
            audio_params=dict(
                format="opus",
                channels=1,
                sample_rate=24000,
                frame_duration=self.codec.duration,
            ),
        )
        self.discovery = asyncio.create_task(
            self.discover(data.get("features", {}).get("mcp"))
        )

    async def rpc(self, method, **params):
        self.serial += 1
        key = self.serial
        result = self.calls[key] = asyncio.get_running_loop().create_future()
        if params.get("name") == bian_status.TOOL:
            self.status_calls.add(key)
        try:
            async with asyncio.timeout(2):
                await self.send(
                    "mcp",
                    payload=dict(jsonrpc="2.0", id=key, method=method, params=params),
                )
                if self.trace and key in self.status_calls:
                    self.trace.add("read_sent", self.rx_frames)
                return await result
        finally:
            self.calls.pop(key, None)
            self.status_calls.discard(key)

    async def discover(self, mcp):
        async def tools():
            if not mcp:
                return
            try:
                init = await self.rpc(
                    "initialize",
                    capabilities={},
                    protocolVersion="2024-11-05",
                    clientInfo=dict(name="bian", version="1"),
                )
                if not init.get("protocolVersion"):
                    return
                page = {}
                for _ in range(12):
                    result = await self.rpc("tools/list", **page)
                    for tool in result.get("tools", []):
                        if tool.get("name") in {
                            "self.chassis.move",
                            "self.chassis.get_status",
                            bian_status.TOOL,
                        }:
                            self.tools.add(tool["name"])
                    if not result.get("nextCursor"):
                        break
                    page = {"cursor": result["nextCursor"]}
            except (TimeoutError, TypeError, AttributeError, ConnectionError):
                return

        await asyncio.gather(self.sync_hub(), tools())

    async def sync_hub(self):
        if self.g.active is not self or self.ws.closed or not self.valid():
            return {}
        extra = {"peer_session": self.session}
        if self.g.cfg.get("condition_reads") is True:
            extra["sensor_session"] = self.session
        if self.g.cfg.get("agent") is True:
            extra["agent_session"] = self.session
        return await self.g.link.call(self.g.alias, "hello", **extra)

    def uplink_summary(self):
        # Volatile counters for this connection only. An ACK is never a physical observation.
        info = dict(uplink=self.uplink, voice_stop_protection=False, received=self.rx_frames,
                    button="advertised" if self.uplink == "button-half-v1" else "unknown",
                    playback_uplink="unavailable" if self.uplink == "button-half-v1" else "unknown",
                    battery="unknown",
                    status_tool="advertised" if bian_status.TOOL in self.tools else "unknown",
                    playback=self.playback_frames, decoded=self.decoded_frames,
                    skipped=self.rx_frames-self.decoded_frames, segments=self.segments,
                    voice_brakes=self.brake_requests, board_acks=self.brake_acks,
                    abort_revocations=self.abort_revocations)
        if self.board_stats is not None:
            info.update(board=self.board_stats, listens=self.listens, replies=self.replies,
                        stages=dict(self.stages))
        if self.trace:
            info["timing"] = self.trace.report()
        return info

    def forget_read(self):
        self.read_revision += 1
        self.read_until = 0
        self.read_scope = None

    def emergency(self):
        self.brake_requests += 1
        if self.trace:
            self.trace.add("stop_request", self.rx_frames)
        # A following abort/listen can cancel narration, never the brake itself.
        self.forget_read()
        # The fault path already invalidated this lease and began a stop.
        # Do not invalidate its in-flight ACK or send the same revocation twice.
        prior = self.fault_stop
        if prior and prior[0]==self.capture_id and not prior[1].done():
            job = asyncio.create_task(self.brake(pending=prior[1]))
            self.fault_stop = None
        else:
            self.control.invalidate()
            job = asyncio.create_task(self.brake(self.control.clock()))
        self.stops.add(job)
        job.add_done_callback(self.stops.discard)
        return job

    async def brake(self, requested=None, *, pending=None):
        # Never accept a direction from the caller. The V1.5 board has no
        # device-side fencing for already issued commands or delayed packets.
        if self.control.mode:
            outcome = (await asyncio.shield(pending) if pending is not None
                       else await self.control.stop(requested=requested))
            if outcome["ok"]:
                self.brake_acks += 1
                return "新板已受理撤权，未确认物理静止，请现场检查。", "accepted"
            return "新板撤权未确认，请立即现场停机。", "failed"
        unknown = ("刹车未确认，请立即现场停机。", "failed")
        if "self.chassis.move" not in self.tools:
            return unknown
        try:
            result = await self.rpc(
                "tools/call",
                name="self.chassis.move",
                arguments=dict(action="brake", speed=35, duration_ms=300),
            )
            data = json.loads(result["content"][0]["text"])
            if (
                result.get("isError")
                or data.get("ok") is not True
                or data.get("action") != "brake"
            ):
                return unknown
        except (
            TimeoutError,
            ConnectionError,
            TypeError,
            AttributeError,
            KeyError,
            IndexError,
            ValueError,
        ):
            return unknown
        if "self.chassis.get_status" in self.tools:
            try:
                async with asyncio.timeout(0.6):
                    result = await self.rpc(
                        "tools/call", name="self.chassis.get_status", arguments={}
                    )
                state = json.loads(result["content"][0]["text"])
                if (
                    not result.get("isError")
                    and state.get("moving") is False
                    and state.get("pwm_off", True) is True
                    and all(
                        type(state[k]) is int and state[k] == 0
                        for k in ("cur_left_pct", "cur_right_pct")
                    )
                ):
                    source = (
                        "PWM 寄存器确认关闭"
                        if state.get("pwm_off")
                        else "旧车仅反馈软件状态"
                    )
                    return (
                        f"刹车已受理，{source}，左右轮输出均为零，请现场确认静止。",
                        "accepted",
                    )
            except (
                TimeoutError,
                ConnectionError,
                TypeError,
                AttributeError,
                KeyError,
                IndexError,
                ValueError,
            ):
                pass
        return "刹车已受理，轮输出未确认，请现场停机检查。", "accepted"

    def cancel(self, *, playback_only=False):
        if self.task and not self.task.done():
            self.task.cancel()
        if playback_only:
            return  # A later receive segment can already own the monitor.
        self.clear_pending()
        self.keyword_start = False
        self.segment.clear()
        self.barge.clear()
        if self.monitor:
            if self.monitor.job is not asyncio.current_task():
                self.monitor.job.cancel()
            self.monitor = None
        if self.recognition:
            self.recognition.cancel()
            self.recognition = None

    def retire_keyword(self):
        # A monitor handed to process() is no longer self.monitor. Explicit
        # session boundaries must also retire its unfinished keyword work.
        # Already issued stop requests are separate, shielded tasks.
        if isinstance(self.g.providers.guard,Lane):
            # Abort, replacement or close invalidates the old capture. Wake a
            # stuck isolated detector now, never cancel an issued brake task.
            for scan in self.scans:
                if scan is not asyncio.current_task() and not scan.done():
                    scan.cancel()
        job, self.pending_keyword = self.pending_keyword, None
        if job and not job.done():
            job.cancel()

    async def close(self):
        if self.turn_probe:
            self.turn_probe.cancel()
            await asyncio.gather(self.turn_probe, return_exceptions=True)
        self.forget_read()
        self.capture_id += 1
        self.retire_keyword()
        self.cancel()
        if self.cut:
            self.cut.cancel()
            await asyncio.gather(self.cut,return_exceptions=True)
        for job in self.retired:
            job.cancel()
        if self.discovery:
            self.discovery.cancel()
        await asyncio.gather(
            *(t for t in (self.task, self.discovery, *self.stops, *self.retired) if t), return_exceptions=True
        )
        await asyncio.gather(*self.scans, return_exceptions=True)
        if self.reference:
            self.reference.close()
        if self.codec:
            self.codec.close()

    def release(self,task):
        self.retired.discard(task)
        if not task.cancelled():
            task.exception()

    async def cut_playback(self):
        await self.send("tts",state="stop")
        if self.trace:
            self.trace.add("cut_sent",self.rx_frames)

    async def interrupt(self, *, playback_only=False, defer=False):
        self.cancel(playback_only=playback_only)
        if self.task and defer and not self.task.done():
            # Provider cleanup can block. Never await it on the WS ACK reader.
            # Repeated cancellation must not leave an unbounded tail.
            if len(self.retired)>=2:
                for job in self.retired:
                    job.cancel()
            self.retired.add(self.task)
            self.task.add_done_callback(self.release)
            self.task = None
        elif self.task:
            await asyncio.gather(self.task, return_exceptions=True)
        if self.playing:
            self.playing = False
            if self.trace:
                self.trace.add("cancel_playback",self.rx_frames)
            # Keep the sole ACK reader free even when the peer stops reading
            # playback. Serialize the next narration behind this control frame.
            self.cut = asyncio.create_task(self.cut_playback())
            self.cut.add_done_callback(lambda task: None if task.cancelled() else task.exception())
        if self.cut and not defer:
            await asyncio.shield(self.cut)

    def scan(self, audio, playback=None, stop=None):
        guard = self.g.providers.guard
        if not guard or not audio or len(self.scans) >= 2:
            return None

        capture = self.capture_id
        async def check():
            if isinstance(guard,Lane):
                cue = await guard.infer([audio])
            else:
                cue = await self.g.stop_work(guard.detect, audio)
            if capture != self.capture_id or self.g.active is not self or self.ws.closed:
                return None, None
            brake = (stop or self.emergency)() if cue == "stop" else None
            if cue and playback is not None and playback is self.task and self.playing:
                await self.interrupt(playback_only=True)
            return cue, brake

        # Cancelling narration must not cancel the check for an already completed segment.
        job = asyncio.create_task(check())
        self.scans.add(job)
        def done(task):
            self.scans.discard(task)
            if not task.cancelled():
                task.exception()
        job.add_done_callback(done)
        return job

    def receive_audio(self, payload, segment, playback=None):
        pcm = self.codec.decode(unframe(self.version, payload))
        self.decoded_frames += 1
        if self.trace:
            self.trace.add("decoded", self.rx_frames,segment.first_voiced_frame)
        raw = pcm
        # After playback a ring of the previous answer is not an aligned mic reference.
        # Treat a fresh listening turn as near speech, with no speculative subtraction.
        if self.reference and playback:
            pcm = self.reference.clean(pcm)
        relative = (segment is self.segment and not self.manual
                    and self.uplink == "button-half-v1" and not self.g.providers.guard
                    and self.g.cfg.get("asr", {}).get("engine") == "vosk")
        done = segment.push(raw if playback else pcm, relative=relative)
        if relative and done and segment.silent_ms < 420:
            self.stages["relative_end"] += 1
        if segment.voice_ms and not segment.first_voiced_frame:
            segment.first_voiced_frame = self.rx_frames
            if segment is self.segment:
                self.speech_onset = time.monotonic()
            if segment is self.barge:
                # An overlap is already the next utterance, even when it is
                # echo. Its suffix must never seed a new conversation.
                self.forget_read()
                if self.trace:
                    self.trace.add("read_overlap", self.rx_frames, self.rx_frames)
            if self.trace:
                self.trace.add("overlap" if playback else "onset",self.rx_frames,self.rx_frames)
        if (segment is self.segment and not playback and segment.voice_ms >= 120
                and self.device_voice_enabled()):
            now = time.monotonic()
            if now < self.wake_until < self.wake_cap:
                self.wake_until = min(self.wake_cap, max(self.wake_until, now + 10))
        # Only the first segment of an explicitly opened listen window is
        # eligible. Never detach a suffix after a long quote or during playback.
        if self.keyword_start and not playback:
            self.keyword_start = False
            keywords = getattr(self.g.providers.recognizer, "keywords", None)
            if keywords and self.reference and not self.monitor and len(self.scans) < 2:
                self.monitor = Monitor(self)
                self.monitor.start_keywords(keywords)
        if self.monitor and self.monitor.window and not self.monitor.job.done() and not playback:
            self.monitor.window.feed(raw)
        if self.reference and segment.voice_ms:
            if not self.monitor and len(self.scans) < 2:
                self.monitor = Monitor(self, playback)
                self.monitor.feed(pcm if playback else bytes(segment.audio))
            elif self.monitor:
                self.monitor.feed(pcm if self.monitor.size or playback else bytes(segment.audio))
        if self.monitor and segment.first_voiced_frame:
            self.monitor.first = segment.first_voiced_frame
        return pcm, done

    def finish_playback_input(self):
        if self.trace and self.barge.voice_ms:
            self.trace.add("edge",self.rx_frames,self.barge.first_voiced_frame)
        pcm = self.barge.flush()
        if self.monitor:
            self.monitor.finish(pcm)
            self.monitor = None
        elif pcm:
            self.scan(pcm, self.task)

    async def read(self):
        while not self.ws.closed and self.g.active is self:
            # aiohttp may drain buffered messages without ever yielding. Give
            # ready stop work a turn, without awaiting a write or its own ACK.
            if self.stops or self.scans:
                await asyncio.sleep(0)
                if self.ws.closed or self.g.active is not self:
                    return
            msg = await self.ws.receive(timeout=120)
            if not self.valid():
                return
            if msg.type == WSMsgType.BINARY:
                self.rx_frames += 1
                if self.trace:
                    self.trace.add("rx",self.rx_frames,0)
                if self.playing:
                    self.playback_frames += 1
                if (self.playing or self.barge.voice_ms) and self.g.providers.guard:
                    _, done = self.receive_audio(msg.data, self.barge, self.task)
                    if done:
                        self.finish_playback_input()
                elif self.listening and not self.playing and not self.discard_capture:
                    try:
                        pcm, done = self.receive_audio(msg.data, self.segment)
                    except UtteranceTooLong:
                        if (self.uplink != "button-half-v1"
                                or self.g.providers.guard or self.g.cfg.get("asr", {}).get("engine") != "vosk"):
                            raise
                        # Never interpret the suffix of an overlong command. Keep
                        # transport and stop controls alive until a fresh listen.
                        self.stages["overlong"] += 1
                        self.discard_capture = True
                        self.wake_until = self.wake_start = self.wake_cap = self.manual_until = 0
                        self.forget_read()
                        self.retire_keyword()
                        await self.interrupt(defer=True)
                        continue
                    model = self.g.providers.recognizer
                    if model and self.segment.voice_ms:
                        if self.recognition is None:
                            self.recognition = PendingSpeech(
                                model,self.trace,self.segment.first_voiced_frame)
                            pcm = bytes(self.segment.audio)
                        self.recognition.feed(pcm)
                    if done and not self.manual:
                        await self.finish_segment()
                continue
            if msg.type != WSMsgType.TEXT:
                break
            obj = record(msg.data)
            kind = obj["type"]
            if obj.get("session_id", self.session) != self.session:
                continue
            if kind == "voice_stats":
                fields = ("detector", "local_frames", "wakes", "starts", "captured",
                          "read_failed", "encoded", "sent", "dropped", "reconnects")
                if all(type(obj.get(k)) is int and 0 <= obj[k] <= 0xffffffff for k in fields):
                    self.board_stats = {k: obj[k] for k in fields}
                    for k in ("cues", "outputs", "wake_pct", "mn_frames", "gap_ms", "rx_lost", "rewakes", "interrupts", "suppressed"):
                        if type(obj.get(k)) is int and 0 <= obj[k] <= 0xffffffff:
                            self.board_stats[k] = obj[k]
                    self.board_stats["at"] = int(time.time())
                    sent_ota_hint = False
                    version = obj.get("firmware")
                    if (isinstance(version, str) and re.fullmatch(r"5[.][0-9]{1,5}[.][0-9]{1,5}", version)
                            and type(obj.get("slot")) is int and obj["slot"] in (0x20000, 0x410000)
                            and type(obj.get("valid")) is int and obj["valid"] in (0, 1)):
                        self.board_stats.update(firmware=version, slot=obj["slot"], valid=obj["valid"])
                        if isinstance(obj.get("elf"), str) and re.fullmatch(r"[0-9a-f]{64}", obj["elf"]):
                            self.board_stats["elf"] = obj["elf"]
                        offer = self.g.cfg.get("offer_release") or {}
                        if (offer.get("reboot_idle") is True and self.g.registry and not self.hinted
                                and obj["valid"] and obj["detector"] == 1 and self.valid()
                                and tuple(map(int, version.split("."))) <
                                tuple(map(int, offer["version"].split(".")))):
                            self.hinted = True
                            sent_ota_hint = True
                            await self.send("ota_check", version=offer["version"])
                    if self.uplink == "button-half-v1" and not sent_ota_hint and not self.ws.closed:
                        # Refresh board downlink liveness and bidirectional NAT mapping.
                        await self.send("pong")
                continue
            if kind == "manual_ack":
                self.control.receive(obj)
            elif kind == "mcp":
                data = obj["payload"]
                if not isinstance(data, dict) or type(data.get("id")) is not int:
                    continue
                if data["id"] in self.status_calls and (
                    obj.get("session_id") != self.session or "error" in data or data.get("jsonrpc") != "2.0"
                ):
                    continue
                future = self.calls.get(data["id"])
                if (
                    future
                    and not future.done()
                    and isinstance(data.get("result", {}), dict)
                ):
                    future.set_result(data.get("result", {}))
            elif kind == "abort":
                # The transport may still deliver mic packets from the old
                # capture. A new listen event is required before decoding them.
                self.listening = self.manual = False
                if self.trace:
                    self.trace.add("abort",self.rx_frames,0)
                self.capture_id += 1
                # Cancellation retires unfinished detectors. Revoke an outstanding
                # simulated lease here, not on a late hypothesis in the next listen.
                if self.g.revoke_simulation(self):
                    self.abort_revocations += 1
                self.retire_keyword()
                self.forget_read()
                self.manual_until = self.wake_until = self.wake_start = self.wake_cap = self.last_reply = 0
                if self.g.cfg.get("device_models"):
                    self.history.clear()
                await self.interrupt(defer=True)
            elif kind == "listen":
                state = obj["state"]
                if state in ("start", "detect"):
                    if self.trace:
                        self.trace.add("listen",self.rx_frames,0)
                    self.capture_id += 1
                    self.retire_keyword()
                    await self.interrupt(defer=True)
                    now = time.monotonic()
                    self.keyword_until = now + 6
                    self.discard_capture = False
                    self.speech_onset = None
                    self.listens += 1
                    self.listening = True
                    self.keyword_start = True
                    self.manual = state == "start" and obj.get("mode") == "manual"
                    self.manual_until = now + 6 if self.manual else 0
                    if state == "detect":
                        window = 20 if self.device_voice_enabled() else 6
                        self.wake_start = now
                        self.wake_until = now + window
                        self.wake_cap = now + (30 if self.device_voice_enabled() else window)
                    else:
                        self.wake_start = self.wake_until = self.wake_cap = 0
                elif state == "stop":
                    if self.barge.voice_ms:
                        self.finish_playback_input()
                    await self.finish_segment()
                    self.listening = False
                elif state == "text" and self.g.cfg.get("text_input") is True:
                    text = obj["text"]
                    if not isinstance(text, str) or not 0 < len(text) <= 500:
                        raise ValueError()
                    await self.submit(text=text, event=obj.get("event_id"))

    async def observe_endpoint(self, pcm):
        # Observe only. Never delay stop controls or extend a listening grant.
        writer = None
        try:
            async with asyncio.timeout(0.6):
                reader, writer = await asyncio.open_unix_connection("/run/bian-turn/score.sock")
                writer.write(pcm)
                await writer.drain()
                writer.write_eof()
                score = (await reader.readexactly(1))[0]
                if score <= 100:
                    key = "turn_complete" if score >= 50 else "turn_pending"
                    self.stages[key] = self.stages.get(key, 0) + 1
        except (TimeoutError, OSError, asyncio.IncompleteReadError):
            self.stages["turn_unavailable"] = self.stages.get("turn_unavailable", 0) + 1
        finally:
            if writer:
                writer.close()

    async def finish_segment(self):
        first = self.segment.first_voiced_frame
        if self.trace and first:
            self.trace.add("edge",self.rx_frames,first)
        weak = self.segment.weak
        audio = self.segment.flush()
        recognition, self.recognition = self.recognition, None
        monitor, self.monitor = self.monitor, None
        if weak and not audio and self.reference:
            if not monitor and len(self.scans) < 2:
                monitor = Monitor(self)
            if monitor:
                monitor.weak = weak
        if monitor:
            monitor.finish(audio)
        if audio:
            self.segments += 1
            if (self.g.cfg.get("turn_monitor") is True and self.uplink == "button-half-v1"
                    and self.valid() and self.g.active is self and not self.block_shared
                    and not self.manual and time.monotonic() < self.wake_until
                    and len(audio) >= 12800 and (not self.turn_probe or self.turn_probe.done())):
                self.turn_probe = asyncio.create_task(self.observe_endpoint(audio[-256000:]))
            token = origin.set(first)
            try:
                await self.submit(audio=audio, recognition=recognition, monitor=monitor)
            finally:
                origin.reset(token)
        elif recognition:
            recognition.cancel()

    def _start_process(self, audio=b"", text="", event=None, recognition=None, monitor=None, *, brake=None, onset=None):
        def stop(source="primary"):
            nonlocal brake
            if brake is None:
                brake = monitor.stop(source) if monitor else self.emergency()
            return brake

        scan = monitor.job if monitor else self.scan(audio, stop=stop)
        read = ReadTurn(self)
        if len(self.retired) >= 2:
            # Bound stalled provider cleanup. Only the independent stop lanes
            # and already-issued brake may continue. Never queue another action.
            if recognition:
                recognition.cancel()
            return
        self.task = asyncio.create_task(self.process(
            audio, text, recognition, brake, scan, stop, monitor, read=read, event=event,
            onset=onset))
        if recognition:
            self.task.add_done_callback(lambda _: recognition.cancel())

    def _drain_pending(self):
        if (self.discard_capture or self.g.active is not self
                or self.ws.closed or not self.valid() or len(self.retired) >= 2):
            return
        while self.pending_segments:
            item = self.pending_segments.popleft()
            if item["capture"] != self.capture_id:
                if item["recognition"]:
                    item["recognition"].cancel()
                continue
            self._start_process(
                audio=item["audio"], recognition=item["recognition"],
                monitor=item["monitor"], onset=item["onset"])
            return

    async def submit(self, audio=b"", text="", event=None, recognition=None, monitor=None):
        if not audio and not text:
            return
        if event is not None and not direct_stop(text):
            if not isinstance(event, str) or not 0 < len(event) <= 64:
                raise ValueError()
            if self.g.duplicate("event:" + event, 120):
                return
        onset = self.speech_onset if audio else None
        if audio:
            self.speech_onset = None
        if audio and self.device_voice_enabled():
            if self.discard_capture:
                if recognition:
                    recognition.cancel()
                return
            if self.task and not self.task.done():
                # Never let a trailing noise/continuation segment cancel an in-flight
                # Vosk recognition or accepted half-duplex turn. Queue bounded segments
                # for the same capture; explicit abort/re-wake still interrupts immediately.
                while len(self.pending_segments) >= 3:
                    stale = self.pending_segments.popleft()
                    if stale["recognition"]:
                        stale["recognition"].cancel()
                self.pending_segments.append(dict(
                    audio=audio, recognition=recognition, monitor=monitor,
                    onset=onset, capture=self.capture_id))
                return
        brake = self.emergency() if text and direct_stop(text) else None
        await self.interrupt(defer=True)
        self._start_process(audio=audio, text=text, event=event, recognition=recognition,
                            monitor=monitor, brake=brake, onset=onset)

    async def process(self, audio, text, recognition=None, brake=None, scan=None, stop=None, monitor=None, *, read, event=None, onset=None):
        # Keep SQLite off the WS reader. Redelivery after a gateway restart
        # must not spend a second budget slot or replay a pending proposal.
        if event is not None and text and not direct_stop(text) and self.g.delivery:
            if await self.g.delivery.admit(event) != "new" or not read.current():
                return
        turn = self.g.meter.turn()
        asr_start = time.monotonic()
        status = "failed"
        turn_reason = ""
        device_voice = False
        was_cancelled = False
        try:
            evidence = {}
            if recognition:
                key = turn.attempt("asr", "local")
                try:
                    async with asyncio.timeout(self.g.providers.timeout):
                        if self.trace:
                            self.trace.add("normal_start",self.rx_frames)
                        text = await recognition.finish()
                        if self.trace:
                            self.trace.add("normal_done",self.rx_frames)
                finally:
                    turn.record(key, "local", seconds=len(audio) / 32000)
                if len(text) > 500:
                    raise ValueError()
            elif audio:
                text, evidence = await self.g.providers.transcribe(audio, turn)
            if (asyncio.current_task() in self.retired or
                    recognition and self.g.providers.workers and
                    (self.g.active is not self or self.ws.closed or not self.valid())):
                raise asyncio.CancelledError()
            if recognition and getattr(recognition, "brake", False) is True and stop:
                brake = stop("named_brake")
                await asyncio.shield(brake)
                status = "ignored"
                return
            if audio:
                self.stages["recognized" if text.strip() else "empty"] += 1
            speaker = evidence.pop("speaker", None)
            if speaker and self.speaker and speaker != self.speaker:
                self.history.clear()
                self.last_reply = 0
                self.block_shared = True
                evidence["changed"] = True
            if speaker:
                self.speaker = speaker
            now = time.monotonic()
            limited = bool(audio and self.g.providers.read_only)
            gate = getattr(self.g.providers.recognizer, "names", None) if limited else None
            read_window = limited and read.available()
            follow = (read_window and not NAME.match(compact(text))
                      and (text.strip() in ("在吗", "你在吗", "你好") or status_question(text)
                           or (gate and bian_status.greeting(text))))
            literal = NAME.sub("", text.strip()).lstrip("，, ")
            conditional = bian_agent.read_request(command(text)) or bian_agent.read_request(literal)
            choice = route(
                text,
                condition_request=bool(conditional and not audio and self.g.cfg.get("agent") is True),
                composed=limited and getattr(self.g.providers.recognizer, "composed", False) is True,
                wake=now < self.wake_until or follow,
                manual=self.manual and (not limited or now < self.manual_until),
                # In local read-only mode only one bounded follow-up can inherit a call.
                age=float("inf") if limited else now - self.last_reply,
                mode=self.g.mode,
                turn=turn,
                **evidence,
                grants={"app"} if not limited and self.g.cfg.get("app") is True else (),
            )
            device_voice = bool(audio and not limited and self.uplink == "button-half-v1"
                                and self.g.cfg.get("device_models") and not self.g.providers.guard)
            # Recognition can finish after the wake window. Only a complete chat
            # utterance that actually started within it may inherit addressing.
            if (device_voice and choice.reason == "expired" and onset is not None
                    and self.wake_until > 0 and self.wake_start <= onset < self.wake_until
                    and 0 <= now - onset <= 20):
                timely = route(text, mode="enforce", wake=True, **evidence)
                if timely.address == "YES" and timely.intent == "chat" and timely.reason == "direct":
                    choice = timely
            if device_voice:
                choice = device_address(text, choice)
                turn_reason = choice.reason
                if choice.reason == "aside":
                    self.last_reply = 0
            if device_voice and text.strip():
                self.stages["asr_finish_ms"] = round(1000 * (now - asr_start))
                reason = choice.reason if choice.reason in ("expired", "background", "direct", "aside") else "other"
                self.stages[reason] = self.stages.get(reason, 0) + 1
            if (limited and not follow and choice.reason == "direct"
                    and not NAME.match(compact(text))):
                read.explicit_until = max(self.wake_until, self.manual_until if self.manual else 0)
            # A noise-only Vosk segment is not a reply to the wake cue.
            # Preserve only the unexpired original deadline, never renew it.
            if not (audio and self.uplink == "button-half-v1"
                    and (not compact(text) or (device_voice and choice.reason == "noise"))
                    and self.g.cfg.get("asr", {}).get("engine") == "vosk"
                    and not self.g.providers.guard and now < self.wake_until):
                self.wake_until = self.wake_start = self.wake_cap = 0
            if scan and choice.intent == "brake":
                brake = stop()  # First detector wins. Never wait for a second opinion.
            elif scan:
                cue, brake = await asyncio.shield(scan)
                if brake and choice.intent != "brake":
                    # No acoustic rewriting or conversational authorization. Never say "stopped".
                    key = turn.attempt("tool", "local")
                    try:
                        await asyncio.shield(brake)
                        status = "ignored"  # No conversational turn from an acoustic stop.
                    finally:
                        turn.record(key, "local", calls=1)
                    return
                if cue == "silence" and choice.intent != "brake":
                    status = "cancelled"
                    return
            # An unavailable or saturated detector is not negative evidence.
            # Preserve explicit brake priority and reject all positive routing
            # when the supervised window could not finish its checks.
            if (audio and isinstance(self.g.providers.recognizer,Lane)
                    and hasattr(self.g.providers.recognizer,"peers") and choice.intent!="brake"
                    and (not monitor or monitor.incomplete or monitor.generation is None
                         or monitor.generation!=self.g.providers.recognizer.generation())):
                raise SpeechUnavailable()
            if limited and choice.intent != "brake" and not NAME.match(compact(text)):
                if follow and not read.available():
                    read.mark("read_expired" if time.monotonic() >= read.until else "read_changed")
                    status = "ignored"
                    return
                if follow:
                    read.mark("read_follow")
                elif choice.reason == "expired" and status_question(text):
                    if not read.until:
                        read.mark("read_unbound")
                    else:
                        read.mark("read_expired" if time.monotonic() >= read.until else "read_changed")
            if (limited and monitor and monitor.secondary and not self.block_shared
                    and choice.reason in ("direct", "expired") and choice.intent in ("chat", "none")):
                explicit = self.manual and time.monotonic() < self.manual_until
                kind = bian_status.secondary_read(text, monitor.secondary, explicit=explicit,
                                                  follow=read_window)
                if kind:
                    inherited = not (explicit or NAME.match(compact(text)))
                    status = await read.answer(kind, turn, inherit=inherited)
                    return
            # The brake and playback paths above have already had priority. Never
            # promote acoustic evidence into a wake, transcript, grant or agent input.
            if gate and not self.block_shared and choice.reason == "expired":
                kind = await bian_status.resolve_name(gate, text, audio)
                if (isinstance(gate,Lane) and monitor
                        and monitor.generation!=self.g.providers.recognizer.generation()):
                    raise SpeechUnavailable()
                if kind and self.valid() and self.g.active is self and not self.block_shared:
                    status = await read.answer(kind, turn)
                    return
            if (limited and recognition.greeting and choice.reason == "expired"
                    and not self.block_shared):
                # An isolated acoustic wake + independently decoded greeting may only
                # get a read-only reply. Never grant access or change the transcript.
                status = await read.answer("greeting", turn)
                return
            if (read_window and choice.reason in ("expired", "unrelated", "direct", "followup")
                    and choice.intent in ("chat", "none") and not NAME.match(text.strip())
                    and recognition.readback):
                # A single read-only follow-up. No dispatch, no new window, no side effects.
                if recognition.readback in ("你好", "在吗", "你在吗", "系统状态", "机器人状态", "硬件状态"):
                    kind = bian_status.secondary_read(text, recognition.readback, explicit=False, follow=True)
                    if kind:
                        status = await read.answer(kind, turn, inherit=True)
                        return
            if choice.address in ("NO", "STANDBY") or choice.intent == "silence":
                status = "cancelled" if choice.intent == "silence" else "ignored"
                if choice.address == "STANDBY":
                    self.clear_pending()
                    self.last_reply = 0
                    self.history.clear()
                    self.listening = False
                    await self.ws.close()
                return
            if limited and self.block_shared and choice.intent == "chat":
                status = "ignored"
                return
            if (choice.intent == "chat" and choice.address == "YES" and choice.reason == "direct"
                    and not self.block_shared and NAME.match(compact(text))
                    and command(text).rstrip("?？") in ("语音能力", "语音通道状态")):
                await self.say(self.voice_status(), turn)
                status = "unavailable"  # A declaration cannot verify a mic, button or brake.
                return
            if choice.intent == "chat" and choice.address == "YES":
                kind = bian_status.question(text)
                # Clarification never opens a read window. A new short form
                # requires the full name and direct routing, even within 6 s.
                detail = bian_status.detail(text) if not limited else ""
                if detail and choice.reason == "direct" and NAME.match(compact(text)):
                    if detail == "clarify":
                        await self.say("想查询音量还是电量？请明确叫我再问。", turn)
                        status = "clarify"
                        return
                    kind = detail
                if kind and choice.reason == "direct":
                    status = await read.answer(kind, turn, inherit=follow, open_window=limited)
                    return
            if limited and choice.intent == "chat" and choice.reason == "direct":
                if (gate and bian_status.greeting(text)) or command(text) in ("", "在吗", "在吗？", "你好", "你在吗"):
                    status = await read.answer("greeting", turn, inherit=follow)
                    return
            if gate and choice.intent == "chat" and choice.reason == "direct":
                if command(text).rstrip("?？") in ("状态", "怎么样", "还有多少"):
                    await self.say("想查询音量还是电量？", turn)
                    status = "clarify"
                    return
            if limited and choice.intent == "chat" and command(text) not in (
                "", "在吗", "在吗？", "你好", "你在吗", "系统状态", "机器人状态", "硬件状态"
            ):
                status = "ignored"
                return
            # The ordinary route is a text convenience. Audio tasks still require
            # explicit planning, and read-only acoustic modes never gain a new task.
            if (conditional and audio and choice.intent != "brake"
                    and not command(text).startswith("规划")):
                status = "ignored"
                return
            voice_chat = (device_voice and choice.address == "YES"
                          and choice.intent == "chat" and (choice.reason == "direct" or
                          (choice.reason == "followup" and self.g.cfg.get("cloud_speech") == "claire"
                           and self.last_reply > 0 and 0 <= now - self.last_reply <= 6)))
            if voice_chat:
                # Half duplex. Residual noise must not call submit() and cancel
                # the answer. Abort and new listen still retire the active turn.
                self.discard_capture = True
                self.clear_pending()
                self.segment.clear()
                if self.recognition:
                    self.recognition.cancel()
                    self.recognition = None
                self.stages["accepted"] = self.stages.get("accepted", 0) + 1
            reply, status = await self.respond(
                text, choice, turn, brake, event=event, voice_chat=voice_chat)
            if self.playing:
                await self.send("tts", state="stop")
                self.playing = False
                self.last_reply = time.monotonic()
                return
            try:
                if voice_chat and self.g.cfg.get("voice_flow") and self.g.cfg.get("tts"):
                    if (self.g.cfg.get("cloud_speech") == "claire" and status == "replied"
                            and not self.block_shared and self.valid() and self.g.active is self
                            and getattr(turn, "public_speech", False)):
                        await self.cloud_answer(reply, turn)
                    else:
                        await self.speak_answer(reply, turn)
                else:
                    await self.say(reply, turn)
            except (
                ClientError,
                Unavailable,
                TimeoutError,
                OSError,
                ValueError,
                KeyError,
            ):
                self.stages["synthesis_failed"] += 1
                # A synthesis fault must not repeat an action or hide its actual result.
                await self.say(reply, turn, display_only=True)
            self.last_reply = time.monotonic()
        except asyncio.CancelledError:
            was_cancelled = True
            if audio:
                self.stages["cancelled"] = self.stages.get("cancelled", 0) + 1
            status = "cancelled"
            raise
        except SpeechUnavailable:
            # Never synthesize a generic reply to unrecognized bystander audio.
            self.clear_pending()
            self.forget_read()
            self.wake_until = self.wake_start = self.wake_cap = 0
            status = "unavailable"
        except Exception:
            # Provider exceptions may contain text, request URLs and credentials.
            if status == "failed":
                status = "unavailable"
            if not self.ws.closed:
                await self.send("tts", state="start")
                await self.send(
                    "tts", state="sentence_start", text="本次服务未确认，请检查设备。"
                )
                await self.send("tts", state="stop")
                self.playing = False
        finally:
            if audio and status in ("ignored", "unavailable", "failed"):
                self.stages["ignored" if status == "ignored" else "failed"] += 1
            if device_voice and self.g.registry:
                log_event("voice_turn", status=status, reason=turn_reason or status,
                          listens=self.listens, segments=self.segments, replies=self.replies,
                          stages=dict(self.stages))
            turn.defer(status)
            if not was_cancelled and self.task is asyncio.current_task():
                self._drain_pending()

    def voice_status(self):
        if self.uplink == "button-half-v1":
            return "设备声明按键短会话，播报时不收音。请用现场急停。"
        return "按键和播报时的收音能力未确认。请用现场急停。"

    async def model_reply(self, text, turn):
        if not self.g.registry or self.g.active is not self or self.ws.closed or not self.valid() or self.block_shared:
            raise Unavailable()
        self.stages["model_start"] = self.stages.get("model_start", 0) + 1
        started = time.monotonic()
        name = "ag" if command(text).startswith("深度思考") else "qwen"
        history = [dict(user=p["user"], reply=p["reply"]) for p in self.history[-2:]
                   if p.get("provider") == name and time.monotonic() - p.get("at", 0) < 120]
        try:
            async with asyncio.timeout(16), ClientSession(
                    connector=UnixConnector(path="/run/bian-models/chat.sock")) as client:
                async with client.post("http://localhost/chat", allow_redirects=False,
                                       json=dict(provider=name, text=text, history=history)) as response:
                    if response.status == 429:
                        turn.budget_denied += 1
                    if response.status != 200:
                        raise Unavailable()
                    reply = (await response.json())["reply"]
        except (TimeoutError, OSError, ClientError, ValueError, TypeError, KeyError):
            raise Unavailable() from None
        if not isinstance(reply, str) or not reply.strip() or len(reply) > 160:
            raise Unavailable()
        if self.g.active is not self or self.ws.closed or not self.valid() or self.block_shared:
            raise asyncio.CancelledError()
        turn.public_speech = True
        self.stages["model_ms"] = round(1000 * (time.monotonic() - started))
        self.stages[name + "_reply"] = self.stages.get(name + "_reply", 0) + 1
        self.history = [*self.history[-1:], dict(user=text, reply=reply, provider=name, at=time.monotonic())]
        return reply

    async def respond(self, text, choice, turn, brake=None, *, event=None, voice_chat=False):
        g = self.g
        if choice.address == "ASK":
            return "你指的是哪一个？", "clarify"
        if choice.intent == "brake":
            key = turn.attempt("tool", "local")
            try:
                return await asyncio.shield(brake or self.emergency())
            finally:
                turn.record(key, "local", calls=1)
        if choice.intent == "move":
            return "当前底盘不支持撤销在途指令，自动运动授权已关闭。", "denied"
        if (not choice.allowed or self.block_shared) and choice.intent != "chat":
            return "没有执行，请在电脑确认。", "denied"
        cmd = command(text)
        if voice_chat and cmd in ("你好", "在吗", "你在吗"):
            turn.public_speech = True
            return "你好呀，今天想聊点什么？", "replied"
        if cmd in ("", "在吗", "在吗？", "你好", "你在吗"):
            return "我在。", "replied"
        quick = quick_reply(text) if choice.intent == "chat" else None
        if quick and quick[0] == "wake":
            return quick[1], "replied"
        if status_question(text) or bian_status.detail(text):
            return "请先明确叫我，再查询设备状态。", "clarify"
        state = await self.sync_hub()
        epoch = state.get("epoch") if state.get("paired") else None
        if epoch != self.epoch:
            self.history.clear()
            self.epoch = epoch
        # The transport envelope and task trace both change after restart.
        # Preserve only a digest of the stable input ID for Hub-side admission.
        delivery = {"delivery": hashlib.sha256(event.encode()).hexdigest()} if event else {}
        literal = NAME.sub("", text.strip()).lstrip("，, ")
        if (bian_agent.read_request(cmd) or bian_agent.read_request(literal)
                or cmd.startswith("规划") and re.search("电量|音量|电池", cmd)):
            # The addressing normalizer removes punctuation. It must never turn
            # a malformed or split threshold into a different valid integer.
            if cmd.startswith("规划"):
                literal = re.sub(r"^(?:请|帮我|给我|麻烦你|马上|赶紧)+", "", literal)
                if not literal.startswith("规划"):
                    return "请直接说明条件。", "clarify"
            elif not bian_agent.read_request(literal):
                return "请直接说明条件。", "clarify"
            cmd = literal
        if bian_agent.matches(cmd):
            if (not epoch or not g.cfg.get("agent") is True or self.block_shared
                    or not NAME.match(text.strip()) or choice.reason != "direct"):
                return "请明确叫我，并在已配对电脑确认。", "denied"
            key = turn.attempt("tool","local")
            try:
                result = await g.link.call(g.alias,"agent",peer_session=self.session,epoch=epoch,cmd=cmd,trace=turn.id,**delivery)
                if result.get("outcome") in ("clarify","denied","cancelled","accepted","replied") and isinstance(result.get("reply"),str):
                    return result["reply"],result["outcome"]
                return "电脑未确认，请在本机查看任务。","unavailable"
            finally:
                turn.record(key,"local",calls=1)
        if choice.intent == "app":
            if not epoch or g.duplicate("action:" + choice.target, 5):
                return "尚未配对或指令重复，未执行。", "denied"
            key = turn.attempt("tool", "local")
            try:
                result = await g.link.call(
                    g.alias, "app", peer_session=self.session, epoch=epoch, app=choice.target, **delivery
                )
                return bian_apps.report(choice.target, result), (
                    "verified"
                    if result.get("running") and result.get("ok")
                    else "accepted"
                    if result.get("ok")
                    else "failed"
                )
            finally:
                turn.record(key, "local", calls=1)
        shared = {}
        if epoch and not self.block_shared and g.cfg.get("share_context") is True:
            if choice.reason != "direct" or not NAME.match(compact(text)):
                return "请明确叫我，再询问共享对话。", "clarify"
            shared = await g.link.call(g.alias, "context", peer_session=self.session, epoch=epoch)
        if cmd == "我叫什么":
            return shared.get("alias") or "没有可用的共享称呼。", "replied"
        history = shared.get("history", self.history)
        try:
            if quick:
                reply = quick[1]
            elif voice_chat:
                return await self.model_reply(text, turn), "replied"
            elif g.cfg.get("llm", {}).get("stream") and "history" not in shared:

                async def sentence(chunk):
                    await self.say(chunk, turn, stream=True)

                reply = await g.providers.chat(text, history, turn, sentence)
            else:
                reply = await g.providers.chat(text, history, turn)
        except Unavailable:
            if turn.budget_denied:
                return "本端外部请求额度不足或无法核验，仍可用本地指令。", "unavailable"
            return "暂时只能使用本地指令。", "unavailable"
        if "history" in shared:
            saved = await g.link.call(
                g.alias, "record", peer_session=self.session, epoch=epoch, text=text, reply=reply
            )
            if not saved.get("paired"):
                return "会话已变化，未共享。", "cancelled"
        else:
            self.history = [*self.history[-1:], dict(user=text, reply=reply)]
        return reply, "replied"

    async def cloud_answer(self, reply, turn):
        # Only the answer goes to the local adapter. It owns the provider secret
        # and makes a single reservation before opening the upstream stream.
        started = time.monotonic()
        deadline = None
        self.stages["cloud_pcm_ms"] = 0
        self.stages["send_late_ms"] = 0
        self.stages["parts"] = 1
        self.stages["prefetch_wait_ms"] = 0
        try:
            async with ClientSession(connector=UnixConnector(path="/run/bian-models/chat.sock"),
                                     timeout=ClientTimeout(total=36, sock_read=5)) as client:
                async with client.post("http://localhost/speech", json={"text": reply},
                                       allow_redirects=False) as response:
                    if response.status != 200 or response.content_type != "audio/pcm":
                        raise Unavailable()
                    buf = bytearray()
                    size = 0
                    block = self.codec.duration * 48 * 10
                    async for chunk in response.content.iter_chunked(block):
                        if not size:
                            self.stages["cloud_pcm_ms"] = round(1000 * (time.monotonic()-started))
                        size += len(chunk)
                        if size > 1440000:
                            raise Unavailable()
                        buf.extend(chunk)
                        if len(buf) > block:
                            if deadline is None:
                                self.stages["first_pcm_ms"] = round(1000 * (time.monotonic()-started))
                            deadline = await self.say(reply, turn, prepared=bytes(buf[:block]),
                                                      deadline=deadline, more=True, cloud=True)
                            del buf[:block]
                    if not size or size % 2:
                        raise Unavailable()
                    if deadline is None:
                        self.stages["first_pcm_ms"] = round(1000 * (time.monotonic()-started))
                    await self.say(reply, turn, prepared=bytes(buf), deadline=deadline, cloud=True)
                    self.stages["cloud_ok"] = self.stages.get("cloud_ok", 0) + 1
        except (ClientError, OSError, TimeoutError, ValueError, Unavailable):
            if self.playing or turn.first_audio_ms is not None:
                # Never replay an already started answer after a partial failure.
                self.stages["cloud_partial"] = self.stages.get("cloud_partial", 0) + 1
                raise Unavailable() from None
            self.stages["local_fallback"] = self.stages.get("local_fallback", 0) + 1
            await self.speak_answer(reply, turn)

    async def speak_answer(self, reply, turn):
        """One TTS envelope and one pending synthesis at most. No text is sent early."""
        parts = speech_parts(reply)
        started = time.monotonic()
        pcm = await self.g.providers.synthesize(parts[0], turn)
        self.stages["first_pcm_ms"] = round(1000 * (time.monotonic() - started))
        self.stages["parts"] = len(parts)
        self.stages["prefetch_wait_ms"] = 0
        pending = None
        deadline = None
        try:
            for i, part in enumerate(parts):
                if pending is not None:
                    tick = time.monotonic()
                    pcm = await pending
                    self.stages["prefetch_wait_ms"] += round(1000 * (time.monotonic() - tick))
                    pending = None
                if i + 1 < len(parts):
                    pending = asyncio.create_task(self.g.providers.synthesize(parts[i+1], turn))
                deadline = await self.say(part, turn, prepared=pcm, more=pending is not None,
                                          deadline=deadline)
        finally:
            if pending is not None:
                pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)

    async def say(self, reply, turn, display_only=False, stream=False, *, bound=None, continuous=None,
                  prepared=None, more=False, deadline=None, cloud=False):
        pcm = prepared if prepared is not None else b""
        if prepared is None and not display_only and self.g.cfg.get("tts"):
            pcm = await self.g.providers.synthesize(reply, turn)
            if (bound and not stream and self.uplink != "button-half-v1"
                    and self.g.cfg["tts"].get("compact_tail") is True):
                pcm = compact_tail(pcm, self.codec.duration)
        if asyncio.current_task() in self.retired:
            raise asyncio.CancelledError()
        if self.cut:
            await asyncio.shield(self.cut)
        # A slow ordinary synthesis must not split a later live segment between
        # listening and the stop-only lane, or speak for a revoked turn.
        if bound and (not await bound() or self.segment.voice_ms or self.barge.voice_ms
                      or self.g.cfg.get("tts") and not any(pcm)):
            raise asyncio.CancelledError()
        first_part = not self.playing
        if first_part:
            self.barge.clear()
            if self.reference:
                self.reference.begin()
            self.playing = True
            if self.trace:
                self.trace.add("playback_on",self.rx_frames)
            if self.uplink == "button-half-v1" and self.g.cfg.get("device_models"):
                await self.send("tts", state="start", guard_wake=guard_wake(reply)
                                or (more and not cloud) or stream)
            else:
                await self.send("tts", state="start")
        if continuous and not continuous():
            raise asyncio.CancelledError()
        if not cloud or first_part:
            await self.send("tts", state="sentence_start", text=reply)
        # Rover resets its decoder asynchronously on tts.start. Give the UI
        # one frame to switch, then stay one frame ahead of playout.
        paced = bool(pcm) and self.uplink == "button-half-v1" and not stream
        if paced:
            period = self.codec.duration / 1000
            if first_part:
                await asyncio.sleep(period)
            lead = 7 if cloud else (3 if prepared is not None else 1)
            if deadline is None:
                deadline = time.monotonic()
        for packet in self.codec.encode(pcm):
            if paced:
                now = time.monotonic()
                if prepared is not None:
                    late = max(0, round(1000 * (now - deadline)))
                    self.stages["send_late_ms"] = max(self.stages.get("send_late_ms", 0), late)
                deadline = max(deadline, now)  # bound catch-up after a stall
                await asyncio.sleep(max(0, deadline - lead * period - now))
            if continuous and not continuous():
                raise asyncio.CancelledError()
            if not self.valid():
                raise ConnectionError("registration expired")
            await self.ws.send_bytes(frame(self.version, packet))
            if self.reference:
                self.reference.sent(packet)
            if turn.first_audio_ms is None:
                self.replies += 1
                turn.first_audio_ms = turn.elapsed()
                if prepared is not None:
                    self.stages["end_to_packet_ms"] = turn.first_audio_ms
            if paced:
                deadline += period
            else:
                await asyncio.sleep(self.codec.duration / 1000)
        if more:
            return deadline
        if paced:
            await asyncio.sleep(max(0, deadline - time.monotonic()))
        if stream:
            return
        await self.send("tts", state="stop")
        self.playing = False
        if self.trace:
            self.trace.add("playback_off",self.rx_frames)
