"""Synthetic software grants, local endpoints and a mocked upstream. No real key."""
import asyncio
import json
import os
import secrets
import unittest
from unittest.mock import patch

import test_bian_owner as fixture
import bian_meter
import bian_owner
import bian_providers as providers
import bian_runtime
from bian_gateway import Gateway


def frame(text="下雨了", finish="stop", reasoning=183, **extra):
    count = 384 if finish=="length" else 211
    prompt = 322 if finish=="length" else 312
    return dict(choices=[dict(finish_reason=finish,message=dict(role="assistant",content=text,**extra))],
                usage=dict(prompt_tokens=prompt,completion_tokens=count,total_tokens=prompt+count,
                           completion_tokens_details=dict(reasoning_tokens=reasoning)))


class Relay(unittest.IsolatedAsyncioTestCase):
    client, state, event, act, raw, model = (getattr(fixture.Owner, name) for name in
                                           ("client","state","event","act","raw","model"))

    async def asyncSetUp(self):
        # No robot, desktop, bridge, public sockets or pre-existing credentials.
        import tempfile
        from pathlib import Path
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        env = patch.dict(os.environ, CREDENTIALS_DIRECTORY=str(self.root))
        env.start()
        self.addCleanup(env.stop)
        self.secret = secrets.token_urlsafe(32)
        self.file = self.root/"BIAN_AG_KEY"
        self.file.write_text(self.secret)
        self.file.chmod(0o600)
        self.headers = dict(Host="companion.invalid",Origin=fixture.ORIGIN)
        self.hits = []
        self.cfg = dict(role="gateway",software_only=True,software_owner=True,owner_origin=fixture.ORIGIN,
                        owner_database=str(self.root/"owner"),cloud_calls_per_day=25,
                        budget_database=str(self.root/"budget"),journal=str(self.root/"log"),
                        llm=dict(await self.model(),display_name="Qwen2.5 0.5B"),
                        ag=dict(enabled=True,cloud=True,url="https://relay.invalid/v1",credential="BIAN_AG_KEY",
                                model="synthetic",max_tokens=256,task_mode=True))
        self.thread = secrets.token_hex(16)
        self.upstream = []
        self.result = frame()
        self.error = None
        self.block = None
        self.called = asyncio.Event()
        real = providers.request
        async def send(cfg,path,**kwargs):
            if cfg.get("cloud") is not True:
                self.assertTrue(cfg["url"].startswith("http://127.0.0.1:"))
                return await real(cfg,path,**kwargs)
            self.assertEqual((cfg["url"],path),("https://relay.invalid/v1","/chat/completions"))
            self.assertTrue(kwargs["bearer"]==self.secret)
            self.assertEqual(kwargs["json"]["max_tokens"],256)
            self.assertNotIn("tools",kwargs["json"])
            self.upstream.append(kwargs["json"])
            kwargs["attempt"]["wire"]="sending"
            self.called.set()
            if self.block:
                await self.block.wait()
            if self.error:
                raise self.error
            kwargs["attempt"]["wire"]="complete"
            return json.dumps(self.result).encode()
        mock = patch.object(providers,"request",send)
        mock.start()
        self.addCleanup(mock.stop)
        self.grant()
        await self.restart()

    async def restart(self):
        self.g = bian_runtime.check(self.cfg)
        self.server = await self.client(self.g.application("voice"))
        self.addAsyncCleanup(self.g.meter.drain)

    def grant(self,online=True):
        path = self.root/secrets.token_hex(8)
        bian_owner.provision(self.cfg,output=path,software=True,online=online)
        self.headers["Authorization"]="Bearer "+path.read_text().strip()

    async def chat(self,text="写一句天气感想",mode="once",**kwargs):
        if mode:
            kwargs["ag"]=mode
        return await self.act(await self.event("chat",thread=self.thread,text=text,**kwargs))

    async def test_disabled_revoked_and_bad_combinations(self):
        self.grant(False)
        self.assertNotIn("online",await self.state())
        event = await self.event("chat",ag="once",text="问题",thread=self.thread)
        self.assertEqual((await self.raw(event)).status,403)
        self.grant()
        self.cfg["ag"]["enabled"]=False
        await self.restart()
        self.assertNotIn("online",await self.state())
        event = await self.event("chat",ag="once",text="问题",thread=self.thread)
        self.assertEqual((await self.raw(event)).status,403)
        self.cfg["ag"]["enabled"]=True
        await self.restart()
        for extra in (dict(windows="1"*64),dict(permit="2"*32,route="3"*64),dict(history=[]),dict(model="x")):
            event = await self.event("chat",ag="once",text="问题",thread=self.thread,**extra)
            self.assertEqual((await self.raw(event)).status,400)
        self.assertFalse(self.upstream)

    async def test_configuration_and_secret_isolation(self):
        for change in (dict(role="hub"),dict(software_only=False),dict(cloud_calls_per_day=0),
                       dict(ag={**self.cfg["ag"],"url":"http://relay.invalid/v1"}),
                       dict(ag={**self.cfg["ag"],"key_env":"UNSAFE"}),
                       dict(ag={**self.cfg["ag"],"max_tokens":4096})):
            with self.assertRaises(ValueError):
                providers.Providers(dict(self.cfg,**change))
        state = str(await self.state())
        for value in (self.secret, "relay.invalid","BIAN_AG_KEY","synthetic"):
            self.assertNotIn(value,state)
        self.file.unlink()
        with self.assertRaises(ValueError):
            providers.Providers(self.cfg)
        self.assertEqual((await self.chat())["outcome"],"unknown")
        self.assertFalse(self.upstream)

    async def test_private_credential_exposed_after_start_is_not_cached_or_forwarded(self):
        self.file.chmod(0o440)  # real group read, no service-only ACL
        result=await self.chat()
        self.assertEqual(result["outcome"],"unknown")
        self.assertFalse(self.upstream or self.hits)
        self.assertEqual((await self.chat(mode=None))["via"],"gateway_model")
        self.assertTrue(self.hits)
        self.assertFalse(self.upstream)
        await self.g.meter.drain()
        self.assertTrue(self.secret not in str(result)+(self.root/"log").read_text())

    async def test_route_precedence_and_single_use_history(self):
        self.assertEqual((await self.chat("仅本地甲",None))["via"],"gateway_model")
        self.assertEqual((await self.chat("聊聊晚风","task"))["via"],"local_task")
        self.assertEqual((await self.chat("我的水壶颜色是深蓝色。"))["source"],"fact")
        self.assertEqual((await self.chat("水壶是什么颜色？"))["source"],"fact")
        for text in ("记一条便签：秘密","添加待办：图书","帮我打开电脑","我的访问码是甲乙丙","bearer ABC","用深蓝色造句"):
            self.assertEqual((await self.chat(text))["outcome"],"denied")
        self.assertFalse(self.upstream)
        self.assertEqual((await self.chat("怎么判断湿度？","task"))["via"],"gemini")
        first = await self.chat("日落时分","start")
        ref = first["online_ref"]
        self.assertEqual(len(self.upstream[-1]["messages"]),2)
        for i in range(3):
            ref=(await self.chat("后来"+str(i),"follow",ref=ref))["online_ref"]
            self.assertEqual(len(self.upstream[-1]["messages"]),min(4+2*i,6))
        self.assertEqual((await self.chat("还有呢","follow",ref=first["online_ref"]))["outcome"],"denied")
        self.assertNotIn("online_ref",await self.chat("新问题"))
        self.assertEqual(len(self.upstream[-1]["messages"]),2)
        for content in ("仅本地甲","聊聊晚风","深蓝色","图书","秘密","ABC","回答样本"):
            self.assertNotIn(content,str(self.upstream))
        self.assertNotIn("日落时分",str(self.g.software.threads))

    async def test_end_and_identity_change_cut_history(self):
        first = await self.chat("第一段","start")
        ref = first["online_ref"]
        await self.act(dict(op="end_online",thread=self.thread,ref=ref))
        self.assertEqual((await self.chat(mode="follow",ref=ref))["outcome"],"denied")
        ref=(await self.chat("第二段","start"))["online_ref"]
        old=self.thread
        self.thread=secrets.token_hex(16)
        self.assertEqual((await self.chat(mode="follow",ref=ref))["outcome"],"denied")
        self.thread=old
        self.grant()
        self.assertEqual((await self.chat(mode="follow",ref=ref))["outcome"],"denied")
        self.assertEqual(len(self.upstream),2)

    async def test_real_usage_without_double_counting_or_body_logging(self):
        self.g.meter.prices=dict(input=0,cached=0,output=0)
        visible="一二三四五六"*100
        self.result=frame(visible,"length",reasoning_content="思考不可见")
        result=await self.chat("提问标记","start")
        self.assertEqual((result["via"],result["message"],result["outcome"]),("gemini_partial",visible,"unknown"))
        self.result=frame("","length",384,reasoning_content="思考不可见")
        empty=await self.chat()
        self.assertEqual(empty["outcome"],"unknown")
        self.assertNotIn("思考不可见",str(empty))
        self.assertFalse(self.g.software.online_pairs or self.g.software.threads)
        await self.g.meter.drain()
        log=(self.root/"log").read_text()
        for value in (self.secret,"提问标记","思考不可见",visible,"relay.invalid"):
            self.assertNotIn(value,log)
        attempts=[json.loads(row)["attempts"]["0"] for row in log.splitlines()]
        self.assertEqual([a["reasoning"] for a in attempts],[183,384])
        self.assertTrue(all(a["cost"] is None and a["units"]==dict(input=322,cached=0,output=384) for a in attempts))
        self.assertEqual((await self.state())["usage"]["unpriced"],2)
        self.assertEqual(bian_meter.summarize(log.splitlines())["units"]["output"],768)

    async def test_budget_before_request_and_local_fallback_only_by_policy(self):
        self.cfg["cloud_calls_per_day"]=1
        await self.restart()
        data=await self.event("chat",text="提问标记",ag="once",thread=self.thread)
        self.error=providers.ProviderRejected(401)
        self.assertIn("鉴权失败",(await self.act(data))["message"])
        self.assertEqual((await self.raw(data)).status,409)
        self.assertIn("限额",(await self.chat())["message"])
        self.cfg["ag"]["local_on_limit"]=True
        await self.restart()
        data["view"]=(await self.state())["view"]
        self.assertEqual((await self.raw(data)).status,409)
        self.assertEqual((await self.chat())["via"],"local_limit")
        self.assertEqual((len(self.upstream),len(self.hits)),(1,1))
        self.assertNotIn("提问标记",str(self.hits))

    async def test_timeout_rejections_injection_and_actions_never_retry(self):
        for error in (providers.ProviderRejected(429),providers.ProviderRejected(500),TimeoutError()):
            self.error=error
            self.assertEqual((await self.chat())["outcome"],"unknown")
        self.error=None
        for result in (frame(self.secret),frame("<think>危险"),frame(""),frame("已安排提醒"),
                       frame(tool_calls=[dict(name="todo")]),frame("我已打开电脑","length")):
            self.result=result
            self.assertNotEqual((await self.chat(mode="start"))["outcome"],"replied")
        self.assertEqual(len(self.upstream),9)
        self.assertFalse(self.hits or self.g.software.online_pairs)

    async def test_late_answer_after_rotation_never_becomes_history(self):
        self.block=asyncio.Event()
        event=await self.event("chat",text="样本",ag="start",thread=self.thread)
        sending=asyncio.create_task(self.raw(event))
        await asyncio.wait_for(self.called.wait(),2)
        self.assertEqual((await self.raw(dict(event,id=secrets.token_hex(16)))).status,429)
        self.grant()
        self.block.set()
        self.assertEqual((await sending).status,401)
        self.assertEqual(len(self.upstream),1)
        self.assertFalse(self.g.software.online_pairs)

    async def test_cancel_after_dispatch_consumes_one_slot_and_fences_replay(self):
        self.block=asyncio.Event()
        event=await self.event("chat",text="普通问题",ag="start",thread=self.thread)
        console=self.g.software
        pending=asyncio.create_task(console.command(event,console.account))
        await asyncio.wait_for(self.called.wait(),2)
        pending.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await pending
        self.assertEqual((await self.raw(event)).status,409)
        self.assertFalse(console.busy or console.online_pairs or self.hits)
        self.assertEqual(len(self.upstream),1)
        self.assertEqual(sum(self.g.providers.budget.floor.values()),1)

    async def test_revocation_during_budget_reservation_blocks_dispatch(self):
        admit=self.g.providers.budget.admit
        async def reserve(receipt):
            admitted=await admit(receipt)
            bian_owner.provision(self.cfg,software=True)
            return admitted
        with patch.object(self.g.providers.budget,"admit",reserve):
            event=await self.event("chat",text="普通问题",ag="once",thread=self.thread)
            self.assertEqual((await self.raw(event)).status,401)
        self.assertFalse(self.upstream or self.hits)
