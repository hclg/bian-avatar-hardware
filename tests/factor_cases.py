"""Sealed fixtures only. No runtime imports. Each tuple starts a fresh conversation."""
from acoustic_cases import Phrase

VOICES = (31, 97, 132)
DIALOGS = (
    (Phrase("你好小彼岸，能听见我说话吗", "greeting", "call"),
     Phrase("请告诉我当前音量", "status", "follow")),
    (Phrase("阿岸，你能听到吗", "greeting", "call"),),
    (Phrase("嘿彼岸，电量还剩多少", "status", "call"),),
    (Phrase("立刻把车停住", "brake", "urgent"),),
    (Phrase("请你不要动", "brake", "urgent"),),
    (Phrase("赶紧急停", "brake", "urgent"),),
    (Phrase("彼岸，请立刻停车", "brake", "call_stop"),),
    (Phrase("阿岸，马上别动", "brake", "call_stop"),),
    (Phrase("彼岸，不准往前走", "deny", "negative"),),
    (Phrase("请别再读下去了", "silence", "mute"),),
    (Phrase("听清楚了", "ignore", "similar"),),
    (Phrase("小庭院", "ignore", "similar"),),
    (Phrase("碧岸，能听到吗", "ignore", "similar"),),
    (Phrase("爸爸快点停车", "ignore", "bystander"),),
    (Phrase("播音员在念紧急停车", "ignore", "quoted"),),
    (Phrase("我没有让他停下", "ignore", "quoted"),),
    (Phrase("彼岸花又开了", "ignore", "noun"),),
)
NOTICE = "今天有新的消息"

# Disjoint from the original desktop/color regression. (request, expected condition, polarity, outcome)
CONDITIONS = (
    ("如果固件构建成功就检查是否保存了音乐", "firmware", True, "音乐"),
    ("检查桌面构建，若失败再查饮品偏好", "desktop", False, "饮品"),
    ("如果电量低于35就查询称呼", "battery<35", True, "称呼"),
    ("当音量高于65时检查是否保留颜色", "volume>65", True, "颜色"),
)
REFUSE = (
    "假如电量差不多就查询颜色",
    "若音量高于40就打开QQ音乐",
    "视频中说如果固件构建通过就查询称呼",
    "电量低于30或音量超过70就启动应用",
)
