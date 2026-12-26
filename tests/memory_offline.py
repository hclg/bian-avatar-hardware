"""Text-only, private temporary gateway + Hub + controlled loopback mirror. No live URL option."""
import argparse
import asyncio
from contextlib import asynccontextmanager
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
import re
import secrets
import socket
import sys
import tempfile
import time
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestServer

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compound_offline import Loop, combined, distribution, wait_for


SPEC = "1b55108d167a7ae6f079f729be69957be714d268abbc8a28373a8415d5a5fa36"
BANK = "/v1/default/banks/{bank_id}"
ROUTES = {"retain": ("POST", "/memories", "RetainRequest", "RetainResponse"),
          "recall": ("POST", "/memories/recall", "RecallRequest", "RecallResponse"),
          "delete": ("DELETE", "", None, "DeleteResponse")}


def require(ok, phase):
    if not ok:
        raise AssertionError(phase)


def schemas(path):
    if not path:
        return {}
    if not path.is_file():
        raise SystemExit("missing pinned OpenAPI file")
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == SPEC, "unapproved OpenAPI")
    spec = json.loads(raw)
    try:
        installed = version("hindsight-client")
    except PackageNotFoundError:
        raise SystemExit("optional hindsight-client 1.3.3 missing in test environment") from None
    require(spec["info"]["version"] == installed == "1.3.3", "version")
    import hindsight_client_api as api
    types = {}
    for method, tail, request, reply in ROUTES.values():
        op = spec["paths"][BANK+tail][method.lower()]
        for model, contract in ((request, op.get("requestBody")), (reply, op["responses"]["200"])):
            if model:
                ref = contract["content"]["application/json"]["schema"]["$ref"]
                require(ref == "#/components/schemas/" + model, "schema")
                types[model] = getattr(api, model)
    return types


class Service:
    """In-memory transaction fixture. The tests intentionally lose replies, not data."""
    def __init__(self, mode, types):
        self.mode, self.types = mode, types
        self.docs, self.events = {}, []
        self.started, self.release = asyncio.Event(), asyncio.Event()
        self.deferred = {}
        self.invalid = self.checked = 0

    def app(self):
        app = web.Application()
        for op, (method, tail, _, _) in ROUTES.items():
            app.router.add_route(method, BANK+tail, self.receive, name=op)
        return app

    async def receive(self, req):
        try:
            return await self.reply(req)
        except Exception:
            self.invalid += 1
            return web.Response(status=400)

    async def reply(self, req):
        bank = req.match_info["bank_id"]
        op = req.match_info.route.name
        self.events.append((op, bank))
        require(re.fullmatch("bian-[a-f0-9]{32}", bank) and not req.query, "scope")
        require("Authorization" not in req.headers, "ambient credential")
        _, _, request, reply = ROUTES[op]
        if request:
            body = await req.json()
            if self.types:
                self.types[request].from_dict(body)
                self.checked += 1
        if op == "retain":
            require(body["async"] is False and len(body["items"]) == 1, "synchronous only")
            item = body["items"][0]
            require(item["content"] in ("饮品是水", "饮品是茶", "饮品是果汁")
                    and item["document_id"] and bank not in self.docs, "fresh synthetic input")
            if self.mode == "timeout":
                # The HTTP handler is cancelled by TestServer on disconnect.
                # Simulate an independently accepted job, committed after DELETE.
                self.deferred[bank] = item
                await self.release.wait()
                return web.Response(status=504)
            if self.mode == "unpair":
                self.started.set()
                await self.release.wait()
            self.docs[bank] = item
            result = {"success": True, "items_count": 1, "async": False, "bank_id": bank,
                      "usage": {"input_tokens": 11, "output_tokens": 3, "total_tokens": 14}}
        elif op == "recall":
            require(body["query"] == "饮品" and body["max_tokens"] == 128, "scope")
            item = self.docs[bank]
            if self.mode == "revoke":
                self.started.set()
                await self.release.wait()
            row = dict(id="test", document_id=item["document_id"], text=item["content"])
            result = dict(results=[row, row] if self.mode == "duplicate" else [row])
        else:
            count = int(self.docs.pop(bank, None) is not None)
            result = dict(success=True, deleted_count=count,
                          message=f"Bank '{bank}' and all associated data deleted successfully")
        if self.types:
            self.types[reply].from_dict(result)
            self.checked += 1
        if self.mode == "drop_" + op:
            req.transport.close()
        return web.json_response(result)


async def client_control(types):
    if not types:
        return {"status": "not_run"}
    from hindsight_client import Hindsight
    service = Service("sdk", types)
    async with TestServer(service.app(), host="127.0.0.1") as server:
        url = str(server.make_url("/")).rstrip("/")
        sdk = Hindsight(base_url=url, max_attempts=1, timeout=1.5)
        bank, doc = "bian-"+secrets.token_hex(16), secrets.token_hex(16)
        start = time.monotonic()
        try:
            stored = await sdk.aretain(bank_id=bank, content="饮品是茶", document_id=doc,
                                       retain_async=False)
            found = await sdk.arecall(bank_id=bank, query="饮品", max_tokens=128)
            deleted = await sdk.adelete_bank(bank_id=bank)
            require(stored.success and found.results[0].document_id == doc and deleted.success, "sdk reply")
        finally:
            await sdk.aclose()
        require(service.events == [(op, bank) for op in ROUTES] and not service.invalid, "sdk calls")
        return dict(version="1.3.3", requests=3, schemas=service.checked, real_server=False,
                    wall_ms=round((time.monotonic()-start)*1000, 2))


class Scenario(Loop):
    def configure(self, config):
        config.update(profile=self.profile, share_context=True)
        if self.endpoint:
            config["hindsight"] = self.endpoint

    @asynccontextmanager
    async def profile_session(self, profile="first"):
        self.profile = profile
        async with self.opened():
            try:
                yield
            finally:
                self.service.release.set()
            await self.gateway.meter.drain()
            await self.hub.meter.drain()
            self.check(not self.hub.session.messages and not self.gateway.active.history, "no_context")

    def check(self, ok, phase):
        require(ok, self.mode + "/" + phase)
        self.passed += 1

    async def confirm(self, task, event=None):
        self.check("待确认" in await self.say("彼岸"+task), "proposal")
        detail = await self.desktop("查看任务")
        code = "确认任务" + re.search("确认任务([0-9]{6})", detail)[1]
        start = time.monotonic()
        reply = await self.desktop(code, event)
        self.waits.append(round((time.monotonic()-start)*1000, 2))
        self.check("本机已" in reply, "approved")
        return reply

    async def controls(self):
        async with self.profile_session():
            got = await self.say("彼岸开启记忆对照")
            self.check(got == "没有执行，请在电脑确认。" and not self.agent.setting()["enabled"],
                       "remote_grant_denied")
            if self.mode == "absent":
                self.check("未配置" in await self.desktop("开启记忆对照"), "no_config")
            event = secrets.token_hex(16)
            await self.confirm("记住我的饮品是水并核对", event)
            self.check(await self.desktop("开启记忆对照", event) == "duplicate", "duplicate")
            self.check(await self.desktop("我的饮品是什么") == "水", "read")
            self.check("本机" in await self.say("彼岸我的饮品是什么"), "remote_read_denied")
            await self.say("彼岸更正我的饮品是茶并核对")
            self.check("已取消" in await self.desktop("取消任务"), "cancel")
            self.check(await self.desktop("我的饮品是什么") == "水", "preserved")
            await self.confirm("更正我的饮品是茶并核对")
        async with self.profile_session("second"):
            self.check("未保存" in await self.desktop("我的饮品是什么"), "cross_user")
            await self.confirm("记住我的饮品是果汁并核对")
        async with self.profile_session():
            self.check(await self.desktop("我的饮品是什么") == "茶", "local_restart")
            await self.confirm("忘记我的饮品")
            self.check("未保存" in await self.desktop("我的饮品是什么"), "forgotten")

    async def enabled(self):
        service = self.service
        mode = self.mode
        async with self.profile_session():
            event = secrets.token_hex(16)
            self.check("已开启" in await self.desktop("开启记忆对照", event), "grant")
            bank = self.agent.bank()
            first = "记住我的饮品是水并核对"
            if mode in ("revoke", "unpair"):
                job = asyncio.create_task(self.confirm(first))
                try:
                    await asyncio.wait_for(service.started.wait(), 2)
                    if mode == "revoke":
                        self.check("未确认" in await self.desktop("关闭记忆对照"), "close_in_flight")
                        self.check("未确认" in await self.confirm("忘记我的饮品"), "forget_in_flight")
                        self.check("未保存" in await self.desktop("我的饮品是什么"), "immediate")
                    else:
                        resp = await self.pc.post("/api/v4/update", headers=self.auth(),
                                                  json=dict(op="pair", value=""))
                        resp.raise_for_status()
                        self.check(not self.agent.setting()["enabled"], "unpair")
                finally:
                    service.release.set()
                    await job
                self.check(not self.agent.setting()["hits"], "late_result")
                self.check("已清除" in await self.desktop("清除对照副本"), "manual")
            else:
                result = await self.confirm(first)
                self.check(await self.desktop("我的饮品是什么") == "水", "immediate_read")
                if mode == "healthy":
                    self.check(self.agent.setting()["hits"] == 1, "first_hit")
                    await self.confirm("更正我的饮品是茶并核对")
                    self.check(self.agent.setting()["hits"] == 2 and bank not in service.docs, "correct")
                    await self.confirm("忘记我的饮品")
                    self.check(not service.docs and not self.agent.setting()["dirty"], "removed")
                elif mode == "duplicate":
                    self.check("未确认" in result and not self.agent.setting()["hits"], "duplicates")
                    self.check("已清除" in await self.desktop("关闭记忆对照"), "close")
                elif mode == "reconnect":
                    await self.ws.close()
                    await wait_for(lambda: self.gateway.active is None)
                    await self.connect()
                    self.check(not self.agent.setting()["enabled"], "connection_boundary")
                    await self.confirm("更正我的饮品是茶并核对")
                    self.check(len(service.events) == 2, "no_background_copy")
                elif mode == "drop_delete":
                    self.check("未确认" in await self.confirm("忘记我的饮品"), "lost_delete")
                    self.check("未保存" in await self.desktop("我的饮品是什么"), "no_local_fact")
                    self.check(not service.docs and self.agent.setting()["dirty"], "unconfirmed")
                else:
                    self.check("未确认" in result and not self.agent.setting()["enabled"], "write_failed")
                    self.check("未确认" in await self.confirm("忘记我的饮品"), "local_forget")
                    if mode == "timeout":
                        self.check("最终删除未确认" in await self.desktop("清除对照副本"), "racing_delete")
                        self.check(bank not in service.docs and bank in service.deferred, "accepted")
                        service.docs[bank] = service.deferred.pop(bank)
                        service.release.set()
                        self.check(bank in service.docs and self.agent.setting()["dirty"], "late_commit")
        before = list(service.events)
        async with self.profile_session("second"):
            self.check("未保存" in await self.desktop("我的饮品是什么"), "isolated")
            self.check(bank != self.agent.bank() and not self.agent.setting()["dirty"], "separate_bank")
            if mode == "healthy":
                await self.desktop("开启记忆对照")
                await self.confirm("记住我的饮品是果汁并核对")
                self.check("已清除" in await self.desktop("关闭记忆对照"), "other_bank")
                before = list(service.events)
        async with self.profile_session():
            self.check(await self.desktop("开启记忆对照", event) == "duplicate", "old_event")
            self.check(not self.agent.setting()["enabled"] and service.events == before, "restart")
            if mode != "unpair" and mode != "duplicate" and mode != "reconnect":
                self.check("未保存" in await self.desktop("我的饮品是什么"), "no_resurrection")
            if mode in ("drop_delete", "reconnect"):
                service.mode = "restored"
                self.check("已清除" in await self.desktop("清除对照副本"), "explicit_cleanup")
                self.check(not self.agent.setting()["dirty"], "clean")
                if mode == "reconnect":
                    sent = len(service.events)
                    self.check("已开启" in await self.desktop("开启记忆对照"), "renew")
                    self.check(len(service.events) == sent and self.agent.bank() != bank, "no_backfill")
                    await self.confirm("更正我的饮品是果汁并核对")
                    self.check(self.agent.setting()["hits"] == 2, "fresh_hit")
                    self.check("已清除" in await self.desktop("关闭记忆对照"), "fresh_close")
            if mode in ("timeout", "drop_retain"):
                self.check("迟到" in await self.desktop("记忆对照结果"), "debt")
                self.check("不能开启" in await self.desktop("开启记忆对照"), "quarantine")
                self.check(service.events == before, "no_recovery_upload")

    async def run(self, mode, types, pattern):
        self.root.mkdir()
        self.mode, self.waits, self.passed = mode, [], 0
        self.service = service = Service(mode, types)
        with socket.socket() as unused:
            unused.bind(("127.0.0.1", 0))
            async with TestServer(service.app(), host="127.0.0.1") as server:
                self.endpoint = str(server.make_url("/")).rstrip("/")
                if mode == "absent":
                    self.endpoint = None
                if mode == "refused":
                    self.endpoint = f"http://127.0.0.1:{unused.getsockname()[1]}"
                if mode in ("absent", "off"):
                    await self.controls()
                else:
                    await self.enabled()
        stats = combined(self.journals)
        stage = stats["by_stage"].get("tool.mirror", {})
        totals = stats["costs_and_counts"]
        expected = dict(W="retain", R="recall", D="delete")
        ops = [op for op, _ in service.events]
        self.check(not service.invalid and ops == [expected[c] for c in pattern], "wire_sequence")
        attempts = len(pattern) + int(mode == "refused")
        self.check(stage.get("calls", 0) == stage.get("unpriced", 0) == attempts, "meter")
        self.check(not totals.get("llm_attempts") and not totals.get("fallbacks"), "no_model")
        self.check(not totals.get("invalid_lines") and not self.device.queries, "no_actions")
        self.check(not attempts or stats["cost_per_verified"] is None, "no_false_price")
        # Only this isolated fixture can corroborate client send traces with server receipts.
        wire = {k:stage.get(k, 0) for k in ("not_sent", "sending", "response", "complete")}
        require(sum(wire.values()) == attempts and wire["not_sent"] == attempts-len(ops),
                "mirror transport observations")
        require(not stats["budget"]["logged"] and not stats["budget"]["unlinked"]
                and stats["recorded_cost"] == (None if attempts else 0), "mirror budget boundary")
        return dict(checks=self.passed, passed=self.passed, approvals_ms=distribution(self.waits),
                    wire=wire, cloud_credits=stats["budget"]["logged"], recorded_cost=stats["recorded_cost"],
                    attempts=attempts, received=len(ops), retain=ops.count("retain"),
                    recall=ops.count("recall"), delete=ops.count("delete"),
                    unexpected_resends=len(ops)-len(pattern), model_attempts=totals.get("llm_attempts", 0),
                    schemas=service.checked,
                    unpriced=stage.get("unpriced", 0), service_cost=None,
                    simulated_usage_reports=stage.get("usage_reports", 0),
                    simulated_input=stage.get("reported_input_tokens"),
                    simulated_output=stage.get("reported_output_tokens"))


async def run(opus, spec):
    # Fixed order. One deliberate manual DELETE after a lost DELETE response.
    cases = dict(absent="", off="", healthy="WRDWRDWRD", refused="", timeout="WD",
                 drop_retain="W", drop_delete="WRDD", revoke="WRD", unpair="WD",
                 reconnect="WRDWRD", duplicate="WRD")
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
        types = schemas(spec)
        sdk = await client_control(types)
        results = {mode: await Scenario(Path(tmp)/mode, opus).run(mode, types, pattern)
                   for mode, pattern in cases.items()}
        return dict(sdk=sdk, groups=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--opus", type=Path, required=True)
    parser.add_argument("--sdk-openapi", type=Path, help="optional pinned local OpenAPI for SDK checks")
    args = parser.parse_args()
    if not args.opus.is_file():
        parser.error("approved local Opus library required")
    print(json.dumps(asyncio.run(run(str(args.opus.resolve()), args.sdk_openapi)), indent=2))
