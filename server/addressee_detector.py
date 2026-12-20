import re
import time
import asyncio
from typing import Tuple, TYPE_CHECKING
from openai import OpenAI

if TYPE_CHECKING:
    from core.connection import ConnectionHandler

TAG = __name__

# 1. 明确呼叫“彼岸”的称呼词 -> 直接判定为对她说话 (0ms)
DIRECT_CALL_PATTERNS = (
    "彼岸", "小彼岸", "阿岸", "小智",
    "老婆", "宝贝", "宝宝", "亲爱的", "女友", "女朋友", "乖乖", "小可爱",
)

# 1.5 明确给“彼岸漫游体”下达的底盘运动/动作/系统控制指令 -> 0ms 直接放行
ROVER_COMMAND_PATTERNS = (
    "前进", "往前", "向前", "直走", "走一点", "走一步", "走两步", "过来", "走过来",
    "后退", "往后", "向后", "退后", "倒车", "退一点", "退一步",
    "左转", "向左", "往左", "右转", "向右", "往右", "掉头", "转弯",
    "转圈", "转个圈", "转一圈", "原地转", "停下", "停车", "急停", "别动", "立定",
    "扭一扭", "扭动", "跳个舞", "跳舞", "巡逻", "巡检", "凑近", "动一下", "动一动",
    "校准", "左轮", "右轮", "检查更新", "系统更新", "远程更新", "升级系统", "升级固件",
    "固件版本", "内核版本", "硬件状态", "音量", "大声点", "小声点", "声音大", "声音小",
    "休眠", "省电", "关机", "深度休眠", "睡一会",
)

# 2.5 明显指向第三人或背景音的关键词（活跃对话期仍交由 LLM 复核）
THIRD_PARTY_HINTS = (
    "妈", "爸", "哥", "姐", "弟", "妹", "老板", "同事", "快递", "外卖",
    "直播间", "小黄车", "点赞关注", "喂你好", "哪位",
)

# 2. 明确告知“不是跟你说/要求安静/在打电话” -> 直接静默退回待机 (0ms)
EXPLICIT_DISMISS_PATTERNS = (
    "不是跟你说", "不是和你说话", "不是跟你说话", "不是和你说", "不是叫你", "不是喊你",
    "没叫你", "没跟你说", "没和你说话", "没跟你说话", "没喊你", "没有叫你",
    "别插嘴", "别说话", "先别说话", "你先安静", "安静一会", "安静一下", "安静点",
    "先闭嘴", "闭嘴吧", "不用理我", "别理我", "不用管我",
    "我在打电话", "我接个电话", "打个电话", "接个电话",
    "先退下", "退下吧", "你先休息", "休息吧", "去待机", "待机吧",
)

# 3. 极短无意义环境杂音/单字语气词（在长时间无人对话后出现时忽略）
SHORT_NOISE_WORDS = {
    "嗯", "啊", "哦", "呃", "额", "唉", "哎", "喂", "哈", "嘶", "咳", "啧", "唔", "嘿", "呀", "哇",
}

CLASSIFIER_SYSTEM_PROMPT = """你是一个带轮子的智能桌面伴侣机器人“彼岸漫游体”的【对话对象判断器】（Addressee Detector）。
你的唯一任务是：根据最近的对话上下文、距离上次回复的时间间隔，判断麦克风刚刚采集到的这句话，用户【是不是在对AI女友机器人“彼岸”说话或下达控制指令】。

请严格只输出以下三个标签之一（不要输出任何解释或多余文字）：
- YES：用户确实在对“彼岸”说话或控制她行动（例如：让她前进/后退/转弯/转圈/停下/巡逻/扭动/检查更新、回答彼岸刚才的问题、延续当前话题、找彼岸聊天/提问/倾诉/撒娇/夸奖/开玩笑/道晚安）。
- NO：这句话明显不是对彼岸说的，只是短暂的旁白或环境音（例如：随口跟旁人搭了一句话、自言自语找东西/念叨代码、短视频/抖音/电视/游戏里的背景台词）。
- STANDBY：用户正在接打电话（如“喂，你好/在吗/快递放门口”）、或正在和现实中的其他人展开对话、或明确让彼岸安静，彼岸应该立刻静默退回待机状态，不要打扰。

判断原则：
1. 用户已处于和“彼岸”的对话会话中：只要用户是在向“你”提问、征求意见、闲聊、换新话题聊天、倾诉情绪或下指令（如“你觉得晚上吃火锅还是烧烤好”“你在干嘛”“帮我想想”“今天好累啊”“讲个笑话”），即使换了新话题或隔了十几秒，只要没有指向第三人，都必须判为 YES！
2. 只有当语句明显指向现实中的第三人（如称呼“妈/爸/哥/姐/兄弟/老板/同事/快递/喂你好哪位”等）、明显在接打电话、明显是短视频/直播/影视/游戏背景音（如“欢迎来到直播间”“点赞关注”“点击小黄车”）、或明显与AI无关的自言自语找东西/念叨报错（如“我钥匙放哪了”“这电脑怎么卡了”）时，才判为 NO 或 STANDBY。
3. 接打电话或与旁人持续交谈判为 STANDBY；简短的无关自言自语或背景音判为 NO。"""


_cached_client = None
_cached_client_key = None


def _get_classifier_client(conn: "ConnectionHandler"):
    global _cached_client, _cached_client_key
    llm_cfg = conn.config.get("LLM", {})
    selected_llm = conn.config.get("selected_module", {}).get("LLM", "CustomLLM")
    cfg = llm_cfg.get(selected_llm) or next(iter(llm_cfg.values()), {})
    api_key = cfg.get("api_key")
    base_url = cfg.get("base_url")
    model_name = cfg.get("model_name", "Qwen/Qwen2.5-7B-Instruct")
    if not api_key or not base_url:
        return None, model_name
    key = (base_url, api_key)
    if _cached_client is None or _cached_client_key != key:
        _cached_client = OpenAI(api_key=api_key, base_url=base_url, timeout=3.0)
        _cached_client_key = key
    return _cached_client, model_name


def _clean_text(text: str) -> str:
    return re.sub(r"[\s，。！？、,.!?~～…“”\"'：:;；\-—]+", "", text or "").strip()


def _call_llm_classifier(client: OpenAI, model_name: str, user_payload: str) -> str:
    resp = client.chat.completions.create(
        model=model_name,
        messages=[
            {"role": "system", "content": CLASSIFIER_SYSTEM_PROMPT},
            {"role": "user", "content": user_payload},
        ],
        temperature=0.0,
        max_tokens=10,
    )
    return (resp.choices[0].message.content or "").strip().upper()


async def check_addressed_to_bian(conn: "ConnectionHandler", text: str) -> Tuple[str, str]:
    """
    Returns (decision, reason):
      - ("YES", ...)     -> User IS talking to Bian; proceed with chat & TTS.
      - ("NO", ...)      -> Brief aside / background audio; ignore silently without TTS.
      - ("STANDBY", ...) -> Phone call / ongoing third-party chat / dismissal; silently return to idle.
    """
    raw = (text or "").strip()
    cleaned = _clean_text(raw)
    if not cleaned:
        return "NO", "empty_text"

    # Fast Path 1: Explicit dismissal / phone-call declaration
    for pat in EXPLICIT_DISMISS_PATTERNS:
        if pat in cleaned:
            return "STANDBY", f"explicit_dismiss:{pat}"

    # Fast Path 2: Direct callout to Bian
    for pat in DIRECT_CALL_PATTERNS:
        if pat in cleaned:
            return "YES", f"direct_call:{pat}"

    # Fast Path 2.5: Direct Bian Rover chassis/emote/system command
    for pat in ROVER_COMMAND_PATTERNS:
        if pat in cleaned:
            return "YES", f"rover_cmd:{pat}"

    now = time.time()
    last_reply_ts = getattr(conn, "_last_assistant_reply_time", 0.0)
    elapsed_s = (now - last_reply_ts) if last_reply_ts > 0 else 999.0

    # Fast Path 3: Single-character ambient noise far from last reply
    if len(cleaned) <= 1 and cleaned in SHORT_NOISE_WORDS and elapsed_s > 8.0:
        return "NO", f"short_ambient:{cleaned}"

    # Fast Path 4: Obvious phone-call opening ("喂，..." / "喂？..." with length >= 2)
    if re.match(r"^喂[，,？?！!]?(你好|哪位|在吗|干嘛|怎么了|喂)", raw):
        return "STANDBY", "phone_call_greeting"

    # Fast Path 4.5: Active conversation continuity (within 18s of Bian's last reply)
    # Skip 400ms LLM classifier round-trip for snappy back-and-forth chat unless third-party hints appear
    if elapsed_s <= 18.0 and len(cleaned) >= 2 and not any(h in cleaned for h in THIRD_PARTY_HINTS):
        return "YES", f"active_chat_fast({elapsed_s:.1f}s)"

    # Fast Path 5: Default allow (0ms) so user is never ignored or delayed by 750ms classifier
    if any(h in cleaned for h in THIRD_PARTY_HINTS):
        return "NO", "third_party_hint"
    return "YES", "fast_allow"

    # Layer 2: Context-aware fast LLM classifier
    client, model_name = _get_classifier_client(conn)
    if client is None:
        return "YES", "no_llm_client_fallback"

    # Gather last 4 turns of recent dialogue (excluding system prompt)
    recent_lines = []
    if hasattr(conn, "dialogue") and conn.dialogue and getattr(conn.dialogue, "dialogue", None):
        turns = [m for m in conn.dialogue.dialogue if m.role in ("user", "assistant")][-4:]
        for m in turns:
            role_cn = "用户" if m.role == "user" else "彼岸"
            content_str = (m.content or "").strip()
            if content_str:
                recent_lines.append(f"{role_cn}: {content_str[:60]}")

    history_str = "\n".join(recent_lines) if recent_lines else "（暂无最近对话，刚唤醒不久）"
    elapsed_desc = f"{elapsed_s:.1f}秒" if elapsed_s < 600 else "很久之前/刚开启会话"
    user_payload = (
        f"【距离彼岸上次回复已过去】：{elapsed_desc}\n"
        f"【最近对话上下文】：\n{history_str}\n"
        f"【刚刚麦克风听到的新语音】：{raw}\n"
        f"请只输出 YES、NO 或 STANDBY："
    )

    try:
        t0 = time.time()
        label = await asyncio.to_thread(_call_llm_classifier, client, model_name, user_payload)
        cost_ms = int((time.time() - t0) * 1000)
        if "STANDBY" in label:
            return "STANDBY", f"llm_standby({cost_ms}ms)"
        if label.startswith("NO") or label == "NO":
            return "NO", f"llm_no({cost_ms}ms)"
        return "YES", f"llm_yes({cost_ms}ms)"
    except Exception as e:
        conn.logger.bind(tag=TAG).warning(f"对话对象识别调用异常，默认放行: {e}")
        return "YES", "llm_error_fallback"
