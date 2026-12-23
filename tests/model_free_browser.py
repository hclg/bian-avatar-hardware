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
            if name=="pc":
                assert not req.headers.get("Authorization")
            else:
                assert req.headers.get("Authorization")=="Bearer "+keys[name]
                assert data["model"]==("Qwen/Qwen2.5-7B-Instruct" if name=="qwen" else "gemini-test")
                assert set(data)=={"messages","model","max_tokens","stream"}
            assert private not in str(data)
            question=data["messages"][-1]["content"]
            if "撤权测试" in question:
                held.set()
                await release.wait()
            if "等候测试" in question:
                await asyncio.sleep(1.6)
            if "限流测试" in question:
                raise web.HTTPTooManyRequests()
            if "断线测试" in question:
                raise web.HTTPServiceUnavailable()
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
    async def audit(route):
        r=route.request
        if not r.url.startswith(base) or private in str(r.post_data):
            errors.append("egress")
            return await route.abort()
        if legacy and r.url in old:
            return await route.fulfill(response=await route.fetch(),body=old[r.url])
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
        text+='model="Qwen/Qwen2.5-7B-Instruct"\n' if name=="qwen" else 'model="gemini-test"\n'
    cfg.write_text('qwen_calls_per_day=12\nqwen_budget_database="q.db"\ncloud_calls_per_day=3\nbudget_database="ag.db"\n'+text)
    check()
    cloud=await start(python,"-B",boot,cfg,**gateway_env)
    await until(ready)
    await login(p)
    await tab("memory")
    await p.click("#restoreLocal")
    await expect(loc("#notes")).to_contain_text(private)
    await tab("home")
    async def approve(provider):
        await p.click("#remoteManage")
        await p.select_option("#accessProvider",provider)
        await p.click("#accessCheck")
        await expect(loc("#accessTicket")).to_be_visible()
        request=root/(provider+".request")
        request.write_text(await p.input_value("#accessTicket"))
        execute(python,"-B",kit/"server/bian_remote.py","approve",cfg,"--provider",provider,
                "--request-file",request,"--verified-individual")
        await p.click("#accessCheck")
        await expect(loc("#accessHint")).to_contain_text("已获准")
        await p.click("#accessClose")
        assert await loc("#onlineMode").input_value()==""
    await approve("qwen")
    other=await ctx.new_page()
    await login(other)
    assert await other.locator("#onlineChoice").is_hidden()
    await other.close()
    await ask("为什么雪是白的","网关未运行模型")
    await ask("怎么整理花园","合成回复qwen","qwen","qwen-start")
    await ask("接着该做什么","合成回复qwen","qwen")
    assert [len(messages) for _,messages in calls]==[2,4]
    await p.select_option("#onlineMode","")
    await approve("ag")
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
    assert counts==dict(qwen=7,ag=2,pc=3)
    assert "合成回复qwen" not in await loc("#messages").text_content()
    await p.click("#remoteManage")
    await p.select_option("#accessProvider","ag")
    await p.click("#accessDrop")
    await expect(loc("#accessHint")).to_contain_text("已撤销")
    await p.goto("about:blank")
    await stop(cloud)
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
    assert not errors and len(calls)==sum(counts.values())
    await ctx.close()
    print(json.dumps(dict(view="mobile" if mobile else "desktop",model_assets=0,old_calls=0,
                          old_configs_rejected=2,rollback_verified=True,locked_db_draft_preserved=True,
                          old_code_preserved=True,old_copy_preserved=True,other_page_allowed=False,
                          attempts=counts,pc_recovered=True,late_revoked=True,replays=0,leaks=0)),flush=True)


async def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--gateway",type=Path,required=True)
    parser.add_argument("--caddy",type=Path,required=True)
    args=parser.parse_args()
    for mobile in (False,True):
        with tempfile.TemporaryDirectory() as tmp:
            async with AsyncExitStack() as stack:
                await run(args,Path(tmp).resolve(),stack,mobile)


if __name__=="__main__":
    asyncio.run(main())
