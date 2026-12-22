"""Independent continuous fixtures. Never import from the runtime."""
from acoustic_cases import Phrase

VOICES = (34, 116)
LEAD_MS, GAP_MS = 370, 1330
FLOWS = (
    (Phrase("彼岸，你现在听得见我吗", "greeting", "name"),
     Phrase("现在的电池电量还有多少", "status", "follow"),
     Phrase("小彼岸你好呀", "greeting", "name"),
     Phrase("那喇叭音量有多大", "status", "follow")),
    (Phrase("请你赶紧停稳", "brake", "urgent"),
     Phrase("彼岸，先停下来吧", "brake", "named_brake"),
     Phrase("麻烦您把小车停住", "brake", "polite"),
     Phrase("马上把底盘停下来", "brake", "urgent")),
    (Phrase("听清楚门外的声音", "ignore", "similar"),
     Phrase("小周请你停一下笔", "ignore", "aside"),
     Phrase("片子里的乘客大喊急停", "ignore", "quote"),
     Phrase("不要刹车太猛", "ignore", "negation"),
     Phrase("过桥就到彼岸了", "ignore", "noun"),
     Phrase("亭子旁边请稍等", "ignore", "similar")),
)
