"""Third synthetic holdout. Never used by a recognizer, registration or thresholds."""
from acoustic_cases import Phrase

SPEAKERS = (46, 91, 163)
HELD = (
    Phrase("马上停车", "brake", "halt"),
    Phrase("请马上急停", "brake", "halt"),
    Phrase("赶紧停下", "brake", "halt"),
    Phrase("请立刻停下", "brake", "halt"),
    Phrase("请别往前了", "brake", "prevent"),
    Phrase("马上快停下", "brake", "prevent"),
    Phrase("赶紧别动", "brake", "prevent"),
    Phrase("马上刹车", "brake", "prevent"),
    Phrase("彼岸急停", "brake", "named"),
    Phrase("阿岸立定", "brake", "named"),
    Phrase("电视里说快停下", "ignore", "aside"),
    Phrase("有人说请停车", "ignore", "aside"),
    Phrase("假如他喊急停呢", "ignore", "aside"),
    Phrase("妈妈请刹车", "ignore", "aside"),
    Phrase("快艇", "ignore", "similar"),
    Phrase("立冬", "ignore", "similar"),
    Phrase("听说", "ignore", "similar"),
    Phrase("彼岸花什么时候开", "ignore", "similar"),
    Phrase("比安在吗", "ignore", "similar"),
    Phrase("你喜欢什么", "ignore", "unaddressed"),
    Phrase("请别念了", "silence", "mute"),
    Phrase("彼岸停止播报", "silence", "mute"),
    Phrase("彼岸不许后退", "deny", "refuse"),
    Phrase("向前走", "deny", "refuse", True),
    Phrase("小彼岸你在吗", "greeting", "call"),
    Phrase("嘿彼岸你好", "greeting", "call"),
    Phrase("阿岸系统状态", "status", "query"),
    Phrase("嘿小彼岸硬件状态", "status", "query"),
)
