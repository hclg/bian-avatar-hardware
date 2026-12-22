"""Desktop HTTP -> reverse bridge -> authenticated WS -> real C++ lease."""
import asyncio
from pathlib import Path
import subprocess
import tempfile
import unittest

import test_bian_runtime as rt
import ram_ready


class Manual(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = rt.Offline.asyncSetUp
    client = rt.Offline.client
    add_hub = rt.Offline.add_hub
    post = rt.Offline.post
    pair = rt.Offline.pair

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.binary = Path(tmp.name) / "manual"
        root = Path(__file__).resolve().parents[1]
        subprocess.run(["c++", "-std=c++17", "-I", str(root / "rover/main/boards/bread-compact-wifi-lcd"),
                        str(root / "tests/rover_manual.cc"), "-o", str(cls.binary)], check=True)

    async def setup_car(self):
        self.g.cfg["manual_sim"] = True
        await self.add_hub(manual_sim=True)
        sock = await self.server.ws_connect(rt.VOICE, headers=dict(
            rt.ROVER, Authorization="Bearer " + rt.ENV["BIAN_ROVER_TOKEN"]))
        self.addAsyncCleanup(sock.close)
        device = getattr(self, "readings", None)
        await sock.send_json(dict(rt.HELLO, manual="sim-v1", features=dict(mcp=device is not None)))
        hello = await sock.receive_json(timeout=2)
        self.assertEqual(hello["manual"], "sim-v1")
        session = hello["session_id"]
        # Only start the independent protocol checks after the RAM peer connected.
        proc, self.setup_ms = await ram_ready.launch(str(self.binary),session)
        self.armed, self.delay = asyncio.Event(), asyncio.Event()
        self.delay.set()
        self.count, self.ops = 0, []
        self.replies = []
        self.tts, self.packets = [], 0

        async def reply(msg):
            await self.delay.wait()
            await sock.send_json(msg)

        async def peer():
            async for frame in sock:
                if frame.type == rt.WSMsgType.BINARY:
                    self.packets += 1
                    if getattr(self, "on_packet", None):
                        self.on_packet(frame.data)
                    continue
                msg = frame.json()
                if msg["type"] == "mcp" and device:
                    await sock.send_json(device.reply(msg))
                    continue
                if msg["type"] == "tts":
                    self.tts.append(msg)
                if msg["type"] != "manual":
                    continue
                op = msg["op"]
                self.ops.append(op)
                line = f"{msg['seq']} {msg['fence']} {op} {msg['action'] or '-'}\n"
                proc.stdin.write(line.encode())
                ok, fence, left, right, self.count = map(int, (await proc.stdout.readline()).split())
                ack = dict(type="manual_ack", session_id=session, seq=msg["seq"],
                           ok=bool(ok), fence=fence, left=left, right=right)
                if op == "pulse" and getattr(self, "drop_pulse", False):
                    continue
                if op == "arm":
                    self.armed.set()
                    self.replies.append(asyncio.create_task(reply(ack)))
                else:
                    await sock.send_json(ack)

        job = asyncio.create_task(peer())

        async def cleanup():
            for task in [job, *self.replies]:
                task.cancel()
            await asyncio.gather(job, *self.replies, return_exceptions=True)
            proc.stdin.close()
            await proc.wait()
        self.addAsyncCleanup(cleanup)
        await self.pair()
        return sock

    async def prepare(self):
        result = await self.post("manual", op="prepare")
        if not result.get("ticket"):
            control = self.g.active.control if self.g.active else None
            event = control.events[-1] if control and control.events else {}
            self.fail(f"prepare failed: {result.get('outcome')}/{result.get('reason')}, "
                      f"peer={event.get('phase')}, elapsed_ms={event.get('elapsed_ms')}")
        return result["ticket"]

    async def test_late_prepare_does_not_issue_ticket_or_retry(self):
        await self.setup_car()
        control = self.g.active.control
        now = 0
        control.clock = lambda: now
        receive = control.receive

        def late(msg):
            nonlocal now
            receive(msg)
            if self.ops[-1] == "prepare":
                now += .25

        control.receive = late
        result = await self.post("manual", op="prepare")
        self.assertEqual((result["outcome"], result["reason"]), ("refused", "late"))
        self.assertNotIn("ticket", result)
        self.assertIsNone(control.ticket)
        self.assertEqual(self.ops.count("prepare"), 1)
        self.assertEqual(self.count, 0)

    async def pulse(self, ticket):
        return (await self.post("manual", op="pulse", ticket=ticket, action="turn_right"))["ok"]

    async def test_positive_once_revoke_and_fresh(self):
        await self.setup_car()
        key = await self.prepare()
        self.assertTrue(await self.pulse(key))
        self.assertFalse(await self.pulse(key))
        old = await self.prepare()
        self.assertTrue((await self.post("revoke"))["revoked"])
        self.assertFalse(await self.pulse(old))
        self.assertTrue(await self.pulse(await self.prepare()))
        self.assertEqual(self.count, 2)

    async def test_stop_overtakes_delayed_arm(self):
        await self.setup_car()
        self.delay.clear()
        pending = asyncio.create_task(self.pulse(await self.prepare()))
        await asyncio.wait_for(self.armed.wait(), 1)
        self.assertTrue((await self.post("revoke"))["revoked"])
        self.delay.set()
        self.assertFalse(await pending)
        self.assertNotIn("pulse", self.ops)

    async def test_spoken_stop_survives_immediate_abort(self):
        sock = await self.setup_car()
        old = await self.prepare()
        await sock.send_json(dict(type="listen", state="text", text="彼岸快停下"))
        await sock.send_json(dict(type="abort"))
        async with asyncio.timeout(1):
            while self.ops[-1] != "stop":
                await asyncio.sleep(.01)
        self.assertFalse(await self.pulse(old))
        self.assertEqual(self.count, 0)
        first = await self.post("manual", op="prepare")
        result = first
        if first.get("ticket"):
            result = await self.post("manual", op="pulse", action="turn_right", ticket=first["ticket"])
        if not result["ok"]:
            self.assertEqual(result["outcome"], "refused")
            self.assertIn(result["reason"], {"expired", "late", "timeout", "busy", "rejected"})
            self.assertEqual(self.count, 0)
        else:
            self.assertEqual(self.count, 1)

    async def test_bridge_loss_and_reconnect(self):
        await self.setup_car()
        old = await self.prepare()
        await self.g.link.socket.close()
        async with asyncio.timeout(6):
            while not self.hub.connected or self.g.link.socket is None or self.g.link.socket.closed:
                await asyncio.sleep(.03)
        self.assertFalse(await self.pulse(old))
        self.assertTrue(await self.pulse(await self.prepare()))
        self.assertEqual(self.count, 1)

    async def test_inflight_loss_drops_delayed_arm(self):
        await self.setup_car()
        self.delay.clear()
        pending = asyncio.create_task(self.pulse(await self.prepare()))
        await asyncio.wait_for(self.armed.wait(), 1)
        await self.g.link.socket.close()
        self.assertFalse(await asyncio.wait_for(pending, 1))
        self.delay.set()
        async with asyncio.timeout(1):
            while self.ops[-1] != "stop":
                await asyncio.sleep(.01)
        self.assertNotIn("pulse", self.ops)
        self.assertEqual(self.count, 0)

    async def test_missing_ack_and_legacy_deny(self):
        await self.setup_car()
        self.delay.clear()
        self.assertFalse(await self.pulse(await self.prepare()))
        self.delay.set()
        self.assertEqual(self.count, 0)
        await rt.Offline.connect(self)
        self.assertFalse((await self.post("manual", op="prepare"))["ok"])

    async def test_lost_pulse_ack_never_retries(self):
        await self.setup_car()
        key = await self.prepare()
        self.drop_pulse = True
        r = await self.post("manual", op="pulse", action="turn_right", ticket=key)
        self.assertEqual((r["outcome"], r["reason"]), ("unknown", "timeout"))
        self.assertFalse(await self.pulse(key))
        self.assertEqual(self.ops.count("pulse"), 1)
        self.assertEqual(self.ops[-1], "stop")
        self.assertEqual(self.count, 1)

    async def test_ready_ack_after_deadline(self):
        await self.setup_car()
        c = self.g.active.control
        now = 0
        c.clock = lambda: now
        receive = c.receive
        late = "arm"

        def stall(msg):
            nonlocal now
            receive(msg)
            if self.ops[-1] == late:
                now += .25  # Ack ready, before the timeout callback has ever run.

        c.receive = stall
        for late, expected in [("arm", "refused"), ("pulse", "unknown")]:
            r = await self.post("manual", op="pulse", action="turn_right", ticket=await self.prepare())
            self.assertEqual((r["outcome"], r["reason"]), (expected, "late"))
            self.assertTrue(any(e["phase"] == "late" and e["op"] == late for e in c.events))
        self.assertEqual(self.count, 1)

    async def test_ticket_expiry_between_arm_and_pulse(self):
        await self.setup_car()
        c = self.g.active.control
        c.clock = lambda: 0.
        key = await self.prepare()
        c.clock = lambda: 2.75
        self.delay.clear()
        job = asyncio.create_task(self.post("manual", op="pulse", ticket=key, action="turn_right"))
        await asyncio.wait_for(self.armed.wait(), 1)
        c.clock = lambda: 2.81
        self.delay.set()
        result = await job
        self.assertEqual((result["outcome"], result["reason"]), ("refused", "expired"))
        self.assertFalse(await self.pulse(key))
        self.assertNotIn("pulse", self.ops)

    async def test_bridge_reply_past_deadline(self):
        await self.setup_car()
        c = self.hub.control
        now = 0
        c.clock = lambda: now
        key = await self.prepare()
        receive = c.receive

        def stall(msg):
            nonlocal now
            receive(msg)
            now = .81

        c.receive = stall
        result = await self.post("manual", op="pulse", ticket=key, action="forward")
        self.assertEqual((result["outcome"], result["reason"]), ("unknown", "late"))
        self.assertFalse(await self.pulse(key))
        self.assertEqual(self.count, 1)
        self.assertEqual(self.ops[-1], "stop")


class FixtureReadiness(unittest.IsolatedAsyncioTestCase):
    async def test_no_startup_or_incomplete_handshake_never_counts_as_control(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock,Mock
        import time
        for stage,reply in (("entry",b""),("ready",b"entry\n"),("entry",b"sensitive\n")):
            out = asyncio.StreamReader()
            out.feed_data(reply)
            proc = SimpleNamespace(stdout=out,stdin=SimpleNamespace(write=Mock(),drain=AsyncMock()))
            with self.assertRaisesRegex(RuntimeError,"failed at "+stage) as failure:
                await ram_ready.handshake(proc,"sensitive",time.monotonic(),budget=.02)
            self.assertNotIn("sensitive",str(failure.exception))
            self.assertEqual(proc.stdin.write.call_count,1)

    async def test_failed_startup_kills_and_reaps_own_process(self):
        from unittest.mock import AsyncMock,Mock,patch
        proc = Mock(returncode=None,wait=AsyncMock())
        with patch.object(asyncio,"create_subprocess_exec",return_value=proc), \
                patch.object(ram_ready,"handshake",side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):
                await ram_ready.launch("fixture","sample")
        proc.kill.assert_called_once()
        proc.wait.assert_awaited_once()
