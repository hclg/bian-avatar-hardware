"""Spawn-only loopback peers. No user inputs, filesystem output or physical controls."""
import asyncio
import secrets
from contextlib import asynccontextmanager
from multiprocessing import get_context
import os
import sys
import time

from aiohttp import ClientSession, WSMsgType
from aiohttp.test_utils import TestClient, TestServer

import voice_offline
import status_peer
from bian_media import Codec
from bian_phase import LoopProbe

CTX = get_context("spawn")


def elapsed(t):
    return round((time.monotonic()-t)*1000,3)


def child(fn, conn, args):
    sys.addaudithook(voice_offline.local_only)
    try:
        asyncio.run(fn(conn,*args))
    finally:
        conn.close()


class Worker:
    def __init__(self, fn, *args):
        self.pipe, other = CTX.Pipe()
        self.process = CTX.Process(target=child,args=(fn,other,args))
        self.process.start()
        other.close()

    async def receive(self, timeout=30):
        def wait():
            if not self.pipe.poll(timeout):
                raise TimeoutError("local peer did not respond")
            return self.pipe.recv()
        return await asyncio.to_thread(wait)

    async def close(self):
        self.pipe.close()
        await asyncio.to_thread(self.process.join, 2)
        if self.process.is_alive():
            self.process.terminate()
            await asyncio.to_thread(self.process.join, 2)
        if self.process.exitcode != 0:
            raise RuntimeError("loopback worker failed")


async def read(conn,timeout=60):
    if not await asyncio.to_thread(conn.poll,timeout):
        raise TimeoutError("missing local command")
    return conn.recv()


async def hub_worker(pipe, url):
    from bian_hub import Hub
    hub = Hub(dict(database=":memory:",bridge_url=url,hub_timing=True))
    headers = dict(Authorization="Bearer "+os.environ["BIAN_DESKTOP_TOKEN"])
    async with TestClient(TestServer(hub.application(),host="127.0.0.1")) as client:
        async with asyncio.timeout(5):
            while not hub.connected:
                await asyncio.sleep(.01)
        pipe.send(True)
        while True:
            op = await read(pipe,120)
            if op=="exit":
                return
            if op=="pair":
                state = await (await client.get("/api/v4/state",headers=headers)).json()
                resp = await client.post("/api/v4/update",headers=headers,
                                         json=dict(op="pair",value=state["candidate"]))
                pipe.send(resp.status==200 and bool(hub.session.prefs["paired"]))
            elif op=="stats":
                resp = await client.get("/api/v4/timing",headers=headers)
                if resp.status!=200:
                    raise ValueError("missing local Hub telemetry")
                pipe.send(await resp.json())
            else:
                raise ValueError("unknown test operation")


@asynccontextmanager
async def paired(client, gateway):
    hub = Worker(hub_worker,str(client.make_url("/bian/hub")).replace("http:","ws:"))
    try:
        if not await hub.receive():
            raise ValueError("missing local bridge")
        from status_peer import bootstrap
        async with bootstrap(client,gateway):
            hub.pipe.send("pair")
            if not await hub.receive():
                raise ValueError("pairing failed")
        yield hub
    finally:
        hub.pipe.send("exit")
        await hub.close()


async def source(pipe, stream, frames):
    # Nothing here waits on WS, ASR, Hub, user labels or the device event loop.
    pipe.send(True)
    if await read(pipe)!="go":
        return
    start = time.monotonic()
    pipe.send(True)
    delays = []
    with LoopProbe() as probe:
        for n,frame in enumerate(frames,1):
            due = start+.06*n
            await asyncio.sleep(max(0,due-time.monotonic()))
            delays.append(elapsed(due))
            stream.send((n,frame))
    stream.close()
    pipe.send(dict(skew=delays,loop=probe.report()))


async def board(pipe, stream, url, sid, library, size, fault):
    device = status_peer.Device(sid)
    codec = Codec(library,60,device=True)
    headers = {"Device-Id":os.environ["BIAN_DEVICE_ID"],"Client-Id":os.environ["BIAN_CLIENT_ID"],
               "Authorization":"Bearer "+os.environ["BIAN_ROVER_TOKEN"]}
    async with ClientSession(trust_env=False) as client, client.ws_connect(url,headers=headers) as ws:
        await ws.send_json(dict(type="hello",version=1,manual="stop-v1",features=dict(mcp=True),
                                audio_params=dict(format="opus",sample_rate=16000,channels=1,frame_duration=60)))
        hello = await ws.receive_json(timeout=4)
        if hello["manual"]!="stop-v1" or hello["audio_params"]["sample_rate"]!=24000:
            raise ValueError("unexpected capabilities")
        events, replies, skew = [], [], []
        start = time.monotonic()

        async def consume():
            turn = None
            async for msg in ws:
                if msg.type==WSMsgType.BINARY:
                    if turn is None:
                        raise ValueError("unattributed speech")
                    if any(codec.decode(msg.data)):
                        turn["packets"] += 1
                        turn.setdefault("first",elapsed(start))
                    continue
                data = msg.json()
                if data["type"]=="mcp":
                    await ws.send_json(device.reply(data))
                elif data["type"]=="manual":
                    stamp = time.monotonic()
                    seq = data["seq"]
                    if (data["op"]!="stop" or data["action"] or seq!=len(events)+1
                            or data["session_id"]!=hello["session_id"]):
                        raise ValueError("unexpected or repeated control")
                    if fault=="late":
                        await asyncio.sleep(.32)
                    await ws.send_json(dict(type="manual_ack",session_id=hello["session_id"],
                                            ok=True,left=0,right=0,fence=seq,seq=seq))
                    events.append([seq,len(skew),elapsed(stamp)])
                elif data["type"]=="tts":
                    if data["state"]=="sentence_start":
                        turn = dict(packets=0)
                        replies.append(turn)
                    elif data["state"]=="stop":
                        turn = None
                else:
                    raise ValueError("unexpected WS event")
            raise ConnectionError("device link lost")

        task = asyncio.create_task(consume())
        try:
            pipe.send(True)
            if await read(pipe)!="listen":
                return
            await ws.send_json(dict(type="listen",state="start",mode="auto"))
            with LoopProbe() as probe:
                start = time.monotonic()
                pipe.send(True)
                queue = asyncio.Queue(maxsize=512)

                async def capture():
                    for n in range(1,size+1):
                        j,payload = await read(stream,8)
                        if j!=n:
                            raise ValueError("out of order")
                        queue.put_nowait((j,payload))

                depths = []
                async with asyncio.TaskGroup() as group:
                    group.create_task(capture())
                    for n in range(1,size+1):
                        j,packet = await asyncio.wait_for(queue.get(),10)
                        depths.append(queue.qsize()+1)
                        if fault=="congest" and n%80==0:
                            await asyncio.sleep(.48)
                        skew.append(elapsed(start+.06*j))
                        await ws.send_bytes(packet)
                await ws.send_json(dict(type="listen",state="stop"))
                pipe.send(skew)
                if await read(pipe)!="done":
                    raise ValueError("missing drain")
                if task.done():
                    task.result()
                pipe.send(dict(events=events,replies=replies,queries=device.queries,
                               queue=max(depths),loop=probe.report()))
        finally:
            task.cancel()
            await asyncio.gather(task,return_exceptions=True)
            stream.close()
            codec.close()


class Split:
    def __init__(self, observer, fault):
        self.observer,self.fault = observer,fault

    async def open(self, client, gateway, sid, frames, library):
        self.device = status_peer.Device(sid)  # scoring oracle only
        rx,tx = CTX.Pipe(duplex=False)
        url = str(client.make_url("/xiaozhi/v1/")).replace("http:","ws:")
        self.board = Worker(board,rx,url,sid,library,len(frames),self.fault)
        self.producer = Worker(source,tx,frames)
        rx.close()
        tx.close()
        try:
            if not all(await asyncio.gather(self.board.receive(),self.producer.receive())):
                raise ValueError("failed handshake")
            return self
        except BaseException:
            await self.close()
            raise

    async def play(self,start):
        self.board.pipe.send("listen")
        await self.board.receive()
        self.producer.pipe.send("go")
        await self.producer.receive()
        # Upper bound on release uncertainty, measured entirely by the gateway.
        self.bracket = elapsed(start)
        self.source = await self.producer.receive(60)
        self.observer.wire_skew = await self.board.receive()
        return self.observer.wire_skew

    async def collect(self,rows,recipients,bounds):
        self.board.pipe.send("done")
        self.result = await self.board.receive()
        for item in self.result.pop("replies"):
            i,text = recipients.get_nowait()
            rows[i]["reply"] = text
            rows[i]["packets"] += item["packets"]
            if item["packets"]:
                rows[i].setdefault("first_ms",round(item["first"]-bounds[i]))
        if not recipients.empty() or sum(row["reads"] for row in rows)!=self.result["queries"]:
            raise ValueError("incomplete downlink")
        self.seen = {seq for seq,_,_ in self.result["events"]}

    async def close(self):
        await asyncio.gather(self.board.close(),self.producer.close())
