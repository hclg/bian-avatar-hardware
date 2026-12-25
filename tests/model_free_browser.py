"""Disposable installed gateway, browser, real Hub transport and loopback model doubles.

Run from a checkout containing the old UI commit. No device, production settings,
cloud service, pre-existing owner code, model file or local inference runtime.
"""
import argparse
import asyncio
from contextlib import AsyncExitStack, closing
import json
import os
from pathlib import Path
import secrets
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import tomllib

import aiohttp
from aiohttp import web
from playwright.async_api import async_playwright, expect
from software_offline import port, until

OLD="eff1f9659c66a85cbc36201dd4404a43f48fe25d"


async def run(args,root,stack,mobile):
    kit=args.gateway.resolve()
    python=kit/".venv/bin/python"
    boot=kit/"server/bian_runtime.py"
    files=json.loads((kit/"manifest.json").read_text())
    assert files["profile"]=="model-free" and not files["assets"]
    assert not any(name.endswith((".gguf","llama-server","local_llm.py","server/main.py")) for name in files["files"])
    host,voice,pcmodel,pcport,previous=port(),port(),port(),port(),port()
    origin=f"https://localhost:{host}"
    base=origin+"/companion/"
    env=dict(PATH=os.environ["PATH"],HOME=str(root),TMPDIR=str(root),SSL_CERT_FILE=str(root/"test.pem"))
    link=secrets.token_urlsafe(32)
    private=secrets.token_hex(8)
    credentials=root/"credentials"
    credentials.mkdir(mode=0o700)
    keys={p:secrets.token_urlsafe(32) for p in ("ag","qwen")}
    calls=[]
    model=("Qwen/Qwen3-8B" if mobile else "THUDM/GLM-4-9B-0414") if args.stream else "Qwen/Qwen2.5-7B-Instruct"
    pending,finish=asyncio.Event(),asyncio.Event()
    cancelled,ignore=asyncio.Event(),asyncio.Event()
    panel_resume=asyncio.Event()
    metrics={}
    held,release=asyncio.Event(),asyncio.Event()
    errors=[]
    async def stop(proc):
        if proc.returncode is None:
            proc.terminate()
            await asyncio.wait_for(proc.wait(),10)
    async def start(*argv,**extra):
        proc=await asyncio.create_subprocess_exec(*argv,cwd=root,env=dict(env,**extra),
                                                 stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        stack.push_async_callback(stop,proc)
        return proc
    def execute(*argv,**extra):
        result=subprocess.run(argv,cwd=root,env=dict(env,**extra),capture_output=True,timeout=15)
        assert result.returncode==0
        assert not any(x.encode() in result.stdout+result.stderr for x in keys.values())
        return result.stdout
    execute("openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=localhost",
            "-addext","subjectAltName=DNS:localhost,IP:127.0.0.1","-keyout","test.key","-out","test.pem")
    tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(root/"test.pem",root/"test.key")
    async def endpoint(name,number):
        async def respond(req):
            data=await req.json()
            calls.append((name,data["messages"]))
            if name in ("pc","local"):
                assert not req.headers.get("Authorization")
            else:
                assert req.headers.get("Authorization")=="Bearer "+keys[name]
                assert data["model"]==(model if name=="qwen" else "gemini-test")
                fields={"messages","model","max_tokens","stream"}
                if name=="qwen" and model=="Qwen/Qwen3-8B":
                    fields.add("enable_thinking")
                    assert data["enable_thinking"] is False
                if name=="ag" and args.stream:
                    fields.add("stream_options")
                    assert data["stream_options"]==dict(include_usage=True)
                assert set(data)==fields and data["stream"]==args.stream
            assert private not in str(data)
            question=data["messages"][-1]["content"]
            if "撤权测试" in question and not args.stream:
                held.set()
                await release.wait()
            if "等候测试" in question:
                await asyncio.sleep(3.5 if args.stream else 1.6)
                return web.Response(status=504)
            if "限流测试" in question:
                raise web.HTTPTooManyRequests()
            if "断线测试" in question:
                raise web.HTTPServiceUnavailable()
            if args.stream and name in keys:
                r=web.StreamResponse(headers={"Content-Type":"text/event-stream"})
                await r.prepare(req)
                async def delta(fields,reason=None):
                    packet=dict(choices=[dict(delta=fields,finish_reason=reason)])
                    await r.write(("data: "+json.dumps(packet,ensure_ascii=False)+"\n\n").encode())
                try:
                    await r.write(b": heartbeat\n\ndata: \n\ndata: {\"choices\":[]}\n\n")
                    await delta(dict(role="assistant",content=""))
                    await delta(dict(reasoning_content="不显示的思考"))
                    if "整理花园" in question or "公园里" in question:
                        await asyncio.sleep(.18)
                    await delta(dict(content="合成回复"+name))
                    if "公园里" in question:
                        await panel_resume.wait()
                    if "面板中止" in question:
                        await asyncio.sleep(.25)
                    if "整理花园" in question:
                        pending.set()
                        await finish.wait()
                    if "取消测试" in question:
                        cancelled.set()
                        await ignore.wait()
                    if "撤权测试" in question:
                        held.set()
                        await release.wait()
                    await delta(dict(content="第二部分"),"length" if "截断测试" in question else "stop")
                    await r.write(b'data: {"choices":[],"usage":{"prompt_tokens":8,"completion_tokens":3,"total_tokens":11}}\n\n')
                    if "缺尾测试" not in question:
                        await r.write(b"data: [DONE]\n\n")
                except ConnectionResetError:
                    pass
                return r
            return web.json_response(dict(choices=[dict(message=dict(role="assistant",content="合成回复"+name),
                finish_reason="stop")],usage=dict(prompt_tokens=8,completion_tokens=3,total_tokens=11)))
        app=web.Application()
        app.router.add_post("/v1/chat/completions",respond)
        runner=web.AppRunner(app,access_log=None,shutdown_timeout=.5)
        await runner.setup()
        stack.push_async_callback(runner.cleanup)
        await web.TCPSite(runner,"127.0.0.1",number,ssl_context=tls if name in keys else None).start()
        return runner
    old_model=await endpoint("old",previous)
    execute(python,"-B",kit/"scripts/bian_init.py","software","web","--origin",origin)
    cfg=root/"web/gateway.toml"
    code=(root/"web/owner-once.txt").read_text().strip()
    def owner():
        with closing(sqlite3.connect(root/"web/owner.sqlite")) as db:
            return db.execute("SELECT * FROM owner").fetchall()
    initial=owner()
    text=f"bridge=true\nvoice_port={voice}\ntext_timeout=1\n"+cfg.read_text()
    if args.stream:
        text=text.replace("text_timeout=1","text_timeout=3")
    assert "llm" not in tomllib.loads(text)
    gateway_env=dict(CREDENTIALS_DIRECTORY=str(credentials),BIAN_LINK_TOKEN=link)
    # Simulate both a half-migrated config and accidentally reusing the old one.
    legacy_llm=f'\n[llm]\nurl="http://127.0.0.1:{previous}/v1"\nmodel="old"\n'
    for candidate in (text, text.replace('gateway_inference = "off"','')):
        cfg.write_text(candidate+legacy_llm)
        rejected=subprocess.run([python,"-B",boot,cfg,"--check"],cwd=root,env=dict(env,**gateway_env),
                                capture_output=True,timeout=10)
        assert rejected.returncode==2 and b"model-free" in rejected.stderr
    cfg.write_text(text)
    def check():
        assert b"local inference off" in execute(python,"-B",boot,cfg,"--check",**gateway_env)
    check()
    cloud=await start(python,"-B",boot,cfg,**gateway_env)
    await start(args.caddy.resolve(),"run","--adapter","caddyfile","--config",kit/"runtime/ops/Caddyfile.software",
                BIAN_DOMAIN=f"localhost:{host}",BIAN_VOICE_PORT=str(voice),BIAN_CERT="test.pem",BIAN_CERT_KEY="test.key")
    http=await stack.enter_async_context(aiohttp.ClientSession(trust_env=False))
    async def ready():
        assert cloud.returncode is None
        async with http.get(f"http://127.0.0.1:{voice}/ready") as r:
            payload=await r.json()
            assert not payload["speech_workers"] and not payload["device"]
            if r.status!=200:
                return
        async with http.get(base,ssl=tls_client) as r:
            return r.status==200
    tls_client=ssl.create_default_context(cafile=root/"test.pem")
    await until(ready)
    driver=await stack.enter_async_context(async_playwright())
    browser=await driver.chromium.launch(executable_path=os.environ["CHROME"],headless=True,args=[
        "--no-proxy-server","--disable-background-networking","--disable-component-update",
        "--host-resolver-rules=MAP localhost 127.0.0.1, MAP * ~NOTFOUND"])
    stack.push_async_callback(browser.close)
    ctx=await browser.new_context(ignore_https_errors=True,is_mobile=mobile,has_touch=mobile,
                                 viewport=dict(width=390,height=844) if mobile else dict(width=1360,height=900))
    old={base+name:subprocess.check_output(["git","show",f"{OLD}:runtime/companion/{name or 'index.html'}"])
         for name in ("","app.js","app.css")}
    legacy=True
    access_checks=[]
    async def audit(route):
        r=route.request
        if not r.url.startswith(base) or private in str(r.post_data):
            errors.append("egress")
            return await route.abort()
        if legacy and r.url in old:
            return await route.fulfill(response=await route.fetch(),body=old[r.url])
        if not legacy and r.url==base+"api" and r.method=="POST":
            body=r.post_data_json
            if body.get("op")=="access" and body.get("provider")=="qwen":
                response=await route.fetch()
                fields=await response.json()
                access_checks.append((set(body)=={"provider","op","proof","fast_model"},
                                      body.get("fast_model")==model,set(fields)=={"request","until"},
                                      bool(fields.get("until"))))
                return await route.fulfill(response=response)
        await route.continue_()
    await ctx.route("**/*",audit)
    p=await ctx.new_page()
    p.on("pageerror",lambda e:errors.append("page"))
    # Only operation kinds and response codes on failure. No bodies or headers.
    def response(r):
        if r.status>=400 and r.url==base+"api":
            errors.append((r.request.post_data_json.get("op"),r.status))
    p.on("response",response)
    p.set_default_timeout(5000)
    loc=p.locator
    async def login(page):
        await page.goto(base)
        await page.fill("#token",code)
        await page.press("#token","Enter")
        await expect(page.locator("#panel")).to_be_visible()
    async def tab(name):
        await p.click(f'[data-page="{name}"]')
    await login(p)
    await tab("memory")
    await p.fill("#memo",private)
    await p.click("#jot button")
    await p.click("#saveLocal")
    await expect(loc("#storageStatus")).to_contain_text("已加密")
    copy=await p.evaluate("JSON.stringify(localStorage)")
    assert private not in copy
    await old_model.cleanup()
    legacy=False
    await login(p)
    await expect(loc("#model")).to_contain_text("未配置可用远端")
    await tab("memory")
    await p.click("#restoreLocal")
    await expect(loc("#notes")).to_contain_text(private)
    await tab("home")
    async def ask(text,expected,route=None,mode=None):
        n=len(calls)
        if mode:
            await p.select_option("#onlineMode",mode)
        await p.fill("#text",text)
        await p.press("#text","Enter")
        await expect(loc("#messages>div:last-child")).to_contain_text(expected,timeout=8000)
        await expect(loc("#ask")).to_be_enabled()
        assert [item[0] for item in calls[n:]]==([route] if route else [])
        assert await p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    await ask("为什么会有彩虹","网关未运行模型")
    await ask("查看便签",private)
    await p.fill("#text","尚未发送的草稿")
    with closing(sqlite3.connect(root/"web/owner.sqlite")) as db:
        db.execute("PRAGMA locking_mode=EXCLUSIVE")
        db.execute("BEGIN EXCLUSIVE")
        await p.evaluate("refresh()")
    assert errors and all(err==("state",503) for err in errors),errors
    errors.clear()
    await p.evaluate("refresh()")
    await expect(loc("#panel")).to_be_visible()
    await expect(loc("#text")).to_have_value("尚未发送的草稿")
    await ask("查看便签",private)
    await p.goto("about:blank")
    await stop(cloud)
    base_config=text
    for name,key in keys.items():
        path=credentials/("BIAN_"+name.upper()+"_KEY")
        path.write_text(key)
        path.chmod(0o400)
        number=port()
        await endpoint(name,number)
        text+=f'\n[{name}]\nenabled=true\ncloud=true\nmax_tokens=256\ncredential="{path.name}"\n'
        text+=f'url="https://127.0.0.1:{number}/v1"\n'
        text+=f'model="{model}"\n' if name=="qwen" else 'model="gemini-test"\n'
        if args.stream:
            text+='stream=true\n'
    qa,ga=(16,4) if args.desktop_client else (12,3)
    if args.transition:
        ga+=2 if args.desktop_client else 1
    cfg.write_text(f'qwen_calls_per_day={qa}\nqwen_budget_database="q.db"\ncloud_calls_per_day={ga}\nbudget_database="ag.db"\n'+text)
    check()
    cloud=await start(python,"-B",boot,cfg,**gateway_env)
    await until(ready)
    await login(p)
    await tab("memory")
    await p.click("#restoreLocal")
    await expect(loc("#notes")).to_contain_text(private)
    await tab("home")
    async def approve(provider,admin=kit):
        await p.click("#remoteManage")
        await p.select_option("#accessProvider",provider)
        if provider=="qwen":
            await expect(loc("#accessModel")).to_contain_text(model)
        await p.click("#accessCheck")
        await expect(loc("#accessTicket")).to_be_visible()
        request=root/(provider+".request")
        request.write_text(await p.input_value("#accessTicket"))
        execute(admin/".venv/bin/python","-B",admin/"server/bian_remote.py","approve",cfg,"--provider",provider,
                "--request-file",request,"--verified-individual")
        await p.click("#accessCheck")
        await expect(loc("#accessHint")).to_contain_text("已获准")
        await p.click("#accessClose")
        assert await loc("#onlineMode").input_value()==""
    await approve("qwen")
    assert access_checks[:2]==[(True,True,True,False),(True,True,True,True)]
    assert await p.evaluate("state.fast_model")==model
    await expect(loc("#model")).to_contain_text(model)
    assert await loc("option[value='smart-once']").is_disabled()
    other=await ctx.new_page()
    await login(other)
    assert await other.locator("#onlineChoice").is_hidden()
    await other.close()
    await ask("为什么雪是白的","网关未运行模型")
    if args.stream:
        await p.select_option("#onlineMode","qwen-start")
        await p.fill("#text","怎么整理花园")
        await p.evaluate("""() => {
            window.seen={};
            const input=document.querySelector('#question');
            input.addEventListener('submit',()=>{seen.start=performance.now()},{capture:true,once:true});
            const observer=new MutationObserver(()=>{
                const row=document.querySelector('#messages .preview span');
                if(document.querySelector('#messages').textContent.includes("不显示的思考"))seen.leak=true;
                if(!row||seen.dom||!row.textContent.trim())return;
                seen.dom=performance.now();
                requestAnimationFrame(()=>requestAnimationFrame(()=>{
                    const r=document.createRange();r.selectNodeContents(row);
                    const box=r.getClientRects()[0];
                    if(!document.hidden&&row.isConnected&&box?.width>0&&box.height>0&&
                       row.contains(document.elementFromPoint(box.left+2,box.top+box.height/2)))
                        seen.visible=performance.now();
                }));
            });
            observer.observe(document.querySelector('#messages'),{subtree:true,childList:true});
        }""")
        await p.click("#ask")
        await asyncio.wait_for(pending.wait(),2)
        async with asyncio.timeout(1.9):
            while not await p.evaluate("!!seen.visible"):
                await asyncio.sleep(.02)
        await expect(loc("#messages .preview")).to_contain_text("合成回复qwen")
        assert calls[-1][0]=="qwen" and not await loc("#ask").is_enabled()
        await asyncio.sleep(.18)
        finish.set()
        await expect(loc("#ask")).to_be_enabled()
        await expect(loc("#messages>div:last-child")).to_contain_text("第二部分")
        marks=await p.evaluate("({...seen,finished:performance.now()})")
        assert not marks.get("leak") and marks["finished"]>marks["visible"]>=marks["dom"]>=marks["start"]+175
        metrics={key+"_ms":round(marks[key]-marks["start"]) for key in ("dom","visible","finished")}
    else:
        await ask("怎么整理花园","合成回复qwen","qwen","qwen-start")
    await expect(loc("#messages>div:last-child")).to_contain_text(model)
    assert len(calls)==1 and calls[0][0]=="qwen"
    await ask("接着该做什么","合成回复qwen","qwen")
    assert [len(messages) for _,messages in calls]==[2,4]
    await p.select_option("#onlineMode","")
    await approve("ag")
    if args.stream:
        await p.select_option("#onlineMode","smart-once")
        await p.fill("#text","海风吹起来是什么感觉")
        await expect(loc("#onlineNote")).to_contain_text(model)
        await ask("海风吹起来是什么感觉","合成回复qwen","qwen")
        await ask("比较两条徒步路线的利弊","合成回复ag","ag","smart-once")
        await ask("分析雨后气温变化","合成回复qwen","qwen","qwen-once")
        await ask("截断测试","未加入历史","qwen","qwen-start")
        # An incomplete answer neither joins history nor changes the selected model.
        assert await loc("#onlineMode").input_value()=="qwen-start"
        await ask("缺尾测试","未返回可用正文","qwen","qwen-start")
        await p.select_option("#onlineMode","qwen-start")
        await p.fill("#text","取消测试")
        await p.press("#text","Enter")
        await asyncio.wait_for(cancelled.wait(),2)
        await expect(loc("#messages .preview")).to_contain_text("合成回复qwen")
        await p.click("#endWait")
        ignore.set()
        await expect(loc("#ask")).to_be_enabled()
        assert not await loc("#messages .preview").count()
        assert await loc("#onlineMode").input_value()==""
        assert all(len(m)==2 for _,m in calls[2:])
    await ask("解释雾是怎么来的","合成回复ag","ag","ag-once")
    assert len(calls[-1][1])==2 and await loc("#onlineMode").input_value()==""
    await ask("限流测试","上游限流","qwen","qwen-once")
    await ask("等候测试","超时","qwen","qwen-once")
    assert await p.evaluate("JSON.stringify(localStorage)") == copy
    # Separate process for the actual Hub and a local stand-in for its Windows provider.
    pc=root/"pc.toml"
    pc.write_text(f'''role="hub"
database="hub.db"
hub_port={pcport}
bridge_url="wss://localhost:{host}/bian/hub"
software_chat=true
automatic_chat=true
move=false
share_context=false
[llm]
url="http://127.0.0.1:{pcmodel}/v1"
model="windows-double"
''')
    async def boot_pc():
        return await start(sys.executable,"-B",Path("server/bian_runtime.py").resolve(),pc,
                           BIAN_DESKTOP_TOKEN=secrets.token_urlsafe(32),BIAN_LINK_TOKEN=link)
    async def wait_for(text):
        # Let the product's own four-second heartbeat drive the transition.
        await expect(loc("#routeState")).to_contain_text(text,timeout=12500)
    windows=await endpoint("pc",pcmodel)
    hub=await boot_pc()
    await wait_for("可选电脑优先")
    await p.click("#automatic")
    await expect(loc("#remoteConsent")).to_be_visible()
    await p.click("#agree")
    await wait_for("电脑优先 · 已核对")
    await ask("怎样打理多肉植物","合成回复pc","pc")
    await ask("断线测试","未确认","pc")
    await windows.cleanup()
    await wait_for("电脑模型离线")
    await ask("空气干燥怎么办","合成回复qwen","qwen")
    assert len(calls[-1][1])==2
    await stop(hub)
    await wait_for("电脑离线")
    await ask("接着呢","合成回复qwen","qwen")
    assert len(calls[-1][1])==4
    await endpoint("pc",pcmodel)
    await boot_pc()
    await wait_for("电脑优先 · 已核对")
    await ask("下一步呢","合成回复pc","pc")
    assert "空气干燥" not in str(calls[-1][1])
    await p.click("#automatic")
    await expect(loc("#onlineMode")).to_be_visible()
    await p.select_option("#onlineMode","qwen-once")
    await p.fill("#text","撤权测试")
    await p.press("#text","Enter")
    try:
        await asyncio.wait_for(held.wait(),3)
    except TimeoutError:
        raise AssertionError(("no pending Qwen request", errors,[x[0] for x in calls])) from None
    await p.click("#remoteManage")
    await p.select_option("#accessProvider","qwen")
    await p.click("#accessDrop")
    await expect(loc("#accessHint")).to_contain_text("已撤销")
    release.set()
    await p.click("#accessClose")
    await expect(loc("#ask")).to_be_enabled()
    assert "撤权测试" not in await loc("#messages").text_content()
    assert not await loc('#messages [data-provider="qwen"]').count()
    await ask("查看便签",private)
    await ask("谈谈冬天","合成回复ag","ag","ag-once")
    assert owner()==initial and await p.evaluate("JSON.stringify(localStorage)")==copy
    assert all(x not in str(calls) for x in [private,code,*keys.values()])
    assert not errors and not any(k=="old" for k,_ in calls), errors
    counts={k:sum(route==k for route,_ in calls) for k in ("qwen","ag","pc")}
    assert counts==(dict(qwen=12,ag=3,pc=3) if args.stream else dict(qwen=7,ag=2,pc=3)),counts
    assert "不显示的思考" not in str(calls)
    assert "合成回复qwen" not in await loc("#messages").text_content()
    await p.click("#remoteManage")
    await p.select_option("#accessProvider","ag")
    await p.click("#accessDrop")
    await expect(loc("#accessHint")).to_contain_text("已撤销")
    await p.goto("about:blank")
    async def panel(admin,profile,expected):
        # Same loopback origin and owner, freshly approved independent panel.
        # Only test control signals and numeric timings leave the subprocess.
        prefix=len(calls)
        (root/"cert.pem").write_bytes((root/"test.pem").read_bytes())
        proc=await asyncio.create_subprocess_exec("dotnet",args.desktop_client.resolve(),str(host),profile,expected,"isolated",
            cwd=root,env=dict(env,DOTNET_CLI_TELEMETRY_OPTOUT="1",DOTNET_NOLOGO="1"),
            stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL)
        stack.push_async_callback(stop,proc)
        async def signal():
            return (await asyncio.wait_for(proc.stdout.readline(),8)).decode().strip()
        proc.stdin.write((code+"\n").encode())
        for provider in (("qwen","ag") if profile=="fast" else ("ag",)):
            assert await signal()=="approve "+provider
            execute(admin/".venv/bin/python","-B",admin/"server/bian_remote.py","approve",cfg,"--provider",provider,
                    "--request-file",root/"panel.request","--verified-individual")
            proc.stdin.write(b"approved\n")
        if profile=="transition":
            assert await signal()=="verified" and await asyncio.wait_for(proc.wait(),4)==0
            assert [(route,len(msg)) for route,msg in calls[prefix:]]==[
                ("local",2),("ag",2),("local",4),("pc",2)]
            assert "蒸腾" not in str(calls[prefix+2])
            assert all(x not in str(calls) for x in [private,code,*keys.values(),"不显示的思考"])
            metrics["transition_panel_attempts"]=dict(local=2,ag=1,pc=1)
            return
        timing=await signal()
        assert timing.startswith("preview ") and len(calls)==prefix+1
        metrics["panel_callback_ms"]=int(timing.split()[-1])
        panel_resume.set()
        assert await signal()=="verified" and await asyncio.wait_for(proc.wait(),4)==0
        assert [(route,len(msg)) for route,msg in calls[prefix:]]==[
            ("qwen",2),("qwen",4),("ag",2),("qwen",2),("pc",2),("qwen",2)]
        assert all(x not in str(calls) for x in [private,code,*keys.values(),"不显示的思考"])
        metrics["panel_attempts"]=dict(qwen=4,ag=1,pc=1)
    if args.desktop_client:
        await panel(kit,"fast",model)
    await stop(cloud)
    if args.transition:
        stage=args.transition.resolve()
        manifest=json.loads((stage/"manifest.json").read_text())
        assert manifest["profile"]=="transition-ag" and not manifest["assets"]
        assert not (stage/"scripts/bian_init.py").exists()
        stage_python=stage/".venv/bin/python"
        stage_boot=stage/"server/bian_runtime.py"
        before=len(calls)
        local_port=port()
        primary=await endpoint("local",local_port)
        ag="\n[ag]"+text.split("\n[ag]")[1].split("\n[qwen]")[0]
        transition=base_config.replace('gateway_inference = "off"','gateway_inference = "transition_ag"')
        transition+=f'cloud_calls_per_day={ga}\nbudget_database="ag.db"\n'
        transition+=f'[llm]\nurl="http://127.0.0.1:{local_port}/v1"\nmodel="local"\ndisplay_name="test-0.5B"\n'
        cfg.write_text(transition+ag)
        assert subprocess.run([python,"-B",boot,cfg,"--check"],cwd=root,env=dict(env,**gateway_env),
                              capture_output=True,timeout=10).returncode==2
        assert b"existing loopback primary" in execute(stage_python,"-B",stage_boot,cfg,"--check",**gateway_env)
        cloud=await start(stage_python,"-B",stage_boot,cfg,**gateway_env)
        await until(ready)
        await login(p)
        await expect(loc("#model")).to_contain_text("test-0.5B")
        assert await loc("#onlineChoice").is_hidden()
        await tab("memory")
        await p.click("#restoreLocal")
        await expect(loc("#notes")).to_contain_text(private)
        await tab("home")
        await ask("附近散步怎么选路线","合成回复local","local")
        await approve("ag",stage)
        assert await loc("option[value='ag-start']").is_disabled()
        assert [k for k,_ in calls[before:]]==["local"]
        await ask("深入分析潮汐成因","合成回复ag","ag","ag-once")
        assert len(calls[-1][1])==2 and await loc("#onlineMode").input_value()==""
        await ask("再补充一点","合成回复local","local")
        assert len(calls[-1][1])==4 and "潮汐成因" not in str(calls[-1][1])
        await p.click("#remoteManage")
        await p.click("#accessDrop")
        await expect(loc("#accessHint")).to_contain_text("已撤销")
        await p.click("#accessClose")
        assert await loc("#onlineChoice").is_hidden()
        await ask("接着说呢","合成回复local","local")
        await expect(loc("#automatic")).to_be_visible(timeout=16000)
        await p.click("#automatic")
        await expect(loc("#localConsent")).to_be_visible()
        await p.click("#agree")
        await wait_for("电脑优先 · 已核对")
        await ask("哪种土适合兰花","合成回复pc","pc")
        await p.click("#automatic")
        await p.goto("about:blank")
        assert [k for k,_ in calls[before:]]==["local","ag","local","local","pc"]
        if args.desktop_client:
            await panel(stage,"transition","test-0.5B")
        rollback_index=len(calls)
        await stop(cloud)
        cfg.write_text(transition+ag.replace("enabled=true","enabled=false"))
        cloud=await start(stage_python,"-B",stage_boot,cfg,**gateway_env)
        await until(ready)
        await login(p)
        assert await loc("#remoteManage").is_hidden()
        await ask("夜晚能看到什么星星","合成回复local","local")
        await p.goto("about:blank")
        await stop(cloud)
        await primary.cleanup()
        assert [k for k,_ in calls[rollback_index:]]==["local"]
        assert all(x not in str(calls) for x in [private,code,*keys.values(),"不显示的思考"])
        metrics["transition_attempts"]=dict(local=4,ag=1,pc=1)
    cfg.write_text(base_config)
    check()
    cloud=await start(python,"-B",boot,cfg,**gateway_env)
    await until(ready)
    await login(p)
    await expect(loc("#model")).to_contain_text("未配置可用远端")
    await tab("memory")
    await p.click("#restoreLocal")
    await expect(loc("#notes")).to_contain_text(private)
    await tab("home")
    await ask("查看便签",private)
    await ask("潮汐是什么","网关未运行模型")
    assert owner()==initial and await p.evaluate("JSON.stringify(localStorage)")==copy
    assert not errors and len(calls)==sum(counts.values())+sum(
        sum(metrics.get(k,{}).values()) for k in ("panel_attempts","transition_attempts","transition_panel_attempts"))
    await ctx.close()
    print(json.dumps(dict(view="mobile" if mobile else "desktop",model_assets=0,old_calls=0,
                          old_configs_rejected=2,rollback_verified=True,locked_db_draft_preserved=True,
                          old_code_preserved=True,old_copy_preserved=True,other_page_allowed=False,
                          attempts=counts,pc_recovered=True,late_revoked=True,replays=0,leaks=0,
                          stream=args.stream,model=model,access_model_matched=True,first_fast_attempts=1,
                          **metrics)),flush=True)


async def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--gateway",type=Path,required=True)
    parser.add_argument("--caddy",type=Path,required=True)
    parser.add_argument("--stream",action="store_true",help="new IDs, visible streaming, smart choice and interruption")
    parser.add_argument("--desktop-client",type=Path,help="isolated build of tests/desktop_safety/Brake.csproj")
    parser.add_argument("--transition",type=Path,help="separately installed --transition-ag kit")
    args=parser.parse_args()
    if args.desktop_client and not args.stream:
        parser.error("--desktop-client requires --stream")
    for mobile in (False,True):
        with tempfile.TemporaryDirectory() as tmp:
            async with AsyncExitStack() as stack:
                await run(args,Path(tmp).resolve(),stack,mobile)


if __name__=="__main__":
    asyncio.run(main())
