"""Bian Independent Agent Harness (Codex / Orca paradigm).

Loopback-only OpenAI-compatible agent runtime (`http://127.0.0.1:18115/v1/chat/completions`):
- Multi-step OpenAI Tool Calling loop with bounded latency and step budget
- Persistent SQLite conversation sessions, pinned Orca session bindings, and L3 confirmations
- Unified Tool Registry (Built-in + Orca Native Plugin + Allowlisted CLI + Skills + MCP + WoL stub)
- Three-tier permission gating: L1 read-only / L2 allowlisted / L3 explicit confirmation
- Per-provider Beijing-day SQLite request budget ledger with primary + fallback routing
- Zero hardcoded credentials (reads upstream API keys solely from configured env vars)
"""

from __future__ import annotations

import argparse
import asyncio
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import sys
import time
import tomllib
from typing import Any
from urllib.parse import urlsplit

import aiohttp
from aiohttp import web

from bian_harness_tools import (
    CLIToolAdapter,
    MCPRegistry,
    OrcaPlugin,
    RemotePowerPlugin,
    SkillLoader,
    TIER_L1,
    TIER_L2,
    TIER_L3,
    ToolContext,
    ToolRegistry,
    _safe_json,
    register_builtin_tools,
)

BEIJING_TZ = timezone(timedelta(hours=8))
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 18115
DEFAULT_MODEL_ALIAS = "bian-harness"

CONFIRM_RE = re.compile(r"^\s*(确认执行|批准执行|同意执行|取消执行|拒绝执行)\s+([A-Za-z0-9]{6,12})\s*$")


def beijing_day(now: float | None = None) -> str:
    dt = datetime.fromtimestamp(now or time.time(), tz=BEIJING_TZ)
    return dt.strftime("%Y-%m-%d")


def validate_upstream_url(url: str) -> str:
    base = url.rstrip("/")
    parsed = urlsplit(base)
    if parsed.username or parsed.password or parsed.query or parsed.fragment or not parsed.hostname:
        raise ValueError(f"invalid upstream url: {url}")
    if parsed.scheme == "https":
        return base
    if parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "::1"):
        return base
    raise ValueError("upstream provider requires https (or loopback http for local/testing)")


# ---------------------------------------------------------------------------
# Persistent SQLite Store (Sessions + Pinned Orca Sessions + L3 Confirmations + Budget)
# ---------------------------------------------------------------------------

class SessionStore:
    """SQLite persistence for multi-turn context, pinned Orca sessions, L3 confirmations, and budget."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.db_path, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS harness_turns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                tools_json TEXT DEFAULT '',
                created_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_harness_turns_session
                ON harness_turns(session_id, id);

            CREATE TABLE IF NOT EXISTS pinned_sessions (
                alias TEXT PRIMARY KEY,
                orca_session_id TEXT NOT NULL,
                label TEXT DEFAULT '',
                updated_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS pending_confirmations (
                code TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                tool TEXT NOT NULL,
                arguments_json TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS harness_budget (
                day_bj TEXT NOT NULL,
                provider TEXT NOT NULL,
                calls INTEGER NOT NULL DEFAULT 0,
                prompt_tokens INTEGER NOT NULL DEFAULT 0,
                completion_tokens INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (day_bj, provider)
            );
            """
        )
        self.db.commit()

    def close(self) -> None:
        self.db.close()

    # -- Conversation history --

    def append_turn(
        self,
        session_id: str,
        user_text: str,
        assistant_text: str,
        tools_used: list[str] | None = None,
    ) -> None:
        now = time.time()
        tools_json = json.dumps(tools_used or [], ensure_ascii=False)
        with self.db:
            self.db.execute(
                "INSERT INTO harness_turns(session_id, role, content, tools_json, created_at) VALUES(?,?,?,?,?)",
                (session_id, "user", user_text, "", now),
            )
            self.db.execute(
                "INSERT INTO harness_turns(session_id, role, content, tools_json, created_at) VALUES(?,?,?,?,?)",
                (session_id, "assistant", assistant_text, tools_json, now),
            )
            # Keep bounded recent history per session (last 40 messages = 20 turns)
            self.db.execute(
                """
                DELETE FROM harness_turns
                WHERE session_id = ?
                  AND id NOT IN (
                      SELECT id FROM harness_turns WHERE session_id = ? ORDER BY id DESC LIMIT 40
                  )
                """,
                (session_id, session_id),
            )

    def recent_messages(self, session_id: str, max_turns: int = 8) -> list[dict[str, str]]:
        limit = max(2, max_turns * 2)
        rows = self.db.execute(
            """
            SELECT role, content FROM (
                SELECT id, role, content FROM harness_turns
                WHERE session_id = ?
                ORDER BY id DESC
                LIMIT ?
            ) ORDER BY id ASC
            """,
            (session_id, limit),
        ).fetchall()
        return [{"role": r[0], "content": r[1]} for r in rows]

    def list_sessions(self) -> list[dict[str, Any]]:
        rows = self.db.execute(
            """
            SELECT session_id, COUNT(*), MAX(created_at)
            FROM harness_turns
            GROUP BY session_id
            ORDER BY MAX(created_at) DESC
            LIMIT 50
            """
        ).fetchall()
        return [
            {"session_id": r[0], "messages": r[1], "last_activity": int(r[2])}
            for r in rows
        ]

    def session_count(self) -> int:
        row = self.db.execute("SELECT COUNT(DISTINCT session_id) FROM harness_turns").fetchone()
        return int(row[0]) if row else 0

    # -- Pinned Orca sessions --

    def pin_session(self, alias: str, orca_session_id: str, label: str = "") -> None:
        key = alias.strip().lower()
        if not key:
            return
        with self.db:
            self.db.execute(
                """
                INSERT INTO pinned_sessions(alias, orca_session_id, label, updated_at)
                VALUES(?, ?, ?, ?)
                ON CONFLICT(alias) DO UPDATE SET
                    orca_session_id=excluded.orca_session_id,
                    label=excluded.label,
                    updated_at=excluded.updated_at
                """,
                (key, orca_session_id, label or alias, time.time()),
            )

    def get_pinned_session(self, alias: str) -> str | None:
        row = self.db.execute(
            "SELECT orca_session_id FROM pinned_sessions WHERE alias = ?",
            (alias.strip().lower(),),
        ).fetchone()
        return row[0] if row else None

    def list_pinned_sessions(self) -> list[dict[str, Any]]:
        rows = self.db.execute(
            "SELECT alias, orca_session_id, label, updated_at FROM pinned_sessions ORDER BY updated_at DESC LIMIT 30"
        ).fetchall()
        return [
            {"alias": r[0], "orca_session_id": r[1], "label": r[2], "updated_at": int(r[3])}
            for r in rows
        ]

    # -- L3 Confirmations --

    def create_confirmation(
        self,
        *,
        session_id: str,
        tool: str,
        arguments: dict[str, Any],
        ttl: int = 300,
    ) -> str:
        code = secrets.token_hex(3).upper()  # 6 hex chars, easy to read/type/speak
        now = time.time()
        with self.db:
            self.db.execute(
                """
                INSERT INTO pending_confirmations(code, session_id, tool, arguments_json, status, created_at, expires_at)
                VALUES(?, ?, ?, ?, 'pending', ?, ?)
                """,
                (code, session_id, tool, json.dumps(arguments, ensure_ascii=False), now, now + ttl),
            )
        return code

    def consume_confirmation(self, code: str, *, session_id: str | None = None, approve: bool = True) -> dict[str, Any] | None:
        key = code.strip().upper()
        now = time.time()
        with self.db:
            row = self.db.execute(
                """
                SELECT code, session_id, tool, arguments_json, status, expires_at
                FROM pending_confirmations WHERE code = ?
                """,
                (key,),
            ).fetchone()
            if not row:
                return None
            if row[4] != "pending":
                return {"error": "already_resolved", "status": row[4]}
            if session_id and row[1] != session_id:
                return {"error": "session_mismatch"}
            if now > float(row[5]):
                self.db.execute(
                    "UPDATE pending_confirmations SET status = 'expired' WHERE code = ?", (key,)
                )
                return {"error": "expired"}
            new_status = "approved" if approve else "cancelled"
            self.db.execute(
                "UPDATE pending_confirmations SET status = ? WHERE code = ?", (new_status, key)
            )
            return {
                "code": row[0],
                "session_id": row[1],
                "tool": row[2],
                "arguments": json.loads(row[3]),
                "status": new_status,
            }

    # -- Daily Budget Ledger --

    def admit_budget(self, provider: str, daily_limit: int) -> bool:
        if daily_limit <= 0:
            return False
        day = beijing_day()
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO harness_budget(day_bj, provider, calls) VALUES(?, ?, 0)",
                (day, provider),
            )
            cur = self.db.execute(
                "UPDATE harness_budget SET calls = calls + 1 WHERE day_bj = ? AND provider = ? AND calls < ?",
                (day, provider, daily_limit),
            )
            return cur.rowcount == 1

    def record_tokens(self, provider: str, usage: dict[str, Any] | None) -> None:
        if not isinstance(usage, dict):
            return
        pt = int(usage.get("prompt_tokens") or 0)
        ct = int(usage.get("completion_tokens") or 0)
        if pt <= 0 and ct <= 0:
            return
        day = beijing_day()
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO harness_budget(day_bj, provider, calls) VALUES(?, ?, 0)",
                (day, provider),
            )
            self.db.execute(
                """
                UPDATE harness_budget
                SET prompt_tokens = prompt_tokens + ?, completion_tokens = completion_tokens + ?
                WHERE day_bj = ? AND provider = ?
                """,
                (pt, ct, day, provider),
            )

    def budget_summary(self, limits: dict[str, int]) -> dict[str, Any]:
        day = beijing_day()
        rows = self.db.execute(
            "SELECT provider, calls, prompt_tokens, completion_tokens FROM harness_budget WHERE day_bj = ?",
            (day,),
        ).fetchall()
        used = {r[0]: {"calls": r[1], "prompt_tokens": r[2], "completion_tokens": r[3]} for r in rows}
        out: dict[str, Any] = {"day_bj": day, "providers": {}}
        for name, limit in limits.items():
            u = used.get(name, {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0})
            out["providers"][name] = {**u, "daily_limit": limit}
        return out


# ---------------------------------------------------------------------------
# Upstream OpenAI-Compatible Provider Client
# ---------------------------------------------------------------------------

@dataclass
class ProviderSpec:
    name: str
    base_url: str
    model: str
    key_env: str = ""
    daily_limit: int = 200
    timeout: float = 18.0
    extra_body: dict[str, Any] = field(default_factory=dict)

    def api_key(self) -> str:
        if not self.key_env:
            return ""
        return os.environ.get(self.key_env, "").strip()

    def ready(self) -> bool:
        return not self.key_env or bool(self.api_key())


class UpstreamError(RuntimeError):
    pass


class BudgetExceeded(UpstreamError):
    pass


class ProviderRouter:
    """Routes OpenAI chat completion requests across primary and optional fallback backends."""

    def __init__(self, primary: ProviderSpec, fallback: ProviderSpec | None, store: SessionStore) -> None:
        self.primary = primary
        self.fallback = fallback
        self.store = store

    def providers(self) -> list[ProviderSpec]:
        items = [self.primary]
        if self.fallback:
            items.append(self.fallback)
        return items

    def limits(self) -> dict[str, int]:
        return {p.name: p.daily_limit for p in self.providers()}

    async def complete(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        max_tokens: int,
        temperature: float,
        deadline: float,
    ) -> tuple[dict[str, Any], str]:
        errors: list[str] = []
        for spec in self.providers():
            if not spec.ready():
                errors.append(f"{spec.name}:missing_key")
                continue
            if not self.store.admit_budget(spec.name, spec.daily_limit):
                errors.append(f"{spec.name}:budget_exceeded")
                continue

            remaining = deadline - time.monotonic()
            if remaining <= 1.0:
                raise UpstreamError("request_deadline_exceeded")

            payload: dict[str, Any] = {
                "model": spec.model,
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "stream": False,
            }
            if tools:
                payload["tools"] = tools
                payload["tool_choice"] = "auto"
            if spec.extra_body:
                payload.update(spec.extra_body)

            headers = {
                "Content-Type": "application/json",
                "User-Agent": "BianAgentHarness/1.0",
            }
            key = spec.api_key()
            if key:
                headers["Authorization"] = f"Bearer {key}"

            call_timeout = min(spec.timeout, max(2.0, remaining))
            try:
                async with aiohttp.ClientSession(
                    trust_env=False,
                    timeout=aiohttp.ClientTimeout(total=call_timeout),
                ) as client:
                    async with client.post(
                        spec.base_url + "/chat/completions",
                        json=payload,
                        headers=headers,
                        allow_redirects=False,
                    ) as resp:
                        if resp.status != 200:
                            body_preview = (await resp.text())[:160]
                            errors.append(f"{spec.name}:http_{resp.status}:{body_preview}")
                            continue
                        data = await resp.json()
                if not isinstance(data, dict) or not data.get("choices"):
                    errors.append(f"{spec.name}:empty_choices")
                    continue
                self.store.record_tokens(spec.name, data.get("usage"))
                return data, f"{spec.name}:{spec.model}"
            except (aiohttp.ClientError, TimeoutError, ValueError, OSError) as exc:
                errors.append(f"{spec.name}:{type(exc).__name__}")
                continue

        if errors and all(e.endswith(":budget_exceeded") for e in errors):
            raise BudgetExceeded("; ".join(errors))
        raise UpstreamError("; ".join(errors) or "no_provider_available")


# ---------------------------------------------------------------------------
# Bian Agent Harness Engine
# ---------------------------------------------------------------------------

BASE_SYSTEM_PROMPT = """你是「彼岸（Bian）」，运行在主人 Windows 本机的独立智能体中枢（Bian Agent Harness）。
你遵循 Codex / Orca 同范式的工具调用与安全架构，具备以下真实能力：
1. 自然语言对话与持续多轮上下文记忆（独立持久化于本机 SQLite）。
2. 原生 Orca 编排操控能力：
   - L1 只读直通：查询所有 Orca Bot（orca_bot_list）、Bot 会话与待办（orca_bot_chats / orca_bot_items）、活跃 Agent（orca_agent_list）、工作区状态（orca_worktree_ps）、读取指定会话上下文（orca_agent_read）。
   - L2 受控白名单：向已有的固定 Orca Agent 长会话续接发消息（orca_agent_send，自动固定别名保持长会话），或通过 Orca 邮件向 Bot 派发问题/交接（orca_orchestration_send）。
3. 统一工具扩展体系：支持声明式白名单 CLI 工具、SKILL.md 渐进式技能（skill_list / skill_read）、标准 MCP Server（mcp_list_servers 及动态工具）、以及 Phase 2.2 远程开关机 / Wake-on-LAN（wol_list_hosts / wol_wake_host / remote_power_action）。
4. 三档权限分级红线：
   - L1（只读查询）：直接调用并基于真实返回作答。
   - L2（受控白名单）：按参数校验执行并记入审计日志。
   - L3（高风险写/电源操作）：绝不擅自执行，工具会返回确认码，你必须把确认码原样告知主人，等主人回复「确认执行 <确认码>」后才放行。

回答规则：
- 用简洁、自然、准确的中文回答，重点清晰，避免空话与内部标签。
- 当主人询问 Orca Bot、工作区、任务、系统时间、当前能力或远程主机时，优先调用对应工具获取实时真实数据，绝不编造结果。
- 严禁声称已执行未调用过的操作；如果工具返回 pending_confirmation，请清晰告知操作内容与确认码。
- 控制篇幅适中，便于 Windows 桌面端阅读与语音朗读。"""


def build_provider_spec(name: str, raw: dict[str, Any]) -> ProviderSpec:
    url = validate_upstream_url(str(raw["url"]))
    model = str(raw["model"]).strip()
    if not model:
        raise ValueError(f"missing model for provider {name}")
    extra = raw.get("extra_body") or {}
    if not isinstance(extra, dict):
        raise ValueError(f"extra_body must be a table for provider {name}")
    return ProviderSpec(
        name=name,
        base_url=url,
        model=model,
        key_env=str(raw.get("key_env", "")).strip(),
        daily_limit=int(raw.get("daily_limit", 200)),
        timeout=float(raw.get("timeout", 18.0)),
        extra_body=dict(extra),
    )


def validate_config(cfg: dict[str, Any], base_dir: Path | None = None) -> dict[str, Any]:
    host = str(cfg.get("host", DEFAULT_HOST)).strip()
    if host not in ("127.0.0.1", "::1"):
        raise ValueError("bian_harness must bind to loopback only (127.0.0.1 or ::1)")
    port = int(cfg.get("port", DEFAULT_PORT))
    if not 1 <= port <= 65535:
        raise ValueError("invalid harness port")
    if "primary" not in cfg or not isinstance(cfg["primary"], dict):
        raise ValueError("missing [primary] provider configuration")
    build_provider_spec("primary", cfg["primary"])
    if "fallback" in cfg and cfg["fallback"]:
        build_provider_spec("fallback", cfg["fallback"])
    max_steps = int(cfg.get("max_steps", 5))
    if not 1 <= max_steps <= 12:
        raise ValueError("max_steps must be between 1 and 12")
    deadline = float(cfg.get("request_timeout", 28.0))
    if not 3.0 <= deadline <= 120.0:
        raise ValueError("request_timeout must be between 3 and 120 seconds")
    return cfg


class BianHarness:
    """Core independent agent harness coordinating LLM, tool loop, sessions, and plugins."""

    def __init__(
        self,
        cfg: dict[str, Any],
        *,
        base_dir: Path | None = None,
        orca_runner: Any | None = None,
    ) -> None:
        validate_config(cfg, base_dir=base_dir)
        self.cfg = cfg
        self.base_dir = (base_dir or Path.cwd()).resolve()
        self.host = str(cfg.get("host", DEFAULT_HOST)).strip()
        self.port = int(cfg.get("port", DEFAULT_PORT))
        self.model_alias = str(cfg.get("model_alias", DEFAULT_MODEL_ALIAS)).strip()
        self.local_key_env = str(cfg.get("local_key_env", "")).strip()
        self.max_steps = int(cfg.get("max_steps", 5))
        self.max_history_turns = int(cfg.get("max_history_turns", 8))
        self.request_timeout = float(cfg.get("request_timeout", 28.0))
        self.default_max_tokens = int(cfg.get("max_tokens", 700))
        self.default_temperature = float(cfg.get("temperature", 0.3))

        raw_db = str(cfg.get("database", "data/harness.sqlite"))
        db_path: str | Path = raw_db if raw_db == ":memory:" else (
            Path(raw_db) if Path(raw_db).is_absolute() else (self.base_dir / raw_db)
        )
        self.store = SessionStore(db_path)

        primary = build_provider_spec("primary", cfg["primary"])
        fallback = build_provider_spec("fallback", cfg["fallback"]) if cfg.get("fallback") else None
        self.router = ProviderRouter(primary, fallback, self.store)

        self.registry = ToolRegistry()

        # 1. Built-in tools
        register_builtin_tools(self.registry, self.capabilities_snapshot)

        # 2. Orca Native Plugin
        orca_cfg = cfg.get("orca") or {}
        if orca_cfg.get("enabled", True) is not False:
            kwargs = {"binary": orca_cfg.get("binary"), "timeout": float(orca_cfg.get("timeout", 12.0))}
            if orca_runner is not None:
                kwargs["runner"] = orca_runner
            self.orca = OrcaPlugin(**kwargs)
            self.orca.register_all(self.registry)
        else:
            self.orca = None

        # 3. Allowlisted CLI Plugin Adapter
        cli_adapter = CLIToolAdapter(cfg.get("cli_tools") or [])
        cli_adapter.register_all(self.registry)

        # 4. Skill Loader
        raw_skill_dirs = cfg.get("skill_dirs") or ["runtime/skills"]
        skill_dirs = [
            Path(d) if Path(d).is_absolute() else (self.base_dir / d)
            for d in raw_skill_dirs
        ]
        self.skills = SkillLoader(skill_dirs)
        self.skills.register_all(self.registry)

        # 5. MCP Registry (metadata tools registered synchronously; remote discovery runs on startup)
        self.mcp = MCPRegistry(cfg.get("mcp_servers") or [])
        self.mcp.register_meta_tools(self.registry)

        # 6. Remote Power / WoL Extension Plugin (Phase 2.2 ready)
        wol_cfg = cfg.get("wol") or {}
        self.wol = RemotePowerPlugin(
            hosts=wol_cfg.get("hosts") or cfg.get("wol_hosts") or [],
            enabled=bool(wol_cfg.get("enabled", False)),
        )
        self.wol.register_all(self.registry)

    def capabilities_snapshot(self) -> dict[str, Any]:
        specs = self.registry.list_specs()
        tiers = {
            TIER_L1: [s.name for s in specs if s.tier == TIER_L1],
            TIER_L2: [s.name for s in specs if s.tier == TIER_L2],
            TIER_L3: [s.name for s in specs if s.tier == TIER_L3],
        }
        return {
            "service": "bian-agent-harness",
            "model_alias": self.model_alias,
            "primary": {"model": self.router.primary.model, "ready": self.router.primary.ready()},
            "fallback": (
                {"model": self.router.fallback.model, "ready": self.router.fallback.ready()}
                if self.router.fallback
                else None
            ),
            "orca_available": bool(self.orca and self.orca.available),
            "tools_count": len(specs),
            "tools_by_tier": tiers,
            "skills_loaded": sorted(self.skills.skills.keys()),
            "mcp_servers": sorted(self.mcp.clients.keys()),
            "wol_hosts": sorted(self.wol.hosts.keys()),
        }

    def health_payload(self) -> dict[str, Any]:
        snap = self.capabilities_snapshot()
        return {
            "ok": True,
            **snap,
            "sessions_count": self.store.session_count(),
            "pinned_orca_sessions": len(self.store.list_pinned_sessions()),
            "budget": self.store.budget_summary(self.router.limits()),
        }

    def _system_prompt(self) -> str:
        parts = [BASE_SYSTEM_PROMPT]
        extra = (self.cfg.get("system_prompt") or "").strip()
        if extra:
            parts.append(extra)
        skills_summary = self.skills.prompt_summary()
        if skills_summary:
            parts.append(skills_summary)
        pinned = self.store.list_pinned_sessions()
        if pinned:
            lines = ["当前已固定的 Orca 长会话映射："]
            for p in pinned[:10]:
                lines.append(f"- 别名「{p['alias']}」({p['label']}) -> {p['orca_session_id']}")
            parts.append("\n".join(lines))
        return "\n\n".join(parts)

    def _authorized(self, request: web.Request) -> bool:
        if not self.local_key_env:
            return True
        expected = os.environ.get(self.local_key_env, "").strip()
        if not expected:
            return False
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return False
        return hmac.compare_digest(auth[7:].strip(), expected)

    def _extract_user_and_incoming_history(
        self, incoming_messages: list[dict[str, Any]]
    ) -> tuple[str, list[dict[str, str]]]:
        """Extract latest user message and any prior user/assistant pairs from an OpenAI payload."""
        convo: list[dict[str, str]] = []
        for m in incoming_messages:
            if not isinstance(m, dict):
                continue
            role = m.get("role")
            content = m.get("content")
            if role in ("user", "assistant") and isinstance(content, str) and content.strip():
                convo.append({"role": role, "content": content.strip()})
        if not convo or convo[-1]["role"] != "user":
            raise ValueError("last non-system message must have role 'user'")
        return convo[-1]["content"], convo[:-1]

    def _merge_history(
        self,
        persisted: list[dict[str, str]],
        incoming_prior: list[dict[str, str]],
    ) -> list[dict[str, str]]:
        """Prefer rich SQLite session history; if empty, seed from incoming client history."""
        if persisted:
            return persisted
        return incoming_prior[-(self.max_history_turns * 2):]

    async def _handle_l3_confirmation(
        self,
        session_id: str,
        user_text: str,
        deadline: float,
    ) -> dict[str, Any] | None:
        match = CONFIRM_RE.match(user_text)
        if not match:
            return None
        verb, code = match.group(1), match.group(2).upper()
        approve = verb in ("确认执行", "批准执行", "同意执行")
        record = self.store.consume_confirmation(code, session_id=session_id, approve=approve)
        if record is None:
            reply = f"未找到确认码 {code}，请核对后再试。"
            self.store.append_turn(session_id, user_text, reply)
            return {"content": reply, "tools_used": [], "provider": "harness:confirm"}
        if "error" in record:
            reason = {
                "expired": "已过期，请重新发起请求。",
                "already_resolved": f"已处理（状态：{record.get('status')}），未重复执行。",
                "session_mismatch": "不属于当前会话，已拒绝执行。",
            }.get(record["error"], record["error"])
            reply = f"确认码 {code} {reason}"
            self.store.append_turn(session_id, user_text, reply)
            return {"content": reply, "tools_used": [], "provider": "harness:confirm"}
        if not approve:
            reply = f"已取消 L3 操作 [{record['tool']}]（确认码 {code}），未执行任何更改。"
            self.store.append_turn(session_id, user_text, reply)
            return {"content": reply, "tools_used": [], "provider": "harness:confirm"}

        ctx = ToolContext(
            session_id=session_id,
            store=self.store,
            deadline=deadline,
            confirmed=True,
            confirmation_id=code,
        )
        result = await self.registry.execute(record["tool"], record["arguments"], ctx)
        status_label = "执行成功" if result.get("ok") else "未完成"
        summary = _safe_json(result, 1200)
        reply = f"已按确认码 {code} 执行 [{record['tool']}]（{status_label}）：{summary}"
        self.store.append_turn(session_id, user_text, reply, tools_used=[record["tool"]])
        return {"content": reply, "tools_used": [record["tool"]], "provider": "harness:confirm"}

    async def run_turn(
        self,
        *,
        session_id: str,
        incoming_messages: list[dict[str, Any]],
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        deadline = time.monotonic() + self.request_timeout
        user_text, incoming_prior = self._extract_user_and_incoming_history(incoming_messages)

        # Deterministic L3 confirmation intercept (never lets LLM forge or bypass confirmation)
        confirm_res = await self._handle_l3_confirmation(session_id, user_text, deadline)
        if confirm_res is not None:
            return {
                "content": confirm_res["content"],
                "tools_used": confirm_res["tools_used"],
                "provider": confirm_res["provider"],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
                "session_id": session_id,
            }

        persisted = self.store.recent_messages(session_id, max_turns=self.max_history_turns)
        history = self._merge_history(persisted, incoming_prior)

        messages: list[dict[str, Any]] = [{"role": "system", "content": self._system_prompt()}]
        messages.extend(history)
        messages.append({"role": "user", "content": user_text})

        tools_schema = self.registry.openai_tools()
        tools_used: list[str] = []
        total_usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        provider_used = ""
        req_max_tokens = max(64, min(int(max_tokens or self.default_max_tokens), 4096))
        req_temp = self.default_temperature if temperature is None else float(temperature)

        final_content = ""
        for step in range(self.max_steps):
            allow_tools = bool(tools_schema) and step < self.max_steps - 1 and (deadline - time.monotonic()) > 4.0
            data, provider_used = await self.router.complete(
                messages=messages,
                tools=tools_schema if allow_tools else None,
                max_tokens=req_max_tokens,
                temperature=req_temp,
                deadline=deadline,
            )
            usage = data.get("usage") or {}
            total_usage["prompt_tokens"] += int(usage.get("prompt_tokens") or 0)
            total_usage["completion_tokens"] += int(usage.get("completion_tokens") or 0)
            total_usage["total_tokens"] = total_usage["prompt_tokens"] + total_usage["completion_tokens"]

            choice = data["choices"][0]
            msg = choice.get("message") or {}
            tool_calls = msg.get("tool_calls") or []

            if tool_calls and allow_tools:
                assistant_msg: dict[str, Any] = {
                    "role": "assistant",
                    "content": msg.get("content") or "",
                    "tool_calls": tool_calls,
                }
                messages.append(assistant_msg)

                ctx = ToolContext(session_id=session_id, store=self.store, deadline=deadline)
                for call in tool_calls[:6]:
                    call_id = call.get("id") or f"call_{secrets.token_hex(4)}"
                    fn = call.get("function") or {}
                    fn_name = str(fn.get("name") or "").strip()
                    raw_args = fn.get("arguments")
                    if isinstance(raw_args, str):
                        try:
                            parsed_args = json.loads(raw_args) if raw_args.strip() else {}
                        except json.JSONDecodeError:
                            parsed_args = {}
                    elif isinstance(raw_args, dict):
                        parsed_args = raw_args
                    else:
                        parsed_args = {}

                    result = await self.registry.execute(fn_name, parsed_args, ctx)
                    tools_used.append(fn_name)
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call_id,
                            "name": fn_name,
                            "content": _safe_json(result),
                        }
                    )
                continue

            content = msg.get("content")
            if isinstance(content, str) and content.strip():
                final_content = content.strip()
                break
            final_content = "已完成查询，但模型未返回文字摘要，请再问一次。"
            break

        if not final_content:
            final_content = "本轮工具调用步骤已达上限，请缩小问题范围后重试。"

        self.store.append_turn(session_id, user_text, final_content, tools_used=tools_used)
        return {
            "content": final_content,
            "tools_used": tools_used,
            "provider": provider_used,
            "usage": total_usage,
            "session_id": session_id,
        }

    # -- HTTP Handlers --

    async def handle_health(self, _request: web.Request) -> web.Response:
        return web.json_response(self.health_payload(), headers={"Cache-Control": "no-store"})

    async def handle_models(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            raise web.HTTPUnauthorized()
        now = int(time.time())
        models = [
            {"id": self.model_alias, "object": "model", "created": now, "owned_by": "bian-harness"},
            {"id": self.router.primary.model, "object": "model", "created": now, "owned_by": "primary"},
        ]
        if self.router.fallback:
            models.append(
                {"id": self.router.fallback.model, "object": "model", "created": now, "owned_by": "fallback"}
            )
        return web.json_response({"object": "list", "data": models})

    async def handle_tools(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            raise web.HTTPUnauthorized()
        return web.json_response(
            {
                "ok": True,
                "tools": self.registry.metadata(),
                "audit_recent": self.registry.audit_log[-20:],
            },
            headers={"Cache-Control": "no-store"},
        )

    async def handle_sessions(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            raise web.HTTPUnauthorized()
        return web.json_response(
            {
                "ok": True,
                "sessions": self.store.list_sessions(),
                "pinned_orca_sessions": self.store.list_pinned_sessions(),
            },
            headers={"Cache-Control": "no-store"},
        )

    async def handle_confirm(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            raise web.HTTPUnauthorized()
        try:
            body = await request.json()
            code = str(body["code"]).strip()
            approve = bool(body.get("approve", True))
            session_id = str(body.get("session_id") or "").strip() or None
        except (ValueError, KeyError, TypeError):
            raise web.HTTPBadRequest() from None
        verb = "确认执行" if approve else "取消执行"
        res = await self._handle_l3_confirmation(
            session_id or "default",
            f"{verb} {code}",
            time.monotonic() + self.request_timeout,
        )
        return web.json_response({"ok": True, **(res or {})})

    async def handle_chat_completions(self, request: web.Request) -> web.StreamResponse:
        if not self._authorized(request):
            raise web.HTTPUnauthorized()
        try:
            payload = await request.json()
            if not isinstance(payload, dict) or not isinstance(payload.get("messages"), list):
                raise ValueError("messages list required")
            stream = bool(payload.get("stream", False))
            session_id = (
                request.headers.get("X-Bian-Session")
                or str(payload.get("user") or "").strip()
                or "default"
            )[:80]
            max_tokens = payload.get("max_tokens")
            temperature = payload.get("temperature")
        except (ValueError, KeyError, TypeError):
            raise web.HTTPBadRequest(text="invalid chat completions request") from None

        try:
            result = await self.run_turn(
                session_id=session_id,
                incoming_messages=payload["messages"],
                max_tokens=max_tokens,
                temperature=temperature,
            )
        except BudgetExceeded as exc:
            return web.json_response(
                {"error": {"message": f"daily budget exceeded: {exc}", "type": "rate_limit_error"}},
                status=429,
            )
        except UpstreamError as exc:
            return web.json_response(
                {"error": {"message": f"upstream unavailable: {exc}", "type": "upstream_error"}},
                status=502,
            )
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from None

        cid = f"chatcmpl-{secrets.token_hex(12)}"
        created = int(time.time())
        model_name = str(payload.get("model") or self.model_alias)

        if not stream:
            return web.json_response(
                {
                    "id": cid,
                    "object": "chat.completion",
                    "created": created,
                    "model": model_name,
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": result["content"]},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": result["usage"],
                    "harness": {
                        "session_id": result["session_id"],
                        "tools_used": result["tools_used"],
                        "provider": result["provider"],
                    },
                },
                headers={"Cache-Control": "no-store"},
            )

        resp = web.StreamResponse(
            status=200,
            headers={
                "Content-Type": "text/event-stream; charset=utf-8",
                "Cache-Control": "no-store",
            },
        )
        await resp.prepare(request)
        text = result["content"]
        chunk_size = 48
        for i in range(0, len(text), chunk_size):
            piece = text[i : i + chunk_size]
            delta = {"role": "assistant", "content": piece} if i == 0 else {"content": piece}
            frame = {
                "id": cid,
                "object": "chat.completion.chunk",
                "created": created,
                "model": model_name,
                "choices": [{"index": 0, "delta": delta, "finish_reason": None}],
            }
            await resp.write(f"data: {json.dumps(frame, ensure_ascii=False)}\n\n".encode("utf-8"))
        end_frame = {
            "id": cid,
            "object": "chat.completion.chunk",
            "created": created,
            "model": model_name,
            "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
            "usage": result["usage"],
        }
        await resp.write(f"data: {json.dumps(end_frame, ensure_ascii=False)}\n\n".encode("utf-8"))
        await resp.write(b"data: [DONE]\n\n")
        await resp.write_eof()
        return resp

    async def lifecycle(self, _app: web.Application):
        if self.mcp.clients:
            await self.mcp.discover_and_register(self.registry)
        try:
            yield
        finally:
            self.store.close()

    def application(self) -> web.Application:
        app = web.Application(client_max_size=262144)
        app.cleanup_ctx.append(self.lifecycle)
        app.router.add_get("/health", self.handle_health)
        app.router.add_get("/v1/models", self.handle_models)
        app.router.add_post("/v1/chat/completions", self.handle_chat_completions)
        app.router.add_get("/v1/harness/tools", self.handle_tools)
        app.router.add_get("/v1/harness/sessions", self.handle_sessions)
        app.router.add_post("/v1/harness/confirm", self.handle_confirm)
        return app


async def serve(harness: BianHarness) -> None:
    app = harness.application()
    runner = web.AppRunner(app, access_log=None, handler_cancellation=True)
    await runner.setup()
    try:
        site = web.TCPSite(runner, harness.host, harness.port)
        await site.start()
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()


def load_config(path: Path) -> tuple[dict[str, Any], Path]:
    with path.open("rb") as f:
        cfg = tomllib.load(f)
    base_dir = path.resolve().parent.parent if path.resolve().parent.name == "data" else path.resolve().parent
    return cfg, base_dir


def main() -> None:
    parser = argparse.ArgumentParser(description="Bian Independent Agent Harness (OpenAI-compatible loopback server)")
    parser.add_argument("config", type=Path, help="Path to harness.toml")
    parser.add_argument("--check", action="store_true", help="Validate config and print capabilities without starting")
    parser.add_argument("--port", action="store_true", help="Print configured loopback port and exit")
    args = parser.parse_args()
    try:
        cfg, base_dir = load_config(args.config)
        validate_config(cfg, base_dir=base_dir)
        if args.port:
            print(int(cfg.get("port", DEFAULT_PORT)))
            return
        harness = BianHarness(cfg, base_dir=base_dir)
        if args.check:
            print(json.dumps(harness.health_payload(), ensure_ascii=False, indent=2))
            harness.store.close()
            return
        asyncio.run(serve(harness))
    except KeyboardInterrupt:
        pass
    except (ValueError, RuntimeError, OSError, KeyError, sqlite3.Error) as exc:
        print(f"Harness startup failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
