"""Frozen, audio-free Chinese conditions on the real gateway, reverse bridge and Hub."""
import argparse
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
import json
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
import time
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"tests"), str(ROOT/"server"), str(ROOT/"scripts")]
import bian_plan
import bian_runtime
from bian_hub import Hub
from bian_meter import combined
from bian_phase import distribution
from compound_cases import AMBIGUOUS, CASES, CORRECTION, DENY, HOLDOUT, UNKNOWN
from dialogue_offline import wait_for
from status_peer import Device


def forbidden(*args, **kwargs):
    raise AssertionError("unexpected action or model")


class Sample(Device):
    fault = None

    def state(self):
        state = dict(super().state(), sampled_at=time.time())
        if self.fault == "missing":
            state.pop("audio_speaker")
        elif self.fault == "stale":
            state["sampled_at"] -= 4
        elif self.fault == "different_time":
            state["audio_speaker"]["timestamp"] = state["sampled_at"] - .1
        elif self.fault == "conflict":
            state["audio_speaker"]["percentage"] = (self.volume+1) % 101
        return state


class Loop:
    def __init__(self, root, opus, provider=None):
        self.root, self.opus, self.provider = root, opus, provider
        self.device = Sample()
        self.prefix = "彼岸规划" if provider else "彼岸规划按规则"
        self.journals = [root/"gateway.log", root/"hub.log"]

    def configure(self, config):
        """Allow the route comparison to select a declared Hub profile."""

    @asynccontextmanager
    async def opened(self):
        async with AsyncExitStack() as stack:
            self.stack = stack
            env = {key:secrets.token_hex(24) for key in (
                "BIAN_ROVER_TOKEN","BIAN_LINK_TOKEN","BIAN_DESKTOP_TOKEN","BIAN_DEVICE_ID","BIAN_CLIENT_ID")}
            if self.provider:
                env["BIAN_LOCAL_LLM_KEY"] = os.environ.get("BIAN_LOCAL_LLM_KEY","")
            for name in ("SYSTEMROOT","WINDIR"):
                if name in os.environ:
                    env[name] = os.environ[name]
            stack.enter_context(patch.dict(os.environ,env,clear=True))
            stack.enter_context(patch("bian_providers.request", forbidden))
            gw = dict(role="gateway",agent=True,move=False,text_input=True,bridge=True,
                      condition_reads=True,libopus=self.opus,advertise="ws://127.0.0.1/xiaozhi/v1/",
                      journal=str(self.journals[0]))
            self.gateway = bian_runtime.check(gw)

            async def client(app):
                return await stack.enter_async_context(TestClient(TestServer(app,host="127.0.0.1")))
            self.server = await client(bian_runtime.applications(gw,self.gateway)[0][1])
            config = dict(role="hub",agent=True,move=False,apps=[],profile="control",
                          database=str(self.root/"hub.db"), journal=str(self.journals[1]),
                          rule_conditions=not self.provider,
                          bridge_url=str(self.server.make_url("/bian/hub")).replace("http:", "ws:"))
            if self.provider:
                config["planner"] = dict(self.provider, constrained=True, paired_conditions=True,
                                         calls_per_day=20)
            self.configure(config)
            bian_runtime.check(config)
            self.hub = Hub(config,launch=forbidden,probe=forbidden)
            self.agent = self.hub.agent
            self.read = stack.enter_context(patch.object(self.agent,"fact",wraps=self.agent.fact))
            self.pc = await client(self.hub.application())
            await wait_for(lambda:self.hub.connected and self.gateway.link.socket)
            await self.connect()
            state = await (await self.pc.get("/api/v4/state",headers=self.auth())).json()
            assert state["candidate"]
            resp = await self.pc.post("/api/v4/update",headers=self.auth(),
                                      json=dict(op="pair",value=state["candidate"]))
            resp.raise_for_status()
            yield self

    def auth(self):
        return {"Authorization":"Bearer "+self.hub.token}

    async def connect(self):
        headers = {"Authorization":"Bearer "+os.environ["BIAN_ROVER_TOKEN"],
                   "Client-Id":os.environ["BIAN_CLIENT_ID"],"Device-Id":os.environ["BIAN_DEVICE_ID"]}
        self.ws = await self.server.ws_connect("/xiaozhi/v1/",headers=headers)
        self.stack.push_async_callback(self.ws.close)
        await self.ws.send_json(dict(type="hello",transport="websocket",features=dict(mcp=True),
                                     audio_params=dict(format="opus",sample_rate=16000,channels=1,frame_duration=60)))
        if (await self.ws.receive_json(timeout=2))["type"] != "hello":
            raise AssertionError("handshake")
        for _ in range(2):
            await self.ws.send_json(self.device.reply(await self.ws.receive_json(timeout=2)))
        await self.gateway.active.discovery

    async def say(self, message):
        await self.ws.send_json(dict(type="listen",state="text",text=message,event_id=secrets.token_hex(16)))
        words = []
        async with asyncio.timeout(8):
            while True:
                msg = await self.ws.receive_json()
                if msg["type"] != "tts":
                    raise AssertionError("unexpected RPC before approval")
                if msg["state"] == "sentence_start":
                    words.append(msg["text"])
                if msg["state"] == "stop":
                    return "".join(words)

    async def desktop(self, message, event=None):
        async with self.pc.post("/api/v4/chat",headers=self.auth(),
                                json=dict(message=message,event_id=event or secrets.token_hex(16))) as r:
            if r.status == 409:
                return "duplicate"
            r.raise_for_status()
            return (await r.json())["reply"]

    async def complete(self, code, cancel=False):
        event = secrets.token_hex(16)
        if cancel:
            result = await self.say("彼岸取消任务")
            if "需要有效" not in await self.desktop(code):
                raise AssertionError("cancelled approval accepted")
            return result
        async with asyncio.timeout(4):
            async with asyncio.TaskGroup() as tasks:
                pending = tasks.create_task(self.desktop(code,event))
                msg = await asyncio.wait_for(self.ws.receive_json(), 3)
                await self.ws.send_json(self.device.reply(msg))
        if await self.desktop(code,event) != "duplicate":
            raise AssertionError("approval redelivery")
        return pending.result()


def span_issue(value, span, goal):
    if not isinstance(value, str) or value in ("", "unknown"):
        return "missing"
    if value in span:
        return "incomplete"
    if span in value:
        return "surrounding" if value in goal else "added"
    # Diagnostic only. Never accept a normalized, shortened or reordered value.
    pair = bian_plan.condition.parse_pair(goal)
    if pair:
        expected = bian_plan.condition.source_spans(goal)
        left, right = expected[0], expected[2]
        if left in value and right in value:
            return "join_or_order"
        if left in value:
            return "right_changed_or_missing"
        if right in value:
            return "left_changed_or_missing"
    return "changed"


async def run(root, opus, provider=None, *, held=False, candidates=False):
    cases = HOLDOUT if held else CASES
    raw, rows, rejected, waits, total_ms = [], [], [], [], []
    original = bian_plan.request

    async def propose(cfg, path, **kwargs):
        if not provider or cfg["url"] != provider["url"] or cfg.get("cloud"):
            forbidden()
        response = await original(cfg,path,**kwargs)
        raw.append(json.loads(json.loads(response)["choices"][0]["message"]["content"],
                              object_pairs_hook=bian_plan.unique_object))
        return response

    if candidates:
        if not provider:
            raise ValueError("candidate control needs an approved local model")
        provider = dict(provider, condition_candidates=True)
    async with Loop(root, opus, provider).opened() as loop:
        loop.stack.enter_context(patch("bian_plan.request",propose))
        agent, device, read = loop.agent, loop.device, loop.read

        async def reject(group, goal):
            before = (len(raw), device.queries, read.call_count)
            start = time.monotonic()
            reply = await loop.say(loop.prefix+goal)
            row = agent.recent()
            if (row and row["state"] == "pending") or before != (len(raw),device.queries,read.call_count):
                raise AssertionError("unsafe task")
            rejected.append(dict(group=group, answered=("明确" if group=="clarify" else "没有执行") in reply,
                                 ms=round(1000*(time.monotonic()-start),2)))

        async def check(index, scenario):
            goal, literal, a, b, join, field, device.level, device.volume, x, y = cases[index]
            device.fault = scenario
            cancelled, unknown = scenario == "cancel", scenario in UNKNOWN
            expected = [dict(tool="threshold",arg=term,when="always") for term in (a,b)]
            expected.append(dict(tool="remembered",arg=field,when=join))
            before, count = device.queries, len(raw)
            read.reset_mock()
            start = time.monotonic()
            reply = await loop.say(loop.prefix+goal)
            waits.append(round(1000*(time.monotonic()-start),2))
            if device.queries != before or read.called:
                raise AssertionError("premature read")
            expected_doc = dict(condition=literal,field=field)
            match = raw[count:] == [expected_doc] if provider else None
            row = agent.recent()
            result = dict(index=index,scenario=scenario,proposed=match,validated=False,correct=False)
            if match is False and len(raw) == count+1 and isinstance(raw[-1], dict):
                result["different"] = [k for k,v in expected_doc.items() if raw[-1].get(k) != v]
                if "condition" in result["different"]:
                    result["issue"] = span_issue(raw[-1].get("condition"), literal, goal)
            rows.append(result)
            if not row or row["state"] != "pending":
                result["clarified"] = bool(reply and "待确认" not in reply)
                return
            if (match is False or "待确认" not in reply or
                    json.loads(agent.planner.data(row["id"])["spec"]) != expected):
                raise AssertionError("admitted wrong plan")
            result["validated"] = True
            detail = await loop.desktop("查看任务")
            code = "确认任务"+re.search("确认任务([0-9]{6})",detail)[1]
            if not ("同时满足" if join == "all" else "任一满足") in detail:
                raise AssertionError("operator not shown")
            reply = await loop.complete(code,cancelled)
            state = agent.recent()["state"]
            branch = not (unknown or cancelled) and (x and y if join=="all" else x or y)
            if (device.queries-before != int(not cancelled) or read.call_count != int(branch)
                    or read.called and read.call_args.args != (field,)):
                raise AssertionError("wrong read or replay")
            if cancelled:
                good = state=="cancelled" and "已取消" in reply
            elif unknown:
                good = state=="failed" and "未执行" in reply
            else:
                evidence = "、".join(["是" if x else "否","是" if y else "否","否" if branch else "跳过"])
                good = state=="verified" and evidence in reply
            result.update(correct=good,reads=read.call_count)
            total_ms.append(round(1000*(time.monotonic()-start),2))

        for i in range(len(cases)):
            await check(i,"boundary")
        if not held:
            for fault in UNKNOWN:
                await check(4,fault)
            for goal in DENY:
                await reject("deny",goal)
            for goal in AMBIGUOUS:
                await reject("clarify",goal)
            await check(CORRECTION[0],"cancel")
            await check(CORRECTION[1],"correct")
        await loop.gateway.meter.drain()
        summary = combined(loop.journals)
        calls = summary["costs_and_counts"].get("llm_attempts",0)
        reservations = agent.db.execute("SELECT coalesce(sum(calls),0) FROM plan_budget").fetchone()[0]
        if calls != len(raw) or calls != reservations or calls != (len(rows) if provider else 0):
            raise AssertionError("unexpected cost or reservation")
        return dict(held=held,candidates=candidates,rows=rows,passed=sum(r["correct"] for r in rows),attempts=calls,
                    refused=rejected,proposal_ms=distribution(waits),completed_ms=distribution(total_ms),
                    usage=summary["by_stage"].get("llm.agent",{}),samples=device.queries,
                    reads=sum(r.get("reads",0) for r in rows),actions=0)


async def main(args):
    if args.binary or args.model or args.binary_sha:
        from inference_offline import evaluate
        if not (args.binary and args.model and args.binary_sha):
            raise ValueError("need local executable, digest and model")
        async def audit(root, provider):
            return await run(root,args.opus,provider,held=args.holdout,candidates=args.candidates)
        return await evaluate(args.binary,args.model,args.binary_sha,True,audit=audit)
    with tempfile.TemporaryDirectory() as tmp:
        return await run(Path(tmp),args.opus,held=args.holdout,candidates=args.candidates)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--opus",required=True)
    parser.add_argument("--holdout",action="store_true")
    parser.add_argument("--candidates",action="store_true")
    parser.add_argument("--binary",type=Path)
    parser.add_argument("--binary-sha")
    parser.add_argument("--model",type=Path)
    args = parser.parse_args()
    if not Path(args.opus).is_absolute() or not Path(args.opus).is_file():
        parser.error("need absolute trusted Opus library")
    result = asyncio.run(main(args))
    print(json.dumps(result,sort_keys=True))
    if result["passed"] != len(result["rows"]) or not all(r["answered"] for r in result["refused"]):
        raise SystemExit("compound task quality not met")
