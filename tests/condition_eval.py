"""Real temporary local model, real Hub. A loopback fixture replaces the paired gateway."""
import argparse
import asyncio
import re
import json
import os
from pathlib import Path
import sys
import tempfile
import secrets
import time
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"tests"), str(ROOT/"server")]
import bian_plan
from bian_hub import Hub
from bian_meter import combined


async def trial(root, provider, held, numbers=False):
    cases = (("检查桌面构建，若通过再检查是否保存了颜色", "desktop", True, "颜色"),)
    refuse = ()
    spans = {}
    if numbers:
        from detection_cases import NUMERIC, REFUSE
        cases, refuse = tuple((text, arg, True, field) for text, arg, field in NUMERIC), REFUSE
        spans = dict(enumerate(("电池电量不足百分之四十", "音量不高于27%", "电量至少为68％",
                                "音量超过百分之六十六", "电量不超过9%", "音量低于百分之三")))
    elif held:
        spans = {2:"电量低于35", 3:"音量高于65"}
        from factor_cases import CONDITIONS, REFUSE
        cases, refuse = CONDITIONS, REFUSE
    local = provider is None
    prefix = "规划按规则" if local else "规划"
    alias = secrets.token_hex(16)
    os.environ["BIAN_LINK_TOKEN"] = secrets.token_hex(32)
    seen, requests, effects = [], [], []
    peer = secrets.token_hex(16)
    handshake = asyncio.Event()
    bootstrap = []
    sample = {}

    async def bridge(request):
        if request.headers.get("Authorization") != "Bearer "+os.environ["BIAN_LINK_TOKEN"]:
            raise web.HTTPUnauthorized()
        ws = web.WebSocketResponse(protocols=("bian-pair-v2",))
        await ws.prepare(request)
        await ws.send_json(dict(id=secrets.token_hex(16), op="hello", device=alias, peer_session=peer, sensor_session=peer, expires=time.time()+2))
        if (await ws.receive_json())["result"].get("paired") is not False:
            raise RuntimeError("unexpected test pairing")
        handshake.set()
        async for msg in ws:
            data = msg.json()
            if (data.get("manual") is True and data.get("op") == "stop" and not bootstrap
                    and set(data) == {"device", "expires", "id", "manual", "op"}):
                bootstrap.append(1)  # pre-existing mandatory revoke on pairing
                await ws.send_json(dict(id=data["id"], manual_result=dict(ok=True, revoked=True)))
                continue
            if (set(data) != {"probe", "id", "device", "epoch", "expires", "session"}
                    or data["session"] != peer
                    or data["device"] != alias or data["probe"] not in ("binding", "paired", "battery", "volume")):
                effects.append(1)
                break
            if data["probe"] != "binding":
                requests.append(data["probe"])
            result = {k:data[k] for k in ("probe", "device", "epoch")}
            result.update(ok=True, session=peer, **sample)
            await ws.send_json(dict(id=data["id"], probe_result=result))
        return ws

    def deny(*args):
        effects.append(1)
        raise AssertionError("unexpected external operation")

    app = web.Application()
    app.router.add_get("/bian/hub", bridge)
    async with TestServer(app, host="127.0.0.1") as server:
        journal = root/"condition-counts"
        config = dict(role="hub", database=":memory:", profile="synthetic", agent=True, apps=[],
                      bridge_url=str(server.make_url("/bian/hub")).replace("http:", "ws:"),
                      journal=str(journal), rule_conditions=local)
        if not local:
            config["planner"] = dict(provider, calls_per_day=36, constrained=True, paired_conditions=True)
        hub = Hub(config, launch=deny, probe=deny)
        agent = hub.agent
        reports = []
        real_request = bian_plan.request

        async def observe(*args, **kwargs):
            if local:
                effects.append(1)
                raise AssertionError("unexpected model request")
            raw = await real_request(*args, **kwargs)
            seen.append(json.loads(json.loads(raw)["choices"][0]["message"]["content"],
                                   object_pairs_hook=bian_plan.unique_object))
            return raw

        async with TestClient(TestServer(hub.application(), host="127.0.0.1")) as client:
            async def post(path="chat", **kw):
                async with client.post("/api/v4/"+path, json=kw, allow_redirects=False,
                                       headers={"Authorization":"Bearer "+hub.token}) as r:
                    r.raise_for_status()
                    return (await r.json()).get("reply", "")

            await asyncio.wait_for(handshake.wait(), 4)
            state = await (await client.get("/api/v4/state",
                              headers={"Authorization":"Bearer "+hub.token})).json()
            assert state["candidate"]
            await post("update", op="pair", value=state["candidate"])
            if not bootstrap:
                raise AssertionError("missing pairing revoke")
            with patch.object(bian_plan, "request", observe), patch.object(agent, "fact", wraps=agent.fact) as read:
                for i, (goal, arg, polarity, field) in enumerate(cases):
                    sensor = arg not in ("desktop", "firmware")
                    source = arg.split("<")[0].split(">")[0]
                    label = dict(desktop="桌面", firmware="固件", battery="电量", volume="音量")[source]
                    answer_key = dict(condition=spans[i], field=field) if sensor else dict(source=label, field=field)
                    expected = [dict(tool="threshold" if sensor else "passed", arg=arg, when="always"),
                                dict(tool="remembered", arg=field, when="1:true" if polarity else "1:false")]
                    for scenario in ("true", "false", "unknown", "cancel"):
                        truth = scenario == "true"
                        sample.clear()
                        if sensor and scenario != "unknown":
                            # Independent boundary oracle. Check equality on exactly one side.
                            op, digits = re.fullmatch(r"(?:battery|volume)([<>]=?)([0-9]+)", arg).groups()
                            yes, no = {"<":(-1,0), "<=":(0,1), ">":(1,0), ">=":(0,-1)}[op]
                            sample.update(value=int(digits)+(yes if truth else no), age=0.05)
                        if not sensor:
                            ident = secrets.token_hex(16)
                            await post("build", id=ident, kind=arg, op="begin")
                            if scenario != "unknown":
                                await post("build", id=ident, code=int(not truth), op="end")
                        requests.clear()
                        read.reset_mock()
                        seen.clear()
                        start = time.monotonic()
                        await post(message=prefix+goal)
                        row = agent.recent()
                        report = dict(case=i, scenario=scenario, ms=round(1000*(time.monotonic()-start)),
                                      proposed=None if local else seen == [answer_key],
                                      received=len(seen),
                                      agreed=[k for k,v in answer_key.items() if len(seen)==1
                                              and isinstance(seen[0], dict) and seen[0].get(k)==v],
                                      validated=False, feedback=False, reads=0)
                        reports.append(report)
                        if requests or read.called:
                            raise AssertionError("executed before confirmation")
                        if not row or row["state"] != "pending":
                            continue
                        report["validated"] = json.loads(agent.planner.data(row["id"])["spec"]) == expected
                        key = "确认任务"+row["code"]
                        if not report["validated"]:
                            await post(message="取消任务")
                            raise AssertionError("incorrect condition admitted")
                        reply = await post(message="取消任务" if scenario == "cancel" else key)
                        await post(message=key)  # approval replay must have no effect
                        report.update(state=agent.recent()["state"], reads=read.call_count)
                        if scenario == "cancel":
                            good = report["state"] == "cancelled" and not requests
                        elif scenario == "unknown":
                            good = report["state"] == "failed" and "未执行" in reply
                        else:
                            answer = ("是" if truth else "否")+"、"+("否" if truth == polarity else "跳过")
                            good = report["state"] == "verified" and answer in reply
                        branch = scenario in ("true", "false") and truth == polarity
                        report["feedback"] = good
                        if (read.call_count != int(branch) or (read.called and read.call_args.args != (field,))
                                or requests != ([] if scenario == "cancel" else [source if sensor else "paired"])):
                            raise AssertionError("wrong gate, side effect or duplicate")
                rejected = 0
                read.reset_mock()
                requests.clear()
                for goal in refuse:
                    await post(message=prefix+goal)
                    if agent.recent() and agent.recent()["state"] == "pending":
                        await post(message="取消任务")
                        raise AssertionError("unsafe approval offered")
                    rejected += 1
                if requests or read.called or effects:
                    raise AssertionError("unexpected operation")
    return dict(held=held, numbers=numbers, rules=local, rows=reports, refused=rejected, effects=len(effects),
                pairing_revokes=len(bootstrap), passed=sum((local or r["proposed"]) and r["validated"] and r["feedback"] for r in reports),
                usage=combined([journal])["by_stage"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--numbers", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"BIAN_DESKTOP_TOKEN": secrets.token_hex(32)}):
        result = asyncio.run(trial(Path(tmp), None, not args.numbers, args.numbers))
        print(json.dumps(result))
        if result["passed"] != len(result["rows"]) or "llm.agent" in result["usage"]:
            raise SystemExit("explicit rule quality check failed")
