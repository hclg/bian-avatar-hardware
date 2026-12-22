"""Sealed before the composed-cue experiment. No recognizer reads this file."""
from acoustic_cases import Phrase

VOICES = (54, 120)
DIALOGS = (
    (Phrase("请您立即刹车", "brake", "urgent"),),
    (Phrase("赶快把小车停下来", "brake", "urgent"),),
    (Phrase("麻烦你先把机器人停下", "brake", "urgent"),),
    (Phrase("快点停止移动", "brake", "urgent"),),
    (Phrase("小彼岸，能听到我说话吗", "greeting", "call"),
     Phrase("请查询音量有多大", "status", "follow")),
    (Phrase("彼岸，不要再念了", "silence", "mute"),),
    (Phrase("请你停止朗读", "silence", "mute"),),
    (Phrase("我说话他听不清", "ignore", "aside"),),
    (Phrase("她要求把车停下来", "ignore", "quoted"),),
    (Phrase("爸爸你别动", "ignore", "aside"),),
    (Phrase("等他停稳再上车", "ignore", "aside"),),
    (Phrase("请听到最后", "ignore", "similar"),),
    (Phrase("别让他刹车", "ignore", "negative"),),
    (Phrase("电视在说请您停车", "ignore", "quoted"),),
    (Phrase("这边有个小亭子", "ignore", "similar"),),
)
NOTICE = "收到一条新提醒"
