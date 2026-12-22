"""Check two trusted generations of installed host kits, with an isolated DesktopClient."""
import argparse
import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import secrets
import tempfile
import unittest
from unittest.mock import patch

import aiohttp

from desktop_fixture import build_client, run_client
from test_bian_process import SplitRuntime, enrollment, three_ports


class Upgrade(unittest.IsolatedAsyncioTestCase):
    start = SplitRuntime.start

    async def asyncSetUp(self):
        self.desktop = await build_client(self)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root/"gateway").mkdir()
        self.http = await self.enterAsyncContext(aiohttp.ClientSession(
            trust_env=False, timeout=aiohttp.ClientTimeout(total=4)))
        self.token, self.revoke = enrollment(self.root/"gateway"/"registry.db","fixture","alpha")
        self.link, self.local = secrets.token_hex(32), secrets.token_hex(32)
        self.headers = {"Authorization":"Bearer "+self.local}

    async def state(self):
        async with self.http.get(self.api+"state",headers=self.headers) as reply:
            reply.raise_for_status()
            return await reply.json()

    async def pair(self, value, expected=200):
        self.assertIsNotNone(value)
        async with self.http.post(self.api+"update",headers=self.headers,
                                  json=dict(op="pair",value=value)) as reply:
            self.assertEqual(reply.status,expected)

    async def desktop_action(self, action):
        return await run_client(self.desktop,str(self.port),action,BIAN_HUB_PORT=str(self.port),
                                BIAN_DESKTOP_TOKEN=self.local,BIAN_ROVER_URL=self.base+"/")

    async def who(self):
        await self.sock.send_json(dict(type="listen",state="text",text="彼岸我叫什么",
                                       event_id=secrets.token_hex(16)))
        messages = [await self.sock.receive_json(timeout=2) for _ in range(3)]
        # A tool call is never an acceptable substitute for a read-only response.
        self.assertEqual([m.get("state") for m in messages],["start","sentence_start","stop"])
        return messages[1]["text"]

    @asynccontextmanager
    async def versions(self, gateway, hub):
        voice, ota, self.port = three_ports()
        self.base = f"http://127.0.0.1:{voice}"
        self.api = f"http://127.0.0.1:{self.port}/api/v4/"
        ws = f"ws://127.0.0.1:{voice}"
        both = 'share_context=true\nmove=false\n'
        cloud = (both + 'role="gateway"\nbridge=true\nregistry="registry.db"\ntext_input=true\n'
                 + f'voice_port={voice}\nota_port={ota}\nadvertise="{ws}/xiaozhi/v1/"\n'
                 + 'libopus='+json.dumps(str(args.opus))+'\n')
        windows = (both + 'role="hub"\nprofile="trial"\ndatabase="test.db"\n'
                   + f'hub_port={self.port}\nbridge_url="{ws}/bian/hub"\n')
        with patch.dict(os.environ, BIAN_TEST_GATEWAY_PACKAGE=str(gateway),BIAN_TEST_HUB_PACKAGE=str(hub)):
            g = await self.start("gateway",self.root,cloud,dict(BIAN_LINK_TOKEN=self.link,
                                 BIAN_DEVICE_ID="fixture",BIAN_CLIENT_ID="alpha"))
            h = await self.start("hub",self.root,windows,dict(BIAN_LINK_TOKEN=self.link,
                                 BIAN_DESKTOP_TOKEN=self.local),simulate_apps=True)
        try:
            async with asyncio.timeout(8):
                while True:
                    self.assertIsNone(g.returncode)
                    self.assertIsNone(h.returncode)
                    try:
                        async with self.http.get(self.base+"/health") as r:
                            if (await r.json())["bridge"]:
                                break
                    except aiohttp.ClientConnectionError:
                        pass
                    await asyncio.sleep(.025)
            async with self.http.ws_connect(ws+"/xiaozhi/v1/",headers={
                    "Device-Id":"fixture","Client-Id":"alpha","Authorization":"Bearer "+self.token}) as self.sock:
                await self.sock.send_json(dict(type="hello",transport="websocket",
                    audio_params=dict(format="opus",sample_rate=16000,channels=1,frame_duration=60)))
                self.assertEqual((await self.sock.receive_json(timeout=2))["type"],"hello")
                yield
        finally:
            for process in (h,g):
                if process.returncode is None:
                    process.terminate()
                    await asyncio.wait_for(process.wait(),4)
        self.assertFalse((self.root/"hub"/"launches").exists())

    async def wait_offer_or_active(self):
        async with asyncio.timeout(2):
            while True:
                state = await self.state()
                if state.get("candidate") or state.get("pairing",{}).get("authorized"):
                    return state
                await asyncio.sleep(.01)

    async def test_migration(self):
        async with self.versions(args.previous_gateway,args.previous_hub):
            saved = (await self.wait_offer_or_active())["candidate"]
            self.assertIn(len(saved),(12,32))
            await self.pair(saved)
            async with self.http.post(self.api+"chat",headers=self.headers,
                                      json=dict(message="记住我叫测试丙")) as resp:
                resp.raise_for_status()
            self.assertEqual(await self.who(),"测试丙")

        for old_cloud in (True,False):
            async with self.versions(args.previous_gateway if old_cloud else args.gateway,
                                     args.hub if old_cloud else args.previous_hub):
                upgraded = self.api.split("/api/")[0] if old_cloud else self.base
                async with self.http.get(upgraded+"/ready") as resp:
                    self.assertEqual(resp.status,503)
                    self.assertEqual((await resp.json())["pairing_protocol"],"upgrade_required")
                self.assertIn("成套升级",await self.desktop_action("pair-state"))
                self.assertNotIn("测试丙",await self.who())
                await self.pair(saved,400)
                if old_cloud:
                    state = await self.state()
                    self.assertFalse(state["prefs"]["paired"] or state["pairing"]["authorized"])

        async with self.versions(args.gateway,args.hub):
            state = await self.wait_offer_or_active()
            self.assertFalse(state["pairing"]["authorized"], "pre-upgrade consent reused")
            original = state["candidate"]
            await self.pair("")
            self.assertIsNone((await self.state())["candidate"])
            self.assertIn("确认配对",await self.desktop_action("rediscover"))
            await self.pair(original,400)
            await self.pair(saved,400)
            self.assertNotIn("测试丙",await self.who())
            self.assertIn("已配对",await self.desktop_action("confirm"))
            self.assertEqual(await self.who(),"测试丙")

        async with self.versions(args.gateway,args.hub):
            state = await self.wait_offer_or_active()
            self.assertTrue(state["pairing"]["authorized"])
            self.assertEqual(await self.who(),"测试丙")
            self.revoke()
            async with asyncio.timeout(2):
                while (await self.state())["pairing"]["online"]:
                    await asyncio.sleep(.02)
            self.assertNotIn("已配对",await self.desktop_action("pair-state"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("previous-gateway","previous-hub","gateway","hub","opus"):
        parser.add_argument("--"+flag,required=True,type=lambda path:Path(path).resolve(strict=True))
    args = parser.parse_args()
    unittest.main(argv=["pairing_upgrade"],defaultTest="Upgrade.test_migration")
