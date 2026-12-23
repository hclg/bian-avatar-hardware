"""Independent paraphrases, negative controls and explicit-only scope."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"server"))
from bian_facts import Facts, LIMIT
from bian_dialogue import prompt


class Recall(unittest.TestCase):
    def test_possessive_and_standalone_choice(self):
        f=Facts()
        self.assertEqual(f.respond("我的水壶颜色是深蓝色。"),"深蓝色")
        self.assertEqual(f.respond("我选了银色。"),"银色")
        self.assertEqual(f.respond("水壶是什么颜色？"),"银色")
        self.assertEqual(f.respond("改回。"),"深蓝色")

    def test_same_attribute_needs_target_and_original_value(self):
        facts=Facts()
        for question,value in [
                ("我买了三本画册。","三本"),("我订了六本月刊。","六本"),
                ("请把月刊的数量改成九本。","九本"),("画册有几本？","三本"),
                ("那月刊呢？","九本")]:
            self.assertEqual(facts.respond(question),value)
        for q in ("换成十本。","我要几本？","画册不是四本，是十本。","杂志改成两本。"):
            self.assertIn("请指明",facts.respond(q))
        self.assertEqual(facts.respond("月刊有多少本？"),"九本")
        self.assertEqual(facts.respond("画册有几本？"),"三本")

    def test_repeated_change_does_not_erase_preceding_value(self):
        f=Facts()
        for q,a in [
            ("剧场的位置定在广场东北角。","广场东北角"),
            ("更正一下，改到街心花园。","街心花园"),
            ("地点改为街心花园。","街心花园"),
            ("地点换回之前的位置。","广场东北角"),
            ("剧场在哪里？","广场东北角"),
            ("地点不是广场东北角，而是旧车站。","旧车站"),
        ]:
            self.assertEqual(f.respond(q),a)
        f.respond("地点不是旧车站。")
        self.assertIn("请确认",f.respond("剧场在哪里？"))
        self.assertEqual(f.respond("地点改回广场东北角。"),"广场东北角")

    def test_reported_conditional_quoted_denied_and_proposed_never_update(self):
        f=Facts()
        f.respond("讲师的名字是顾晴")
        for q in ("讲师的名字是小顾吗？","同学说讲师的名字是小顾。",
                  "听说名字改为小顾。","如果名字改为小顾呢？","把名字改成小顾吧。",
                  "名字不是顾晴吗？","请翻译“名字是小顾”。","名字也许改为小顾。",
                  "名字改成小顾，尚未确定。","别把名字改成小顾。","名字暂定为小顾。",
                  "名字改成小顾还是小江？","假设名字为小顾。","名字改为小顾可以吗？"):
            f.respond(q)
            self.assertEqual(f.respond("讲师叫什么名字？"),"顾晴",q)
            self.assertNotIn("小顾",repr(f))
        self.assertEqual(f.respond("讲师的名字改为顾老师。"),"顾老师")
        self.assertEqual(f.respond("讲师的名字改回去。"),"顾晴")
        self.assertIn("没有更改",f.respond("同学提议名字改为小顾，没确定。"))
        self.assertIsNone(f.respond("如果名字改为小顾会怎么样？"))
        self.assertEqual(f.respond("讲师叫什么名字？"),"顾晴")

    def test_long_thread_capacity_and_unrelated_turns(self):
        f=Facts()
        f.respond("开演时间是19:30。")
        f.respond("时间改为20:15。")
        for _ in range(35):
            self.assertIsNone(f.respond("请推荐一部电影。"))
        self.assertEqual(f.respond("开演时间是什么？"),"20:15")
        for index in range(LIMIT-1):
            f.respond(f"场次{index}的地点是东区。")
        self.assertIn("上限",f.respond("下一场的地点是西区。"))
        self.assertEqual(f.respond("开演时间改到21:00。"),"21:00")
        self.assertEqual(len(f.values),LIMIT)
        self.assertIsNone(f.respond("为什么天空是蓝色的？"))
        self.assertIsNone(f.respond("晴天是什么颜色？"))
        self.assertIsNone(f.respond("两百除以十等于多少？"))
        self.assertIsNone(f.respond("我现在应该先查哪里？"))
        self.assertEqual(f.respond("开演时间改到下午一点。"),"下午一点")

    def test_unresolved_model_question_verbatim(self):
        f=Facts()
        self.assertIsNone(f.respond("我的展厅取名为「四季」。请告诉我展厅的名字。"))
        self.assertIsNone(f.respond("刚才展厅叫什么名字？只输出名字。"))
        self.assertFalse(f.values or f.uncertain)
        q="最后为什么换路线？"
        self.assertEqual(prompt(q,[dict(user="我改主意了，换到西边。",reply="好。")]),q)
