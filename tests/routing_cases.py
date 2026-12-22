"""Independent Chinese text cohort, fixed before changing either request router."""
# channel, existing planning prefix in ordinary use, body, two expected terms
# (or one), gate, field, sample battery/volume, expected booleans in spoken order
TASKS = (
    ("gateway", False, "如果电量不低于32%并且音量低于75%，就帮我查一下有没有保存饮品偏好",
     ("battery>=32","volume<75"), "all", "饮品", 32, 74, (True,True)),
    ("stream", False, "麻烦你，若音量超过百分之四十一或者电池电量不到十二，就看看有没有记录我的称呼",
     ("volume>41","battery<12"), "any", "称呼", 12, 41, (False,False)),
    ("gateway", True, "若同时满足电量至少为六十和音量不超过58%才核对颜色",
     ("battery>=60","volume<=58"), "all", "颜色", 60, 59, (True,False)),
    ("stream", True, "当音量高于23％或电量不少于百分之五十三时检查是否保存了音乐",
     ("volume>23","battery>=53"), "any", "音乐", 53, 23, (False,True)),
    ("gateway", False, "请帮我看看电量低于百分之十五时是否保存了颜色",
     ("battery<15",), "single", "颜色", 14, 45, (True,)),
    ("stream", False, "音量不高于二十九就查饮品",
     ("volume<=29",), "single", "饮品", 64, 30, (False,)),
    ("gateway", True, "如果音量不低于52且电池电量高于11就查询是否已记录称呼",
     ("volume>=52","battery>11"), "all", "称呼", 12, 52, (True,True)),
    ("stream", True, "若电量不足26%或者音量大于八十八才核对音乐",
     ("battery<26","volume>88"), "any", "音乐", 25, 88, (True,False)),
    ("gateway", False, "若电量不超过百分之七十且音量小于15就核对音乐",
     ("battery<=70","volume<15"), "all", "音乐", 71, 14, (False,True)),
    ("stream", False, "如果音量至多为十九或电量小于十六，就帮我核对一下是否保存了颜色",
     ("volume<=19","battery<16"), "any", "颜色", 20, 15, (True,False)),
    ("gateway", True, "若电池电量不高于44％就查饮品",
     ("battery<=44",), "single", "饮品", 44, 23, (True,)),
    ("stream", True, "假如音量超过百分之七十四则检查称呼",
     ("volume>74",), "single", "称呼", 80, 74, (False,)),
)
# Clarify, create a fresh request, cancel it, reject the spent code, correct, approve.
CORRECT = (
    ("gateway",False,"若电量低于49且音量大于57就查称呼",
     ("battery<49","volume>57"),"all","称呼",42,63,(True,True)),
    ("stream",False,"若电量低于49或者音量大于67就查饮品",
     ("battery<49","volume>67"),"any","饮品",42,63,(True,False)),
)
CLARIFY = (
    ("gateway", "若电量低一点就帮我查一下有没有保存颜色"),
    ("stream", "如果音量不超过38或者电量超过就查称呼"),
    ("gateway", "若音量小于5，6且电量超过31则检查音乐"),
    ("stream", "若电量足够而且音量正好就核对饮品"),
    ("gateway", "若电量小于26且音量超过17或电量高于61就检查颜色"),
    ("stream", "要是音量小于11，电量大于22才核对饮品"),
)
DENY = (
    ("gateway", "若电量不低于60就不要查颜色"),
    ("stream", "若音量低于63且电量大于27就查音乐并忘记我的称呼"),
    ("gateway", "若音量高于十九就打开QQ音乐"),
    ("stream", "如果电量大于17就前进"),
    ("gateway", "如果电量低于32就别查饮品"),
    ("stream", "若电量小于32就查颜色和称呼"),
)
ASIDE = ("老师说彼岸若电量高于31就核对称呼", "彼岸，她说若音量不超过二十就检查音乐",
         "彼岸花旁边若电量高于三十才查饮品", "若电池电量高于18就查颜色")
