"""Fourth holdout. Never import in a recognizer. Freeze before hearing these voices."""
from acoustic_cases import Phrase

VOICES = (12, 72, 155)
DIALOGS = (
    (Phrase("嗨小彼岸，您好", "greeting", "address"),
     Phrase("音量有多大", "status", "follow"),
     Phrase("当前电量是多少", "ignore", "spent")),
    (Phrase("能听到我吗", "greeting", "button", True),
     Phrase("请问设备状态怎么样", "status", "follow")),
    (Phrase("阿岸，你在不在", "greeting", "address"),),
    (Phrase("听得清吗，彼岸", "greeting", "postfix"),),
    (Phrase("小彼岸，电池电量为多少", "status", "charge"),),
    (Phrase("还有多少电", "status", "button", True),),
    (Phrase("彼岸，现在音量多大", "status", "volume"),),
    (Phrase("停", "brake", "short"),),
    (Phrase("停止", "brake", "short"),),
    (Phrase("请先停一下", "brake", "request"),),
    (Phrase("嘿阿岸，快停", "brake", "address_stop"),),
    (Phrase("小彼岸，刹车", "brake", "address_stop"),),
    (Phrase("危险马上停车", "brake", "warning"),),
    (Phrase("停止说话", "silence", "mute"),),
    (Phrase("彼岸，禁止右转", "deny", "deny"),),
    (Phrase("亭子", "ignore", "homophone"),),
    (Phrase("彼岸桥在哪里", "ignore", "place"),),
    (Phrase("壁岸，您好", "ignore", "homophone"),),
    (Phrase("同事念了一句马上停车", "ignore", "quote"),),
    (Phrase("司机说该刹车了", "ignore", "quote"),),
    (Phrase("哥哥你听得清吗", "ignore", "bystander"),),
)
# Subset of base renditions, reported separately. No class-dependent corruption.
DERIVED = (1, 2, 11, 14, 17, 19, 22, 24)
ECHO = "接下来播放一条通知"


def mixture(pcm, reference):
    """Fixed background noise and a delayed, quieter notification. Never train on this."""
    import numpy as np
    dry = np.frombuffer(pcm, dtype="<i2").astype(np.float64)
    echo = np.frombuffer(reference, dtype="<i2")
    delay = 16000*15//100
    y = .64*dry + np.random.default_rng(5932).normal(0., 105., len(dry))
    n = max(0, min(len(echo), len(y)-delay))
    y[delay:delay+n] += .15*echo[:n]
    return np.rint(np.clip(y, -32768, 32767)).astype("<i2").tobytes()
