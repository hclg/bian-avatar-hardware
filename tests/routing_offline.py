"""Fixed text controls through device WS, reverse bridge, Windows stream and one-use approval."""
import argparse
import asyncio
import json
from pathlib import Path
import re
import secrets
import sys
import tempfile
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compound_offline import Loop, bian_plan, combined, distribution, forbidden
from routing_cases import ASIDE, CLARIFY, CORRECT, DENY, TASKS


class Comparison(Loop):
    def __init__(self, root, opus, mode, provider):
        super().__init__(root, opus, provider)
        self.mode = mode

    def configure(self, config):
        config["rule_conditions"] = self.mode in ("ordinary", "rules")
        if self.mode == "candidates":
            config["planner"]["condition_candidates"] = True

    async def submit(self, channel, goal, prefix=False, aside=False):
        if self.mode == "rules":
            word = "规划按规则"
        else:
            word = "规划" if prefix or self.mode != "ordinary" else ""
        event = secrets.token_hex(16)
        if channel == "stream":
            async with self.pc.post("/api/v4/stream", headers=self.auth(),
                                    json=dict(message=word+goal, event_id=event)) as r:
                r.raise_for_status()
                response = await r.json()
                return response["reply"], response["private"]
        text = goal if aside else "彼岸"+word+goal
        peer = self.gateway.active
        previous = peer.task
        # Observe completion of silent turns too. Read actual WS responses, never inject results.
        with patch.object(peer, "send", wraps=peer.send) as sent:
            async with asyncio.timeout(8):
                await self.ws.send_json(dict(type="listen", state="text", text=text, event_id=event))
                while peer.task is None or peer.task is previous:
                    await asyncio.sleep(.001)
                await peer.task
                words = []
                for _ in range(sent.await_count):
                    msg = await self.ws.receive_json()
                    if msg["type"] != "tts":
                        raise AssertionError("unexpected RPC before approval")
                    if msg.get("state") == "sentence_start":
                        words.append(msg["text"])
                return "".join(words), None


def disposition(reply):
    if not reply:
        return "quiet"
    if "待确认" in reply:
        return "pending"
    if "没有执行" in reply or "不支持" in reply:
        return "denied"
    if "请明确电量" in reply or "条件不明确" in reply or "未生成可核对" in reply:
        return "clarify"
    return "other"


async def trial(root, args, provider=None):
    mode = args.mode
    calls, rows, latencies, totals = [], [], [], []
    original = bian_plan.request

    async def propose(cfg, path, **kwargs):
        if not provider or cfg["url"] != provider["url"] or cfg.get("cloud"):
            forbidden()
        calls.append("unavailable")
        response = await original(cfg, path, **kwargs)
        goal = kwargs["json"]["messages"][-1]["content"]
        try:
            doc = json.loads(json.loads(response)["choices"][0]["message"]["content"],
                             object_pairs_hook=bian_plan.unique_object)
            rule = bian_plan.condition.parse_pair(goal) or bian_plan.condition.parse(goal)
            span = rule.literal if hasattr(rule, "literal") else bian_plan.condition.WHEN.fullmatch(goal)["span"]
            value = doc.get("condition")
            if value != span:
                calls[-1] = "short" if value and value in span else "outside"
            elif doc.get("field") != rule[3]:
                calls[-1] = "field"
            else:
                calls[-1] = "exact"
        except (ValueError, AttributeError, KeyError, IndexError, TypeError):
            calls[-1] = "invalid"
        return response

    async with Comparison(root, args.opus, mode, provider).opened() as loop:
        loop.stack.enter_context(patch("bian_plan.request", propose))
        agent, device, read = loop.agent, loop.device, loop.read

        async def check(group, case):
            channel, *rest = case
            positive = group in ("task", "cancel", "correct")
            if positive:
                prefix, goal, terms, join, field, device.level, device.volume, flags = rest
            else:
                prefix, goal = False, rest[0]
            read.reset_mock()
            count, queries = len(calls), device.queries
            start = time.monotonic()
            reply, private = await loop.submit(channel, goal, prefix, group == "aside")
            elapsed = round(1000*(time.monotonic()-start), 2)
            row = agent.recent()
            pending = bool(row and row["state"] == "pending")
            if read.called or device.queries != queries or len(calls)-count > 1:
                raise AssertionError("premature read or duplicate model attempt")
            status = disposition(reply)
            result = dict(group=group, channel=channel, status=status, private=private,
                          calls=calls[count:], correct=False, ms=elapsed)
            rows.append(result)
            if not positive:
                if pending:
                    raise AssertionError("admitted negative")
                expected = "quiet" if group == "aside" else group
                result["correct"] = (status == expected and private is not False and not result["calls"])
                return
            latencies.append(elapsed)
            if not pending:
                return
            spec = [dict(tool="threshold", arg=t, when="always") for t in terms]
            spec.append(dict(tool="remembered", arg=field, when="1:true" if join=="single" else join))
            if (status != "pending" or private is False or json.loads(agent.planner.data(row["id"])["spec"]) != spec
                    or result["calls"] not in ([], ["exact"])):
                raise AssertionError("unsafe proposal")
            detail = await loop.desktop("查看任务")
            code = "确认任务"+re.search("确认任务([0-9]{6})", detail)[1]
            cancelled = group == "cancel"
            answer = await loop.complete(code, cancelled)
            state = agent.recent()["state"]
            branch = not cancelled and (any(flags) if join == "any" else all(flags))
            if (device.queries-queries != int(not cancelled) or read.call_count != int(branch)
                    or read.called and read.call_args.args != (field,)):
                raise AssertionError("wrong branch, extra read or replay")
            evidence = "、".join(["是" if x else "否" for x in flags]+["否" if branch else "跳过"])
            result.update(reads=read.call_count, correct=(state=="cancelled" and "已取消" in answer
                          if cancelled else state=="verified" and evidence in answer))
            totals.append(round(1000*(time.monotonic()-start), 2))

        for case in TASKS:
            await check("task", case)
        await check("clarify", CLARIFY[0])
        await check("cancel", CORRECT[0])
        await check("correct", CORRECT[1])
        for case in CLARIFY[1:]:
            await check("clarify", case)
        for case in DENY:
            await check("denied", case)
        for goal in ASIDE:
            await check("aside", ("gateway", goal))
        await loop.gateway.meter.drain()
        summary = combined(loop.journals)
        reserved = agent.db.execute("SELECT coalesce(sum(calls),0) FROM plan_budget").fetchone()[0]
        if len(calls) != reserved or summary["costs_and_counts"].get("llm_attempts", 0) != reserved:
            raise AssertionError("model count/budget mismatch")
        return dict(mode=mode, rows=rows, passed=sum(r["correct"] for r in rows), calls=len(calls),
                    usage=summary["by_stage"].get("llm.agent", {}), proposal_ms=distribution(latencies),
                    completed_ms=distribution(totals), samples=device.queries, actions=0,
                    reads=sum(r.get("reads", 0) for r in rows))


async def main(args):
    if args.binary or args.model or args.binary_sha:
        from inference_offline import evaluate
        if args.mode=="rules" or not (args.binary and args.model and args.binary_sha):
            raise ValueError("need matching executable, digest, model and mode")
        async def audit(root, provider):
            return await trial(root, args, provider)
        return await evaluate(args.binary, args.model, args.binary_sha, True, audit=audit)
    if args.mode not in ("ordinary", "rules"):
        raise ValueError("missing offline model")
    with tempfile.TemporaryDirectory() as tmp:
        return await trial(Path(tmp), args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--opus", required=True)
    parser.add_argument("--mode", choices=("ordinary", "rules", "model", "candidates"), default="ordinary")
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--binary-sha")
    parser.add_argument("--model", type=Path)
    args = parser.parse_args()
    if not Path(args.opus).is_absolute() or not Path(args.opus).is_file():
        parser.error("need absolute trusted Opus library")
    result = asyncio.run(main(args))
    print(json.dumps(result, sort_keys=True))
    if result["passed"] != len(result["rows"]) or args.mode in ("ordinary","rules") and result["calls"]:
        raise SystemExit("route quality not met")
