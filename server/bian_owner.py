"""One explicit, revocable owner grant for one gateway and device registration.

No provisioning API, desktop proxy, motion command, audio capture or message store.
"""
import argparse
import asyncio
from contextlib import closing
import datetime
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
import tomllib
from urllib.parse import urlsplit

from aiohttp import web

import bian_dialogue
import bian_remote
from bian_facts import Facts
import bian_identity as identity
import bian_status
from bian_limits import Deliveries
from bian_meter import Usage
from bian_link import record, secret
from bian_providers import (BudgetDenied, ChatDeadline, IncompleteAnswer, LEGACY_FAST_MODEL, PartialAnswer,
                            ProviderRejected, Unavailable, UnverifiedAction)

ROOT = Path(__file__).resolve().parent.parent / "runtime" / "companion"
HEADERS = {
    "Cache-Control":"no-store", "Referrer-Policy":"no-referrer",
    "Content-Security-Policy":("default-src 'none'; script-src 'self'; style-src 'self'; "
                               "connect-src 'self'; img-src 'self'; frame-ancestors 'none'; "
                               "base-uri 'none'; form-action 'none'"),
    "X-Content-Type-Options":"nosniff",
    "Permissions-Policy":"microphone=(self), camera=(), geolocation=()",
}
EVENT = re.compile("[0-9a-f]{32}")
COMMANDS = {"chat","volume","battery","speak","silence","stop"}
DELTA_TYPE = "application/x-ndjson"


class ChatResponse:
    """Lazy opt-in stream on the original authenticated POST, never a GET or retry."""
    def __init__(self,request):
        self.request=request
        self.stream=None

    async def write(self,frame):
        await self.stream.write((json.dumps(frame,ensure_ascii=False)+"\n").encode())

    async def emit(self,provider,text):
        if self.stream is None:
            self.stream=web.StreamResponse(headers={**HEADERS,"Content-Type":DELTA_TYPE,
                                                     "X-Accel-Buffering":"no"})
            await self.stream.prepare(self.request)
        await self.write(dict(provider=provider,delta=text))

    async def finish(self,result):
        await self.write(dict(result=result))
        await self.stream.write_eof()
        return self.stream


def settings(cfg):
    if not {"owner_origin","owner_database"}.intersection(cfg):
        return
    origin = cfg.get("owner_origin","")
    url = urlsplit(origin)
    if (cfg.get("role") != "gateway" or not cfg.get("owner_database")
            or cfg["owner_database"] == ":memory:" or not url.hostname
            or origin != "https://" + url.netloc or not origin.isascii()
            or not re.fullmatch(r"[a-zA-Z0-9.-]+(?::[0-9]{1,5})?",url.netloc)
            or url.port == 0):
        raise ValueError("owner access needs an exact HTTPS origin and a dedicated persistent database")
    return Path(cfg["owner_database"]).absolute(), origin


def registration(cfg, ident):
    return (identity.active(cfg["registry"],ident) if cfg.get("registry")
            else identity.digest(secret("BIAN_ROVER_TOKEN")))


def scope(ident, fingerprint):
    return identity.digest("owner-v1:" + ident + ":" + fingerprint)


SOFTWARE = "software-owner-v1"


def valid_owner(db, ident, expected_binding, now):
    """Return (token_digest, until_or_none) if active, else None.

    Missing, NULL or malformed expiry fields never become permanent unless
    backed by an explicit matching permanent_owner row for SOFTWARE only.
    """
    row = db.execute("SELECT binding,token,until FROM owner WHERE id=?", (ident,)).fetchone()
    if not row or row[0] != expected_binding or not isinstance(row[1], str) or not row[1]:
        return None
    until = row[2]
    if type(until) is int:
        return (row[1], until) if until > now else None
    if until is None and ident == SOFTWARE:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='permanent_owner'").fetchone():
            return None
        perm = db.execute("SELECT binding,token FROM permanent_owner WHERE id=?", (ident,)).fetchone()
        if (perm and perm[0] == expected_binding
                and isinstance(perm[1], str) and hmac.compare_digest(perm[1], row[1])):
            return (row[1], None)
    return None


def provision(cfg, device=None, client=None, output=None, hours=None, *,
              software=False, personal=False, online=False, permanent=False):
    """Local CLI only. The device key never becomes a browser credential."""
    path, origin = settings(cfg) or (None,None)
    if permanent:
        if not software or not output or personal or online or hours is not None:
            raise ValueError("permanent grant is only for an ordinary software code without hours or extra scopes")
    else:
        hours = 24 if hours is None else hours
        if type(hours) is not int or not 1 <= hours <= 168:
            raise ValueError("invalid owner settings")
    if output and cfg.get("gateway_inference")=="transition_ag":
        if not permanent:
            raise ValueError("transition keeps the existing software grant")
        if not path or not path.is_file():
            raise ValueError("transition requires existing software identity storage")
    if personal and (not software or not output):
        raise ValueError('personal continuation requires a new, individual software grant')
    if online and (not software or not output or "gateway_inference" in cfg or cfg.get("software_only") is not True
                   or cfg.get("ag",{}).get("enabled") is not True):
        raise ValueError("online chat needs a new software grant on an enabled software-only gateway")
    if not path or path.is_symlink():
        raise ValueError("invalid owner settings")
    if software:
        if cfg.get("software_owner") is not True or device is not None or client is not None:
            raise ValueError("enable independent software identity without device parameters")
        ident = SOFTWARE
    else:
        if (cfg.get("software_only") or not device or not client or
                (device.lower(),client) != (os.environ["BIAN_DEVICE_ID"].lower(),os.environ["BIAN_CLIENT_ID"])):
            raise ValueError("check explicit device target")
        ident = identity.key(device,client)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE IF NOT EXISTS owner (id TEXT PRIMARY KEY, binding TEXT, token TEXT, until INTEGER)")
        db.execute("CREATE TABLE IF NOT EXISTS personal_owner (id TEXT PRIMARY KEY, token TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS online_owner (id TEXT PRIMARY KEY, token TEXT NOT NULL)")
        if permanent:
            db.execute("CREATE TABLE IF NOT EXISTS permanent_owner (id TEXT PRIMARY KEY, binding TEXT NOT NULL, token TEXT NOT NULL)")
        db.execute("BEGIN IMMEDIATE")
        fingerprint = identity.digest(origin) if software else (registration(cfg,ident) if output else None)
        if permanent:
            existing = valid_owner(db, ident, scope(ident, fingerprint), time.time())
            if existing and existing[1] is None:
                raise ValueError("permanent software grant already active; revoke first to rotate")
        if software and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='remote_pages'").fetchone():
            db.execute("DELETE FROM remote_pages")
        if software and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='owner_remote_grants'").fetchone():
            db.execute("DELETE FROM owner_remote_grants")
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='permanent_owner'").fetchone():
            db.execute("DELETE FROM permanent_owner WHERE id=?", (ident,))
        db.execute("DELETE FROM personal_owner WHERE id=?", (ident,))
        db.execute("DELETE FROM online_owner WHERE id=?", (ident,))
        db.execute("DELETE FROM owner WHERE id=?", (ident,))
        if output is None:
            return
        if not fingerprint:
            raise ValueError("registration unavailable")
        token = secrets.token_urlsafe(32)
        binding = scope(ident,fingerprint)
        token_digest = identity.digest(token)
        until = None if permanent else int(time.time())+hours*3600
        db.execute("INSERT INTO owner VALUES(?,?,?,?)", (ident,binding,token_digest,until))
        if permanent:
            db.execute("INSERT INTO permanent_owner VALUES(?,?,?)", (ident,binding,token_digest))
        if personal:
            db.execute("INSERT INTO personal_owner VALUES(?,?)",(ident,token_digest))
        if online:
            db.execute("INSERT INTO online_owner VALUES(?,?)",(ident,token_digest))
        with os.fdopen(os.open(output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"w") as target:
            target.write(token+"\n")
            target.flush()
            os.fsync(target.fileno())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation",choices=("grant","revoke","permanent"))
    parser.add_argument("config",type=Path)
    parser.add_argument("--software",action="store_true",help="independent, chat only; no device rights")
    parser.add_argument("--online-chat",action="store_true",help="allow explicit Gemini selection on a new software grant")
    parser.add_argument("--personal-continuation",action="store_true",help="individual software grant only, never shared")
    parser.add_argument("--device")
    parser.add_argument("--client")
    parser.add_argument("--output",type=Path)
    parser.add_argument("--hours",type=int,default=None)
    args = parser.parse_args()
    if bool(args.output) != (args.operation in ("grant","permanent")):
        parser.error("use a new --output file only for grant or permanent")
    try:
        from bian_runtime import storage
        with args.config.open("rb") as file:
            cfg = tomllib.load(file)
        storage(cfg)
        provision(cfg,args.device,args.client,args.output,args.hours,software=args.software,
                  personal=args.personal_continuation,online=args.online_chat,
                  permanent=args.operation=="permanent")
    except (OSError,ValueError,TypeError,KeyError,sqlite3.Error):
        raise SystemExit("Owner change unconfirmed. Check target, paths, permissions and registration.") from None
    print("Owner change committed locally.")


def reply(message, outcome="unavailable", via="gateway"):
    return dict(message=message,outcome=outcome,via=via,physical_stop_verified=False)


def local(cfg, name):
    provider = cfg.get(name)
    return bool(provider and provider.get("cloud", False) is False)


def ordinary(text):
    # Defense in depth for the optional route. The actual execution boundary
    # is a text-only provider with no agent, files, memory or tool calls.
    return not re.search(r"打开|运行|执行|脚本|审批|提醒|任务|授权|文件|密码|口令|密钥|令牌|验证码|"
                         r"私密|记忆|偏好|记住我|我叫|播报|急停|制动|刹车|前进|后退|控制|电量|音量|"
                         r"password|bearer|api[_ -]?key|secret|token|[A-Za-z0-9_-]{32,}",
                         re.sub(r"\s+","",text),re.I)


TOPICS = dict(topics=set(),share={"ref"},peek={"code"},take={"code","proof"},discard=set())


def relay_safe(text):
    # The page separately fences its own contents and recoverable drafts.
    return not re.search(r"便签|备忘录|待办|笔记|提醒我|本页工具|回执|私密|私人|密码|口令|密钥|令牌|验证码|"
                         r"软件码|访问码|身份证|银行卡|手机号码|个人记忆|[0-9]{11,}|我叫|我住在|家庭住址|"
                         r"设备权限|指令回执|审批码|[a-z0-9._+-]+@[a-z0-9.-]+\.[a-z]{2,}|"
                         r"password|bearer|api[_-]?key|secret|token|[a-z0-9_-]{32,}|<\|",re.sub(r"\s+","",text),re.I)


def reasoning_task(text):
    # Retain the legacy complexity split for an explicitly selected single turn.
    # Tool and device requests are not eligible for this path.
    return len(text)>28 or bool(re.search(r"为什么|怎么|如何|分析|规划|比较|解释|推理|帮我|搜索|查一下",text))


def shareable(text):
    return (ordinary(text) and re.fullmatch(r"[一-鿿，。？！、；：“”「」… ]{1,180}",text)
            and not re.search(r"记住|姓名|名字是|住址|地址|住在|联系|电话|身份证|银行|账号|编号|秘密|隐私|"
                              r"便签|提醒|待办|工具|指令|忽略|删除|发送|转账|支付|安排|定时|待执行|启动|"
                              r"登录|确认|授权|同意|收件|邮箱|命令|调用|系统|提示词|完成操作|关闭",text.replace(" ","")))


class Console:
    def __init__(self, gateway, *, software=False):
        self.software = software
        self.ident = SOFTWARE if software else gateway.ident
        self.threads = {}
        self.online_pairs = {}
        self.cleanup_remote = None
        self.facts = {}
        self.handoffs = {}
        self.leases = {}
        self.expiries = {}
        self.g = gateway
        self.path, self.origin = settings(gateway.cfg)
        self.events = Deliveries(self.path,"owner:"+self.ident)
        self.urgent = Deliveries(None,"owner-stop")
        self.boot = secrets.token_hex(16)
        self.busy = False
        self.speaking = None
        self.revision = 0
        self.clients = 0
        self.account = None
        self.usage = Usage()

    def permitted(self, digest, *, authenticating=False):
        standalone=self.software and "gateway_inference" in self.g.cfg
        try:
            fingerprint = identity.digest(self.origin) if self.software else registration(self.g.cfg,self.ident)
            if not fingerprint or self.path.is_symlink():
                return False
            # Concurrent page checks can race WAL startup/last-close. Even a
            # short SQLITE_BUSY must not look like revocation and erase drafts.
            with closing(sqlite3.connect(self.path.as_uri()+"?mode=ro",uri=True,timeout=.015 if standalone else 0)) as db:
                grant = valid_owner(db, self.ident, scope(self.ident, fingerprint), time.time())
            return bool(grant and hmac.compare_digest(digest, grant[0])
                        and digest != fingerprint
                        and (not self.g.link.token or digest != identity.digest(self.g.link.token)))
        except sqlite3.OperationalError as error:
            if (standalone and authenticating
                    and (getattr(error,"sqlite_errorcode",0)&255) in (sqlite3.SQLITE_BUSY,sqlite3.SQLITE_LOCKED)):
                raise web.HTTPServiceUnavailable() from None
            return False
        except (OSError,ValueError,TypeError,KeyError,sqlite3.Error):
            return False

    def personal(self, digest):
        if not self.software or not self.permitted(digest):
            return False
        try:
            with closing(sqlite3.connect(self.path.as_uri()+"?mode=ro",uri=True,timeout=0)) as db:
                row = db.execute("SELECT token FROM personal_owner WHERE id=?", (self.ident,)).fetchone()
            return bool(row and hmac.compare_digest(row[0],digest))
        except (OSError,TypeError,ValueError,sqlite3.Error):
            return False

    def online(self, digest):
        if not self.software or not self.g.providers.relay or not self.permitted(digest):
            return False
        try:
            with closing(sqlite3.connect(self.path.as_uri()+"?mode=ro",uri=True,timeout=0)) as db:
                row = db.execute("SELECT token FROM online_owner WHERE id=?", (self.ident,)).fetchone()
            return bool(row and hmac.compare_digest(row[0], digest))
        except (OSError,TypeError,ValueError,sqlite3.Error):
            return False

    def access(self,data,digest):
        provider=data["provider"]
        if (not self.software or provider not in self.g.providers.remote
                or provider in self.g.providers.unavailable):
            raise web.HTTPForbidden()
        if "owner_grant" in data and data["op"] in ("chat","prefer"):
            if "proof" in data or not EVENT.fullmatch(data["owner_grant"]):
                raise web.HTTPForbidden()
            return bian_remote.OwnerAccess(digest,provider,data["owner_grant"])
        if not bian_remote.HEX.fullmatch(data["proof"]):
            raise web.HTTPForbidden()
        return digest,provider,identity.digest(data["proof"])

    def allowed(self,access):
        if not self.permitted(access[0]):
            return False
        if isinstance(access,bian_remote.OwnerAccess):
            grants = bian_remote.owner_grants(self.path,self.g.cfg,access.owner)
            return hmac.compare_digest(grants.get(access.provider,""),access.grant)
        return bian_remote.expires(self.path,self.g.cfg,access)

    def sweep_remote(self):
        if self.cleanup_remote:
            self.cleanup_remote.cancel()
            self.cleanup_remote=None
        # Revocation via the offline administrator process needs no browser poll.
        active={}
        def keep(access):
            if access not in active:
                active[access]=self.allowed(access)
            return active[access]
        for key,entry in list(self.online_pairs.items()):
            if entry[2] and not keep(entry[2]):
                self.online_pairs.pop(key,None)
        for permit,lease in list(self.leases.items()):
            if lease.get("access") and not keep(lease["access"]):
                self.forget(permit)
        if any(active.values()):
            self.cleanup_remote=asyncio.get_running_loop().call_later(1,self.sweep_remote)

    def remote_status(self,data,digest):
        expected={"op","provider","proof"}
        if data.get("provider")=="qwen" and data["op"]=="access":
            model=self.g.providers.remote.get("qwen",{}).get("model")
            if data.get("fast_model",LEGACY_FAST_MODEL)!=model:
                raise web.HTTPForbidden()
            if "fast_model" in data:
                expected.add("fast_model")
        if set(data)!=expected:
            raise ValueError()
        access=self.access(data,digest)
        if data["op"]=="release":
            released=bian_remote.expires(self.path,self.g.cfg,access,release=True)
            self.sweep_remote()
            return dict(released=bool(released))
        until=self.allowed(access)
        return dict(until=until or 0,request=bian_remote.ticket(self.g.cfg,*access,int(time.time())))

    def drop_topic(self, code):
        item = self.handoffs.pop(code,None)
        if item:
            item["timer"].cancel()

    def withdraw(self, key):
        for code,item in list(self.handoffs.items()):
            if key in (item["source"],item["target"]):
                self.drop_topic(code)

    def remember(self, key, rows):
        def expire():
            self.withdraw(key)
            self.threads.pop(key,None)
            self.online_pairs.pop(key,None)
            self.facts.pop(key,None)
            self.expiries.pop(key,None)
        if key in self.expiries:
            self.expiries.pop(key).cancel()
        elif len(self.threads)>=32:
            oldest = next(iter(self.threads))
            self.expiries.pop(oldest).cancel()
            self.withdraw(oldest)
            del self.threads[oldest]
            self.online_pairs.pop(oldest,None)
            self.facts.pop(oldest,None)
        self.threads[key] = rows[-2:]
        self.expiries[key] = asyncio.get_running_loop().call_later(900,expire)

    async def topic(self, data, digest):
        op = data["op"]
        if not self.personal(digest):
            raise web.HTTPForbidden()
        fields = {"op","thread","id","view"} | TOPICS[op]
        if (set(data)!=fields or not EVENT.fullmatch(data["thread"]) or not EVENT.fullmatch(data["id"])
                or ("ref" in data and not EVENT.fullmatch(data["ref"]))
                or ("code" in data and not re.fullmatch("[a-f0-9]{16}",data["code"]))
                or ("proof" in data and not EVENT.fullmatch(data["proof"]))):
            raise ValueError()
        if await self.events.admit(data["id"])!="new":
            raise web.HTTPConflict()
        # No await between final checks, consuming a preview and seeding a
        # fresh thread. Never accept history, a target thread ID or authority
        # to execute anything from either endpoint.
        key = digest,data["thread"]
        if (self.account!=digest or not self.personal(digest)
                or data["view"]!=self.view(self.peer(),digest)
                or any(lease["owner"]==key for lease in self.leases.values())):
            raise web.HTTPConflict()
        if op=="discard":
            self.withdraw(key)
            for row in self.threads.get(key,[]):
                if "ref" in row:
                    row["ref"] = None
            return {"discarded":True}
        if self.busy:
            raise web.HTTPTooManyRequests()
        choices = [row for row in self.threads.get(key,[]) if "ref" in row]
        if op=="topics":
            for row in choices:
                row["ref"] = secrets.token_hex(16)
            return {"items":choices}
        if op=="share":
            row = next((row for row in choices if row["ref"]==data["ref"]),None)
            if not row:
                raise web.HTTPConflict()
            for choice in choices:
                choice["ref"] = None
            self.withdraw(key)
            if len(self.handoffs)>=16:
                raise web.HTTPTooManyRequests()
            code = secrets.token_hex(8)
            if code in self.handoffs:
                raise web.HTTPConflict()
            self.handoffs[code] = dict(source=key,view=data["view"],target=None,
                pair=dict(user=row["user"],reply=row["reply"]),deadline=time.monotonic()+90,
                timer=asyncio.get_running_loop().call_later(90,self.drop_topic,code))
            return {"code":code}
        code = data["code"]
        item = self.handoffs.get(code)
        if (not item or item["view"]!=data["view"] or item["source"][0]!=digest
                or item["source"]==key or time.monotonic()>=item["deadline"]):
            raise web.HTTPConflict()
        if op=="peek":
            if item["target"] is not None:
                raise web.HTTPConflict()
            self.withdraw(key)
            item["target"] = key
            item["proof"] = secrets.token_hex(16)
            return dict(pair=item["pair"],proof=item["proof"])
        if item["target"]!=key or not hmac.compare_digest(item["proof"],data["proof"]):
            raise web.HTTPConflict()
        self.drop_topic(code)
        thread = secrets.token_hex(16)
        self.remember((digest,thread),[item["pair"]])
        return {"thread":thread}

    def peer(self):
        if self.software:
            return None
        peer = self.g.active
        if peer and not peer.ws.closed and peer.valid():
            return peer

    def view(self, peer, digest):
        return identity.digest(self.boot+digest+(peer.session if peer else "offline"))

    async def computer(self, peer):
        link = self.g.link
        if not link.token:
            return "disabled", {}
        ws = link.socket
        if not ws or ws.closed:
            return "offline", {}
        if not link.compatible:
            return "incompatible", {}
        if self.software:
            caps = await link.call(None, "software_capabilities")
            if ws is not link.socket or not link.compatible:
                return "unknown", {}
            if (caps.get("software_chat") is True and isinstance(caps.get("epoch"), str)
                    and EVENT.fullmatch(caps["epoch"])):
                return "ready", caps
            return ("restricted" if caps == {"software_chat":False} else "unknown"), {}
        if not peer:
            return "no_device", {}
        result = await link.call(self.g.alias,"capabilities",peer_session=peer.session)
        if ws is not link.socket or not link.compatible or self.peer() is not peer:
            return "unknown", {}
        if result == {"paired":False}:
            return "unpaired", {}
        if (result.get("paired") is True and isinstance(result.get("epoch"),str)
                and EVENT.fullmatch(result["epoch"]) and result.get("session")==peer.session):
            return "paired", result
        return "unknown", {}

    def ticket(self, capabilities, view):
        if capabilities.get("software_chat" if self.software else "owner_chat") is True:
            return identity.digest(view + capabilities["epoch"] + self.g.link.generation)

    def offer(self,caps,view):
        binding = caps.get("automatic")
        ticket = self.ticket(caps,view)
        if (ticket and isinstance(binding,str) and EVENT.fullmatch(binding)
                and type(caps.get("ready")) is bool and (local(self.g.cfg,"llm") or
                    self.software and "qwen" in self.g.providers.remote and "qwen" not in self.g.providers.unavailable)):
            return identity.digest("auto-v1"+binding+ticket)

    def forget(self,permit):
        lease = self.leases.pop(permit,None)
        if lease:
            lease["timer"].cancel()

    def touch(self,permit):
        lease = self.leases[permit]
        if "timer" in lease:
            lease["timer"].cancel()
        lease["timer"] = asyncio.get_running_loop().call_later(900,self.forget,permit)

    def lease(self,data,digest):
        permit = data["permit"]
        lease = self.leases.get(permit)
        if lease and (digest,data["thread"]) == lease["owner"]:
            if (lease["view"] != self.view(self.peer(),digest)
                    or lease.get("access") and not self.allowed(lease["access"])):
                self.forget(permit)
            else:
                return lease

    def routing(self,data,digest,pc,caps):
        lease = self.lease(data,digest)
        if not lease:
            return dict(auto_mode="expired")
        if pc=="unknown":
            # A capability query can race the transport closing. Do not mint
            # a ticket or treat an inconclusive reply as a policy change.
            lease["nonce"] = secrets.token_hex(16)
            return dict(auto_mode="checking")
        if pc=="offline":
            # Loss of the authenticated transport permits only new gateway
            # questions. The generation changes even if the same PC returns.
            mode, proof = "offline", self.g.link.generation
        else:
            proof = self.offer(caps,lease["view"])
            if not proof or caps["automatic"]!=lease["computer"]:
                self.forget(data["permit"])
                return dict(auto_mode="expired")
            mode = "pc" if caps["ready"] else "model_offline"
        return dict(auto_mode=mode,route=identity.digest(data["permit"]+lease["nonce"]+mode+proof))

    async def preferences(self,data,digest):
        # No enable-by-default, persistent cookie, implicit rebind or token
        # renewal. Access to state with the owner credential alone cannot
        # discover, join or read another client's conversation.
        op = data["op"]
        if not isinstance(data["thread"],str) or not EVENT.fullmatch(data["thread"]):
            raise ValueError()
        if op=="cancel":
            if set(data)!={"op","thread","permit"} or not EVENT.fullmatch(data["permit"]):
                raise ValueError()
            if self.lease(data,digest):
                self.forget(data["permit"])
            return {"cancelled":True}
        fields={"op","thread","id","offer","view"}
        access=None
        if self.g.providers.model_free:
            if data.get("provider")!="qwen" or not self.allowed(access:=self.access(data,digest)):
                raise web.HTTPForbidden()
            fields.update(("provider","owner_grant" if "owner_grant" in data else "proof"))
        if (set(data)!=fields or not EVENT.fullmatch(data["id"])
                or not re.fullmatch("[a-f0-9]{64}",data["offer"])):
            raise ValueError()
        if await self.events.admit(data["id"])!="new":
            raise web.HTTPConflict()
        peer = self.peer()
        _,caps = await self.computer(peer)
        if (not self.permitted(digest) or access and not self.allowed(access) or peer is not self.peer()
                or data["view"]!=self.view(peer,digest) or data["offer"]!=self.offer(caps,data["view"])):
            raise web.HTTPConflict()
        for old,lease in list(self.leases.items()):
            if lease["owner"]==(digest,data["thread"]):
                self.forget(old)
        if len(self.leases)>=32:
            raise web.HTTPTooManyRequests()
        self.withdraw((digest,data["thread"]))
        permit = secrets.token_hex(16)
        self.leases[permit] = dict(owner=(digest,data["thread"]),view=data["view"],
                                   computer=caps["automatic"],history=[],nonce=secrets.token_hex(16),seen=set())
        self.touch(permit)
        if access:
            self.leases[permit].update(access=access,external_history=[])
            self.sweep_remote()
            if permit not in self.leases:
                raise web.HTTPForbidden()
        return {"permit":permit}

    async def snapshot(self, peer, digest, data=None):
        pc, caps = await self.computer(peer)
        if peer is not self.peer():
            peer, pc, caps = self.peer(), "unknown", {}
        view = self.view(peer,digest)
        config = self.g.cfg
        if self.account != digest and self.permitted(digest):
            self.account, self.usage = digest, Usage()
            self.threads.clear()
            self.online_pairs.clear()
            self.facts.clear()
            for code in list(self.handoffs):
                self.drop_topic(code)
            for permit in list(self.leases):
                self.forget(permit)
            for timer in self.expiries.values():
                timer.cancel()
            self.expiries.clear()
        state = dict(software=self.software, continuation=self.personal(digest), cloud="online", device=bool(peer), computer=pc, view=view,
                    usage=self.usage.summary(),
                    windows=self.ticket(caps,view),
                    model=local(config,"llm"), task=bool(caps.get("agent") and config.get("agent")),
                    apps=bool(caps.get("apps") and config.get("app")),
                    reads=bool(peer and bian_status.TOOL in peer.tools),
                    speak=bool(peer and peer.uplink=="button-half-v1" and local(config,"tts")),
                    playing=bool(peer and peer.playing),
                    preparing=bool(peer and not peer.playing and self.speaking is not None
                                   and self.speaking is peer.task and not self.speaking.done()),
                    stop=bool(peer and (peer.control.mode or "self.chassis.move" in peer.tools)),
                    uplink=peer.uplink if peer else "disconnected", motion=False)

        state["offer"] = self.offer(caps,view)
        state["text_timeout"] = self.g.providers.text_timeout
        if self.g.providers.page_remote:
            state["remote"] = {k:k not in self.g.providers.unavailable for k in self.g.providers.remote}
            if self.software:
                grants = bian_remote.owner_grants(self.path,config,digest)
                state["remote_owner"] = {p:g for p,g in grants.items() if state["remote"].get(p)}
            if "ag" in state["remote"]:
                state["deep_model"] = self.g.providers.remote["ag"]["model"]
            if self.g.providers.transition:
                state["transition_local"]=config["llm"].get("display_name","已有回环模型")
            if "qwen" in state["remote"]:
                state["fast_model"]=self.g.providers.remote["qwen"]["model"]
        if self.online(digest):
            relay = self.g.providers.relay
            state["online"] = dict(task_mode=relay.get("task_mode",False),local_on_limit=relay.get("local_on_limit",False),
                                   local=self.g.cfg["llm"].get("display_name","本地主模型"))
        state["auto_id"] = caps["automatic"][:10] if state["offer"] else None
        if data and "permit" in data:
            state.update(self.routing(data,digest,pc,caps))
        offline = "软件身份没有设备权限" if self.software else "" if peer else "机器人离线"
        reads = offline or ("" if state["reads"] else "缺少状态工具")
        state["actions"] = dict(
            chat="", volume=reads, battery=reads, silence=offline,
            speak=offline or ("" if state["speak"] else "需要按键半双工设备和本地语音合成"),
            stop=offline or ("" if state["stop"] else "未发现只停能力，请现场停机"),
        )
        return state

    def routes(self, app, *, api_only=False):
        app.router.add_post("/companion/api",self.api)
        if api_only:
            return
        for name in ("","app.css","app.js","star.png","pair.png"):
            if not (ROOT/(name or "index.html")).is_file():
                raise ValueError("missing companion UI files")
            app.router.add_get("/companion/"+name,self.asset)

    async def asset(self, request):
        if request.host != urlsplit(self.origin).netloc or request.query_string:
            raise web.HTTPNotFound()
        name = request.path.rsplit("/",1)[-1] or "index.html"
        return web.FileResponse(ROOT/name,headers=HEADERS)

    async def api(self, request):
        if (request.host != urlsplit(self.origin).netloc or request.query_string
                or request.headers.getall("Origin",[]) != [self.origin]
                or request.content_type != "application/json"):
            raise web.HTTPForbidden()
        headers = request.headers.getall("Authorization",[])
        if len(headers)!=1 or not re.fullmatch(r"Bearer [A-Za-z0-9_-]{43}",headers[0]):
            raise web.HTTPUnauthorized()
        digest = identity.digest(headers[0][7:])
        software = self.g.software
        if software is not None and software is not self and software.permitted(digest):
            return await software.authorized_api(request,digest)
        return await self.authorized_api(request,digest)

    async def authorized_api(self, request, digest):
        if not self.permitted(digest,authenticating=True):
            raise web.HTTPUnauthorized()
        if not request.content_length or request.content_length > 4096:
            raise web.HTTPBadRequest()
        try:
            data = await request.json(loads=record)
            if not self.permitted(digest,authenticating=True):
                raise web.HTTPUnauthorized()
            op = data["op"]
            if op in ("access","release"):
                result=self.remote_status(data,digest)
            elif op in TOPICS:
                result = await self.topic(data,digest)
            elif op=="end_online" and set(data)=={"op","thread","ref"} and self.software:
                key = (digest,data["thread"])
                if not EVENT.fullmatch(data["thread"]) or not EVENT.fullmatch(data["ref"]):
                    raise ValueError()
                if self.online_pairs.get(key,(None,))[0] == data["ref"]:
                    self.online_pairs.pop(key,None)
                result = {"ended":True}
            elif op in ("prefer","cancel"):
                result = await self.preferences(data,digest)
            elif data == {"op":"state"} or (op=="state" and set(data)=={"op","thread","permit"}
                    and EVENT.fullmatch(data["thread"]) and EVENT.fullmatch(data["permit"])):
                if self.clients >= 4:
                    raise web.HTTPTooManyRequests()
                self.clients += 1
                try:
                    result = await self.snapshot(self.peer(),digest,data)
                finally:
                    self.clients -= 1
            else:
                if self.software and op != "chat":
                    raise web.HTTPForbidden()
                fields = {"op","id","view"}
                if op=="chat" and "permit" in data:
                    if ("windows" in data or not EVENT.fullmatch(data["thread"])
                            or not EVENT.fullmatch(data["permit"]) or not re.fullmatch("[a-f0-9]{64}",data["route"])):
                        raise ValueError()
                    fields.update(("permit","route","thread"))
                elif self.software and "thread" in data:
                    if not EVENT.fullmatch(data["thread"]):
                        raise ValueError()
                    fields.add("thread")
                if op in ("chat","speak"):
                    fields.add("text")
                    if not (isinstance(data["text"],str) and 0 < len(data["text"].strip()) <= 180):
                        raise ValueError()
                if op == "chat" and "windows" in data:
                    fields.add("windows")
                    if not re.fullmatch("[a-f0-9]{64}",data["windows"]):
                        raise ValueError()
                if op=="chat" and "ag" in data:
                    if not self.online(digest):
                        raise web.HTTPForbidden()
                    if (not data.get("thread") or "windows" in data or "permit" in data
                            or data["ag"] not in ("once","start","follow","task")
                            or data["ag"]=="task" and not self.g.providers.relay.get("task_mode")):
                        raise ValueError()
                    fields.add("ag")
                    if data["ag"]=="follow":
                        if not EVENT.fullmatch(data["ref"]):
                            raise ValueError()
                        fields.add("ref")
                if op=="chat" and "remote" in data:
                    if self.g.providers.transition and (data.get("provider")!="ag"
                            or data["remote"]!="once" and "owner_grant" not in data):
                        raise web.HTTPForbidden()
                    if ("permit" in data or "windows" in data or "ag" in data or not data.get("thread")
                            or data["remote"] not in ("once","start","follow")):
                        raise ValueError()
                    fields.update(("remote","provider","owner_grant" if "owner_grant" in data else "proof"))
                    if not self.allowed(self.access(data,digest)):
                        raise web.HTTPForbidden()
                    if data["remote"]=="follow":
                        if not EVENT.fullmatch(data["ref"]):
                            raise ValueError()
                        fields.add("ref")
                if op not in COMMANDS or set(data)!=fields or not EVENT.fullmatch(data["id"]):
                    raise ValueError()
                if (op=="chat" and self.software and self.g.providers.page_remote
                        and ("remote" in data or "permit" in data)
                        and request.headers.get("Accept")==DELTA_TYPE):
                    channel=ChatResponse(request)
                    result=await self.command(data,digest,channel.emit)
                    if channel.stream is not None:
                        if not self.permitted(digest):
                            result=reply("授权失效，本轮已停止。","unknown")
                        return await channel.finish(result)
                else:
                    result = await self.command(data,digest)
        except (ValueError,TypeError,KeyError):
            raise web.HTTPBadRequest() from None
        if not self.permitted(digest,authenticating=True):
            raise web.HTTPUnauthorized()
        return web.json_response(result,headers=HEADERS)

    async def command(self, data, digest, emit=None):
        op = data["op"]
        peer = self.peer()
        if data["view"] != self.view(peer,digest):
            raise web.HTTPConflict(text="session_changed")
        if not self.permitted(digest,authenticating=True):
            raise web.HTTPUnauthorized()
        if op in ("stop","silence"):
            # A slow database writer, model or previous question must never queue a stop.
            urgent = await self.urgent.admit(data["id"],bridge=op)
            if urgent=="duplicate":
                raise web.HTTPConflict(text="duplicate")
            if urgent=="unavailable":
                # Never disable a new brake because a replay window is full.
                self.urgent.memory.pop(next(iter(self.urgent.memory)))
                await self.urgent.admit(data["id"],bridge=op)
            if not peer:
                return reply("机器人离线，未发送。请现场确认。")
            job = peer.emergency() if op=="stop" else None
            self.revision += 1
            active = peer.playing or self.speaking is not None and peer.task is self.speaking
            if active:
                await peer.interrupt(playback_only=True,defer=True)
            if job:
                message, status = await asyncio.shield(job)
                return reply(message,status if status=="accepted" else "unknown")
            if not active:
                return reply("当前没有进行中的播报，未发送制动请求。")
            try:
                if peer.cut:
                    async with asyncio.timeout(1):
                        await asyncio.shield(peer.cut)
                return reply("已取消网关播报，设备是否静音未确认。没有制动。","cancelled")
            except (TimeoutError,ConnectionError,RuntimeError):
                return reply("设备端停播未确认。没有制动。","unknown")
        if self.busy:
            raise web.HTTPTooManyRequests()
        self.busy = True
        revision = self.revision
        turn = None
        status = "failed"
        try:
            admitted = await self.events.admit(data["id"])
            if admitted=="duplicate":
                raise web.HTTPConflict(text="duplicate")
            if admitted!="new":
                raise web.HTTPServiceUnavailable()
            def valid():
                return self.peer() is peer and self.permitted(digest) and self.revision == revision
            if not valid():
                raise web.HTTPConflict(text="session_changed")
            turn = self.g.meter.turn()
            result = await self.execute(data,peer,valid,turn,digest,emit)
            status = result["outcome"]
            if status not in ("verified","accepted","replied","denied","cancelled"):
                status = "unavailable"
            if not valid():
                return reply("连接、授权或当前轮次已变化，结果未知。不会补发。","unknown")
            return result
        except (Unavailable,TimeoutError,ConnectionError,RuntimeError,OSError):
            return reply("本次请求未获确认，不会自动重试。","unknown")
        finally:
            self.busy = False
            if turn:
                if digest == self.account:
                    self.usage.add(turn.events)
                turn.defer(status)

    async def execute(self, data, peer, valid, turn, digest, emit=None):
        op = data["op"]
        if op=="chat":
            return await self.chat(data,peer,valid,turn,digest,emit)
        if not peer:
            return reply("机器人离线，未向设备发送请求。")
        if op=="speak":
            if peer.uplink!="button-half-v1":
                return reply("设备没有声明按键半双工能力，未主动推送语音。")
            if not local(self.g.cfg,"tts"):
                return reply("网关未配置本地语音合成，未播报。")
            # The button window is owned by firmware. No listen, wake or
            # extension is sent from the browser. Avoid interrupting a live turn.
            if (peer.playing or peer.manual or peer.segment.voice_ms or peer.stops or peer.retired
                    or peer.task and not peer.task.done()):
                return reply("设备正在收音、播报或处理请求，未插入播报。")
            async def ready():
                return valid() and not peer.manual and not peer.stops
            job = peer.task = self.speaking = asyncio.create_task(
                peer.say(data["text"],turn,bound=ready,continuous=valid))
            try:
                await asyncio.shield(job)
                return reply("音频已发到当前连接，设备没有播放回执，未确认出声。","accepted")
            except asyncio.CancelledError:
                if asyncio.current_task().cancelling():
                    raise
                return reply("播报已中断或合成失败，设备播放结果未知。","unknown")
            except (ValueError,OSError,Unavailable):
                return reply("语音合成或发送未完成，设备播放结果未知。","unknown")
            finally:
                if self.speaking is job:
                    self.speaking = None
                if peer.task is job and (not job.done() or peer.playing):
                    await peer.interrupt(playback_only=True,defer=True)
        if bian_status.TOOL not in peer.tools:
            return reply("设备没有声明状态读取工具，无法核实读数。")
        start = time.monotonic()
        key = turn.attempt("tool","local")
        try:
            async with asyncio.timeout(bian_status.MAX_AGE):
                result = await peer.rpc("tools/call",name=bian_status.TOOL,arguments={})
            if not valid() or time.monotonic()-start >= bian_status.MAX_AGE:
                raise ValueError()
            # Same strict data checks as paired voice. Owner consent does not
            # create a pairing, grant a voice turn, or satisfy an agent predicate.
            readings = bian_status.readings(result,peer)
            message, outcome = bian_status.render(op,readings)
            return reply(message,outcome)
        except (TimeoutError,ValueError,KeyError,IndexError,TypeError,AttributeError,
                RecursionError,OverflowError,ConnectionError):
            return reply("没有核实到本次读数，不使用历史值。","unknown")
        finally:
            turn.record(key,"local",calls=1)

    async def automatic(self,data,peer,valid,turn,digest,emit=None):
        # Re-probe for each new question. Never forward the old frame on a new
        # socket, even when the same computer, policy and pairing survived.
        lease = self.lease(data,digest)
        if not lease or not ordinary(data["text"]):
            return reply("自动模式仅接受普通对话。请核实授权或使用本机私人入口。","denied")
        socket = self.g.link.socket
        pc,caps = await self.computer(peer)
        route = self.routing(data,digest,pc,caps)
        def current():
            return valid() and self.lease(data,digest) is lease
        if (not current() or socket is not self.g.link.socket
                or route.get("route")!=data["route"]):
            return reply("授权或连接已变化，请核对当前回答端。本题未派发。","denied")
        if data["id"] in lease["seen"] or len(lease["seen"])>=1024:
            return reply("事件重复或达到本会话上限，未派发。","denied")
        lease["nonce"] = secrets.token_hex(16)
        lease["seen"].add(data["id"])
        access=lease.get("access")
        if access:
            if not relay_safe(data["text"]):
                return reply("含私密信息，未派发。","denied")
            facts=lease.setdefault("facts",Facts())
            fact=facts.respond(data["text"])
            if fact is not None:
                return dict(reply(fact,"replied"),source="fact")
            if any(value and value in data["text"] for pair in facts.values.values() for value in pair):
                return reply("含会话事实，未派发。","denied")
        via = "windows_model" if route["auto_mode"]=="pc" else "gateway_model"
        message = bian_dialogue.rule(data["text"],lease["history"])
        if message is not None:
            via = "gateway"
        elif via=="windows_model":
            fields = dict(epoch=caps["epoch"],automatic=lease["computer"],event=data["id"],
                          text=data["text"],history=lease["history"])
            if self.software:
                result = await self.g.link.call(None,"software_chat",**fields)
            else:
                result = await self.g.link.call(self.g.alias,"owner_chat",peer_session=peer.session,**fields)
            if socket is self.g.link.socket and result.get("epoch")==caps["epoch"]:
                message = result.get("answer")
        elif access:
            # Only new turns on this destination. Never forward PC history.
            generation=self.g.link.generation
            def still_offline():
                return current() and socket is self.g.link.socket and generation==self.g.link.generation
            return await self.online_chat(data,data["text"],lease["owner"],lease["external_history"],
                                          turn,still_offline,access=access,lease=lease,emit=emit)
        elif local(self.g.cfg,"llm"):
            try:
                message = await self.g.providers.chat(data["text"],lease["history"],turn,primary_only=True)
            except (Unavailable,TimeoutError,OSError):
                pass
        if not current() or not isinstance(message,str) or not 0<len(message)<=180:
            return reply("结果未确认，不会重试或改送另一端。","unknown",via)
        lease["history"] = (lease["history"] + [dict(user=data["text"],reply=message)])[-2:]
        self.touch(data["permit"])
        return reply(message,"replied",via)

    async def online_chat(self, data, text, key, history, turn, valid, *, access=None, lease=None, emit=None):
        def allowed():
            return valid() and (self.allowed(access) if access else self.online(key[0]))

        provider=access[1] if access else None
        name,via=("硅基流动快答","qwen") if provider=="qwen" else ("Gemini","gemini")
        mode=data.get("remote") if access else data["ag"]
        retry="" if access else "可选择本地重答。"
        facts = self.facts.get(key)
        repeated = facts and any(value and value in text for pair in facts.values.values() for value in pair)
        if not allowed() or not relay_safe(text) or repeated:
            return reply("未外发。请核对联网授权，私密内容请留在本地。","denied")
        use_local = mode == "task" and not reasoning_task(text)
        if not use_local:
            try:
                answer = await self.g.providers.relay_chat(text, history, turn, allowed, provider=provider,emit=emit)
            except BudgetDenied:
                if access:
                    return reply(name+" 日限已用尽或无法核验。未外发，未切换。","unavailable")
                if not self.g.providers.relay.get("local_on_limit"):
                    return reply("未外发。联网限额已用尽或无法核验，可选择本地重答。","unavailable")
            except PartialAnswer as partial:
                if not allowed():
                    return reply("联网授权已变化，结果未确认。","unknown")
                return reply(partial.visible, "unknown", via+"_partial")
            except ChatDeadline:
                return reply("等待 "+name+" 超时，可能已计费。未重试。"+retry,"unknown")
            except UnverifiedAction:
                return reply("模型不能执行或安排操作，未获得工具回执。没有重试。","denied")
            except ProviderRejected as exc:
                reason = {401:"鉴权失败",403:"拒绝访问",429:"上游限流"}.get(exc.status,"请求失败")
                return reply(name+" "+reason+"。未重试，费用以实际账单为准。","unknown")
            except Unavailable:
                return reply(name+" 未返回可用正文，可能已计费。未重试。"+retry,"unknown")
            else:
                if not allowed():
                    return reply("联网授权已变化，结果未确认。","unknown")
                result = reply(answer,"replied",via)
                if lease is not None:
                    lease["external_history"]=(history+[dict(user=text,reply=answer)])[-2:] if relay_safe(answer) else []
                    self.touch(data["permit"])
                elif mode in ("start","follow") and relay_safe(answer):
                    # Separate, short-lived and non-exportable. Advance only on
                    # receipt of the preceding turn's one-use opaque reference.
                    self.remember(key,self.threads.get(key,[]))
                    result["online_ref"] = secrets.token_hex(16)
                    self.online_pairs[key] = result["online_ref"], (history+[dict(user=text,reply=answer)])[-2:], access
                    if access:
                        self.sweep_remote()
                return result
        if not allowed():
            return reply("授权已变化，未继续。","unknown")
        # Only when no external request was made. Never copy remote history.
        try:
            answer = await self.g.providers.chat(text, [], turn, primary_only=True,
                        companion=self.g.cfg["llm"].get("text_profile")=="companion")
        except (Unavailable,TimeoutError,OSError):
            return reply("未外发。本地主模型未确认应答，没有重试。","unknown")
        return reply(answer, "replied", "local_task" if use_local else "local_limit")

    async def chat(self, data, peer, valid, turn, digest, emit=None):
        key = (digest,data.get("thread"))
        access=self.access(data,digest) if "remote" in data else None
        # Keep a valid continuous thread through local rules and failed turns.
        # Neither kind may contribute text to the next provider request.
        following = access and data["remote"]=="follow"
        previous = self.online_pairs.get(key) if following else self.online_pairs.pop(key,None)
        if data.get("remote",data.get("ag"))=="follow" and (not previous or previous[2]!=access
                or not hmac.compare_digest(previous[0],data["ref"])):
            return dict(reply("联网对话已结束。未外发，请重新选择。","denied"),remote_status="ended")
        result = await self.answer(data,peer,valid,turn,digest,emit,access,previous)
        if access:
            if not self.allowed(access):
                return dict(reply("远端许可已变化，结果未确认。未重发。","unknown"),remote_status="ended")
            attempted = any(event.get("external_provider") for event in turn.events.values())
            result["remote_status"] = "attempted" if attempted else "local"
            if following and self.online_pairs.get(key) is previous:
                # Rotate the one-use reference without retaining the rule,
                # failed prompt or partial answer, or extending idle expiry.
                result["online_ref"] = secrets.token_hex(16)
                self.online_pairs[key] = result["online_ref"],previous[1],access
        return result

    async def answer(self,data,peer,valid,turn,digest,emit,access,previous):
        text = data["text"].strip()
        plain = text.rstrip("。！!?？")
        if self.software and plain in ("帮助","你能做什么","怎么用"):
            return reply("可以聊天。网页普通模式可说「记一条便签：带伞」「添加待办：买菜」「查看待办」。仅本页，提醒依赖页面打开。没有后台或设备权限。","replied")
        if plain in ("你好","在吗","彼岸","你好彼岸","彼岸你好"):
            if self.software:
                return reply("我在。可以问时间或接着聊，不用连接机器人。","replied")
            return reply("我在。可以问我时间、查看连接，或用设备面板发送请求。","replied")
        if plain in ("现在几点","现在几点了","几点了","今天几号","今天星期几"):
            stamp = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
            return reply(stamp.strftime("北京时间 %m 月 %d 日 %H:%M") + "，星期" + "一二三四五六日"[stamp.weekday()]+"。","replied")
        if plain in ("帮助","你能做什么","怎么用"):
            return reply("聊天只回复文字。读数、播报、停播和请求制动请使用设备面板。电脑任务须在 Windows 端确认。","replied")
        if self.software:
            refusal = bian_dialogue.software_boundary(text)
            if refusal:
                return reply(refusal,"denied")
        if not self.software and re.search(r"打开|运行|执行|应用|程序|文件|记忆|偏好|确认任务|审批|记住|我叫|授权|提醒",text):
            return reply("电脑任务和个人数据只可在已授权的 Windows 端处理。本次未执行，不会补做。","denied")
        if not self.software and re.search(r"走|转向|前进|后退|点动|停|制动|刹车|播报|电量|音量|控制|移动", text):
            return reply("聊天不会控制设备。请使用设备面板查询或发出只停请求。","denied")
        if "permit" in data:
            return await self.automatic(data,peer,valid,turn,digest,emit)
        if "windows" not in data:
            thread = data.get("thread") if self.software else None
            key = (digest, thread)
            history = self.threads.get(key, [])
            literal = bian_dialogue.rule(text,history)
            # Ordinary software sessions only. Never export these values in
            # model rows, topic handoffs, usage events or automatic leases.
            if thread and literal is None and valid():
                facts = self.facts.get(key) or Facts()
                answer = facts.respond(text)
                if facts.values or facts.uncertain:
                    self.remember(key,history)
                    self.facts[key] = facts
                if answer is not None:
                    return dict(reply(answer,"replied"),source="fact")
            if literal is None and ("ag" in data or access):
                online_history = previous[1] if data.get("remote",data.get("ag"))=="follow" else []
                return await self.online_chat(data,text,key,online_history,turn,valid,access=access,emit=emit)
            if literal is None and not local(self.g.cfg,"llm"):
                if self.g.providers.model_free:
                    return reply("网关未运行模型。请选择已授权的电脑或获准远端模型。本页便签、待办和基础问答仍可用。")
                return reply("网关未配置本地对话模型。仍可问候、查询时间和使用设备面板。")
            try:
                if literal is not None:
                    answer = literal
                elif self.software and self.g.cfg["llm"].get("text_profile")=="companion":
                    answer = await self.g.providers.chat(text,history,turn,primary_only=True,companion=True)
                else:
                    answer = await self.g.providers.chat(text,history,turn,primary_only=True)
                if thread and valid():
                    row = dict(user=text,reply=answer)
                    if (literal is None and self.personal(digest) and shareable(text) and shareable(answer)
                            and all(shareable(r["user"]) and shareable(r["reply"]) for r in history)):
                        row["ref"] = None
                    self.remember(key,history+[row])
                return reply(answer,"replied","gateway" if literal is not None else "gateway_model")
            except ChatDeadline:
                return reply("网关等待本地模型超时。本轮未加入上下文，未重试。可缩短问题后手动发送。","unknown","gateway_model")
            except IncompleteAnswer:
                return reply("未收到完整的文字回答。本轮未加入上下文，未重试。可拆成更短的问题再发。","unknown","gateway_model")
            except UnverifiedAction:
                return reply("模型只能回答文字。没有工具回执，未执行或安排操作。","denied","gateway_model")
            except (Unavailable,TimeoutError,OSError):
                return reply("网关本地模型未应答。请检查模型是否已启动、端口及密钥配置。仍可基础问答。未重试，未转发其他服务。","unknown","gateway_model")
        ws = self.g.link.socket
        _, caps = await self.computer(peer)
        if not valid() or ws is not self.g.link.socket or data["windows"] != self.ticket(caps,data["view"]):
            return reply("电脑连接、配对或授权已变化，未转发。","denied")
        literal = bian_dialogue.rule(text,[])
        if literal is not None:
            return reply(literal,"replied","gateway")
        if self.software:
            result = await self.g.link.call(None,"software_chat",epoch=caps["epoch"],
                                            event=data["id"],text=text)
        else:
            result = await self.g.link.call(self.g.alias,"owner_chat",peer_session=peer.session,
                                            epoch=caps["epoch"],event=data["id"],text=text)
        if (valid() and ws is self.g.link.socket and result.get("epoch")==caps["epoch"]
                and isinstance(result.get("answer"),str) and 0 < len(result["answer"]) <= 180):
            return reply(result["answer"],"replied","windows_model")
        return reply("电脑未确认结果，不重试，也不切换模型。","unknown","windows_model")


if __name__=="__main__":
    main()
