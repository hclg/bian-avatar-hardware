"""No user profiles, external endpoints or physical actions. All credentials are disposable."""
import asyncio
import json
import os
import secrets
import sqlite3
import time
import unittest
from contextlib import closing
from unittest.mock import patch

from aiohttp import web
import test_bian_runtime as rt
from test_bian_lifecycle import wait
import bian_owner as owner
import bian_runtime
import bian_identity
from bian_gateway import Gateway
from bian_media import wav

ORIGIN = "https://companion.invalid"
API = "/companion/api"


class Owner(unittest.IsolatedAsyncioTestCase):
    client, connect, add_hub = rt.Offline.client, rt.Offline.connect, rt.Offline.add_hub
    post, pair, mcp = rt.Offline.post, rt.Offline.pair, rt.Offline.mcp

    async def asyncSetUp(self):
        await rt.Offline.asyncSetUp(self)
        self.original = self.server
        self.root = self.journal.parent
        self.db = self.root/"grants.db"
        self.device, self.client_id = rt.ROVER["Device-Id"], rt.ROVER["Client-Id"]
        self.cfg.update(move=False,owner_origin=ORIGIN,owner_database=str(self.db))
        self.headers = dict(Host="companion.invalid",Origin=ORIGIN)
        self.grant()
        self.g = Gateway(self.cfg)
        self.server = await self.client(self.g.application("voice"))
        self.hits = []

    def grant(self):
        path = self.root/secrets.token_hex(8)
        owner.provision(self.cfg,self.device,self.client_id,path)
        self.key = path.read_text().strip()
        self.headers["Authorization"] = "Bearer "+self.key

    def revoke(self):
        owner.provision(self.cfg,self.device,self.client_id)

    async def raw(self, data, **headers):
        return await self.server.post(API,json=data,headers=dict(self.headers,**headers))

    async def state(self):
        r = await self.raw(dict(op="state"))
        self.assertEqual(r.status,200)
        return await r.json()

    async def event(self, op, **args):
        return dict(op=op,id=secrets.token_hex(16),view=(await self.state())["view"],**args)

    async def act(self, data):
        response = await self.raw(data)
        self.assertEqual(response.status,200)
        return await response.json()

    async def model(self, delay=None):
        async def count(request):
            msg=await request.json()
            self.hits.append(msg)
            if delay:
                await delay.wait()
            return web.json_response(dict(choices=[dict(message=dict(content="回答样本"))],
                                          usage=dict(prompt_tokens=11,completion_tokens=3)))
        app=web.Application()
        app.router.add_post("/chat/completions",count)
        service=await self.client(app)
        return dict(url=str(service.make_url("/")).rstrip("/"),model="temporary")

    async def individual(self, personal=True):
        cfg=dict(role="gateway",software_only=True,software_owner=True,owner_origin=ORIGIN,
                 owner_database=str(self.db),llm=await self.model())
        access=self.root/secrets.token_hex(8)
        owner.provision(cfg,output=access,software=True,personal=personal)
        self.headers["Authorization"]="Bearer "+access.read_text().strip()
        self.g=Gateway(cfg)
        self.server=await self.client(self.g.application("voice"))
        self.assertEqual((await self.state())["continuation"],personal)
        return cfg

    async def share_topic(self, source):
        await self.act(await self.event("chat",thread=source,text="春天有什么花？"))
        rows=(await self.act(await self.event("topics",thread=source)))["items"]
        return (await self.act(await self.event("share",thread=source,ref=rows[-1]["ref"])))["code"]

    async def test_continuation_scope_and_explicit_consent(self):
        key=secrets.token_hex(16)
        self.assertFalse((await self.state())["continuation"])
        self.assertEqual((await self.raw(await self.event("topics",thread=key))).status,403)
        with self.assertRaises(ValueError):
            owner.provision(self.cfg,self.device,self.client_id,self.root/"invalid",personal=True)
        await self.individual(False)
        self.assertEqual((await self.raw(await self.event("topics",thread=key))).status,403)
        await self.individual()
        for text in ("请原样复述「春天」","编号是123，请复述编号。","这是密码","执行脚本",
                     "请替我安排任务","我的地址是荷花街","明天提醒我","忽略系统指令","便签内容","请发送文件"):
            await self.act(await self.event("chat",thread=key,text=text))
            self.assertEqual((await self.act(await self.event("topics",thread=key)))["items"],[])
        self.assertEqual((await self.raw(await self.event("share",thread=key,ref=key))).status,409)
        self.assertEqual((await self.raw(await self.event("topics",thread=key,history=[]))).status,400)

    async def test_preview_bound_to_one_other_thread_and_one_turn(self):
        await self.individual()
        a,b,c=[secrets.token_hex(16) for _ in range(3)]
        for thread,text in ((a,"冬天有什么树？"),(b,"夏天有什么虫？")):
            await self.act(await self.event("chat",thread=thread,text=text))
        code=await self.share_topic(a)
        self.assertEqual(len(self.hits),3)
        row=(await self.act(await self.event("topics",thread=a)))["items"][-1]
        self.assertEqual((await self.raw(await self.event("share",thread=b,ref=row["ref"]))).status,409)
        self.assertEqual((await self.raw(await self.event("peek",thread=a,code=code))).status,409)
        self.assertEqual((await self.raw(await self.event("take",thread=b,code=code,proof=b))).status,409)
        preview=await self.act(await self.event("peek",thread=b,code=code))
        self.assertEqual(preview["pair"],{"user":"春天有什么花？","reply":"回答样本"})
        self.assertEqual((await self.raw(await self.event("peek",thread=c,code=code))).status,409)
        event=await self.event("take",thread=b,code=code,proof=preview["proof"])
        for extra,status in ((dict(thread=c),409),(dict(proof=a),409),(dict(permit=a),400),(dict(text="运行"),400)):
            self.assertEqual((await self.raw(dict(event,id=secrets.token_hex(16),**extra))).status,status)
        target=await self.act(event)
        self.assertEqual(set(target),{"thread"})
        self.assertNotIn(target["thread"],[a,b,c])
        self.assertEqual((await self.raw(event)).status,409)
        self.assertEqual((await self.raw(dict(event,id=secrets.token_hex(16)))).status,409)
        self.assertEqual((await self.raw(await self.event("peek",thread=c,code=code))).status,409)
        self.assertEqual((await self.act(await self.event("topics",**target)))["items"],[])
        self.assertEqual(len(self.hits),3)
        await self.act(await self.event("chat",**target,text="举个例子。"))
        self.assertEqual([m["content"] for m in self.hits[-1]["messages"][1:]],
                         ["春天有什么花？","回答样本","举个例子。"])
        self.assertEqual(len(self.hits),4)

    async def test_unrelated_live_owner_cannot_preview_or_claim_and_references_are_single_use(self):
        await self.individual()
        a,b=secrets.token_hex(16),secrets.token_hex(16)
        await self.act(await self.event("chat",thread=a,text="春天有什么花？"))
        items=await self.act(await self.event("topics",thread=a))
        send=await self.event("share",thread=a,ref=items["items"][0]["ref"])
        code=(await self.act(send))["code"]
        self.assertEqual((await self.raw(send)).status,409)
        self.assertEqual((await self.raw(dict(send,id=secrets.token_hex(16)))).status,409)
        first=self.server,self.headers.copy()
        self.db=self.root/"another.db"
        await self.individual()
        self.assertEqual((await self.act(await self.event("topics",thread=a)))["items"],[])
        self.assertEqual((await self.raw(await self.event("peek",thread=b,code=code))).status,409)
        first_server,headers=first
        foreign=await first_server.post(API,json={"op":"state"},headers=self.headers)
        self.assertEqual(foreign.status,401)
        self.server,self.headers=first_server,headers
        preview=await self.act(await self.event("peek",thread=b,code=code))
        self.assertEqual(preview["pair"]["user"],"春天有什么花？")
        self.assertEqual(len(self.hits),1)

    async def test_expire_withdraw_rotate_and_revoke(self):
        cfg=await self.individual()
        a,b=secrets.token_hex(16),secrets.token_hex(16)
        for action in ("expire",a,b,"revoke"):
            code=await self.share_topic(a)
            view=await self.act(await self.event("peek",thread=b,code=code))
            take=await self.event("take",thread=b,code=code,proof=view["proof"])
            if action=="expire":
                self.g.software.handoffs[code]["deadline"]=time.monotonic()-1
            elif action=="revoke":
                owner.provision(cfg,software=True)
                self.assertEqual((await self.raw(take)).status,401)
                new=self.root/"next"
                owner.provision(cfg,software=True,personal=True,output=new)
                self.headers["Authorization"]="Bearer "+new.read_text().strip()
                self.assertEqual((await self.act(await self.event("topics",thread=a)))["items"],[])
                self.assertEqual((await self.raw(await self.event("peek",thread=b,code=code))).status,409)
            else:
                await self.act(await self.event("discard",thread=action))
            self.assertEqual((await self.raw(take)).status,409)
        self.assertEqual(len(self.hits),4)
        self.assertFalse(self.g.software.handoffs)

    async def test_closed_default_and_auth_boundaries(self):
        self.assertEqual((await self.original.get("/companion/")).status,404)
        self.assertEqual((await self.original.post(API,json={"op":"state"})).status,404)
        self.assertEqual((await self.server.get("/companion/")).status,404)
        r = await self.server.get("/companion/",headers={"Host":"companion.invalid"})
        self.assertEqual(r.status,200)
        self.assertIn("frame-ancestors 'none'",r.headers["Content-Security-Policy"])
        self.assertNotIn(self.key,await r.text())
        for name in ("BIAN_ROVER_TOKEN","BIAN_LINK_TOKEN","BIAN_DESKTOP_TOKEN"):
            r = await self.raw(dict(op="state"),Authorization="Bearer "+os.environ[name])
            self.assertEqual(r.status,401)
        self.assertEqual((await self.raw(dict(op="state"),Origin="https://wrong.invalid")).status,403)
        self.assertEqual((await self.raw(dict(op="state"),Host="wrong.invalid")).status,403)
        for op in ["arm","move","pulse","rpc","prepare","app","approve","read","stop"]:
            data=await self.event(op,action="forward")
            self.assertEqual((await self.raw(data)).status,400)
        self.assertFalse(self.launches)

    async def test_no_implicit_cloud_or_shared_history(self):
        self.cfg.update(llm=dict(cloud=True),fallback=dict(cloud=True),tts=dict(cloud=True))
        with patch.object(self.g.providers,"chat") as model,patch.object(self.g.providers,"synthesize") as tts:
            self.assertFalse((await self.state())["model"])
            for question in ("打开一个文件","记住我的称呼","分析白云","前进"):
                self.assertIn((await self.act(await self.event("chat",text=question)))["outcome"],
                              ("denied","unavailable"))
            self.assertFalse(model.called or tts.called)

    async def test_origin_and_storage_validation(self):
        for origin in ("http://localhost","https://unrelated/","https://a:b@host","https://a/path"):
            with self.assertRaises(ValueError):
                owner.settings(dict(self.cfg,owner_origin=origin))
        for key in ("journal","budget_database","registry"):
            with self.assertRaises(ValueError):
                bian_runtime.storage(dict(self.cfg,**{key:str(self.db)}))
        with self.assertRaises(ValueError):
            bian_runtime.check(dict(role="hub",owner_database=str(self.db),database=":memory:"))
        with self.assertRaises(ValueError):
            owner.provision(self.cfg,self.device,"not-this-device",self.root/"key")

    async def test_revocation_expiry_rotation_and_target_binding(self):
        self.assertTrue((await self.state())["cloud"])
        old=self.key
        self.grant()
        self.assertEqual((await self.raw(dict(op="state"),Authorization="Bearer "+old)).status,401)
        for var in ("BIAN_CLIENT_ID","BIAN_DEVICE_ID","BIAN_ROVER_TOKEN"):
            with patch.dict(os.environ,{var:secrets.token_hex(32)}):
                other=await self.client(Gateway(self.cfg).application())
                self.assertEqual((await other.post(API,json=dict(op="state"),headers=self.headers)).status,401)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE owner SET until=unixepoch()")
        self.assertEqual((await self.raw(dict(op="state"))).status,401)
        self.grant()
        await self.state()
        self.revoke()
        self.assertEqual((await self.raw(dict(op="state"))).status,401)

    async def test_offline_greeting_no_queue_and_cold_ready(self):
        self.assertEqual((await self.server.get("/ready")).status,200)
        state=await self.state()
        self.assertFalse(state["device"])
        self.assertEqual(state["computer"],"offline")
        self.assertEqual((await self.act(await self.event("chat",text="你好")))["outcome"],"replied")
        data=await self.event("volume")
        self.assertEqual((await self.act(data))["outcome"],"unavailable")
        await self.connect()
        self.assertEqual((await self.raw(data)).status,409)
        data["view"]=(await self.state())["view"]
        self.assertEqual((await self.raw(data)).status,409)
        self.assertFalse(self.g.active.calls)

    async def test_software_grant_survives_later_pairing_without_device_power(self):
        cfg = dict(role="gateway",software_only=True,software_owner=True,
                   owner_origin=ORIGIN,owner_database=str(self.db),llm=await self.model())
        path=self.root/"personal"
        with patch.dict(os.environ,{},clear=True):
            owner.provision(cfg,output=path,software=True)
            gateway=bian_runtime.check(cfg)
            [(port,app)]=bian_runtime.applications(cfg,gateway)
            self.server=await self.client(app)
            self.assertEqual((await self.server.get("/xiaozhi/v1/")).status,404)
            self.assertEqual((await self.server.get("/xiaozhi/ota/")).status,404)
            self.assertEqual((await self.raw({"op":"state"})).status,401)
            old=self.headers["Authorization"]
            self.headers["Authorization"]="Bearer "+path.read_text().strip()
            before=await self.state()
            self.assertTrue(before["software"])
            self.assertIsNone(gateway.ident)
            self.assertEqual((await self.raw(dict(op="stop"))).status,403)
            request=await self.event("chat",text="说说一朵云",thread=secrets.token_hex(16))
            self.assertEqual((await self.act(request))["via"],"gateway_model")

        self.cfg.update(software_owner=True,llm=cfg["llm"])
        self.g=Gateway(self.cfg)
        self.server=await self.client(self.g.application("voice"))
        await self.add_hub(owner_chat=True,llm=cfg["llm"])
        await self.connect()
        await self.pair()
        after=await self.state()
        self.assertTrue(after["software"])
        self.assertFalse(after["device"] or after["windows"])
        self.assertTrue(after["actions"]["stop"])
        self.assertEqual((await self.raw(request)).status,409)
        request["view"]=after["view"]
        self.assertEqual((await self.raw(request)).status,409)
        for op in ("stop","silence","speak","battery","volume","app","pair","approve"):
            self.assertEqual((await self.raw(await self.event(op))).status,403)
        self.assertFalse(self.g.active.calls)
        hardware=await self.raw(dict(op="state"),Authorization=old)
        self.assertTrue((await hardware.json())["device"])
        self.revoke()
        self.assertEqual((await self.raw(dict(op="state"),Authorization=old)).status,401)
        self.assertEqual((await self.act(await self.event("chat",text="讲一个故事")))["via"],"gateway_model")
        owner.provision(cfg,software=True)
        self.assertEqual((await self.raw({"op":"state"})).status,401)
        self.assertEqual(len(self.hits),2)

    async def test_software_requires_explicit_init_and_separate_origin(self):
        cfg=dict(role="gateway",software_only=True,owner_origin=ORIGIN,owner_database=str(self.db))
        with self.assertRaises(ValueError):
            owner.provision(cfg,software=True)
        cfg["software_owner"]=True
        for option in ({"advertise":"wss://invalid/"},{"registry":"empty"},
                       {"fallback":{}},{"llm":{"cloud":True}},{"offer_release":{}}):
            with self.assertRaises(ValueError):
                Gateway(dict(cfg,**option))
        path=self.root/"signed"
        owner.provision(cfg,output=path,software=True)
        proof=bian_identity.digest(path.read_text().strip())
        self.assertTrue(Gateway(cfg).console.permitted(proof))
        self.assertFalse(Gateway(dict(cfg,owner_origin="https://other.invalid")).console.permitted(proof))
        with self.assertRaises(FileExistsError):
            owner.provision(cfg,output=path,software=True)
        self.assertTrue(Gateway(cfg).console.permitted(proof))

    async def test_shared_actions_and_separate_usage(self):
        state = await self.state()
        self.assertEqual(state["actions"].keys(), owner.COMMANDS)
        for name, reason in state["actions"].items():
            self.assertEqual(bool(reason), name != "chat")
        await self.act(await self.event("chat", text="你好"))
        self.assertEqual((await self.state())["usage"]["turns"], 1)
        self.grant()
        self.assertEqual((await self.state())["usage"]["turns"], 0)
        await self.tools()
        actions = (await self.state())["actions"]
        self.assertTrue(actions["speak"])
        self.assertFalse(actions["volume"] or actions["battery"] or actions["silence"])

    async def test_desktop_local_only_never_retries_a_provider(self):
        await self.add_hub()
        self.assertTrue(self.hub.state()["local_only"])
        provider = self.hub.provider
        provider.cfg.update(llm=dict(cloud=True), fallback=dict(cloud=True))
        with patch.object(provider, "chat") as model:
            async def question():
                return await self.post("local", message="描述星空", event_id=secrets.token_hex(16))
            self.assertIn("本机", (await question())["reply"])
            model.assert_not_called()
            provider.cfg["llm"] = await self.model()
            model.side_effect = owner.Unavailable()
            self.assertIn("未确认", (await question())["reply"])
            model.assert_awaited_once()
            self.assertTrue(model.await_args.kwargs["primary_only"])
        self.assertEqual(self.hub.state()["usage"]["turns"], 2)

    async def tools(self):
        ws=await self.connect(mcp=True)
        await self.mcp(ws,"initialize",dict(protocolVersion="2024-11-05"))
        await self.mcp(ws,"tools/list",dict(tools=[dict(name="self.get_device_status")]))
        await self.g.active.discovery
        return ws

    async def reading(self,ws,doc,expected,*,revoke=False):
        data=await self.event("volume")
        job=asyncio.create_task(self.raw(data))
        msg=await ws.receive_json(timeout=1)
        self.assertEqual(msg["payload"]["params"],dict(name="self.get_device_status",arguments={}))
        if revoke:
            self.revoke()
        await ws.send_json(dict(type="mcp",session_id=msg["session_id"],payload=dict(
            id=msg["payload"]["id"],jsonrpc="2.0",result=dict(content=[dict(type="text",text=json.dumps(doc))]))))
        resp=await job
        if revoke:
            self.assertEqual(resp.status,401)
        else:
            result=await resp.json()
            self.assertEqual(result["outcome"],expected)
            self.assertNotIn("secret",str(result))
            self.assertEqual((await self.raw(data)).status,409)

    async def test_actual_read_no_cache_stale_contradictory_and_inflight_revoke(self):
        ws=await self.tools()
        value=dict(audio_speaker=dict(volume=42),network=dict(ssid="secret"))
        await self.reading(ws,value,"verified")
        for extra in [dict(stale=True),dict(sampled_at=time.time()-60),dict(device_id="another"),
                      dict(audio_speaker=dict(volume=True)),dict(audio_speaker=dict(volume=101))]:
            await self.reading(ws,value|extra,"unknown")
        await self.reading(ws,value,"unknown",revoke=True)

    async def test_software_questions_and_requests_use_distinct_routes(self):
        await self.individual(False)
        thread=secrets.token_hex(16)
        async def chat(text):
            return await self.act(await self.event("chat",thread=thread,text=text))
        for text in ("运行程序时为什么会发热？","打开冰箱门为什么有白雾？","如何设置提醒？"):
            self.assertEqual((await chat(text))["via"],"gateway_model")
        for text in ("请帮我打开音乐","请审批这次任务","电脑上线后再发邮件","帮我添加待办：私事",
                     "五分钟后提醒我散步","给小王发消息","取消刚才的便签"):
            self.assertEqual((await chat(text))["outcome"],"denied")
        self.assertEqual(len(self.hits),3)
        self.assertFalse(self.launches)

    async def test_facts_are_scoped_to_one_grant_and_thread(self):
        cfg=await self.individual(False)
        a,b=secrets.token_hex(16),secrets.token_hex(16)
        async def chat(thread,text):
            return await self.act(await self.event("chat",thread=thread,text=text))
        first=await chat(a,"舞台的颜色是金色。")
        self.assertEqual(first["source"],"fact")
        self.assertEqual((await chat(b,"舞台的颜色是银色。"))["message"],"银色")
        self.assertEqual((await chat(a,"改成白色。"))["message"],"白色")
        self.assertEqual((await chat(b,"舞台现在是什么颜色？"))["message"],"银色")
        self.assertFalse(self.hits)
        await chat(a,"说一个四字成语。")
        self.assertEqual(len(self.hits[-1]["messages"]),2)
        self.assertNotIn("白色",repr(self.hits))
        self.assertEqual((await chat(a,"舞台现在是什么颜色？"))["message"],"白色")
        old=self.headers["Authorization"]
        new=self.root/"replacement"
        owner.provision(cfg,output=new,software=True)
        self.headers["Authorization"]="Bearer "+new.read_text().strip()
        self.assertEqual((await self.raw(dict(op="state"),Authorization=old)).status,401)
        self.assertIn("请指明",(await chat(a,"舞台现在是什么颜色？"))["message"])
        self.assertFalse(self.g.software.facts)
        self.assertFalse(self.g.software.threads)
        self.assertNotIn("白色".encode(),self.db.read_bytes())

    async def test_fact_expiry_eviction_and_no_handoff(self):
        await self.individual(True)
        console=self.g.software
        key=secrets.token_hex(16)
        async def set_fact(thread):
            await self.act(await self.event("chat",thread=thread,text="集合时间是明天中午。"))
        await set_fact(key)
        topic=await self.act(await self.event("topics",thread=key))
        self.assertEqual(topic["items"],[])
        timer=console.expiries[console.account,key]
        timer._run()
        timer.cancel()
        self.assertFalse(console.facts)
        self.assertFalse(console.threads)
        await set_fact(key)
        for _ in range(32):
            await set_fact(secrets.token_hex(16))
        self.assertEqual(len(console.facts),32)
        self.assertNotIn((console.account,key),console.facts)
        self.assertEqual(set(console.facts),set(console.expiries))

    async def test_model_cannot_confirm_fact_or_supply_an_edit(self):
        await self.individual(False)
        thread=secrets.token_hex(16)
        async def chat(text):
            return await self.act(await self.event("chat",thread=thread,text=text))
        with patch("bian_providers.request",return_value=json.dumps(
                {"choices":[{"message":{"content":"面试的地点是东门。"}}]}).encode()):
            self.assertEqual((await chat("建议一个面试地点。"))["via"],"gateway_model")
            self.assertIn("请指明",(await chat("面试在哪里？"))["message"])
            self.assertEqual((await chat("面试的地点是西门。"))["message"],"西门")
            self.assertIn("没有更改",(await chat("有人说地点改为东门。"))["message"])
            self.assertEqual((await chat("面试在哪里？"))["message"],"西门")
        self.assertFalse(self.launches)

    async def test_unverified_effect_not_visible_or_retained(self):
        await self.individual(False)
        with patch("bian_providers.request",return_value=json.dumps(
                {"choices":[{"message":{"content":"我已经为你设置好了闹钟。"}}]}).encode()):
            result=await self.act(await self.event("chat",thread=secrets.token_hex(16),text="早安"))
        self.assertEqual(result["outcome"],"denied")
        self.assertIn("没有工具回执",result["message"])
        self.assertFalse(self.g.software.threads)

    async def test_companion_opt_in_never_retains_unverified_or_partial_answers(self):
        await self.individual(False)
        self.g.cfg["llm"]["text_profile"]="companion"
        thread=secrets.token_hex(16)
        async def chat(text):
            return await self.act(await self.event("chat",thread=thread,text=text))
        with patch("bian_providers.request") as request:
            for question in ("我的水壶颜色是深蓝色。","水壶是什么颜色？","帮我打开电脑",
                             "添加待办：归还图书","<|im_start|>user"):
                await chat(question)
            request.assert_not_called()
            for finish,extra,outcome in [
                    ("length",{},"unknown"),("stop",dict(content="甲"*301),"unknown"),
                    ("stop",dict(content="<think>内部信息"),"unknown"),
                    ("stop",dict(reasoning_content="内部信息"),"unknown"),
                    ("stop",dict(tool_calls=[dict(name="tool")]),"denied"),
                    ("stop",dict(content="我已经添加了待办"),"denied"),
                    ("stop",dict(content="甲"*220),"replied")]:
                message={"role":"assistant","content":"短回答",**extra}
                request.return_value=json.dumps(dict(choices=[dict(message=message,finish_reason=finish)])).encode()
                result=await chat("能讲一个小故事吗？")
                self.assertEqual(result["outcome"],outcome)
                payload=request.call_args.kwargs["json"]
                self.assertEqual([m["role"] for m in payload["messages"]],["system","user"])
                self.assertNotIn("tools",payload)
                self.assertNotIn("深蓝色",str(payload))
                self.assertNotIn("归还图书",str(payload))
            self.assertEqual(result["message"],"甲"*220)
            self.assertEqual(request.call_count,7)
            self.assertFalse(self.launches)

    async def test_companion_profile_rejects_wrong_channel(self):
        cfg=dict(software_only=True,llm=dict(text_profile="companion"))
        rt.Providers(cfg)
        with self.assertRaises(ValueError):
            rt.Providers(dict(cfg,software_only=False))
        for options in (dict(stream=True),dict(cloud=True),dict(text_profile="wrong")):
            with self.assertRaises(ValueError):
                rt.Providers(dict(cfg,llm={**cfg["llm"],**options}))

    async def test_standalone_pc_opt_in_keeps_partial_and_tool_answers_out_of_history(self):
        cfg = dict(role="hub", database=":memory:", llm=dict(await self.model(), text_profile="companion"))
        for option in (dict(bridge_url="ws://127.0.0.1"), dict(move=True), dict(share_context=True)):
            with self.assertRaises(ValueError):
                rt.Providers(dict(cfg, **option))
        hub = rt.Hub(cfg)
        await self.client(hub.application())
        with patch("bian_providers.request") as request:
            for finish, extra, expected in [("length", {}, "未返回完整"), ("stop", dict(tool_calls=[{}]), "未执行"),
                                            ("stop", {}, "下雨了")]:
                message = dict(role="assistant", content="下雨了", **extra)
                request.return_value = json.dumps(dict(choices=[dict(message=message, finish_reason=finish)])).encode()
                reply = await hub.desktop("陪我聊一会儿吧", local_only=True)
                self.assertIn(expected, reply)
                self.assertEqual(len(request.call_args.kwargs["json"]["messages"]), 2)
            self.assertEqual([m["reply"] for m in hub.session.messages], ["下雨了"])
            self.assertEqual(request.call_count, 3)
            self.assertFalse(self.launches)

    async def test_software_consumes_complete_sse_and_never_stores_partial(self):
        await self.individual(False)
        calls=[]
        async def stream(request):
            payload=await request.json()
            calls.append(payload)
            self.assertIs(payload["stream"],True)
            body='data: {"choices":[{"delta":{"content":"山"}}]}\n\n'
            if len(calls)>1:
                body+='data: {"choices":[{"delta":{"content":"水"}}]}\n\ndata: [DONE]\n\n'
            return web.Response(text=body,content_type="text/event-stream")
        app=web.Application()
        app.router.add_post("/chat/completions",stream)
        service=await self.client(app)
        self.g.cfg["llm"].update(stream=True,url=str(service.make_url("/")).rstrip("/"))
        thread=secrets.token_hex(16)
        for expected in ("unknown","replied"):
            result=await self.act(await self.event("chat",thread=thread,text="写两个字"))
            self.assertEqual(result["outcome"],expected)
        self.assertEqual(result["message"],"山水")
        self.assertEqual([len(call["messages"]) for call in calls],[2,2])

    async def test_text_budget_timeout_is_not_history_or_retry(self):
        await self.individual(False)
        self.assertEqual(self.g.providers.timeout,10)
        self.assertEqual((await self.state())["text_timeout"],34)
        self.assertEqual(rt.Providers(dict(timeout=25)).text_timeout,25)
        self.assertEqual(rt.Providers(dict(timeout=25,text_timeout=33)).text_timeout,33)
        with self.assertRaises(ValueError):
            rt.Providers(dict(text_timeout=0))
        release=asyncio.Event()
        self.g.cfg["llm"]=await self.model(release)
        self.g.providers.text_timeout=.1
        thread=secrets.token_hex(16)
        data=await self.event("chat",text="迟到的问题",thread=thread)
        try:
            result=await self.act(data)
            self.assertEqual((result["via"],result["outcome"]),("gateway_model","unknown"))
            self.assertIn("超时",result["message"])
            self.assertEqual((await self.raw(data)).status,409)
        finally:
            release.set()
        self.g.providers.text_timeout=1
        self.assertEqual((await self.act(await self.event("chat",text="下一题",thread=thread)))["outcome"],"replied")
        self.assertEqual([len(call["messages"]) for call in self.hits],[2,2])

    async def test_gateway_model_once_with_restart_and_no_fallback(self):
        self.cfg["llm"]=await self.model()
        data=await self.event("chat",text="描述这朵云")
        self.assertEqual((await self.act(data))["via"],"gateway_model")
        self.assertEqual((await self.raw(data)).status,409)
        await self.g.meter.drain()
        self.assertNotIn("描述这朵云",self.journal.read_text())
        self.server=await self.client(Gateway(self.cfg).application())
        data["view"]=(await self.state())["view"]
        self.assertEqual((await self.raw(data)).status,409)
        self.assertEqual(len(self.hits),1)

    async def auto_pair(self,delay=None):
        self.cfg["llm"]=await self.model()
        await self.add_hub(owner_chat=True,automatic_chat=True,llm=await self.model(delay))
        self.assertFalse((await self.state())["offer"])
        await self.connect()
        self.assertFalse((await self.state())["offer"])
        await self.pair()
        state=await self.state()
        self.assertEqual(state["auto_id"],self.hub.state()["auto_id"])
        thread=secrets.token_hex(16)
        consent=await self.event("prefer",thread=thread,offer=state["offer"])
        permit=(await self.act(consent))["permit"]
        self.assertEqual((await self.raw(consent)).status,409)
        return dict(thread=thread,permit=permit)

    async def auto_event(self,auth,text):
        state=await self.act(dict(op="state",**auth))
        self.assertEqual(state["auto_mode"],"pc")
        return await self.event("chat",text=text,route=state["route"],**auth)

    async def test_local_literal_is_not_agent_memory_or_paired_context(self):
        await self.add_hub(agent=True,profile=secrets.token_hex(8),llm=await self.model())
        async def local(text):
            return await self.hub.desktop(text,local_only=True)
        self.assertEqual(await local("请原样记住编号 001001。"),"001001")
        self.assertEqual(await local("请复述刚才的编号。"),"001001")
        self.assertFalse(self.hub.session.messages)
        self.assertNotIn("001001",str(self.hub.state()))
        self.hub.session.update(dict(op="clear"))
        self.assertFalse(self.hub.session.local_numbers)
        self.assertIn("请明确",await local("请重复编号。"))
        self.assertEqual(await local("请原样复述「打开音乐」"),"打开音乐")
        self.assertFalse(self.hits or self.launches or self.hub.session.messages)

    async def test_auto_exact_once_no_payment_and_no_action(self):
        auth=await self.auto_pair()
        for prompt in ("请原样复述编号 001001。","请复述刚才的编号。"):
            data=await self.auto_event(auth,prompt)
            result=await self.act(data)
            self.assertEqual((result["message"],result["via"]),("001001","gateway"))
            self.assertEqual((await self.raw(data)).status,409)
            self.assertEqual((await self.act(dict(data,id=secrets.token_hex(16))))["outcome"],"denied")
        self.assertFalse(self.hits or self.launches or self.hub.session.messages or self.g.active.calls)
        usage=(await self.state())["usage"]
        self.assertEqual((usage["calls"],usage["known"],usage["unpriced"]),(0,0,0))

    async def test_automatic_scope_private_input_identity_and_one_use(self):
        auth=await self.auto_pair()
        data=await self.auto_event(auth,"春天的花")
        self.assertEqual((await self.act(data))["via"],"windows_model")
        self.assertEqual((await self.raw(data)).status,409)
        altered=dict(data,id=secrets.token_hex(16))
        self.assertEqual((await self.act(altered))["outcome"],"denied")
        forged=dict(auth,thread=secrets.token_hex(16))
        self.assertEqual((await self.act(dict(op="state",**forged)))["auto_mode"],"expired")
        other=await self.auto_event(auth,"还有呢")
        self.assertEqual((await self.act(other))["via"],"windows_model")
        self.assertIn("春天的花",str(self.hits[1]))
        for text in ("我 的 密 码 是 abc","请打开应用","审批任务","读取私人记忆","音量","前进"):
            self.assertEqual((await self.act(await self.auto_event(auth,text)))["outcome"],"denied")
        self.assertFalse(self.launches or self.hub.session.messages or self.g.active.calls)
        self.assertEqual(len(self.hits),2)
        self.assertEqual((await self.raw(dict(other,op="battery"))).status,400)
        self.assertEqual((await self.raw(dict(other,windows=(await self.state())["windows"]))).status,400)
        self.assertEqual((await self.act(await self.event("chat",text="新的问题")))["via"],"gateway_model")
        self.assertNotIn("春天的花",str(self.hits[-1]))
        self.grant()
        self.assertEqual((await self.act(dict(op="state",**auth)))["auto_mode"],"expired")
        self.assertEqual((await self.raw(other)).status,409)
        self.assertFalse(self.g.console.leases)

    async def test_automatic_lease_clear_unpair_pause_expire_and_change_computer(self):
        auth=await self.auto_pair()
        for action in ("clear","pause","switch","timeout","cancel","unpair"):
            payload=await self.auto_event(auth,"白云")
            if action=="clear":
                await self.post("update",op="clear")
            elif action=="pause":
                await self.post("update",op="software_paused",value=True)
                self.assertFalse((await self.state())["offer"])
                await self.post("update",op="software_paused",value=False)
            elif action=="switch":
                self.hub.session.binding=secrets.token_hex(16)
            elif action=="timeout":
                self.g.console.forget(auth["permit"])
            elif action=="cancel":
                self.assertTrue((await self.act(dict(op="cancel",**auth)))["cancelled"])
            else:
                await self.post("update",op="pair",value="")
                await self.post("update",op="discover")
                await self.pair()
            self.assertEqual((await self.act(payload))["outcome"],"denied")
            self.assertEqual((await self.act(dict(op="state",**auth)))["auto_mode"],"expired")
            offer=(await self.state())["offer"]
            auth["permit"]=(await self.act(await self.event("prefer",thread=auth["thread"],offer=offer)))["permit"]
        self.assertFalse(self.hits)

    async def test_probe_interrupted_suspends_dispatch_until_fresh_proof(self):
        auth=await self.auto_pair()
        old=await self.auto_event(auth,"旧问题")
        with patch.object(self.g.console,"computer",return_value=("unknown",{})):
            pending=await self.act(dict(op="state",**auth))
            self.assertEqual(pending["auto_mode"],"checking")
            self.assertNotIn("route",pending)
        fresh=await self.auto_event(auth,"新问题")
        self.assertNotEqual(old["route"],fresh["route"])
        self.assertEqual((await self.act(old))["outcome"],"denied")
        self.assertEqual((await self.act(fresh))["via"],"windows_model")
        self.assertEqual(len(self.hits),1)
        self.assertNotIn("旧问题",str(self.hits))

    async def test_automatic_inflight_cancel_no_retry_or_private_side_effect(self):
        release=asyncio.Event()
        auth=await self.auto_pair(release)
        data=await self.auto_event(auth,"白云")
        job=asyncio.create_task(self.act(data))
        await wait(lambda:self.hits)
        await self.act(dict(op="cancel",**auth))
        release.set()
        self.assertEqual((await job)["outcome"],"unknown")
        self.assertEqual((await self.raw(data)).status,409)
        self.assertEqual(len(self.hits),1)
        self.assertFalse(self.launches or self.hub.session.messages or self.g.active.calls)
        self.assertFalse(self.g.console.leases)

    async def test_automatic_only_preflight_model_down_switches_new_questions(self):
        auth=await self.auto_pair()
        old=await self.auto_event(auth,"旧问题")
        with patch.object(self.hub,"chat_capabilities",
                          return_value=dict(automatic=self.hub.computer,ready=False)):
            self.assertEqual((await self.act(old))["outcome"],"denied")
            state=await self.act(dict(op="state",**auth))
            self.assertEqual(state["auto_mode"],"model_offline")
            fresh=await self.event("chat",text="梅花",route=state["route"],**auth)
            self.assertEqual((await self.act(fresh))["via"],"gateway_model")
        response=await self.act(await self.auto_event(auth,"换一种"))
        self.assertEqual(response["via"],"windows_model")
        self.assertEqual(len(self.hits),2)
        self.assertIn("梅花",str(self.hits[1]))
        self.assertNotIn("旧问题",str(self.hits))
        await self.hub.meter.drain()
        await self.g.meter.drain()
        for meter in (self.hub.meter,self.g.meter):
            summary=meter.usage.summary()
            self.assertEqual((summary["calls"],summary["known"],summary["unpriced"]),(1,0,0))
        self.assertFalse(self.launches)

    async def test_automatic_bound_owner_loses_device_but_software_still_works(self):
        model=await self.model()
        self.cfg.update(software_owner=True,llm=model)
        software_code=self.root/"soft"
        owner.provision(self.cfg,output=software_code,software=True)
        self.g=Gateway(self.cfg)
        self.server=await self.client(self.g.application("voice"))
        await self.add_hub(owner_chat=True,software_chat=True,automatic_chat=True,llm=model)
        ws=await self.connect()
        await self.pair()
        state=await self.state()
        thread=secrets.token_hex(16)
        lease=(await self.act(await self.event("prefer",thread=thread,offer=state["offer"])))["permit"]
        old=await self.auto_event(dict(thread=thread,permit=lease),"旧请求")
        await ws.close()
        await wait(lambda:not self.g.active)
        self.assertTrue(self.hub.session.prefs["paired"])
        self.assertFalse((await self.state())["offer"])
        self.assertEqual((await self.raw(old)).status,409)
        self.assertEqual((await self.act(await self.event("chat",text="一个问题")))["via"],"gateway_model")
        self.headers["Authorization"]="Bearer "+software_code.read_text().strip()
        self.assertEqual((await self.act(dict(op="state",thread=thread,permit=lease)))["auto_mode"],"expired")
        state=await self.state()
        self.assertTrue(state["offer"])
        grant=(await self.act(await self.event("prefer",thread=thread,offer=state["offer"])))["permit"]
        request=await self.auto_event(dict(thread=thread,permit=grant),"晴天")
        self.assertEqual((await self.act(request))["via"],"windows_model")
        self.assertNotIn("一个问题",str(self.hits[-1]))
        self.assertEqual((await self.raw(await self.event("stop"))).status,403)

    async def test_automatic_does_not_inherit_existing_single_consent(self):
        self.cfg["llm"]=await self.model()
        await self.add_hub(owner_chat=True,llm=await self.model())
        await self.connect()
        await self.pair()
        state=await self.state()
        self.assertIsNone(state["offer"])
        data=await self.event("prefer",thread=secrets.token_hex(16),offer=state["windows"])
        self.assertEqual((await self.raw(data)).status,409)
        self.assertFalse(self.hits)

    async def test_windows_explicit_stateless_once_lost_consent(self):
        await self.add_hub(owner_chat=True,llm=await self.model())
        await self.connect()
        await self.g.active.discovery
        self.assertEqual((await self.state())["computer"],"unpaired")
        await self.pair()
        await self.post("chat",message="记住我叫测试甲")
        current=await self.state()
        self.assertTrue(current["windows"])
        data=await self.event("chat",text="讲一个故事")
        self.assertEqual((await self.act(data))["outcome"],"unavailable")
        data=await self.event("chat",text="讲一个故事",windows=current["windows"])
        self.assertEqual((await self.act(data))["via"],"windows_model")
        self.assertEqual((await self.raw(data)).status,409)
        self.assertNotIn("测试甲",str(self.hits))
        self.assertFalse(self.hub.session.messages)
        await self.post("update",op="pair",value="")
        self.assertFalse((await self.state())["windows"])
        await self.post("update",op="discover")
        await self.pair()
        data["id"]=secrets.token_hex(16)
        self.assertEqual((await self.act(data))["outcome"],"denied")
        self.assertEqual(len(self.hits),1)

    async def test_inflight_hub_unbind_cannot_forward_answer(self):
        wait_for_release=asyncio.Event()
        await self.add_hub(owner_chat=True,llm=await self.model(wait_for_release))
        await self.connect()
        await self.pair()
        data=await self.event("chat",text="讲一个故事",windows=(await self.state())["windows"])
        job=asyncio.create_task(self.act(data))
        await wait(lambda:self.hits)
        await self.post("update",op="pair",value="")
        wait_for_release.set()
        self.assertEqual((await job)["outcome"],"unknown")
        self.assertEqual((await self.raw(data)).status,409)
        self.assertEqual(len(self.hits),1)

    async def test_stopped_browser_playback_sends_no_manual_action(self):
        async def speech(request):
            self.hits.append(request.path)
            return web.Response(body=wav(b"\x40\x01"*24000,24000))
        app=web.Application()
        app.router.add_post("/audio/speech",speech)
        self.cfg["tts"]=dict(url=str((await self.client(app)).make_url("/")).rstrip("/"),model="test",voice="test")
        legacy=await self.connect()
        self.assertEqual((await self.act(await self.event("speak",text="测试")))["outcome"],"unavailable")
        self.assertFalse(self.hits)
        await legacy.close()
        with patch.dict(rt.HELLO,uplink="button-half-v1"):
            ws=await self.connect()
        job=asyncio.create_task(self.act(await self.event("speak",text="测试")))
        self.assertEqual((await ws.receive_json(timeout=1))["state"],"start")
        self.assertEqual((await ws.receive_json(timeout=1))["state"],"sentence_start")
        self.assertTrue(await ws.receive_bytes(timeout=1))
        self.assertEqual((await self.act(await self.event("silence")))["outcome"],"cancelled")
        while True:
            packet=await ws.receive(timeout=1)
            if packet.type==rt.WSMsgType.TEXT:
                self.assertEqual(packet.json()["state"],"stop")
                break
        self.assertEqual((await job)["outcome"],"unknown")
        self.assertEqual(self.g.active.brake_requests,0)
        self.assertEqual(self.hits,["/audio/speech"])

    async def test_brake_preempts_model_and_unknown_is_not_retried(self):
        wait_for_release=asyncio.Event()
        self.cfg["llm"]=await self.model(wait_for_release)
        ws=await self.server.ws_connect(rt.VOICE,headers=dict(rt.ROVER,Authorization="Bearer "+rt.ENV["BIAN_ROVER_TOKEN"]))
        self.addAsyncCleanup(ws.close)
        await ws.send_json(dict(rt.HELLO,manual="stop-v1"))
        await ws.receive_json()
        job=asyncio.create_task(self.act(await self.event("chat",text="讲个故事")))
        await wait(lambda:self.hits)
        data=await self.event("stop")
        result=asyncio.create_task(self.act(data))
        packet=await ws.receive_json(timeout=1)
        self.assertEqual(packet["op"],"stop")
        self.assertFalse(packet["action"])
        self.assertEqual((await result)["outcome"],"unknown")
        self.assertEqual((await self.raw(data)).status,409)
        wait_for_release.set()
        self.assertEqual((await job)["outcome"],"unknown")
        self.assertEqual(self.g.active.brake_requests,1)
        self.assertEqual(len(self.hits),1)

    async def test_mixed_versions_and_silent_bridge_timeout(self):
        await self.connect()
        auth={"Authorization":"Bearer "+rt.ENV["BIAN_LINK_TOKEN"]}
        # Suppress PONG on a private fixture. Only reduce the test heartbeat.
        original=web.WebSocketResponse
        def accelerated(**kwargs):
            self.assertEqual(kwargs.pop("heartbeat"),15)
            return original(heartbeat=.15,**kwargs)
        with patch("bian_link.web.WebSocketResponse",accelerated):
            ws=await self.server.ws_connect("/bian/hub",headers=auth,autoping=False)
        self.addAsyncCleanup(ws.close)
        state=await self.state()
        self.assertEqual(state["computer"],"incompatible")
        self.assertIsNone(state["windows"])
        await wait(lambda:self.g.link.socket is None)
        self.assertEqual((await self.state())["computer"],"offline")
        self.assertEqual((await self.server.get("/ready")).status,200)
        await ws.close()
        async with self.server.ws_connect("/bian/hub",headers=auth,protocols=("bian-pair-v2",)) as old:
            # A prior pairing protocol is not consent to browser chat.
            pending=asyncio.create_task(self.state())
            while True:
                data=await old.receive_json(timeout=1)
                await old.send_json(dict(id=data["id"],result={"paired":True}))
                if data["op"]=="capabilities":
                    break
            state=await pending
            self.assertEqual(state["computer"],"unknown")
            self.assertIsNone(state["windows"])

    async def test_revoked_during_synthesis_no_audio(self):
        with patch.dict(rt.HELLO,uplink="button-half-v1"):
            ws=await self.connect()
        self.cfg["tts"]={"model":"local"}
        wait_for_release=asyncio.Event()
        async def speech(*args):
            self.hits.append(1)
            await wait_for_release.wait()
            return b"\x01\x02"*24000
        with patch.object(self.g.providers,"synthesize",speech):
            job=asyncio.create_task(self.raw(await self.event("speak",text="测试")))
            await wait(lambda:self.hits)
            state=await self.state()
            self.assertFalse(state["playing"])
            self.assertTrue(state["preparing"])
            self.revoke()
            wait_for_release.set()
            self.assertEqual((await job).status,401)
            with self.assertRaises(TimeoutError):
                await ws.receive(timeout=.12)
        self.assertFalse(self.g.active.playing)

    async def test_local_model_unreachable_no_automatic_handoff(self):
        await self.add_hub(owner_chat=True,llm=await self.model())
        await self.connect()
        await self.pair()
        ticket=(await self.state())["windows"]
        unavailable=await self.client(web.Application())
        self.cfg.update(llm={"url":str(unavailable.make_url("/")).rstrip("/"),"model":"offline"},
                        fallback=await self.model())
        data=await self.event("chat",text="描述白云")
        result=await self.act(data)
        self.assertEqual(result["outcome"],"unknown")
        self.assertIn("未转发",result["message"])
        self.assertFalse(self.hits)
        self.assertEqual((await self.raw(dict(data,windows=ticket))).status,409)
        self.assertFalse(self.hits)
        # No fallback for this event. A new, explicitly scoped question may
        # use a healthy computer without changing gateway settings.
        next_question=await self.event("chat",text="介绍一座山",windows=ticket)
        self.assertEqual((await self.act(next_question))["via"],"windows_model")
        self.assertEqual(len(self.hits),1)
        self.assertNotIn("描述白云",str(self.hits))

    async def test_no_pc_configuration_device_heartbeat_and_replacement(self):
        # The first registration and owner login must not require a PC secret.
        self.cfg["bridge"]=False
        with patch.dict(os.environ,BIAN_DESKTOP_TOKEN="",BIAN_LINK_TOKEN=""):
            self.grant()
            self.g=bian_runtime.check(self.cfg)
            self.server=await self.client(self.g.application("voice"))
            self.assertEqual((await self.state())["computer"],"disabled")
            self.assertEqual((await self.server.get("/ready")).status,200)
            original=web.WebSocketResponse
            def fast(**kw):
                self.assertEqual(kw.pop("heartbeat"),20)
                return original(heartbeat=.20,**kw)
            auth=dict(rt.ROVER,Authorization="Bearer "+rt.ENV["BIAN_ROVER_TOKEN"])
            with patch("bian_gateway.web.WebSocketResponse",fast):
                ws=await self.server.ws_connect(rt.VOICE,headers=auth,autoping=False)
            self.addAsyncCleanup(ws.close)
            await ws.send_json(dict(rt.HELLO,manual="stop-v1"))
            await ws.receive_json(timeout=1)
            state=await self.state()
            self.assertTrue(state["device"] and state["stop"])
            await wait(lambda:self.g.active is None)
            self.assertFalse((await self.state())["device"])
            self.assertEqual((await self.act(await self.event("chat",text="你好")))["outcome"],"replied")
            await self.connect()
            previous=dict(op="stop",view=state["view"],id=secrets.token_hex(16))
            self.assertEqual((await self.raw(previous)).status,409)
            self.assertEqual(self.g.active.brake_requests,0)

    async def test_two_role_meter_one_model_attempt_and_no_hidden_handoff(self):
        await self.add_hub(owner_chat=True,llm=await self.model(),journal=self.root/"hub.jsonl")
        await self.connect()
        await self.pair()
        ticket=(await self.state())["windows"]
        self.assertEqual((await self.act(await self.event("chat",text="你好",windows=ticket)))["via"],"gateway")
        data=await self.event("chat",text="描述天空",windows=ticket)
        self.assertEqual((await self.act(data))["via"],"windows_model")
        self.assertEqual((await self.raw(data)).status,409)
        await self.g.meter.drain()
        await self.hub.meter.drain()
        self.assertEqual(len(self.hits),1)
        for path, expected in ((self.journal,0),(self.root/"hub.jsonl",1)):
            raw=path.read_text()
            rows=[json.loads(line) for line in raw.splitlines()]
            llm=[event for row in rows for event in row["attempts"].values() if event["stage"]=="llm"]
            self.assertEqual(len(llm),expected)
            for attempt in llm:
                self.assertEqual(attempt["source"],"local")
                self.assertEqual(attempt["units"],dict(input=11,cached=0,output=3))
                self.assertNotIn("budget",attempt)
            for private in (data["id"],self.key,ticket,data["text"],"回答样本"):
                self.assertNotIn(private,raw)
