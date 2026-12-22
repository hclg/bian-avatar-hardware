"""Local acceptance for either kit. Never reads live settings, audio, files or device IDs."""
import asyncio
import json
import os
from pathlib import Path
import secrets
import sys
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"server"))
from bian_gateway import Gateway
from bian_hub import Hub
from bian_manual import BoardControl
from bian_phase import hub_report, Timeline, aggregate


class Sink:
    """RAM only. No transport to any hardware, even if credentials already exist."""
    def __init__(self):
        self.session = secrets.token_hex(16)
        self.control = BoardControl(self)
        self.control.mode = "stop-v1"
        self.rx_frames = 0
        self.trace = None
        self.drop = False
        self.sent = 0

    async def send(self, kind, **fields):
        if kind!="manual" or fields["op"]!="stop" or fields["action"]:
            raise RuntimeError("unexpected operation")
        self.sent += 1
        if not self.drop:
            self.control.receive(dict(seq=fields["seq"],session_id=self.session,
                                      ok=True,fence=self.sent,left=0,right=0))


async def exercise():
    fresh = {"BIAN_"+key:secrets.token_hex(32) for key in (
        "DEVICE_ID","CLIENT_ID","ROVER_TOKEN","LINK_TOKEN","DESKTOP_TOKEN")}
    with patch.dict(os.environ,fresh):
        gateway = Gateway(dict(bridge=True,advertise="ws://127.0.0.1/xiaozhi/v1/"))
        sink = Sink()
        headers = {"Authorization":"Bearer "+fresh["BIAN_DESKTOP_TOKEN"]}
        async with TestClient(TestServer(gateway.application("voice"),host="127.0.0.1")) as cloud:
            url = str(cloud.make_url("/bian/hub")).replace("http:","ws:")
            hub = Hub(dict(database=":memory:",bridge_url=url,hub_timing=True))
            async with TestClient(TestServer(hub.application(),host="127.0.0.1")) as local:
                async with asyncio.timeout(5):
                    while not hub.connected or not gateway.link.socket:
                        await asyncio.sleep(.005)
                    if not await gateway.link.call(gateway.alias,"hello",peer_session=sink.session):
                        raise RuntimeError("loopback handshake failed")
                    gateway.link.control = sink.control
                    for drop in (False, True):
                        sink.drop = drop
                        response = await local.post("/api/v4/revoke",json={},headers=headers)
                        result = await response.json()
                        if (result["revoked"] is not (not drop) or result["ok"] is not (not drop)
                                or result["physical_stop_verified"] is not False):
                            raise RuntimeError("wrong simulated receipt")
                    if sink.sent!=2 or (await local.get("/api/v4/timing")).status!=401:
                        raise RuntimeError("unexpected retry or unprotected diagnostics")
                    response = await local.get("/api/v4/timing",headers=headers)
                    if response.headers.get("Cache-Control")!="no-store":
                        raise RuntimeError("cacheable diagnostics")
                    result = hub_report(await response.json())
                    if result["ms"]["control"]["n"]!=2:
                        raise RuntimeError("missing control sample")
                    gateway.link.control = None
    timing = Timeline()
    timing.add("onset",1,1)
    timing.add("stop_request",2,1)
    timing.add("ack_unknown",3,1)
    if aggregate(timing.report())["unconfirmed"]!=1:
        raise RuntimeError("unknown counted as confirmed")
    return dict(loopback=True,attempts=sink.sent,simulated_receipts=1,unknown=1,hub=result,
                physical_stop_verified=False)


if __name__=="__main__":
    if len(sys.argv)!=1:
        raise SystemExit("No live configuration or input accepted")
    print(json.dumps(asyncio.run(exercise()),sort_keys=True))
