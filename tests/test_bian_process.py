"""Two clean runtime processes and one synthetic WS peer, entirely on loopback."""

import asyncio
import csv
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


def enrollment(database, device, client):
    # Only temporary credentials. The two services run their own installed code.
    sys.path.insert(0, str(ROOT/"server"))
    try:
        from bian_identity import enroll
    finally:
        sys.path.pop(0)
    row = dict(device=device, client=client, ws="wss://localhost/xiaozhi/v1/",
               ota="https://localhost/xiaozhi/ota/")
    out = database.with_name(client+".csv")
    enroll(database,"enroll",row,out)
    with out.open() as stream:
        token = next(v[3] for v in csv.reader(stream) if v[0]=="token")
    return token, lambda: enroll(database,"revoke",row)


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

    async def start(self, role, base, config, credentials, *, simulate_apps=False):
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
        code = "import sys,runpy;sys.path.insert(0,sys.argv.pop(1))\n"
        if simulate_apps:
            self.assertEqual(role,"hub")
            # Replace only the two OS calls before Hub imports its default callbacks.
            code += """
import bian_apps
from pathlib import Path
def launch(name):
    assert name == 'qqmusic'
    with Path('launches').open('ab') as stream:
        stream.write(b'1')
bian_apps.launch = launch
bian_apps.probe = lambda name: name == 'qqmusic' and Path('launches').exists()
"""
        code += "runpy.run_module('bian_runtime',run_name='__main__')"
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

    async def test_registry_device_before_hub_revoke_restart_and_repair(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (base/"gateway").mkdir()
        db = base/"gateway"/"registry.db"
        link, desktop = secrets.token_hex(32), secrets.token_hex(32)
        auth = {"Authorization":"Bearer "+desktop}
        from aiohttp import web
        from aiohttp.test_utils import TestServer
        calls = []
        async def count(request):
            calls.append(request.method)
            return web.Response(status=503)
        sink = web.Application()
        sink.router.add_route("*", "/{tail:.*}", count)
        server = await self.enterAsyncContext(TestServer(sink, host="127.0.0.1"))
        target = str(server.make_url("/")).rstrip("/")
        launches = base/"hub"/"launches"
        device = "synthetic-unit"
        http = await self.enterAsyncContext(aiohttp.ClientSession(
            trust_env=False, timeout=aiohttp.ClientTimeout(total=3)))

        async def wait_state(proc, address, headers, check, timeout=8):
            async with asyncio.timeout(timeout):
                while True:
                    self.assertIsNone(proc.returncode)
                    try:
                        async with http.get(address,headers=headers) as resp:
                            self.assertEqual(resp.status,200)
                            state = await resp.json()
                            if check(state):
                                return state
                    except aiohttp.ClientConnectionError:
                        pass
                    await asyncio.sleep(.025)

        async def post(endpoint, **payload):
            async with http.post(api+endpoint,headers=auth,json=payload) as resp:
                self.assertEqual(resp.status,200)
                return await resp.json()

        async def chat(message):
            return (await post("stream", message=message, event_id=secrets.token_hex(16)))["reply"]

        async def connect():
            sock = await http.ws_connect(ws+"/xiaozhi/v1/",headers=headers)
            self.addAsyncCleanup(sock.close)
            await sock.send_json(dict(type="hello",uplink="button-half-v1",features=dict(mcp=True),
                audio_params=dict(format="opus",sample_rate=16000,channels=1,frame_duration=60)))
            sid = (await sock.receive_json(timeout=2))["session_id"]
            for result in (dict(protocolVersion="2024-11-05"),
                           dict(tools=[dict(name=n) for n in ("self.chassis.move",
                               "self.chassis.get_status","self.get_device_status")])):
                packet = await sock.receive_json(timeout=2)
                await sock.send_json(dict(type="mcp", session_id=sid,
                    payload=dict(jsonrpc="2.0", id=packet["payload"]["id"], result=result)))
            return sock

        async def say(message, volume=None):
            await car.send_json(dict(type="listen",state="text",text="彼岸"+message,
                                     event_id=secrets.token_hex(16)))
            if volume is not None:
                packet = await car.receive_json(timeout=2)
                rpc = packet["payload"]
                self.assertEqual(rpc["method"],"tools/call")
                self.assertEqual(rpc["params"], dict(name="self.get_device_status",arguments={}))
                text = json.dumps(dict(audio_speaker=dict(volume=volume)))
                await car.send_json(dict(type="mcp",session_id=packet["session_id"],
                    payload=dict(jsonrpc="2.0",id=rpc["id"],result=dict(
                        content=[dict(type="text",text=text)],isError=False))))
            packets = [await car.receive_json(timeout=2) for _ in range(3)]
            self.assertEqual([p["state"] for p in packets],["start","sentence_start","stop"])
            return packets[1]["text"]

        async def offer(text):
            self.assertIn("待确认",await say(text))
            return "确认任务"+(await chat("查看任务")).split("确认任务")[1][:6]

        for client in ("first","next"):
            voice, ota, hub = three_ports()
            ws = f"ws://127.0.0.1:{voice}"
            health = f"http://127.0.0.1:{voice}/health"
            api = f"http://127.0.0.1:{hub}/api/v4/"
            token, revoke = enrollment(db,device,client)
            headers = {"Device-Id":device,"Client-Id":client,"Authorization":"Bearer "+token}
            both = 'agent=true\nshare_context=true\nmove=false\n'
            gateway = (both + 'role="gateway"\nbridge=true\nregistry="registry.db"\ntext_input=true\n'
                       + f'voice_port={voice}\nota_port={ota}\nadvertise="{ws}/xiaozhi/v1/"\n')
            if os.getenv("BIAN_TEST_OPUS"):
                gateway += "libopus="+json.dumps(os.environ["BIAN_TEST_OPUS"])+"\n"
            gw = await self.start("gateway",base,gateway,dict(BIAN_LINK_TOKEN=link,
                                  BIAN_DEVICE_ID=device,BIAN_CLIENT_ID=client))
            await wait_state(gw,health,{},lambda d: not d["bridge"])
            car = await connect()
            await wait_state(gw,health,{},lambda d: d["device"] and not d["bridge"])
            windows = (both + 'role="hub"\nprofile="trial"\ndatabase="trial.db"\n'
                       + f'hub_port={hub}\nbridge_url="{ws}/bian/hub"\n'
                       + f'apps=["qqmusic"]\nhindsight="{target}"\n')
            desk = await self.start("hub",base,windows,dict(BIAN_LINK_TOKEN=link,BIAN_DESKTOP_TOKEN=desktop),
                                    simulate_apps=True)
            state = await wait_state(desk,api+"state",auth,lambda d:d["candidate"])
            if client == "next":
                self.assertEqual(state["pairing"]["stored"],"saved")
                self.assertFalse(state["prefs"]["paired"] or state["pairing"]["authorized"])
                previous = state["candidate"]
                await post("update",op="pair",value="")
                cleared = await wait_state(desk,api+"state",auth,lambda d:not d["candidate"])
                self.assertEqual(cleared["pairing"]["status"],"unpaired")
                await post("update",op="discover")
                state = await wait_state(desk,api+"state",auth,lambda d:d["candidate"])
                self.assertNotEqual(previous,state["candidate"])
                self.assertFalse(state["pairing"]["authorized"])
                async with http.post(api+"update",headers=auth,json=dict(op="pair",value=previous)) as stale:
                    self.assertEqual(stale.status,400)
                self.assertFalse((await post("manual",op="prepare"))["ok"])
                self.assertEqual(calls,[])
                self.assertEqual(launches.read_bytes(),b"1")
                self.assertNotIn("测试甲",await say("我叫什么"))
                self.assertNotIn("已保存",await chat(code))
                self.assertIn("未保存",await chat("我的颜色是什么"))
            await post("update",op="pair",value=state["candidate"])
            if client == "first":
                await chat("记住我叫测试甲")
            self.assertEqual(await say("我叫什么"),"测试甲")
            self.assertEqual(await say("音量是多少",35),"音量35。")
            self.assertEqual(await say("，那音量呢？",37),"音量37。")
            self.assertIn("没有提供电量",await say("电量是多少",35))
            if client == "next":
                self.assertNotIn("已保存",await chat(code))
                fresh = await offer("记住我的颜色是绿色并核对")
                self.assertIn("已保存",await chat(fresh))
                self.assertEqual(await chat("我的颜色是什么"),"绿色")
                self.assertEqual(calls,[])
                await chat("开启记忆对照")
                confirmed = await offer("更正我的颜色是紫色并核对")
                self.assertIn("对照写入未确认",await chat(confirmed))
                self.assertEqual(calls,["POST"])
                return
            stale = await offer("安排听歌并核对")
            await car.close()
            car = await connect()
            self.assertIn("重新发起",await chat(stale))
            self.assertFalse(launches.exists())
            approved = await offer("安排听歌并核对")
            self.assertIn("已核对应用正在运行",await chat(approved))
            await chat(approved)
            self.assertEqual(launches.read_bytes(),b"1")
            await chat("开启本机提醒")
            expired = await offer("5分钟后提醒我喝水")
            await car.close()
            await wait_state(gw,health,{},lambda d:not d["device"] and d["uplink"]=="disconnected",timeout=2)
            self.assertEqual((await post("revoke"))["outcome"],"unknown")
            car = await connect()
            self.assertNotIn("已安排",await chat(expired))
            self.assertIn("已开启",await chat("开启记忆对照"))
            code = await offer("记住我的颜色是蓝色并核对")
            revoke()
            await car.receive(timeout=2)
            self.assertTrue(car.closed)
            async with http.get(f"http://127.0.0.1:{ota}/xiaozhi/ota/",headers=headers) as resp:
                self.assertEqual(resp.status,403)
            await wait_state(gw,health,{},lambda d:not d["device"] and d["bridge"],timeout=2)
            self.assertNotIn("已保存",await chat(code))
            self.assertIn("未保存",await chat("我的颜色是什么"))
            self.assertEqual(calls,[])
            for proc in (desk,gw):
                proc.terminate()
                await asyncio.wait_for(proc.wait(),4)

    async def test_packaged_roundtrip_and_unpair(self):
        await self.roundtrip(registry=False)

    async def test_packaged_registry_roundtrip_and_unpair(self):
        await self.roundtrip(registry=True)

    async def roundtrip(self, registry):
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
        if registry:
            (base/"gateway").mkdir()
            gateway += 'registry="registry.db"\n'
            del cloud["BIAN_ROVER_TOKEN"]
            token, _ = enrollment(base/"gateway"/"registry.db", "test-unit", "synthetic")
        self.stage("launch")
        gw = await self.start("gateway", base, gateway, cloud)
        desk = await self.start("hub", base, windows, pc)
        self.stage("ready")
        auth = {"Authorization": "Bearer " + desktop}
        vehicle = {"Device-Id": "test-unit", "Client-Id": "synthetic"}
        if registry:
            vehicle["Authorization"] = "Bearer "+token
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
                        state = await r.json()
                        if not state["device"]:
                            self.assertEqual(state["uplink"],"disconnected")
                            break
                    await asyncio.sleep(.02)
            self.stage("reap")
