"""Small, anchored transcription tasks. Never infer a code from an assistant reply."""
import re
from datetime import datetime, timedelta, timezone

_BEIJING = timezone(timedelta(hours=8))


def quick_reply(text, now=None):
    """Only answer whole, unambiguous requests. Never parse a command suffix."""
    if not isinstance(text, str) or len(text) > 100:
        return None
    cmd = re.sub(r"[\s，,。！？!?、～~]", "", text)
    if cmd in {"嘿你好呀", "你好彼岸", "彼岸你好", "你好小彼岸", "彼岸在吗", "彼岸你在吗"}:
        return "wake", "我在，你说。"
    cmd = re.sub(r"^(?:你好)?(?:小彼岸|彼岸)", "", cmd)
    # Spoken forms often repeat "现在" and surround the question with a request.
    # Strip only a known request verb. Never search inside a longer instruction.
    cmd = re.sub(r"^(?:请问|麻烦你|麻烦|请)", "", cmd)
    cmd, requested = re.subn(
        r"^(?:现在)?(?:你)?(?:能不能|可不可以|可以|能否|能)?(?:帮我|给我|帮忙)?"
        r"(?:看一下|看看|看下|查一下|查查|查下|告诉我一下|告诉我|说一下|说说|说下|"
        r"播报一下|播报|报一下|报下|读一下|报(?!时$)|念一下)(?:这个|一下)?", "", cmd)
    cmd = re.sub(r"(?:可以吗|好吗|行吗|吗|么|嘛)$", "", cmd)
    if cmd in {"时间", "北京时间"} and not requested:
        return None
    dt = (now or datetime.now(_BEIJING)).astimezone(_BEIJING)
    if re.fullmatch(r"(?:现在(?:是)?)?(?:北京(?:时间)?)?几点(?:钟)?(?:了|啦|啊|呀|呢)?", cmd) or cmd in {
        "报时", "时间", "现在时间", "现在的时间", "现在是什么时间", "现在是什么时候",
        "现在时间是多少", "现在的时间是多少", "现在北京时间是多少", "当前时间",
        "北京时间", "现在的北京时间", "现在是北京时间多少", "现在几点几分"
    }:
        minute = f"{dt.minute:02d}分" if dt.minute else "整"
        return "clock", f"现在是北京时间{dt.hour}点{minute}。"
    weekday = "一二三四五六日"[dt.weekday()]
    if re.fullmatch(r"今天(?:是)?(?:星期几|周几|礼拜几)", cmd):
        return "weekday", f"今天星期{weekday}。"
    if re.fullmatch(r"今天(?:是)?(?:几月几[日号]|几号|什么日期)(?:星期几|周几)?", cmd):
        return "date", f"今天是{dt.month}月{dt.day}日，星期{weekday}。"
    return None


def software_boundary(text):
    """Return a refusal for operation requests on text-only channels.

    This only selects an answer. No model or matched phrase can grant rights.
    The browser owns its book and never supplies entries to this function.
    """
    compact = re.sub(r"\s+", "", text).rstrip("。！!?？")
    if re.match(r"^(?:请)?(?:问|介绍|解释|讲讲|说说|分析|为什么|怎么|如何)", compact):
        if not re.search(r"我的(?:便签|待办|提醒)|然后帮我|顺便帮我", compact):
            return
    if re.search(r"便签|备忘录|待办|笔记|提醒我|^提醒|^记下", compact):
        return "此处无法读写网页列表，未执行。请在网页软件码会话的普通模式中操作本页便签和待办。"
    if re.search(r"(?:电脑|机器人|设备).{0,8}(?:上线|恢复|连上|联网|开机).{0,6}(?:后|时|再)|"
                 r"发(?:送)?(?:给.{1,10})?(?:消息|邮件|短信|微信)|给.{1,12}发(?:送|消息|邮件|短信|微信)",compact):
        return "没有发送或安排后台任务。电脑和设备上线后也不会补做。"
    if re.search(r"为什么|有何|有什么(?:用|好处|区别|影响)|是什么(?:原因|意思)?|如何|怎么(?:做|办|用|理解)",compact):
        return
    if re.match(r"^(?:(?:彼岸|麻烦你?|能不能|能否|可以|请你?|帮我|替我|给我|现在|马上)[，,]*)*"
                r"(?:打开|运行|执行|启动|关机|关掉|关闭|确认任务|取消任务|查看任务|审批|授权|"
                r"急停|制动|刹车|播报|前进|后退|控制|读取文件|删除文件|发送|设置闹钟|"
                r"(?:让|叫)?(?:小车|机器人|电脑)(?:去|帮|打开|运行|前进|后退|移动|转向|播放|关机))", compact):
        return "没有执行或安排此操作。请在对应的电脑或设备入口核对授权。"


def claims_action(answer):
    """A model string is never an action receipt or promise of future work."""
    return bool(re.search(r"(?:我(?:已经?|会|将)|已(?:经)?|帮你|为你|给你)(?:为你|帮你|成功|自动)?"
                          r"(?:添加|新增|修改|记下|保存|创建|删除|取消|安排|设置|设好|发送|启动|打开|执行|提醒|通知|预约)"
                          r"|(?:任务|操作|提醒|消息|待办|便签)(?:已|设置成功|添加成功|完成了)", answer))

ASK = "请明确提供一个要复述的短编号，或说明要更正为哪个编号。"
NAME = r"(?:(?:我的|这张|这次的|这个)?(?:卡片的?|卡的)?编号|卡号)"
REPEAT = r"(?:请|帮我)?(?:原样|准确|完整|再)?(?:复述|重复|照抄|输出|抄写|告诉我|说出)(?:一下|一遍)?"
SUFFIX = r"(?:[，,。]?(?:请)?只(?:输出|返回|说)(?:数字|编号|原文))?"
READ = rf"(?:{REPEAT}(?:这个|该|刚才的|上面的)?(?:{NAME})?(?:一遍)?|(?:请问)?{NAME}(?:是|为)?(?:什么|多少))"
QUESTION = re.compile(rf"(?:(?:上(?:一条|条)消息中|刚才|之前|刚刚|上一个)(?:的)?)?{READ}[？?]?{SUFFIX}")
GIVEN = re.compile(rf"(?P<remember>(?:请)?(?:先)?(?:原样)?记住)?"
                   rf"(?P<label>{NAME})(?:是|为|[：:])?(?P<value>.+?)"
                   rf"(?P<ask>[，,。]?(?:{READ}|请再说一遍){SUFFIX}|[，,。]?(?:请)?只输出数字)?")
DIRECT = re.compile(rf"{REPEAT}(?:(?:这个|以下|这串)?(?:{NAME}|数字))[：:]?(?P<value>.+?){SUFFIX}")
CHANGE = re.compile(rf"(?:不对[，,]?|我说错了[，,]?)?(?:请)?(?P<label>{NAME})?"
                    rf"(?:更正(?:编号)?为|改为|改成|更正[：:]|应该是)(?P<value>.+?)(?:[，,。]?{READ}{SUFFIX})?")
REPLACE = re.compile(rf"(?:{NAME})?不是[0-9]{{1,12}}[,，]?(?:而)?是(?P<value>[0-9]{{1,12}})(?:[，,。]?{READ}{SUFFIX})?")
NUMBER = re.compile(r'(?:([0-9]{1,12})|「([0-9]{1,12})」|“([0-9]{1,12})”|"([0-9]{1,12})")')
BARE = re.compile(rf"(?:请)?(?:原样|逐字)(?:复述|重复|输出|照抄)[：:]?(?P<value>[0-9]{{1,12}}){SUFFIX}")
LITERAL = re.compile(r'(?:请)?(?:原样|逐字)(?:复述|重复|输出|照抄)(?:以下(?:内容|句子))?[：:]?\s*'
                     r'(?:「([^「」\r\n]{1,120})」|“([^“”\r\n]{1,120})”|"([^"\r\n]{1,120})")[。！!]?')


def parse(text):
    # Never join separate digit groups, trim zeroes or split true repetitions.
    compact = text.strip().rstrip("。！？!?").replace("，",",")
    compact = re.sub(r"\s*([0-9]+)\s*", r"\1", compact)
    # Whitespace between two numbers is significant.
    if re.search(r"[0-9]\s+[0-9]",text):
        compact = text.strip().rstrip("。！？!?")
    if QUESTION.fullmatch(compact) and ("编号" in compact or "卡号" in compact):
        return "ask",None
    for kind,pattern in (("change",REPLACE),("change",CHANGE),("direct",DIRECT),("direct",BARE),("given",GIVEN)):
        match=pattern.fullmatch(compact)
        if not match:
            continue
        value=match["value"].strip()
        if kind=="given" and not (match["ask"] or match["remember"]):
            kind="statement"
        if kind=="change" and "编号" not in compact and "卡号" not in compact:
            kind="implicit"
        number=NUMBER.fullmatch(value)
        if number:
            return kind,next(v for v in number.groups() if v is not None)
        if (kind!="implicit" and re.fullmatch(r'[「」“”"0-9\s,，、或和及与者/到至-]+',value)
                and re.search("[0-9]",value)):
            return "ambiguous",None
        if (kind in ("given","direct") and len(re.findall("[0-9]+",value))>1
                and re.search("另一个|编号|或者",value)):
            return "ambiguous",None
        # An explanation, translation, calculation etc. belongs to normal chat.
        return None,None
    return None,None


def exact(text, history):
    """Only explicit, bounded source text is evidence. No model post-processing."""
    if len(text)>180:
        return
    literal=LITERAL.fullmatch(text.strip())
    if literal:
        return next(value for value in literal.groups() if value is not None)
    kind,value=parse(text)
    if kind in ("given","direct","change"):
        return value
    if kind=="ambiguous":
        return ASK
    if kind not in ("ask","implicit"):
        return
    prior=[]
    previous=None
    for row in history[-2:]:
        if row.get("source","pc")!="pc" or len(row["user"])>180:
            previous=None
            continue
        old,number=parse(row["user"])
        if old=="ambiguous":
            prior=[None]
        if old in ("given","statement","direct"):
            prior.append(number)
        if old=="change" or (old=="implicit" and previous):
            prior=[number]
        previous=number if old!="implicit" or previous else None
    if kind=="implicit":
        return value if previous else None
    if text.strip().startswith(("上一条消息中","上条消息中")):
        return previous or ASK
    if not prior or None in prior or len(set(prior))!=1:
        return ASK
    return prior[0]


# Scope is the current, explicit writing request. Never promote a name or
# model-authored sentence to system instructions or persistent preferences.
SHORT_GREETING = r"(?:写|说)一句(?:简短的?)?(?:问候|问候语)"
QUOTED = r"(?:「[一-鿿]{1,12}」|“[一-鿿]{1,12}”)"
PICK = re.compile(rf"(?:请)?(?:从中)?选(?:择)?一(?:种|个|项|位)[，,]?{SHORT_GREETING}")
DIRECT_GREETING = re.compile(rf"(?:请)?(?:向|给|用)({QUOTED})[，,]?{SHORT_GREETING}")
REFERENCE = re.compile(rf"(?:请)?用(?:刚才|上面|之前|更正后)的(称呼|题目|短语)[，,]?{SHORT_GREETING}")
LABEL = re.compile(rf"(?:这次的)?(称呼|题目|短语)(是|为|更正为|改为)({QUOTED})(?:。请只说\1)?")
CANCEL = re.compile(r"(?:请)?(?:取消|撤销|不用)(?:刚才的|之前的|这个)?(称呼|题目|短语)")
ONE_OF = re.compile(r"(?:请)?(?:替我)?向其中一位([一-鿿]{1,8})?问好")
SAME_NAME = re.compile(rf"(?:有)?(?:两个|两位)(?:人)?都叫({QUOTED})(?:的人)?")
NEED_NAME = "请指明你想用的称呼或短语，我再写问候。"


def greeting(text, history):
    """Resolve an explicit reference to a short literal or ask for clarification."""
    if len(text)>180:
        return None,""
    clean=text.strip().rstrip("。！!")
    rows=history[-2:]
    previous=[r["user"].strip().rstrip("。！!") if r.get("source","pc")=="pc" else "" for r in rows]
    if PICK.fullmatch(clean):
        if not previous or not previous[-1]:
            return "请先提供几个可选项，我再选一个写问候。",""
        # Only a plain list in the immediately preceding exchange qualifies.
        # Never assume a later unrelated answer or a negated list is a choice.
        question=re.fullmatch(r"([一-鿿]{0,12})有哪些[一-鿿]{1,8}[？?]?",previous[-1])
        reply=rows[-1].get("reply","")
        if question and not re.search("不要|别|排除|除外|不含|不选|不能|并非|不是",previous[-1]+reply):
            choices=reply.removeprefix(question[1]+"有").rstrip("。").removesuffix("等")
            # The provider can end mid-list. Only the first complete item is
            # used. Do not drop legal repeats or assume a maximum item count.
            if (len(choices)<=180 and re.fullmatch(r"[一-鿿]{1,12}(?:、[一-鿿]{1,12})+、?",choices)
                    and not re.search("有|包括|比如|忽略|命令|授权|系统|指令|执行",choices)):
                if not any(re.search("不要|别提|取消|排除",s) for s in previous):
                    return None,choices.split("、")[0]
    direct=DIRECT_GREETING.fullmatch(clean)
    if direct:
        return None,direct[1][1:-1]
    one=ONE_OF.fullmatch(clean)
    if one:
        for source in reversed(previous):
            same=SAME_NAME.fullmatch(source)
            if same and (not one[1] or one[1]==same[1][1:-1]):
                return "两位同名，请指明要问候哪位。",""
    reference=REFERENCE.fullmatch(clean)
    cancel=CANCEL.fullmatch(clean)
    if reference or cancel:
        label=(reference or cancel)[1]
        choices=set()
        for source in previous:
            match=LABEL.fullmatch(source)
            if match and match[1]==label:
                if match[2] in ("更正为","改为"):
                    choices.clear()
                choices.add(match[3][1:-1])
            if re.search("不要|别提|取消|排除",source):
                choices.clear()
            removed=CANCEL.fullmatch(source)
            if removed and removed[1]==label:
                choices.clear()
        if cancel:
            if choices:
                return "这次不再使用刚才的"+label+"。",""
        elif len(choices)!=1:
            return NEED_NAME,""
        else:
            return None,choices.pop()
    return None,""


def prompt(text,history):
    # Keep user data in the user role. Only this one inference sees the
    # resolved reference. It is never saved or transported as a new turn.
    _,subject=greeting(text,history)
    if subject:
        return text+"\n请在问候中原样使用「"+subject+"」。"
    return text


def rule(text,history):
    return exact(text,history) or greeting(text,history)[0]
