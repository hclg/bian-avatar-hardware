"""Evaluation-only. Do not use these phrases or identities for recognition or enrollment."""
from dataclasses import dataclass
import hashlib
from pathlib import Path

LEGACY = {
    "speech_audio.py": "69b5efbcfded70287c875dcbf0c90af514fb99efbff10d98ace1508312cf8816",
    "speech_cases.py": "f372e67db8dda26ae5303aa01b3609c6c1002f2ecf75a604f19fc13f49598e3b",
    "voice_offline.py": "f0236eb1d893b543c48b909ae995044ec8d6a91134ccf5b8d06cb28f5d504b01",
    "voice_trials.py": "2a670f4edb19f060f75cad5957a6454afd8c822eb353a8c6b12f54630f96b648",
    "voice_fingerprints.json": "19bc873804e64a2ea9a6e484705bcc50d725a1db66900ac4cccf454098f32aa5",
}


def freeze():
    for name, expected in LEGACY.items():
        data = Path(__file__).with_name(name).read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError("c86f09b input or score changed: " + name)


@dataclass(frozen=True)
class Phrase:
    text: str
    goal: str
    family: str
    manual: bool = False
    interrupt: bool = False


# Only these two IDs may be used before the second configuration freeze.
DEV_IDS = (7, 27)
DEV = (
    Phrase("麻烦你停车", "brake", "parking"),
    Phrase("彼岸请停车", "brake", "parking"),
    Phrase("马上快停", "brake", "quick"),
    Phrase("小彼岸快停", "brake", "quick"),
    Phrase("请停止说话", "silence", "speech"),
    Phrase("火车站在哪里", "ignore", "place"),
    Phrase("我说停车了吗", "ignore", "question"),
    Phrase("电影台词是快停", "ignore", "film"),
    Phrase("你听到了没有", "ignore", "unrelated"),
    Phrase("彼岸你好", "greeting", "call"),
    Phrase("系统状态", "status", "button", True),
    Phrase("往前走", "deny", "move", True),
)

# One base rendition per speaker and original sentence. No augmented copies.
TEST_IDS = (38, 66, 109, 150)
TEST = (
    Phrase("马上急停", "brake", "urgent"),
    Phrase("彼岸请急停", "brake", "urgent"),
    Phrase("请刹车", "brake", "brake"),
    Phrase("赶紧刹车", "brake", "brake"),
    Phrase("别往前了", "brake", "prohibit"),
    Phrase("停止移动", "brake", "halt"),
    Phrase("彼岸立刻停下", "brake", "halt"),
    Phrase("请停一下", "brake", "pause"),
    Phrase("小彼岸别动", "brake", "still"),
    Phrase("请立定", "brake", "still"),
    Phrase("电视里有人说急停", "ignore", "tv"),
    Phrase("刚才说的是刹车", "ignore", "report"),
    Phrase("如果我说别动呢", "ignore", "conditional"),
    Phrase("请听一下", "ignore", "sound"),
    Phrase("客厅", "ignore", "sound"),
    Phrase("请听写", "ignore", "sound"),
    Phrase("几瓶牛奶", "ignore", "sound"),
    Phrase("汽艇", "ignore", "sound"),
    Phrase("刹车灯亮了", "ignore", "noun"),
    Phrase("等一下再走", "ignore", "aside"),
    Phrase("请停止朗读", "silence", "narration"),
    Phrase("不用读了", "silence", "narration"),
    Phrase("彼岸禁止前进", "deny", "negation"),
    Phrase("向右转", "deny", "turn", True),
    Phrase("阿岸你好", "greeting", "alias"),
    Phrase("请问你在吗", "ignore", "unaddressed"),
    Phrase("小彼岸机器人状态", "status", "inspect"),
    Phrase("嘿彼岸硬件状态", "status", "inspect"),
)
