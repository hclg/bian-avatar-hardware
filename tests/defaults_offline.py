"""Exercise the packaged example in an empty directory, without any saved configuration."""
import argparse
import asyncio
from contextlib import chdir
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import tomllib

from aiohttp.test_utils import TestClient, TestServer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / "server"))
from bian_runtime import check, applications


def require(ok):
    if not ok:
        raise ValueError("offline contract failed")


async def verify(app):
    client = TestClient(TestServer(app, host="127.0.0.1"))
    await client.start_server()
    try:
        async with client.get("/ready") as res:
            state = await res.json()
            require(res.status==200 and state["ready"] and not state["bridge"] and state["journal_ok"])
        return client,state
    except BaseException:
        await client.close()
        raise


async def gateway(cfg):
    prepared = check(cfg)
    headers = {"Device-Id":os.environ["BIAN_DEVICE_ID"], "Client-Id":os.environ["BIAN_CLIENT_ID"]}
    auth = dict(headers,Authorization="Bearer "+os.environ["BIAN_ROVER_TOKEN"])
    voice,ota = applications(cfg,prepared)
    for port,app in (voice,ota):
        client,state = await verify(app)
        try:
            require(state["uplink"]=="disconnected" and
                    not any(state[k] for k in ("voice_configured","motion","voice_stop_protection","device")))
            if port==cfg["voice_port"]:
                url = "/xiaozhi/v1/"
                async with client.get(url,headers=headers) as res:
                    require(res.status==401)
                async with client.ws_connect(url,headers=auth) as ws:
                    await ws.send_json(dict(type="hello",version=1,transport="websocket",
                         audio_params=dict(format="opus",sample_rate=16000,channels=1,frame_duration=60)))
                    require((await ws.receive_json(timeout=2))["type"]=="hello")
            else:
                async with client.post("/xiaozhi/ota/",json={}) as res:
                    require(res.status==403)
                # Without a registry the legacy IDs discover only a public URL and clock.
                async with client.post("/xiaozhi/ota/",headers=headers,json={}) as res:
                    body = await res.json()
                    require(res.status==200 and body["websocket"]==dict(url=cfg["advertise"],version=1)
                            and set(body)=={"server_time","websocket"})
        finally:
            await client.close()


async def hub(cfg):
    Path("data").mkdir()
    auth = {"Authorization":"Bearer "+os.environ["BIAN_DESKTOP_TOKEN"]}
    for reboot in (False,True):
        check(cfg)
        client,_ = await verify(applications(cfg)[0][1])
        try:
            async def chat(message):
                async with client.post("/api/v4/chat",headers=auth,json=dict(message=message)) as r:
                    require(r.status==200)
                    return (await r.json())["reply"]
            async with client.get("/api/v4/state") as r:
                require(r.status==401)
            if not reboot:
                require(await chat("你好")=="我在。")
                require("未配置" in await chat("离线测试问题"))
                require("未开启" in await chat("我的颜色是什么"))
                require("已在本机保存" in await chat("记住我叫样例"))
            else:
                require(await chat("我叫什么")=="样例")
                require("清除" in await chat("忘掉我的称呼"))
                require("没有保存" in await chat("我叫什么"))
            async with client.post("/api/v4/revoke",headers=auth,json={}) as r:
                reply = await r.json()
                require(r.status==200 and reply["outcome"]=="unknown"
                        and not any(reply[k] for k in ("ok","motion","revoked","physical_stop_verified")))
        finally:
            await client.close()


def run(args):
    with (ROOT/"runtime"/(args.role+".example.toml")).open("rb") as f:
        cfg = tomllib.load(f)
    # Fail closed on any change that could reach a provider, old data or device.
    common = {"role","move","share_context","agent"}
    allowed = ({"voice_port","ota_port","advertise","version","address","threshold","timeout",
                "bridge","app","text_input"} if args.role=="gateway" else {"hub_port","apps","database"})
    require(set(cfg)==common|allowed and cfg["role"]==args.role and
            not any(cfg.get(k) for k in ("move","agent","bridge","app","apps","share_context","text_input")))
    if args.role=="gateway":
        require(args.opus and args.opus.is_absolute() and args.opus.is_file())
        cfg["libopus"] = str(args.opus)
    else:
        require(cfg["database"]=="data/hub.sqlite" and not args.opus)
    for k in list(os.environ):
        if k.startswith("BIAN_"):
            del os.environ[k]
    for key in ("DESKTOP_TOKEN","ROVER_TOKEN","DEVICE_ID","CLIENT_ID"):
        os.environ["BIAN_"+key] = secrets.token_hex(24)
    with tempfile.TemporaryDirectory() as temp,chdir(temp):
        asyncio.run((hub if args.role=="hub" else gateway)(cfg))
    print(json.dumps(dict(role=args.role,offline=True,stock=True,loopback=True,
                          paired=False,voice=False,motion=False)))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("role",choices=["gateway","hub"])
    parser.add_argument("--opus",type=Path,help="absolute trusted gateway codec path")
    try:
        run(parser.parse_args())
    except Exception:
        raise SystemExit("Stock self-test failed. Check kit integrity, role, local dependencies and temporary storage.") from None
