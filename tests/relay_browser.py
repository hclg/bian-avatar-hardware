"""Real Qwen + browser + disposable loopback TLS relay. Never address a live service."""
import argparse
import asyncio
from contextlib import AsyncExitStack
import json
import os
from pathlib import Path
import secrets
import ssl
import subprocess
import tempfile
from unittest.mock import patch

from aiohttp import web
from playwright.async_api import expect
from chat_browser import port, provision, test
import bian_providers


class Relay:
    def __init__(self,root,stream):
        self.root=root
        self.stream=stream
        self.remote=[]
        self.local=[]
        self.case="ok"
        self.started=asyncio.Event()
        self.release=asyncio.Event()
        self.done=asyncio.Event()
        self.private=secrets.token_hex(6)
        self.credential=secrets.token_urlsafe(32)
        self.visible="可见文字"*150
        self.reasoning="内部推理"+secrets.token_hex(5)
        self.codes=[]

    def configure(self,cfg):
        cfg["llm"]["display_name"]="Qwen2.5 0.5B"
        cfg.update(cloud_calls_per_day=50,budget_database=str(self.root/"budget"),
                   journal=str(self.root/"meter"),ag=dict(enabled=True,cloud=True,url=self.url,
                       credential="BIAN_AG_KEY",model="synthetic",stream=self.stream,max_tokens=256,
                       task_mode=True,local_on_limit=True))

    async def ready(self,stack,proc,http,url,key):
        secret=self.root/"BIAN_AG_KEY"
        secret.write_text(self.credential)
        secret.chmod(0o600)
        stack.enter_context(patch.dict(os.environ,CREDENTIALS_DIRECTORY=str(self.root)))
        pem=self.root/"ca.pem"
        certkey=self.root/"tls.key"
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1",
                        "-subj","/CN=localhost","-addext","subjectAltName=IP:127.0.0.1",
                        "-keyout",str(certkey),"-out",str(pem)],check=True,stderr=subprocess.DEVNULL)
        server=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        server.load_cert_chain(pem,certkey)
        client=ssl.create_default_context(cafile=str(pem))
        app=web.Application()
        app.router.add_post("/v1/chat/completions",self.respond)
        runner=web.AppRunner(app,access_log=None,shutdown_timeout=.5)
        await runner.setup()
        stack.push_async_callback(runner.cleanup)
        number=port()
        await web.TCPSite(runner,"127.0.0.1",number,ssl_context=server).start()
        self.url=f"https://127.0.0.1:{number}/v1"
        request=bian_providers.request
        async def loopback(cfg,path,**kwargs):
            if cfg.get("cloud"):
                assert cfg["url"]==self.url
                kwargs["ssl"]=client
            else:
                assert cfg["url"].startswith("http://127.0.0.1:")
            return await request(cfg,path,**kwargs)
        stack.enter_context(patch.object(bian_providers,"request",loopback))

    async def respond(self,request):
        assert request.headers["Authorization"]=="Bearer "+self.credential
        data=await request.json()
        self.remote.append(data)
        assert data["stream"] is self.stream and data["model"]=="synthetic"
        assert data["max_tokens"]==256 and "tools" not in data
        assert all(m.keys()=={"role","content"} for m in data["messages"])
        case=self.case
        if case=="hold":
            self.started.set()
            await self.release.wait()
            self.done.set()
        if case=="auth":
            return web.Response(status=401,text=self.credential)
        if case=="redirect":
            return web.Response(status=307,headers={"Location":self.url+"/chat/completions"})
        finish="length" if case in ("partial","empty") else "stop"
        text={"partial":self.visible,"empty":"","hold":"迟到答复","action":"我已执行操作"}.get(case,"合成回答")
        count=384 if finish=="length" else 211
        prompt=322 if finish=="length" else 312
        usage=dict(prompt_tokens=prompt,completion_tokens=count,total_tokens=count+prompt,
                   completion_tokens_details=dict(reasoning_tokens=384 if case=="empty" else 183))
        if not self.stream:
            return web.json_response(dict(choices=[dict(message=dict(role="assistant",content=text,
                reasoning_content=self.reasoning),finish_reason=finish)],usage=usage))
        assert data["stream_options"]==dict(include_usage=True)
        response=web.StreamResponse(headers={"Content-Type":"text/event-stream"})
        await response.prepare(request)
        async def emit(frame):
            body=("data: "+json.dumps(frame,ensure_ascii=False)+"\n\n").encode()
            await response.write(body[:9])
            await response.write(body[9:])
        for delta in (dict(role="assistant",reasoning_content=self.reasoning),dict(content=text[:2]),dict(content=text[2:])):
            await emit(dict(choices=[dict(delta=delta,index=0,finish_reason=None)]))
        await emit(dict(choices=[dict(delta={},index=0,finish_reason=finish)]))
        await emit(dict(choices=[],usage=usage))
        if case!="disconnect":
            await response.write(b"data: [DONE]\n\n")
        return response

    def before(self,console,data):
        assert "history" not in data and self.credential not in str(data)
        self.console=console

    def inference(self,messages,answer):
        self.local.append(messages)

    def after(self,console,result):
        assert self.reasoning not in str(result) and self.credential not in str(result)

    async def run(self,browser,base,code,cfg,root,calls):
        mobile=self.stream
        ctx=await browser.new_context(ignore_https_errors=True,is_mobile=mobile,has_touch=mobile,
                                      viewport=dict(width=390,height=844) if mobile else dict(width=1360,height=900))
        await ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
        page=await ctx.new_page()
        errors=[]
        page.on("pageerror",lambda e:errors.append(type(e).__name__))
        await page.goto(base)
        loc=page.locator
        mode=loc("#onlineMode")
        async def login(value):
            self.codes.append(value)
            await page.fill("#token",value)
            await page.press("#token","Enter")
            await expect(loc("#panel")).to_be_visible()
        async def ask(question,choice=None,case="ok",external=0):
            self.case=case
            n=len(self.remote)
            if choice is not None:
                await mode.select_option(choice)
            await page.fill("#text",question)
            if n%2:
                await page.press("#text","Enter")
            else:
                await page.click("#ask")
            await expect(loc("#ask")).to_be_enabled(timeout=39000)
            assert len(self.remote)==n+external
            assert await page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            return await loc("#messages>div:last-child").inner_text()
        await login(code)
        await expect(mode).to_be_hidden()
        # The storage slot is bound to both this origin and this software code.
        # Only synthetic entries in a new browser context. Never export the copy.
        async def copies():
            return await page.evaluate("""() => Object.fromEntries(Object.entries(localStorage)
                .filter(([name])=>name.startsWith('bian.book.')))""")
        assert "本页工具" in await ask("添加便签：旧码便签"+self.private)
        assert "本页工具" in await ask("添加待办：旧码待办"+self.private)
        await page.click('[data-page="memory"]')
        await page.click("#saveLocal")
        await expect(loc("#storageStatus")).to_contain_text("已加密")
        old_copy=await copies()
        assert len(old_copy)==1 and self.private not in str(old_copy)
        await page.reload()
        await login(code)
        await page.click('[data-page="memory"]')
        await expect(loc("#restoreLocal")).to_be_enabled()
        await page.click("#restoreLocal")
        await expect(loc("#storageStatus")).to_contain_text("已恢复")
        for selector in ("#notes","#queue"):
            assert self.private in await loc(selector).text_content()
        await page.click('[data-page="home"]')
        await page.evaluate("""() => {
            window.writeNormally=Storage.prototype.setItem;
            Storage.prototype.setItem=()=>{throw new DOMException("quota","QuotaExceededError")};
        }""")
        assert "保存失败" in await ask("添加便签：切换前临时项"+self.private)
        assert await loc("#notes li").count()==2 and await copies()==old_copy
        await page.evaluate("() => {Storage.prototype.setItem=window.writeNormally}")
        new=root/"new"
        async with page.expect_response(lambda r:r.url==base+"api" and r.status==401, timeout=10000):
            provision(cfg,output=new,software=True,online=True)
        await expect(loc("#login")).to_be_visible()
        assert await loc("#notes li,#queue li").count()==0
        await page.fill("#token",code)
        async with page.expect_response(lambda r:r.url==base+"api" and r.status==401):
            await page.press("#token","Enter")
        await expect(loc("#loginNote")).to_contain_text("无效")
        await login(new.read_text().strip())
        await expect(mode).to_be_visible()
        assert await mode.input_value()==""
        await expect(loc("#storageStatus")).to_contain_text("尚未保存")
        await expect(loc("#restoreLocal")).to_be_disabled()
        assert await loc("#notes li,#queue li").count()==0 and await copies()==old_copy
        assert not self.local and not self.remote
        assert "Qwen2.5 0.5B" in await ask("小雨天适合散步吗")
        assert "日常问答" in await ask("想聊聊晚风","task")
        assert "联网 Gemini" in await ask("怎么给薄荷浇水","task",external=1)
        assert "会话事实" in await ask("背包的颜色是紫色。","once")
        assert "本页工具" in await ask("帮我记一条便签，"+self.private,"once")
        assert await loc("#notes li").count()==1
        assert "合成回答" in await ask("第一段普通问题","start",external=1)
        assert len(self.remote[-1]["messages"])==2
        assert "已改为" in await ask("把便签改成新标记"+self.private)
        assert "已添加" in await ask("添加待办：取书"+self.private)
        assert "已添加" in await ask("添加待办：还伞"+self.private)
        assert "第几条" in await ask("取消待办")
        assert "列表未更改" in await ask("算了")
        assert "已移除" in await ask("取消第二条待办")
        await page.click('[data-page="memory"]')
        await page.click("#saveLocal")
        await expect(loc("#storageStatus")).to_contain_text("已加密")
        both=await copies()
        assert len(both)==2 and old_copy.items()<=both.items()
        await page.click('[data-page="home"]')
        await page.evaluate("""() => {
            window.writeNormally=Storage.prototype.setItem;
            Storage.prototype.setItem=()=>{throw new DOMException("quota","QuotaExceededError")};
        }""")
        failed="添加待办：修窗"+self.private
        assert "保存失败" in await ask(failed)
        await loc("#messages .recover").last.click()
        assert await page.input_value("#text")==failed
        await page.press("#text","Enter")
        await expect(loc("#voiceNote")).to_contain_text("未重复执行")
        assert await loc("#queue li").count()==2
        await page.evaluate("() => {Storage.prototype.setItem=window.writeNormally}")
        assert "合成回答" in await ask("再问一句",external=1)
        assert [m["content"] for m in self.remote[-1]["messages"][1:]]==["第一段普通问题","合成回答","再问一句"]
        await mode.select_option("")
        assert "合成回答" in await ask("单独的问题","once",external=1)
        assert len(self.remote[-1]["messages"])==2
        partial=await ask("说得更详细","start","partial",1)
        assert self.visible in partial and "未完" in partial and await mode.input_value()==""
        assert "未返回可用" in await ask("请继续","once","empty",1)
        assert "鉴权失败" in await ask("想听故事","once","auth",1)
        assert "未重试" in await ask("说个笑话","once","redirect",1)
        assert "未获得工具回执" in await ask("聊一会儿","once","action",1)
        if self.stream:
            assert "未返回可用" in await ask("听听音乐","once","disconnect",1)
        self.case="hold"
        await mode.select_option("start")
        await page.fill("#text","等待中的问题")
        await page.press("#text","Enter")
        await asyncio.wait_for(self.started.wait(),3)
        await page.fill("#text","草稿标志")
        await page.press("#text","Enter")
        await expect(loc("#progress")).to_contain_text("未排队")
        await page.click("#endWait")
        assert await mode.input_value()=="" and await page.input_value("#text")=="草稿标志"
        self.release.set()
        await asyncio.wait_for(self.done.wait(),3)
        async with asyncio.timeout(3):
            while self.console.busy:
                await asyncio.sleep(.01)
        assert "合成回答" in await ask("全新的开始","start",external=1)
        assert len(self.remote[-1]["messages"])==2
        assert "迟到答复" not in await loc("#messages").inner_text()
        await page.click('[data-page="settings"]')
        await page.click("#logout")
        await login(new.read_text().strip())
        assert await mode.input_value()==""
        assert "合成回答" in await ask("重新开始","once",external=1)
        assert len(self.remote[-1]["messages"])==2
        await self.console.g.meter.drain()
        log=(root/"meter").read_text()
        for marker in (self.credential,self.reasoning,*self.codes,self.private,"草稿标志","紫色","本页工具"):
            assert marker not in str(self.remote)+str(self.local)+log
        assert "小雨天" not in str(self.remote) and "合成回答" not in str(self.local)
        assert self.credential not in await page.content() and not errors
        attempts=[e for row in log.splitlines() for e in json.loads(row)["attempts"].values() if e.get("budget")]
        assert len(attempts)==len(self.remote) and all(e["cost"] is None for e in attempts)
        assert any(e["units"].get("output")==211 and e["reasoning"]==183 for e in attempts)
        assert any(e["units"].get("output")==384 and e["reasoning"]==384 for e in attempts)
        print(json.dumps(dict(view="mobile" if mobile else "desktop",upstream_sse=mobile,
            old_restored=True,rotated_http=401,unsaved_cleared=True,new_restore=False,old_copy_unchanged=True,
            page_stream=False,mock_calls=len(self.remote),local_qwen_calls=len(self.local),
            budget_slots=len(attempts),partial_chars=len(self.visible),leaks=0,errors=len(errors))))
        await ctx.close()


async def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("output",type=Path)
    parser.add_argument("--sse",action="store_true")
    args=parser.parse_args()
    args.native=args.long=args.before=False
    args.output.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(dir=args.output) as tmp:
        async with AsyncExitStack() as stack:
            await test(stack,Path(tmp).resolve(),args,Relay(Path(tmp).resolve(),args.sse))


if __name__=="__main__":
    asyncio.run(main())
