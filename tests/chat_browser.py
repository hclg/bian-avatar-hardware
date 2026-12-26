"""Run from the checkout root. Browser and model use loopback and synthetic accounts only."""
import argparse
import asyncio
import json
import os
import secrets
import ssl
import subprocess
import sys
import tempfile
import time
import tomllib
from contextlib import AsyncExitStack
from pathlib import Path
import aiohttp
from aiohttp import web
from playwright.async_api import async_playwright, expect
sys.path[:0]=["tests","scripts","server"]
from software_offline import port, until
from local_llm import command
from bian_init import create
from bian_runtime import check
from bian_owner import provision
from bian_hub import Hub

async def test(stack,root,args,probe=None):
    out=args.output
    key=secrets.token_urlsafe(32)
    secret=root/"secret"
    secret.write_text(key)
    llm,proxy,webport,backend=port(),port(),port(),port()
    env=dict(PATH=os.environ["PATH"], HOME=str(root),TMPDIR=str(root))
    sample=["--seed",str(args.seed)] if getattr(args,"seed",None) is not None else ["--temp","0"]
    pc4=getattr(args,"pc_4b",False)
    companion=getattr(args,"companion",False) or pc4
    if hasattr(probe,"launch"):
        argv=probe.launch(secret,llm)
    else:
        options=dict(companion=True,pc4=pc4) if companion else {}
        argv=command(Path(os.environ["LLAMA"]),Path(os.environ["QWEN"]),
                     small=not (getattr(args,"medium",False) or pc4),key_file=secret,port=llm,
                     context=2048,**options)
        if not companion:
            argv+=["--parallel","1","--threads","2"]
    proc=await asyncio.create_subprocess_exec(*argv,*sample,
        cwd=root,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    async def close():
        if proc.returncode is None:
            proc.terminate()
            await proc.wait()
    stack.push_async_callback(close)
    http=await stack.enter_async_context(aiohttp.ClientSession(trust_env=False))
    url=f"http://127.0.0.1:{llm}"
    async def health():
        assert proc.returncode is None
        async with http.get(url+"/health") as r:
            return r.status==200
    await until(health)
    if hasattr(probe,"ready"):
        await probe.ready(stack,proc,http,url,key)
    def output(**fields):
        print(json.dumps(fields,ensure_ascii=False),flush=True)
    calls=[]
    blocked=[]
    marker=secrets.token_hex(6)
    forbidden=[marker,"本页工具","仅本页保留","更改仅在本页","请说第几条","未重复写入","这句暂时不发"]
    def audit(payload):
        if not args.before and any(word in str(payload) for word in forbidden):
            blocked.append(True)
            raise web.HTTPForbidden()
    delay=0
    async def observe(request):
        payload=await request.json()
        audit(payload)
        assert payload["stream"] is False
        if hasattr(probe,"experiment"):
            probe.experiment(payload)
        tick=time.monotonic()
        row=dict(context=len(payload["messages"]),stream=payload["stream"])
        calls.append(row)
        wait=delay
        if wait==-1:
            return web.Response(status=503)
        async with http.post(url+"/v1/chat/completions",json=payload,headers={"Authorization":"Bearer "+key}) as r:
            raw=await r.read()
            result=json.loads(raw)
            if probe:
                probe.inference(payload["messages"],result["choices"][0]["message"]["content"])
                row.update(finish=result["choices"][0]["finish_reason"],budget=payload["max_tokens"])
            row.update(ms=round(1000*(time.monotonic()-tick)),**result["usage"])
            if hasattr(probe,"measure"):
                await probe.measure(payload,result,row)
        if probe:
            wait=getattr(probe,"seconds_per_token",0)*row["completion_tokens"]
        await asyncio.sleep(max(0,wait-(time.monotonic()-tick)))
        return web.Response(body=raw,content_type="application/json")
    async def start(app,number,cert=None):
        runner=web.AppRunner(app,access_log=None,shutdown_timeout=.3)
        await runner.setup()
        stack.push_async_callback(runner.cleanup)
        await web.TCPSite(runner,"127.0.0.1",number,ssl_context=cert).start()
    mock=web.Application()
    mock.router.add_post("/v1/chat/completions",observe)
    await start(mock,proxy)
    origin=f"https://localhost:{webport}"
    cfg=tomllib.loads(create(root/"web","software",origin,model_port=proxy).read_text())
    cfg["timeout"]=25
    if companion:
        cfg["llm"]["text_profile"]="companion"
    if hasattr(probe,"configure"):
        probe.configure(cfg)
    if args.long:
        cfg["text_timeout"]=34
    engine=check(cfg)
    await start(engine.application("voice"),backend)
    code=(root/"web/owner-once.txt").read_text().strip()
    api=[]
    hold=False
    arrived,released=asyncio.Event(),asyncio.Event()
    async def forward(req):
        body=await req.read()
        if body:
            audit(json.loads(body))
            if probe and json.loads(body)["op"]=="chat":
                probe.before(engine.software,json.loads(body))
        headers={"Host":req.host}
        for h in ["Authorization","Origin","Content-Type"]:
            if h in req.headers:
                headers[h]=req.headers[h]
        async with asyncio.timeout(40):
            async with http.request(req.method,f"http://127.0.0.1:{backend}"+req.path,headers=headers,data=body) as resp:
                data=await resp.read()
                if body and json.loads(body)["op"]=="chat":
                    v=json.loads(data) if resp.status==200 else {}
                    if probe:
                        probe.after(engine.software,v)
                    api.append(dict(http=resp.status,via=v.get("via"),outcome=v.get("outcome")))
                    if hold:
                        arrived.set()
                        await released.wait()
                return web.Response(body=data,status=resp.status,headers={k:v for k,v in resp.headers.items()
                    if k.lower() in ("content-type","cache-control","content-security-policy")})
    app=web.Application()
    app.router.add_route("*","/companion/{path:.*}",forward)
    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=localhost",
        "-keyout","key.pem","-out","cert.pem"],cwd=root,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(root/"cert.pem",root/"key.pem")
    await start(app,webport,tls)
    if args.native:
        # Product .NET client against a separate Hub with no bridge, actions
        # or robot configuration. Do not pass the caller's credentials.
        pc_port=port()
        token=secrets.token_urlsafe(32)
        os.environ["BIAN_DESKTOP_TOKEN"]=token
        pc=tomllib.loads(create(root/"pc","pc",tasks=True,model_port=proxy).read_text())
        if getattr(args,"companion",False):
            pc["llm"]["text_profile"]="companion"
        def deny(*_):
            raise AssertionError("unexpected external action")
        hub=Hub(pc,launch=deny,probe=deny)
        await start(hub.application(),pc_port)
        delay=11
        tick=time.monotonic()
        client=await asyncio.create_subprocess_exec("dotnet",args.native.resolve(),str(pc_port),"brain",
            "用一句话描写一场春雨，必须包含春雨两个字。","你好",cwd=root,
            env=dict(env,BIAN_DESKTOP_TOKEN=token,BIAN_HUB_PORT=str(pc_port),
                DOTNET_CLI_TELEMETRY_OPTOUT="1",DOTNET_NOLOGO="1"),stdout=subprocess.PIPE)
        lines=(await asyncio.wait_for(client.communicate(),40))[0].decode().strip().splitlines()
        assert client.returncode==0 and len(lines)==2 and lines[1]=="我在。" and len(calls)==1
        output(pc="local",calls=calls,ms=round(1000*(time.monotonic()-tick)),answered="春雨" in lines[0])
        if not args.before:
            assert "春雨" in lines[0]
        delay=0
        async def local(question):
            async with http.post(f"http://127.0.0.1:{pc_port}/api/v4/local",
                    json=dict(message=question,event_id=secrets.token_hex(16)),
                    headers={"Authorization":"Bearer "+token}) as resp:
                assert resp.status==200
                return (await resp.json())["reply"]
        assert "开启" in await local("7分钟后提醒我休息")
        assert "已更新" in await local("开启本机提醒")
        assert "待确认" in await local("7分钟后提醒我休息")
        assert hub.agent.recent()["state"]=="pending"
        approval=(await local("查看任务")).split("确认任务")[1][:6]
        assert "已安排" in await local("确认任务"+approval)
        assert hub.agent.recent()["state"]=="scheduled"
        assert "取消" in await local("取消任务")
        assert hub.agent.recent()["state"]=="cancelled"
        assert len(calls)==1
        output(pc="local_agent",state="cancelled",model=0)
        if pc4:
            assert not blocked
            return
    driver=await stack.enter_async_context(async_playwright())
    browser=await driver.chromium.launch(executable_path=os.environ["CHROME"],headless=True,args=[
        "--no-proxy-server","--disable-background-networking","--disable-component-update",
        "--host-resolver-rules=MAP localhost 127.0.0.1, MAP * ~NOTFOUND"])
    stack.push_async_callback(browser.close)
    base=origin+"/companion/"
    if probe:
        await probe.run(browser,base,code,cfg,root,calls)
        assert not blocked
        return
    errors=[]
    for name,w,h in [("desktop",1360,900),("mobile",390,844)]:
        ctx=await browser.new_context(viewport=dict(width=w,height=h),ignore_https_errors=True,
            is_mobile=name=="mobile",has_touch=name=="mobile")
        await ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
        p=await ctx.new_page()
        p.on("pageerror",lambda e:errors.append(type(e).__name__))
        p.set_default_timeout(4000)
        loc=p.locator
        await p.goto(base)
        await expect(loc("#login")).to_be_visible()
        await p.click("#login summary")
        async def capture(stage):
            assert await p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            if args.screens:
                await p.screenshot(path=out/(name+"-"+stage+".png"))
        await capture("login")
        async def login(value):
            await p.fill("#token",value)
            await p.press("#token","Enter")
        await login(secrets.token_urlsafe(32))
        await expect(loc("#loginNote")).to_contain_text("无效")
        await login(code)
        await expect(loc("#robot")).to_have_text("未授权")
        await expect(loc("#stop")).to_be_disabled()
        await capture("home")
        async def ask(tag,text,slow=0,click=False):
            nonlocal delay
            delay=slow
            before=len(calls)
            chat=len(api)
            tick=time.monotonic()
            await p.fill("#text",text)
            if click:
                await p.click("#ask")
            else:
                await p.press("#text","Enter")
            if slow>0:
                await p.wait_for_timeout(650)
                await p.fill("#text","这句暂时不发")
                await p.press("#text","Enter")
                if not args.before:
                    await expect(loc("#progress")).to_contain_text("未排队")
                await capture("wait")
                output(name=name,wait=slow,disabled=await loc("#ask").is_disabled(),draft=bool(await p.input_value("#text")))
            await expect(loc("#ask")).to_be_enabled(timeout=41500)
            reply=await loc("#messages>div:last-child span").inner_text()
            output(name=name,tag=tag,ms=round(1000*(time.monotonic()-tick)),api=api[chat:],calls=calls[before:],
                notes=await loc("#notes li").count(),todos=await loc("#queue li").count())
            if slow>0:
                assert len(calls)==before+1 and len(api)==chat+1
                assert await p.input_value("#text")=="这句暂时不发"
            if not args.before and tag in ("note","edit","query","task","cancel"):
                assert len(calls)==before and len(api)==chat
            return reply
        assert "北京时间" in await ask("clock","现在几点了",click=True)
        assert api[-1]["via"]=="gateway"
        slow=await ask("slow","写一句带月光的晚安祝福",10.9 if name=="desktop" else 13.3)
        assert "月光" in slow and api[-1]["via"]=="gateway_model"
        if companion:
            await expect(loc("#messages>div:last-child small")).to_contain_text("看不到屏幕，不能执行任务")
        await capture("answer")
        if name=="desktop":
            await ask("follow","改得简短一点，保留月光两个字。",click=True)
            answer=await ask("question","打开窗户为什么有助于通风？")
            output(knowledge=any(word in answer for word in ("空气","气流","气体")))
            steps=[]
            for tag,question,selector,needle in [
                    ("note","帮我记一条便签，陶艺课在西楼","#notes","西楼"),
                    ("edit","说错了，改成陶艺课在东楼","#notes","东楼"),
                    ("query","我都有哪些便签？","#notes","东楼"),
                    ("task","添加待办：带雨伞","#queue","带雨伞"),
                    ("cancel","取消刚才的待办","#queue","带雨伞")]:
                answer=await ask(tag,question)
                present=needle in await loc(selector).text_content()
                local="本页工具" in await loc("#messages>div:last-child small").inner_text()
                steps.append(local and needle in answer and present==(tag!="cancel"))
            output(book=steps)
            if not args.before:
                assert all(steps)
            await ask("denied","帮我打开电脑上的计算器")
            assert api[-1]["outcome"]=="denied"
            await ask("offline","等电脑上线后给同事发消息")
            if not args.before:
                assert api[-1]["outcome"]=="denied"
            await ask("fault","请给我一句鼓励的话",-1)
            assert api[-1]["outcome"]=="unknown"
            await ask("retry","请给我一句鼓励的话")
            assert api[-1]["outcome"]=="replied"
            await p.reload()
            await login(code)
            await expect(loc("#panel")).to_be_visible()
            samples=[
                ("周末野餐定在樟树湾，请只说地点。","樟树湾"),
                ("我改主意了，换到松林坡。请只说新地点。","松林坡"),
                ("最后我们去哪里野餐？只说地名。","松林坡"),
                ("一本书原价五十元，打八折后多少元？只输出阿拉伯数字。","40"),
                ("把“我喜欢下雨天”翻成英语。","rain"),
                ("为秋天的公园写一句含有银杏的短诗。","银杏"),
            ]
            passed=[]
            for i,(question,needle) in enumerate(samples):
                n=len(calls)
                answer=await ask("free"+str(i+1),question)
                if args.review:
                    print("free"+str(i+1),repr(answer),file=sys.stderr)
                assert len(calls)==n+1 and api[-1]["via"]=="gateway_model"
                assert calls[-1]["context"]==min(2+2*i,6)
                passed.append(answer.strip("。 .")==needle if i<4 else needle in answer.lower())
            output(free=passed)
        await p.reload()
        await expect(loc("#login")).to_be_visible()
        await login(code)
        await expect(loc("#robot")).to_have_text("未授权")
        assert await loc("#messages .mine").count()==0
        long=await ask("delay","请用两句中文解释彩虹是怎么形成的",20 if name=="desktop" else 29,click=True)
        if name=="desktop" or args.long:
            assert "彩虹" in long and api[-1]["outcome"]=="replied"
        elif not args.before:
            assert "超时" in long and api[-1]["outcome"]=="unknown"
            await p.fill("#text","")
            await p.click("#messages .recover")
            assert "彩虹" in await p.input_value("#text")
        if not args.before and not args.long:
            async def book_step(tag,question,expected,notes,todos):
                before=len(api),len(calls)
                reply=await ask(tag,question)
                assert expected in reply,tag
                assert (len(api),len(calls))==before,tag
                assert await loc("#notes li").count()==notes,tag
                assert await loc("#queue li").count()==todos,tag
                assert "本页工具" in await loc("#messages>div:last-child small").inner_text()
                return reply

            async def ordinary(tag):
                n=len(calls)
                await ask("clean-"+tag,"给我一句简短的祝福。")
                assert len(calls)==n+1 and api[-1]["outcome"]=="replied"
                assert not blocked

            async def tab(page):
                await p.click(f'nav [data-page="{page}"]')

            await p.reload()
            await login(code)
            await expect(loc("#panel")).to_be_visible()
            first="图书馆"+marker
            second="海洋馆"+marker
            await book_step("create","帮我记一条便签，"+first,"仅本页",1,0)
            assert first in await loc("#notes").text_content()
            await ordinary("create")
            await book_step("correct","把便签改成"+second,"已改为",1,0)
            assert second in await loc("#notes").text_content() and first not in await loc("#notes").text_content()
            await book_step("follow-note","我刚才记了什么？",second,1,0)
            await ordinary("correct")
            await book_step("first","新增待办："+first,"未设置提醒",1,1)
            await book_step("repeat","新增待办："+first,"未重复写入",1,1)
            await book_step("second","把"+second+"加到待办里","已添加",1,2)
            await book_step("ambiguous","取消待办","第几条",1,2)
            await book_step("abort","算了","列表未更改",1,2)
            await ordinary("abort")
            await book_step("ambiguous-edit","把待办改成取票"+marker,"第几条",1,2)
            await book_step("select","第二条","已改为",1,2)
            await book_step("list","我还有哪些待办？","取票"+marker,1,2)
            assert "取票"+marker in await loc("#queue").text_content()
            await book_step("explicit-cancel","取消第二条待办","已移除",1,1)
            assert first in await loc("#queue").text_content() and "取票" not in await loc("#queue").text_content()
            await ordinary("cancel")
            await book_step("timer","十二分钟后提醒我整理画册"+marker,"后台可能延迟",1,2)
            old=await loc("#queue").text_content()
            await book_step("reschedule","把提醒改成二十分钟后","到期",1,2)
            assert old!=await loc("#queue").text_content() and marker in await loc("#queue li").last.text_content()
            await book_step("cancel-timer","取消提醒","已移除",1,1)
            await book_step("negative","不要删除便签","未更改",1,1)
            await tab("memory")
            await p.click("#saveLocal")
            await expect(loc("#storageStatus")).to_contain_text("已加密")
            await tab("home")
            await book_step("durable","添加便签：修灯"+marker,"已加密",2,1)
            await p.evaluate("""() => {
                window.writeNormally=Storage.prototype.setItem;
                Storage.prototype.setItem=()=>{throw new DOMException('quota','QuotaExceededError')};
            }""")
            failed="添加待办：修窗"+marker
            await book_step("storage-failure",failed,"保存失败",2,2)
            assert "修窗"+marker in await loc("#queue").text_content()
            await loc("#messages .recover").last.click()
            assert await p.input_value("#text")==failed
            await p.press("#text","Enter")
            await expect(loc("#voiceNote")).to_contain_text("未重复执行")
            assert await loc("#queue li").count()==2
            await ordinary("failed-save")
            await p.evaluate("() => {Storage.prototype.setItem=window.writeNormally}")
            await tab("memory")
            await p.click("#saveLocal")
            await expect(loc("#storageStatus")).to_contain_text("已加密")
            assert marker not in await p.evaluate("JSON.stringify(localStorage)")
            await p.reload()
            await login(code)
            await expect(loc("#panel")).to_be_visible()
            await tab("memory")
            assert await loc("#notes li").count()==0
            await p.click("#restoreLocal")
            await expect(loc("#storageStatus")).to_contain_text("已恢复")
            assert second in await loc("#notes").text_content()
            await tab("tasks")
            assert "修窗"+marker in await loc("#queue").text_content()
            await tab("home")
            await ordinary("restore")
            # Cancel before the provider responds. A new turn while it is
            # occupied must be recoverable, never silently queued or retried.
            delay=10.9
            n=len(calls)
            requests=len(api)
            await p.fill("#text","为什么电脑打开网页有时很慢？")
            await p.press("#text","Enter")
            async with asyncio.timeout(5):
                while len(calls)==n:
                    await asyncio.sleep(.05)
            await p.click("#endWait")
            tick=time.monotonic()
            busy=await ask("busy-after-cancel","请用一句话解释什么是光纤")
            assert "未排队" in busy and api[-1]["http"]==429
            await loc("#messages .recover").last.click()
            assert await p.input_value("#text")=="请用一句话解释什么是光纤"
            current=await loc("#messages").text_content()
            async with asyncio.timeout(18):
                while len(api)<requests+2:
                    await asyncio.sleep(.05)
            assert current==await loc("#messages").text_content() and len(calls)==n+1
            output(view=name,busy_ms=round(1000*(time.monotonic()-tick)),queued=False,late_calls=calls[n:])
            await ask("manual-after-cancel",await p.input_value("#text"))
            assert len(calls)==n+2 and calls[-1]["context"]==2 and api[-1]["outcome"]=="replied"
            # Hold an already-computed HTTP reply at the browser boundary.
            # On cancel, the old thread cannot appear in the new prompt.
            arrived.clear()
            released.clear()
            hold=True
            delay=0
            n=len(calls)
            await p.fill("#text","用一句话形容绚丽的极光。")
            await p.press("#text","Enter")
            await asyncio.wait_for(arrived.wait(),30)
            await p.fill("#text","这句暂时不发")
            await p.press("#text","Enter")
            await p.click("#endWait")
            await expect(loc("#messages")).to_contain_text("停止等待")
            await expect(loc("#ask")).to_be_enabled()
            assert await p.input_value("#text")=="这句暂时不发"
            hold=False
            await ordinary("cancel-wait")
            last=await loc("#messages").text_content()
            released.set()
            await p.wait_for_timeout(250)
            assert last==await loc("#messages").text_content()
            assert len(calls)==n+2 and calls[-1]["context"]==2
            async def disconnect(route):
                if route.request.post_data_json["op"]=="chat":
                    await route.abort("connectionreset")
                else:
                    await route.continue_()
            await p.route(base+"api",disconnect)
            n=len(calls)
            assert "未自动重发" in await ask("disconnect","解释蒲公英怎样传播种子。")
            assert n==len(calls)
            await p.unroute(base+"api",disconnect)
            await ordinary("reconnect")
            assert calls[-1]["context"]==2
            # Explicit facts are not page tools, model responses, or durable
            # preferences. A fresh session has no access to either value.
            async def recall(value):
                n=len(calls)
                answer=await ask("fact","聚会的地点是"+value+"。" if value else "聚会现在在哪里？")
                assert len(calls)==n and "会话事实" in await loc("#messages>div:last-child small").inner_text()
                assert (answer==value if value else "请指明" in answer)
            await recall("风筝公园")
            await p.reload()
            await login(code)
            await expect(loc("#panel")).to_be_visible()
            await recall(None)
            await recall("竹林公园")
            # Revoke and replace in this same browser. Old encrypted entries
            # must neither restore nor become part of a fresh conversation.
            new=root/(name+".code")
            provision(cfg,output=new,software=True)
            code=new.read_text().strip()
            await tab("device")
            await p.click("#refresh")
            await expect(loc("#loginNote")).to_contain_text("已过期")
            await login(code)
            await expect(loc("#panel")).to_be_visible()
            await tab("memory")
            await expect(loc("#storageStatus")).to_contain_text("尚未保存")
            assert await loc("#restoreLocal").is_disabled()
            assert marker not in await loc("body").text_content()
            await tab("home")
            await recall(None)
            await ordinary("replacement")
            assert calls[-1]["context"]==2
            output(view=name,privacy="pass",leaks=len(blocked),storage="recovered",late="isolated")
        await ctx.close()
    output(errors=errors)
    assert not errors and not blocked

async def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("--screens",action="store_true")
    parser.add_argument("--review",action="store_true",help="show synthetic free-chat replies locally on stderr")
    size=parser.add_mutually_exclusive_group()
    size.add_argument("--medium",action="store_true",help="expect the pinned 1.5B GGUF in QWEN")
    size.add_argument("--pc-4b",action="store_true",help="exercise only the native PC checks with pinned Qwen3 4B")
    parser.add_argument("--companion",action="store_true",help="opt in to the local text profile")
    parser.add_argument("--native",type=Path)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--before",action="store_true")
    mode.add_argument("--long",action="store_true")
    args=parser.parse_args()
    if args.pc_4b and not args.native:
        parser.error("--pc-4b requires --native")
    args.output.mkdir(parents=True)
    with tempfile.TemporaryDirectory(dir=args.output) as tmp:
        async with AsyncExitStack() as stack:
            await test(stack,Path(tmp).resolve(),args)

if __name__=="__main__":
    asyncio.run(main())
