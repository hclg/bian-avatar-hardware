"""Unified Tool Registry, L1/L2/L3 Permission Engine, and Plugin Adapters for Bian Agent Harness.

Follows the Codex / Orca agent-harness paradigm:
- Unified tool declarations (OpenAI function-calling schema) across Built-in, Orca CLI,
  Allowlisted CLI, Skill Loader (SKILL.md), MCP Client (stdio/HTTP JSON-RPC 2.0), and
  Remote Power / Wake-on-LAN extension interfaces.
- Strict 3-tier permission gating:
    * L1 (read_only): direct execution, no side effects.
    * L2 (allowlisted): controlled allowlist execution with validation and audit logging.
    * L3 (confirm_required): high-risk write/power/external operations; NEVER executes
      directly without an explicit owner confirmation code.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import sys
import time
from typing import Any, Awaitable, Callable
from urllib.parse import urlsplit

import aiohttp

BEIJING_TZ = timezone(timedelta(hours=8))

TIER_L1 = "L1"  # Read-only direct pass-through
TIER_L2 = "L2"  # Controlled allowlist with audit
TIER_L3 = "L3"  # High-risk write/power; explicit confirmation required
VALID_TIERS = {TIER_L1, TIER_L2, TIER_L3}

MAX_TOOL_OUTPUT_CHARS = 6000
DEFAULT_CMD_TIMEOUT = 15.0
CONFIRM_TTL_SECONDS = 300


def _truncate(text: str, limit: int = MAX_TOOL_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 32] + f"\n...[truncated {len(text) - limit + 32} chars]"


def _safe_json(data: Any, limit: int = MAX_TOOL_OUTPUT_CHARS) -> str:
    return _truncate(json.dumps(data, ensure_ascii=False), limit)


@dataclass
class ToolContext:
    """Execution context passed to every tool invocation."""

    session_id: str
    store: Any  # SessionStore instance
    deadline: float
    confirmed: bool = False
    confirmation_id: str | None = None


@dataclass
class ToolSpec:
    """Unified tool registration entry."""

    name: str
    description: str
    parameters: dict[str, Any]
    tier: str
    source: str  # builtin | orca | cli | skill | mcp | wol
    handler: Callable[[dict[str, Any], ToolContext], Awaitable[dict[str, Any]]]

    def openai_schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": f"[{self.tier}/{self.source}] {self.description}",
                "parameters": self.parameters,
            },
        }

    def metadata(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "tier": self.tier,
            "source": self.source,
            "parameters": self.parameters,
        }


class ToolRegistry:
    """Central registry enforcing L1/L2/L3 permission boundaries and audit logging."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}
        self.audit_log: list[dict[str, Any]] = []

    def register(self, spec: ToolSpec) -> None:
        if spec.tier not in VALID_TIERS:
            raise ValueError(f"invalid tool tier: {spec.tier}")
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", spec.name):
            raise ValueError(f"invalid tool name: {spec.name}")
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def list_specs(self) -> list[ToolSpec]:
        return [self._tools[k] for k in sorted(self._tools)]

    def openai_tools(self) -> list[dict[str, Any]]:
        return [spec.openai_schema() for spec in self.list_specs()]

    def metadata(self) -> list[dict[str, Any]]:
        return [spec.metadata() for spec in self.list_specs()]

    def _record_audit(self, entry: dict[str, Any]) -> None:
        self.audit_log.append(entry)
        if len(self.audit_log) > 200:
            del self.audit_log[:-200]

    async def execute(
        self,
        name: str,
        arguments: dict[str, Any],
        ctx: ToolContext,
    ) -> dict[str, Any]:
        spec = self._tools.get(name)
        if spec is None:
            return {"ok": False, "error": "unknown_tool", "tool": name}

        if not isinstance(arguments, dict):
            return {"ok": False, "error": "invalid_arguments", "tool": name}

        started = time.monotonic()

        # L3 permission gate: require explicit owner confirmation before execution.
        if spec.tier == TIER_L3 and not ctx.confirmed:
            code = ctx.store.create_confirmation(
                session_id=ctx.session_id,
                tool=spec.name,
                arguments=arguments,
                ttl=CONFIRM_TTL_SECONDS,
            )
            entry = {
                "at": int(time.time()),
                "session": ctx.session_id,
                "tool": spec.name,
                "tier": spec.tier,
                "status": "pending_confirmation",
                "code": code,
            }
            self._record_audit(entry)
            return {
                "ok": False,
                "status": "pending_confirmation",
                "tier": TIER_L3,
                "tool": spec.name,
                "confirmation_code": code,
                "expires_in_seconds": CONFIRM_TTL_SECONDS,
                "message": (
                    f"该操作 [{spec.name}] 属于 L3 高风险操作，已暂停执行。"
                    f"请明确回复「确认执行 {code}」以放行，或回复「取消执行 {code}」取消。"
                ),
            }

        try:
            remaining = max(1.0, ctx.deadline - time.monotonic())
            async with asyncio.timeout(remaining):
                result = await spec.handler(arguments, ctx)
            if not isinstance(result, dict):
                result = {"ok": True, "result": result}
            result.setdefault("ok", True)
            result.setdefault("tier", spec.tier)
            result.setdefault("source", spec.source)
            elapsed_ms = round((time.monotonic() - started) * 1000)
            self._record_audit(
                {
                    "at": int(time.time()),
                    "session": ctx.session_id,
                    "tool": spec.name,
                    "tier": spec.tier,
                    "status": "ok" if result.get("ok") else "error",
                    "elapsed_ms": elapsed_ms,
                    "confirmed": ctx.confirmed,
                }
            )
            return result
        except TimeoutError:
            self._record_audit(
                {
                    "at": int(time.time()),
                    "session": ctx.session_id,
                    "tool": spec.name,
                    "tier": spec.tier,
                    "status": "timeout",
                }
            )
            return {"ok": False, "error": "tool_timeout", "tool": spec.name}
        except Exception as exc:
            self._record_audit(
                {
                    "at": int(time.time()),
                    "session": ctx.session_id,
                    "tool": spec.name,
                    "tier": spec.tier,
                    "status": "exception",
                    "error": type(exc).__name__,
                }
            )
            return {
                "ok": False,
                "error": f"{type(exc).__name__}: {str(exc)[:200]}",
                "tool": spec.name,
            }


# ---------------------------------------------------------------------------
# Subprocess helper (strict exec, never shell=True)
# ---------------------------------------------------------------------------

async def run_exec(
    argv: list[str],
    *,
    timeout: float = DEFAULT_CMD_TIMEOUT,
    cwd: str | None = None,
    env_extra: dict[str, str] | None = None,
) -> tuple[int, str, str]:
    """Run an executable directly with no shell interpolation."""
    if not argv or not isinstance(argv[0], str):
        raise ValueError("empty argv")
    env = os.environ.copy()
    env.setdefault("PYTHONUTF8", "1")
    if env_extra:
        env.update(env_extra)
    proc = await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=cwd,
        env=env,
    )
    try:
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        stdout = stdout_b.decode("utf-8", errors="replace")
        stderr = stderr_b.decode("utf-8", errors="replace")
        return proc.returncode or 0, stdout, stderr
    except TimeoutError:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
        raise
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


# ---------------------------------------------------------------------------
# Built-in Orca Native Plugin (L1 read-only + L2 allowlisted long-session control)
# ---------------------------------------------------------------------------

def resolve_orca_binary(configured: str | None = None) -> str | None:
    """Resolve the local Orca CLI executable without shelling out."""
    candidates: list[str] = []
    if configured:
        candidates.append(configured)
    env_cmd = os.environ.get("ORCA_CLI_COMMAND")
    if env_cmd:
        candidates.append(env_cmd)
    if sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            candidates.append(
                str(Path(local_app) / "Programs" / "Orca" / "resources" / "bin" / "orca.exe")
            )
    for name in ("orca.exe", "orca"):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    for item in candidates:
        p = Path(item)
        if p.is_file():
            return str(p)
    return None


class OrcaPlugin:
    """Native Orca CLI bridge for bot inspection, worktree ps, and persistent session control."""

    def __init__(
        self,
        binary: str | None = None,
        *,
        runner: Callable[..., Awaitable[tuple[int, str, str]]] = run_exec,
        timeout: float = 12.0,
    ) -> None:
        self.binary = resolve_orca_binary(binary)
        self._runner = runner
        self.timeout = timeout

    @property
    def available(self) -> bool:
        return bool(self.binary)

    async def _call_json(self, args: list[str], *, timeout: float | None = None) -> dict[str, Any]:
        if not self.binary:
            return {"ok": False, "error": "orca_cli_not_found"}
        cmd = [self.binary, *args, "--json"]
        code, stdout, stderr = await self._runner(cmd, timeout=timeout or self.timeout)
        text = stdout.strip()
        if not text:
            return {
                "ok": False,
                "exit_code": code,
                "error": (stderr.strip() or "empty_orca_output")[:300],
            }
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            return {
                "ok": code == 0,
                "exit_code": code,
                "raw": _truncate(text, 2000),
                "stderr": stderr.strip()[:300] if stderr.strip() else "",
            }
        if isinstance(payload, dict) and payload.get("ok") is False:
            return {
                "ok": False,
                "exit_code": code,
                "error": payload.get("error") or stderr.strip()[:300],
            }
        return {"ok": True, "data": payload.get("result", payload)}

    def register_all(self, registry: ToolRegistry) -> None:
        registry.register(
            ToolSpec(
                name="orca_bot_list",
                description="列出本机当前所有 Orca Bot（名称、职责、状态、会话数）。只读查询。",
                parameters={"type": "object", "properties": {}, "required": []},
                tier=TIER_L1,
                source="orca",
                handler=self.bot_list,
            )
        )
        registry.register(
            ToolSpec(
                name="orca_bot_chats",
                description="列出指定 Orca Bot 的会话列表与最近活动，用于查找可续接的固定长会话。",
                parameters={
                    "type": "object",
                    "properties": {
                        "bot": {"type": "string", "description": "Bot 名称（可选，如 'bian-avatar 管家'）"},
                        "include_closed": {"type": "boolean", "description": "是否包含已关闭会话，默认 false"},
                    },
                    "required": [],
                },
                tier=TIER_L1,
                source="orca",
                handler=self.bot_chats,
            )
        )
        registry.register(
            ToolSpec(
                name="orca_bot_items",
                description="查看 Orca Bot 的待办事项/交付项列表。若不指定 bot 则汇总所有 Bot 的进行中事项。",
                parameters={
                    "type": "object",
                    "properties": {
                        "bot": {"type": "string", "description": "指定 Bot 名称（可选）"},
                        "include_all": {"type": "boolean", "description": "是否包含已关闭事项，默认 false"},
                        "limit": {"type": "integer", "description": "最多返回条数，默认 10"},
                    },
                    "required": [],
                },
                tier=TIER_L1,
                source="orca",
                handler=self.bot_items,
            )
        )
        registry.register(
            ToolSpec(
                name="orca_agent_list",
                description="列出当前 Orca 中活跃或最近的 Agent 会话（含 orca_session_id、标题、状态、工作区）。",
                parameters={"type": "object", "properties": {}, "required": []},
                tier=TIER_L1,
                source="orca",
                handler=self.agent_list,
            )
        )
        registry.register(
            ToolSpec(
                name="orca_agent_read",
                description="读取指定 Orca Agent 会话的近期对话内容（只读，不启动新会话）。支持传入 session_id 或已固定的别名。",
                parameters={
                    "type": "object",
                    "properties": {
                        "session_id": {
                            "type": "string",
                            "description": "orca_session_id:<uuid> 或已固定/匹配的 Bot/会话名称",
                        },
                        "limit": {"type": "integer", "description": "读取最新条目数（1-30，默认 6）"},
                    },
                    "required": ["session_id"],
                },
                tier=TIER_L1,
                source="orca",
                handler=self.agent_read,
            )
        )
        registry.register(
            ToolSpec(
                name="orca_worktree_ps",
                description="查看本机 Orca 所有工作区（worktree）的状态、分支及运行中的 Agent。",
                parameters={"type": "object", "properties": {}, "required": []},
                tier=TIER_L1,
                source="orca",
                handler=self.worktree_ps,
            )
        )
        registry.register(
            ToolSpec(
                name="orca_agent_send",
                description=(
                    "向已有的固定 Orca Agent 长会话发送指令并保持上下文续接；"
                    "可选择等待回复并读回最新结果。支持传入 orca_session_id 或 Bot/会话别名。"
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "target": {
                            "type": "string",
                            "description": "orca_session_id:<uuid> 或 Bot/会话名称（如 'bian-avatar 管家'）",
                        },
                        "message": {"type": "string", "description": "要发送给该会话的消息正文"},
                        "wait_reply": {
                            "type": "boolean",
                            "description": "是否等待本轮完成并读回回复（默认 false，耗时任务建议 false 后再用 orca_agent_read 查询）",
                        },
                        "wait_timeout": {
                            "type": "integer",
                            "description": "等待秒数（3-20，默认 12）",
                        },
                        "alias": {
                            "type": "string",
                            "description": "可选，将解析出的会话固定保存到此别名，便于后续续聊",
                        },
                    },
                    "required": ["target", "message"],
                },
                tier=TIER_L2,
                source="orca",
                handler=self.agent_send,
            )
        )
        registry.register(
            ToolSpec(
                name="orca_orchestration_send",
                description="通过 Orca 邮件机制向指定 Bot 派发问题或交接任务（L2 受控白名单）。",
                parameters={
                    "type": "object",
                    "properties": {
                        "bot": {"type": "string", "description": "目标 Bot 名称"},
                        "subject": {"type": "string", "description": "简短主题"},
                        "body": {"type": "string", "description": "消息内容"},
                        "mail_type": {
                            "type": "string",
                            "enum": ["question", "status", "handoff"],
                            "description": "消息类型，默认 question",
                        },
                    },
                    "required": ["bot", "subject", "body"],
                },
                tier=TIER_L2,
                source="orca",
                handler=self.orchestration_send,
            )
        )

    async def bot_list(self, args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        res = await self._call_json(["bot", "list"])
        if not res.get("ok"):
            return res
        bots = res["data"].get("bots", []) if isinstance(res["data"], dict) else []
        compact = [
            {
                "id": b.get("id"),
                "name": b.get("name"),
                "agent": b.get("agent"),
                "paused": b.get("paused", False),
                "specialty": (b.get("specialty") or "")[:120],
                "chats": b.get("chats"),
            }
            for b in bots
        ]
        return {"ok": True, "count": len(compact), "bots": compact}

    async def bot_chats(self, args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        cmd = ["bot", "chats"]
        bot = (args.get("bot") or "").strip()
        if bot:
            cmd.extend(["--bot", bot])
        if args.get("include_closed"):
            cmd.append("--all")
        res = await self._call_json(cmd)
        if not res.get("ok"):
            return res
        return {"ok": True, "bot": bot or "default", "result": res["data"]}

    async def bot_items(self, args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        bot = (args.get("bot") or "").strip()
        limit = max(1, min(int(args.get("limit") or 10), 30))
        include_all = bool(args.get("include_all"))

        async def fetch_for(bot_name: str) -> dict[str, Any]:
            cmd = ["bot", "item", "list", "--bot", bot_name, "--limit", str(limit)]
            if include_all:
                cmd.append("--all")
            return await self._call_json(cmd)

        if bot:
            res = await fetch_for(bot)
            if not res.get("ok"):
                return res
            return {"ok": True, "bot": bot, "items": res["data"]}

        bots_res = await self.bot_list({}, ctx)
        if not bots_res.get("ok"):
            return bots_res
        summary: list[dict[str, Any]] = []
        for b in bots_res.get("bots", [])[:8]:
            name = b.get("name")
            if not name:
                continue
            r = await fetch_for(name)
            items = []
            if r.get("ok") and isinstance(r.get("data"), dict):
                items = r["data"].get("items") or r["data"].get("rows") or []
            summary.append({"bot": name, "ok": r.get("ok"), "count": len(items), "items": items[:5]})
        return {"ok": True, "bots": summary}

    async def agent_list(self, args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        res = await self._call_json(["agent", "list"])
        if not res.get("ok"):
            return res
        agents = res["data"].get("agents", []) if isinstance(res["data"], dict) else []
        compact = [
            {
                "orca_session_id": f"orca_session_id:{a['orcaSessionId']}" if a.get("orcaSessionId") else None,
                "agent": a.get("agent"),
                "state": a.get("state"),
                "title": (a.get("title") or "")[:100],
                "workspace": a.get("workspace"),
                "repo": a.get("repo"),
                "updatedAt": a.get("updatedAt"),
            }
            for a in agents[:25]
        ]
        return {"ok": True, "count": len(compact), "agents": compact}

    async def _resolve_session_id(self, target: str, ctx: ToolContext) -> str | None:
        raw = target.strip()
        if not raw:
            return None
        if raw.startswith("orca_session_id:"):
            return raw
        if re.fullmatch(r"[0-9a-fA-F-]{36}", raw):
            return f"orca_session_id:{raw}"

        # 1. Check pinned session aliases in persistent store
        pinned = ctx.store.get_pinned_session(raw)
        if pinned:
            return pinned

        # 2. Match against worktree ps (which includes bot home chat agents) and agent list
        ps = await self._call_json(["worktree", "ps"])
        if ps.get("ok") and isinstance(ps.get("data"), dict):
            worktrees = ps["data"].get("worktrees", [])
            for wt in worktrees:
                wt_bot = (wt.get("bot") or "").strip()
                wt_name = (wt.get("displayName") or "").strip()
                for ag in wt.get("agents") or []:
                    addr = ag.get("address") or (
                        f"orca_session_id:{ag['orcaSessionId']}" if ag.get("orcaSessionId") else None
                    )
                    cname = (ag.get("conversationName") or "").strip()
                    if addr and (
                        raw == wt_bot
                        or raw == cname
                        or raw == wt_name
                        or raw.lower() in wt_bot.lower()
                        or raw.lower() in cname.lower()
                    ):
                        ctx.store.pin_session(raw, addr, label=wt_bot or cname or raw)
                        return addr

        al = await self.agent_list({}, ctx)
        if al.get("ok"):
            for ag in al.get("agents", []):
                sid = ag.get("orca_session_id")
                title = ag.get("title") or ""
                ws = ag.get("workspace") or ""
                if sid and (raw.lower() in title.lower() or raw.lower() in ws.lower()):
                    ctx.store.pin_session(raw, sid, label=title or ws or raw)
                    return sid
        return None

    async def agent_read(self, args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        target = (args.get("session_id") or "").strip()
        resolved = await self._resolve_session_id(target, ctx)
        if not resolved:
            return {"ok": False, "error": "session_not_found", "target": target}
        limit = max(1, min(int(args.get("limit") or 6), 30))
        res = await self._call_json(["agent", "read", resolved, "--limit", str(limit)])
        if not res.get("ok"):
            return res
        return {"ok": True, "session_id": resolved, "transcript": res["data"]}

    async def worktree_ps(self, args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        res = await self._call_json(["worktree", "ps"])
        if not res.get("ok"):
            return res
        worktrees = res["data"].get("worktrees", []) if isinstance(res["data"], dict) else []
        compact = []
        for wt in worktrees[:20]:
            agents = [
                {
                    "address": a.get("address"),
                    "state": a.get("state"),
                    "agentType": a.get("agentType"),
                    "name": a.get("conversationName") or a.get("displayName") or a.get("taskTitle"),
                }
                for a in (wt.get("agents") or [])[:5]
            ]
            compact.append(
                {
                    "kind": wt.get("workspaceKind"),
                    "repo": wt.get("repo"),
                    "displayName": wt.get("displayName"),
                    "branch": wt.get("branch"),
                    "bot": wt.get("bot"),
                    "status": wt.get("status"),
                    "workspaceStatus": wt.get("workspaceStatus"),
                    "agents": agents,
                }
            )
        return {"ok": True, "count": len(compact), "worktrees": compact}

    async def agent_send(self, args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        target = (args.get("target") or "").strip()
        message = (args.get("message") or "").strip()
        if not target or not message:
            return {"ok": False, "error": "target_and_message_required"}
        if len(message) > 2000:
            return {"ok": False, "error": "message_too_long"}

        resolved = await self._resolve_session_id(target, ctx)
        if not resolved:
            return {"ok": False, "error": "session_not_found", "target": target}

        alias = (args.get("alias") or "").strip() or target
        ctx.store.pin_session(alias, resolved, label=target)

        send_res = await self._call_json(["agent", "send", resolved, message])
        if not send_res.get("ok"):
            return send_res

        data = send_res.get("data") if isinstance(send_res.get("data"), dict) else {}
        request_id = data.get("requestId") or data.get("request_id")
        out: dict[str, Any] = {
            "ok": True,
            "session_id": resolved,
            "pinned_alias": alias,
            "request_id": request_id,
            "send_result": data,
        }

        if args.get("wait_reply") and request_id:
            wait_sec = max(3, min(int(args.get("wait_timeout") or 12), 20))
            wait_res = await self._call_json(
                ["agent", "wait", str(request_id), "--timeout", str(wait_sec)],
                timeout=float(wait_sec) + 4.0,
            )
            out["wait_result"] = wait_res
            if wait_res.get("ok"):
                read_res = await self._call_json(["agent", "read", resolved, "--limit", "4"])
                out["recent_messages"] = read_res.get("data") if read_res.get("ok") else None
        return out

    async def orchestration_send(self, args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        bot = (args.get("bot") or "").strip()
        subject = (args.get("subject") or "").strip()[:120]
        body = (args.get("body") or "").strip()[:2000]
        mail_type = args.get("mail_type") or "question"
        if mail_type not in ("question", "status", "handoff"):
            return {"ok": False, "error": "invalid_mail_type"}
        if not bot or not subject or not body:
            return {"ok": False, "error": "bot_subject_body_required"}
        return await self._call_json(
            [
                "orchestration",
                "send",
                "--to",
                f"bot:{bot}",
                "--type",
                mail_type,
                "--subject",
                subject,
                "--body",
                body,
            ]
        )


# ---------------------------------------------------------------------------
# Built-in Utility Tools (L1)
# ---------------------------------------------------------------------------

def register_builtin_tools(registry: ToolRegistry, harness_info: Callable[[], dict[str, Any]]) -> None:
    async def system_time(_args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
        now = datetime.now(BEIJING_TZ)
        weekday = "一二三四五六日"[now.weekday()]
        return {
            "ok": True,
            "beijing_iso": now.isoformat(timespec="seconds"),
            "beijing_text": f"{now.year}年{now.month}月{now.day}日 星期{weekday} {now.hour:02d}:{now.minute:02d}:{now.second:02d}",
            "unix": int(now.timestamp()),
        }

    async def harness_capabilities(_args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        info = harness_info()
        info["pinned_orca_sessions"] = ctx.store.list_pinned_sessions()
        return {"ok": True, **info}

    registry.register(
        ToolSpec(
            name="system_time",
            description="获取当前精确北京时间与星期。",
            parameters={"type": "object", "properties": {}, "required": []},
            tier=TIER_L1,
            source="builtin",
            handler=system_time,
        )
    )
    registry.register(
        ToolSpec(
            name="harness_capabilities",
            description="查看彼岸 Agent Harness 当前已加载的能力、工具分级（L1/L2/L3）、已接入插件/Skill/MCP 及已固定的 Orca 长会话。",
            parameters={"type": "object", "properties": {}, "required": []},
            tier=TIER_L1,
            source="builtin",
            handler=harness_capabilities,
        )
    )


# ---------------------------------------------------------------------------
# Declarative Allowlisted CLI Plugin Adapter
# ---------------------------------------------------------------------------

class CLIToolAdapter:
    """Loads allowlisted CLI tools from harness.toml [[cli_tools]]. No shell=True ever."""

    def __init__(
        self,
        entries: list[dict[str, Any]] | None = None,
        *,
        runner: Callable[..., Awaitable[tuple[int, str, str]]] = run_exec,
    ) -> None:
        self.entries = entries or []
        self._runner = runner

    def register_all(self, registry: ToolRegistry) -> int:
        count = 0
        for item in self.entries:
            name = str(item.get("name", "")).strip()
            command = item.get("command")
            if not name or not isinstance(command, list) or not command or not all(isinstance(x, str) for x in command):
                raise ValueError(f"invalid cli_tool entry: {name or '<unnamed>'}")
            tier = str(item.get("tier", TIER_L2)).upper()
            if tier not in VALID_TIERS:
                raise ValueError(f"invalid cli_tool tier for {name}: {tier}")
            desc = str(item.get("description") or f"Run allowlisted CLI tool {name}")
            allowed_flags = set(item.get("allowed_args") or [])
            timeout = float(item.get("timeout", 10.0))
            cwd = item.get("cwd")

            async def _make_handler(
                args: dict[str, Any],
                _ctx: ToolContext,
                _base: list[str] = list(command),
                _allowed: set[str] = allowed_flags,
                _timeout: float = timeout,
                _cwd: str | None = cwd,
            ) -> dict[str, Any]:
                extra = args.get("extra_args") or []
                if not isinstance(extra, list) or not all(isinstance(x, str) for x in extra):
                    return {"ok": False, "error": "extra_args_must_be_string_list"}
                if extra and not _allowed:
                    return {"ok": False, "error": "extra_args_not_permitted"}
                for token in extra:
                    if token not in _allowed:
                        return {"ok": False, "error": f"arg_not_in_allowlist: {token}"}
                code, out, err = await self._runner([*_base, *extra], timeout=_timeout, cwd=_cwd)
                return {
                    "ok": code == 0,
                    "exit_code": code,
                    "stdout": _truncate(out.strip(), 3500),
                    "stderr": _truncate(err.strip(), 800) if err.strip() else "",
                }

            registry.register(
                ToolSpec(
                    name=f"cli_{name}" if not name.startswith("cli_") else name,
                    description=desc,
                    parameters={
                        "type": "object",
                        "properties": {
                            "extra_args": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": f"可选白名单参数：{sorted(allowed_flags)}" if allowed_flags else "无额外参数",
                            }
                        },
                        "required": [],
                    },
                    tier=tier,
                    source="cli",
                    handler=_make_handler,
                )
            )
            count += 1
        return count


# ---------------------------------------------------------------------------
# Skill Loader (Codex / Antigravity / Orca SKILL.md Progressive Disclosure)
# ---------------------------------------------------------------------------

@dataclass
class SkillEntry:
    name: str
    description: str
    path: Path
    body: str


def _parse_skill_md(path: Path) -> SkillEntry | None:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    name = path.parent.name
    description = ""
    body = text
    m = re.match(r"^---\s*\r?\n(.*?)\r?\n---\s*\r?\n(.*)$", text, re.S)
    if m:
        front, body = m.group(1), m.group(2)
        for line in front.splitlines():
            kv = line.split(":", 1)
            if len(kv) == 2:
                k, v = kv[0].strip().lower(), kv[1].strip().strip("'\"")
                if k == "name" and v:
                    name = v
                elif k == "description" and v:
                    description = v
    return SkillEntry(name=name, description=description or f"Skill {name}", path=path, body=body.strip())


class SkillLoader:
    """Discovers SKILL.md definitions from configured directories and exposes L1 read tools."""

    def __init__(self, directories: list[str | Path] | None = None) -> None:
        self.directories = [Path(d) for d in (directories or [])]
        self.skills: dict[str, SkillEntry] = {}
        self.reload()

    def reload(self) -> int:
        found: dict[str, SkillEntry] = {}
        for root in self.directories:
            if not root.exists() or not root.is_dir():
                continue
            for skill_file in sorted(root.rglob("SKILL.md")):
                entry = _parse_skill_md(skill_file)
                if entry and entry.name not in found:
                    found[entry.name] = entry
        self.skills = found
        return len(self.skills)

    def prompt_summary(self) -> str:
        if not self.skills:
            return ""
        lines = ["可用 Skills（可通过 skill_read 读取详细指令）："]
        for s in self.skills.values():
            lines.append(f"- {s.name}: {s.description[:140]}")
        return "\n".join(lines)

    def register_all(self, registry: ToolRegistry) -> None:
        async def skill_list(_args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
            return {
                "ok": True,
                "count": len(self.skills),
                "skills": [
                    {"name": s.name, "description": s.description, "path": str(s.path)}
                    for s in self.skills.values()
                ],
            }

        async def skill_read(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
            name = (args.get("name") or "").strip()
            entry = self.skills.get(name)
            if not entry:
                return {"ok": False, "error": "skill_not_found", "available": sorted(self.skills)}
            return {
                "ok": True,
                "name": entry.name,
                "description": entry.description,
                "content": _truncate(entry.body, 4000),
            }

        registry.register(
            ToolSpec(
                name="skill_list",
                description="列出当前 Bian Agent Harness 已加载的所有 Skill。",
                parameters={"type": "object", "properties": {}, "required": []},
                tier=TIER_L1,
                source="skill",
                handler=skill_list,
            )
        )
        registry.register(
            ToolSpec(
                name="skill_read",
                description="读取指定 Skill 的详细操作指南（SKILL.md）。",
                parameters={
                    "type": "object",
                    "properties": {"name": {"type": "string", "description": "Skill 名称"}},
                    "required": ["name"],
                },
                tier=TIER_L1,
                source="skill",
                handler=skill_read,
            )
        )


# ---------------------------------------------------------------------------
# MCP Client Interface (JSON-RPC 2.0 over HTTP or stdio)
# ---------------------------------------------------------------------------

@dataclass
class MCPServerConfig:
    name: str
    transport: str  # "http" | "stdio"
    url: str = ""
    command: list[str] = field(default_factory=list)
    tier: str = TIER_L2
    key_env: str = ""
    timeout: float = 12.0


class MCPClient:
    """Minimal standard JSON-RPC 2.0 MCP client supporting HTTP and stdio transports."""

    def __init__(self, config: MCPServerConfig) -> None:
        if config.transport not in ("http", "stdio"):
            raise ValueError(f"unsupported MCP transport: {config.transport}")
        if config.tier not in VALID_TIERS:
            raise ValueError(f"invalid MCP tier: {config.tier}")
        if config.transport == "http":
            parsed = urlsplit(config.url)
            if parsed.scheme not in ("http", "https") or not parsed.hostname:
                raise ValueError(f"invalid MCP URL for {config.name}")
        elif not config.command:
            raise ValueError(f"missing MCP stdio command for {config.name}")
        self.cfg = config
        self._rpc_id = 0
        self.discovered_tools: list[dict[str, Any]] = []
        self.last_error: str | None = None

    def _next_id(self) -> int:
        self._rpc_id += 1
        return self._rpc_id

    async def rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": method,
            "params": params or {},
        }
        if self.cfg.transport == "http":
            return await self._rpc_http(payload)
        return await self._rpc_stdio(payload)

    async def _rpc_http(self, payload: dict[str, Any]) -> dict[str, Any]:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.cfg.key_env and os.environ.get(self.cfg.key_env):
            headers["Authorization"] = "Bearer " + os.environ[self.cfg.key_env]
        timeout = aiohttp.ClientTimeout(total=self.cfg.timeout)
        async with aiohttp.ClientSession(trust_env=False, timeout=timeout) as session:
            async with session.post(self.cfg.url, json=payload, headers=headers, allow_redirects=False) as resp:
                if resp.status != 200:
                    raise RuntimeError(f"MCP HTTP {resp.status}")
                data = await resp.json()
        if "error" in data and data["error"] is not None:
            raise RuntimeError(f"MCP RPC error: {data['error']}")
        return data.get("result", {})

    async def _rpc_stdio(self, payload: dict[str, Any]) -> dict[str, Any]:
        proc = await asyncio.create_subprocess_exec(
            *self.cfg.command,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            init_msg = json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 0,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {},
                        "clientInfo": {"name": "bian-agent-harness", "version": "1.0"},
                    },
                }
            )
            call_msg = json.dumps(payload)
            raw_in = (init_msg + "\n" + call_msg + "\n").encode("utf-8")
            stdout_b, _ = await asyncio.wait_for(proc.communicate(raw_in), timeout=self.cfg.timeout)
            target_id = payload["id"]
            for line in stdout_b.decode("utf-8", errors="replace").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if msg.get("id") == target_id:
                    if "error" in msg and msg["error"] is not None:
                        raise RuntimeError(f"MCP RPC error: {msg['error']}")
                    return msg.get("result", {})
            raise RuntimeError("MCP stdio returned no matching response")
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()

    async def discover(self) -> list[dict[str, Any]]:
        try:
            result = await self.rpc("tools/list", {})
            tools = result.get("tools", []) if isinstance(result, dict) else []
            self.discovered_tools = [t for t in tools if isinstance(t, dict) and t.get("name")]
            self.last_error = None
            return self.discovered_tools
        except Exception as exc:
            self.last_error = f"{type(exc).__name__}: {str(exc)[:160]}"
            return []

    async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        result = await self.rpc("tools/call", {"name": tool_name, "arguments": arguments})
        return {"ok": True, "server": self.cfg.name, "tool": tool_name, "result": result}


class MCPRegistry:
    """Manages configured MCP servers and bridges their tools into ToolRegistry."""

    def __init__(self, configs: list[dict[str, Any]] | None = None) -> None:
        self.clients: dict[str, MCPClient] = {}
        for raw in configs or []:
            if raw.get("enabled", True) is False:
                continue
            cfg = MCPServerConfig(
                name=str(raw["name"]),
                transport=str(raw.get("transport", "http")),
                url=str(raw.get("url", "")),
                command=list(raw.get("command") or []),
                tier=str(raw.get("tier", TIER_L2)).upper(),
                key_env=str(raw.get("key_env", "")),
                timeout=float(raw.get("timeout", 12.0)),
            )
            self.clients[cfg.name] = MCPClient(cfg)

    async def discover_and_register(self, registry: ToolRegistry) -> int:
        added = 0
        for server_name, client in self.clients.items():
            tools = await client.discover()
            for tool in tools:
                remote_name = str(tool["name"])
                safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", f"mcp_{server_name}_{remote_name}")[:64]
                schema = tool.get("inputSchema") or {"type": "object", "properties": {}, "required": []}

                async def _invoke(
                    args: dict[str, Any],
                    _ctx: ToolContext,
                    _client: MCPClient = client,
                    _remote: str = remote_name,
                ) -> dict[str, Any]:
                    return await _client.call_tool(_remote, args)

                registry.register(
                    ToolSpec(
                        name=safe_name,
                        description=str(tool.get("description") or f"MCP tool {server_name}/{remote_name}"),
                        parameters=schema,
                        tier=client.cfg.tier,
                        source="mcp",
                        handler=_invoke,
                    )
                )
                added += 1
        return added

    def register_meta_tools(self, registry: ToolRegistry) -> None:
        async def mcp_list_servers(_args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
            return {
                "ok": True,
                "servers": [
                    {
                        "name": name,
                        "transport": c.cfg.transport,
                        "tier": c.cfg.tier,
                        "tools_count": len(c.discovered_tools),
                        "last_error": c.last_error,
                    }
                    for name, c in self.clients.items()
                ],
            }

        registry.register(
            ToolSpec(
                name="mcp_list_servers",
                description="列出当前已配置的 MCP Server 状态与暴露工具数量。",
                parameters={"type": "object", "properties": {}, "required": []},
                tier=TIER_L1,
                source="mcp",
                handler=mcp_list_servers,
            )
        )


# ---------------------------------------------------------------------------
# Remote Power / Wake-on-LAN Extension Stub (Phase 2.2 Ready, L1 list + L3 actions)
# ---------------------------------------------------------------------------

def build_wol_magic_packet(mac: str) -> bytes:
    """Construct standard 102-byte Wake-on-LAN Magic Packet (6x 0xFF + 16x MAC)."""
    cleaned = re.sub(r"[:-]", "", mac.strip())
    if not re.fullmatch(r"[0-9a-fA-F]{12}", cleaned):
        raise ValueError("invalid MAC address")
    mac_bytes = bytes.fromhex(cleaned)
    return b"\xff" * 6 + mac_bytes * 16


class RemotePowerPlugin:
    """Phase 2.2 extension slot for Wake-on-LAN and remote power control (L3 gated)."""

    def __init__(self, hosts: list[dict[str, Any]] | None = None, *, enabled: bool = False) -> None:
        self.enabled = bool(enabled)
        self.hosts: dict[str, dict[str, Any]] = {}
        for h in hosts or []:
            name = str(h.get("name", "")).strip()
            if name:
                self.hosts[name] = {
                    "name": name,
                    "mac": str(h.get("mac", "")).strip(),
                    "broadcast": str(h.get("broadcast", "255.255.255.255")).strip(),
                    "port": int(h.get("port", 9)),
                    "description": str(h.get("description", "")).strip(),
                }

    def register_all(self, registry: ToolRegistry) -> None:
        registry.register(
            ToolSpec(
                name="wol_list_hosts",
                description="列出已登记支持远程唤醒（WoL）与电源管理的主机清单（Phase 2.2 扩展位）。",
                parameters={"type": "object", "properties": {}, "required": []},
                tier=TIER_L1,
                source="wol",
                handler=self.list_hosts,
            )
        )
        registry.register(
            ToolSpec(
                name="wol_wake_host",
                description="向已登记主机发送 Wake-on-LAN 魔术包以远程开机（L3 高风险，需明确确认）。",
                parameters={
                    "type": "object",
                    "properties": {
                        "host": {"type": "string", "description": "已登记主机名"},
                        "dry_run": {"type": "boolean", "description": "是否仅演练构包不实际发包，默认 false"},
                    },
                    "required": ["host"],
                },
                tier=TIER_L3,
                source="wol",
                handler=self.wake_host,
            )
        )
        registry.register(
            ToolSpec(
                name="remote_power_action",
                description="远程主机电源控制接口（休眠/重启/关机，Phase 2.2 预留桩，L3 高风险需明确确认）。",
                parameters={
                    "type": "object",
                    "properties": {
                        "host": {"type": "string", "description": "目标主机名"},
                        "action": {"type": "string", "enum": ["sleep", "reboot", "shutdown"]},
                    },
                    "required": ["host", "action"],
                },
                tier=TIER_L3,
                source="wol",
                handler=self.power_action,
            )
        )

    async def list_hosts(self, _args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
        return {
            "ok": True,
            "wol_enabled": self.enabled,
            "hosts": [
                {
                    "name": h["name"],
                    "broadcast": h["broadcast"],
                    "port": h["port"],
                    "description": h["description"],
                    "mac_configured": bool(h["mac"]),
                }
                for h in self.hosts.values()
            ],
        }

    async def wake_host(self, args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
        name = (args.get("host") or "").strip()
        host = self.hosts.get(name)
        if not host:
            return {"ok": False, "error": "host_not_registered", "registered": sorted(self.hosts)}
        packet = build_wol_magic_packet(host["mac"])
        if args.get("dry_run") or not self.enabled:
            return {
                "ok": True,
                "status": "stub_dry_run" if not self.enabled else "dry_run",
                "host": name,
                "packet_bytes": len(packet),
                "broadcast": host["broadcast"],
                "port": host["port"],
                "note": "WoL 实发未开启（Phase 2.2 启用 wol.enabled=true 后可实际广播）" if not self.enabled else "dry_run",
            }
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.sendto(packet, (host["broadcast"], host["port"]))
        return {
            "ok": True,
            "status": "sent",
            "host": name,
            "packet_bytes": len(packet),
            "broadcast": host["broadcast"],
            "port": host["port"],
        }

    async def power_action(self, args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
        host = (args.get("host") or "").strip()
        action = (args.get("action") or "").strip()
        return {
            "ok": False,
            "status": "not_implemented_phase_2_2",
            "host": host,
            "action": action,
            "message": "远程电源控制接口已预留（L3 审批门控已就绪），待 Phase 2.2 接入受控云端/主机执行通道后启用。",
        }
