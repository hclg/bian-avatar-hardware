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
