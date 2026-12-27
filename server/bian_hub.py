"""Loopback-only WPF v4 API and a narrow Windows-to-gateway reverse bridge."""

import asyncio
import hashlib
import json
import os
import re
import secrets
import time
from urllib.parse import urlsplit

import bian_apps
import bian_dialogue
import bian_agent
import bian_plan
import bian_owner
import bian_condition
from bian_manual import DesktopControl
from addressee_detector import direct_stop
from aiohttp import ClientError, ClientSession, TraceConfig, WSMsgType, web
from bian_link import PAIRING_PROTOCOL, authenticated, record, secret
from bian_meter import Meter, current
from bian_limits import Deliveries
from bian_phase import HubProbe
from bian_providers import ChatDeadline, IncompleteAnswer, Providers, Unavailable, UnverifiedAction
from bian_session import Session, clean


class Hub:
    @staticmethod
    def validate(config):
        if type(config.get("hub_timing",False)) is not bool:
            raise ValueError("hub_timing must be boolean")
        if "owner_chat" in config and (type(config["owner_chat"]) is not bool or
                config["owner_chat"] and (not config.get("bridge_url") or not bian_owner.local(config,"llm"))):
            raise ValueError("owner_chat requires a bridge and a local primary model")
        if "software_chat" in config and (type(config["software_chat"]) is not bool or
                config["software_chat"] and (not config.get("bridge_url") or not bian_owner.local(config,"llm"))):
            raise ValueError("software_chat needs an explicit bridge and local primary model")
        if (type(config.get("automatic_chat",False)) is not bool or
                config.get("automatic_chat") and not (config.get("software_chat") or config.get("owner_chat"))):
            raise ValueError("automatic_chat requires an explicit local bridge chat grant")
        bian_plan.check(config)
        token = secret("BIAN_DESKTOP_TOKEN")
        address = config.get("bridge_url")
        link_token = secret("BIAN_LINK_TOKEN") if address else None
        if address:
            url = urlsplit(address)
            if (
                url.username
                or url.password
                or url.query
                or url.fragment
                or not (
                    url.scheme == "wss" or (url.scheme == "ws" and url.hostname in ("127.0.0.1", "::1"))
                )
            ):
                raise ValueError("bridge requires wss or loopback")
            if token == link_token:
                raise ValueError("use separate credentials")
        if "profile" in config or config.get("agent") is True:
            if not re.fullmatch("[a-z0-9_-]{1,40}",config.get("profile","")):
                raise ValueError("set an opaque profile for local tasks")
        if config.get("agent") is True:
            bian_agent.Mirror(config)
        return token, address, link_token

    def __init__(self, config, launch=bian_apps.launch, probe=bian_apps.probe):
        self.token, self.address, self.link_token = self.validate(config)
        self.offer = None
        self.dismissed = self.pairing_busy = False
        self.peer = None
        self.sensor_session = None
        self.agent_session = None
        self.receipts = bian_condition.Receipts(self)
        self.probe = bian_condition.Probe(self)
        self.timing = None
        self.timed = config.get("hub_timing") is True
        self.connected = False
        self.control = DesktopControl(self, config.get("manual_sim") is True)
        self.launch = launch
        self.allowed = set(config.get("apps", [])) & bian_apps.NAMES.keys()
        self.share = config.get("share_context") is True
        self.software_allowed = config.get("software_chat") is True
        self.software_epoch = secrets.token_hex(16)
        self.owner_chat = config.get("owner_chat") is True
        self.owner_events = Deliveries(config["database"], "browser:" + config.get("profile", ""))
        self.seen = {}
        # A bridge trace is a turn, independent of the transport envelope ID.
        # A restarted Hub generates a fresh session epoch before accepting work.
        self.traces = Deliveries(None, "agent")
        self.delivery = Deliveries(config["database"], "desktop:" + config.get("profile", ""))
        self.profile = config.get("profile") or "default"
        self.provider = Providers(config)
        self.meter = Meter(config.get("journal"), config.get("prices"), role="hub")
        self.session = Session(config["database"], autowatch=False, profile=config.get("profile"))
        policy = None
        if config.get("automatic_chat"):
            scope = [self.address, self.link_token, config.get("profile"),
                     self.software_allowed, self.owner_chat, config["llm"]]
            policy = hashlib.sha256(json.dumps(scope,sort_keys=True).encode()).hexdigest()
        self.session.bind_computer(policy)
        self.agent = bian_agent.Agent(self, config, probe) if config.get("agent") is True else None
        self.busy = False

    @property
    def software_chat(self):
        return self.software_allowed and self.session.prefs.get("software_paused",False) is False

    @property
    def computer(self):
        return self.session.binding if not self.session.prefs.get("software_paused") else None

    async def chat_capabilities(self):
        # No provider request, credential or message. Readiness is a hint only.
        binding = self.computer
        if not binding:
            return {}
        address = urlsplit(self.provider.cfg["llm"]["url"])
        try:
            async with asyncio.timeout(.35):
                _, writer = await asyncio.open_connection(address.hostname,address.port or 80)
                writer.close()
                await writer.wait_closed()
            ready = True
        except (OSError,TimeoutError):
            ready = False
        if self.computer != binding:
            return {}
        return {"automatic":binding, "ready":ready}

    def chat_history(self, data):
        if "automatic" not in data and "history" not in data:
            return []
        history = data["history"]
        if (not self.computer or data.get("automatic") != self.computer
                or not isinstance(history,list) or len(history)>2
                or not bian_owner.ordinary(data["text"])):
            raise ValueError("invalid automatic conversation")
        for row in history:
            if (not isinstance(row,dict) or set(row)!={"user","reply"} or
                    any(not isinstance(v,str) or not 0<len(v)<=180 for v in row.values()) or
                    not bian_owner.ordinary(row["user"])):
                raise ValueError("invalid automatic history")
        return history

    @property
    def compatible(self):
        ws = self.control.socket
        return self.connected and ws is not None and not ws.closed and ws.protocol == PAIRING_PROTOCOL

    @property
    def authorized(self):
        return bool(self.compatible and self.peer and self.session.prefs["paired"] == self.peer[0])

    def state(self):
        snapshot = self.session.state()
        saved = snapshot["prefs"]["paired"]
        stored = ("saved" if saved and re.fullmatch("[a-f0-9]{32}", saved) else
                  "legacy" if saved else "none")
        online = bool(self.compatible and self.peer)
        authorized = self.authorized
        if not authorized:
            snapshot["prefs"]["paired"] = ""  # older clients must not present history as authority
            snapshot["voiceActive"] = False
        candidate = self.offer if online and not authorized and self.session.pending == self.peer[0] else None
        if not self.address:
            status, message = "local_only", "仅本机 · 未配置语音桥"
        elif not self.connected:
            status, message = "bridge_offline", "语音桥离线"
        elif not self.compatible:
            status, message = "upgrade_required", "语音桥协议不兼容，请成套升级网关、Hub 和桌面后重新配对"
        elif not online:
            status, message = "device_offline", "语音桥在线 · 未收到有效设备握手"
        elif authorized:
            status, message = "paired", "已配对 · 当前语音设备在线"
        elif candidate:
            status, message = "candidate", "语音设备在线 · 请核实归属后确认配对"
        else:
            status, message = "unpaired", "语音设备在线 · 未配对，请重新发现"
        if stored == "legacy":
            message += "（旧配对已失效，需重新配对）"
        elif stored == "saved" and not authorized:
            message += "（已保存的绑定当前未生效）"
        pairing = dict(stored=stored, online=online, authorized=authorized, status=status, message=message)
        return dict(snapshot, candidate=candidate, pairing=pairing, local=True,
                    auto_enabled=bool(self.session.binding), auto_id=(self.computer or "")[:10],
                    software_allowed=self.software_allowed, software_chat=self.software_chat,
                    local_only=True, agent_enabled=bool(self.agent), usage=self.meter.usage.summary(),
                    local_model=bian_owner.local(self.provider.cfg, 'llm'),
                    reminder=bool(self.agent and self.agent.due()))

    def announce(self):
        if self.dismissed:
            return dict(ok=True, paired=False)
        result = self.session.bridge(dict(device=self.peer[0], op="hello"))
        if not result["paired"] and not self.offer:
            # The UI receives a one-time offer, never the reusable client identity.
            self.offer = secrets.token_hex(16)
        return result

    async def update_pairing(self, data):
        discover = data["op"] == "discover"
        if discover:
            if set(data) != {"op"}:
                raise ValueError()
        else:
            value = data["value"]
            if not isinstance(value, str):
                raise ValueError()
            if not value:
                # Invalidate immediately, including an outstanding discovery or acceptance.
                result = self.session.update(data)
                self.offer = None
                self.dismissed = self.peer is not None
                return result
            if value != self.offer:
                raise ValueError()

        peer, offer = self.peer, self.offer
        if (not self.compatible or not peer or self.authorized or self.pairing_busy
                or (discover and offer) or (not discover and self.session.pending != peer[0])):
            raise web.HTTPConflict()
        self.pairing_busy = True
        try:
            # Probe also fences the Hub epoch, bridge socket, device and peer session.
            if (not await self.probe.check("binding", session=peer[1])
                    or peer != self.peer or offer != self.offer):
                raise web.HTTPConflict()
            if discover:
                self.dismissed = False
                self.announce()
                return {"ok": True}
            result = self.session.update(dict(op="pair", value=peer[0]))
            self.offer = None
            return result
        finally:
            self.pairing_busy = False

    def detach_peer(self):
        self.offer = None
        self.dismissed = False
        self.peer = self.sensor_session = self.agent_session = None
        self.control.invalidate()
        self.probe.disconnect()
        self.session.voice_offline()
        if self.agent:
            self.agent.expire(all_pending=True, voice_only=True)

    async def dispatch(self, data):
        session = self.session
        now = time.time()
        key, op = data["id"], data["op"]
        device = data["device"]
        if (
            not re.fullmatch("[0-9a-f]{32}", key)
            or not now < data["expires"] <= now + 10
            or key in self.seen
        ):
            return {}
        self.seen = {k: v for k, v in self.seen.items() if v > now}
        self.seen[key] = data["expires"]
        if op == "permit":
            # Reject late requests from gateways that still speak the old protocol.
            return {"allow": False}
        if not self.compatible:
            return {}
        if device is None and op in ("software_capabilities", "software_chat"):
            return await self.software_dispatch(data)
        sid = data.get("peer_session")
        if (not isinstance(device,str) or not re.fullmatch("[a-f0-9]{32}",device)
                or not isinstance(sid,str) or not re.fullmatch("[a-f0-9]{32}",sid)):
            return {}
        binding = (device,sid)
        if op == "hello":
            if self.peer and self.peer != binding:
                self.detach_peer()
            self.peer = binding
            self.agent_session = sid if data.get("agent_session") == sid else None
            self.sensor_session = sid if data.get("sensor_session") == sid else None
            return self.announce()
        if self.peer != binding:
            return {}
        if op == "offline":
            self.detach_peer()
            return {"ok": True}
        if op == "capabilities":
            # No conversation, approval, user identity or device readings on this path.
            if not self.authorized:
                return {"paired":False}
            extra = await self.chat_capabilities() if self.owner_chat else {}
            if not self.authorized or self.peer != binding:
                return {}
            return dict(paired=True, epoch=session.epoch, session=sid, agent=bool(self.agent),
                        apps=bool(self.allowed), owner_chat=self.owner_chat, **extra)
        def current():
            return (self.peer == binding and device == session.prefs["paired"]
                    and ("automatic" not in data or data["automatic"] == self.computer)
                    and data.get("epoch") == session.epoch and time.time() < data["expires"])
        if not current():
            return {}
        if op == "owner_chat":
            if (not self.owner_chat or self.busy or not isinstance(data.get("text"),str)
                    or not 0 < len(data["text"].strip()) <= 180
                    or not isinstance(data.get("event"),str)
                    or not bian_owner.EVENT.fullmatch(data["event"])):
                return {}
            self.busy = True
            try:
                if (await self.owner_events.admit(data["event"],bridge=device)!="new"
                        or not self.authorized or not current()):
                    return {}
                # This is stateless, unprivileged text. It must never call desktop(),
                # the agent, the fallback provider or a private history reader.
                turn = self.meter.turn()
                outcome = "unavailable"
                try:
                    async with asyncio.timeout(data["expires"]-time.time()):
                        answer = await self.provider.chat(data["text"],self.chat_history(data),turn,primary_only=True)
                    if self.authorized and current():
                        outcome = "replied"
                        return dict(epoch=session.epoch,answer=answer)
                    return {}
                except (Unavailable,TimeoutError,OSError):
                    return {}
                finally:
                    turn.defer(outcome)
            finally:
                self.busy = False
        if op in ("agent", "app") and "delivery" in data:
            event = data["delivery"]
            bridge = self.control.socket
            if (not isinstance(event, str) or not re.fullmatch("[0-9a-f]{64}", event)
                    or await self.delivery.admit(event, bridge=device) != "new"
                    or not bridge or bridge.closed or self.control.socket is not bridge
                    or not current()):
                return {}
        if op == "agent" and self.agent and isinstance(data.get("cmd"), str) and isinstance(data.get("trace"), str):
            if (not re.fullmatch("[0-9a-f]{32}", data["trace"])
                    or await self.traces.admit(data["trace"]) != "new"
                    or not current() or self.agent_session != sid):
                return {}
            reply, outcome = await self.agent.handle(data["cmd"], data["trace"], device)
            return dict(reply=reply, outcome=outcome)
        if op == "app" and data["app"] in self.allowed:
            turn = self.meter.turn()
            status = "failed"
            try:
                result, status = await self.open_desktop(data["app"], turn)
                return result
            finally:
                await turn.finish_async(status)
        if not self.share:
            return {}
        if op == "context":
            return dict(history=session.messages[-2:], alias=session.prefs["alias"])
        if op == "record" and isinstance(data["text"], str) and isinstance(data["reply"], str):
            return session.bridge(data)
        return {}

    async def software_dispatch(self, data):
        # Dedicated opt-in. Never create a paired voice peer or call desktop().
        if not self.software_chat:
            return {"software_chat":False}
        if data["op"] == "software_capabilities":
            extra = await self.chat_capabilities()
            return dict(software_chat=True, epoch=self.software_epoch, **extra) if self.software_chat else {}
        socket = self.control.socket
        def current():
            return (self.software_chat and self.compatible and socket is self.control.socket
                    and ("automatic" not in data or data["automatic"] == self.computer)
                    and data.get("epoch")==self.software_epoch and time.time()<data["expires"])
        text, event = data.get("text"), data.get("event")
        if (not current() or self.busy or not isinstance(text,str) or not 0<len(text.strip())<=180
                or not isinstance(event,str) or not bian_owner.EVENT.fullmatch(event)):
            return {}
        self.busy = True
        try:
            if await self.owner_events.admit(event)!="new" or not current():
                return {}
            turn = self.meter.turn()
            outcome = "unavailable"
            try:
                async with asyncio.timeout(data["expires"]-time.time()):
                    answer = await self.provider.chat(text,self.chat_history(data),turn,primary_only=True)
                if current():
                    outcome = "replied"
                    return dict(epoch=self.software_epoch,answer=answer)
            except (Unavailable,TimeoutError,OSError):
                pass
            finally:
                turn.defer(outcome)
            return {}
        finally:
            self.busy = False

    async def outbound(self):
        async def reject_redirect(*args):
            raise ValueError("bridge redirects disabled")

        async def respond(ws, data):
            try:
                start = time.monotonic()
                timing = self.timing
                result = await self.dispatch(data)
                if timing:
                    timing.dispatch.append(round((time.monotonic()-start)*1000,3))
                await ws.send_json({"id": data["id"], "result": result})
            except (ClientError, OSError, ValueError, KeyError, RuntimeError, TypeError):
                await ws.close()

        trace = TraceConfig()
        trace.on_request_redirect.append(reject_redirect)
        async with ClientSession(trace_configs=[trace], trust_env=False) as client:
            while True:
                jobs = set()
                try:
                    async with client.ws_connect(
                        self.address,
                        protocols=(PAIRING_PROTOCOL,),
                        heartbeat=15,
                        max_msg_size=8192,
                        headers={"Authorization": "Bearer " + self.link_token},
                    ) as ws:
                        if self.timed:
                            self.timing = HubProbe()
                            self.timing.loop.start()
                        self.software_epoch = secrets.token_hex(16)
                        self.connected = True
                        self.control.socket = ws
                        async for msg in ws:
                            if msg.type != WSMsgType.TEXT:
                                break
                            data = record(msg.data)
                            if "probe_result" in data:
                                self.probe.receive(data)
                                continue
                            if "manual_result" in data:
                                self.control.receive(data)
                                continue
                            if len(jobs) >= 8:
                                break
                            # Never block control replies or cancellation on a planner or app call.
                            job = asyncio.create_task(respond(ws, data))
                            jobs.add(job)
                            if self.timing:
                                self.timing.depth = max(self.timing.depth,len(jobs))
                            job.add_done_callback(jobs.discard)
                except (ClientError, OSError, ValueError, KeyError, RuntimeError, TypeError):
                    pass
                finally:
                    if self.timing:
                        self.timing.loop.close()
                        self.timing = None
                    self.connected = False
                    self.control.socket = None
                    self.detach_peer()
                    for task in jobs:
                        task.cancel()
                    await asyncio.gather(*jobs, return_exceptions=True)
                await asyncio.sleep(3)

    async def open_desktop(self, app, turn):
        """Count actual launch attempts separately from gateway transport calls."""
        key = turn.attempt("tool", "desktop")
        try:
            _, result = await asyncio.to_thread(self.launch, app)
            if result.get("ok") is True:
                return result, "verified" if result.get("running") is True else "accepted"
            return result, "failed"
        except (OSError, RuntimeError):
            return {"error": "unknown"}, "unavailable"
        finally:
            turn.record(key, "local", calls=1)

    async def desktop(self, text, *, local_only=False):
        if not isinstance(text, str) or not 0 < len(text.strip()) <= 2000:
            raise ValueError()
        if direct_stop(text) or clean(text) == "撤销运动授权":
            if (await self.control.call({"op": "stop"})).get("revoked"):
                return "新板已受理撤权，请现场确认静止。"
        if clean(text) == "撤销运动授权":
            return "新板撤权未确认，请立即现场停机。"
        if direct_stop(text):
            return "请使用桌面直达刹车，当前未确认，请现场停机。"
        if self.agent and clean(text) == "取消任务":
            return (await self.agent.handle("取消任务", "0"*32))[0]
        cmd = clean(text)
        greeting = cmd in ("在吗", "你好", "你在吗")
        parallel = greeting or (self.agent and self.agent.during_mirror(cmd))
        if not parallel:
            if self.busy:
                return "上一句话还没结束。"
            self.busy = True
        s = self.session
        epoch = s.epoch
        turn = self.meter.turn()
        status = "failed"
        try:
            if local_only:
                # A literal transcription, including a quoted command, is
                # never an agent action or material for the paired voice peer.
                with s.changed:
                    literal = bian_dialogue.exact(text,s.local_numbers)
                    kind = bian_dialogue.parse(text)[0] if len(text)<=180 else None
                    source = text if kind and (literal is not None or kind=="statement") else ""
                    s.local_numbers = (s.local_numbers+[dict(user=source)])[-2:]
                if literal is not None:
                    status = "replied"
                    return literal
                clarification,_ = bian_dialogue.greeting(text,s.messages)
                if clarification:
                    with s.changed:
                        s._add("pc",text,clarification)
                    status = "replied"
                    return clarification
            if bian_agent.matches(cmd):
                if not self.agent:
                    status = "denied"
                    return "本机任务与记忆未开启。"
                key = turn.attempt("tool", "local")
                token = current.set(turn)
                try:
                    reply, status = await self.agent.handle(cmd, turn.id)
                    return reply
                finally:
                    current.reset(token)
                    turn.record(key, "local", calls=1)
            if greeting:
                status = "replied"
                return "我在。"
            if cmd.startswith("仅授权一次"):
                status = "denied"
                return "当前底盘无法撤销在途指令，自动运动授权已关闭。"
            app = bian_apps.requested_app(text)
            match = re.fullmatch(r"记住我叫([\w\-]{1,16})", cmd)
            if match or cmd == "忘掉我的称呼":
                s.update(dict(op="alias", value=match[1] if match else ""))
                s.update(dict(op="clear"))
                if self.agent:
                    self.agent.revoke_mirror()
                status = "verified"
                return "已在本机保存称呼。" if match else "已清除称呼和当前对话。"
            if cmd == "我叫什么":
                status = "verified"
                return s.prefs["alias"] or "没有保存称呼。"
            if app:
                if app not in self.allowed:
                    status = "denied"
                    return "请在电脑端授权该应用。"
                result, status = await self.open_desktop(app, turn)
                return bian_apps.report(app, result)
            with s.changed:
                reply = s._manage(text)
            if not reply:
                if local_only:
                    harness_mode = (
                        bian_owner.local(self.provider.cfg, "llm")
                        and self.provider.cfg.get("llm", {}).get("harness") is True
                    )
                    if not harness_mode:
                        refusal = bian_dialogue.software_boundary(text)
                        if refusal:
                            status = "denied"
                            return refusal
                    if not bian_owner.local(self.provider.cfg, "llm"):
                        status = "unavailable"
                        return "没有本机主模型。可另在云端面板提问，本次没有转发。"
                    if self.provider.cfg["llm"].get("text_profile") == "companion":
                        reply = await self.provider.chat(text, s.messages, turn, primary_only=True, companion=True)
                    elif harness_mode:
                        sid = f"hub:{self.profile}:{s.epoch[:12]}"
                        reply = await self.provider.chat(text, s.messages, turn, primary_only=True, session_id=sid)
                    else:
                        reply = await self.provider.chat(text, s.messages, turn, primary_only=True)
                else:
                    reply = await self.provider.chat(text, s.messages, turn)
            if epoch != s.epoch:
                status = "cancelled"
                return "会话已变更。"
            with s.changed:
                s._add("pc", text, reply)
            status = "replied"
            return reply
        except ChatDeadline:
            status = "unavailable"
            return "等待本机模型超时。本轮未加入上下文，未重试或转交云端。"
        except IncompleteAnswer:
            status = "unavailable"
            return "本机模型未返回完整的文字回答。本轮未加入上下文，未重试或转交云端。"
        except UnverifiedAction:
            status = "denied"
            return "模型只有文字权限，未获得工具回执。未执行或安排操作。"
        except Unavailable:
            status = "unavailable"
            if turn.budget_denied:
                return "本端外部请求额度不足或无法核验，本机功能仍可用。"
            if local_only:
                return "本机模型未确认应答。请检查模型是否已启动、端口及密钥配置。没有重试或转交云端。"
            if self.provider.cfg.get("llm") or self.provider.cfg.get("fallback"):
                return "对话服务未确认，本机功能仍可用。"
            return "本机未配置可用对话模型。"
        except asyncio.CancelledError:
            status = "cancelled"
            raise
        finally:
            if not parallel:
                self.busy = False
            await turn.finish_async(status)

    async def api(self, request):
        if not authenticated(request, self.token):
            raise web.HTTPUnauthorized()
        name = request.match_info["name"]
        if request.method == "GET" and name == "timing" and self.timing:
            return web.json_response(self.timing.report(),headers={"Cache-Control":"no-store"})
        if request.method == "GET" and name == "state":
            return web.json_response(self.state(), headers={"Cache-Control":"no-store"})
        if request.method != "POST":
            raise web.HTTPNotFound()
        try:
            data = await request.json(loads=record)
            if name == "revoke":
                result = await self.control.call({"op": "stop"})
                revoked = result.get("revoked") is True
                return web.json_response(dict(ok=revoked, motion=False, revoked=revoked,
                                              outcome="accepted" if revoked else "unknown",
                                              physical_stop_verified=False))
            if name == "manual":
                if data.get("op") != "stop" and not self.authorized:
                    return web.json_response(dict(ok=False, reason="unpaired"))
                result = await self.control.call(data)
                return web.json_response(result or dict(ok=False))
            if name == "update":
                if data["op"] in ("pair", "discover"):
                    result = await self.update_pairing(data)
                else:
                    result = self.session.update(data)
                if data.get("op")=="software_paused":
                    self.software_epoch = secrets.token_hex(16)
                if data.get("op") in ("pair", "clear"):
                    if self.agent:
                        self.agent.expire(all_pending=True)
                    await self.control.call({"op": "stop"})
                return web.json_response(result)
            if name == "claim":
                return web.json_response((self.agent and self.agent.claim()) or self.session.claim("pc"))
            if name == "build":
                return web.json_response(self.receipts.build(data))
            if name in ("chat", "stream", "local"):
                if name == "local" and set(data) != {"message", "event_id"}:
                    raise ValueError()
                message = data["message"]
                if not isinstance(message,str) or not 0 < len(message.strip()) <= 2000:
                    raise ValueError()
                # Stop and revocation must never wait for storage or a previous turn.
                if "event_id" in data and not (direct_stop(message) or clean(message)=="撤销运动授权"):
                    epoch = self.session.epoch
                    admitted = await self.delivery.admit(data["event_id"])
                    if admitted == "duplicate":
                        raise web.HTTPConflict()
                    if admitted != "new" or epoch != self.session.epoch:
                        raise web.HTTPServiceUnavailable()
                reply = await self.desktop(message, local_only=name == "local")
                return web.json_response(dict(ok=True, reply=reply, private=bian_agent.matches(clean(data["message"]))))
        except (ValueError, KeyError, TypeError):
            raise web.HTTPBadRequest() from None
        raise web.HTTPNotFound()

    async def lifecycle(self, app):
        job = asyncio.create_task(self.outbound()) if self.address else None
        try:
            yield
        finally:
            if job:
                job.cancel()
                await asyncio.gather(job, return_exceptions=True)
            if self.agent:
                self.agent.shutdown()
            self.session.db.close()

    def application(self):
        async def health(request):
            ready = not self.address or self.compatible
            return web.json_response(
                dict(
                    ok=True,
                    ready=ready,
                    bridge=self.connected,
                    pairing_protocol=("compatible" if self.compatible else
                                      "upgrade_required" if self.connected else "offline"),
                    journal_ok=not self.meter.errors,
                    agent="Bian-Hub-V4",
                    runtime="standalone",
                    launch=os.getenv("BIAN_LAUNCH_ID", ""),
                ),
                status=503 if request.path == "/ready" and not ready else 200,
            )

        app = web.Application(client_max_size=65536)
        app.cleanup_ctx.append(self.lifecycle)
        app.router.add_get("/health", health)
        app.router.add_get("/ready", health)
        app.router.add_route("*", "/api/v4/{name}", self.api)
        return app
