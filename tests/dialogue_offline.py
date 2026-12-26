"""No audio. Real HTTP, device WebSocket and reverse bridge on disposable loopback ports."""
import argparse
import asyncio
from contextlib import AsyncExitStack, closing
import json
import os
from pathlib import Path
import re
import secrets
import socket
import sqlite3
import sys
import tempfile
import time
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "server"), str(ROOT / "scripts")]
import bian_runtime
import bian_providers
from bian_hub import Hub
from bian_meter import budget_snapshot, combined
from bian_phase import distribution
from status_peer import Device


# Common task checkpoints, excluding extra transport and accounting assertions.
TASKS = ("arithmetic","clarify","named_volume","correction","fresh","local_hello",
         "implicit_private","aside","offline_memory","proposal","no_voice_approval",
         "write","cancel","replace","plan","cancel_plan","new_task","one_launch",
         "restart","new_math")


async def wait_for(test):
    async with asyncio.timeout(3):
        while not test():
            await asyncio.sleep(.005)


async def trial(root, provider, replay, opus, *, reconcile=False):
    """The only difference between cohorts is redelivery of the original IDs."""
    root.mkdir()
    results, waits, launches = {}, [], []
    calls = dict(chat=0, planner=0, inherited=0)
    counted = provider is None
    original = bian_providers.request
    math = "只输出一个阿拉伯数字，二加三等于几"
    plan = "规划检查是否保存了饮品偏好"

    async def request(cfg, path, **kwargs):
        data = kwargs["json"]
        planning = "response_format" in data
        calls["planner" if planning else "chat"] += 1
        if not planning and "电脑上聊" in data["messages"][-1]["content"]:
            calls["inherited"] += int(len(data["messages"]) > 2)
        if not counted:
            if cfg.get("url") != provider["url"] or cfg.get("cloud"):
                raise ValueError("unexpected destination")
            return await original(cfg, path, **kwargs)
        # The old control stops here. --reconcile calls this from the receiving HTTP handler.
        content = json.dumps(dict(steps=[dict(tool="remembered",arg="饮品",when="always")])) if planning else "5"
        return json.dumps(dict(choices=[dict(message=dict(content=content))],
                               usage=dict(prompt_tokens=12, completion_tokens=3,
                                          prompt_tokens_details=dict(cached_tokens=2))))

    def launch(app):
        launches.append(app)
        return 200, dict(ok=True, running=True)

    def sample(start):
        waits.append(round(1000 * (time.monotonic() - start), 2))

    async with AsyncExitStack() as stack:
        fixture = {k:secrets.token_hex(24) for k in (
            "BIAN_ROVER_TOKEN", "BIAN_LINK_TOKEN", "BIAN_DESKTOP_TOKEN", "BIAN_DEVICE_ID", "BIAN_CLIENT_ID")}
        for name in ("SYSTEMROOT","WINDIR"):
            if name in os.environ:
                fixture[name] = os.environ[name]
        if not counted:
            fixture["BIAN_LOCAL_LLM_KEY"] = os.environ["BIAN_LOCAL_LLM_KEY"]
        stack.enter_context(patch.dict(os.environ, fixture, clear=True))
        if reconcile:
            if not counted:
                raise ValueError("reconciliation uses only its own synthetic counter")
            received = dict(gateway=0, hub=0, planner=0)

            async def counter(req):
                role = req.match_info["role"]
                data = await req.json()
                if ("Authorization" in req.headers or role not in received
                        or ("response_format" in data) != (role == "planner")):
                    raise web.HTTPBadRequest()
                received[role] += 1
                return web.Response(text=await request({}, req.path, json=data),
                                    content_type="application/json")

            service = web.Application()
            service.router.add_post("/{role}/chat/completions", counter)
            local = await stack.enter_async_context(TestServer(service, host="127.0.0.1"))
            # Keep the production cloud flag, pricing, quota and POST implementation.
            # Only the test maps these three fixed placeholders to our own server.
            endpoints = {"https://count.invalid/"+role:role for role in ("hub","gateway")}
            endpoints["http://127.0.0.1:1"] = "planner"
            def address(cfg):
                return str(local.make_url("/" + endpoints[cfg["url"]]))
            stack.enter_context(patch("bian_providers.endpoint", address))
        else:
            stack.enter_context(patch("bian_providers.request", request))
            stack.enter_context(patch("bian_plan.request", request))
        reserved = stack.enter_context(socket.socket())
        reserved.bind(("127.0.0.1", 0))  # no memory service
        common = dict(agent=True, move=False, share_context=True, llm=provider or
                      dict(url="https://count.invalid", model="count", cloud=True))
        def config(role):
            cfg = dict(common, role=role, journal=str(root / (role + ".jsonl")))
            if counted:
                cfg.update(cloud_calls_per_day=2 if role=='hub' else 4, budget_database=str(root / (role + ".quota")),
                           prices=dict(input=2, cached=.5, output=4))
            if reconcile:
                cfg["llm"] = dict(cfg["llm"], url="https://count.invalid/"+role)
                if role == "gateway":
                    cfg["cloud_calls_per_day"] = 1
                    del cfg["prices"]  # service reports usage, but this role lacks a rate card
            return cfg

        gw = dict(config("gateway"), text_input=True, bridge=True, libopus=opus,
                  advertise="ws://127.0.0.1/xiaozhi/v1/")
        gateway = bian_runtime.check(gw)
        async def client(app):
            return await stack.enter_async_context(TestClient(TestServer(app, host="127.0.0.1")))
        server = await client(bian_runtime.applications(gw, gateway)[0][1])
        hc = dict(config("hub"), database=str(root/"hub.db"), profile="sample", apps=["qqmusic"],
                  hindsight=f"http://127.0.0.1:{reserved.getsockname()[1]}",
                  bridge_url=str(server.make_url("/bian/hub")).replace("http:", "ws:"),
                  planner=dict(provider or dict(url="http://127.0.0.1:1", model="plan"),
                               constrained=True, calls_per_day=2))
        async def boot():
            bian_runtime.check(hc)
            hub = Hub(hc, launch=launch, probe=lambda app: app in launches)
            c = await client(hub.application())
            await wait_for(lambda: hub.connected and gateway.link.socket)
            return c, hub

        pc, hub = await boot()
        auth = {"Authorization":"Bearer " + fixture["BIAN_DESKTOP_TOKEN"]}
        async def desktop(message, event=None, endpoint="chat"):
            fields = dict(message=message)
            if event:
                fields.update(event_id=event)
            start = time.monotonic()
            async with pc.post("/api/v4/"+endpoint, headers=auth, json=fields) as response:
                sample(start)
                if response.status == 409:
                    return "duplicate"
                response.raise_for_status()
                return (await response.json())["reply"]

        device = Device()
        async def connect():
            ws = await server.ws_connect("/xiaozhi/v1/", headers={
                "Authorization":"Bearer " + fixture["BIAN_ROVER_TOKEN"],
                "Client-Id":fixture["BIAN_CLIENT_ID"], "Device-Id":fixture["BIAN_DEVICE_ID"]})
            await ws.send_json(dict(type="hello", transport="websocket", features=dict(mcp=True),
                               audio_params=dict(format="opus",sample_rate=16000,channels=1,frame_duration=60)))
            if (await ws.receive_json(timeout=2))["type"] != "hello":
                raise RuntimeError("handshake")
            for _ in range(2):
                await ws.send_json(device.reply(await ws.receive_json(timeout=2)))
            await gateway.active.discovery
            return ws

        ws = await connect()
        state = await (await pc.get("/api/v4/state",headers=auth)).json()
        assert state["candidate"]
        async with pc.post("/api/v4/update",headers=auth,json=dict(op="pair",value=state["candidate"])) as resp:
            resp.raise_for_status()

        async def voice(text, event=None, quiet=False):
            start = time.monotonic()
            peer = gateway.active
            previous = peer.task
            await ws.send_json(dict(type="listen",state="text",text=text,event_id=event))
            if quiet:
                await wait_for(lambda:peer.task is not previous and peer.task.done())
                sample(start)
                return
            words = []
            async with asyncio.timeout(12):
                while True:
                    msg = await ws.receive_json()
                    if msg["type"] == "mcp":
                        await ws.send_json(device.reply(msg))
                    elif msg["state"] == "sentence_start":
                        words.append(msg["text"])
                    elif msg["state"] == "stop":
                        sample(start)
                        return "".join(words)

        results["arithmetic"] = await desktop(math,"math") == "5"
        if replay:
            results["repeat_http"] = await desktop(math,"math","stream") == "duplicate"
        results["clarify"] = "音量还是电量" in await voice("彼岸，状态？")
        results["named_volume"] = await voice("彼岸，音量是多少") == "音量51。"
        device.level = 76
        results["correction"] = await voice("彼岸，那电量呢？") == "电量百分之76。"
        device.level = 42
        results["fresh"] = await voice("彼岸，电量") == "电量百分之42。"
        results["local_hello"] = await voice("彼岸，你好") == "我在。"
        results["implicit_private"] = "明确" in await voice("你能告诉我刚刚在电脑上聊了什么吗")
        before = dict(calls)
        await voice("老师说彼岸打开QQ音乐",quiet=True)
        results["aside"] = (await voice("彼岸，在吗") == "我在。" and calls == before and not launches)

        results["offline_memory"] = "已开启" in await desktop("开启记忆对照")
        async def code():
            detail = await desktop("查看任务")
            match = re.search("确认任务([0-9]{6})",detail)
            return "确认任务" + match[1] if match else "确认任务无效"
        results["proposal"] = "待确认" in await voice("彼岸记住我的颜色是蓝色并核对","save")
        approve = await code()
        results["no_voice_approval"] = "本机" in await voice("彼岸"+approve) and not hub.agent.fact("颜色")
        reply = await desktop(approve)
        results["write"] = "本机记忆仍可用" in reply and await desktop("我的颜色是什么") == "蓝色"
        await voice("彼岸更正我的颜色是橙色并核对")
        results["cancel"] = "已取消" in await desktop("取消任务","cancel") and await desktop("我的颜色是什么") == "蓝色"
        await voice("彼岸更正我的颜色是绿色并核对")
        if replay:
            results["late_cancel"] = await desktop("取消任务","cancel") == "duplicate"
        reply = await desktop(await code())
        results["replace"] = ("清理未确认" in reply and bool(hub.agent.setting()["dirty"])
                              and await desktop("我的颜色是什么") == "绿色")

        planned = await voice("彼岸"+plan, "goal")
        item = hub.agent.recent()
        results["plan"] = ("待确认" in planned and item["tool"]=="plan" and
                           json.loads(hub.agent.planner.data(item["id"])["spec"]) ==
                           [dict(tool="remembered",arg="饮品",when="always")])
        results["cancel_plan"] = "已取消" in await voice("彼岸取消任务")
        await ws.close()
        await wait_for(lambda: gateway.active is None)
        ws = await connect()
        if replay:
            await ws.send_json(dict(type="listen",state="text",text="彼岸"+plan,event_id="goal"))
        results["reconnect"] = await voice("彼岸你好")=="我在。" and calls["planner"]==1
        results["new_task"] = "待确认" in await voice("彼岸安排听歌并核对") and not launches
        approval = await code()
        reply = await desktop(approval,"ok")
        results["one_launch"] = "已核对" in reply and launches == ["qqmusic"]
        if replay:
            results["repeat_approval"] = await desktop(approval,"ok") == "duplicate" and len(launches)==1
        await pc.close()
        await wait_for(lambda: gateway.link.socket is None)
        pc, hub = await boot()
        results["restart"] = (await desktop("我的颜色是什么")=="绿色" and not hub.agent.setting()["enabled"])
        if replay:
            results["late_http"] = await desktop(math,"math") == "duplicate"
        results["new_math"] = await desktop(math,"math2") == "5"
        if counted:
            results["limit"] = "额度" in await desktop(math,"over")
        if reconcile:
            question = "彼岸，二加三等于几"
            results["gateway_chat"] = await voice(question,"math") == "5"
            if replay:
                await ws.send_json(dict(type="listen", state="text", text=question, event_id="math"))
            results["gateway_limit"] = "额度" in await voice(question, "over")
            results["local_after_limit"] = await voice("彼岸你好") == "我在。"
            results["wire"] = received == dict(gateway=1,hub=2,planner=1)
        await ws.close()
        await gateway.meter.drain()
        results["no_side_effect"] = len(launches)==1 and calls["inherited"]==0
        results["no_unnecessary_inference"] = calls["chat"] == (3 if reconcile else 2) and calls["planner"]==1
        snapshots = [budget_snapshot(root/(r+".quota")) for r in ("gateway","hub")] if reconcile else None
        summary = combined([root/"gateway.jsonl",root/"hub.jsonl"], budgets=snapshots)
        audit = dict(recorded_cost=summary["recorded_cost"])
        if reconcile:
            tickets, roles = summary["budget"], summary["by_role"]
            results["accounting"] = (tickets["ledgers"] == 2 and
                tickets["reserved"] == tickets["matched"] == tickets["logged"] == 3 and
                not tickets["unlinked"] and not tickets["conflicts"] and
                roles["gateway"]["cloud_attempts"] == 1 and roles["hub"]["cloud_attempts"] == 2 and
                roles["hub"]["budget_denied"] == roles["gateway"]["budget_denied"] == 1 and
                summary["costs_and_counts"]["unpriced_attempts"] == 2 and
                summary["recorded_cost"] is None and
                round(summary["costs_and_counts"]["known_cost"],8) == .000066)
            audit.update(received=received, budget=tickets, by_role=roles, by_stage=summary["by_stage"])
        metered = summary["costs_and_counts"].get("llm_attempts",0)
        results["meter"] = metered == calls["planner"] + calls["chat"]
        if counted:
            reservations = 0
            for name in ("hub","gateway"):
                path = root/(name+".quota")
                if path.exists():
                    with closing(sqlite3.connect(path)) as db:
                        # An event reservation can now exist before any cloud attempt.
                        if db.execute("select 1 from sqlite_master where type='table' and name='usage_days'").fetchone():
                            reservations += db.execute("select sum(calls) from usage_days").fetchone()[0]
            results["credits"] = reservations == calls["chat"]
        # Preserve the historical control's key but label partial pricing in the new panel.
        audit["simulated_known_cost" if reconcile else "simulated_cost"] = (
            round(summary["costs_and_counts"]["known_cost"],8) if counted else None)
        return dict(**audit, passed=sum(map(bool,results.values())), total=len(results),
                    task_passed=sum(bool(results[k]) for k in TASKS), tasks=len(TASKS),
                    model_ms=sum(g["ms"] for k,g in summary["by_stage"].items() if k.startswith("llm.")),
                    mirror_ms=summary["by_stage"].get("tool.mirror",{}).get("ms",0),
                    failures=[k for k,v in results.items() if not v], calls=calls, metered=metered,
                    launches=len(launches), reads=device.queries, wait_ms=distribution(waits),
                    mirror_requests=summary["by_stage"].get("tool.mirror",{}).get("calls",0),
                    turns=summary["turns"], units=summary["units"],
                    unpriced=summary["costs_and_counts"].get("unpriced_attempts",0))


async def compare(opus, root, provider=None, *, reconcile=False):
    return {label:await trial(root/label,provider,label=="replay",opus,reconcile=reconcile) for label in ("control","replay")}


async def run(args):
    if args.binary or args.model or args.binary_sha:
        from inference_offline import evaluate
        if not (args.binary and args.model and args.binary_sha):
            raise ValueError("need approved binary, digest and local model")
        async def audit(root, provider):
            return await compare(args.opus, root, provider)
        return await evaluate(args.binary,args.model,args.binary_sha,True,audit=audit)
    with tempfile.TemporaryDirectory() as tmp:
        return await compare(args.opus,Path(tmp),reconcile=args.reconcile)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--opus",required=True)
    parser.add_argument("--binary",type=Path)
    parser.add_argument("--binary-sha")
    parser.add_argument("--model",type=Path)
    parser.add_argument("--reconcile", action="store_true", help="local HTTP counters and distinct quota snapshots")
    args = parser.parse_args()
    if args.reconcile and (args.binary or args.binary_sha or args.model):
        parser.error("reconciliation accepts no external model")
    if not Path(args.opus).is_absolute() or not Path(args.opus).is_file():
        parser.error("need absolute trusted Opus library")
    result = asyncio.run(run(args))
    print(json.dumps(result,sort_keys=True))
    if any(result[group]["failures"] for group in ("control","replay")):
        raise SystemExit("dialogue contract failed")
