"""Synthetic transcripts only. Labels specify desired behavior, not model outputs."""

import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from addressee_detector import decide, legacy, route, device_address, guard_wake


class RoverAddress(unittest.TestCase):
    def test_voice_only_negative_evidence(self):
        for text in ("喂老王你在哪", "你们吃了吗", "我在跟朋友打电话", "他刚叫你好彼岸",
                     "你试着说你好彼岸", "妈妈你过来一下", "嗯嗯", "不要接话"):
            self.assertNotEqual(device_address(text, decide(text, wake=True)).address, "YES", text)
        for text in ("你好彼岸给我讲个故事", "你能听见吗", "你能听见我说话吗", "能听到我说话吗",
                     "给我说个故事", "跟我说个笑话", "如果明天晴天去哪玩", "比如有什么好听的歌",
                     "说个笑话", "你好"):
            self.assertEqual(device_address(text, decide(text, wake=True)).address, "YES", text)
        for text in ("我说停车了吗", "如果我说别动呢", "他说彼岸前进"):
            self.assertNotEqual(device_address(text, decide(text, wake=True)).address, "YES", text)
        for text in ("那后来呢", "再讲一个", "为什么呢"):
            self.assertEqual(device_address(text, decide(text, age=2)).address, "YES", text)
        self.assertEqual(device_address("你吃饭了吗", decide("你吃饭了吗", age=2)).address, "NO")
        self.assertEqual(device_address("停车", decide("停车", wake=True)).intent, "brake")
        self.assertTrue(guard_wake("试着说：你 好 彼 岸！"))
        self.assertFalse(guard_wake("晚风吹过山谷。"))


def examples():
    for text in ("没叫你", "我在打电话", "安静一下", "先别说话", "先退下", "别理我"):
        yield text, dict(age=1), "STANDBY", "none", False
    for family in ("爸爸", "妈妈", "同事", "老板"):
        for text in ("，吃饭了", "，请拿一下包", "，你在听吗"):
            yield family + text, {}, "NO", "none", False
    for text in ("哦", "嗯", "啊", "额", "喂", "哎"):
        yield text, dict(age=19), "NO", "none", False
    for verb in ("前进", "左转", "后退", "右转", "往前走", "打开QQ音乐", "启动WeGame"):
        kind = "app" if verb.startswith(("打开", "启动")) else "move"
        for intro in (
            "妈妈，",
            "爸爸请",
            "老师，帮我",
            "宝宝，",
            "同事说",
            "刚才说",
            "她说",
            "他说",
            "有人说",
            "电视说",
            "如果",
            "比如",
            "直播间里",
            "台词是",
            "复述一下",
        ):
            yield intro + "彼岸，" + verb, dict(wake=True), "NO", "none", False
        for neg in ("别", "不要", "不能", "请不要", "别再", "不准"):
            yield "彼岸，" + neg + verb, {}, "YES", "deny", False
        for cue in ("media", "echo", "overlap"):
            yield "你好彼岸，" + verb, {cue: True}, "NO", "none", False
        for call in ("彼岸，", "你好彼岸，", "彼岸请", "彼岸帮我"):
            yield call + verb, {}, "YES", kind, True
        yield verb, dict(age=3), "YES", kind, False
        yield verb, dict(age=7), "NO", "none", False
        yield verb, dict(changed=True, age=2), "STANDBY", "none", False
        yield verb, dict(manual=True), "YES", kind, True
    for topic in ("晚饭", "天气", "明天", "音乐", "今天", "刚才的问题", "电影", "火锅"):
        yield "那" + topic + "呢", dict(age=2), "YES", "chat", False
        yield "那" + topic + "呢", dict(age=10), "NO", "none", False
        yield "彼岸，聊聊" + topic, {}, "YES", "chat", False
    for text in ("急停", "停车", "别动", "停止移动", "停下", "马上刹车"):
        yield text, {}, "YES", "brake", True
    for text in ("停止朗读", "停止播报", "别念了"):
        yield text, dict(age=1), "YES", "silence", True
    for text in ("那个", "刚才那个", "打开它", "就它", "再来一次"):
        yield text, dict(age=3), "ASK", "none", False


class AddressReplay(unittest.TestCase):
    def test_replay(self):
        cases = list(examples())
        self.assertGreaterEqual(len({(text, repr(context)) for text, context, *_ in cases}), 200)
        report = Counter()
        for text, context, expected, intent, permitted in cases:
            with self.subTest(text=text, context=context):
                result = decide(text, grants={"app", "move"}, **context)
                self.assertEqual(
                    (result.address, result.intent, result.allowed), (expected, intent, permitted)
                )
                old = legacy(text, context.get("age", 999))
                report[old, expected] += 1
                if intent in {"app", "move"}:
                    self.assertFalse(decide(text, **context).allowed)
        self.assertGreater(report["YES", "NO"], 0)
        if __name__ == "__main__":
            print("old → expected", len(cases), dict(report))

    def test_stop_is_unambiguous(self):
        for mode in ("enforce", "legacy", "shadow"):
            for phrase in ("快停下", "彼岸快停下", "彼岸先停一下", "停车", "急停"):
                self.assertEqual(route(phrase, mode=mode, moving=True).intent, "brake", phrase)
            for phrase in ("不要停车", "别停下", "他说彼岸先停一下", "“快停下”", "说说急停是什么"):
                self.assertNotEqual(route(phrase, mode=mode, moving=True).intent, "brake", phrase)
            self.assertEqual(route("停止播报", mode=mode, moving=True).intent, "silence")

    def test_modes_never_authorize_side_effects(self):
        for mode in ("shadow", "legacy", "enforce"):
            for text in ("后退", "关机", "妈妈让彼岸左转", "他说前进", "打开QQ音乐"):
                self.assertFalse(route(text, mode=mode, grants={"move", "app"}).allowed)
        self.assertTrue(decide("停车", moving=True, overlap=True).allowed)
        self.assertFalse(decide("彼岸，打开QQ音乐", changed=True, grants={"app"}).allowed)


if __name__ == "__main__":
    unittest.main()
