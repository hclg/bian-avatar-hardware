"""Preregistered continuous flows. Evaluation only. One listen start per flow."""
from acoustic_cases import Phrase

VOICES = (14, 76, 128)
# Each gap is digitally silent, no VAD labels, forced endpoints or state hints on the wire.
LEAD_MS = 270
GAP_MS = 1470
FLOWS = (
    (Phrase("小彼岸，您在吗", "greeting", "name"),
     Phrase("请问现在电量是多少", "status", "follow"),
     Phrase("阿岸，你能听见吗", "greeting", "name"),
     Phrase("请问当前音量是多大", "status", "follow")),
    (Phrase("麻烦你立即停住", "brake", "polite"),
     Phrase("劳驾赶紧停车", "brake", "polite"),
     Phrase("彼岸，立即停住吧", "brake", "named_brake"),
     Phrase("麻烦先刹车", "brake", "urgent"),
     Phrase("请先别动", "brake", "urgent")),
    (Phrase("听听门铃", "ignore", "similar"),
     Phrase("比岸边更远", "ignore", "similar"),
     Phrase("对面的同学喊了声快停下", "ignore", "quote"),
     Phrase("小伙子请停车买票", "ignore", "aside"),
     Phrase("不要停车等我", "ignore", "negation"),
     Phrase("客厅的钟慢了", "ignore", "similar"),
     Phrase("彼岸花在坡上", "ignore", "noun")),
)
