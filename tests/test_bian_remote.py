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
        async def fake(cfg,path,**kwargs):
            provider="ag" if cfg["model"]=="gemini-test" else "qwen"
            self.assertEqual(path,"/chat/completions")
            self.assertEqual(cfg,self.cfg[provider])
            self.assertTrue(kwargs["bearer"]==self.keys[provider])
            body=kwargs["json"]
            self.assertEqual(set(body),{"model","messages","max_tokens","stream"})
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
