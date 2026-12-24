"""Disposable software owner and synthetic provider transports only."""
import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import secrets
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

import test_bian_owner as fixture
from test_bian_relay import frame
import bian_owner
import bian_providers
import bian_remote
import bian_runtime


class Remote(unittest.IsolatedAsyncioTestCase):
    client, state, event, act, raw = (getattr(fixture.Owner, name) for name in
                                     ("client","state","event","act","raw"))

    async def asyncSetUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        env=patch.dict(os.environ,CREDENTIALS_DIRECTORY=str(self.root))
        env.start()
        self.addCleanup(env.stop)
        self.keys={p:secrets.token_urlsafe(32) for p in ("ag","qwen")}
        self.cfg=dict(role="gateway",software_only=True,software_owner=True,owner_origin=fixture.ORIGIN,
                      owner_database=str(self.root/"owner"),journal=str(self.root/"usage"),
                      gateway_inference="off",cloud_calls_per_day=5,qwen_calls_per_day=5,
                      budget_database=str(self.root/"ag.db"),qwen_budget_database=str(self.root/"q.db"))
        for p in self.keys:
            credential=f"BIAN_{p.upper()}_KEY"
            path=self.root/credential
            path.write_text(self.keys[p])
            path.chmod(0o400)
            self.cfg[p]=dict(enabled=True,cloud=True,credential=credential,max_tokens=256,
                             model="gemini-test" if p=="ag" else "Qwen/Qwen2.5-7B-Instruct",
                             url=f"https://127.0.0.1:{8143 if p=='ag' else 8144}/v1")
        self.calls=[]
        self.block=None
        self.started=asyncio.Event()
        self.failure=None
        self.answer=frame("仅在此页的回答")
        self.payloads=[]
        async def fake(cfg,path,**kwargs):
            provider="ag" if cfg["model"]=="gemini-test" else "qwen"
            self.assertEqual(path,"/chat/completions")
            self.assertEqual(cfg,self.cfg[provider])
            self.assertTrue(kwargs["bearer"]==self.keys[provider])
            body=kwargs["json"]
            self.payloads.append(body)
            allowed={"model","messages","max_tokens","stream"}
            if cfg["model"]=="Qwen/Qwen3-8B":
                allowed.add("enable_thinking")
                self.assertIs(body["enable_thinking"],False)
            self.assertEqual(set(body),allowed)
            self.assertEqual(body["model"],cfg["model"])
            self.calls.append((provider,body["messages"]))
            self.started.set()
            if self.block:
                await self.block.wait()
            if self.failure:
                raise self.failure
            return json.dumps(self.answer).encode()
        mock=patch.object(bian_providers,"request",fake)
        mock.start()
        self.addCleanup(mock.stop)
        self.grant()
        self.thread=secrets.token_hex(16)
        self.g=bian_runtime.check(self.cfg)
        self.server=await self.client(self.g.application("voice"))
        self.addAsyncCleanup(self.g.meter.drain)

    def grant(self):
        self.file=self.root/secrets.token_hex(8)
        bian_owner.provision(self.cfg,output=self.file,software=True)
        self.headers=dict(Host="companion.invalid",Origin=fixture.ORIGIN,
                          Authorization="Bearer "+self.file.read_text().strip())

    def owner(self):
        with closing(sqlite3.connect(self.cfg["owner_database"])) as db:
            return db.execute("SELECT * FROM owner").fetchall()

    async def issue(self,p="qwen",approve=True):
        proof=dict(provider=p,proof=secrets.token_hex(32))
        info=await self.act(dict(op="access",**proof))
        self.assertEqual(info["until"],0)
        self.assertTrue(proof["proof"] not in info["request"])
        if approve:
            bian_remote.change(self.cfg,p,info["request"],approve=True,verified=True)
            self.assertGreater((await self.act(dict(op="access",**proof)))["until"],time.time())
        return proof,info["request"]

    async def question(self,proof,mode="once",text="如何让书桌更整齐",**kw):
        return await self.event("chat",thread=self.thread,remote=mode,text=text,**proof,**kw)

    async def restart(self):
        self.g=bian_runtime.check(self.cfg)
        self.server=await self.client(self.g.application("voice"))
        self.addAsyncCleanup(self.g.meter.drain)

    async def test_domestic_ids_and_model_bound_pages(self):
        old,_=await self.issue()
        self.cfg["qwen_calls_per_day"]=10
        before=self.owner()
        for model in ("THUDM/GLM-4-9B-0414","Qwen/Qwen3-8B","Pro/Qwen/Qwen2.5-7B-Instruct",
                      "Qwen/Qwen2.5-14B-Instruct","Qwen/Qwen3-30B-A3B-Instruct-2507","Qwen/Qwen2.5-7B-Instruct"):
            self.cfg["qwen"]["model"]=model
            await self.restart()
            self.assertEqual((await self.state())["fast_model"],model)
            self.assertEqual((await self.raw(await self.question(old))).status,403)
            proof=dict(provider="qwen",proof=secrets.token_hex(32))
            check=dict(op="access",**proof)
            self.assertEqual((await self.raw(dict(check,fast_model="outdated"))).status,403)
            if model!="Qwen/Qwen2.5-7B-Instruct":
                self.assertEqual((await self.raw(check)).status,403)
            ticket=await self.act(dict(check,fast_model=model))
            self.assertEqual(set(ticket),{"request","until"})
            bian_remote.change(self.cfg,"qwen",ticket["request"],approve=True,verified=True)
            self.assertEqual((await self.act(await self.question(proof)))["via"],"qwen")
            self.assertEqual(self.payloads[-1]["model"],model)
            self.assertFalse(self.payloads[-1]["stream"])
            old=proof
        self.assertTrue(self.owner()==before)
        self.assertEqual(len(self.calls),6)
        for override in (dict(model="Qwen/qwen3-8B"),dict(model="Qwen/Qwen3-8B",thinking="none"),
                         dict(model="THUDM/GLM-4-9B-0414",thinking="disable"),dict(enable_thinking=True),
                         dict(include_usage=True),dict(url="https://api.siliconflow.cn.invalid/v1"),
                         dict(url="https://api.siliconflow.com/v1")):
            with self.assertRaises(ValueError):
                bian_runtime.check(dict(self.cfg,qwen=dict(self.cfg["qwen"],**override)))

    async def test_stream_first_visible_body_before_end_and_revoke(self):
        self.cfg["qwen"]["stream"]=True
        await self.restart()
        proof,ticket=await self.issue()
        first=asyncio.Event()
        resume=asyncio.Event()
        async def upstream(cfg,path,*,on_event,json,**kwargs):
            self.assertNotIn("stream_options",json)
            for delta in (dict(role="assistant"),dict(content=""),dict(reasoning_content="不可见"),
                          dict(content=" \u200b"),dict(content="第一段正文。")):
                await on_event(dict(choices=[dict(delta=delta)]))
            first.set()
            await resume.wait()
            await on_event(dict(choices=[dict(delta=dict(content="第二段正文。"),finish_reason="stop")]))
        request=await self.question(proof,"start")
        with patch.object(bian_providers,"request",upstream):
            response=await asyncio.wait_for(self.raw(request,Accept=bian_owner.DELTA_TYPE),2)
            self.assertEqual(response.content_type,bian_owner.DELTA_TYPE)
            line=json.loads(await response.content.readline())
            self.assertTrue(first.is_set() and line["delta"].endswith("第一段正文。"))
            self.assertNotIn("不可见",str(line))
            self.assertFalse(self.g.software.online_pairs)
            bian_remote.change(self.cfg,"qwen",ticket)
            resume.set()
            end=json.loads(await response.read())
            self.assertEqual(end["result"]["outcome"],"unknown")
            self.assertNotIn("第二段",str(end))
        self.assertFalse(self.g.software.online_pairs)

    async def test_no_tool_reasoning_or_key_preview_and_no_partial_history(self):
        self.cfg["qwen"].update(stream=True,include_usage=True)
        await self.restart()
        proof,_=await self.issue()
        key=self.keys["qwen"]
        async def upstream(cfg,path,*,on_event,json,**kwargs):
            self.assertEqual(json["stream_options"],dict(include_usage=True))
            for text in chunks:
                await on_event(dict(choices=[dict(delta=dict(content=text))]))
            await on_event(dict(choices=[dict(delta={},finish_reason="stop")]))
        with patch.object(bian_providers,"request",upstream):
            for chunks in (["<thi","nk>隐藏</think>"],[key[:9],key[9:]],["我已添加便签"],["\u200b"]):
                response=await self.raw(await self.question(proof,"start"),Accept=bian_owner.DELTA_TYPE)
                self.assertEqual(response.content_type,"application/json")
                self.assertNotEqual((await response.json())["outcome"],"replied")
        self.assertFalse(self.g.software.online_pairs)

    async def test_model_free_configuration_and_missing_credentials(self):
        self.assertEqual((await self.state())["remote"],dict(qwen=True,ag=True))
        self.assertFalse((await self.state())["model"])
        self.assertIsNone(self.g.providers.relay)
        for option in (dict(llm={"url":"http://127.0.0.1:1","model":"other"}),dict(fallback={}),
                       dict(qwen_calls_per_day=0),dict(gateway_inference="local"),
                       dict(qwen_budget_database=self.cfg["budget_database"]),
                       dict(qwen=dict(self.cfg["qwen"],credential="BIAN_AG_KEY")),
                       dict(qwen=dict(self.cfg["qwen"],model="gemini-test")),
                       dict(qwen=dict(self.cfg["qwen"],url="https://invalid.example/v1")),
                       dict(ag=dict(self.cfg["ag"],url=self.cfg["qwen"]["url"]))):
            with self.assertRaises(ValueError):
                bian_runtime.check(dict(self.cfg,**option))
        path=self.root/"BIAN_QWEN_KEY"
        path.unlink()
        g=bian_runtime.check(self.cfg)
        self.assertEqual(g.providers.unavailable,{"qwen"})
        self.assertNotIn("llm",g.cfg)
        path.write_text(self.keys["ag"])
        path.chmod(0o400)
        with self.assertRaises(ValueError):
            bian_runtime.check(self.cfg)
        self.assertFalse(self.calls)

    async def test_only_verified_administrator_can_approve_exact_live_identity(self):
        before=self.owner()
        a,request=await self.issue(approve=False)
        self.assertEqual((await self.raw(await self.question(a))).status,403)
        self.assertEqual((await self.raw(dict(op="approve",**a))).status,403)
        for p,verified,bad in (("ag",True,request),("qwen",False,request),("qwen",True,request+"x")):
            with self.assertRaises(ValueError):
                bian_remote.change(self.cfg,p,bad,approve=True,verified=verified)
        bian_remote.change(self.cfg,"qwen",request,approve=True,verified=True)
        self.assertTrue(before==self.owner())
        for bad in (dict(a,proof=secrets.token_hex(32)),dict(a,provider="ag")):
            self.assertEqual((await self.raw(await self.question(bad))).status,403)
        self.assertEqual((await self.raw(await self.question(a,history=[]))).status,400)
        self.assertEqual((await self.raw(await self.event("chat",thread=self.thread,text="聊天",ag="once"))).status,403)
        plain=await self.act(await self.event("chat",thread=self.thread,text="解释微风"))
        self.assertIn("未运行模型",plain["message"])
        await self.act(dict(op="release",**a))
        with self.assertRaises(sqlite3.IntegrityError):
            bian_remote.change(self.cfg,"qwen",request,approve=True,verified=True)
        self.assertEqual((await self.raw(await self.question(a))).status,403)
        self.assertTrue(before==self.owner())
        self.assertFalse(self.calls)

    async def test_old_online_grant_is_not_a_page_permission(self):
        # The legacy grant marker remains untouched but confers no new authority.
        with closing(sqlite3.connect(self.cfg["owner_database"])) as db,db:
            db.execute("INSERT INTO online_owner SELECT id,token FROM owner")
        before=self.owner()
        self.assertFalse((await self.state()).get("online"))
        for p in ("ag","qwen"):
            proof,_=await self.issue(p,approve=False)
            self.assertEqual((await self.raw(await self.question(proof))).status,403)
        legacy=await self.event("chat",thread=self.thread,text="聊天",ag="once")
        self.assertEqual((await self.raw(legacy)).status,403)
        with self.assertRaises(ValueError):
            bian_owner.provision(self.cfg,output=self.root/"unused",software=True,online=True)
        self.assertTrue(before==self.owner())
        self.assertFalse(self.calls)

    async def test_busy_database_is_not_code_revocation(self):
        proof,_=await self.issue()
        event=await self.question(proof)
        with closing(sqlite3.connect(self.cfg["owner_database"])) as db:
            db.execute("PRAGMA locking_mode=EXCLUSIVE")
            db.execute("BEGIN EXCLUSIVE")
            self.assertEqual((await self.raw(dict(op="state"))).status,503)
            self.assertEqual((await self.raw(event)).status,503)
        self.assertFalse(self.calls)
        self.assertTrue((await self.state())["software"])
        self.assertEqual((await self.act(await self.question(proof)))["via"],"qwen")

    def transition(self):
        for field in ("qwen","qwen_calls_per_day","qwen_budget_database"):
            self.cfg.pop(field)
        self.cfg.update(gateway_inference="transition_ag",
            llm=dict(url="http://127.0.0.1:9881/v1",model="local",display_name="loopback"))

    async def test_transition_is_explicit_and_existing_primary_only(self):
        before=self.owner()
        self.transition()
        self.assertTrue(bian_runtime.check(self.cfg).providers.transition)
        llm=self.cfg["llm"]
        with self.assertRaises(ValueError):
            bian_runtime.check({k:v for k,v in self.cfg.items() if k not in ("owner_origin","owner_database")})
        for option in (dict(gateway_inference="off"),dict(qwen=dict(enabled=False)),dict(fallback={}),
                       dict(share_context=True),dict(llm={}),dict(llm=dict(llm,cloud=True)),
                       dict(llm=dict(llm,binary="/untrusted")),dict(llm=dict(llm,url="http://other.invalid/v1")),
                       dict(llm=dict(llm,key_env="BIAN_AG_KEY")),dict(owner_database=str(self.root/"other")),
                       dict(ag=dict(self.cfg["ag"],task_mode=True))):
            with self.assertRaises(ValueError):
                bian_runtime.check(dict(self.cfg,**option))
        with self.assertRaises(ValueError):
            bian_owner.provision(self.cfg,output=self.root/"other-code",software=True)
        self.assertTrue(self.owner()==before)
        self.assertFalse(self.calls)

    async def test_transition_ag_only_once_with_separate_binding_and_revocation(self):
        before=self.owner()
        prior,old_request=await self.issue("ag")
        self.transition()
        self.cfg["cloud_calls_per_day"]=1
        await self.restart()
        state=await self.state()
        self.assertEqual((state["transition_local"],state["remote"]),("loopback",{"ag":True}))
        self.assertNotIn("online",state)
        self.assertEqual((await self.raw(await self.question(prior))).status,403)
        with self.assertRaises(ValueError):
            bian_remote.change(self.cfg,"ag",old_request,approve=True,verified=True)
        proof,request=await self.issue("ag")
        for mode in ("start","follow","task"):
            self.assertEqual((await self.raw(await self.question(proof,mode))).status,403)
        self.assertFalse(self.calls)
        self.block=asyncio.Event()
        pending=asyncio.create_task(self.act(await self.question(proof)))
        await asyncio.wait_for(self.started.wait(),2)
        bian_remote.change(self.cfg,"ag",request)
        self.block.set()
        outcome=await pending
        self.assertEqual(outcome["outcome"],"unknown")
        self.assertNotIn("仅在此页的回答",str(outcome))
        self.assertEqual((await self.raw(await self.question(proof))).status,403)
        fresh,_=await self.issue("ag")
        self.assertEqual((await self.act(await self.question(fresh)))["outcome"],"unavailable")
        self.assertEqual(len(self.calls),1)
        self.assertFalse(self.g.software.online_pairs)
        self.assertTrue(self.owner()==before)

    async def test_expiry_rotation_config_change_and_old_request(self):
        proof,request=await self.issue()
        self.cfg["qwen"]["url"]="https://127.0.0.1:9786/v1"
        self.assertEqual((await self.raw(await self.question(proof))).status,403)
        self.cfg["qwen"]["url"]="https://127.0.0.1:8144/v1"
        with closing(sqlite3.connect(self.cfg["owner_database"])) as db,db:
            db.execute("UPDATE remote_pages SET until=1")
        self.assertEqual((await self.raw(await self.question(proof))).status,403)
        self.grant()
        with self.assertRaises(ValueError):
            bian_remote.change(self.cfg,"qwen",request,approve=True,verified=True)
        self.assertEqual((await self.raw(await self.question(proof))).status,403)
        proof,_=await self.issue()
        event=await self.question(proof)
        with closing(sqlite3.connect(self.cfg["owner_database"])) as db,db:
            db.execute("UPDATE owner SET until=1")
        self.assertEqual((await self.raw(event)).status,401)
        self.assertFalse(self.calls)

    async def test_context_isolated_by_provider_proof_and_thread(self):
        q,request=await self.issue()
        ag,_=await self.issue("ag")
        for text in ("我的水壶颜色是深蓝色。","用深蓝色造句","添加便签：保密内容","我的密码是奇遇","帮我打开电脑"):
            await self.act(await self.question(q,text=text))
        self.assertFalse(self.calls)
        start=await self.act(await self.question(q,"start"))
        self.assertEqual(len(self.calls[-1][1]),2)
        follow=await self.act(await self.question(q,"follow","接着呢",ref=start["online_ref"]))
        self.assertEqual(len(self.calls[-1][1]),4)
        self.assertEqual((await self.act(await self.question(ag,"follow",ref=follow["online_ref"])))["outcome"],"denied")
        self.assertEqual(len(self.calls),2)
        result=await self.act(await self.question(ag,"start"))
        self.assertEqual(len(self.calls[-1][1]),2)
        self.thread=secrets.token_hex(16)
        self.assertEqual((await self.act(await self.question(ag,"follow",ref=result["online_ref"])))["outcome"],"denied")
        await self.act(await self.question(q,"start"))
        bian_remote.change(self.cfg,"qwen",request)
        await asyncio.sleep(1.15)
        self.assertTrue(all(item[2][1]=="ag" for item in self.g.software.online_pairs.values()))
        self.assertEqual((await self.act(await self.question(ag)))["via"],"gemini")
        await self.g.meter.drain()
        log=(self.root/"usage").read_text()
        self.assertTrue(all(s not in log+str(self.calls) for s in
                            (q["proof"],ag["proof"],request,self.headers["Authorization"][7:],*self.keys.values())))
        providers={e["external_provider"] for line in log.splitlines() for e in json.loads(line)["attempts"].values()}
        self.assertEqual(providers,{"qwen","ag"})

    async def test_limits_and_failure_never_retry_or_spill(self):
        q,_=await self.issue()
        ag,_=await self.issue("ag")
        for i,error in enumerate((TimeoutError(),bian_providers.ProviderRejected(429),
                                  bian_providers.ProviderRejected(401)),1):
            self.failure=error
            event=await self.question(q,"start")
            result=await self.act(event)
            self.assertEqual(result["outcome"],"unknown")
            self.assertEqual((await self.raw(event)).status,409)
            self.assertEqual(len(self.calls),i)
        self.failure=None
        for choice in (frame("未完","length"),frame("")):
            self.answer=choice
            self.assertEqual((await self.act(await self.question(q,"start")))["outcome"],"unknown")
        self.assertFalse(self.g.software.online_pairs)
        self.assertEqual((await self.act(await self.question(q)))["outcome"],"unavailable")
        self.assertEqual([p for p,_ in self.calls],["qwen"]*5)
        self.answer=frame()
        self.assertEqual((await self.act(await self.question(ag)))["via"],"gemini")
        self.assertEqual([sum(x.floor.values()) for x in self.g.providers.external_limits.values()],[1,5])

    async def test_revoke_during_admission_and_in_flight(self):
        q,request=await self.issue()
        limit=self.g.providers.external_limits["qwen"]
        admit=limit.admit
        async def reserve(receipt):
            ok=await admit(receipt)
            bian_remote.change(self.cfg,"qwen",request)
            return ok
        with patch.object(limit,"admit",reserve):
            self.assertEqual((await self.act(await self.question(q)))["outcome"],"unknown")
        self.assertFalse(self.calls)
        for provider in ("qwen","ag"):
            proof,request=await self.issue(provider)
            self.block=asyncio.Event()
            self.started.clear()
            pending=asyncio.create_task(self.act(await self.question(proof,"start")))
            await asyncio.wait_for(self.started.wait(),2)
            bian_remote.change(self.cfg,provider,request)
            self.block.set()
            result=await pending
            self.assertNotIn("仅在此页的回答",str(result))
            self.assertFalse(self.g.software.online_pairs)
        self.assertEqual(len(self.calls),2)
