"""Real .NET DesktopClient on an ephemeral Hub and simulated C++ actuator."""
from desktop_fixture import build_client, run_client
import unittest

from test_bian_manual import Manual


class DesktopManual(Manual):
    async def test_desktop_simulation(self):
        binary = await build_client(self)
        await self.setup_car()
        result = await run_client(binary, str(self.pc.port), "simulation",
                                  BIAN_HUB_PORT=str(self.pc.port),
                                  BIAN_ROVER_URL="http://127.0.0.1:9/")
        self.assertIn("已核对一次模拟输出", result)
        self.assertIn("新板撤权已受理", result)
        self.assertIn("手控未确认", result)
        self.assertEqual(self.ops[-5:], ["prepare", "arm", "pulse", "prepare", "stop"])
        self.assertEqual(self.count, 1)


if __name__ == "__main__":
    unittest.main(defaultTest="DesktopManual.test_desktop_simulation")
