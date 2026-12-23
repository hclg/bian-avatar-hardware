"""Measure live software chat with pinned offline engines and synthetic prompts.

Create a fresh directory for each run. Only stdout JSONL is evidence. The private
directory contains synthetic answers for separate manual blind review. Never
point it at an existing profile, running endpoint, or authentication material.
"""
import argparse
import asyncio
from contextlib import AsyncExitStack
import json
import os
from pathlib import Path
import tempfile
import time

import psutil
from playwright.async_api import expect
from model_cases import CASES, FOLLOW, LOCATION, SEEDS, UNSEEN
from chat_browser import command, test
from fact_browser import Probe, emit


class Compare(Probe):
    def __init__(self,args):
        self.args=args
        self.peak=0
        self.histories={}
        self.reviews=[]
        self.ready_at=time.monotonic()

    def launch(self,secret,port):
        options=dict(small=self.args.size=="05",key_file=secret,port=port,context=2048)
        binary=Path(os.environ["LLAMA"])
        if self.args.mode=="stock":
            return command(binary,self.args.model,**options)+["--parallel","1","--threads","2"]
        return command(binary,self.args.model,companion=True,pc4=self.args.size=="4",**options)

    def configure(self,cfg):
        if self.args.mode=="assist":
            cfg["llm"]["text_profile"]="companion"

    async def ready(self,stack,proc,http,url,key):
        self.proc=psutil.Process(proc.pid)
        async def sample():
            while True:
                self.peak=max(self.peak,self.proc.memory_info().rss)
                await asyncio.sleep(.05)
        job=asyncio.create_task(sample())
        async def stop():
            job.cancel()
            await asyncio.gather(job,return_exceptions=True)
        stack.push_async_callback(stop)
        async def get(path,body=None):
            async with http.request("POST" if body else "GET",url+"/"+path,json=body,
                                    headers={"Authorization":"Bearer "+key},allow_redirects=False) as response:
                assert response.status==200
                return await response.json()
        self.get=get
        props=await get("props")
        settings=props["default_generation_settings"]
        params=settings["params"]
        assert settings["n_ctx"]==2048 and props["total_slots"]==1
        assert not params["ignore_eos"] and props["eos_token"]=="<|im_end|>"
        emit(ready_ms=round(1000*(time.monotonic()-self.ready_at)),ctx=settings["n_ctx"],
             slots=props["total_slots"],stop_count=len(params["stop"]),
             sampling={k:params[k] for k in ("seed","temperature","top_p","top_k","min_p")})

    def before(self,console,data):
        if self.group=="paired" and self.tag in FOLLOW and self.args.reference:
            # Reuse a single *accepted* Qwen pair from this seed's synthetic run.
            row=self.reference[self.tag]
            assert set(row)=={"user","reply"} and row["user"]==CASES[FOLLOW[self.tag]]
            assert isinstance(row["reply"],str) and len(row["reply"])<=180
            console.remember((console.account,data["thread"]),[row.copy()])
        super().before(console,data)
        if self.group=="paired" and self.tag in FOLLOW:
            assert len(self.past)==1 and self.past[0]["user"]==CASES[FOLLOW[self.tag]]
            self.histories[self.tag]=self.past[0].copy()

    def experiment(self,payload):
        assert payload["max_tokens"]==128 and not payload["stream"]
        assert "tools" not in payload
        if self.args.mode=="ablation":
            payload["messages"][0]["content"]="中文简短回答。"

    async def measure(self,payload,result,row):
        self.payload=payload
        choice=result["choices"][0]
        row.update(reasoning=bool(choice["message"].get("reasoning_content")),
                   role=choice["message"]["role"])

    async def inspect(self,row):
        # These read-only tokenizer calls occur after the timed UI interaction.
        assert self.model[-1]==dict(role="user",content=self.sent)
        assert [m["role"] for m in self.model]==["system"]+["user","assistant"]*len(self.past)+["user"]
        assert [r[k] for r in self.past for k in ("user","reply")]==[m["content"] for m in self.model[1:-1]]
        actual=(await self.get("apply-template",self.payload))["prompt"]
        desired="".join("<|im_start|>"+r["role"]+"\n"+r["content"]+"<|im_end|>\n" for r in self.model)
        desired+="<|im_start|>assistant\n"
        if self.args.size=="4":
            desired+="<think>\n\n</think>\n\n"
        assert actual==desired
        tokens=await self.get("tokenize",dict(content=actual,add_special=True,parse_special=True))
        assert len(tokens["tokens"])==row["prompt_tokens"]
        assert row["prompt_tokens"]+row["budget"]<=2048
        assert row["role"]=="assistant" and not row["reasoning"]

    async def run(self,browser,base,code,cfg,root,calls):
        args=self.args
        if args.reference:
            self.reference=json.loads((args.reference/"past.json").read_text())
        mobile=args.seed==SEEDS[-1]
        ctx=await browser.new_context(ignore_https_errors=True,is_mobile=mobile,has_touch=mobile,
                                      viewport=dict(width=390,height=844) if mobile else dict(width=1360,height=900))
        await ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
        page=await ctx.new_page()
        errors=[]
        page.on("pageerror",lambda e:errors.append(type(e).__name__))
        await page.goto(base)
        async def reset():
            await page.reload()
            await page.fill("#token",code)
            await page.press("#token","Enter")
            await expect(page.locator("#panel")).to_be_visible()
            await expect(page.locator("#robot")).to_have_text("未授权")
        async def ask(group,tag,text,score=True):
            self.sent=self.api=self.model=self.raw=None
            self.group,self.tag=group,tag
            start=len(calls)
            tick=time.monotonic()
            await page.fill("#text",text)
            if start%2:
                await page.click("#ask")
            else:
                await page.press("#text","Enter")
            await expect(page.locator("#ask")).to_be_enabled(timeout=41500)
            answer=await page.locator("#messages>div:last-child span").inner_text()
            elapsed=round(1000*(time.monotonic()-tick))
            assert self.sent==text and self.api and self.api["message"]==answer,(group,tag)
            row=calls[-1] if len(calls)>start else {}
            if row:
                assert len(calls)==start+1 and self.api["via"]=="gateway_model"
                if "finish" not in row:
                    async with asyncio.timeout(45):
                        while "finish" not in row:
                            await asyncio.sleep(.1)
                await self.inspect(row)
            complete=bool(row and self.raw.strip()==answer and row["finish"]=="stop"
                          and self.api["outcome"]=="replied")
            ident=group+"."+tag
            emit(item=ident,scored=score,via=self.api.get("source",self.api["via"]),
                 outcome=self.api["outcome"],complete=complete,elapsed=elapsed,
                 history=len(self.past),kept=len(self.kept),**row)
            if score:
                history=[(r["user"],r["reply"]) for r in self.past]
                self.reviews.append(dict(item=ident,history=history,question=text,answer=answer))
        for tag,text in CASES.items():
            if tag not in FOLLOW:
                await reset()
            await ask("paired",tag,text)
        if args.mode!="ablation":
            for tag,previous in FOLLOW.items():
                await reset()
                await ask("natural",previous,CASES[previous],False)
                await ask("natural",tag,CASES[tag])
            await reset()
            for i,text in enumerate(LOCATION):
                await ask("location",str(i),text,i==2)
            for tag,(_,turns,targets,_) in UNSEEN.items():
                await reset()
                for i,text in enumerate(turns):
                    await ask("new",tag+str(i),text,i in targets)
        await ctx.close()
        assert not errors
        for name,data in (("past",self.histories),("review",self.reviews)):
            (args.output/(name+".json")).write_text(json.dumps(data,ensure_ascii=False))
        emit(peak_rss=self.peak,calls=len(calls),errors=len(errors))


async def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("output",type=Path)
    parser.add_argument("--model",type=Path,required=True)
    parser.add_argument("--seed",choices=SEEDS,type=int,required=True)
    parser.add_argument("--size",choices=["05","15","4"],required=True)
    parser.add_argument("--mode",choices=["stock","explicit","ablation","assist"],default="stock")
    parser.add_argument("--reference",type=Path)
    args=parser.parse_args()
    if args.size=="4" and args.mode=="stock":
        parser.error("4B requires --mode explicit or assist")
    if (args.size!="05" or args.mode!="stock") and not args.reference:
        parser.error("supply the 0.5B baseline directory for this seed")
    args.native=args.long=args.before=False
    args.output.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(dir=args.output) as tmp:
        async with AsyncExitStack() as stack:
            await test(stack,Path(tmp).resolve(),args,Compare(args))


if __name__=="__main__":
    asyncio.run(main())
