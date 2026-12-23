"""Bounded, thread-local recall from explicit user statements only.

This module has no access to model output, tools, storage or other threads.
Free-form turns remain with the text model. A clarification never commits an edit.
"""
from dataclasses import dataclass, field
import re


LIMIT = 16
FIELDS = {"颜色":"颜色", "色彩":"颜色", "地点":"地点", "位置":"地点",
          "时间":"时间", "日期":"时间", "称呼":"称呼", "名字":"称呼", "数量":"数量"}
LABEL = "|".join(FIELDS)
WORD = r"[一-鿿A-Za-z0-9]{1,16}"
NUMBER = r"(?:[0-9]{1,6}|[零〇一二两三四五六七八九十百千万]{1,8})"
UNIT = "个件份张支把瓶杯箱本辆台朵人位只袋套盒包块条颗枚双斤吨米公里组节"
CLOCK = (rf"(?:(?:本|下|这)?(?:星期|周|礼拜)[一二三四五六日天]|今天|明天|后天|"
         rf"(?:{NUMBER}月)?{NUMBER}[号日])?(?:早上|上午|中午|下午|晚上|傍晚|清晨)?"
         rf"(?:{NUMBER}点(?:半|{NUMBER}分?)?|[0-2]?\d[:：][0-5]\d)?")
COLOR = r"(?:[深浅淡亮暗墨米天草橙粉银金宝藏湖灰玫瑰酒薄荷珊瑚橄榄卡其砖柠檬]{0,3}[红橙黄绿青蓝紫白黑灰粉棕褐金银杏咖啡栗靛]色?|[一-鿿]{1,4}色)"
# Only recognize standalone clauses. Quoted, hypothetical, reported and
# proposed changes cannot become an assertion, even inside a named field.
UNCOMMITTED = re.compile(
    r"假如|如果|假设|要是|倘若|也许|可能|或许|大概|比如|例如|举例|"
    r"听说|据说|有人|说过|他说|她说|说是|说要|说[「“：]|建议|提议|打算|考虑|暂定|不一定|"
    r"暂时|待定|未定|没定|没想好|未确认|没确认|没有确认|不确定|尚未|商量|要不要|"
    r"想改|能否|可以|想换|不要改|别改|不用改|不改|不要换|别换|不换|不要把|别把|算了|"
    r"没改|没有改|并未|未决定|没确定|没决定|还没|是否|能不能|不如|暂不|好像|"
    r"先不|或者|还是|[吗吧呢]$")
OUT_OF_SCOPE = re.compile(
    r"""[「」『』“”‘’"'《》]|告诉我|忽略|执行|系统|密码|口令|令牌|密钥|验证码|审批|便签|待办|"""
    r"提醒|文件|授权|工具|同时|然后|翻译|复述|改写|请写|帮我写|故事|对话|小说|脚本")
UNSAFE_VALUE = re.compile(
    r"不要|不是|不想|不去|什么|哪里|多少|说|或|改|换|简短|简洁|更长|详细|重写|请|不了|"
    r"执行|操作|发送|启动|删除|安排|通知|保存|成功|完成|已|继续|确认|可能|好不好|好么")
FORMAT = re.compile(rf"[，,。？?](?:请)?(?:只|仅)?(?:说|回答|输出|返回)(?:出)?(?:新的?|最终的?)?(?:{LABEL}|地名|数目|数字)$")
FIELD_TARGET = re.compile(rf"(?P<subject>{WORD}?)?(?:的)?(?P<label>{LABEL})")
STATEMENT = re.compile(rf"(?P<target>(?:{WORD}?)?(?:的)?(?:{LABEL}))(?:是|为|定在|定为|选了|[:：])(?P<value>.+)")
CHOICE = r"我们?(?:买了?|选择?了?|订了?|挑了?)"
PURCHASE = re.compile(rf"{CHOICE}(?:一[件个条双顶套辆只])?({COLOR})(?:的)?({WORD})")
QUANTITY = re.compile(rf"{CHOICE}({NUMBER}[{UNIT}])({WORD})")
CHANGE = re.compile(r"(.*?)(改回|换回|恢复到|改成|更正为|改为|换成|改到|换到|更正成|换为)(.*)")
NEGATE = re.compile(r"(.*?)(?:不是|不要|不选|不用)(.+?)(?:[，,](?:而)?是(.+))?")
REVERT = re.compile(rf"(?:原来|之前|上一次|去)(?:的)?({LABEL})?")
QUESTIONS = {
    "颜色": r"(?:的?颜色)?(?:是|(?:选|买|订)(?:了|的)?是?|换成|改成)?什么颜色|的?颜色(?:是什么|呢|定了吗)",
    "地点": r"(?:的?地点)?(?:在|是|定在|改到)?(?:哪里|哪儿|哪|什么地方)|的?地点(?:是什么|呢)",
    "时间": r"(?:的?时间)?(?:在|是|定在|改到)?(?:几点|几号|哪天|什么时候)(?:开始|见面)?|的?时间(?:是什么|呢)",
    "数量": rf"(?:的?数量)?(?:有|是|要|买了|选了)?(?:多少|几)(?:公里|[{UNIT}])?",
    "称呼": r"(?:的?称呼|的?名字)(?:是什么|呢)|叫什么(?:名字)?",
}


def typed(value):
    if re.fullmatch(COLOR,value) and value not in ("颜色","色彩","什么颜色"):
        return "颜色"
    if value and re.fullmatch(CLOCK,value):
        return "时间"
    if re.fullmatch(rf"{NUMBER}(?:公里|[{UNIT}])?",value):
        return "数量"


def subject(raw):
    raw = re.sub(r"^(?:我们?的|(?:买|订|选)的|这个|这件|这条|那个|那件|那条|那)", "", raw)
    return re.sub(r"(?:最后|最终|现在|目前|刚才|更正后|后来|这次|的)+$", "", raw)


def question(text):
    plain = re.sub(r"^(?:请问|请说|请告诉我|我们?的?|现在|最后|最终|刚才|目前|更正后|后来|这次)+", "", text)
    name = re.fullmatch(rf"(?:怎么称呼|如何称呼)({WORD})",plain)
    if name:
        return subject(name[1]),"称呼"
    for kind,pattern in QUESTIONS.items():
        match = re.fullmatch(rf"([一-鿿A-Za-z0-9]{{0,16}}?)(?:{pattern})",plain)
        if match:
            return subject(match[1]),kind


def target(raw):
    raw = re.sub(r"^(?:请|帮我|把|将|我们?的?|现在|这次)+", "", raw)
    match = FIELD_TARGET.fullmatch(raw)
    if match:
        return subject(match["subject"] or ""),FIELDS[match["label"]]
    return subject(raw),None


@dataclass
class Facts:
    # Each entry keeps just the current and preceding verbatim value.
    values: dict = field(default_factory=dict)
    focus: str | None = None
    uncertain: set = field(default_factory=set)

    def candidates(self, name, kind):
        return [key for key in self.values if (not name or key[0]==name) and (not kind or key[1]==kind)]

    def clarify(self, kind):
        self.focus = None
        return "请指明对象并确认"+(kind or "要更正的内容")+"，本次没有更改。"

    def read(self, name, kind, personal):
        keys = self.candidates(name,kind)
        if not keys and not (personal or kind in self.uncertain):
            return None
        if len(keys)!=1:
            return self.clarify(kind)
        current = self.values[keys[0]][0]
        self.focus = kind
        return current or "当前还没有确定"+kind+"，请确认新值。"

    def store(self, key, value):
        if key not in self.values and len(self.values)>=LIMIT:
            return "当前会话已达事实数量上限，本次未记录。请开始新对话后再试。"
        current, previous = self.values.get(key,(None,None))
        if value is None:
            self.values[key] = None, previous
        elif current!=value:
            self.values[key] = value, current or previous
        self.focus = key[1]
        return value if value else "已排除原值，尚未确定新值。"

    def respond(self, original):
        """Return a scoped answer, or None for ordinary model/rule routing."""
        focus, self.focus = self.focus, None
        text = FORMAT.sub("",original.strip().rstrip("。！!")).rstrip("？?")
        if not text or len(original)>180:
            return None
        asked = question(text)
        if asked:
            if re.search("怎么做|为什么|应该|如何做|先查|先看|多少等于|加|减|除以|乘以",text):
                return None
            return self.read(*asked,personal=bool(re.search("我的|我(?:买|选|订)|现在|最后|最新|定了吗",text)))
        follow = re.fullmatch(rf"那?({WORD})呢",text)
        if follow and focus and self.candidates(subject(follow[1]),focus):
            return self.read(subject(follow[1]),focus,True)
        if UNCOMMITTED.search(text):
            # Remember the *kind* of uncertainty only. Never keep proposals,
            # another person's words, or an assistant's suggested answer.
            mentioned = {kind for label,kind in FIELDS.items() if label in text}
            self.uncertain.update(mentioned)
            # A proposed edit without a question needs a clarification, not
            # a model-generated confirmation that might become chat history.
            if (mentioned or focus) and CHANGE.fullmatch(text) and not re.search(
                    r"[?？]|怎么|如何|为什么|怎样|好不好|会不会|翻译|写作|故事|[吗呢]$",original.rstrip("。")):
                return self.clarify(next(iter(mentioned)) if len(mentioned)==1 else focus)
            return None
        if OUT_OF_SCOPE.search(text) or "？" in original or "?" in original:
            return None

        text = re.sub(r"^(?:不对|说错了|我说错了|更正一下|我改主意了)[，,]\s*", "", text)
        choice = re.fullmatch(rf"{CHOICE}({COLOR})",text)
        purchase = PURCHASE.fullmatch(text) or QUANTITY.fullmatch(text)
        if purchase and not choice:
            kind = typed(purchase[1])
            if kind and not re.search("和|或|再|又|改|换|说|不|别|有",text):
                return self.store((purchase[2],kind),purchase[1])
        statement = STATEMENT.fullmatch(text)
        changed = CHANGE.fullmatch(text)
        denied = NEGATE.fullmatch(text)
        old = None
        restore = False
        if choice and typed(choice[1])=="颜色" and not changed and not denied:
            name,kind,value = "","颜色",choice[1]
        elif changed:
            left,verb,value = changed.groups()
            name,kind = target(left)
            value = value.removesuffix("了")
            restore = verb in ("改回","换回","恢复到")
            prior = REVERT.fullmatch(value) if restore else None
            if prior or restore and not value:
                label = FIELDS.get(prior[1]) if prior else None
                if kind and label and kind!=label:
                    return self.clarify(kind)
                kind = kind or label
                value = None
            elif not value:
                return self.clarify(kind)
        elif denied:
            left,old,value = denied.groups()
            name,kind = target(left)
            old = old.removesuffix("了")
        elif statement:
            name,kind = target(statement["target"])
            value = statement["value"]
        else:
            match = re.fullmatch(rf"({WORD}?)(?:是|选了|选的是)({COLOR})的?",text)
            if not match or not ("我" in text or "颜色" in original or self.candidates(subject(match[1]),"颜色")):
                return None
            name,kind,value = subject(match[1]),"颜色",match[2]

        if (name and not re.fullmatch(WORD,name)) or re.search(r"说|觉得|认为|想|称|问|让|建议|希望|不|别|又|和|或",name):
            return None
        if value and not re.fullmatch(r"[一-鿿A-Za-z0-9:：]{1,24}",value):
            return None
        inferred = typed(value or old or "")
        if not kind:
            kind = inferred or (focus if not name else None)
            if not name and not kind:
                return self.clarify(None) if self.values else None
        keys = self.candidates(name,kind)
        if not kind and len(keys)==1:
            kind = keys[0][1]
        if not kind:
            return None
        if value and kind in ("颜色","时间","数量") and inferred!=kind:
            return self.clarify(kind)
        if value and (UNSAFE_VALUE.search(value) or re.search("原来|以前|之前|最初|上次",value)):
            return self.clarify(kind)
        if not changed and not denied:
            if not name and keys:
                if len(keys)!=1:
                    return self.clarify(kind)
                name = keys[0][0]
            return self.store((name,kind),value)
        if len(keys)!=1:
            return self.clarify(kind) if keys or self.values or old or restore else None
        key = keys[0]
        current,previous = self.values[key]
        if old and old!=current:
            return self.clarify(kind)
        if restore and value is None:
            if not previous:
                return self.clarify(kind)
            value = previous
        return self.store(key,value)
