---
name: orca-ops
description: Guide for inspecting Orca bots, worktrees, items, and maintaining persistent long sessions with Orca agents via Bian Agent Harness.
---

# Orca Operations Skill

Use this skill when the owner asks to inspect or coordinate Orca bots, worktrees, or long-running agent conversations.

## Tier Boundaries

- **L1 (Read-Only)**: `orca_bot_list`, `orca_bot_chats`, `orca_bot_items`, `orca_agent_list`, `orca_agent_read`, `orca_worktree_ps`. Call directly without confirmation.
- **L2 (Allowlisted Control)**: `orca_agent_send`, `orca_orchestration_send`. Always verify the target bot/session exists before sending.
- **L3 (High-Risk)**: Never perform destructive worktree removal or remote power actions without explicit owner confirmation (`确认执行 <CODE>`).

## Persistent Long-Session Pattern

1. When the owner refers to a bot or project by name (e.g. `bian-avatar 管家`, `服务管理管家`), call `orca_agent_send` with `target` set to that name or its `orca_session_id:<uuid>`.
2. The harness automatically pins the resolved `orca_session_id` in SQLite (`pinned_sessions`), so follow-up messages continue the exact same long session instead of spawning duplicate sessions.
3. For quick status checks, prefer `orca_bot_list` or `orca_worktree_ps` first, and summarize clearly in Chinese.
