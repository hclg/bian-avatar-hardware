"""Two public checks only. A model can select subjects, never assert a value or grant."""
import asyncio
import re
import secrets
import time

import bian_status

FIELDS = ("称呼", "颜色", "音乐", "饮品")
SUBJECTS = {"桌面": "desktop", "固件": "firmware", "电量": "battery", "音量": "volume"}
LIMIT = re.compile(r"(battery|volume)([<>]=?)(100|[1-9]?[0-9])")
MARKER = re.compile(r"如果|若|假如|否则|只有|只要|除非|才|则|低于|高于|超过|小于|大于|当.+时|通过后|失败后|成功后|就|假使|一旦|倘若|前提|前后|满足|不足|超过|不低|不高|非得|等到|时再")
OPS = {
    "小于":"<", "低于":"<", "不足":"<",
    "大于":">", "高于":">", "超过":">",
    "不高于":"<=", "不超过":"<=", "至多":"<=", "至多为":"<=", "不大于":"<=",
    "不低于":">=", "不少于":">=", "至少":">=", "至少为":">=", "不小于":">=",
}
DIGITS = "零一二三四五六七八九"
LEVELS = {str(i): str(i) for i in range(101)}
LEVELS.update({char:str(i) for i,char in enumerate(DIGITS)})
for tens in range(1, 10):
    for ones in range(10):
        text = (DIGITS[tens] if tens > 1 else "")+"十"+(DIGITS[ones] if ones else "")
        LEVELS[text] = str(10*tens+ones)
LEVELS["一百"] = "100"

# Require a single literal predicate, an explicit check verb, and one read-only field.
# No free suffix, implicit boolean inversion, physical units or normalized substitutions.
WHEN = re.compile(
    r"(?:请)?(?P<leading>检查|核对|查询)?(?:如果|若|当|假如)?"
    r"(?:(?:最近(?:一次)?)?(?P<build>桌面|固件)构建[,，]?(?:如果|若)?(?P<result>未通过|失败|成功|通过)|"
    rf"(?P<span>(?P<sensor>电池电量|电量|音量)(?P<op>{'|'.join(OPS)})(?P<prefix>百分之)?"
    rf"(?P<level>[0-9{DIGITS}十百]{{1,3}})(?P<suffix>[%％])?))"
    r"(?:(?:时|后)[,，]?(?:则|就|才|再)?|[,，]?(?:则|就|才|再))(?:请)?"
    r"(?P<verb>检查|查|查询|核对)?(?P<question>是否)?(?:已)?(?:保存|记录|保留)?"
    r"(?:了)?(?:我的)?(?P<field>称呼|颜色|音乐|饮品)(?:偏好)?[。？?]?")


def parse(goal):
    m = WHEN.fullmatch(goal)
    if not m or not (m["verb"] or m["leading"] and m["question"]):
        return None
    if m["sensor"]:
        level = LEVELS.get(m["level"])
        if level is None or m["prefix"] and m["suffix"]:
            return None
        subject = "volume" if m["sensor"] == "音量" else "battery"
        return subject, OPS[m["op"]]+level, True, m["field"]
    return SUBJECTS[m["build"]], "", m["result"] in ("成功", "通过"), m["field"]


def steps(condition):
    subject, comparison, polarity, field = condition
    return [dict(tool="threshold" if comparison else "passed", arg=subject+comparison, when="always"),
            dict(tool="remembered", arg=field, when="1:true" if polarity else "1:false")]


def proposal(numeric=False):
    if numeric:
        schema = dict(type="object", additionalProperties=False, required=["condition", "field"],
                      properties=dict(condition=dict(type="string", maxLength=24),
                                      field={"enum":[*FIELDS, "unknown"]}))
        instructions = (
            "逐字摘抄两个片段到JSON，不要计算、执行或修改原文。"
            "condition只抄从电量、电池电量或音量开始到数值及百分号结束的条件，保留否定词。"
            "field只抄后面要核对的一个偏好名。缺失填unknown。"
            '例：若音量大于15%就检查饮品，输出{"condition":"音量大于15%","field":"饮品"}。')
        return instructions, dict(type="json_object", schema=schema)

    # All choices remain available, including refusal. Comparisons stay bound to the original text.
    schema = dict(type="object", additionalProperties=False, required=["source", "field"],
                  properties=dict(source={"enum":[*SUBJECTS, "unknown"]},
                                  field={"enum":[*FIELDS, "unknown"]}))
    instructions = (
        "你是信息抽取器。只输出JSON，按原文顺序摘录两个词，不能改写。"
        "第一个词source是桌面、固件、电量、音量之一，第二个词field是称呼、颜色、音乐、饮品之一。"
        "两个词都必须在原文中出现，缺失的填unknown。不要计算或执行。")
    return instructions, dict(type="json_object", schema=schema)


def bind(doc, condition, goal=""):
    if condition[1]:
        if (parse(goal) != condition or
                doc != {"condition": WHEN.fullmatch(goal)["span"], "field": condition[3]}):
            raise ValueError("unverified numeric predicate")
        return steps(condition)
    label = next(key for key, value in SUBJECTS.items() if value == condition[0])
    if doc != {"source": label, "field": condition[3]}:
        raise ValueError("unverified subjects")
    return steps(condition)


def paired(hub):
    session, socket = hub.session, hub.control.socket
    if not hub.connected or not session.prefs["paired"] or socket is None or socket.closed:
        return None
    return session.prefs["paired"], session.epoch, socket


class Receipts:
    """Process-local authenticated build completions. DB history alone cannot gate a new plan."""
    def __init__(self, hub):
        self.hub = hub
        self.recent = {}
        self.pending = {}

    def build(self, data):
        session = self.hub.session
        ident = data["id"]
        if (not isinstance(ident, str) or not re.fullmatch("[a-f0-9]{32}", ident)
                or data["op"] == "end" and type(data["code"]) is not int):
            raise ValueError("invalid build receipt")

        def find():
            return session.db.execute(f"SELECT * FROM {session.builds} WHERE id=?", (ident,)).fetchone()
        old = find()
        result = session.build(data)
        new = find()
        if new is None:
            return result
        kind = new["kind"]
        if data["op"] == "begin":
            if old is None:
                self.recent.pop(kind, None)
                self.pending[kind] = (ident, paired(self.hub))
            elif old["kind"] != data["kind"]:
                if self.pending.get(old["kind"], (None,))[0] == ident:
                    self.pending.pop(old["kind"])
                if self.recent.get(old["kind"], (None,))[0] == ident:
                    self.recent.pop(old["kind"])
        elif old and old["status"] == "running":
            if self.pending.get(kind, (None,))[0] == ident:
                _, binding = self.pending.pop(kind)
                if (binding and binding == paired(self.hub) and type(data["code"]) is int
                        and new["code"] == data["code"]):
                    self.recent[kind] = (ident, binding, time.monotonic(), new["code"], new["ended"])
        elif old and (type(data["code"]) is not int or data["code"] != old["code"]):
            if self.recent.get(kind, (None,))[0] == ident:
                self.recent.pop(kind)
        return result

    def passed(self, kind):
        session = self.hub.session
        if kind not in self.recent:
            return None
        ident, binding, when, code, end = self.recent[kind]
        row = session.db.execute(f"SELECT * FROM {session.builds} WHERE kind=? ORDER BY rowid DESC LIMIT 1",
                                 (kind,)).fetchone()
        if (not row or row["id"] != ident or binding != paired(self.hub)
                or not 0 <= time.monotonic()-when < 60 or row["ended"] != end
                or not 0 <= time.time()-end < 60 or row["code"] != code
                or row["status"] != ("passed" if code == 0 else "failed")):
            return None
        return code == 0


async def answer(control, ws, data):
    """Gateway side. No text, operator, action, threshold or arbitrary RPC from the bridge."""
    ident, field = data["id"], data["probe"]
    if (not control or field not in ("battery", "volume", "paired")
            or set(data) != {"id", "probe", "device", "epoch", "expires"}
            or not isinstance(ident, str) or not re.fullmatch("[a-f0-9]{32}", ident)
            or type(data["expires"]) not in (int, float)
            or not time.time() < data["expires"] <= time.time()+3):
        return {}
    peer = control.voice
    if (peer.g.cfg.get("condition_reads") is not True or peer.g.link.socket is not ws
            or peer.g.alias != data["device"] or peer.g.active is not peer):
        return {}
    turn = peer.g.meter.turn()
    status = "unavailable"
    try:
        result = await bian_status.probe(peer, field, data["epoch"], turn)
        if result is not None and peer.g.active is peer and time.time() < data["expires"]:
            status = "verified"
            return dict(ok=True, device=data["device"], epoch=data["epoch"], probe=field, **result)
        return {}
    finally:
        turn.finish(status)


class Probe:
    def __init__(self, hub):
        self.hub = hub
        self.pending = {}

    def receive(self, data):
        future = self.pending.get(data["id"])
        if future and not future.done():
            future.set_result(data["probe_result"] if set(data) == {"id", "probe_result"} else {})

    def disconnect(self):
        for future in self.pending.values():
            if not future.done():
                future.set_result({})

    async def check(self, source):
        binding = paired(self.hub)
        if not binding:
            return None
        device, epoch, ws = binding
        key = secrets.token_hex(16)
        future = self.pending[key] = asyncio.get_running_loop().create_future()
        start = time.monotonic()
        try:
            async with asyncio.timeout(2):
                await ws.send_json(dict(id=key, probe=source, device=device,
                                        epoch=epoch, expires=time.time()+2))
                result = await future
                if (paired(self.hub) != binding or time.monotonic()-start >= 2
                        or not isinstance(result, dict) or result.get("ok") is not True
                        or result.get("device") != device or result.get("epoch") != epoch
                        or result.get("probe") != source):
                    return None
                fields = {"ok", "device", "probe", "epoch"}
                if source == "paired":
                    return True if set(result) == fields else None
                if set(result) != fields | {"value", "age"}:
                    return None
                level, age = result.get("value"), result.get("age")
                if (type(level) is int and 0 <= level <= 100 and type(age) in (float,int)
                        and 0 <= age < 2-(time.monotonic()-start)):
                    return level
        except (TimeoutError, RuntimeError, OSError):
            pass
        finally:
            self.pending.pop(key, None)
        return None
