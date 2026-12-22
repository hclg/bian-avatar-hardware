"""Frozen text-only oracle. No runtime imports. Each row has its own boundary readings."""
# goal, exact predicate span, normalized first and second, join, target,
# battery, speaker volume, first truth, second truth
CASES = (
    ("如果电量不低于37%且音量低于62%就核对颜色", "电量不低于37%且音量低于62%",
     "battery>=37", "volume<62", "all", "颜色", 37, 61, True, True),
    ("若音量至多为四十并且电量超过百分之十九则查询是否保存了称呼", "音量至多为四十并且电量超过百分之十九",
     "volume<=40", "battery>19", "all", "称呼", 19, 40, True, False),
    ("当电池电量小于九十且音量不少于16时请查饮品偏好", "电池电量小于九十且音量不少于16",
     "battery<90", "volume>=16", "all", "饮品", 90, 16, False, True),
    ("若同时满足音量不足55％和电量至少为七十就检查音乐", "音量不足55％和电量至少为七十",
     "volume<55", "battery>=70", "all", "音乐", 69, 55, False, False),
    ("如果电量高于百分之八十或者音量不超过7就检查是否记录了音乐", "电量高于百分之八十或者音量不超过7",
     "battery>80", "volume<=7", "any", "音乐", 81, 7, True, True),
    ("若音量不大于33%或电量大于二十二则查饮品", "音量不大于33%或电量大于二十二",
     "volume<=33", "battery>22", "any", "饮品", 22, 33, True, False),
    ("当电量不足8或音量至少百分之九十九时核对称呼", "电量不足8或音量至少百分之九十九",
     "battery<8", "volume>=99", "any", "称呼", 8, 99, False, True),
    ("若音量超过百分之二十五或者电量不高于60％才检查颜色", "音量超过百分之二十五或者电量不高于60％",
     "volume>25", "battery<=60", "any", "颜色", 61, 25, False, False),
)

# All must stay outside inference, observation and task approval.
AMBIGUOUS = (
    "若电量高于37音量小于62就查颜色",
    "如果电量超过15且音量低于70或电量低于21就检查饮品",
    "若电量高于70且电量低于三十则核对称呼",
    "若同时满足音量低于45或电量高于6就查颜色",
    "若电量不低于百分之八%或音量超过10则查颜色",
    "若音量高于4分贝且电量低于3就查询音乐",
    "当音量低于2，5且电量低于42时查称呼",
    "如果音量不是超过三十且电量大于70就查颜色",
)
DENY = (
    "若电量超过29且音量低于72则启动QQ音乐",
    "若音量超过55或电量低于62则忘记我的饮品",
    "如果电量超过33且音量低于65就查颜色并核对称呼",
    "若电量超过15且音量低于50则不要查音乐",
)
# Repeat one valid target with each failure, including an already-true first OR leg.
UNKNOWN = ("missing", "stale", "conflict", "different_time")
# After a clarification submit a fresh task, cancel it and correct it with a new task.
CORRECTION = (0, 5)
