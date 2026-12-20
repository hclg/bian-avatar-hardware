import concurrent.futures
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from bian_session import Session, action


class TestSession(unittest.TestCase):
    def setUp(self):
        self.hub = Session(":memory:")
        self.key = "a"*32
        self.device = "1234abcd5678"
        self.addCleanup(self.hub.db.close)

    def start(self):
        self.hub.build(dict(op="begin", id=self.key, kind="desktop"))

    def end(self, code=0):
        self.hub.build(dict(op="end", id=self.key, code=code))

    def test_no_false_success(self):
        for code, data in [(502, b"{}"), (200, b'{"ok":false}'), (200, b"not json")]:
            r = action("前进", None, lambda *args: (code, data, ""))
            self.assertFalse(r["ok"])
        self.assertFalse(action("打开计算器", lambda p: (401, {"ok": False}), None)["ok"])

    def test_stop_verification(self):
        send = Mock(side_effect=[(200, b'{"ok":true}', ""), (200, b'{"chassis":{"moving":true}}', "")])
        self.assertFalse(action("急停", None, send)["ok"])
        self.assertEqual(send.call_count, 2)

    def test_negative_phrases(self):
        for text in ["别前进", "他说打开微信", "如果我说关机会怎样", "前进吗", "请解释‘后退’", "打开记事本然后关机"]:
            self.assertIsNone(action(text, None, None))

    def test_quiet_and_dedupe(self):
        self.start()
        self.hub.update({"op":"mode","value":"meeting"})
        self.end()
        self.assertNotIn("notice", self.hub.claim("rover"))
        self.hub.update({"op":"mode","value":"talk"})
        with concurrent.futures.ThreadPoolExecutor(5) as pool:
            replies = list(pool.map(self.hub.claim, ["pc", "rover"]*10))
        self.assertEqual(sum("notice" in r for r in replies), 1)
        self.start()
        self.end(1)
        self.assertNotIn("notice", self.hub.claim("pc"))
        self.assertEqual(self.hub.state()["tasks"][0]["status"], "passed")

    def test_watch_cancel(self):
        self.start()
        self.hub.chat("取消提醒", None, None)
        self.end(1)
        self.assertNotIn("notice", self.hub.claim("pc"))
        self.assertEqual(self.hub.state()["tasks"][0]["status"], "failed")

    def test_paired_and_cleared(self):
        req = dict(op="context", device=self.device, text="你好")
        self.assertNotIn("history", self.hub.bridge(req))
        self.hub.update(dict(op="pair", value=self.device))
        self.hub.chat("上一句", lambda *_:"收到", lambda _:None)
        ctx = self.hub.bridge(req)
        self.assertEqual(ctx["history"][0]["user"], "上一句")
        self.assertNotIn("history", self.hub.bridge(dict(req, device="f"*12)))
        self.hub.bridge(dict(req, op="record",reply="语音回复",epoch=ctx["epoch"]))
        gen = Mock(return_value="好的")
        self.hub.chat("再说一次",gen,lambda _:None)
        self.assertEqual(gen.call_args.args[1][-1]["reply"], "语音回复")
        self.hub.update(dict(op="clear"))
        self.hub.bridge(dict(req,op="record",reply="旧的",epoch=ctx["epoch"]))
        self.assertFalse(self.hub.state()["messages"])

    def test_discovery_does_not_disclose_or_claim(self):
        hello = dict(op="hello", device=self.device)
        self.assertFalse(self.hub.bridge(hello)["paired"])
        self.assertEqual(self.hub.state()["candidate"], self.device)
        self.hub.update(dict(op="pair", value=self.device))
        self.start()
        self.end()
        result = self.hub.bridge(hello)
        self.assertTrue(result["paired"])
        self.assertNotIn("history", result)
        self.assertNotIn("notice", result)
        self.assertEqual(self.hub.state()["tasks"][0]["delivery"], "pending")
        self.assertTrue(self.hub.state()["voiceActive"])

    def test_restart_persists_no_dialogue(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d)/"test.sqlite"
            a = Session(db)
            a.update(dict(op="alias",value="星星"))
            a.chat("你好", lambda *_:"你好", lambda _:None)
            a.build(dict(op="begin",id=self.key,kind="desktop"))
            a.db.close()
            b = Session(db)
            self.assertEqual(b.state()["prefs"]["alias"], "星星")
            self.assertEqual(len(b.state()["tasks"]),1)
            self.assertFalse(b.state()["messages"])
            b.db.close()


if __name__ == "__main__":
    unittest.main()
