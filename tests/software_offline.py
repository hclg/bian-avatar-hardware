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

    async def model(role):
        number=port()
        key=secrets.token_hex(24)
        private=root/(role+".secret")
        private.write_text(key)
        argv=command(args.binary,args.model,small=True,key_file=private,port=number)
        await start(*argv,"--temp","0","--parallel","1","--threads","3")
        await until(lambda: healthy(f"http://127.0.0.1:{number}/health"))
        return number,key

    def prompts(tag):
        return f"这张卡片的编号是{tag}，请重复编号，只输出数字。","上一条消息中卡片的编号是什么？只输出数字。"

    # The PC is first. No gateway process, bridge, rover URL or robot env.
    pc_model,pc_key=await model("pc")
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
    tag=str(1000+secrets.randbelow(9000))
    native=await asyncio.create_subprocess_exec("dotnet",args.native,str(pc_port),"brain",*prompts(tag),
             cwd=root,env=dict(env,**pc_env),stdout=subprocess.PIPE)
    lines=(await asyncio.wait_for(native.communicate(),60))[0].decode().strip().splitlines()
    print(json.dumps(dict(native=lines,expected=tag),ensure_ascii=False),flush=True)
    assert native.returncode==0 and len(lines)==2 and all(tag in line for line in lines)
    async def local(message):
        async with http.post(pc_url+"/api/v4/local",headers={"Authorization":"Bearer "+pc_env["BIAN_DESKTOP_TOKEN"]},
                json=dict(message=message,event_id=secrets.token_hex(16))) as r:
            assert r.status==200
            return await r.json()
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
    cloud_model,cloud_key=await model("gateway")
    public,service=port(),port()
    origin=f"https://localhost:{public}"
    run(python(gateway),gateway/"scripts/bian_init.py","software","web","--origin",origin,
        "--model-port",str(cloud_model))
    cfg=root/"web/gateway.toml"
    configure(cfg,f"voice_port={service}\nbridge=true")
    link=secrets.token_urlsafe(32)
    await start(python(gateway),gateway/"server/bian_runtime.py",cfg,BIAN_LINK_TOKEN=link,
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
        await page.goto(origin+"/companion/")
        await page.fill("#token",auth["Authorization"][7:])
        await page.click("#loginForm button")
        await expect(page.locator("#robot")).to_have_text("未授权")
        await expect(page.locator("#stop")).to_be_disabled()
        clients.append((name,page,str((5000 if clients else 1000)+secrets.randbelow(4000))))
    assert clients[0][2]!=clients[1][2]
    for turn in (0,1):
        for name,page,tag in clients:
            await page.fill("#text",prompts(tag)[turn])
            await page.click("#ask")
            answer=page.locator("#messages div:not(.mine)").nth(turn+1)
            await expect(answer).to_be_visible()
            text=await answer.inner_text()
            print(json.dumps(dict(name=name,turn=turn,answer=text,expected=tag),ensure_ascii=False),flush=True)
            assert "云端 · 模型回答" in text and tag in text
            assert all(other not in text for who,_,other in clients if who!=name)
            if turn:
                await page.screenshot(path=args.screens/(name+".png"))
    print("PASS empty-install gateway, two isolated multi-turn browser sessions, no device or Hub",flush=True)
    pc.write_text(f'bridge_url="wss://localhost:{public}/bian/hub"\nsoftware_chat=true\n'+pc.read_text())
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
    run(python(gateway),gateway/"server/bian_owner.py","revoke",cfg,"--software")
    await api(status=401)
    for _,page,_ in clients:
        await expect(page.locator("#login")).to_be_visible(timeout=10000)
        await expect(page.locator("#messages")).to_be_empty()
    print("PASS explicit PC model, loss, new gateway question, reconnect, stale ticket, duplicate and revoke")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("gateway","hub","binary","model","native","chromium","screens","proxy","caddy"):
        parser.add_argument("--"+key,type=Path,required=True)
    async def run(args):
        with tempfile.TemporaryDirectory() as tmp:
            async with AsyncExitStack() as stack:
                await check(args,Path(tmp),stack)
    asyncio.run(run(parser.parse_args()))
