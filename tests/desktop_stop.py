"""Cross-process safety gate. No installed Hub, WPF UI or physical device."""

import asyncio
import os
import tempfile
import unittest
from pathlib import Path

from aiohttp import web
import test_bian_runtime as runtime


class DesktopStop(runtime.Offline):
    async def test_desktop_stop_fences_voice(self):
        await self.add_hub()
        sock = await self.connect(mcp=True)
        await self.mcp(sock, "initialize", dict(protocolVersion="2024-11-05"))
        await self.mcp(sock, "tools/list", dict(tools=[dict(name="self.chassis.move")]))
        await self.pair()
        calls = []

        async def car(req):
            self.assertNotIn("Authorization", req.headers)
            if req.path == "/api/move":
                calls.append((await req.json())["action"])
                return web.json_response(dict(ok=True))
            calls.append("read")
            return web.json_response(
                dict(chassis=dict(moving=False, cur_left_pct=0, cur_right_pct=0))
            )

        app = web.Application()
        app.router.add_post("/api/move", car)
        app.router.add_get("/api/status", car)
        rover = await self.client(app)

        with tempfile.TemporaryDirectory() as out:
            project = Path(__file__).parent / "desktop_safety/Brake.csproj"

            async def run(*args):
                proc = await asyncio.create_subprocess_exec(
                    "dotnet",
                    *args,
                    stdout=asyncio.subprocess.PIPE,
                    env=dict(
                        os.environ,
                        BIAN_ROVER_URL=str(rover.make_url("/")),
                        BIAN_HUB_PORT=str(self.pc.port),
                    ),
                )
                try:
                    stdout, _ = await asyncio.wait_for(proc.communicate(), 60)
                finally:
                    if proc.returncode is None:
                        proc.kill()
                        await proc.wait()
                self.assertEqual(proc.returncode, 0, stdout.decode())
                return stdout.decode()

            await run(
                "build",
                str(project),
                "--artifacts-path",
                out,
                "--source",
                out,
                "--disable-build-servers",
                "-c",
                "Release",
            )
            result = await run(
                str(Path(out) / "bin/Brake/release/Brake.dll"), str(self.pc.port)
            )
            self.assertEqual(calls, ["brake", "read"])
            self.assertIn("输出均为零", result)
        await self.text(sock, "彼岸前进")
        event = await sock.receive_json(timeout=3)
        self.assertNotEqual(
            event.get("payload", {})
            .get("params", {})
            .get("arguments", {})
            .get("action"),
            "forward",
            "desktop stop left the previous forward permission usable",
        )
        self.assertNotIn("已授权", result)


if __name__ == "__main__":
    unittest.main(defaultTest="DesktopStop.test_desktop_stop_fences_voice")
