"""Real .NET DesktopClient on an ephemeral Hub and simulated C++ actuator."""
import asyncio
import os
from pathlib import Path
import tempfile
import unittest

from test_bian_manual import Manual


class DesktopManual(Manual):
    async def test_desktop_simulation(self):
        await self.setup_car()
        project = Path(__file__).parent / "desktop_safety/Brake.csproj"
        with tempfile.TemporaryDirectory() as out:
            async def run(*args):
                proc = await asyncio.create_subprocess_exec(
                    "dotnet", *args, stdout=asyncio.subprocess.PIPE,
                    env=dict(os.environ, BIAN_HUB_PORT=str(self.pc.port),
                             BIAN_ROVER_URL="http://127.0.0.1:9/"))
                try:
                    stdout, _ = await asyncio.wait_for(proc.communicate(), 90)
                finally:
                    if proc.returncode is None:
                        proc.kill()
                        await proc.wait()
                self.assertEqual(proc.returncode, 0, stdout.decode())
                return stdout.decode()

            await run("build", str(project), "--artifacts-path", out, "--source", out,
                      "--disable-build-servers", "-c", "Release")
            result = await run(str(Path(out) / "bin/Brake/release/Brake.dll"),
                               str(self.pc.port), "simulation")
            self.assertIn("已核对一次模拟输出", result)
            self.assertIn("新板撤权已受理", result)
            self.assertIn("手控未确认", result)
            self.assertEqual(self.ops[-5:], ["prepare", "arm", "pulse", "prepare", "stop"])
            self.assertEqual(self.count, 1)


if __name__ == "__main__":
    unittest.main(defaultTest="DesktopManual.test_desktop_simulation")
