# Bian Agent Harness 架构与运维说明

Bian Agent Harness（`server/bian_harness.py` + `server/bian_harness_tools.py`）是彼岸 V5 Windows 本机的独立智能体运行时，对齐 Codex / Orca 范式，对外仅在回环地址 `http://127.0.0.1:18115` 暴露标准 OpenAI 兼容接口，供本机 Windows Hub（`server/bian_hub.py` -> `server/bian_providers.py`）直接调用。

## 架构要点

1. **标准回环 OpenAI 兼容接口**：
   - `GET /health`：返回运行状态、主备模型、工具数、Orca CLI 可用性、已加载 Skill / MCP / WoL 清单及当日预算用量。
   - `GET /v1/models`：返回模型别名 `bian-harness` 与当前主备模型清单。
   - `POST /v1/chat/completions`：支持 `stream=false` 与 `stream=true`（SSE），自动读取 `X-Bian-Session` 或 `user` 字段作为会话键，持久化多轮上下文至独立 SQLite（`data/harness.sqlite`）。
   - `GET /v1/harness/tools`、`GET /v1/harness/sessions`、`POST /v1/harness/confirm`：只读巡检与程序化 L3 审批接口。

2. **三档权限分级（L1 / L2 / L3）**：
   - **L1（只读直通）**：`orca_bot_list`、`orca_bot_chats`、`orca_bot_items`、`orca_agent_list`、`orca_agent_read`、`orca_worktree_ps`、`system_time`、`harness_capabilities`、`skill_list`、`skill_read`、`mcp_list_servers`、`wol_list_hosts`。
   - **L2（受控白名单）**：`orca_agent_send`（支持 Bot/会话别名解析并持久化固定 `pinned_sessions`，实现长会话续接）、`orca_orchestration_send`、配置中显式声明的白名单 CLI 工具（严禁 `shell=True`）、标准 MCP 工具。
   - **L3（高风险需明确确认）**：`wol_wake_host`、`remote_power_action` 等写/电源类操作。首次触发仅生成 6 位确认码与 5 分钟有效期，必须由主人明确回复 `确认执行 <确认码>`（或调用 `/v1/harness/confirm`）后才放行；回复 `取消执行 <确认码>` 立即作废。

3. **统一扩展接入面**：
   - **Orca 原生插件**：直接以参数数组调用本机 `orca.exe`（`--json`），实时查询 Bot/Worktree/Agent 并向固定长会话发指令与读回结果。
   - **Skill 加载器**：自动扫描 `skill_dirs` 下的 `SKILL.md`（YAML frontmatter + 正文），将摘要注入系统提示词并通过 `skill_list` / `skill_read` 渐进式展开。
   - **MCP 客户端**：支持 JSON-RPC 2.0 `http` 与 `stdio` 传输，启动时通过 `tools/list` 自动发现并按配置分级注册到统一工具表。
   - **远程开机 / 电源控制桩（Phase 2.2 预留）**：支持标准 102 字节 Wake-on-LAN 魔术包构造与受控广播（默认 `wol.enabled = false` 仅演练，且受 L3 确认门控保护）。

4. **安全与预算边界**：
   - 不硬编码任何密钥；上游模型密钥仅由环境变量注入（Windows 本机通过 DPAPI 文件 `harness-primary.dpapi` / `harness-fallback.dpapi` 在 `Start-BianV5.ps1` 解密注入，`windows.ps1` 在拉起 WPF 桌面进程前清除密钥环境变量）。
   - 按北京时间自然日在 SQLite 账本强制执行 `daily_limit`（默认主模型 SiliconFlow `Qwen/Qwen3-8B` 200 次/日，备模型 `gemini-4-hydrogen-low` 50 次/日），超限拒绝外呼。
   - Hub 仅在 `hub.toml` 的 `[llm]` 显式配置回环地址且 `harness = true` 时启用 Harness 模式；非 Harness 本地模型继续完整保留原有 `local_only` 180 字与 `claims_action` / `software_boundary` 文本通道防线。

## 本机配置与回退

- 示例配置见 [harness.example.toml](../runtime/harness.example.toml) 与 [hub.example.toml](../runtime/hub.example.toml)。
- `runtime/ops/windows.ps1` 会在检测到 `data/harness.toml` 且 `18115/health` 未就绪时自动拉起 `server/bian_harness.py`，再启动 Hub 与 WPF 桌面端。
- 如需回退：停止 `bian_harness.py` 进程，恢复 `hub.toml`（去掉 `[llm]` 段或恢复备份）并重启本机 Hub 与桌面即可。
