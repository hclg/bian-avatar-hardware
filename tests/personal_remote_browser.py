"""Disposable HTTPS gateway, Chrome and optional .NET client. No model or real account."""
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
from unittest.mock import patch

from aiohttp import web
from playwright.async_api import async_playwright, expect
from software_offline import port

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"server"))
import bian_owner
import bian_providers
import bian_runtime


async def run(args,root,stack,profile):
    transition = profile=="transition_ag"
    host = port()
    origin = f"https://localhost:{host}"
    base = origin+"/companion/"
    pem = root/"cert.pem"
    key = root/"tls.key"
    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1",
                    "-subj","/CN=localhost","-addext","subjectAltName=DNS:localhost,IP:127.0.0.1",
                    "-keyout",key,"-out",pem],check=True,stderr=subprocess.DEVNULL)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(pem,key)
    trust = ssl.create_default_context(cafile=str(pem))
    stack.enter_context(patch.dict(os.environ,CREDENTIALS_DIRECTORY=str(root)))
    calls,errors,requests = [],[],[]
    private = "合成便签"+secrets.token_hex(6)
    endpoints = {}
    creds = {}

    async def listen(app,number,context):
        runner = web.AppRunner(app,access_log=None,shutdown_timeout=.5)
        await runner.setup()
        stack.push_async_callback(runner.cleanup)
        await web.TCPSite(runner,"127.0.0.1",number,ssl_context=context).start()
        return runner

    async def mock(provider):
        async def respond(req):
            data = await req.json()
            messages = data["messages"]
            calls.append((provider,messages))
            if provider=="local":
                assert "Authorization" not in req.headers
                return web.json_response(dict(choices=[dict(message=dict(role="assistant",content="旧回环回答"),finish_reason="stop")]))
            assert req.headers["Authorization"]=="Bearer "+creds[provider]
            assert data["stream"] and data["model"]==cfg[provider]["model"]
            if provider=="qwen":
                assert data["enable_thinking"] is False
            if messages[-1]["content"]=="限流测试":
                raise web.HTTPTooManyRequests()
            stream = web.StreamResponse(headers={"Content-Type":"text/event-stream"})
            await stream.prepare(req)
            for delta,finish in ((dict(reasoning_content="隐藏推理"),None),
                                 (dict(content="模拟回答"+provider),None),(dict(content="结束"),"stop")):
                frame = dict(choices=[dict(delta=delta,finish_reason=finish)])
                await stream.write(("data: "+json.dumps(frame)+"\n\n").encode())
            await stream.write(b"data: [DONE]\n\n")
            return stream
        app = web.Application()
        app.router.add_post("/v1/chat/completions",respond)
        number = port()
        scheme = "http" if provider=="local" else "https"
        endpoints[provider] = f"{scheme}://127.0.0.1:{number}/v1"
        return await listen(app,number,None if provider=="local" else tls)

    transport = bian_providers.request
    async def loopback(item,path,**kwargs):
        assert item["url"] in endpoints.values()
        if item.get("cloud"):
            kwargs["ssl"] = trust
        return await transport(item,path,**kwargs)
    stack.enter_context(patch.object(bian_providers,"request",loopback))
    config = root/"gateway.toml"
    settings = f'''role="gateway"
software_only=true
software_owner=true
owner_origin="{origin}"
owner_database="{root}/owner.sqlite"
gateway_inference="{profile}"
cloud_calls_per_day=20
budget_database="{root}/ag.sqlite"
'''
    if transition:
        local = await mock("local")
        settings += f'''[llm]
model="local"
display_name="Qwen2.5 0.5B"
url="{endpoints['local']}"
'''
    else:
        settings += f'qwen_calls_per_day=20\nqwen_budget_database="{root}/qwen.sqlite"\n'
    for provider in (["ag"] if transition else ["ag","qwen"]):
        await mock(provider)
        credential = "BIAN_"+provider.upper()+"_KEY"
        creds[provider] = secrets.token_urlsafe(32)
        (root/credential).write_text(creds[provider])
        (root/credential).chmod(0o400)
        model = "gemini-test" if provider=="ag" else "Qwen/Qwen3-8B"
        settings += f'''[{provider}]
enabled=true
cloud=true
url="{endpoints[provider]}"
model="{model}"
credential="{credential}"
max_tokens=256
stream=true
'''
    config.write_text(settings)
    cfg = tomllib.loads(settings)
    db = root/"owner.sqlite"
    db.touch()
    bian_owner.provision(cfg,output=root/"code",software=True,permanent=True)
    code = (root/"code").read_text().strip()
    def rows():
        with closing(sqlite3.connect(db)) as conn:
            return [conn.execute("SELECT * FROM "+table).fetchall() for table in ("owner","permanent_owner")]
    before = rows()
    gateway = bian_runtime.check(cfg)
    await listen(gateway.application("voice"),host,tls)
    def admin(action,provider="ag",*options,accepted=True):
        proc = subprocess.run([sys.executable,"-B",ROOT/"server/bian_remote.py",action,config,
                               "--provider",provider,*options],capture_output=True,timeout=10)
        assert (proc.returncode==0)==accepted
        assert not any(x.encode() in proc.stdout+proc.stderr for x in [code,*creds.values()])
    admin("owner-enable",accepted=False)
    driver = await stack.enter_async_context(async_playwright())
    browser = await driver.chromium.launch(executable_path=os.environ["CHROME"],headless=True,args=[
        "--no-proxy-server","--disable-background-networking","--disable-component-update",
        "--host-resolver-rules=MAP localhost 127.0.0.1, MAP * ~NOTFOUND"])
    stack.push_async_callback(browser.close)
    context = await browser.new_context(ignore_https_errors=True,is_mobile=not transition,has_touch=not transition,
        viewport=dict(width=1360,height=900) if transition else dict(width=390,height=844))
    before_dispatch = []
    async def audit(route):
        req = route.request
        if not req.url.startswith(base) or private in str(req.post_data):
            errors.append("unexpected egress")
            return await route.abort()
        if req.url==base+"api":
            requests.append(req.post_data_json["op"])
            if requests[-1]=="chat" and before_dispatch:
                before_dispatch.pop()()
        await route.continue_()
    await context.route("**/*",audit)
    page = await context.new_page()
    page.on("pageerror",lambda exc:errors.append(type(exc).__name__))
    loc = page.locator
    mode = loc("#onlineMode")
    async def login(p):
        await p.goto(base)
        await p.fill("#token",code)
        await p.press("#token","Enter")
        await expect(p.locator("#panel")).to_be_visible()
        await expect(p.locator("#onlineMode")).to_have_value("")
    async def ask(prompt,expected,provider=None,count=None):
        n = len(calls)
        await page.fill("#text",prompt)
        await page.press("#text","Enter")
        await expect(loc("#messages>div:last-child")).to_contain_text(expected)
        await expect(loc("#waiting")).to_be_hidden()
        assert len(calls)==n+int(provider is not None)
        if provider:
            assert calls[-1][0]==provider and len(calls[-1][1])==count
        assert await page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    async def shot(name):
        if args.screens:
            args.screens.mkdir(parents=True,exist_ok=True)
            await page.screenshot(path=args.screens/f"{profile}-{name}.png")

    await login(page)
    await expect(loc("#onlineChoice")).to_be_hidden()
    await page.click('[data-page="memory"]')
    await page.fill("#memo",private)
    await page.click("#jot button")
    await page.click("#saveLocal")
    await expect(loc("#storageStatus")).to_contain_text("已加密")
    saved = await page.evaluate("JSON.stringify(localStorage)")
    assert private not in saved
    await page.click('[data-page="home"]')
    await page.click("#remoteManage")
    await page.select_option("#accessProvider","ag")
    await page.click("#accessCheck")
    await expect(loc("#accessTicket")).to_be_visible()
    ticket = root/"request"
    ticket.write_text(await page.input_value("#accessTicket"))
    await page.click("#accessClose")
    admin("approve","ag","--request-file",ticket,"--verified-individual")
    if not transition:
        await page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    await expect(mode).to_be_visible(timeout=7500)
    await mode.select_option("ag-once")
    await page.fill("#text","草稿保留")
    await page.click(".chips button:last-child")
    await expect(loc("#messages>div:last-child")).to_contain_text("本地规则")
    await expect(mode).to_have_value("ag-once")
    await expect(loc("#text")).to_have_value("草稿保留")
    assert not calls
    def expire():
        with closing(sqlite3.connect(db)) as conn,conn:
            conn.execute("UPDATE remote_pages SET until=1")
    before_dispatch.append(expire)
    await ask("到期问题","未派发")
    await expect(loc("#text")).to_have_value("到期问题")
    await expect(mode).to_have_value("expired")
    await expect(loc("#ask")).to_be_disabled()
    await expect(loc("#messages")).to_contain_text("到期问题")
    await shot("expired")
    admin("owner-enable","ag","--verified-individual")
    if not transition:
        admin("owner-enable","qwen","--verified-individual")
    await login(page)
    await expect(mode).to_be_visible()
    checks = requests.count("access")
    await page.click('[data-page="memory"]')
    await page.click("#restoreLocal")
    await expect(loc("#notes")).to_contain_text(private)
    await page.click('[data-page="home"]')
    if transition:
        await ask("旧回环问题","旧回环回答","local",2)
        await local.cleanup()
    else:
        await ask("没有默认外发","网关未运行模型")
    await mode.select_option("ag-start")
    await ask("比较两种整理思路","模拟回答ag","ag",2)
    await expect(loc("#messages>div:last-child")).to_contain_text("gemini-test")
    await ask("你能做什么","本地规则")
    await ask("再说说第二种","模拟回答ag","ag",4)
    await expect(mode).to_have_value("ag-start")
    await shot("gemini")
    await ask("我的密码是测试","未外发")
    await ask("限流测试","上游限流","ag",6)
    await ask("再补充一点","模拟回答ag","ag",6)
    assert "限流测试" not in str(calls[-1])
    if not transition:
        await mode.select_option("qwen-start")
        await ask("怎么收纳玩具","模拟回答qwen","qwen",2)
        await expect(loc("#messages>div:last-child")).to_contain_text("Qwen/Qwen3-8B")
        await ask("换一个思路","模拟回答qwen","qwen",4)
        await shot("qwen")
        await mode.select_option("ag-start")
        await ask("还有哪些方式","模拟回答ag","ag",2)
    other = await context.new_page()
    await login(other)
    await expect(other.locator("#onlineMode")).to_be_visible()
    await other.close()
    await login(page)
    await mode.select_option("ag-start")
    await ask("重新登录","模拟回答ag","ag",2)
    before_dispatch.append(lambda:admin("owner-disable"))
    await ask("已撤销问题","未派发")
    await expect(loc("#text")).to_have_value("已撤销问题")
    await expect(loc("#ask")).to_be_disabled()
    await expect(loc("#messages")).not_to_contain_text("模拟回答ag")
    assert requests.count("access")==checks
    assert saved==await page.evaluate("JSON.stringify(localStorage)")
    await page.close()
    print(profile,"Chrome",browser.version,"calls",[(p,len(m)) for p,m in calls],"owner access polls=0")
    if args.native:
        admin("owner-enable","ag","--verified-individual")
        n = len(calls)
        proc = await asyncio.create_subprocess_exec("dotnet",args.native.resolve(),str(host),"personal",profile,"check",
            cwd=root,stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE)
        try:
            proc.stdin.write((code+"\n").encode())
            assert await asyncio.wait_for(proc.stdout.readline(),15)==b"revoke\n"
            admin("owner-disable")
            proc.stdin.write(b"revoked\n")
            assert await asyncio.wait_for(proc.stdout.readline(),10)==b"verified\n"
            assert await proc.wait()==0
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        native = [(p,len(m)) for p,m in calls[n:]]
        assert native==[("ag",2),("ag",4),("ag",4)]+([] if transition else [("qwen",2),("qwen",4)])
        print(profile,".NET OwnerClient calls",native)
    assert not errors and rows()==before
    assert all(s not in str(calls) for s in [private,code,"隐藏推理","我的密码","你能做什么",*creds.values()])
    assert "旧回环" not in str([m for p,m in calls if p!="local"])


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screens",type=Path)
    parser.add_argument("--native",type=Path)
    args = parser.parse_args()
    for profile in ("transition_ag","off"):
        with tempfile.TemporaryDirectory() as tmp:
            async with AsyncExitStack() as stack:
                await run(args,Path(tmp).resolve(),stack,profile)


if __name__=="__main__":
    asyncio.run(main())
