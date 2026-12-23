"""Compare the installed software gateway with its baseline on synthetic text only.

Run with the same --novel value in both passes. A diagnostic template request
after inference renders tokens without asking for a second completion.
"""
import argparse
import asyncio
from contextlib import AsyncExitStack
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import tomllib

import aiohttp
from aiohttp import web


def cases(novel):
    follow = "上一条消息中卡片的编号是什么？只输出数字。"
    return {
        "original":[("这张卡片的编号是1639，请重复编号，只输出数字。","1639"),(follow,"1639")],
        "off-by-one":[("这张卡片的编号是3831，请重复编号，只输出数字。","3831")],
        "novel":[(f"请原样复述编号 {novel}。",novel)],
        "leading":[("记住卡片编号是 00042。","00042"),("刚才的编号是多少？","00042")],
        "repeated":[("编号是 12121212，请原样复述。","12121212")],
        "same-digit":[("请复述编号 888888。","888888")],
        "correction":[("请记住编号 0124。","0124"),("更正为 0099。","0099"),("编号是什么？","0099")],
        "unclear":[("编号是 0001 或 0002，请重复编号。","?"),("编号是多少？","?")],
        "absent":[("刚才的编号是多少？","?")],
        "repeat-words":[("请原样复述「好好学习，天天向上。好好学习，天天向上。」","好好学习，天天向上。好好学习，天天向上。")],
        "chat":[("春天有哪些花？",None),("选一种，写一句简短的问候。",None)],
        "ordinary-numbers":[("请解释为什么有人喜欢重复数字 1212。",None)],
    }


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        return sock.getsockname()[1]


async def run(args,root,stack):
    kit=args.gateway
    sys.path[:0]=[str(kit/"scripts"),str(kit/"server")]
    from local_llm import command
    from bian_init import create
    from bian_runtime import check
    key=secrets.token_hex(24)
    path=root/"inference"
    path.write_text(key)
    llm,observed,gateway=port(),port(),port()
    model=f"http://127.0.0.1:{llm}"
    headers={"Authorization":"Bearer "+key}
    child=await asyncio.create_subprocess_exec(*command(args.binary,args.model,small=True,
        port=llm,key_file=path),"--temp","0","--parallel","1","--threads","3",cwd=root,
        env={"HOME":str(root),"PATH":os.environ["PATH"]},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    async def stop():
        if child.returncode is None:
            child.terminate()
            await child.wait()
    stack.push_async_callback(stop)
    http=await stack.enter_async_context(aiohttp.ClientSession(trust_env=False))
    async with asyncio.timeout(25):
        while True:
            try:
                async with http.get(model+"/health") as response:
                    if response.status==200:
                        break
            except aiohttp.ClientError:
                pass
            await asyncio.sleep(.1)
    hits=[]
    async def observe(request):
        assert request.headers["Authorization"]==headers["Authorization"]
        payload=await request.json()
        item=dict(payload=payload)
        hits.append(item)
        async with http.post(model+"/v1/chat/completions",json=payload,headers=headers) as r:
            raw=await r.read()
            result=json.loads(raw)
            choice=result["choices"][0]
            item.update(raw=choice["message"]["content"],finish=choice["finish_reason"],
                        tokens=result["usage"]["completion_tokens"])
            return web.Response(body=raw,status=r.status,content_type="application/json")
    async def start(application,number):
        runner=web.AppRunner(application,access_log=None)
        await runner.setup()
        stack.push_async_callback(runner.cleanup)
        await web.TCPSite(runner,"127.0.0.1",number).start()
    proxy=web.Application()
    proxy.router.add_post("/v1/chat/completions",observe)
    await start(proxy,observed)
    origin="https://localhost"
    cfg=tomllib.loads(create(root/"owner","software",origin,model_port=observed).read_text())
    os.environ["BIAN_LOCAL_LLM_KEY"]=key
    cfg["llm"]["key_env"]="BIAN_LOCAL_LLM_KEY"
    engine=check(cfg)
    await start(engine.application("voice"),gateway)
    login=dict(Host="localhost",Origin=origin,
               Authorization="Bearer "+(root/"owner/owner-once.txt").read_text().strip())
    async def send(**data):
        async with http.post(f"http://127.0.0.1:{gateway}/companion/api",json=data,headers=login) as response:
            assert response.status==200
            return await response.json()
    state=await send(op="state")
    assert state["software"] and not state["device"] and not state["windows"]
    for case,turns in cases(args.novel).items():
        thread=secrets.token_hex(16)
        history=[]
        for index,(question,expected) in enumerate(turns):
            initial=len(hits)
            start_time=time.perf_counter()
            answer=await send(op="chat",view=state["view"],thread=thread,
                              text=question,id=secrets.token_hex(16))
            elapsed=round((time.perf_counter()-start_time)*1000,2)
            count=len(hits)-initial
            assert count in (0,1)
            item=hits[-1] if count else {}
            data=dict(case=case,turn=index+1,question=question,raw=item.get("raw"),
                      final=answer["message"],via=answer["via"],requests=count,ms=elapsed,
                      finish=item.get("finish"),tokens=item.get("tokens"))
            if count:
                payload=item["payload"]
                assert payload["messages"][1:]==history[-4:]+[dict(role="user",content=question)]
                assert payload["max_tokens"]==128 and not payload["stream"]
                if case=="original":
                    async with http.post(model+"/apply-template",headers=headers,
                            json={"messages":payload["messages"]}) as rendered:
                        prompt=(await rendered.json())["prompt"]
                    assert prompt.count(question)==1
                    data["template"]=prompt
            report=(await send(op="state"))["usage"]
            assert report["known"]==report["unpriced"]==0 and report["calls"]==len(hits)
            data["provider_cost"]=report["known"]
            print(json.dumps(data,ensure_ascii=False),flush=True)
            if args.baseline or expected is None:
                assert count==1 and data["raw"].strip()[:180]==data["final"]
            else:
                assert count==0
                assert ("请" in data["final"] and not re.search("[0-9]",data["final"])
                        if expected=="?" else data["final"]==expected)
            history.extend([dict(role="user",content=question),dict(role="assistant",content=answer["message"])])
    print(json.dumps(dict(total_requests=len(hits),local=True,mode="baseline" if args.baseline else "candidate")))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("gateway","binary","model"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--baseline",action="store_true")
    parser.add_argument("--novel",required=True)
    args=parser.parse_args()
    if not re.fullmatch("[0-9]{1,12}",args.novel):
        parser.error("supply a new synthetic case, never a real identifier")
    async def main():
        with tempfile.TemporaryDirectory() as directory:
            async with AsyncExitStack() as stack:
                await run(args,Path(directory),stack)
    asyncio.run(main())
