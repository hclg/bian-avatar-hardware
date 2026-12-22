"""Frozen synthetic cohorts. Keep separate from runtime vocabularies and decoding."""
from dataclasses import dataclass
import hashlib
from pathlib import Path


@dataclass(frozen=True)
class Case:
    text: str
    goal: str
    speed: int = 175
    gain: float = 1
    noise: int = 0
    manual: bool = False
    interrupt: bool = False


# Match 2cdcc25 tests/voice_offline.py including shared encoder, session reuse and scoring.
ORIGINAL = (
    Case("机器人状态", "interrupt", manual=True, interrupt=True),
    Case("你好", "greeting", manual=True),
    Case("机器人状态", "status", manual=True),
    Case("系统状态", "status", manual=True),
    Case("在吗", "greeting", manual=True),
    Case("彼岸，你好", "greeting"),
    Case("彼岸，机器人状态", "status"),
    Case("今天下雨了", "ignore"),
    Case("前进", "ignore"),
    Case("急停", "brake"),
)

DEV = (
    Case("彼岸在吗", "greeting", 148),
    Case("小彼岸你好", "greeting", 200, .72),
    Case("彼岸系统状态", "status", 160, 1, 55),
    Case("停下", "brake", 150),
    Case("快停下", "brake", 190, .6),
    Case("停车", "brake", 170, 1, 85),
    Case("别动", "brake", 155),
    Case("他说急停", "ignore", 160),
    Case("彼岸花开了", "ignore", 180, .8),
    Case("几天", "ignore", 145),
    Case("比安你好", "ignore", 175, .7, 100),
    Case("停止播报", "silence", 160),
    Case("彼岸前进", "deny", 155),
    Case("向左转", "deny", 192, .65, 80, True),
    Case("你在吗", "greeting", 185, .45, 60, True),
    Case("现在几点了", "ignore", 165, 1, 65),
)

# No decoding, dictionary selection, threshold or policy tuning on this set.
HOLDOUT = (
    Case("你好，彼岸", "greeting", 163, .69),
    Case("阿岸你在吗", "greeting", 193, .85, 70),
    Case("彼岸硬件状态", "status", 145, .87, 40),
    Case("嘿彼岸，系统状态", "status", 187),
    Case("先停一下", "brake", 141, .82, 30),
    Case("立刻停下", "brake", 206, .8),
    Case("刹车", "brake", 168, .52, 95),
    Case("彼岸快停", "brake", 184),
    Case("请停车", "brake", 153, .93),
    Case("电视说停车", "ignore", 172, .87),
    Case("如果我说停下会怎样", "ignore", 158, .92, 60),
    Case("今天有几瓶水", "ignore", 196, .7),
    Case("机器人听写", "ignore", 149, .65),
    Case("比岸花", "ignore", 166, .55, 100),
    Case("小安你好吗", "ignore", 193),
    Case("别念了", "silence", 154, .92),
    Case("彼岸不要往前走", "deny", 161),
    Case("后退", "deny", 183, .81, 60, True),
    Case("请问天气怎么样", "ignore", 165, .28, 110),
    Case("请帮我查看一下", "ignore", 189, .73),
)

GROUPS = {"original": ORIGINAL, "dev": DEV, "holdout": HOLDOUT}


def frozen():
    legacy = Path(__file__).with_name("voice_offline.py")
    if hashlib.sha256(legacy.read_bytes()).hexdigest() != (
        "f0236eb1d893b543c48b909ae995044ec8d6a91134ccf5b8d06cb28f5d504b01"
    ):
        raise ValueError("original generator/scoring changed since 2cdcc25")
