"""Local addressing policy shared by both voice entry points."""

import re
import time
from dataclasses import dataclass

import bian_apps

# 1. 明确呼叫“彼岸”的称呼词 -> 直接判定为对她说话 (0ms)
DIRECT_CALL_PATTERNS = (
    "彼岸",
    "小彼岸",
    "阿岸",
    "小智",
    "老婆",
    "宝贝",
    "宝宝",
    "亲爱的",
    "女友",
    "女朋友",
    "乖乖",
    "小可爱",
)

# 1.5 明确给“彼岸漫游体”下达的底盘运动/动作/系统控制指令 -> 0ms 直接放行
ROVER_COMMAND_PATTERNS = (
    "前进",
    "往前",
    "向前",
    "直走",
    "走一点",
    "走一步",
    "走两步",
    "过来",
    "走过来",
    "后退",
    "往后",
    "向后",
    "退后",
    "倒车",
    "退一点",
    "退一步",
    "左转",
    "向左",
    "往左",
    "右转",
    "向右",
    "往右",
    "掉头",
    "转弯",
    "转圈",
    "转个圈",
    "转一圈",
    "原地转",
    "停下",
    "停车",
    "急停",
    "别动",
    "立定",
    "扭一扭",
    "扭动",
    "跳个舞",
    "跳舞",
    "巡逻",
    "巡检",
    "凑近",
    "动一下",
    "动一动",
    "校准",
    "左轮",
    "右轮",
    "检查更新",
    "系统更新",
    "远程更新",
    "升级系统",
    "升级固件",
    "固件版本",
    "内核版本",
    "硬件状态",
    "音量",
    "大声点",
    "小声点",
    "声音大",
    "声音小",
    "休眠",
    "省电",
    "关机",
    "深度休眠",
    "睡一会",
)

# 2.5 明显指向第三人或背景音的关键词（活跃对话期仍交由 LLM 复核）
THIRD_PARTY_HINTS = (
    "妈",
    "爸",
    "哥",
    "姐",
    "弟",
    "妹",
    "老板",
    "同事",
    "快递",
    "外卖",
    "直播间",
    "小黄车",
    "点赞关注",
    "喂你好",
    "哪位",
)

# 2. 明确告知“不是跟你说/要求安静/在打电话” -> 直接静默退回待机 (0ms)
EXPLICIT_DISMISS_PATTERNS = (
    "不是跟你说",
    "不是和你说话",
    "不是跟你说话",
    "不是和你说",
    "不是叫你",
    "不是喊你",
    "没叫你",
    "没跟你说",
    "没和你说话",
    "没跟你说话",
    "没喊你",
    "没有叫你",
    "别插嘴",
    "别说话",
    "先别说话",
    "你先安静",
    "安静一会",
    "安静一下",
    "安静点",
    "先闭嘴",
    "闭嘴吧",
    "不用理我",
    "别理我",
    "不用管我",
    "我在打电话",
    "我接个电话",
    "打个电话",
    "接个电话",
    "先退下",
    "退下吧",
    "你先休息",
    "休息吧",
    "去待机",
    "待机吧",
)

# 3. 极短无意义环境杂音/单字语气词（在长时间无人对话后出现时忽略）
SHORT_NOISE_WORDS = {
    "嗯",
    "啊",
    "哦",
    "呃",
    "额",
    "唉",
    "哎",
    "喂",
    "哈",
    "嘶",
    "咳",
    "啧",
    "唔",
    "嘿",
    "呀",
    "哇",
}


MOVES = {
    "前进": "forward",
    "往前走": "forward",
    "后退": "backward",
    "左转": "turn_left",
    "右转": "turn_right",
}
BRAKES = {
    "停车",
    "停下",
    "停止",
    "急停",
    "停止移动",
    "别动",
    "立定",
    "立刻停车",
    "别往前了",
    "不要动",
    "快停",
    "快停下",
    "先停一下",
    "停一下",
    "立刻停下",
    "刹车",
    "停",
}
SILENCE = {"停止播报", "停一下播报", "停止朗读", "别念了", "不用读了", "停止说话"}
NAME = re.compile(r"^(?:你好|嘿|嗨)?(?:小彼岸|彼岸|阿岸)")
QUOTED = re.compile(
    r"[“”「」『』《》\"'‘’]|(?:他|她|老师|刚才|别人|有人|电视|视频|小孩)说|(?<![给跟对向听见听到])我说|"
    r"转述|台词|如果|假如|比如|复述|直播间|小黄车|点赞关注|下一集"
)
SIDE = re.compile(r"^(?:妈|爸|哥|姐|弟|妹|老师|老公|老婆|同事|老板|宝贝|宝宝|快递|外卖|小王|小李|大家)")
NEGATIVE = re.compile(r"不要|不许|不用|别再|别动|别|禁止|不准|取消|没让|没有让")
CONTROL = re.compile(
    r"打开|启动|开启|前进|后退|往前|往后|向前|向后|左转|右转|转圈|"
    r"移动|巡逻|走一|关机|重启|休眠|升级|删除|发送|点一下|点击|跳舞|停车|急停|停下"
)


def compact(text):
    return re.sub(r"[\s，,。！!、：:~～]", "", text.strip())


def command(text):
    return re.sub(r"^(?:(?:请|帮我|给我|麻烦你|马上|赶紧))+", "", NAME.sub("", compact(text)))


def direct_stop(text):
    return command(text) in BRAKES


# Full imperative syntax, not a substring search. None of these forms produce
# a conversation transcript, positive command, process name or permission.
_POLITE = re.compile(r"^(?:请[你您]?|麻烦[你您]?|劳驾|帮我|给我)?(?:立即|立刻|马上|赶快|赶紧|快点|先)?")
_HALT = re.compile(r"(?:把(?:小车|车子?|机器人|底盘))?停(?:住|下|下来|稳)(?:吧|了)?")
_MUTE = re.compile(r"(?:别|不要|不用)(?:继续|再)?(?:说|播|读|念|朗读|播报)(?:下去)?(?:了|啦)?")


def spoken_cue(text):
    raw = compact(text)
    if QUOTED.search(raw) or SIDE.search(raw):
        return None
    body = _POLITE.sub("", NAME.sub("", raw))
    if body in SILENCE or _MUTE.fullmatch(body):
        return "silence"
    if body in BRAKES or _HALT.fullmatch(body):
        return "stop"
    return None


def contact(text):
    body = NAME.sub("", compact(text)).rstrip("?？")
    return bool(re.fullmatch(r"(?:你好|您好|你?在(?:吗|不在)|你?能听(?:到|见)(?:我说话|我)?吗)[啊呀吗]?", body))


def legacy(text, age):
    """Observable decision of the previous early-return cascade."""
    old = re.sub(r"[？?；;“”\"'：:\-—]", "", compact(text))
    if not old:
        return "NO"
    if any(w in old for w in EXPLICIT_DISMISS_PATTERNS):
        return "STANDBY"
    if any(w in old for w in DIRECT_CALL_PATTERNS + ROVER_COMMAND_PATTERNS):
        return "YES"
    if old in SHORT_NOISE_WORDS and age > 8:
        return "NO"
    if re.match(r"^喂[，,？?！!]?(你好|哪位|在吗|干嘛|怎么了|喂)", text.strip()):
        return "STANDBY"
    return "NO" if any(w in old for w in THIRD_PARTY_HINTS) else "YES"


@dataclass(frozen=True)
class Decision:
    address: str
    reason: str
    intent: str = "none"
    allowed: bool = False
    target: str = ""


# Voice-only negative evidence. Never upgrade a route or reinterpret a command.
OTHER_LISTENER = re.compile(
    r"^(?:喂|哎|诶|你好|麻烦|那个|我说)?(?:你们|各位|大伙|老[王李张陈刘赵孙周吴杨]|"
    r"小[王李张陈刘赵孙周吴杨](?!子)|师傅|经理|主任|班长|同学们|哥哥|姐姐|爷爷|奶奶|叔叔|阿姨|"
    r"媳妇|亲爱的|亲们|兄弟们|家人们|同事们|妈妈|爸爸|爸|妈|老婆|老公|老师|宝贝|宝宝)"
)
REPORTED_CALL = re.compile(
    r"(?:他|她|他们|有人|刚才|电视里|视频里|手机里)(?:在|刚|又)?(?:喊|叫|问|提到|说)"
    r"|(?:我在|我正|我刚|我)(?:跟|和|对).{1,8}(?:说话|聊天|打电话|讲话)"
    r"|(?:不要|别|不用)(?:接话|回答我|回应我|理我)|没(?:在)?(?:跟|和|对)你(?:说|讲)"
    r"|(?:你|他|她|别人)(?:试试|试着|要|可以)?(?:喊|叫|说)(?:一下)?你好彼岸"
)


def device_address(text, verdict):
    if verdict.address != "YES" or verdict.intent != "chat":
        return verdict
    raw = compact(text).rstrip("?？")
    cmd = NAME.sub("", raw)
    if OTHER_LISTENER.search(cmd) or REPORTED_CALL.search(cmd):
        return Decision("NO", "aside")
    if not NAME.match(raw) and (raw in SHORT_NOISE_WORDS or raw in {"嗯嗯", "哎呀", "那个啊", "喂喂"}):
        return Decision("NO", "noise")
    if verdict.reason == "followup" and not re.search(
        r"^(?:那|继续|再|还有|刚才|然后|为什么|怎么|你能|你觉得|你刚才|你说的|能不能|谢谢|换个|换一个|不对|所以|深度思考)"
        r"|(?:呢|是吗|对吗|怎么回事|什么意思)$", raw
    ):
        return Decision("NO", "aside")
    return verdict


def guard_wake(text):
    # The board lacks an echo reference. Do not interrupt on our own name.
    raw = re.sub(r"[\W_]+", "", text.casefold())
    return bool(re.search(r"(?:彼岸|比岸|彼安|彼暗|比安|彼按|彼案|你好彼|nihaobian)", raw))


def decide(
    text,
    *,
    wake=False,
    manual=False,
    age=float("inf"),
    changed=False,
    media=False,
    echo=False,
    overlap=False,
    grants=(),
    moving=False,
    composed=False,
    condition_request=False,
):
    raw = compact(text)
    cmd = command(text)
    named = bool(NAME.match(raw))
    cue = spoken_cue(text) if composed else None
    if (direct_stop(text) or cue == "stop") and (moving or not (media or echo)):
        return Decision("YES", "emergency", "brake", True)
    if not raw or media or echo or overlap:
        return Decision("NO", "background")
    if cmd in SILENCE or cue == "silence":
        return Decision("YES", "interrupt", "silence", True)
    if any(w in raw for w in EXPLICIT_DISMISS_PATTERNS) or raw.startswith("喂你好"):
        return Decision("STANDBY", "dismiss")
    if re.match(r"^(?:你好|嘿|嗨)?(?:小)?彼岸花",raw) and not re.search(r"彼岸[，,！! ]",text):
        return Decision("NO","aside")
    if "举例" in raw and CONTROL.search(cmd):
        return Decision("NO","aside")
    # "我说" within a full contact question is not a quotation. Require the
    # explicit name (or an active wake window) and the entire existing greeting grammar.
    if (wake or composed and named) and not changed and not SIDE.search(raw) and contact(text):
        return Decision("YES", "direct", "chat")
    if condition_request and (not named or changed):
        return Decision("NO", "aside")
    planning = named and not changed and (cmd.startswith("规划") or condition_request)
    if condition_request:
        # Only remove the leading conditional marker for a direct private text
        # request. Nested quotes, other speakers and background stay excluded.
        quoted = re.sub(r"^(?:规划(?:按规则|按模型)?)?(?:请|帮我|麻烦你)*(?:如果|假如)", "", cmd)
    elif wake and not changed and not CONTROL.search(cmd) and not re.search(r"电量|音量|电池|固件|构建|任务|提醒", raw):
        quoted = re.sub(r"如果|假如|比如", "", raw)
    else:
        quoted = raw.replace("如果", "") if planning else raw
    if QUOTED.search(quoted) or SIDE.search(raw) or SIDE.search(NAME.sub("", raw)):
        return Decision("NO", "aside")
    if changed and not (manual or named):
        return Decision("STANDBY", "speaker")
    direct = named or manual or wake
    if not direct and not (0 <= age <= 6):
        return Decision("NO", "expired")
    if not direct and (any(w in raw for w in THIRD_PARTY_HINTS) or "彼岸" in raw):
        return Decision("NO", "aside")
    if cmd in ("那个", "就它", "打开它", "刚才那个", "再来一次", "打开", "过去", "这个"):
        return Decision("ASK", "ambiguous")
    if NEGATIVE.search(cmd) and CONTROL.search(cmd):
        return Decision("YES", "negation", "deny")
    if planning:
        return Decision("YES", "direct", "chat")
    app = bian_apps.requested_app(text)
    target = MOVES.get(cmd) or app
    if target:
        kind = "move" if cmd in MOVES else "app"
        # A recent reply or a wake event alone never grants permission to act.
        return Decision(
            "YES", "exact", kind, (named or manual) and not changed and kind in grants, target
        )
    if CONTROL.search(cmd):
        return Decision("YES", "not_exact", "deny")
    if not direct and raw in SHORT_NOISE_WORDS:return Decision("NO","noise")
    if not direct and not re.search(
        r"^(那|再|继续|还有|然后|为什么|怎么|好|是|不对|嗯|对|可以|谢谢|你)|[吗呢？?]$", raw
    ):
        return Decision("NO", "unrelated")
    return Decision("YES", "direct" if direct else "followup", "chat")


def route(text, *, mode="enforce", turn=None, **evidence):
    if mode not in ("legacy", "shadow", "enforce"):
        raise ValueError("invalid address mode")
    verdict = decide(text, **evidence)
    if mode != "enforce":
        old = legacy(text, evidence.get("age", float("inf")))
        if turn is not None and mode == "shadow":
            turn.shadow = old != verdict.address
        # Evaluate legacy conversation selection only. Never relax effect or privacy gates.
        if verdict.reason in ("expired", "unrelated", "followup") and not CONTROL.search(text):
            return Decision(old, "legacy", "chat" if old == "YES" else "none")
    return verdict


def on_connection(conn, text, turn=None):
    now = time.time()
    last = getattr(conn, "_last_assistant_reply_time", 0)
    speaker = getattr(conn, "current_speaker", None)
    prev = getattr(conn, "_bian_speaker", None)
    changed = bool(prev and speaker and prev != speaker)
    if changed:
        conn._last_assistant_reply_time = 0
        conn._bian_block_effects = True
    grants = getattr(conn, "bian_grants", ()) if getattr(conn, "bian_authenticated", False) else ()
    if getattr(conn, "_bian_block_effects", False):
        grants = ()
    result = route(
        text,
        mode=getattr(conn, "config", {}).get("bian_address", "enforce"),
        wake=getattr(conn, "just_woken_up", False),
        manual=getattr(conn, "client_listen_mode", "") == "manual",
        age=now - last,
        changed=changed,
        grants=grants,
        turn=turn,
        **{k: bool(getattr(conn, "bian_" + k, False)) for k in ("media", "echo", "overlap", "moving")},
    )
    if speaker and result.address == "YES":
        conn._bian_speaker = speaker
    return result


async def check_addressed_to_bian(conn, text):
    verdict = on_connection(conn, text)
    return verdict.address, verdict.reason
