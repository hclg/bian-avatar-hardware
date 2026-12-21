"""Loopback-only WPF v4 API and a narrow Windows-to-gateway reverse bridge."""

import asyncio
import re
import time
from urllib.parse import urlsplit

import bian_apps
from addressee_detector import MOVES
from aiohttp import ClientError, ClientSession, TraceConfig, WSMsgType, web
from bian_link import authenticated, secret
from bian_meter import Meter
from bian_providers import Providers, Unavailable
from bian_session import Session, clean


class Hub:
    def __init__(self, config, launch=bian_apps.launch):
        self.token = secret("BIAN_DESKTOP_TOKEN")
        self.address = config.get("bridge_url")
        self.link_token = secret("BIAN_LINK_TOKEN") if self.address else None
        if self.address:
            url = urlsplit(self.address)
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
            if self.token == self.link_token:
                raise ValueError("use separate credentials")
        self.launch = launch
        self.allowed = set(config.get("apps", [])) & bian_apps.NAMES.keys()
        self.share = config.get("share_context") is True
        self.seen = {}
        self.provider = Providers(config)
        self.meter = Meter(config.get("journal"), config.get("prices"))
        self.arm = self.motion_id = None
        self.motion = config.get("move") is True
        self.session = Session(config["database"])
        self.busy = False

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
        if op == "hello":
            state = session.bridge(dict(device=device, op=op))
            motion_id = data.get("motion_id", "")
            if not re.fullmatch("[0-9a-f]{32}", motion_id):
                motion_id = None
            if motion_id != self.motion_id:
                self.arm = None
                self.motion_id = motion_id
            return state
        if not device or device != session.prefs["paired"] or data.get("epoch") != session.epoch:
            return {}
        if op == "permit" and self.arm:
            target, epoch, motion_id, deadline = self.arm
            self.arm = None
            return dict(
                allow=self.motion
                and data["action"] == target
                and motion_id == self.motion_id == data.get("motion_id")
                and epoch == session.epoch
                and time.monotonic() < deadline
            )
        if op == "app" and data["app"] in self.allowed:
            _, result = await asyncio.to_thread(self.launch, data["app"])
            return result
        if not self.share:
            return {}
        if op == "context":
            return dict(history=session.messages[-2:], alias=session.prefs["alias"])
        if op == "record" and isinstance(data["text"], str) and isinstance(data["reply"], str):
            return session.bridge(data)
        return {}

    async def outbound(self):
        async def reject_redirect(*args):
            raise ValueError("bridge redirects disabled")

        trace = TraceConfig()
        trace.on_request_redirect.append(reject_redirect)
        async with ClientSession(trace_configs=[trace], trust_env=False) as client:
            while True:
                try:
                    async with client.ws_connect(
                        self.address,
                        heartbeat=15,
                        max_msg_size=8192,
                        headers={"Authorization": "Bearer " + self.link_token},
                    ) as ws:
                        async for msg in ws:
                            if msg.type != WSMsgType.TEXT:
                                break
                            data = msg.json()
                            result = await self.dispatch(data)
                            await ws.send_json({"id": data["id"], "result": result})
                except (ClientError, OSError, ValueError, KeyError, RuntimeError, TypeError):
                    pass
                finally:
                    self.arm = self.motion_id = None
                await asyncio.sleep(3)

    async def desktop(self, text):
        if not isinstance(text, str) or not 0 < len(text.strip()) <= 2000:
            raise ValueError()
        if self.busy:
            return "上一句话还没结束。"
        self.busy = True
        s = self.session
        epoch = s.epoch
        turn = self.meter.turn()
        status = "failed"
        try:
            cmd = clean(text)
            if cmd in ("在吗", "你好", "你在吗"):
                status = "replied"
                return "我在。"
            if cmd.startswith("仅授权一次"):
                target = MOVES.get(cmd.removeprefix("仅授权一次"))
                if self.motion and self.motion_id and target and s.prefs["paired"]:
                    self.arm = target, s.epoch, self.motion_id, time.monotonic() + 10
                    status = "verified"
                    return "已授权此方向一次，十秒后失效。"
                status = "denied"
                return "请先确认配对、方向和运动开关。"
            if cmd == "撤销运动授权":
                self.arm = None
                status = "verified"
                return "已撤销未消费的授权。"
            app = bian_apps.requested_app(text)
            match = re.fullmatch(r"记住我叫([\w\-]{1,16})", cmd)
            if match or cmd == "忘掉我的称呼":
                s.update(dict(op="alias", value=match[1] if match else ""))
                s.update(dict(op="clear"))
                status = "verified"
                return "已在本机保存称呼。" if match else "已清除称呼和当前对话。"
            if cmd == "我叫什么":
                status = "verified"
                return s.prefs["alias"] or "没有保存称呼。"
            if app:
                if app not in self.allowed:
                    status = "denied"
                    return "请在电脑端授权该应用。"
                k = turn.attempt("tool", "local")
                _, result = await asyncio.to_thread(self.launch, app)
                turn.record(k, "local", calls=1)
                status = (
                    "verified" if result.get("running") else "accepted" if result.get("ok") else "failed"
                )
                return bian_apps.report(app, result)
            with s.changed:
                reply = s._manage(text)
            if not reply:
                reply = await self.provider.chat(text, s.messages, turn)
            if epoch != s.epoch:
                status = "cancelled"
                return "会话已变更。"
            with s.changed:
                s._add("pc", text, reply)
            status = "replied"
            return reply
        except Unavailable:
            status = "unavailable"
            return "本机未配置可用对话模型。"
        except asyncio.CancelledError:
            status = "cancelled"
            raise
        finally:
            turn.finish(status)
            self.busy = False

    async def api(self, request):
        if not authenticated(request, self.token):
            raise web.HTTPUnauthorized()
        name = request.match_info["name"]
        if request.method == "GET" and name == "state":
            return web.json_response(dict(self.session.state(), local=True))
        if request.method != "POST":
            raise web.HTTPNotFound()
        try:
            data = await request.json()
            if name == "update":
                return web.json_response(self.session.update(data))
            if name == "claim":
                return web.json_response(self.session.claim("pc"))
            if name == "build":
                return web.json_response(self.session.build(data))
            if name in ("chat", "stream"):
                reply = await self.desktop(data["message"])
                return web.json_response(dict(ok=True, reply=reply))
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
            self.session.db.close()

    def application(self):
        async def health(request):
            return web.json_response(dict(ok=True, agent="Bian-Hub-V4", runtime="standalone"))

        app = web.Application(client_max_size=65536)
        app.cleanup_ctx.append(self.lifecycle)
        app.router.add_get("/health", health)
        app.router.add_route("*", "/api/v4/{name}", self.api)
        return app
