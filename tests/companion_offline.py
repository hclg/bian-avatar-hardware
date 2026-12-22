"""Gateway host kit + Hub host kit, synthetic accounts only, temporary TLS on loopback."""
import argparse
import asyncio
from collections import Counter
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
from aiohttp.test_utils import TestServer

sys.path.insert(0,str(Path(__file__).resolve().parent))
from proxy_offline import check, child, ROOT
from bian_media import Codec, wav
from bian_identity import enroll


def expect(condition, stage):
    if not condition:
        raise ValueError("failed stage: "+stage)


class Exercise:
    def __init__(self,args):
        self.args=args
        self.count=Counter()
        self.late=asyncio.Event()
        self.hold=False
        self.delay=False

    def provision(self,action):
        cmd=[sys.executable,"-B",ROOT/"server/bian_owner.py",action,"gateway.toml",
             "--device",self.row["device"],"--client",self.row["client"]]
        if action=="grant":
            cmd.extend(("--output","code"))
        subprocess.run(cmd,cwd=self.root,env=dict(self.env,BIAN_DEVICE_ID=self.row["device"],
                       BIAN_CLIENT_ID=self.row["client"]),check=True,timeout=8,stdout=subprocess.DEVNULL)

    async def prepare(self,stack,root,env,domain,row,link,token):
        self.root,self.env,self.row,self.stack,self.link=root,env,row,stack,link
        self.board_auth={"Device-Id":row["device"],"Client-Id":row["client"],"Authorization":"Bearer "+token}
        self.desktop=secrets.token_urlsafe(32)

        async def fake_tts(request):
            self.count["tts"]+=1
            seconds=1 if self.count["tts"]==1 else 3
            return web.Response(body=wav(b"\x41\x01"*24000*seconds,24000))

        async def fake_model(request):
            self.count["model"]+=1
            expect(len((await request.json())["messages"])==2,"no private history")
            if self.hold:
                await self.late.wait()
            return web.json_response(dict(choices=[dict(message=dict(content="本机文字样本"))],
                                          usage=dict(prompt_tokens=8,completion_tokens=2)))

        app=web.Application()
        app.router.add_post("/audio/speech",fake_tts)
        app.router.add_post("/chat/completions",fake_model)
        sink=await stack.enter_async_context(TestServer(app,host="127.0.0.1"))
        self.local=str(sink.make_url("/")).rstrip("/")
        with (root/"gateway.toml").open("a") as f:
            f.write(f'owner_origin="https://{domain}"\nowner_database="grants.db"\n'
                    f'journal="gateway.jsonl"\n[tts]\nurl="{self.local}"\nmodel="fixture"\nvoice="fixture"\n')
        self.provision("grant")
        self.auth={"Origin":f"https://{domain}", "Authorization":"Bearer "+(root/"code").read_text().strip()}

    async def client(self,op="state",*,expected=200,**fields):
        async with self.http.post(self.base+"/companion/api",headers=self.auth,
                                  json=dict(op=op,**fields)) as response:
            expect(response.status==expected,op+" http "+str(response.status))
            if expected==200:
                return await response.json()

    async def wait(self,predicate):
        async with asyncio.timeout(7):
            while True:
                state=await self.client()
                if predicate(state):
                    return state
                await asyncio.sleep(.035)

    async def actions(self,op,**fields):
        event=dict(id=secrets.token_hex(16),view=(await self.client())["view"],**fields)
        result=await self.client(op,**event)
        await self.client(op,expected=409,**event)
        self.count["duplicates_rejected"]+=1
        return result

    async def board(self):
        ws=await self.http.ws_connect(self.row["ws"],headers=self.board_auth)
        await ws.send_json(dict(type="hello",transport="websocket",features=dict(mcp=True),
            manual="stop-v1",uplink="button-half-v1",
            audio_params=dict(format="opus",sample_rate=16000,channels=1,frame_duration=60)))
        hello=await ws.receive_json(timeout=2)
        sid=hello["session_id"]
        expect(hello["manual"]=="stop-v1","only stop")
        codec=Codec(str(self.args.opus),60,device=True)

        async def reader():
            try:
                async for frame in ws:
                    if frame.type==aiohttp.WSMsgType.BINARY:
                        expect(codec.decode(frame.data),"Opus downstream")
                        self.count["frames"]+=1
                        continue
                    if frame.type!=aiohttp.WSMsgType.TEXT:
                        break
                    msg=frame.json()
                    expect(msg["session_id"]==sid,"cross-session message")
                    if msg["type"]=="mcp":
                        payload=msg["payload"]
                        if payload["method"]=="initialize":
                            reply=dict(protocolVersion="2024-11-05")
                        elif payload["method"]=="tools/list":
                            reply=dict(tools=[dict(name="self.get_device_status")])
                        else:
                            expect(payload["method"]=="tools/call" and payload["params"]==
                                   dict(name="self.get_device_status",arguments={}),"unexpected tool")
                            self.count["reads"]+=1
                            doc=dict(audio_speaker=dict(volume=36),network=dict(ssid="private-test"))
                            reply=dict(content=[dict(type="text",text=json.dumps(doc))])
                        await ws.send_json(dict(type="mcp",session_id=sid,payload=dict(jsonrpc="2.0",
                                           id=payload["id"],result=reply)))
                    elif msg["type"]=="manual":
                        expect(msg["op"]=="stop" and not msg["action"],"forbidden movement")
                        self.count["stop"]+=1
                        if self.delay:
                            await asyncio.sleep(.35)
                        await ws.send_json(dict(type="manual_ack",session_id=sid,seq=msg["seq"],
                                                ok=True,fence=self.count["stop"],left=0,right=0))
                    else:
                        expect(msg["type"]=="tts","unexpected WS message")
                        self.count["tts_"+msg["state"]]+=1
            finally:
                codec.close()
        job=asyncio.create_task(reader())
        async def close():
            await ws.close()
            await asyncio.wait_for(job,2)
        self.stack.push_async_callback(close)
        await self.wait(lambda s:s["device"] and s["reads"])
        return ws,job

    async def boot_pc(self,old=None):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port=sock.getsockname()[1]
        self.desk=f"http://127.0.0.1:{port}/api/v4/"
        hub=old or self.args.hub
        python=hub/".venv"/("Scripts/python.exe" if os.name=="nt" else "bin/python")
        (self.root/"hub.toml").write_text(
            f'role="hub"\nhub_port={port}\nbridge_url="{self.base.replace("https:","wss:")}/bian/hub"\n'
            'database="hub.db"\njournal="hub.jsonl"\n'
            + ("" if old else "owner_chat=true\n") + f'[llm]\nurl="{self.local}"\nmodel="fixture"\n')
        self.pc=await child(self.stack,self.root,dict(self.env,BIAN_LINK_TOKEN=self.link,
            BIAN_DESKTOP_TOKEN=self.desktop,SSL_CERT_FILE=str(self.root/"test.pem")),python,
            "-B",hub/"server/bian_runtime.py","hub.toml")
        if old:
            return await self.wait(lambda s:s["computer"]=="unknown")
        return await self.wait(lambda s:s["computer"] in ("paired","unpaired"))

    async def kill_pc(self):
        self.pc.kill()
        await asyncio.wait_for(self.pc.wait(),4)
        await self.wait(lambda s:s["computer"]=="offline")

    async def browser(self,mode):
        public=self.base
        if self.args.browser_python:
            cmd=[self.args.browser_python,"-B",ROOT/"tests/companion_browser.py",public,
                 self.root/"code",self.args.chromium,self.args.screens/mode,mode]
            previous=self.count.copy()
            browser=await asyncio.create_subprocess_exec(*cmd,env=self.env,cwd=self.root)
            try:
                expect(await asyncio.wait_for(browser.wait(),55)==0,"headless browser")
            finally:
                if browser.returncode is None:
                    browser.kill()
                    await browser.wait()
            if mode=="paired":
                expect(self.count["model"]==previous["model"]+2,"PC opt-in, exactly one per browser")
                expect(self.count["stop"]==previous["stop"],"no remote actuation")
                print("PASS: two explicit Windows questions, no tools",flush=True)
                return
            for field in ("stop","reads","tts"):
                expect(self.count[field]==previous[field]+2,"browser "+field+" count")
            expect(self.count["tts_stop"]==previous["tts_stop"]+2,"both playback cuts on wire")
            expect(self.count["frames"]-previous["frames"]<100,"interrupted audio streams")
            print("PASS: desktop and mobile browser",flush=True)

    async def exercise(self,http,public,direct):
        self.http,self.base=http,public
        for path in ("/app/","/api/rover/status","/health","/ready","/api/v4/state","/bian/uplink","/companion/grants.db"):
            async with http.get(public+path) as r:
                expect(r.status==404,"private routes")
        async with http.get(direct+"/ready") as r:
            expect(r.status==200 and not (await r.json())["bridge"],"cold readiness")
        async with http.post(public+"/companion/api",headers=dict(self.auth,
                             Authorization=self.board_auth["Authorization"]),json=dict(op="state")) as r:
            expect(r.status==401,"no device key as owner")
        before=await self.client()
        expect(not before["device"] and before["computer"]=="offline","cold")
        expect((await self.actions("chat",text="你好"))["outcome"]=="replied","cold greeting")
        expect((await self.actions("speak",text="合成样本"))["outcome"]=="unavailable","no queue")
        ws,reader=await self.board()
        expect((await self.actions("volume"))["message"]=="音量36。","cold read")
        expect((await self.actions("battery"))["outcome"]=="unavailable","no battery")
        expect((await self.actions("speak",text="合成样本"))["outcome"]=="accepted","send audio")
        expect(self.count["tts_start"]==1 and self.count["frames"]>0 and self.count["tts_stop"]==1,
               "one actual audio stream")
        expect((await self.actions("stop"))["outcome"]=="accepted","brake receipt")
        self.delay=True
        expect((await self.actions("stop"))["outcome"]=="unknown","late receipt")
        self.delay=False
        await asyncio.sleep(.15)
        expect(self.count["stop"]==2,"no brake replay")
        print(json.dumps({"cold":dict(self.count)}),flush=True)

        if self.args.previous_hub:
            legacy=await self.boot_pc(self.args.previous_hub)
            expect(not legacy["windows"],"prior Hub is not consent")
            expect((await self.actions("chat",text="描述白云",windows="0"*64))["outcome"]=="denied",
                   "mixed version")
            await self.kill_pc()
            expect(not self.count["model"],"no previous Hub calls")
            print("PASS: previous Hub denied",flush=True)
        state=await self.boot_pc()
        expect(not state["windows"] and state["computer"]=="unpaired","first PC contact")
        auth={"Authorization":"Bearer "+self.desktop}
        async with http.get(self.desk+"state",headers=auth) as r:
            candidate=(await r.json())["candidate"]
        expect(candidate,"no implicit consent")
        async with http.post(self.desk+"update",headers=auth,json=dict(op="pair",value=candidate)) as r:
            expect(r.status==200,"desktop consent")
        state=await self.wait(lambda s:s["windows"])
        ticket=state["windows"]
        result=await self.actions("chat",text="描述天空",windows=ticket)
        expect(result["via"]=="windows_model" and result["outcome"]=="replied","PC reply")
        await self.browser("paired")
        models=2+(2 if self.args.browser_python else 0)
        self.hold=True
        event=dict(id=secrets.token_hex(16),view=state["view"],text="描述云朵",windows=ticket)
        request=asyncio.create_task(self.client("chat",**event))
        async with asyncio.timeout(3):
            while self.count["model"]!=models:
                await asyncio.sleep(.02)
        await self.kill_pc()
        self.late.set()
        expect((await request)["outcome"]=="unknown","lost reply")
        await self.client("chat",expected=409,**event)
        expect((await self.actions("volume"))["outcome"]=="verified","read after power loss")
        expect((await self.actions("chat",text="打开程序"))["outcome"]=="denied","no remote app")
        expect((await self.actions("chat",text="描述天空"))["outcome"]=="unavailable","no automatic cloud")
        for _ in range(2):
            restored=await self.boot_pc()
            expect(restored["windows"] and restored["windows"]!=ticket,"renegotiate")
            await self.client("chat",expected=409,**event)
            expect((await self.actions("chat",text="描述白云",windows=ticket))["outcome"]=="denied","old proof")
            await self.kill_pc()
        expect(self.count["model"]==models and self.count["reads"]==3 and self.count["tts"]==1,"no replay")
        async with asyncio.timeout(2):
            while self.count["stop"]<6+bool(self.args.previous_hub):
                await asyncio.sleep(.01)
        # Browser brakes x2, pairing x1, loss-of-bridge revocations x3 (+1 for mixed test).
        expect(self.count["stop"]==6+bool(self.args.previous_hub),"unexpected revocation")
        print(json.dumps({"power_loss_and_recovery":dict(self.count)}),flush=True)
        await self.browser("cold")

        old=(await self.client())["view"]
        await ws.close()
        await reader
        await self.wait(lambda s:not s["device"])
        ws,reader=await self.board()
        await self.client("stop",view=old,id=secrets.token_hex(16),expected=409)
        self.provision("revoke")
        await self.client(expected=401)
        enroll(self.root/"registry","revoke",self.row)
        await asyncio.wait_for(reader,2)
        expect(ws.closed,"device revocation")
        print("PASS: no-Hub, installed PC, two reconnects, stale receipts, duplicates and revocation")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for flag in ("hub","previous-hub","caddy","opus","browser-python","chromium","screens"):
        p.add_argument("--"+flag,required=flag in ("hub","caddy","opus"),type=Path)
    args=p.parse_args()
    for flag,value in vars(args).items():
        if value:
            setattr(args,flag,value.absolute())
    if bool(args.browser_python)!=bool(args.chromium and args.screens):
        p.error("browser test requires --browser-python --chromium --screens (new directory)")
    with tempfile.TemporaryDirectory() as temp:
        asyncio.run(check(Path(temp),args,Exercise(args)))
