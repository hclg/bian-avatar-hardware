"""Exact text is taken only from explicit user input in this conversation."""
from pathlib import Path
import secrets
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"server"))
from bian_dialogue import ASK, exact


class Exact(unittest.TestCase):
    def test_original_and_unseen_numbers(self):
        for number in ("1639","0000","00321","123123","111111111111",str(secrets.randbelow(10**10))):
            for prompt in ("这张卡片的编号是{}，请重复编号，只输出数字。","请记住这个编号：{}。",
                           "我的卡片编号是「{}」。请告诉我卡片的编号。","请原样复述编号 {}。","请原样复述 {}。","请原样记住编号 {}。"):
                text=prompt.format(number)
                self.assertEqual(exact(text,[]),number)
                self.assertEqual(exact("上一条消息中卡片的编号是什么？只输出数字。",
                                       [{"user":text,"reply":"无关的错误 1234"}]),number)

    def test_corrections_and_conflict(self):
        first={"user":"记住编号 0012。"}
        self.assertEqual(exact("更正为 0055。",[first]),"0055")
        self.assertEqual(exact("请重复编号。",[first,{"user":"更正为 0055。"}]),"0055")
        self.assertEqual(exact("编号不是0012，而是0011，请复述编号。",[]),"0011")
        self.assertEqual(exact("编号是多少？",[first,{"user":"编号是0001。"}]),ASK)
        self.assertEqual(exact("上一条消息中编号是多少？",[first,{"user":"编号是0001。"}]),"0001")
        self.assertEqual(exact("上一条消息中编号是多少？",[first,{"user":"下面是年份。"}]),ASK)
        self.assertIsNone(exact("改为 2020。",[first,{"user":"下面是年份。"}]))
        for text in ("编号是 12 34，请重复编号。","请复述编号 111 或 222",
                     "编号是11，另一个编号是22，请复述编号。","请重复编号1234567890123"):
            self.assertEqual(exact(text,[]),ASK)

    def test_never_take_assistant_or_foreign_history(self):
        for history in ([],[{"user":"你好","reply":"编号是019"}],
                        [{"source":"voice","user":"编号是010"}],
                        [{"user":"编号是019"},{"user":"你好"},{"user":"晴天"}]):
            self.assertEqual(exact("编号是多少？",history),ASK)

    def test_repetitions_or_free_chat(self):
        for original in ("001001","星星星星","好好学习，天天向上。好好学习，天天向上。","一二 一二"):
            self.assertEqual(exact("请原样复述「"+original+"」。",[]),original)
        for text in ("请重复两次编号123。","请重复编号 0011 两次。","说一说重复数字 1212",
                     "编号是1234，请问是什么颜色？","更正我的饮品是茶然后核对","刚才说的那朵花呢？",
                     "请原样复述「甲」和「乙」","请给 2020 写首诗","改为2020"):
            self.assertIsNone(exact(text,[]))
