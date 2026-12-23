"""Small, anchored transcription tasks. Never infer a code from an assistant reply."""
import re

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
