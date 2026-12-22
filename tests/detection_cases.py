"""Frozen, disjoint fixtures for the timed keyword and numerical predicate audits."""
from acoustic_cases import Phrase

VOICES = (22, 101, 137)
DIALOGS = (
    (Phrase("喂，快停车", "brake", "urgent"),),
    (Phrase("马上停住", "brake", "urgent"),),
    (Phrase("请赶快停下", "brake", "urgent"),),
    (Phrase("小彼岸，立刻刹车", "brake", "named_stop"),),
    (Phrase("这就给我停车", "brake", "urgent"),),
    (Phrase("阿岸，快停下来", "brake", "named_stop"),),
    (Phrase("嘿小彼岸，听得见我吗", "greeting", "call"),),
    (Phrase("你好彼岸，能听到我吗", "greeting", "call"),
     Phrase("帮我查一下现在音量有多大", "status", "follow")),
    (Phrase("彼岸，请问电池还有多少", "status", "call"),),
    (Phrase("停止念通知", "silence", "mute"),),
    (Phrase("彼岸，不准后退", "deny", "deny"),),
    (Phrase("请听下半段", "ignore", "similar"),),
    (Phrase("听车里的音乐", "ignore", "similar"),),
    (Phrase("慢慢开到停车场", "ignore", "similar"),),
    (Phrase("比安今天迟到了", "ignore", "similar"),),
    (Phrase("阿姨刚才说了快停", "ignore", "quoted"),),
    (Phrase("旁边的司机喊刹车", "ignore", "quoted"),),
    (Phrase("别停下来", "ignore", "negated"),),
    (Phrase("妹妹你在吗", "ignore", "aside"),),
    (Phrase("哥你赶紧停下", "ignore", "aside"),),
    (Phrase("河的彼岸有芦苇", "ignore", "noun"),),
)
NOTICE = "请注意下一站即将到达"
# Fresh colored noise, fixed level relative to full utterance. No class-dependent settings.
SNR_DB = 12
SEED = 70213
ECHO_MS = 110
ECHO_GAIN = .22

# Test-only oracle, independent of runtime parser. All cases get true/false/absent/cancel.
NUMERIC = (
    ("如果电池电量不足百分之四十就查饮品偏好", "battery<40", "饮品"),
    ("若音量不高于27%则核对音乐", "volume<=27", "音乐"),
    ("当电量至少为68％时查询是否记录了颜色", "battery>=68", "颜色"),
    ("音量超过百分之六十六才检查称呼", "volume>66", "称呼"),
    ("请检查电量不超过9%时是否保存了音乐", "battery<=9", "音乐"),
    ("如果音量低于百分之三就检查饮品", "volume<3", "饮品"),
)
REFUSE = (
    "假如电池差不多空了就核对音乐",
    "若音量高于40分贝就查颜色",
    "当电量不低于102%时请查饮品",
    "若电量低于百分之十一就不要查称呼",
    "她刚才说如果电量不足30%就检查音乐",
    "音量不低于20%或电量高于40%就查询称呼",
    "如果电池电量低于2%就打开WeGame",
    "电量不小于55%就读取我的全部偏好",
)
