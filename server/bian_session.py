"""Bian desktop session. Only the Windows Hub writes the local task journal."""
import json
import re
import sqlite3
import threading
import time
import uuid
import bian_apps
from addressee_detector import direct_stop

MODES = {"talk": "陪伴", "focus": "专注", "meeting": "会议静默"}
BUILDS = {"desktop": "桌面应用", "firmware": "机器人固件"}
STOP = {"停下", "急停", "停止移动", "停车", "别动", "立刻停车"}
MOVES = {"前进": "forward", "后退": "backward", "左转": "turn_left", "右转": "turn_right"}
MEDIA = {"音量大一点": "vol_up", "音量小一点": "vol_down", "切换静音": "vol_mute",
         "播放或暂停": "play_pause", "下一首": "next_track", "上一首": "prev_track"}
APPS = {"记事本": "notepad", "计算器": "calc", "浏览器": "edge", "微信": "微信",
        "任务管理器": "taskmgr", "资源管理器": "explorer", "VSCode": "code"}


def clean(text):
    return re.sub(r"^(?:嘿[，, ]*)?彼岸[，, ]*|[。！!]+$", "", text.strip()).strip()


def action(text, pc, rover):
    """No arbitrary model-generated actions. Only direct, unambiguous requests."""
    cmd = clean(text)
    if cmd in MOVES:
        return {"ok": False, "reply": "当前底盘未启用自动运动。"}
    if direct_stop(text):
        move = "brake"
        try:
            status, raw, _ = rover("POST", "move", json.dumps({
                "action": move, "speed": 35, "duration_ms": 320
            }).encode())
            accepted = status == 200 and json.loads(raw).get("ok") is True
            if accepted and move == "brake":
                code, data, _ = rover("GET", "status")
                ch = json.loads(data).get("chassis", {})
                if code == 200 and ch.get("moving") is False and ch.get("cur_left_pct") == ch.get("cur_right_pct") == 0:
                    return {"ok": True, "reply": "左右轮输出均为零，请现场确认静止。"}
                return {"ok": False, "reply": "已收到刹车回执，尚未确认停车，请现场检查。"}
            if accepted:
                return {"ok": True, "reply": f"底盘收到了{cmd}指令。"}
        except (ValueError, OSError, AttributeError):
            pass
        return {"ok": False, "reply": "没有收到有效的底盘回执，请现场确认。"}
    app = bian_apps.requested_app(text)
    if app:
        code, result = pc({"action": "open_app", "app": app})
        return {"ok": code == 200 and result.get("ok") is True, "reply": bian_apps.report(app, result)}
    payload = None
    if cmd in MEDIA:
        payload = {"action": "hotkey", "keys": MEDIA[cmd]}
    if cmd.startswith("打开") and cmd[2:] in APPS:
        payload = {"action": "open_app", "app": APPS[cmd[2:]]}
    if payload:
        try:
            code, result = pc(payload)
            if code == 200 and result.get("ok") is True:
                return {"ok": True, "reply": f"已向 Windows 提交「{cmd}」请求。"}
        except (OSError, ValueError):
            pass
        return {"ok": False, "reply": "Windows 没有确认这项操作，请检查应用是否可用。"}
    return None


class Session:
    def __init__(self, path, *, autowatch=True, profile=None):
        self.changed = threading.Condition()
        self.turn_lock = threading.Lock()
        self.messages = []
        self.local_numbers = []  # Never part of bridge context, state or SQLite.
        self.rev = time.time_ns() // 1000000
        self.epoch = uuid.uuid4().hex
        self.pending = None
        self.last_voice = 0
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        # Keep the old unscoped tables for the unprofiled path only.
        suffix = "_" + profile.encode("ascii").hex() if profile else ""
        self.settings = "settings" + suffix
        self.builds = "builds" + suffix
        self.db.execute(f"CREATE TABLE IF NOT EXISTS {self.settings} (name TEXT PRIMARY KEY, value TEXT)")
        self.db.execute(f"""CREATE TABLE IF NOT EXISTS {self.builds} (
            id TEXT PRIMARY KEY, kind TEXT, status TEXT, started INTEGER, ended INTEGER,
            notify TEXT, delivery TEXT, code INTEGER)""")
        self.db.row_factory = sqlite3.Row
        self.prefs = {"mode": "talk", "alias": "", "voice": False, "paired": "", "autowatch": autowatch}
        for row in self.db.execute(f"SELECT * FROM {self.settings}"):
            self.prefs[row["name"]] = json.loads(row["value"])
        self.db.commit()

    def bind_computer(self, policy):
        # Separate from settings so the persistent binding never enters prefs
        # returned to the desktop or any conversation's context.
        with self.db:
            self.db.execute("CREATE TABLE IF NOT EXISTS auto_computer "
                            "(profile TEXT PRIMARY KEY, policy TEXT, binding TEXT)")
            row = self.db.execute("SELECT policy,binding FROM auto_computer WHERE profile=?",
                                  (self.settings,)).fetchone()
            self.binding = None
            if not policy:
                self.db.execute("DELETE FROM auto_computer WHERE profile=?", (self.settings,))
            elif row and row["policy"] == policy:
                self.binding = row["binding"]
            else:
                self.binding = uuid.uuid4().hex
                self.db.execute("INSERT OR REPLACE INTO auto_computer VALUES (?,?,?)",
                                (self.settings,policy,self.binding))

    def _signal(self):
        self.db.commit()
        self.rev += 1
        self.changed.notify_all()

    def _set(self, name, value):
        self.prefs[name] = value
        self.db.execute(f"INSERT OR REPLACE INTO {self.settings} VALUES (?,?)", (name, json.dumps(value)))

    def _add(self, source, user, reply):
        self.messages.append({"id": uuid.uuid4().hex, "source": source,
                              "user": user[:2000], "reply": reply[:3000], "at": int(time.time())})
        self.messages = self.messages[-24:]
        self._signal()

    def _latest(self, active=False):
        where = "WHERE status='running'" if active else ""
        return self.db.execute(f"SELECT * FROM {self.builds} {where} ORDER BY rowid DESC LIMIT 1").fetchone()

    def state(self, since=-1):
        with self.changed:
            if since == self.rev:
                self.changed.wait_for(lambda: self.rev != since, timeout=12)
            rows = self.db.execute(f"SELECT * FROM {self.builds} ORDER BY rowid DESC LIMIT 25")
            return {"ok": True, "rev": self.rev, "epoch": self.epoch, "messages": list(self.messages),
                    "tasks": [dict(r) for r in rows], "prefs": dict(self.prefs),
                    "candidate": self.pending, "voiceActive": time.time() - self.last_voice < 10}

    def _manage(self, text):
        cmd = clean(text)
        modes = {"开始开会": "meeting", "我开会了": "meeting", "进入会议": "meeting",
                 "先别出声": "meeting", "进入专注": "focus", "开始专注": "focus",
                 "散会了": "talk", "结束会议": "talk", "恢复陪伴": "talk", "结束专注": "talk"}
        if cmd in modes:
            self._set("mode", modes[cmd])
            return "已切换到" + MODES[modes[cmd]] + "模式。"
        if cmd in {"编译完告诉我", "帮我盯着这次构建", "编译完记得告诉我", "这次构建跑完了叫我",
                   "失败再告诉我", "取消提醒", "取消构建提醒", "盯着构建"}:
            row = self._latest(True)
            if not row:
                return "目前没有接入正在运行的构建。请通过任务页的构建入口启动。"
            how = "off" if "取消" in cmd else "failure" if "失败" in cmd else "all"
            self._watch(row["id"], how)
            return {"off": "已取消提醒，构建仍在继续。", "failure": "好，这次失败才提醒你。",
                    "all": "我会留意这次构建的结果。"}[how]
        if cmd in {"编译好了吗", "刚才那版怎么样了", "构建结果", "构建进度", "编译怎么样了"}:
            row = self._latest()
            if not row:
                return "还没有接入构建记录。"
            return BUILDS[row["kind"]] + {"running": "还在构建。", "passed": "构建通过，未部署。",
                "failed": f"构建失败，退出码 {row['code']}。", "unknown": "结果未知。"}[row["status"]]
        return None

    def _watch(self, task, how):
        if how not in ("off", "all", "failure"):
            raise ValueError()
        cur = self.db.execute(f"UPDATE {self.builds} SET notify=? WHERE id=? AND status='running'", (how, task))
        if not cur.rowcount:
            raise ValueError("task no longer active")

    def update(self, data):
        with self.changed:
            op = data["op"]
            if op == "clear":
                self.messages.clear()
                self.local_numbers.clear()
                self.epoch = uuid.uuid4().hex
            elif op == "mode" and data["value"] in MODES:
                self._set("mode", data["value"])
            elif op in ("voice", "autowatch", "software_paused") and isinstance(data["value"], bool):
                self._set(op, data["value"])
            elif op == "alias":
                name = str(data["value"]).strip()
                if not re.fullmatch(r"[\w \-]{0,16}", name):
                    raise ValueError()
                self._set("alias", name)
            elif op == "pair" and (not data["value"] or data["value"] == self.pending):
                self._set("paired", data["value"])
                self.pending = None
                self.last_voice = 0
                self.messages.clear()
                self.local_numbers.clear()
                self.epoch = uuid.uuid4().hex
            elif op == "watch":
                self._watch(data["id"], data["value"])
            elif op == "read":
                self.db.execute(f"UPDATE {self.builds} SET delivery='read' WHERE id=? AND delivery='pending'", (data["id"],))
            elif op == "dismiss":
                self.db.execute(f"UPDATE {self.builds} SET status='unknown', ended=? WHERE id=? AND status='running'",
                                (int(time.time()), data["id"]))
            else:
                raise ValueError()
            if op in ("clear","pair","software_paused") and getattr(self,"binding",None):
                self.binding = uuid.uuid4().hex
                self.db.execute("UPDATE auto_computer SET binding=? WHERE profile=?",
                                (self.binding,self.settings))
            self._signal()
            return {"ok": True}

    def build(self, data):
        with self.changed:
            key = data["id"]
            if not re.fullmatch("[a-f0-9]{32}", key):
                raise ValueError()
            now = int(time.time())
            if data["op"] == "begin" and data["kind"] in BUILDS:
                self.db.execute(f"""INSERT OR IGNORE INTO {self.builds} VALUES(?,?,'running',?,NULL,?,'none',NULL)""",
                                (key, data["kind"], now, "all" if self.prefs["autowatch"] else "off"))
                self.db.execute(f"DELETE FROM {self.builds} WHERE ended IS NOT NULL AND ended < ?", (now-30*86400,))
            elif data["op"] == "end":
                code = int(data["code"])
                self.db.execute(f"""UPDATE {self.builds} SET status=?,code=?,ended=?,delivery=CASE
                    WHEN notify='all' OR (notify='failure' AND ?!=0) THEN 'pending' ELSE 'none' END
                    WHERE id=? AND status='running'""", ("failed" if code else "passed", code, now, code, key))
            else:
                raise ValueError()
            self._signal()
            return {"ok": True}

    def claim(self, source):
        with self.changed:
            if self.prefs["mode"] != "talk":
                return {"ok": True}
            row = self.db.execute(f"SELECT * FROM {self.builds} WHERE delivery='pending' AND ended>=? ORDER BY ended LIMIT 1",
                                  (int(time.time())-300,)).fetchone()
            if not row:
                return {"ok": True}
            if source == "pc" and self.prefs["paired"] and time.time() - self.last_voice < 10 and time.time() - row["ended"] < 5:
                return {"ok": True}
            self.db.execute(f"UPDATE {self.builds} SET delivery=? WHERE id=?", (source, row["id"]))
            reply = BUILDS[row["kind"]] + ("构建通过了，还没有部署。" if row["status"] == "passed" else "构建失败了，去任务页看看吧。")
            self._add("task", "", reply)
            return {"ok": True, "notice": reply, "id": row["id"]}

    def voice_offline(self):
        with self.changed:
            self.pending = None
            self.last_voice = 0
            self._signal()

    def bridge(self, data):
        with self.changed:
            device = data["device"]
            if not re.fullmatch(r"(?:[a-f0-9]{12}|[a-f0-9]{32})", device):
                raise ValueError()
            if self.prefs["paired"] != device:
                if self.pending != device:
                    self.pending = device
                    self._signal()
                return {"ok": True, "paired": False}
            if time.time() - self.last_voice >= 10:
                self._signal()
            self.last_voice = time.time()
            base = {"ok": True, "paired": True, "epoch": self.epoch, "mode": self.prefs["mode"]}
            if data["op"] == "hello":
                return base
            if data["op"] == "claim":
                return {**base, **self.claim("rover")}
            if data["op"] == "context":
                reply = self._manage(data["text"])
                if reply:
                    self._add("rover", data["text"], reply)
                return {**base, "reply": reply, "mode": self.prefs["mode"],
                        "history": self.messages[-6:], "alias": self.prefs["alias"]}
            if data["op"] == "record" and data.get("epoch") == self.epoch:
                self._add("rover", data["text"], data["reply"])
            return base

    def chat(self, text, generate, local):
        text = text.strip()
        if not 0 < len(text) <= 2000:
            raise ValueError()
        if clean(text) in STOP:
            return local(text)
        if not self.turn_lock.acquire(False):
            return {"ok": False, "reply": "上一句话还没结束。"}
        try:
            with self.changed:
                epoch = self.epoch
                reply = self._manage(text)
                history, prefs = list(self.messages[-6:]), dict(self.prefs)
            result = {"ok": True, "reply": reply} if reply else local(text)
            if result is None:
                result = {"ok": True, "reply": generate(text, history, prefs)}
            with self.changed:
                if epoch == self.epoch:
                    self._add("pc", text, result["reply"])
            return result
        finally:
            self.turn_lock.release()
