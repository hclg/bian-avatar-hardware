"""Synthetic paired Hub and read-only JSON-RPC peer. No microphone or text injection."""
import asyncio
from contextlib import asynccontextmanager
import json
import os
import secrets

from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer

TOOL = "self.get_device_status"


def enable(cfg):
    os.environ.update(BIAN_LINK_TOKEN=secrets.token_hex(32), BIAN_DESKTOP_TOKEN=secrets.token_hex(32))
    cfg["bridge"] = True


@asynccontextmanager
async def bootstrap(client, gateway):
    """Pair on a real loopback handshake, before measuring any audio."""
    auth = {"Device-Id":gateway.device, "Client-Id":gateway.client, "Authorization":"Bearer "+gateway.token}
    async with client.ws_connect("/xiaozhi/v1/", headers=auth) as sock:
        await sock.send_json(dict(type="hello",transport="websocket",
                                  audio_params=dict(format="opus",sample_rate=16000,channels=1,frame_duration=60)))
        assert (await sock.receive_json(timeout=2))["type"] == "hello"
        await gateway.active.discovery
        yield
    async with asyncio.timeout(2):
        while gateway.active:
            await asyncio.sleep(.005)


@asynccontextmanager
async def paired(client, gateway, enabled=True):
    if not enabled:
        yield
        return
    from bian_hub import Hub
    url = str(client.make_url("/bian/hub")).replace("http:", "ws:")
    hub = Hub(dict(database=":memory:", bridge_url=url))
    async with TestClient(TestServer(hub.application(), host="127.0.0.1")) as desktop:
        async with asyncio.timeout(3):
            while gateway.link.socket is None:
                await asyncio.sleep(.005)
        async with bootstrap(client,gateway):
            headers = dict(Authorization="Bearer "+os.environ["BIAN_DESKTOP_TOKEN"])
            state = await (await desktop.get("/api/v4/state", headers=headers)).json()
            assert state["candidate"] and state["candidate"] != gateway.alias
            resp = await desktop.post("/api/v4/update", headers=headers,
                                      json=dict(op="pair", value=state["candidate"]))
            assert resp.status == 200 and hub.session.prefs["paired"] == gateway.alias
        yield


class Device:
    def __init__(self, index=0):
        self.queries = 0
        self.level, self.volume = 23 + index % 23, 51 + index % 37

    def state(self):
        return dict(battery=dict(level=self.level, charging=False),
                    audio_speaker=dict(volume=self.volume), network=dict(ssid="hidden-test"))

    def reply(self, msg):
        p = msg["payload"]
        if p["method"] == "initialize":
            result = dict(protocolVersion="2024-11-05")
        elif p["method"] == "tools/list":
            result = dict(tools=[dict(name=TOOL)])
        else:
            if (p["method"] != "tools/call" or p["params"] != dict(name=TOOL, arguments={})):
                raise RuntimeError("unexpected tool")
            self.queries += 1
            result = dict(content=[dict(type="text", text=json.dumps(self.state()))], isError=False)
        return dict(type="mcp", session_id=msg["session_id"],
                    payload=dict(id=p["id"], jsonrpc="2.0", result=result))

    def correct(self, text, reply):
        # Independent oracle. A vague answer or a stale value is not a reading.
        volume, level = f"音量{self.volume}", f"电量百分之{self.level}"
        if "音量" in text:
            return reply == volume+"。"
        if "电" in text:
            return reply == level+"。"
        return reply == volume+"，"+level+"。"


class Endpoint:
    """Pass through real binary traffic. Consume only the board's MCP messages."""
    def __init__(self, ws, index):
        self.ws, self.device = ws, Device(index)

    def __getattr__(self, name):
        return getattr(self.ws, name)

    async def receive(self, timeout):
        while True:
            msg = await self.ws.receive(timeout=timeout)
            if msg.type != WSMsgType.TEXT or msg.json().get("type") != "mcp":
                return msg
            await self.ws.send_json(self.device.reply(msg.json()))
