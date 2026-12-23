"""Cold software acceptance with real, separately started, CPU-only local models.

Use the repository runner and two fresh *installed* host kits. No device fixtures,
registration, libopus, cloud endpoint, user environment or externally bound port.
"""
import argparse
import asyncio
from contextlib import AsyncExitStack
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile

import aiohttp
from aiohttp import web
from playwright.async_api import async_playwright, expect


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        return sock.getsockname()[1]


async def until(probe):
    async with asyncio.timeout(35):
        while True:
            try:
                result = await probe()
                if result:
                    return result
            except (OSError,aiohttp.ClientError):
                pass
            await asyncio.sleep(.12)


async def check(args,root,stack):
    gateway, hub = args.gateway, args.hub
    sys.path.insert(0,str(gateway/"scripts"))
    from local_llm import command
    env = {k:os.environ[k] for k in ("PATH","DOTNET_ROOT","SYSTEMROOT","WINDIR") if k in os.environ}
    env.update(HOME=str(root),USERPROFILE=str(root),TMPDIR=str(root),PYTHONDONTWRITEBYTECODE="1",
               DOTNET_CLI_HOME=str(root), DOTNET_CLI_TELEMETRY_OPTOUT="1")
    http = await stack.enter_async_context(aiohttp.ClientSession(trust_env=False))
    async def start(*argv,**extra):
        proc=await asyncio.create_subprocess_exec(*argv,cwd=root,env=dict(env,**extra),
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        async def close():
            if proc.returncode is None:
                proc.terminate()
                await proc.wait()
        stack.push_async_callback(close)
        return proc

    def python(kit):
        return kit/".venv"/("Scripts/python.exe" if os.name=="nt" else "bin/python")

    def run(*argv):
        subprocess.run(argv,env=env,cwd=root,check=True,timeout=20,stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)

    async def healthy(url):
        async with http.get(url) as response:
            return response.status==200

    calls=[]
    # Reserve a port without listening. Both products must explain the
    # missing inference service and recover on the user's next question.
    def reserve():
        sock=stack.enter_context(socket.socket())
        sock.bind(("127.0.0.1",0))
        return sock,sock.getsockname()[1],secrets.token_hex(24)

    async def model(role,sock,observed,key):
        number=port()
        private=root/(role+".secret")
        private.write_text(key)
        argv=command(args.binary,args.model,small=True,key_file=private,port=number)
        await start(*argv,"--temp","0","--parallel","1","--threads","3")
        await until(lambda: healthy(f"http://127.0.0.1:{number}/health"))
        # Loopback observation of actual llama-server attempts, never synthesize a response.
        async def observe(request):
            payload=await request.json()
            assert request.headers["Authorization"]=="Bearer "+key
            entry=dict(role=role,messages=payload["messages"])
            calls.append(entry)
            async with http.post(f"http://127.0.0.1:{number}/v1/chat/completions",json=payload,
                    headers={"Authorization":request.headers["Authorization"]}) as response:
                raw=await response.read()
                entry["answer"]=json.loads(raw)["choices"][0]["message"]["content"]
                return web.Response(body=raw,status=response.status,content_type="application/json")
        app=web.Application()
        app.router.add_post("/v1/chat/completions",observe)
        runner=web.AppRunner(app,access_log=None)
        await runner.setup()
        stack.push_async_callback(runner.cleanup)
        sock.close()
        await web.TCPSite(runner,"127.0.0.1",observed).start()

    def prompts(tag):
        # Free chat must still hit the actual model, outside transcription rules.
        return f"我的花园取名为「{tag}」。请告诉我花园的名字。","刚才花园叫什么名字？只输出名字。"

    # The PC is first. No gateway process, bridge, rover URL or robot env.
    idle_pc,pc_model,pc_key=reserve()
    pc_port=port()
    pc_url=f"http://127.0.0.1:{pc_port}"
    run(python(hub),hub/"scripts/bian_init.py","pc","pc","--tasks","--model-port",str(pc_model))
    pc=root/"pc/hub.toml"
    def configure(path,line):
        path.write_text(line+"\n"+path.read_text()+'key_env = "BIAN_LOCAL_LLM_KEY"\n')
    configure(pc,f"hub_port={pc_port}")
    pc_env=dict(BIAN_HUB_PORT=str(pc_port),BIAN_DESKTOP_TOKEN=secrets.token_urlsafe(32),
                BIAN_LOCAL_LLM_KEY=pc_key)
    async def boot(**extra):
        process=await start(python(hub),hub/"server/bian_runtime.py",pc,**pc_env,**extra)
        await until(lambda: healthy(pc_url+"/health"))
        return process
    process=await boot()
    offline=await asyncio.create_subprocess_exec("dotnet",args.native,str(pc_port),"brain",
        "请说一句关于晚霞的问候。","你好",cwd=root,env=dict(env,**pc_env),stdout=subprocess.PIPE)
    lines=(await asyncio.wait_for(offline.communicate(),25))[0].decode().strip().splitlines()
    assert offline.returncode==0 and "模型是否已启动" in lines[0] and "我在" in lines[1] and not calls,lines
    print(json.dumps(dict(native_missing=lines),ensure_ascii=False),flush=True)
    await model("pc",idle_pc,pc_model,pc_key)
    tag=str(1000+secrets.randbelow(9000))
    native=await asyncio.create_subprocess_exec("dotnet",args.native,str(pc_port),"brain",*prompts(tag),
             cwd=root,env=dict(env,**pc_env),stdout=subprocess.PIPE)
    lines=(await asyncio.wait_for(native.communicate(),60))[0].decode().strip().splitlines()
    print(json.dumps(dict(native=lines,expected=tag),ensure_ascii=False),flush=True)
    assert native.returncode==0 and len(lines)==2 and all(tag in line for line in lines)
    before=len(calls)
    native=await asyncio.create_subprocess_exec("dotnet",args.native,str(pc_port),"brain",
        "春天有哪些花？","选一种，写一句简短的问候。",cwd=root,env=dict(env,**pc_env),stdout=subprocess.PIPE)
    lines=(await asyncio.wait_for(native.communicate(),30))[0].decode().strip().splitlines()
    assert native.returncode==0 and len(calls)==before+2
    assert lines==[call["answer"] for call in calls[before:]]
    chosen=lines[0].removeprefix("春天有").split("、")[0]
    assert [m["content"] for m in calls[-1]["messages"][-3:-1]]==["春天有哪些花？",lines[0]]
    print(json.dumps(dict(native_list=lines,requests=len(calls)-before,submitted=calls[-1]["messages"],
                          named=chosen in lines[1]),ensure_ascii=False),flush=True)
    async def local(message):
        async with http.post(pc_url+"/api/v4/local",headers={"Authorization":"Bearer "+pc_env["BIAN_DESKTOP_TOKEN"]},
                json=dict(message=message,event_id=secrets.token_hex(16))) as r:
            assert r.status==200
            return await r.json()
    # Check the product local-only client with an exact repeated number and
    # leading zeroes. Neither question may reach the local inference server.
    before=len(calls)
    native=await asyncio.create_subprocess_exec("dotnet",args.native,str(pc_port),"brain",
        "请原样记住编号 001001。","请复述刚才的编号。",cwd=root,env=dict(env,**pc_env),stdout=subprocess.PIPE)
    lines=(await asyncio.wait_for(native.communicate(),15))[0].decode().strip().splitlines()
    assert native.returncode==0 and lines==["001001","001001"] and len(calls)==before
    print("PASS native local exact 001001 + recall, zero model calls",flush=True)
    assert "已更新本机提醒设置" in (await local("开启本机提醒"))["reply"]
    assert (await local("5分钟后提醒我喝水"))["private"]
    assert "取消" in (await local("取消任务"))["reply"]
    assert "待确认" in (await local("记住我的饮品是茶然后核对"))["reply"]
    detail=await local("查看任务")
    assert detail["private"]
    approval="确认任务"+detail["reply"].split("确认任务")[1][:6]
    await local(approval)
    fact=await local("我的饮品是什么")
    assert fact["private"] and fact["reply"]=="茶"
    process.terminate()
    await process.wait()
    print("PASS PC alone, real C# client, private approval/readback and reminder cancellation",flush=True)

    # Software owner initialization before any Hub connects.
    idle_gateway,cloud_model,cloud_key=reserve()
    public,service=port(),port()
    origin=f"https://localhost:{public}"
    run(python(gateway),gateway/"scripts/bian_init.py","software","web","--personal-continuation","--origin",origin,
        "--model-port",str(cloud_model))
    cfg=root/"web/gateway.toml"
    configure(cfg,f"voice_port={service}\nbridge=true")
    link=secrets.token_urlsafe(32)
    cloud_service=await start(python(gateway),gateway/"server/bian_runtime.py",cfg,BIAN_LINK_TOKEN=link,
                BIAN_LOCAL_LLM_KEY=cloud_key)
    url=f"http://127.0.0.1:{service}"
    await until(lambda: healthy(url+"/ready"))
    for path in ("/xiaozhi/ota/","/xiaozhi/v1/","/api/v4/state","/bian/uplink","/app/"):
        async with http.get(url+path) as r:
            assert r.status==404
    run("openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=localhost",
        "-addext","subjectAltName=DNS:localhost","-keyout","key.pem","-out","cert.pem")
    await start(args.caddy,"run","--adapter","caddyfile","--config",args.proxy,
                BIAN_DOMAIN=f"localhost:{public}",BIAN_VOICE_PORT=str(service),
                BIAN_CERT="cert.pem",BIAN_CERT_KEY="key.pem")
    auth={"Authorization":"Bearer "+(root/"web/owner-once.txt").read_text().strip(),"Origin":origin}
    async def api(body=None,status=200,headers=auth):
        async with http.post(url+"/companion/api",headers=dict(headers,Host=f"localhost:{public}"),
                             json=body or {"op":"state"}) as r:
            assert r.status==status,(r.status,status)
            return await r.json() if status==200 else None
    state=await api()
    assert state["software"] and not state["device"] and state["computer"]=="offline"
    await api(headers=dict(Origin=origin),status=401)
    await api(dict(op="stop",view=state["view"],id=secrets.token_hex(16)),403)
    async def ready():
        async with http.get(origin+"/companion/",ssl=False) as r:
            return r.status==200
    await until(ready)

    driver=await stack.enter_async_context(async_playwright())
    browser=await driver.chromium.launch(headless=True,executable_path=args.chromium,args=[
        "--no-proxy-server","--disable-background-networking","--disable-component-update",
        "--host-resolver-rules=MAP localhost 127.0.0.1, MAP * ~NOTFOUND"])
    stack.push_async_callback(browser.close)
    clients=[]
    args.screens.mkdir(parents=True)
    for name,width,height in (("desktop",1360,900),("mobile",390,844)):
        context=await browser.new_context(viewport=dict(width=width,height=height),
            ignore_https_errors=True,is_mobile=name=="mobile",has_touch=name=="mobile")
        await context.route("**/*",lambda route:route.continue_()
            if route.request.url.startswith(origin+"/companion/") else route.abort())
        page=await context.new_page()
        page.set_default_timeout(15000)
        await page.add_init_script("Object.defineProperty(window,'documentPictureInPicture',{value:null})")
        await page.goto(origin+"/companion/")
        await page.click("#login summary")
        await expect(page.locator("#login details")).to_contain_text("单独启动")
        await page.screenshot(path=args.screens/(name+"-first.png"),full_page=True)
        await page.fill("#token",auth["Authorization"][7:])
        await page.click("#loginForm button")
        await expect(page.locator("#robot")).to_have_text("未授权")
        await expect(page.locator("#stop")).to_be_disabled()
        before=len(calls)
        await page.fill("#text","说一句关于晚霞的问候。")
        await page.click("#ask")
        await expect(page.locator("#messages")).to_contain_text("模型是否已启动",timeout=16000)
        await page.locator(".chips button").first.click()
        await expect(page.locator("#messages")).to_contain_text("不用连接机器人")
        assert len(calls)==before
        await page.screenshot(path=args.screens/(name+"-missing.png"))
        await page.click("#human")
        await expect(page.locator("#human")).to_have_attribute("aria-pressed","true")
        await page.evaluate("async()=>{const image=new Image();image.src='pair.png';await image.decode()}")
        await page.screenshot(path=args.screens/(name+"-human.png"))
        await page.click("#float")
        await expect(page.locator("#windowNote")).to_contain_text("页内")
        previous=await page.locator("#companion").bounding_box()
        await page.click("#larger")
        assert (await page.locator("#companion").bounding_box())["width"]>previous["width"]
        await page.click("#swap")
        await expect(page.locator("#miniature")).to_have_attribute("aria-pressed","true")
        assert await page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert await page.evaluate("""() => {
            for(const selector of ["#ask","#text",'nav [data-page="home"]']){
                const item=document.querySelector(selector),r=item.getBoundingClientRect();
                if(!item.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)))return false;
            }
            return true;
        }""")
        await page.screenshot(path=args.screens/(name+"-fallback.png"))
        await page.click("#fold")
        await expect(page.locator("#companion")).to_be_hidden()
        await page.click('nav [data-page="settings"]')
        await page.click("#logout")
        await expect(page.locator("#login")).to_be_visible()
        await page.fill("#token",auth["Authorization"][7:])
        await page.click("#loginForm button")
        await expect(page.locator("#robot")).to_have_text("未授权")
        clients.append((name,page,str((5000 if clients else 1000)+secrets.randbelow(4000))))
    await model("gateway",idle_gateway,cloud_model,cloud_key)
    print("PASS two cold logins, unavailable model, basic greeting, two forms, inline fallback, logout and re-entry",flush=True)
    assert clients[0][2]!=clients[1][2]
    for turn in (0,1):
        for name,page,tag in clients:
            count=len(calls)
            await page.fill("#text",prompts(tag)[turn])
            await page.click("#ask")
            answer=page.locator("#messages div:not(.mine)").nth(turn+1)
            await expect(answer).to_be_visible()
            text=await answer.inner_text()
            print(json.dumps(dict(name=name,turn=turn,answer=text,expected=tag),ensure_ascii=False),flush=True)
            assert len(calls)==count+1 and calls[-1]["answer"] in text
            assert "云端 · 模型回答" in text and tag in text
            assert all(other not in text for who,_,other in clients if who!=name)
            if turn:
                await page.screenshot(path=args.screens/(name+".png"))
    print("PASS empty-install gateway, two isolated multi-turn browser sessions, no device or Hub",flush=True)
    for name,page,_ in clients:
        before=len(calls)
        for prompt in ("这张卡片的编号是1639，请重复编号，只输出数字。",
                       "上一条消息中卡片的编号是什么？只输出数字。"):
            rows=page.locator("#messages div")
            n=await rows.count()
            await page.fill("#text",prompt)
            await page.click("#ask")
            await expect(rows).to_have_count(n+2)
            await expect(rows.last.locator("span")).to_have_text("1639")
            await expect(rows.last.locator("small")).to_contain_text("本地规则")
        assert len(calls)==before
        await page.screenshot(path=args.screens/(name+"-exact.png"))
    print("PASS original question and exact follow-up in both viewports, no inference",flush=True)
    # The explicit quotation must now bypass inference. See recall_offline.py for raw baseline.
    attempt=len(calls)
    replay=await api(dict(op="chat",id=secrets.token_hex(16),view=state["view"],text="这张卡片的编号是1639，请重复编号，只输出数字。",thread=secrets.token_hex(16)))
    assert len(calls)==attempt and replay["message"]=="1639" and replay["via"]=="gateway"
    print(json.dumps(dict(sample=1639,requests=len(calls)-attempt,raw_model=None,
                          delivered=replay["message"]),ensure_ascii=False),flush=True)
    pc.write_text(f'bridge_url="wss://localhost:{public}/bian/hub"\nsoftware_chat=true\nautomatic_chat=true\n'+pc.read_text())
    async def connected(expected):
        s=await api()
        return s if bool(s["windows"])==expected else None
    async def restart():
        child=await boot(BIAN_LINK_TOKEN=link,SSL_CERT_FILE=str(root/"cert.pem"))
        return child,await until(lambda:connected(True))
    process,online=await restart()
    def event(s,text):
        return dict(op="chat",id=secrets.token_hex(16),view=s["view"],text=text)
    async def pause(flag):
        async with http.post(pc_url+"/api/v4/update",headers={"Authorization":"Bearer "+pc_env["BIAN_DESKTOP_TOKEN"]},
                             json=dict(op="software_paused",value=flag)) as result:
            assert (await result.json())["ok"]
    await pause(True)
    assert (await api())["computer"]=="restricted"
    await pause(False)
    stale=dict(event(online,"晴天是什么颜色？"),windows=online["windows"])
    assert (await api(stale))["outcome"]=="denied"
    online=await api()
    request=event(online,"一加一等于几？")
    request["windows"]=online["windows"]
    answer=await api(request)
    assert (answer["via"],answer["outcome"])==("windows_model","replied")
    print(json.dumps({"pc_answer":answer["message"]},ensure_ascii=False),flush=True)
    await api(request,409)
    process.kill()
    await process.wait()
    offline=await until(lambda:connected(False))
    answer=await api(event(offline,"春天有哪些花？"))
    assert (answer["via"],answer["outcome"])==("gateway_model","replied")
    print(json.dumps({"gateway_answer":answer["message"]},ensure_ascii=False),flush=True)
    process,recovered=await restart()
    assert recovered["windows"]!=online["windows"]
    await api(request,409)
    stale=dict(request,id=secrets.token_hex(16))
    assert (await api(stale))["outcome"]=="denied"
    fresh=dict(stale,id=secrets.token_hex(16),windows=recovered["windows"])
    reply=await api(fresh)
    assert (reply["via"],reply["outcome"])==("windows_model","replied")
    print("PASS explicit PC model, loss, new gateway question, reconnect, stale ticket, duplicate",flush=True)
    async def sync(page,status):
        await page.evaluate("refresh()")
        await expect(page.locator("#routeState")).to_contain_text(status)
        await expect(page.locator("#ask")).to_be_enabled()

    async def select(page):
        await page.evaluate("refresh()")
        await page.click("#automatic")
        await expect(page.locator("#pcMark")).to_have_text((await api())["auto_id"])
        await page.click("#agree")
        await expect(page.locator("#routeState")).to_contain_text("已核对")
        await expect(page.locator("#permission")).to_be_hidden()

    async def turn_on(page,name,tag,prompt,expected,step):
        count=len(calls)
        rows=page.locator("#messages div:not(.mine)")
        before=await rows.count()
        await page.fill("#text",prompt)
        await page.click("#ask")
        await expect(rows).to_have_count(before+1)
        text=await rows.last.inner_text()
        print(json.dumps(dict(viewport=name,step=step,reply=text,expected=tag,requests=len(calls)-count),
                         ensure_ascii=False),flush=True)
        assert len(calls)==count+1 and calls[-1]["role"]==expected
        assert tag in text and ("电脑" if expected=="pc" else "云端")+" · 模型回答" in text
        assert all(x not in str(calls[-1]["messages"]) for x in ("饮品","喝水","茶","私人便签"))
        assert await page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        await page.screenshot(path=args.screens/(name+"-"+step+".png"))

    native_code=str(1000+secrets.randbelow(9000))
    before=len(calls)
    # Use the product C# owner client against Caddy with the exact test cert.
    native=await asyncio.create_subprocess_exec("dotnet",args.native,str(public),"preference",*prompts(native_code),
             cwd=root,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    output=await asyncio.wait_for(native.communicate((auth["Authorization"][7:]+"\n").encode()),35)
    lines=output[0].decode().strip().splitlines()
    print(json.dumps(dict(native_auto=lines,expected=native_code,requests=len(calls)-before),ensure_ascii=False),flush=True)
    assert native.returncode==0 and len(lines)==2 and all(native_code in line for line in lines)
    assert len(calls)==before+2 and all(entry["role"]=="pc" for entry in calls[before:])
    routes=[(name,page,str(2000+4000*i+secrets.randbelow(1500))) for i,(name,page,_) in enumerate(clients)]
    for name,page,code in routes:
        await select(page)
        attempts=len(calls)
        withhold=[]
        def outgoing(request):
            if request.post_data and "审批" in request.post_data:
                withhold.append(True)
        page.on("request",outgoing)
        await page.fill("#text","审批 私人记忆")
        await page.click("#ask")
        await expect(page.locator("#voiceNote")).to_contain_text("未发送")
        assert not withhold and len(calls)==attempts
        page.remove_listener("request",outgoing)
        await turn_on(page,name,code,prompts(code)[0],"pc","preferred")
        assert len(calls[-1]["messages"])==2 # no old chat or local facts
    process.kill()
    await process.wait()
    await until(lambda:connected(False))
    for name,page,code in routes:
        await sync(page,"离线")
        await turn_on(page,name,code,prompts(code)[1],"gateway","continuation")
        assert len(calls[-1]["messages"])==4
    process,restored=await restart()
    assert restored["windows"]!=recovered["windows"] and restored["auto_id"]==recovered["auto_id"]
    for name,page,code in routes:
        await sync(page,"已核对")
        await turn_on(page,name,code,prompts(code)[1],"pc","return")
        assert len(calls[-1]["messages"])==6
        for _,_,other in routes:
            if other!=code:assert other not in str(calls[-1]["messages"])
    await pause(True)
    for name,page,code in routes:
        await page.evaluate("refresh()")
        await expect(page.locator("#routeState")).to_contain_text("失效")
        await expect(page.locator("#ask")).to_be_disabled()
        await page.click("#automatic")
        await expect(page.locator("#ask")).to_be_enabled()
    await pause(False)
    print("PASS auto opt-in, isolated two-turn context, stopped Hub, fresh proof, same computer, pause",flush=True)
    # A refresh destroys login and consent. Only an explicit local snapshot may survive.
    for name,page,code in routes:
        async def tab(key):
            await page.click(f'nav [data-page="{key}"]')
        assert await page.evaluate("localStorage.length+sessionStorage.length")==0
        await tab("memory")
        await page.fill("#memo","私人便签")
        await page.click("#jot button")
        await page.click("#saveLocal")
        await expect(page.locator("#storageStatus")).to_contain_text("已加密")
        await tab("tasks")
        await page.fill("#todo","整理书架")
        await page.click("#noTimer")
        await page.fill("#todo","休息片刻")
        await page.click("#schedule button:not(#noTimer)")
        await expect(page.locator("#taskStorage")).to_contain_text("已加密")
        snapshot=await page.evaluate("JSON.stringify(localStorage)")
        assert all(x not in snapshot for x in ("私人便签","整理书架","休息片刻",auth["Authorization"][7:]))
        # Tamper with ciphertext only. A failed restore must not create tasks.
        await page.evaluate("""() => {
            const key=localStorage.key(0), raw=JSON.parse(localStorage.getItem(key));
            raw[raw.length-1]^=1;localStorage.setItem(key,JSON.stringify(raw));
        }""")
        await page.reload()
        await page.fill("#token",auth["Authorization"][7:])
        await page.click("#loginForm button")
        await tab("memory")
        await page.click("#restoreLocal")
        await expect(page.locator("#storageStatus")).to_contain_text("无法验证")
        await expect(page.locator("#notes")).to_be_empty()
        await expect(page.locator("#queue")).to_be_empty()
        await page.evaluate("s=>Object.entries(JSON.parse(s)).forEach(([k,v])=>localStorage.setItem(k,v))",snapshot)
        await page.reload()
        await expect(page.locator("#login")).to_be_visible()
        await page.fill("#token",auth["Authorization"][7:])
        await page.click("#loginForm button")
        await tab("memory")
        await expect(page.locator("#notes")).to_be_empty()
        await page.evaluate("() => {const clock=Date.now; Date.now=()=>clock()+360000;}")
        await page.click("#restoreLocal")
        await expect(page.locator("#notes")).to_contain_text("私人便签")
        await tab("tasks")
        await expect(page.locator("#queue")).to_contain_text("已到期")
        await expect(page.locator("#queue")).to_contain_text("整理书架")
        await page.screenshot(path=args.screens/(name+"-restored.png"))
        await page.locator("#queue button").first.click()
        await expect(page.locator("#taskStorage")).to_contain_text("已加密")
        assert snapshot!=await page.evaluate("JSON.stringify(localStorage)")
        await tab("memory")
        page.once("dialog",lambda dialog:dialog.accept())
        await page.click("#eraseLocal")
        await expect(page.locator("#storageStatus")).to_contain_text("已删除")
        assert await page.evaluate("localStorage.length+sessionStorage.length")==0
        await tab("home")
    print("PASS local encrypted notes, tamper denied, untimed tasks, overdue on restore, completion and erase",flush=True)
    # Both endpoints authenticate independently. Pipe the short-lived code
    # through stdin/stdout only, never argv, logs, persistent storage or images.
    async def terminal(role,question):
        proc=await asyncio.create_subprocess_exec("dotnet",args.native,str(public),"topic",role,question,
                cwd=root,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        proc.stdin.write((auth["Authorization"][7:]+"\n").encode())
        async def close():
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        stack.push_async_callback(close)
        return proc

    async def line(proc):
        return (await asyncio.wait_for(proc.stdout.readline(),35)).decode().strip()

    def check_topic(question,answer,follow,expected):
        record=calls[-1]
        print(json.dumps(dict(context=[m["content"] for m in record["messages"][1:]],
                    first=answer,continued=record["answer"],via=record["role"]),ensure_ascii=False),flush=True)
        assert [m["content"] for m in record["messages"][1:]]==[question,answer,follow]
        assert record["role"]=="gateway" and expected in record["answer"]

    desk,phone=[p for _,p,_ in clients]
    first="庭院里有一棵桃树。请只说树名。"
    follow="刚才庭院里有什么树？请只说树名。"
    count=len(calls)
    sender=await terminal("send",first)
    code=await line(sender)
    assert len(code)==16 and len(calls)==count+1, calls[-1]["answer"]
    answer=calls[-1]["answer"]
    await phone.click("#topicOpen")
    await phone.fill("#topicCode",code)
    await phone.click("#topicPeek")
    await expect(phone.locator("#pairPreview")).to_contain_text(first)
    await expect(phone.locator("#topicTake")).to_be_visible()
    assert not await phone.input_value("#topicCode")
    assert await phone.evaluate("document.getElementById('topic').scrollWidth<=innerWidth")
    await phone.screenshot(path=args.screens/"mobile-topic.png")
    await phone.click("#topicTake")
    await expect(phone.locator("#topic")).not_to_be_visible()
    await expect(phone.locator("#messages div")).to_have_count(2)
    await expect(phone.locator("#messages")).to_contain_text("本人接续")
    sender.stdin.write(b"done\n")
    assert await asyncio.wait_for(sender.wait(),8)==0 and len(calls)==count+1
    await phone.fill("#text",follow)
    await phone.click("#ask")
    await expect(phone.locator("#messages div")).to_have_count(4)
    assert len(calls)==count+2
    check_topic(first,answer,follow,"桃")
    await phone.screenshot(path=args.screens/"mobile-continued.png")
    print("PASS native owner to mobile, explicit preview, new thread, no inference on transfer",flush=True)

    # Two ordinary turns, select just the first one. The PC must not receive
    # the later conversation or a login/route from the sender.
    first="池塘里开着荷花。请只说花名。"
    follow="刚才池塘里开什么花？请只说花名。"
    for question in (first,"天空是蓝色的。请只说天空的颜色。"):
        rows=desk.locator("#messages div")
        n=await rows.count()
        await desk.fill("#text",question)
        await desk.click("#ask")
        await expect(rows).to_have_count(n+2)
        if question==first:
            answer=calls[-1]["answer"]
    assert len(calls)==count+4
    await desk.click("#topicOpen")
    await expect(desk.locator("#topicItems option")).to_have_count(3)
    await expect(desk.locator("#topicShare")).to_be_disabled()
    await desk.select_option("#topicItems",index=1)
    await expect(desk.locator("#pairPreview")).to_contain_text(first)
    await desk.screenshot(path=args.screens/"desktop-topic.png")
    await desk.click("#topicShare")
    await expect(desk.locator("#displayCode")).to_be_visible()
    code=await desk.inner_text("#displayCode")
    assert len(code)==16
    receiver=await terminal("receive",follow)
    receiver.stdin.write((code+"\n").encode())
    assert await line(receiver)==first and len(calls)==count+4
    receiver.stdin.write(b"confirm\n")
    result=await line(receiver)
    assert await asyncio.wait_for(receiver.wait(),8)==0 and len(calls)==count+5
    check_topic(first,answer,follow,"荷")
    assert calls[-1]["answer"]==result
    await desk.click("#topicClose")
    await expect(desk.locator("#topic")).not_to_be_visible()
    for page in (desk,phone):
        assert await page.evaluate("localStorage.length+sessionStorage.length")==0
    print("PASS desktop browser selected 1 of 2 to native owner, no inferred sharing, exactly one follow-up",flush=True)
    # A phone can also originate a handoff. Only its own new exchange
    # is selectable. First revoke after preview and prove no import.
    await phone.click("#topicOpen")
    await expect(phone.locator("#topicItems option")).to_have_count(2)
    await phone.select_option("#topicItems",index=1)
    await expect(phone.locator("#pairPreview")).to_contain_text("刚才庭院里")
    await phone.screenshot(path=args.screens/"mobile-select.png")
    await phone.click("#topicShare")
    await expect(phone.locator("#displayCode")).to_be_visible()
    await desk.click("#topicOpen")
    await desk.fill("#topicCode",await phone.inner_text("#displayCode"))
    await desk.click("#topicPeek")
    await expect(desk.locator("#topicTake")).to_be_visible()
    await desk.screenshot(path=args.screens/"desktop-preview.png")
    await phone.click("#topicClose")
    await expect(phone.locator("#topic")).not_to_be_visible()
    await desk.click("#topicTake")
    await expect(desk.locator("#topicHint")).to_contain_text("撤销")
    await desk.click("#topicClose")
    await expect(desk.locator("#topic")).not_to_be_visible()
    await expect(desk.locator("#messages")).to_contain_text("池塘")
    assert len(calls)==count+5
    print("PASS mobile withdrew after desktop preview, no import or model request",flush=True)

    await phone.click("#topicOpen")
    await phone.select_option("#topicItems",index=1)
    await phone.click("#topicShare")
    await expect(phone.locator("#displayCode")).to_be_visible()
    code=await phone.inner_text("#displayCode")
    follow="再说一遍刚才的树名。"
    receiver=await terminal("receive",follow)
    receiver.stdin.write((code+"\n").encode())
    assert await line(receiver)=="刚才庭院里有什么树？请只说树名。" and len(calls)==count+5
    receiver.stdin.write(b"confirm\n")
    result=await line(receiver)
    assert await asyncio.wait_for(receiver.wait(),8)==0 and len(calls)==count+6
    check_topic("刚才庭院里有什么树？请只说树名。",calls[count+1]["answer"],follow,"桃")
    assert calls[-1]["answer"]==result
    await phone.click("#topicClose")
    await expect(phone.locator("#topic")).not_to_be_visible()
    print("PASS mobile to native owner, only the new selected pair, one inference",flush=True)
    async def fresh_page(page):
        await page.click('nav [data-page="memory"]')
        await page.click("#forget")
        await page.click('nav [data-page="home"]')
        await expect(page.locator("#messages")).to_be_empty()

    async def browser_turn(page,question):
        rows=page.locator("#messages div")
        n=await rows.count()
        total=len(calls)
        await page.fill("#text",question)
        await page.click("#ask")
        await expect(rows).to_have_count(n+2)
        assert len(calls)==total+1 and calls[-1]["role"]=="gateway"
        assert await rows.last.locator("span").inner_text()==calls[-1]["answer"]
        return calls[-1]["answer"]

    async def share_first(page,question,filename):
        await page.click("#topicOpen")
        await expect(page.locator("#topicItems option")).to_have_count(3)
        await page.select_option("#topicItems",index=1)
        await expect(page.locator("#pairPreview")).to_contain_text(question)
        await page.screenshot(path=args.screens/filename)
        await page.click("#topicShare")
        await expect(page.locator("#displayCode")).to_be_visible()
        return await page.inner_text("#displayCode")

    await fresh_page(desk)
    before=len(calls)
    question="春天有哪些花？"
    response=await browser_turn(desk,question)
    chosen=response.removeprefix("春天有").split("、")[0]
    await browser_turn(desk,"天空是蓝色的。请只说天空的颜色。")
    code=await share_first(desk,question,"desktop-list.png")
    await phone.click("#topicOpen")
    await phone.fill("#topicCode",code)
    await phone.click("#topicPeek")
    await expect(phone.locator("#topicTake")).to_be_visible()
    preview=await phone.inner_text("#pairPreview")
    assert response in preview and "天空" not in preview and not await phone.input_value("#topicCode")
    await phone.screenshot(path=args.screens/"mobile-list.png")
    await phone.click("#topicTake")
    await expect(phone.locator("#topic")).not_to_be_visible()
    await expect(phone.locator("#messages div")).to_have_count(2)
    await expect(phone.locator("#messages")).to_contain_text("本人接续")
    await expect(phone.locator("#messages")).to_contain_text(response)
    await desk.click("#topicClose")
    await expect(desk.locator("#topic")).not_to_be_visible()
    assert len(calls)==before+2
    follow="选一种，写一句简短的问候。"
    result=await browser_turn(phone,follow)
    assert len(calls)==before+3
    assert [m["content"] for m in calls[-1]["messages"][1:-1]]==[question,response]
    assert calls[-1]["messages"][-1]["content"].startswith(follow)
    await phone.screenshot(path=args.screens/"mobile-greeting.png")
    print(json.dumps(dict(desktop_to_phone=preview,submitted=calls[-1]["messages"],
                          final=result,named=chosen in result,requests=len(calls)-before),ensure_ascii=False),flush=True)

    await fresh_page(phone)
    question="题目是「风铃草」。请只说题目。"
    response=await browser_turn(phone,question)
    await browser_turn(phone,"天空是蓝色的。请只说天空的颜色。")
    code=await share_first(phone,question,"mobile-subject.png")
    follow="请用刚才的题目写一句简短的问候。"
    receiver=await terminal("receive",follow)
    receiver.stdin.write((code+"\n").encode())
    assert await line(receiver)==question and len(calls)==before+5
    receiver.stdin.write(b"confirm\n")
    result=await line(receiver)
    assert await asyncio.wait_for(receiver.wait(),8)==0 and len(calls)==before+6
    check_topic(question,response,follow+"\n请在问候中原样使用「风铃草」。","风铃草")
    assert result==calls[-1]["answer"]
    await phone.click("#topicClose")
    await expect(phone.locator("#topic")).not_to_be_visible()
    print("PASS greetings after one-turn selection desktop to mobile and mobile to native, no other context",flush=True)
    if args.mixed:
        await registered_offline(gateway,root,cfg,service,public,link,cloud_key,auth,api,
                                 cloud_service,stack,clients,calls,prompts,event,select,turn_on)
    run(python(gateway),gateway/"server/bian_owner.py","revoke",cfg,"--software")
    await api(status=401)
    for _,page,_ in clients:
        await expect(page.locator("#login")).to_be_visible(timeout=10000)
        await expect(page.locator("#messages")).to_be_empty()
    process.terminate()
    await process.wait()
    print("PASS explicit PC model, loss, new gateway question, reconnect, stale ticket, duplicate and revoke")


async def registered_offline(gateway,root,cfg,service,public,link,cloud_key,auth,api,
                             cloud_service,stack,clients,calls,prompts,event,select,turn_on):
    # An additional fixture only after passing the empty-install tests. No
    # device or device simulator connects. Mount only the voice-side application.
    import tomllib
    from unittest.mock import patch
    sys.path.insert(0,str(gateway/"server"))
    import bian_owner, bian_identity, bian_gateway
    cloud_service.terminate()
    await cloud_service.wait()
    config=tomllib.loads(cfg.read_text())
    device,client=secrets.token_hex(16),secrets.token_hex(16)
    config.update(software_only=False,registry=str(root/"registration.db"),
                  advertise="wss://localhost:"+str(public)+"/xiaozhi/v1/")
    file=root/"test-registration"
    file.write_text(secrets.token_urlsafe(32))
    bian_identity.enroll(config["registry"],"migrate",{"device":device,"client":client},previous=file)
    scope=patch.dict(os.environ,dict(BIAN_DEVICE_ID=device,BIAN_CLIENT_ID=client,
        BIAN_LINK_TOKEN=link,BIAN_LOCAL_LLM_KEY=cloud_key),clear=True)
    stack.enter_context(scope)
    hw=root/"hardware-code"
    bian_owner.provision(config,device,client,hw)
    service_app=bian_gateway.Gateway(config)
    runner=web.AppRunner(service_app.application("voice"),access_log=None,shutdown_timeout=2)
    await runner.setup()
    stack.push_async_callback(runner.cleanup)
    await web.TCPSite(runner,"127.0.0.1",service).start()
    credentials=dict(auth,Authorization="Bearer "+hw.read_text().strip())
    state=await api(headers=credentials)
    assert not state["software"] and not state["device"] and not state["offer"]
    before=len(calls)
    response=await api(event(state,"春天有哪些花？"),headers=credentials)
    assert response["via"]=="gateway_model" and len(calls)==before+1
    assert len(calls[-1]["messages"])==2 and service_app.active is None
    print(json.dumps(dict(registered=True,device=False,hardware_reply=response["message"]),ensure_ascii=False),flush=True)
    async def ready():
        state=await api()
        return state["software"] and state["offer"]
    await until(ready)
    for name,page,_ in clients:
        await select(page)
        code=str(1000+secrets.randbelow(9000))
        await turn_on(page,name,code,prompts(code)[0],"pc","registered")
        assert len(calls[-1]["messages"])==2
        await turn_on(page,name,code,prompts(code)[1],"pc","registered-followup")
    bian_owner.provision(config,device,client)
    await api(headers=credentials,status=401)
    assert (await api())["software"] and service_app.active is None
    print("PASS separate registered hardware grant offline, same software login, isolated context and independent revoke",flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mixed",action="store_true",help="also verify later registration, no device session")
    for key in ("gateway","hub","binary","model","native","chromium","screens","proxy","caddy"):
        parser.add_argument("--"+key,type=Path,required=True)
    async def run(args):
        with tempfile.TemporaryDirectory() as tmp:
            async with AsyncExitStack() as stack:
                await check(args,Path(tmp),stack)
    asyncio.run(run(parser.parse_args()))
