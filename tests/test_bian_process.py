"""Two clean runtime processes and one synthetic WS peer, entirely on loopback."""

import asyncio
import json
import os
from pathlib import Path
import secrets
import socket
import sys
import tempfile
import unittest

import aiohttp

ROOT = Path(__file__).resolve().parents[1]


def three_ports():
    bound = []
    try:
        for _ in range(3):
            sock = socket.socket()
            sock.bind(("127.0.0.1", 0))
            bound.append(sock)
        return [s.getsockname()[1] for s in bound]
    finally:
        for s in bound:
            s.close()


class SplitRuntime(unittest.IsolatedAsyncioTestCase):
    def stage(self, name):
        """Optional timing hook for the bounded distribution matrix."""

    async def start(self, role, base, config, credentials):
        root = Path(os.getenv("BIAN_TEST_" + role.upper() + "_PACKAGE", ROOT))
        entry = root / "server/bian_runtime.py"
        exe = (
            root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        )
        folder = base / role
        folder.mkdir(exist_ok=True)
        path = folder / "settings.toml"
        path.write_text(config, encoding="utf8")
        system = {
            k: os.environ[k]
            for k in ("PATH", "SYSTEMROOT", "WINDIR")
            if k in os.environ
        }
        env = dict(
            system,
            HOME=str(folder),
            USERPROFILE=str(folder),
            TMPDIR=str(folder),
            **credentials,
        )
        # -I ignores user site, inherited Python paths and working-directory modules.
        code = "import sys,runpy;sys.path.insert(0,sys.argv.pop(1));runpy.run_module('bian_runtime',run_name='__main__')"
        proc = await asyncio.create_subprocess_exec(
            str(exe) if root != ROOT else sys.executable,
            "-I",
            "-B",
            "-c",
            code,
            str(entry.parent),
            str(path),
            cwd=folder,
            env=env,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )

        async def cleanup():
            if proc.returncode is None:
                proc.terminate()
                try:
                    await asyncio.wait_for(proc.wait(), 3)
                except TimeoutError:
                    proc.kill()
                    await proc.wait()

        self.addAsyncCleanup(cleanup)
        return proc

    async def test_hub_without_bridge_or_optional_memory_survives_restart(self):
        # Reserve but never listen on the optional service port. No user service.
        temp = self.enterContext(tempfile.TemporaryDirectory())
        reserved = self.enterContext(socket.socket())
        reserved.bind(("127.0.0.1",0))
        port,_,_ = three_ports()
        auth = secrets.token_urlsafe(32)
        config = (f'role="hub"\nprofile="offline"\nagent=true\ndatabase="facts.db"\nhub_port={port}\n'
                  f'hindsight="http://127.0.0.1:{reserved.getsockname()[1]}"\n')
        async with aiohttp.ClientSession(trust_env=False,headers={"Authorization":"Bearer "+auth},
                timeout=aiohttp.ClientTimeout(total=4)) as http:
            async def boot():
                proc = await self.start("hub", Path(temp), config,dict(BIAN_DESKTOP_TOKEN=auth))
                async with asyncio.timeout(8):
                    while proc.returncode is None:
                        try:
                            async with http.get(f"http://127.0.0.1:{port}/api/v4/state") as response:
                                if response.status==200:
                                    return proc
                        except aiohttp.ClientConnectionError:
                            pass
                        await asyncio.sleep(.03)
                self.fail("packaged hub failed to start")

            async def chat(message, **fields):
                async with http.post(f"http://127.0.0.1:{port}/api/v4/chat",json=dict(message=message,**fields)) as r:
                    self.assertEqual(r.status,200)
                    return (await r.json())["reply"]

            async def approve(task):
                self.assertIn("待确认",await chat(task))
                code = (await chat("查看任务")).split("确认任务")[1][:6]
                return await chat("确认任务"+code)

            first = await boot()
            consent = secrets.token_hex(16)
            self.assertIn("已开启",await chat("开启记忆对照",event_id=consent))
            self.assertIn("本机记忆仍可用",await approve("记住我的颜色是紫色并核对"))
            self.assertEqual("紫色",await chat("我的颜色是什么"))
            first.terminate()
            await asyncio.wait_for(first.wait(),4)
            await boot()
            async with http.post(f"http://127.0.0.1:{port}/api/v4/stream",
                                 json=dict(message="开启记忆对照",event_id=consent)) as repeated:
                self.assertEqual(repeated.status,409)
            self.assertEqual("紫色",await chat("我的颜色是什么"))
            self.assertIn("待清理",await approve("更正我的颜色是蓝色并核对"))
            self.assertEqual("蓝色",await chat("我的颜色是什么"))
            self.assertIn("待清理",await approve("忘记我的颜色"))
            self.assertIn("未保存",await chat("我的颜色是什么"))
            self.assertIn("未确认清除",await chat("记忆对照结果"))

    async def test_packaged_roundtrip_and_unpair(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.ports = voice, ota, hub = three_ports()
        link, desktop, token = [secrets.token_urlsafe(32) for _ in range(3)]
        cloud = dict(
            BIAN_LINK_TOKEN=link,
            BIAN_ROVER_TOKEN=token,
            BIAN_CLIENT_ID="synthetic",
            BIAN_DEVICE_ID="test-unit",
        )
        pc = dict(BIAN_LINK_TOKEN=link, BIAN_DESKTOP_TOKEN=desktop)
        ws = f"ws://127.0.0.1:{voice}"
        api = f"http://127.0.0.1:{hub}/api/v4/"
        gateway = f'role="gateway"\nagent=true\nbridge=true\nmove=false\ntext_input=true\nvoice_port={voice}\nota_port={ota}\nadvertise="{ws}/xiaozhi/v1/"\n'
        if os.getenv("BIAN_TEST_OPUS"):
            gateway += "libopus=" + json.dumps(os.environ["BIAN_TEST_OPUS"]) + "\n"
        windows = f'role="hub"\nprofile="synthetic"\nmove=false\nagent=true\ndatabase="test.db"\nhub_port={hub}\nbridge_url="{ws}/bian/hub"\n'
        self.stage("launch")
        gw = await self.start("gateway", base, gateway, cloud)
        desk = await self.start("hub", base, windows, pc)
        self.stage("ready")
        auth = {"Authorization": "Bearer " + desktop}
        vehicle = {"Device-Id": "test-unit", "Client-Id": "synthetic"}
        async with aiohttp.ClientSession(
            trust_env=False, timeout=aiohttp.ClientTimeout(total=3)
        ) as http:

            async def post(endpoint, **kwargs):
                async with http.post(api + endpoint, headers=auth, json=kwargs) as r:
                    self.assertEqual(r.status, 200)
                    return await r.json()

            async with asyncio.timeout(12):
                while True:
                    self.assertIsNone(gw.returncode)
                    self.assertIsNone(desk.returncode)
                    try:
                        async with http.get(f"http://127.0.0.1:{voice}/ready") as r:
                            if r.status == 200 and (await r.json())["bridge"]:
                                break
                    except aiohttp.ClientConnectionError:
                        pass
                    await asyncio.sleep(0.05)
            self.stage("connect")
            async with http.post(
                f"http://127.0.0.1:{ota}/xiaozhi/ota/", headers=vehicle, json={}
            ) as r:
                offer = await r.json()
                self.assertNotIn("firmware", offer)
                self.assertEqual(offer["websocket"]["url"], ws + "/xiaozhi/v1/")
            vehicle["Authorization"] = "Bearer " + token
            async with http.ws_connect(ws + "/xiaozhi/v1/", headers=vehicle) as car:
                await car.send_json(
                    dict(
                        type="hello",
                        transport="websocket",
                        audio_params=dict(
                            format="opus",
                            sample_rate=16000,
                            channels=1,
                            frame_duration=60,
                        ),
                    )
                )
                self.assertEqual((await car.receive_json(timeout=2))["type"], "hello")

                async with http.get(f"http://127.0.0.1:{voice}/ready") as r:
                    state = await r.json()
                    self.assertTrue(state["device"])
                    self.assertFalse(state["motion"] or state["voice_stop_protection"])
                self.stage("exchange")

                async def ask(text):
                    await car.send_json(dict(type="listen", state="text", text=text))
                    packets = [await car.receive_json(timeout=2) for _ in range(3)]
                    self.assertEqual(
                        [p["state"] for p in packets],
                        ["start", "sentence_start", "stop"],
                    )
                    return packets[1]["text"]

                self.assertIn("配对", await ask("彼岸记住我的颜色是蓝色并核对"))
                async with http.get(api + "state", headers=auth) as r:
                    candidate = (await r.json())["candidate"]
                self.assertTrue(candidate)
                await post("update", op="pair", value=candidate)
                self.assertIn("待确认", await ask("彼岸记住我的颜色是蓝色并核对"))
                detail = await post("chat", message="查看任务")
                self.assertTrue(detail["private"])
                code = detail["reply"].split("确认任务")[1][:6]
                self.assertIn(
                    "已保存", (await post("chat", message="确认任务" + code))["reply"]
                )
                self.assertEqual(
                    (await post("chat", message="我的颜色是什么"))["reply"], "蓝色"
                )
                await post("update", op="pair", value="")
                self.assertIn("配对", await ask("彼岸安排听歌并核对"))
                self.assertIn("关闭", await ask("彼岸前进"))
                self.stage("disconnect")
            async with asyncio.timeout(2):
                while True:
                    async with http.get(f"http://127.0.0.1:{voice}/ready") as r:
                        self.assertEqual(r.status, 200)
                        if not (await r.json())["device"]:
                            break
                    await asyncio.sleep(.02)
            self.stage("reap")
