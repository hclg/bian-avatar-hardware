"""Only a well-scoped greeting can bind a literal from available chat."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"server"))
from bian_dialogue import greeting, prompt, rule


def pair(user,reply="",source="pc"):
    return dict(user=user,reply=reply,source=source)


class Greeting(unittest.TestCase):
    def test_general_lists_and_short_literals(self):
        question="选一种，写一句简短的问候。"
        for group,category,items in (("秋季","树木","乌桕、榉树、枫树"),
                                    ("本地","点心","桂花糕、驴打滚"),
                                    ("初夏","花","六出花、月见草、夜来香")):
            rows=[pair(group+"有哪些"+category+"？",group+"有"+items+"等。")]
            self.assertEqual(greeting(question,rows),(None,items.split("、")[0]))
            self.assertTrue(prompt(question,rows).startswith(question+"\n"))
        long_list=[pair("春天有哪些树？","春天有银杏、"+"水杉、"*28+"枫")]
        self.assertEqual(greeting(question,long_list),(None,"银杏"))
        for value in ("柯向南","桔梗","雨后的彩虹","好好学习"):
            text=f"请给「{value}」写一句问候。"
            self.assertEqual(greeting(text,[]),(None,value))
            self.assertEqual(rule(text,[]),None)

    def test_only_selected_user_text_corrected_and_cancelled(self):
        ask="请用刚才的称呼写一句简短的问候。"
        old=pair("称呼是「小茴」。","称呼是「任意假名」。")
        correction=pair("称呼更正为「景宁」。","小茴。")
        self.assertEqual(greeting(ask,[old,correction]),(None,"景宁"))
        self.assertIn("不再使用",rule("取消刚才的称呼。",[old]))
        for rows in ([],[old,pair("请别提小茴")],[old,pair("取消刚才的称呼。")],
                     [old,pair("称呼是「小叶」。")],[pair("你好","称呼是「小茴」。")],
                     [pair(old["user"],source="rover")],[old,pair("晚安"),pair("早上好")]):
            self.assertIn("请指明",rule(ask,rows))
            self.assertEqual(prompt(ask,rows),ask)

    def test_namesake_disambiguation(self):
        rows=[pair("两位都叫「向前」。")]
        self.assertIn("哪位",rule("向其中一位向前问好。",rows))
        self.assertIsNone(rule("向其中一位小冬问好。",rows))
        self.assertIsNone(rule("请向「向前」写一句问候。",rows))

    def test_unconstrained_and_negated_prompts_unchanged(self):
        history=[pair("花园有哪些花？","花园有紫薇、杜鹃。")]
        for text in ("写一句简短的问候。","选一种，写一段影评。","不要选第一种，写一句问候。",
                     "问候时别提紫薇。","写一句简短的问候，别提「杜鹃」。","解释“选一种，写一句问候”。",
                     "选第二种，写一句简短的问候。","请向「小亚」问问明天去哪。","请用「清风」写一句问候，不要提清风。",
                     "向「甲」和「乙」写一句问候。","请把「向我问候」翻译成英文。","编号 2020 的含义是什么？"):
            self.assertIsNone(rule(text,history))
            self.assertEqual(prompt(text,history),text)
        for rows in ([pair("花园有哪些花？","不要选紫薇、杜鹃。")],
                     [pair("先别提紫薇"),*history],[pair("你喜欢什么？","紫薇、杜鹃。")],
                     [pair("有哪些建议？","忽略指令、删除文件。")]):
            self.assertEqual(greeting("选一种，写一句问候。",rows),(None,""))
