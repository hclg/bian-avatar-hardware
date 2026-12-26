"""Exercise the release payload in a clean directory without the legacy services."""

import json
import os
from pathlib import Path
import runpy
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


class StandaloneRelease(unittest.TestCase):
    def test_hub_without_siblings(self):
        modules = runpy.run_path(str(ROOT / "scripts/bian_kit.py"))["MODULES"]
        names = {"bian_" + name for name in modules} | {"addressee_detector"}
        self.assertFalse(names & {"bian_legacy", "bian_server_daemon", "bian_voice",
                                  "pc_control_agent", "receiveAudioHandle", "openai_llm"})
        with tempfile.TemporaryDirectory(prefix="bian release ") as folder:
            root = Path(folder)
            (root / "server").mkdir()
            for name in names:
                shutil.copyfile(ROOT / "server" / (name + ".py"), root / "server" / (name + ".py"))
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            config = root / "hub.toml"
            config.write_text(f'role = "hub"\nhub_port = {port}\ndatabase = "hub.sqlite"\n'
                              'apps = []\nmove = false\nshare_context = false\n', encoding="utf8")
            env = {k: v for k, v in os.environ.items()
                   if k.upper() in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH", "LANG"}}
            token = secrets.token_hex(32)
            launch = secrets.token_hex(16)
            env.update(BIAN_DESKTOP_TOKEN=token, BIAN_LAUNCH_ID=launch, PYTHONUTF8="1")
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

            def call(path, auth=False, data=None):
                headers = {"Authorization": "Bearer " + token} if auth else {}
                if data is not None:
                    headers["Content-Type"] = "application/json"
                    data = json.dumps(data).encode()
                req = urllib.request.Request(f"http://127.0.0.1:{port}/" + path, data, headers)
                with opener.open(req, timeout=3) as response:
                    return json.load(response)

            proc = subprocess.Popen([sys.executable, "-E", "-B", "server/bian_runtime.py", "hub.toml"],
                                    cwd=root, env=env, stdout=subprocess.DEVNULL)
            try:
                for _ in range(150):
                    self.assertIsNone(proc.poll(), "Hub exited during startup")
                    try:
                        ready = call("ready")
                        break
                    except urllib.error.URLError:
                        time.sleep(.1)
                else:
                    self.fail("Hub did not start")
                self.assertEqual(ready["launch"], launch)
                self.assertEqual(ready["runtime"], "standalone")
                self.assertTrue(ready["ready"])
                self.assertFalse(ready["bridge"])
                with self.assertRaises(urllib.error.HTTPError) as rejected:
                    call("api/v4/state")
                self.assertEqual(rejected.exception.code, 401)
                self.assertFalse(call("api/v4/state", True)["pairing"]["authorized"])
                result = call("api/v4/chat", True, {"message": "你好"})
                self.assertTrue(result["reply"])
            finally:
                proc.terminate()
                proc.wait(timeout=10)


if __name__ == "__main__":
    unittest.main()
