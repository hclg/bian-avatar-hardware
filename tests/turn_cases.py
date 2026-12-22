"""Fresh, evaluation-only continuous contrast, frozen before the turn-boundary fixes.
Each listen covers a complete flow. No injected wake, speaker evidence or endpoints.
Score all rows, including no turn, exactly as in flow_eval and multi_eval.
"""
from acoustic_cases import Phrase

SID = 93
LEAD_MS = 330
GAP_MS = 2130
FLOWS = (
    (Phrase("彼岸，您能听见我吗", "greeting", "name"),
     Phrase("请查询现在的电池电量", "status", "follow")),
    (Phrase("嘿阿岸，在不在啊", "greeting", "name"),
     Phrase("请告诉我音量有多大", "status", "follow")),
    (Phrase("小彼岸，当前电池还剩多少", "status", "direct"),
     Phrase("你好彼岸，请问音量为多少", "status", "direct")),
    (Phrase("麻烦您把车停稳", "brake", "polite"),
     Phrase("请赶快把机器人停住", "brake", "urgent"),
     Phrase("彼岸，快点停下吧", "brake", "named_brake")),
    (Phrase("同事让我去河的彼岸", "ignore", "aside"),
     Phrase("同学把音量调小一点", "ignore", "aside"),
     Phrase("姐姐说彼岸听得到吗", "ignore", "quote"),
     Phrase("比岸上的灯光亮", "ignore", "near"),
     Phrase("这里禁止停车等人", "ignore", "negation"),
     Phrase("亭子旁边有个信箱", "ignore", "near")),
)
