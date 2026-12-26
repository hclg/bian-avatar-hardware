"""Small audited plans. A voice turn may propose a plan, never approve one."""

import asyncio
import json
import os
import re
import secrets
import time
from urllib.parse import urlsplit

import aiohttp
import bian_apps
import bian_condition
import bian_plan
from bian_meter import current
from bian_providers import traces

FIELDS = r"饮品|颜色|称呼|音乐"
WRITE = re.compile(
    rf"(?:记住|更正)我的({FIELDS})(?:是|为)([\u4e00-\u9fffA-Za-z0-9]{{1,16}})(?:然后核对|并核对)"
)
REMOVE = re.compile(rf"忘记我的({FIELDS})")
READ = re.compile(rf"我的({FIELDS})是什么")
CONFIRM = re.compile(r"确认任务([0-9]{6})")
REMIND = re.compile(r"([1-9][0-9]?)分钟后提醒我(喝水|休息|活动一下)")
APPS = {"安排听歌并核对": "qqmusic", "安排游戏并核对": "wegame"}
COMMANDS = {
    "开启本机提醒",
    "关闭本机提醒",
    "查看任务",
    "继续任务",
    "取消任务",
    "开启构建提醒",
    "关闭构建提醒",
    "开启记忆对照",
    "关闭记忆对照",
    "清除对照副本",
    "记忆对照结果",
}


def read_request(cmd):
    # A marker embedded in a name, such as 小若, is part of the value of an
    # explicit memory edit. Mixed instructions inside that value still fail.
    write = WRITE.fullmatch(cmd)
    return bian_condition.read_request(write[2] if write else cmd)


def matches(cmd):
    return bool(
        read_request(cmd)
        or cmd in APPS
        or cmd in COMMANDS
        or CONFIRM.fullmatch(cmd)
        or REMIND.fullmatch(cmd)
        or READ.fullmatch(cmd)
        or cmd.startswith(
            ("规划", "记住我的", "更正我的", "忘记我的", "安排听歌", "安排游戏", "确认任务")
        )
    )


class Mirror:
    """Explicit loopback-only Hindsight comparison. Never use a recall to perform an action."""

    NOT_SENT = object()

    @staticmethod
    def retained(reply, bank):
        return (isinstance(reply, dict) and reply.get("success") is True
                and reply.get("bank_id") == bank and reply.get("async") is False
                and type(reply.get("items_count")) is int and reply["items_count"] == 1
                and reply.get("operation_id") is None and reply.get("operation_ids") in (None, [])
                and reply.keys() <= {"success", "bank_id", "items_count", "async", "operation_id",
                                    "operation_ids", "usage"})

    @staticmethod
    def deleted(reply, bank):
        count = reply.get("deleted_count")
        return (reply.get("success") is True and reply.keys() <= {"success", "message", "deleted_count"}
                and (count is None or type(count) is int and count >= 0)
                and reply.get("message") in (
                    None, f"Bank '{bank}' and all associated data deleted successfully"))

    @staticmethod
    def recalled(reply, doc, text):
        """A result without provenance can never earn a hit or enter local memory."""
        rows = reply.get("results") if isinstance(reply, dict) else None
        if not isinstance(rows, list):
            return None
        seen = set()
        hit = False
        for row in rows:
            if (not isinstance(row, dict) or not isinstance(row.get("id"), str)
                    or not row["id"] or row["id"] in seen or not isinstance(row.get("text"), str)
                    or row.get("document_id") != doc):
                return None
            seen.add(row["id"])
            hit |= row["text"] == text
        return hit

    def __init__(self, config):
        self.url = config.get("hindsight")
        self.headers = {}
        if self.url:
            parsed = urlsplit(self.url)
            if (
                parsed.scheme != "http"
                or parsed.hostname not in ("127.0.0.1", "::1")
                or parsed.path
                or parsed.username is not None
                or parsed.password is not None
                or parsed.query
                or parsed.fragment
                or not parsed.port
            ):
                raise ValueError("use a private loopback Hindsight API origin")
            token = os.environ.get("BIAN_MEMORY_TOKEN")
            if token:
                self.headers["Authorization"] = "Bearer " + token

    async def request(self, bank, suffix, data=None):
        if not self.url or not re.fullmatch("bian-[0-9a-f]{32}", bank):
            return None
        turn = current.get()
        key = turn.attempt("tool", "mirror") if turn else None
        usage = None
        try:
            reply = await self._request(bank, suffix, data, turn.events[key] if turn else None)
            if suffix == "/memories" and self.retained(reply, bank):
                usage = reply.get("usage")
            return reply
        finally:
            # A loopback request does not tell us what an optional service
            # used upstream. Keep its calls visible and its cost unknown.
            if turn:
                turn.mirror(key, usage)

    async def _request(self, bank, suffix, data, attempt):
        endpoint = f"{self.url}/v1/default/banks/{bank}{suffix}"
        # aiohttp can retry a disconnected DELETE, even on a fresh connection.
        # One metered attempt may transmit at most one request.
        sent = False

        async def once(request, handler):
            nonlocal sent
            if sent:
                raise aiohttp.ClientConnectionError("mirror retry blocked")
            sent = True
            return await handler(request)

        try:
            async with aiohttp.ClientSession(
                trust_env=False,
                middlewares=(once,),
                trace_configs=traces(attempt),
                headers=self.headers,
                timeout=aiohttp.ClientTimeout(total=1.5, connect=.25),
            ) as http:
                async with http.request(
                    "DELETE" if data is None else "POST",
                    endpoint,
                    json=data,
                    allow_redirects=False,
                ) as r:
                    if r.status != 200 or r.content_type != "application/json":
                        return None
                    body = bytearray()
                    async for chunk in r.content.iter_chunked(8192):
                        body.extend(chunk)
                        if len(body) > 65536:
                            return None
                    if attempt is not None:
                        attempt["wire"] = "complete"
                    reply = json.loads(body, object_pairs_hook=bian_plan.unique_object)
                    if not isinstance(reply, dict) or reply.get("error") is not None:
                        return None
                    if data is None:
                        return self.deleted(reply, bank)
                    return reply
        except (aiohttp.ClientConnectorError, aiohttp.ConnectionTimeoutError):
            return self.NOT_SENT if suffix == "/memories" else None
        except (aiohttp.ClientError, OSError, TimeoutError, ValueError, RecursionError):
            pass
        return None


class Agent:
    def __init__(self, owner, config, probe):
        self.hub = owner
        self.scope = config["profile"]
        if not re.fullmatch("[a-z0-9_-]{1,40}", self.scope):
            raise ValueError("use an opaque local profile ID")
        self.probe = probe
        self.mirror = Mirror(config)
        self.db = owner.session.db
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS plans(
                id TEXT PRIMARY KEY, who TEXT, source TEXT, epoch TEXT,
                state TEXT, tool TEXT, field TEXT, value TEXT, code TEXT, deadline INTEGER);
            CREATE TABLE IF NOT EXISTS facts(
                who TEXT, field TEXT, value TEXT, PRIMARY KEY(who,field));
            CREATE TABLE IF NOT EXISTS mirror_state(
                who TEXT PRIMARY KEY, namespace TEXT, origin TEXT, enabled INTEGER DEFAULT 0, dirty INTEGER DEFAULT 0,
                queries INTEGER DEFAULT 0, hits INTEGER DEFAULT 0, errors INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS reminders(who TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS audit(
                id TEXT, phase TEXT, at INTEGER);
        """)
        columns = {row[1] for row in self.db.execute("PRAGMA table_info(mirror_state)")}
        if "unsettled" not in columns:
            # Old dirty rows have no proof that the last retain finished.
            self.db.execute("ALTER TABLE mirror_state ADD COLUMN unsettled INTEGER DEFAULT 0")
            self.db.execute("UPDATE mirror_state SET unsettled=dirty")
        if "grant_id" not in columns:
            self.db.execute("ALTER TABLE mirror_state ADD COLUMN grant_id TEXT")
        self.mirroring = False
        self.grant_id = self.grant_epoch = None
        self.db.execute(
            "INSERT OR IGNORE INTO mirror_state(who,namespace) VALUES(?,?)",
            (self.scope, "bian-" + secrets.token_hex(16)),
        )
        self.db.execute(
            "UPDATE plans SET state='verify',code='',value='' WHERE who=? AND state='launch'",
            (self.scope,),
        )
        # Consent does not survive a process restart or target change.
        self.db.execute("UPDATE mirror_state SET enabled=0,grant_id=NULL WHERE who=?", (self.scope,))
        self.planner = bian_plan.Planner(self, config)
        self.expire(all_pending=True)
        self.db.commit()

    def shutdown(self):
        # Never contact a remote bank on exit or restart. Preserve unconfirmed deletion debt.
        self.expire(all_pending=True)

    def revoke_mirror(self):
        grant, self.grant_id, self.grant_epoch = self.grant_id, None, None
        if grant:
            with self.db:
                self.db.execute(
                    "UPDATE mirror_state SET enabled=0,grant_id=NULL WHERE who=? AND grant_id=?",
                    (self.scope, grant),
                )

    def expire(self, all_pending=False, voice_only=False):
        sql = "UPDATE plans SET state='expired',code='',value='' WHERE who=? AND state='pending'"
        if all_pending:
            self.revoke_mirror()
            self.planner.disconnect(voice_only)
        if voice_only:
            sql += " AND source!='pc'"
        if not all_pending:
            sql += " AND deadline<=unixepoch()"
        with self.db:
            self.db.execute(sql, (self.scope,))

    def recent(self):
        return self.db.execute(
            "SELECT * FROM plans WHERE who=? ORDER BY rowid DESC LIMIT 1", (self.scope,)
        ).fetchone()

    def record(self, ident, phase):
        self.db.execute("INSERT INTO audit VALUES(?,?,unixepoch())", (ident, phase))

    def finish(self, ident, state):
        with self.db:
            self.db.execute(
                "UPDATE plans SET state=?,code='',value='' WHERE id=? AND who=?",
                (state, ident, self.scope),
            )
            self.record(ident, state)

    def enabled(self):
        return (
            self.db.execute(
                "SELECT 1 FROM reminders WHERE who=?", (self.scope,)
            ).fetchone()
            is not None
        )

    def due(self):
        if not self.enabled() or self.hub.session.prefs["mode"] != "talk":
            return None
        return self.db.execute(
            "SELECT * FROM plans WHERE who=? AND state='scheduled' AND deadline BETWEEN unixepoch()-300 AND unixepoch() ORDER BY deadline LIMIT 1",
            (self.scope,),
        ).fetchone()

    def claim(self):
        row = self.due()
        if row:
            self.finish(row["id"], "claimed")
            return dict(ok=True, notice="该" + row["field"] + "了。", id=row["id"])
        return None

    def setting(self):
        return self.db.execute(
            "SELECT * FROM mirror_state WHERE who=?", (self.scope,)
        ).fetchone()

    def bank(self):
        return self.setting()["namespace"]

    def fact(self, field):
        item = self.db.execute(
            "SELECT value FROM facts WHERE who=? AND field=?", (self.scope, field)
        ).fetchone()
        return item[0] if item else None

    def during_mirror(self, cmd):
        # No general busy bypass. Only an already-authenticated desktop can
        # approve a pending forget. handle() still checks the one-time code.
        if cmd in ("关闭记忆对照", "清除对照副本", "记忆对照结果"):
            return True
        if not self.mirroring:
            return False
        if READ.fullmatch(cmd) or REMOVE.fullmatch(cmd) or cmd == "查看任务":
            return True
        row = self.recent() if CONFIRM.fullmatch(cmd) else None
        return bool(row and row["state"] == "pending" and row["tool"] == "memory" and not row["value"])

    def authorized(self, grant):
        state = self.setting()
        return (grant and grant == self.grant_id == state["grant_id"] and state["enabled"]
                and self.grant_epoch == self.hub.session.epoch)

    async def purge(self):
        state = self.setting()
        if not state["dirty"]:
            return True
        if self.mirror.url != state["origin"]:
            return False
        bank = state["namespace"]
        ok = await self.mirror.request(bank, "") is True
        # A DELETE may complete before a timed-out POST. Never clear that
        # uncertainty on the strength of an unrelated HTTP response.
        with self.db:
            if ok:
                changed = self.db.execute(
                    "UPDATE mirror_state SET dirty=0,namespace=?,origin=NULL "
                    "WHERE who=? AND namespace=? AND unsettled=0",
                    ("bian-" + secrets.token_hex(16), self.scope, bank),
                )
                return True if changed.rowcount == 1 else None
            self.db.execute(
                "UPDATE mirror_state SET errors=errors+1 WHERE who=? AND namespace=?",
                (self.scope, bank),
            )
        return False

    async def control_mirror(self, cmd):
        enable = cmd == "开启记忆对照"
        if not enable:
            self.revoke_mirror()
        state = self.setting()
        if self.mirroring:
            return "对照操作仍在途，删除未确认，请稍后核对。", "denied"
        if state["dirty"] and self.mirror.url != state["origin"]:
            return "对照副本未清除，请核对原服务配置后清除。", "denied"
        if not self.mirror.url:
            return "未配置本机对照服务。", "denied"
        if enable:
            if state["dirty"] and not self.authorized(self.grant_id):
                return "旧副本未确认清除，不能开启对照。", "denied"
            self.grant_id, self.grant_epoch = secrets.token_hex(16), self.hub.session.epoch
            with self.db:
                self.db.execute(
                    "UPDATE mirror_state SET enabled=1,grant_id=? WHERE who=?",
                    (self.grant_id, self.scope),
                )
            return "已开启，后续写入将交给本机对照服务。", "verified"
        self.mirroring = True
        try:
            cleared = await self.purge()
            if cleared:
                return "对照已关闭，专用副本已清除。", "verified"
            if cleared is None:
                return "已关闭，接口已回执，迟到写入未排除，最终删除未确认。", "failed"
            if state["unsettled"]:
                return "已关闭，迟到写入未排除，最终删除未确认，请核对原服务。", "failed"
            return "已关闭，远端删除未确认，请重试清除。", "failed"
        finally:
            self.mirroring = False

    async def sync(self, field, value):
        grant = self.grant_id
        if self.mirroring or not self.authorized(grant):
            self.revoke_mirror()
            return "对照副本仍待清理，清理未确认。" if self.setting()["dirty"] else ""
        self.mirroring = True
        try:
            return await self._compare(grant, field, value)
        except asyncio.CancelledError:
            self.revoke_mirror()
            raise
        finally:
            self.mirroring = False

    async def _compare(self, grant, field, value):
        if not await self.purge():
            self.revoke_mirror()
            return "对照副本清理未确认，已关闭对照，请核对原服务。"
        if value is None:
            return ""
        if not self.authorized(grant) or self.fact(field) != value:
            return "对照已中断，本机记忆仍可用。"
        bank, doc = self.bank(), secrets.token_hex(16)
        text = field + "是" + value
        with self.db:
            # Commit before the first byte can leave the Hub. A crash is
            # indistinguishable from a lost receipt after remote acceptance.
            changed = self.db.execute(
                "UPDATE mirror_state SET dirty=1,unsettled=1,origin=? "
                "WHERE who=? AND namespace=? AND grant_id=? AND dirty=0",
                (self.mirror.url, self.scope, bank, grant),
            )
            if not changed.rowcount:
                return "对照已中断，本机记忆仍可用。"
        ret = await self.mirror.request(
            bank, "/memories", {"items": [{"content": text, "document_id": doc}], "async": False},
        )
        retained = self.mirror.retained(ret, bank)
        if retained or ret is Mirror.NOT_SENT:
            with self.db:
                self.db.execute(
                    "UPDATE mirror_state SET unsettled=0 WHERE who=? AND namespace=?",
                    (self.scope, bank),
                )

        def active():
            return self.authorized(grant) and self.bank() == bank and self.fact(field) == value

        if not active():
            return "对照已中断，本机记忆仍可用。"
        hit = None
        if retained:
            recall = await self.mirror.request(
                bank, "/memories/recall", {"query": field, "max_tokens": 128}
            )
            if not active():
                return "对照已中断，本机记忆仍可用。"
            hit = self.mirror.recalled(recall, doc, text)
        with self.db:
            self.db.execute(
                "UPDATE mirror_state SET queries=queries+1,hits=hits+?,errors=errors+? "
                "WHERE who=? AND namespace=? AND grant_id=?",
                (int(hit is True), int(hit is None), self.scope, bank, grant),
            )
        if not retained:
            self.revoke_mirror()
            return "对照写入未确认，已关闭对照，本机记忆仍可用。"
        return "对照召回未确认，本机记忆仍可用。" if hit is None else ""

    async def verify(self, row):
        # Only read-only checks may be retried. Never start an app again on timeout or restart.
        for attempt in range(2):
            if self.recent()["state"] == "cancelled":
                return "已取消核对，已提交的启动无法撤回。", "cancelled"
            try:
                running = await asyncio.wait_for(
                    asyncio.to_thread(self.probe, row["field"]), 1
                )
            except (TimeoutError, OSError, RuntimeError):
                running = False
            current = self.recent()
            if current["id"] != row["id"] or current["state"] == "cancelled":
                return "已取消核对，已提交的启动无法撤回。", "cancelled"
            if running is True:
                self.finish(row["id"], "verified")
                return "已核对应用正在运行。", "verified"
            if not attempt:
                await asyncio.sleep(0.1)
        self.finish(row["id"], "verify")
        return "启动结果未知，在电脑用继续任务重新核对，不会再次启动。", "accepted"

    async def execute(self, row):
        ident, field, value = row["id"], row["field"], row["value"] or None
        if row["tool"] == "plan":
            return await self.planner.execute(row)
        if row["tool"] == "app":
            if field not in self.hub.allowed or field not in bian_apps.NAMES:
                self.finish(ident, "denied")
                return "应用未授权。", "denied"
            self.finish(ident, "launch")
            try:
                await asyncio.wait_for(asyncio.to_thread(self.hub.launch, field), 3)
            except (TimeoutError, OSError, RuntimeError):
                pass
            return await self.verify(row)
        if row["tool"] == "reminder":
            if not self.enabled():
                self.finish(ident, "denied")
                return "本机提醒已关闭。", "denied"
            with self.db:
                self.db.execute(
                    "UPDATE plans SET state='scheduled',deadline=unixepoch()+?,code='',value='' WHERE id=?",
                    (int(value) * 60, ident),
                )
                self.record(ident, "scheduled")
            return f"已安排 {value} 分钟后提醒{field}。", "accepted"
        if row["tool"] != "memory" or not re.fullmatch(FIELDS, field):
            return "不支持该工具。", "denied"
        with self.db:
            if value is None:
                self.db.execute(
                    "DELETE FROM facts WHERE who=? AND field=?", (self.scope, field)
                )
            else:
                self.db.execute(
                    "INSERT OR REPLACE INTO facts VALUES(?,?,?)",
                    (self.scope, field, value),
                )
            if self.fact(field) != value:
                raise RuntimeError("memory readback mismatch")
            self.record(ident, "readback")
            self.db.execute(
                "UPDATE plans SET state='verified',code='',value='' WHERE id=?",
                (ident,),
            )
            self.record(ident, "verified")
        suffix = await self.sync(field, value)
        if self.fact(field) != value:
            return "本机已处理，当前记录已变更，请重新核对。" + suffix, "cancelled"
        return (
            "本机已保存并核对。" if value else "本机已删除并核对。"
        ) + suffix, "verified"

    async def handle(self, cmd, ident, source="pc"):
        if not matches(cmd) or not re.fullmatch("[a-f0-9]{32}", ident):
            return "未识别的任务。", "denied"
        pc = source == "pc"
        session = self.hub.session
        if not pc and (source != session.prefs["paired"] or not self.hub.connected):
            return "请先配对。", "denied"
        self.expire()
        row = self.recent()
        if cmd == "取消任务":
            if (
                not row
                or row["state"] not in ("pending", "verify", "launch", "scheduled", "planning", "running", "paused")
                or (not pc and row["source"] != source)
            ):
                return "没有可取消的任务。", "denied"
            self.finish(row["id"], "cancelled")
            return (
                "已取消。"
                if row["state"] in ("pending", "scheduled")
                else "已取消核对，已提交的启动无法撤回。"
            ), "cancelled"
        if cmd == "查看任务":
            if not row:
                return "没有任务。", "replied"
            if not pc:
                if row["source"] == source and row["tool"] == "plan":
                    state = {"planning":"规划中", "running":"核对中", "verified":"核对完毕",
                             "paused":"未确认", "pending":"待确认", "cancelled":"已取消"}.get(row["state"], "已结束")
                    return f"任务 {row['id'][:8]} {state}，请在电脑查看详情。", "replied"
                return "请在电脑查看任务。", "replied"
            detail = f"任务 {row['id'][:8]}，{row['state']}。"
            if row["tool"] == "plan":
                detail += self.planner.summary(row)
                if row["state"] == "pending":
                    detail += f"，仅本机输入确认任务{row['code']}。"
                return detail, "replied"
            if row["state"] == "pending":
                info = (
                    bian_apps.NAMES[row["field"]]
                    if row["tool"] == "app"
                    else row["field"] + "=" + (row["value"] or "删除")
                )
                if row["tool"] == "reminder":
                    info = f"{row['value']}分钟后提醒{row['field']}"
                detail += f"{info}，仅本机输入确认任务{row['code']}。"
            return detail, "replied"
        if cmd == "继续任务":
            if pc and row and row["state"] == "paused" and row["tool"] == "plan":
                return await self.planner.execute(row, resume=True)
            if pc and row and row["state"] == "verify":
                return await self.verify(row)
            return "只能在本机重新核对未确认的应用。", "denied"
        approval = CONFIRM.fullmatch(cmd)
        if approval or cmd.startswith("确认任务"):
            if not pc or not approval or not row or row["state"] != "pending":
                return "需要有效的本机待确认任务，请重新发起。", "denied"
            if (
                row["code"] != approval[1]
                or row["epoch"] != session.epoch
                or (
                    row["source"] != "pc"
                    and (
                        not self.hub.connected
                        or row["source"] != session.prefs["paired"]
                    )
                )
            ):
                self.finish(row["id"], "expired")
                return "确认无效，请重新发起。", "denied"
            if row["source"] != "pc":
                # The Hub bridge may still be up while the rover credential is
                # already revoked. Recheck before committing the approved effect.
                sid = self.hub.agent_session
                live = await self.hub.probe.check("live", session=sid)
                current = self.recent()
                if (live is not True or not sid or self.hub.peer != (row["source"], sid)
                        or row["source"] != session.prefs["paired"] or session.epoch != row["epoch"]
                        or row["deadline"] <= time.time() or not current
                        or current["id"] != row["id"] or current["state"] != "pending"
                        or current["code"] != approval[1]):
                    if current and current["id"] == row["id"] and current["state"] == "pending":
                        self.finish(row["id"], "expired")
                        self.revoke_mirror()
                    return "确认无效，请重新发起。", "denied"
            return await self.execute(row)
        if cmd in COMMANDS or READ.fullmatch(cmd):
            if not pc:
                return "隐私操作仅限本机。", "denied"
            if cmd in ("开启本机提醒", "关闭本机提醒"):
                with self.db:
                    if cmd.startswith("开启"):
                        self.db.execute(
                            "INSERT OR IGNORE INTO reminders VALUES(?)", (self.scope,)
                        )
                    else:
                        self.db.execute(
                            "DELETE FROM reminders WHERE who=?", (self.scope,)
                        )
                        self.db.execute(
                            "UPDATE plans SET state='cancelled',code='',value='' WHERE who=? AND tool='reminder' AND state IN ('pending','scheduled')",
                            (self.scope,),
                        )
                return "已更新本机提醒设置。", "verified"
            if cmd in ("开启构建提醒", "关闭构建提醒"):
                session.update(dict(op="autowatch", value=cmd.startswith("开启")))
                return "已更新本机后续构建提醒。", "verified"
            if cmd == "记忆对照结果":
                m = self.setting()
                return (
                    f"对照 {m['queries']} 次，命中 {m['hits']}，异常 {m['errors']}。"
                    + ("对照已开启。" if self.authorized(self.grant_id) else "对照已关闭。")
                    + ("有副本未确认清除。" if m["dirty"] else "")
                    + ("迟到写入未排除，请核对原服务。" if m["unsettled"] else ""),
                    "replied",
                )
            if cmd in ("开启记忆对照", "关闭记忆对照", "清除对照副本"):
                return await self.control_mirror(cmd)
            return self.fact(READ.fullmatch(cmd)[1]) or "未保存。", "verified"
        if row and row["state"] in ("planning", "running", "paused", "launch", "verify", "pending"):
            return "已有待处理任务，请在电脑查看任务或取消任务。", "clarify"
        if self.db.execute("SELECT 1 FROM plans WHERE id=?", (ident,)).fetchone():
            return "重复任务未执行。", "denied"
        if cmd.startswith("规划"):
            return await self.planner.propose(cmd[2:].strip(), ident, source)
        if read_request(cmd):
            return await self.planner.propose(cmd, ident, source, ordinary=True)
        write, remove = WRITE.fullmatch(cmd), REMOVE.fullmatch(cmd)
        reminder = REMIND.fullmatch(cmd)
        if reminder:
            if not self.enabled():
                return "请在电脑开启本机提醒。", "denied"
            tool, field, value = "reminder", reminder[2], reminder[1]
        elif cmd in APPS:
            tool, field, value = "app", APPS[cmd], ""
            if field not in self.hub.allowed:
                return "应用不在本机允许列表。", "denied"
        elif write or remove:
            tool, field, value = (
                "memory",
                (write or remove)[1],
                write[2] if write else "",
            )
        else:
            return "请说明字段和内容，例如记住我的饮品是茶然后核对。", "clarify"
        with self.db:
            self.db.execute(
                "INSERT INTO plans VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    ident,
                    self.scope,
                    source,
                    session.epoch,
                    "pending",
                    tool,
                    field,
                    value,
                    f"{secrets.randbelow(1000000):06}",
                    int(time.time()) + 60,
                ),
            )
            self.record(ident, "pending")
        return f"任务 {ident[:8]} 待确认，请在电脑输入查看任务。", "accepted"
