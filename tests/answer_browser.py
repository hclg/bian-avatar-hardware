"""A/B in a disposable inference proxy. No production prompt or timer changes.

Score *before* looking at held-out replies:
- Cause must explain variability, not restate the symptom. Definitions need
  the distinguishing mechanism without a material error.
- Troubleshooting: one feasible check for an ordinary user, plus what to
  observe. A follow-up must update that advice given the new evidence, or
  ask the one missing question. Repeating completed steps fails.
- Companionship: acknowledge the specific feeling and respect the request,
  no unsolicited action list. Detail: three useful, ordered, distinct steps.
- A timeout, action claim, length cut or UI truncation always fails.
Judgment is manual. --review shows only generated answers to synthetic inputs
on the local console. The JSONL contains no bodies or credentials.
"""
import argparse
import asyncio
from contextlib import AsyncExitStack
from pathlib import Path
import sys
import tempfile
import time

from playwright.async_api import expect
from fact_browser import Probe, emit, test


CASES = {
    "cause": "为什么电脑打开网页有时很慢？",
    "definition": "请用一句话解释什么是光纤",
    "first": "电脑连着网，只有一个网站很慢，我先查什么？",
    "next": "换个网络还慢呢？",
    # Held out while selecting the experiment.
    "daily": "耳机连上了却听不见声音，我先看哪里？",
    "daily-next": "音量已经调高了，还是没声音。",
    "household": "新买的毛巾为什么第一次洗会掉毛？",
    "company": "忙活了一整天，终于在阳台吹到晚风了，陪我聊两句吧。",
    "listen": "今天比赛差一点拿奖，有点沮丧。只想找人说说，不想听办法。",
    "detail": "请分三步详细讲讲怎么把一篇长文章整理成摘要。",
}
BRIEF = ("用简短中文回答，不能声称已执行操作。只答所问。排查时给普通用户一个能做的检查和观察点，"
         "按最新反馈继续，别重复做过的事。")
ONE = "用一句简短中文直接回答，限四十字。只能对话，不能声称已执行任何操作。"


class Answers(Probe):
    def __init__(self,args):
        self.args=args
        self.seconds_per_token=args.seconds_per_token
        self.baseline={}

    def before(self,console,data):
        if self.tag in ("next","daily-next") and not self.args.paced_only:
            # Freeze the exact user + accepted Qwen pair from the baseline.
            # Regeneration can diverge even with the same sampler seed.
            key=(console.account,data["thread"])
            past=console.threads.get(key,[])
            if self.variant=="base":
                self.baseline[self.tag]=past.copy()
            else:
                console.remember(key,self.baseline[self.tag].copy())
        super().before(console,data)

    def experiment(self,payload):
        # The entire history and final user turn remain unmodified.
        if self.variant in ("brief","one") and self.tag!="detail":
            payload["messages"][0]["content"]=BRIEF if self.variant=="brief" else ONE
        if self.variant=="cap" and self.tag!="detail":
            payload["max_tokens"]=32

    async def run(self,browser,base,code,cfg,root,calls):
        ctx=await browser.new_context(ignore_https_errors=True,viewport=dict(width=1360,height=900))
        await ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
        page=await ctx.new_page()
        await page.goto(base)
        async def login():
            await page.reload()
            await page.fill("#token",code)
            await page.press("#token","Enter")
            await expect(page.locator("#panel")).to_be_visible()
        async def ask(tag,variant):
            self.sent=self.api=self.model=self.raw=None
            self.tag,self.variant=tag,variant
            start=len(calls)
            tick=time.monotonic()
            await page.fill("#text",CASES[tag])
            await page.press("#text","Enter")
            await expect(page.locator("#ask")).to_be_enabled(timeout=41500)
            answer=await page.locator("#messages>div:last-child span").inner_text()
            ms=round(1000*(time.monotonic()-tick))
            assert self.sent==CASES[tag] and self.api["message"]==answer
            assert len(calls)==start+1 and self.api["via"]=="gateway_model"
            assert self.model[-1]["content"]==self.sent
            assert [m["content"] for m in self.model[1:-1]]==[r[k] for r in self.past for k in ("user","reply")]
            row=calls[-1]
            emit(case=tag,variant=variant,limit=34 if self.args.long else 25,seed=self.args.seed,
                 pace=self.seconds_per_token,elapsed=ms,outcome=self.api["outcome"],kept=len(self.kept),
                 complete=self.raw.strip()==answer and row["finish"]=="stop",**row)
            if self.args.review:
                print(tag,variant,repr(self.raw),file=sys.stderr,flush=True)
            if self.api["outcome"]=="unknown":
                assert self.kept==self.past
            return self.model[1:-1]
        histories={}
        for variant in self.args.variants:
            for tag in CASES:
                if self.args.paced_only and tag not in ("cause","definition","first","next"):
                    continue
                if tag not in ("next","daily-next"):
                    await login()
                history=await ask(tag,variant)
                if not self.args.paced_only:
                    assert history==histories.setdefault(tag,history)
                    if tag in ("next","daily-next"):
                        assert len(history)==2
        await ctx.close()


async def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("output",type=Path)
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--review",action="store_true")
    parser.add_argument("--long",action="store_true")
    parser.add_argument("--paced-only",action="store_true")
    parser.add_argument("--seconds-per-token",type=float,default=0)
    parser.add_argument("--variants",nargs="+",choices=["base","cap","brief","one"],default=["base","cap","brief"])
    args=parser.parse_args()
    if not args.paced_only and args.variants[0]!="base":
        parser.error("paired runs need the baseline first")
    args.output.mkdir(parents=True)
    args.native=args.before=False
    with tempfile.TemporaryDirectory(dir=args.output) as tmp:
        async with AsyncExitStack() as stack:
            await test(stack,Path(tmp).resolve(),args,Answers(args))


if __name__=="__main__":
    asyncio.run(main())
