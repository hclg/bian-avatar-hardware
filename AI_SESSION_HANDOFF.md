# 彼岸 V5 · AI 接手文件

更新于 2026-12-27 19:00 北京时间。每次变更同步本文件。新会话先读本文件、AGENTS.md、docs/V5_RELEASE.md，按当前任务查看对应源码。不要重复从头审计。用户要求节省额度，默认只跑关键测试。

## 当前结论与接手第一步

目标是独立运行的彼岸。正式发行只使用单仓 Gateway、Windows Hub、WPF、Rover。不得重新依赖相邻小智、WSL、旧转发、GCP 隧道或小智插件。兼容协议名如 /xiaozhi/v1/ 不代表仍依赖该服务。原程序只作过渡和回退。用户允许安装和切换，验收后才清旧依赖。未授权发消息、读取私人健康或位置数据、执行行驶。刷机由独立 OTA 会话协调，禁止争用实机。

## 最新进度与下一步（优先于旧快照）

**2026-12-27 19:00** codex/v5-bian-agent-harness 基线 4fbd31b。完成 Phase 2.1：落地独立 `Bian Agent Harness` 并打通 Windows 本机 Hub 与桌面端「陪伴」页（彻底消除“没有本机主模型”）：1) 新增独立回环智能体运行时 `server/bian_harness.py` 与统一工具注册/权限引擎 `server/bian_harness_tools.py`（详见 [docs/BIAN_AGENT_HARNESS.md](docs/BIAN_AGENT_HARNESS.md)、[runtime/harness.example.toml](runtime/harness.example.toml)、[runtime/skills/orca-ops/SKILL.md](runtime/skills/orca-ops/SKILL.md)）：在 `http://127.0.0.1:18115` 提供 OpenAI 兼容 `/v1/chat/completions`（非流式/SSE）、`/v1/models`、`/health` 及 `/v1/harness/{tools,sessions,confirm}`；内置多步 Tool Calling 循环、SQLite 持久多轮会话与 Orca 固定长会话映射（`pinned_sessions`）、按北京自然日统计的主备模型预算账本、三档权限分级（L1 只读直通 / L2 受控白名单 / L3 6 位确认码显式放行）；内置 Orca 原生插件（`orca_bot_list` / `orca_bot_chats` / `orca_bot_items` / `orca_agent_list` / `orca_agent_read` / `orca_worktree_ps` / `orca_agent_send` / `orca_orchestration_send`），并接入声明式白名单 CLI 适配器、`SKILL.md` 渐进式技能加载器、标准 JSON-RPC 2.0 MCP 客户端（HTTP/stdio）以及 Phase 2.2 远程开机/WoL 扩展桩（`wol_list_hosts` / `wol_wake_host` / `remote_power_action`）。2) 扩展 `server/bian_providers.py` 与 `server/bian_hub.py` 支持仅限 Hub 回环 `[llm]` 的显式 `harness = true` 模式（支持 `max_tokens`/`max_chars` 与 `session_id` 透传，非 Harness 本地模型继续完整保留原 180 字、`software_boundary` 与 `claims_action` 防线）；更新 `runtime/ops/windows.ps1` 支持随 BianV5 自动拉起 `bian_harness` 并在启动 WPF 前清除上游模型密钥环境变量；更新 `scripts/bian_kit.py` 与 `scripts/check_bian_runtime.py` 纳入独立源码闭包校验（32 个本地模块零越界依赖）。3) 离线验收：新增 `tests/test_bian_harness.py`（6 项覆盖工具循环、Orca 固定长会话、L3 确认门控/WoL 魔术包、主备降级与预算限流、MCP/Skill、Hub `/api/v4/local` 联调）及既有 54 项本机关键单测（共 60/60 通过）。4) 本机 Windows 部署与 E2E 实测：已在 `%LOCALAPPDATA%\BianV5\releases\integration-01\` 部署服务端模块、Skill、`data/harness.toml`（主 SiliconFlow `Qwen/Qwen3-8B` 日限 200、备 `gemini-4-hydrogen-low` 日限 150，密钥以 Windows DPAPI 存 `harness-primary.dpapi`/`harness-fallback.dpapi` 注入，不硬编码）、`data/hub.toml`（`profile="local01"`, `share_context=true`, `agent=true`, `[llm]` 指向 `http://127.0.0.1:18115/v1` + `harness=true`）并更新 `Start-BianV5.ps1` 与 `windows.ps1`（保留 `dist/3a2c0ab` 图标修复版桌面）。真实调用 `POST http://127.0.0.1:18110/api/v4/local` 完成 3 轮 E2E 验收：第 1 轮“你能做什么”触发 L1 `harness_capabilities` 返回完整智能体能力（无“没有本机主模型”）；第 2 轮“帮我查一下当前有哪些 Orca Bot 在运行”触发 L1 `orca_bot_list`（297ms）准确列出本机 5 个运行中 Bot；第 3 轮追问“刚才查到的结果里，负责彼岸机器人项目的是哪一个？”准确命中上下文答出 `bian-avatar 管家`（实测 SiliconFlow 免费层 TPM 429 时在 125ms 内无缝自动切至备选模型）。已通过 `Start-BianV5.ps1` 重启生产桌面，复验 `18115/health`（ok=true, 16 tools, orca_available=true）、`18110/health`（ok/ready/bridge 均为 true, pairing_protocol=compatible）与 `Bian_Desktop_V4.exe` 均常驻正常。未操作 `vultr-main`、云端网关或实机 OTA。回退：停止 `bian_harness.py` 与桌面后，用 `%LOCALAPPDATA%\BianV5\Start-BianV5-pre-harness.ps1`、`windows-pre-harness.ps1`、`releases\integration-01\data\hub.toml.pre-harness` 及 `verify\pre-harness\{bian_hub.py,bian_providers.py}` 恢复并重启。未验证项：桌面端 UI 肉眼交互与 L2/L3 真人实操（如固定会话派单与 WoL 真实局域网开机）；下一步可由主人在桌面端「陪伴」页直接体验对话与 Orca 指挥，并进入 Phase 2.2 远程开关机/控云扩展。

**2026-12-27 18:58** codex/v5-keepalive-5012 基线 b19f55e。完成防半开断链保活改造与实机 `5.0.12` 无线 OTA 验收并已关窗：1) 服务端保活与匿名诊断日志 `b39d9d5`（`server/bian_gateway.py`）：将设备 WS `heartbeat` 由 20s 缩短至 10s；收到 `button-half-v1` 的有效 `voice_stats` 时回发轻量 `{"type":"pong"}`（发送 `ota_check` 当次除外），维持双向 NAT 活跃并持续刷新板端下行时间戳；新增 `log_event()` 仅向 stderr 输出数字与 reason 摘要（`ws_hello`/`ws_disconnect`/`ws_error`/`voice_turn`，严禁文本与凭据）。61 项关键单测通过。已部署至 vultr-main `/opt/bian/releases/b39d9d5`（`bian_gateway.py` SHA256 `912a2f32b15610f97a8a222fcd5fb69d26bcac35d13c29d39426ae92e00b64ee`，`--check` 通过，journal 已见 `bian_event ws_hello`；回退：`/opt/bian/stage-b39d9d5/before.service` 退回 `f927974`）。2) 固件 `5.0.12` `fcef287`（`rover/`）：在 `voice_path.h` 新增 `bian::LinkWatch`（12s 探活、25s 下行失活判定、3s 单帧发送阻塞快败，uint32 回绕安全），`WebsocketProtocol` 在 `OnData`/`OnPing`/`OnPong` 刷新活性、`IsAudioChannelOpened()` 纳入失活检查使待机时钟自动静默重连、`SendAudio`/`SendText` 增加阻塞快败，`application.cc` 静默忽略服务端 `pong` 并在待机 5s 周期按需发 WS Ping。保持 `move=false` 与双槽回滚。WSL `tests/rover_voice.cc` 与 `tests/rover_release.cc` 通过；WSL 离线双构建一致（`reproducible=true`，未签名 2621440B，ELF `e9ccb83355cb58c304b2d1bf2988426c80da4ab33cd4b7ebd10764c17ffa6421`），经本机 DPAPI 原密钥离线签署 `bian-512-fcef287.signed.bin`（2625536B，SHA256 `6d2dce6a1a4e11d6309e956541af7aaf89a7344747be061bfe92f61ba90c031a`），`build_rover.py --verify` 与原负载比对通过。3) 实机无线 OTA 与关窗：18:50:49 开窗 `stage` + `offer 5.0.12 --idle-reboot`，18:56:20 实机无线完成升级并认证回报 `firmware=5.0.12`、`slot=0x20000`（ota_0）、`valid=1`、ELF 完全匹配（上一槽 ota_1 保留 `5.0.11`）。18:56:24 已立即执行 `withdraw 5.0.12 --idle-reboot` 与 `unpublish 5.0.12`；复验 `gateway.toml` 无 `offer_release`、OpenResty 无 `/bian/firmware/` 路由（公网返回站点 HTML 200）、匿名 discovery 403 / device 401 / hub 401；5 项云端服务全 `active`，实机 `5.0.12` 连续待机 65s+ 稳定在线（`detector=1`, `mn_frames` 稳定递增, `dropped=0`, `reconnects=1` 无误断，零异常日志）。注：当前本机 Windows 桌面未启动，云端 `/health` 显示 `device=true, bridge=false, motion=false`，重启本机 `彼岸 V5.lnk` 即可恢复桌面桥接。未验证项：5.0.12 真人长待机后的首轮唤醒实听与跨时断链自愈实测。下一步由主人做长待机后实机唤醒验收。

**2026-12-27 18:05** codex/v5-p0-voice-and-icon 基线 1101aa5。完成 Phase 1（P0 止血修复）：1) 网关修复 f927974：在半双工设备语音模式（device_models + button-half-v1 + Vosk 无 guard）下，后段噪声/续段 `submit()` 不再无条件 `cancel()` 在途识别或已接受回答，改为同代际有界排队（最多 3 段，接受后自动丢弃残留段，显式 abort/重唤醒仍立即打断）；唤醒首句窗口由 6s 放宽至 20s，并在收到有效非空语音帧时续期、硬上限 30s 与板端开麦期对齐，修正延迟收尾校验；修正 `addressee_detector.py` 中对唤醒直述（如“你能听见我说话吗”“给我说个故事”“如果明天晴天去哪玩”）的 `QUOTED` 误拦，同时保持旁人/控制/急停红线不变。60 项关键单测通过（含新增并发排队、空段续跑、10s 停顿命中、30s 上限与显式打断用例）。已部署至 vultr-main `/opt/bian/releases/f927974`（`bian_gateway.py` SHA256 `c9faf70ffd18bc6038b0e2edfa84ef8559b0373c3011a218ce65af6b5fc7b421`，`addressee_detector.py` SHA256 `6e886c613eee82a0edc76a30ee614531343c6682b799fdff63eec5ecb711990b`，`--check` 通过，未改动 `move=false` 等安全配置），5 项服务均 active，`/health` ready/bridge/device 均为真、motion 为假，5.0.11 实机在线且近 2 分钟零 err 日志。回退：`/opt/bian/stage-f927974/before.service` 覆盖 `/etc/systemd/system/bian-device.service`（退回 c6893dd）后 daemon-reload 并重启 bian-device。2) 桌面图标修复 3a2c0ab：重制标准混合格式 `bian-app/native/Art/Bian.ico`（16/20/24/32/40/48/64px 为未压缩 32-bit DIB BMP `28000000`，128/256px 保留 PNG `89504e47`）；WPF 显式设置 `SetCurrentProcessExplicitAppUserModelID("Bian.Desktop.V5")` 并在 `SourceInitialized` 绑定 `WM_SETICON`（`ICON_BIG`/`ICON_SMALL`）与 `GCLP_HICON`/`GCLP_HICONSM`；SDK 8.0.428 发布 `5.0.3+3a2c0ab` 至 `%LOCALAPPDATA%\BianV5\releases\integration-01\dist\3a2c0ab\Bian_Desktop_V4.exe`，`--verify` 退出 0（WPF render OK），`ExtractIconExW=2`；已切换本机 `windows.ps1` 并经 `彼岸 V5.lnk` 重启，实测主窗 `WM_BIG`/`WM_SM`/`WM_SM2`/`GCL_HICON`/`GCL_HICONSM` 均非零，本机 Hub `18110/health` 与云端 `bian-pair-v2` 桥均 compatible/true；已修正 Startup、BianV5 与桌面三处 `彼岸 V5.lnk` 图标指向新版 EXE 并调用 `SHChangeNotify(SHCNE_ASSOCCHANGED)`。桌面回退：`%LOCALAPPDATA%\BianV5\windows-pre-3a2c0ab.ps1` 恢复至 `runtime/ops/windows.ps1`（退回 0cef51b）。未验证项：真人现场语音多轮实测与 Seelen UI Dock 肉眼确认。下一步由主人做现场唤醒对话验收与任务栏/Dock 视觉确认。

**2026-12-27 17:27** codex/bian-rewake / 25b7035。实机 5.0.11 无线升级验收确认：运行于 ota_1（0x410000）、valid=1、ELF ca459c909febefa6ba892ff48c178108e98bffa07862ecd5253c54c036971094 匹配 4cf85e2 签名构建，detector=1、wake_pct=13、wakes=1、rewakes/interrupts/suppressed 均为 0（无自唤醒异常），上一槽 ota_0 保留 5.0.10。17:26:39 已在 vultr-main 执行 rover_offer.py withdraw 5.0.11 --idle-reboot 与 unpublish 5.0.11（磁盘归档保留，不影响后续远程 OTA）。复验 gateway.toml 无 offer_release、OpenResty /bian/firmware/5.0.11.bin 路由已移除（公网返回站点 HTML 200）、匿名 discovery 403 / device 401 / hub 401 / companion 200；5 项服务均 active，bian-device（/opt/bian/releases/c6893dd）重启后 17:27:07 已恢复 ready/bridge/device 为真、motion 为假、hello=1、实机 5.0.11 实时在线且待机上行 0。尚未验证真人重唤醒/打断与多轮听感；回退仍用 /opt/bian/stage-c6893dd/before.service（注意 5.0.11 自唤醒保护依赖 c6893dd 网关）。下一步合入 origin/main 后按 docs/V5_DEVICE_VOICE.md 做现场真人语音与重唤醒实测。

**2026-12-27 14:19** codex/bian-rewake / 25b7035。docs/V5_DEVICE_VOICE.md 已补充状态门控、误唤醒风险、最少实机验收与退回方式。仍待现场。

**2026-12-27 14:19** codex/bian-rewake / 25b7035。5.0.11 固件 4cf85e2 两次编译一致、原负载比对和签名验证通过，2625536B，SHA256 4335a6ab679855d632dd44c36c96dcb6dfe5747b3eb3dba4f03ff801595a9fd1，ELF ca459c909febefa6ba892ff48c178108e98bffa07862ecd5253c54c036971094。14:19:17 5.0.10 仍空闲，14:19:29 已开窗 offer 5.0.11 --idle-reboot。待 0x410000 VALID 和摘要一致后撤销报价和静态路径。勿断电。

**2026-12-27 14:18** codex/bian-rewake / 25b7035。14:18 左右 SSH vultr-main bian-device 切换 /opt/bian/releases/c6893dd，两个文件 SHA256 和 --check 通过，设备和 Win 桥恢复认证，运动关。回退 /opt/bian/stage-c6893dd/before.service 指向 3e3b30a，回退前注意 511 自唤醒保护依赖本次网关。14:17:56 旧 510 待机 mn_frames=19650、累计 wakes=1。5.0.11 待构建完成无线升级。

**2026-12-27 14:17** codex/bian-rewake / 25b7035。4cf85e2 通过 WSL tests/rover_voice.cc 重唤醒、跨代、静音和超时断言，首次测试变量名冲突已修。配套设备网关过滤显式对旁人讲话、转述、语气词和无确定关联的追问，先保留急停判断。回复涉及自身名或无法预判后续分句时 guard_wake=true，避免自唤醒。abort 清前轮上下文。9 项关键测试通过，含 test_bian_address 合成样本，未验证真人环境。待部署。

**2026-12-27 14:16** codex/bian-rewake 基线 25b7035。14:13:32 实机 510 仅累计唤醒 1，上一轮 cloud_ok=1、outputs=92、gap_ms=483、rx_lost=0，不能确认声学原因。代码查到聆听和播报禁用检测、30s 到期断 WS。5.0.11 候选待机阈值 16→13，仅完整“你好彼岸”。聆听并行检测，播报仅本地匹配、置信度至少 .32、含唤醒词回复由网关 guard_wake 抑制。重新呼叫撤销旧音频代际、取消旧回复、先提示再收音。到期只撤授权、终止对话保留连接。新增 rewakes/interrupts/suppressed。未刷机，必须先部署配套网关。未实现声纹、硬件 AEC，不保证绝无误唤醒。

**2026-12-27 14:07** codex/bian-cloud-voice / bec3866。14:06:07 第二次完整 GET，14:06:53 实机 5.0.10 / 0x20000 VALID，ELF 匹配 0fe33cf，gap_ms/rx_lost 初始 0。14:07:01 已 withdraw --idle-reboot，14:07:02 unpublish，bin 路径返回 HTML。上一槽保留 5.0.9。14:07 网关切换至 /opt/bian/releases/3e3b30a，设备与桥在线，禁动，turn_monitor=true 观察已接通。观察回退用 /opt/bian/stage-3e3b30a/before.service 与 before.toml 还原到 3b1fe21 配置，重载后重启设备服务，停 bian-turn。完整回退见下方 3b1fe21 的 before 文件。待真人试问，禁止把服务模拟当作实听。

**2026-12-27 14:05** codex/bian-cloud-voice / bec3866。14:05:22 bian-turn.service 已启用，独立禁网、本地 socket 出现，内存约 68MB，无重启。观察版尚未接线。docs/V5_DEVICE_VOICE.md 已记录适配器、费用与回退边界。当前 5.0.10 OTA 下载阶段，等待实机 VALID。

**2026-12-27 14:05** codex/bian-cloud-voice / bec3866。/opt/bian/smart-turn-32 新建隔离 venv，onnxruntime 1.23.2 numpy 1.26.4 transformers 4.55.4，官方 pipecat-ai smart-turn-v3.2-cpu.onnx SHA256 2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f。禁网合成短语截断/完整评分 68/38，耗时 196/189ms，未可靠区分。仅做异步监听结束点观察，不控制切段、不延长授权，不向外上传音频。新增 scripts/turn.py、bian-turn.service 和 gateway turn_monitor 开关，5 项关键测试过。板端无回声参考，未开双工。尚未切该观察版，待 OTA 完成。

**2026-12-27 14:02** codex/bian-cloud-voice / bec3866。固件 5.0.10 源码 0fe33cf 双构建一致签名与负载核验通过，2625536 B，SHA256 4c258434a1db51761bd3291bfc26dba1bcc64e3940485d59a90418c1b5341527，ELF a32b85a5acfc01657adc29f33818c51a5516292922259d96bec5cfe74895756f。14:01:55 由 /opt/bian/stage-d81cff6/rover_offer.py 开窗 --idle-reboot，待 0x20000 VALID 及摘要一致后 withdraw 同参数并 unpublish。勿碰串口电源。

**2026-12-27 14:01** codex/bian-cloud-voice / bec3866。已空闲切换 3b1fe21 网关及 /opt/bian/models-20261227/server 的 bian_device_models.py、bian_cosy.py，/etc/systemd/system/bian-models.service.d/speech.conf 开启 Claire，设备/桥重连。固定短句隔离验收走在役 socket 和真实硅基，无设备下发，云 PCM 452ms、缓冲就绪 516ms、首包 579ms、45 帧、最大间隔 62ms。前者不含 ASR/模型及外放。回退用 /opt/bian/stage-3b1fe21/before.service、before.toml、before-adapter.py 对应替换，关 speech.conf，daemon-reload 后重启 bian-models、bian-device。保留预算数据库。

**2026-12-27 14:00** codex/bian-cloud-voice / bec3866。补充 bian_cosy.py 固定端点语音适配与 /speech，BIAN_DEVICE_SPEECH=claire 和 cloud_speech="claire" 双开关。仅限认证模型回答和固定问候，续答受原始 30 秒、6 秒 followup + YES 聊天门控。首包前异常回退本地，播放后不重播。云端十帧一块，提前七帧发。5 项身份、预算、PCM 拼接、撤权、路由测试通过。待隔离进程及上线。

**2026-12-27 13:58** codex/bian-cloud-voice / bec3866。硅基官方接口固定试听 Claire/Anna 首批分别 424/415ms，完成 756/870ms。短唤醒单独合成仅 240ms 有吞字，已从较长固定句中截出完整 Claire 应答，含缓冲 570ms，已听。5.0.10 候选唤醒音更换，回答首次输出等待 7 帧（含压缩队列）或 320ms，新 gap_ms 是两帧间 I2S 写完到下一次写前的最大等待，rx_lost 为未到说话态或入队失败累计。未刷机。试听预扣存放 /var/lib/bian-web-e102106/private/device-speech.sqlite。

**2026-12-27 13:56** codex/bian-cloud-voice 基线 bec3866。主人要求都开启。按上轮预算方案准备硅基 CosyVoice2，官方每千 UTF-8 字节 0.05 元，按北京时间日限 20000 字节（估算一元，含试听，非账户总账单上限），SQLite 预扣失败不退。先隔离对比两种固定音色，未切换服务。

**2026-12-27 13:51** codex/bian-voice-flow / 7e328cb。13:49 实机一轮主人反馈开头快了、中间仍卡、音色不满意。13:49:55 快照 293 收/181 解，接受1、Qwen1、回复1、合成错误0，板端累计 outputs 285→405。ASR 收尾 1854ms，模型 1861ms，首 PCM 4194ms，分段处理至网关首包 8164ms，parts=1 未命中分句，预取等待0，发送迟到峰值2ms。无设备缓冲水位与声学计时，不能排除模型内静音、网络或板端欠载。同期 SSH 重置、桥接短断后恢复，13:50:58 device/bridge 真。只读查硅基目录有 FunAudioLLM/CosyVoice2-0.5B，官网每千 UTF-8 字节 0.05 元，尚未发起付费语音合成。下一步按许可做音色对比，评估板端起播缓冲与欠载统计。

**2026-12-27 13:48** codex/bian-voice-flow / 7e328cb。13:48:17 双次核对 detector=1 且 wakes=5、starts=8、outputs=285 未变，切换 bian-device /opt/bian/releases/002e5ac、/etc/bian-device/gateway.toml voice_flow=true 和 bian-melo 常驻脚本。13:48:26 ready/device/bridge 真、motion 假，5.0.9 仍 VALID、匿名路由 403/401/401/200。未刷机。回退在空闲时用 /opt/bian/stage-002e5ac 下 before.service、before.toml、before.py 分别替换 /etc/systemd/system/bian-device.service、/etc/bian-device/gateway.toml、/opt/bian/voice-melo-20261227/melo.py（确认无后续配置变更），daemon-reload，重启 bian-melo 等 socket 就绪再重启 bian-device。尚待实机验证。

**2026-12-27 13:47** codex/bian-voice-flow / 7e328cb。隔离实跑固定合成句 39 字符，1.5 CPU 上限、548MiB、禁网、无云模型。原整段 5.06s 就绪（6.44s），新三段各 13 字符，首 PCM 1.732s，首个 Opus 包 1.798s，音频 6.78s，预取等待 0ms、最大发包间隔 84ms、迟到峰值 2ms。新低电平最长约 250ms，原约 200ms，不能说长停顿已修好。已听 flow.wav，无满幅样点，合成感仍在。关键路由与取消预取测试通过。13:47:30 在役设备待机，计数与 13:43:47 相同，准备空闲条件切换，未实机复验。

**2026-12-27 13:46** codex/bian-voice-flow / 7e328cb。候选 voice_flow=true 只在已接受的实机聊天启用，中文标点分句，首个短语不单切，单个后续段预合成，保持一个播放封套，提前 3 帧发送；ASR 收尾、模型、首 PCM、首包、预取等待、发送迟到只回报数字。scripts/melo.py 候选 44.1→24 kHz 抗混叠采样，峰值和均方根限制，速度 0.98。仅上传到 voice-melo-20261227/audition，在限内存/CPU、禁网和屏蔽在役 socket 的临时进程用固定合成句对照。未部署。

**2026-12-27 13:44** codex/bian-voice-flow 从已核对远端 7e328cb 建分支，上一任务 codex/bian-voice-quality 0d763c8 已合入，主工作区已快进，保留 4 项原改动。按现场约 13:43:07 至首字约 11 秒，首字后停顿约 2 秒，非同步采样。13:43:36 断线前快照 335 收/219 解，4 段、2 次相对终点、识别 3、1 接受、2 expired、cancelled 1、Qwen 回答 1、replies 1、合成错误 0，板 285 为累计输出，无法定位欠载。Qwen 共用账本 mtime 13:43:10.847，仅作弱旁证。未开 timing、journal，无法追溯各阶段耗时。现网 8a2e7ca 先合成整段、60ms 一帧提前一帧。准备隔离验证分句预取和抗抖，未切服务。

**2026-12-27 13:43** codex/bian-voice-quality / 177ecaa。主人确认听到故事，但音质差，交互仍不自然。第二轮认证快照 13:38:23 Qwen 回复 1、板端累计输出 177。已听固定句合成、编解码对照和两款候选，未听到真实扬声器。参见 [V5 语音与模型](docs/V5_DEVICE_VOICE.md)，含 SSH、服务、发布、试听路径与开源项目取舍。新增远端 audition 子目录用于一次限资源 Kokoro 对比，未接入服务，保留 Melo。当前先查声音来源和分句延迟。无新固件或模型计费探针。

**2026-12-27 13:38** codex/bian-voice-quality 基线 177ecaa。13:36:53 vultr-main bian-device 切 /opt/bian/releases/8a2e7ca。13:37:38 首轮实机已见 accepted=1、model_start=1、qwen_reply=1、replies=1、synthesis_failed=0、板端 outputs 0→126；13:37:43 断线快照 code=0，13:37:55 已重连握手、设备与桥在线、运动关。不能推断真人听清或多轮稳定。WPF 5.0.2+0cef51b 运行，EXE 提取星轨图标，本机和桌面两处快捷方式均指向正确图标。当前无 OTA 报价。网关回退先用 /opt/bian/stage-8a2e7ca/before.service 回到 ec2a754，完全关闭模型和语音变更须恢复 /opt/bian/stage-ec2a754/{before.service,before.toml} 至在役 unit、/etc/bian-device/gateway.toml，daemon-reload 后重启 bian-device，确认握手再停适配服务，勿改网页账本。

**2026-12-27 13:36** codex/bian-voice-quality / 177ecaa。13:33:21 网关 ec2a754 与常驻人声上线，设备/桥在线。主人试问仍仅听“我在”。13:34:10 断线快照 486 帧全解码，8 段，2 个非空识别，0 回复。后段 submit 会取消在途处理，是否触发待计数确认。修正设备半双工已接受直接聊天后拒绝残余收音，以语音开始时间补判原 6 秒内开始的纯聊天，禁止延长工具权限。新增阶段计数，身份/模型关键测试通过。WPF 已正常退出旧版，启动器与本地及桌面 lnk 指向 0cef51b，旧 Hub 父进程已退出但子进程仍占 18110，已按精确路径和进程核实处理。回退备份 %LOCALAPPDATA%/BianV5/windows-pre-0cef51b.ps1。

**2026-12-27 13:33** 13:32:36 实机 509 / 0x410000 VALID 且 ELF 与 5d4e9ae 签名构建匹配。13:32:45 已撤报价、关静态路径。首次 WPF --verify 缺输出目录，已关闭该验证进程并建目录重验通过，5.0.2+0cef51b 在 dist/0cef51b，尚未换启动器。下一步切 ec2a754 网关和常驻语音。

**2026-12-27 13:31** codex/bian-voice-quality / 177ecaa。WPF 5.0.2 新增自绘星轨多尺寸 Art/Bian.ico（16 至 256px），项目嵌入 EXE，主窗口显式加载，托盘通过 ExtractAssociatedIcon 跟随。待 8.0.428 SDK 发布、验证、替换两个 V5 快捷方式图标和启动器。回退保留 dist/2f22a44。

**2026-12-27 13:30** codex/bian-voice-quality / 177ecaa。提交 bian_gateway.py 与 bian_device_models.py 设备路由，显式 device_models=true、登记认证、语音直接寻址、禁共享与文字输入才走私有 socket。普通聊天 Qwen，“深度思考”前缀 AG，分模型只存近期两轮内存，不自动跨模型重试。问候本地短答。身份轮换与 test_bian_device_models（路由/上下文/429/撤权）通过。尚待网关上线与本人实听。

**2026-12-27 13:29** codex/bian-voice-quality / 177ecaa。13:28 bian-models.service 在 /opt/bian/models-20261227 复用 9f3c257 Providers 和 /var/lib/bian-web-e102106/private/gateway.toml，providers.conf 只从在役 web unit 提取两个 LoadCredential 引用，不复制密钥。首启读配置失败，已补 SupplementaryGroups=bian-web-e102106，Unix socket 限 bian-device UID。合成问题走共享日限各 1 次返回 200，Qwen 0.695s，AG 3.725s，未核账单。待接网关，回退停用 bian-models。13:29:24 已开启 5.0.9 --idle-reboot，源码 5d4e9ae 双构建 PASS，SHA256 c1fc27fcb286a86ecd507d8d6fe547f20184d9e84deda4bba2df3be305f91908，ELF 26fde8198f7acebef16ae0885e6b88d6c65e0cac878338f3921c1ce1c7b1b26a。勿断电，等待槽 0x410000 VALID 并撤报价。

**2026-12-27 13:27** codex/bian-voice-quality / 177ecaa。vultr-main 独立 bian-melo.service 已启用，scripts/melo.py 常驻、scripts/melo.sh 走 /run/bian-melo/voice.sock，进程禁网。固定短句输出 99372B 约 0.91s，RSS 等待另核。设备网关尚未切 TTS。回退先将网关换回原配置再 systemctl disable --now bian-melo。计划以同一 Web 配置和日限账本提供设备对话，仅授权已登记语音，默认 Qwen、明确深度思考走 AG，不转发录音。

**2026-12-27 13:25** codex/bian-voice-quality 基线 177ecaa。主人要求直接共用模型架构。已在独立 venv 以 sherpa-onnx 1.12.40、numpy 1.26.4、MeloTTS zh_en 生成固定“我在。”，单声道 24kHz，峰值 14500，前后留 50/60ms。5.0.9 仅替换唤醒人声，待构建、OTA 和实听。模型压缩包 SHA256 826530766943389dad1512371db97997f51676922039268178105d79b5db8217，来自 k2-fsa/sherpa-onnx tts-models。试验脚本 scripts/melo.py 和 melo.sh 冷启 10 秒，不投入逐句使用。准备常驻版本。回退应用为 508。

**2026-12-27 13:23** codex/bian-voice-quality 基线 177ecaa。主人确认能听到“我在”，人声机械。13:20:26 508 在线，cues=1、outputs=0、reconnects=2，当前连接 replies=0，勿将唤醒音算模型回复。机器人 /etc/bian-device/gateway.toml 无 llm/fallback、第三方日限 0、eSpeak NG。独立 bian-web-e102106 配置 Qwen/Qwen3-8B 日限 200，AG gemini-4-hydrogen-low 日限 20，匿名 models 各 401，未验证推理或费用。未迁移授权。vultr-main /opt/bian/voice-melo-20261227 暂存已验 SHA 的 sherpa-onnx vits-melo-tts-zh_en，独立 venv，系统缺 ensurepip，改用校验后 pip 25.3 wheel。未切服务，未 OTA。后续优先替换本地应答和网关人声，修 WPF 未嵌图标与 lnk 指向旧路径。

**2026-12-27 13:18** codex/bian-signed-ota 基线 bef7ed1，实机远程 OTA 验收通过。13:12:58 开窗，507 在线空闲接收提示、自行重启、认证发现，13:16:45 第二次 GET 200 完整 2625536 B，13:17:37 认证回报 5.0.8 / 0x20000 / VALID，ELF 与下方 9f3c257 构建一致。全程 USB 只供电，无串口操作或按键。上一槽保留此前验证过的 5.0.7，没有再次读闪存。13:17:47 已 withdraw --idle-reboot 和 unpublish。两个 bin URL 均回站点 HTML 200，不再返回镜像。13:17:55 网关 /opt/bian/releases/9f3c257 ready、device、bridge 真，motion 假，508 再握手且摘要相同。匿名发现/设备/Hub/陪伴页依次 403/401/401/200。以后按 docs/OTA_READINESS.md 手动发版，无需再接串口。已 VALID 后优先更高版本修复，本轮未做破坏性断电或回滚测试。下一步仍是听不到声音。12:42 主人确认唤醒但未听到，USB 单供电时 MAX98357A VIN 未实测。核对 web-design/wiring_master.html 和 rover/main/boards/bread-compact-wifi-lcd/config.h，先查功放电源、共地和使能，再查 I2S 与喇叭。保持动力隔离，禁止双路并供。第三方模型仍需先确认厂商费用。

**2026-12-27 13:12** codex/bian-signed-ota / bef7ed1。5.0.8 源码 9f3c257，独立双构建一致、签名与原负载验证通过，签名文件 bian-508-9f3c257.signed.bin（本机 %LOCALAPPDATA%/BianV5/recovery-20261226）2625536 B SHA256 389885f76f027009dbad5278b442e10a114a6dc0c61622283705dac1c87aec1f，ELF d82fc19feb577f2c93053013074265da1bbe296f3c068c376215e99469f288b7。13:12:47 确认 507 VALID 空闲，已 stage 并 offer 5.0.8 --idle-reboot。尚未验收，勿断电或碰串口。验收后按 docs/OTA_READINESS.md withdraw 同参数再 unpublish。

**2026-12-27 13:11** codex/bian-signed-ota / bef7ed1。已更新 docs/OTA_READINESS.md 和 rover/UPSTREAM.md，记录授权、双构建、离线签署、公网发布、回读、关窗及故障恢复。旧 HOLD 只适用历史迁移。等待 508 双构建。

**2026-12-27 13:11** codex/bian-signed-ota / bef7ed1。SSH vultr-main 的 bian-device 已切 /opt/bian/releases/9f3c257，配置检查通过、设备认证重连、桥接在、运动关。回退须先撤报价，再还原 /opt/bian/stage-9f3c257/before.service 至 /etc/systemd/system/bian-device.service，daemon-reload 后 restart bian-device（回到 d81cff6）。发布脚本仍在 /opt/bian/stage-d81cff6。待实机 508。

**2026-12-27 13:10** codex/bian-signed-ota 基线 bef7ed1。13:09:49 第二次 HTTPS 完整 2625536 B，13:10:21 实机认证回报 5.0.7 / 0x410000 / valid=1，bridge 在线禁动。首次 USB 仅授权，本次应用为无线下载。13:10:33 已 withdraw 和 unpublish 507，上一槽 506 保留。9f3c257 已通过网关身份关键测试，下一步切网关并验证不经串口的 508 空闲触发。未验证功放与语音。

**2026-12-27 13:07** 13:07 实机正处于首次无线验证，尚未确认 5.0.7。准备第二次 5.0.8 完全远程验证，增加签署应用描述符中的 ELF 构建摘要回报，不能将其误作完整二进制文件 SHA256。仅在 5.0.7 已 VALID 并撤销旧报价后进行，不再通过串口启动下一轮。

**2026-12-27 13:06** 13:05:07 /opt/bian/stage-d81cff6/rover_offer.py offer 5.0.7 在完整 HTTPS 内容核对后启用。13:05:32 USB 只读查到 seq 11/10 VALID，两槽签署匹配。13:06:07 grant-507 内存工具只写授权并回读，六项检查通过收到 NEW，复位 SPI 启动。云端 discovery_auth 累计 2，等待下载及启动确认。不要在更新中切断供电。13:05:05 UTC+8 的 GET 是发布预检，不属于实机。

**2026-12-27 13:04** 13:04:48 设备网关 d81cff6 已切换并恢复握手，备份 /opt/bian/stage-d81cff6/before.service、before-ota.toml、before-ota.conf。新 scripts/rover_offer.py 仅部署运维用。5.0.7 (4ad8f63) 双构建相同，Windows DPAPI 签署、双端验签，签署后 2625536 字节，SHA256 c7f16f9e1373061eb02638c12bfa59ad8b8fc019dda9ecf167d21876ab1a71ee。已 stage 到 OpenResty 独立精确路径，公网 HEAD 200 长度一致，未开放报价。撤销按同目录脚本 withdraw 再 unpublish。待核对实机后一次性授权。

**2026-12-27 13:02** 13:02 固件源码 4ad8f63 双构建中。RAM 专用编译 -DBIAN_GRANT_507=ON（WSL ~/bian-v5-stock/grant-507）已核实打开该标志，校验登记板身份、5.0.6 ota_0 VALID 后仅写入 release_url、release_ver、ota_channel。独立编译默认仍为旧工位工具，切勿混用。设备网关支持一次性空闲检查通知、版本和槽状态回报。tests/rover_release.cc 路径限制及 test_bian_identity 身份、升级提示、撤权测试通过。未写板未发布。

**2026-12-27 13:00** 远程 OTA 优先。codex/bian-signed-ota 基线 bef7ed1，5.0.6 只接受板端预置版本和 HTTPS 地址，现网 1a2b728 无报价。5.0.7 候选以专用 signed-v5 通道和固定 HTTPS 同源路径限制 V5 三段版本，保留 IDF 同签名验证、严格递增、有效槽、试启动回滚、失败版本不重复。认证 WS 仅允许待机重启检查，实际下载仍须重新认证发现。新增运行版本、槽地址、VALID 回报。计划用一次 RAM 工具写入单板 5.0.7 授权后经 Wi-Fi 更新，不写应用槽、不动 eFuse。未发布，待构建、网关和实机。回退先撤报价，保留 5.0.6。

**2026-12-27 12:46** 12:46:05 RAM 测试退出后正式固件已重新连回，hello=4，detector=1，wake_pct=16，mn_frames=112，设备及桥在线、禁动。复验发现 403、设备和桥 401、软件站点 200。未配置无线 OTA。下一步按独立测试听感区分声道配置与硬件供电。

**2026-12-27 12:45** 12:45:15 双槽 11/10 均 VALID，5.0.6 ota_0 和 5.0.5 ota_1 与签署文件读回匹配，检查时未见持久化 output_volume 字段。RAM 独立测试 24 kHz、标准 I2S、32 位、双声道同样本，回报两次写完成，已硬复位。实听等待用户确认。回退须在 USB 独供电、动力隔离并核对注册板身份与签署镜像后用反向限定版本的 RAM 工具切回 5.0.5，不能直接改 otadata。

**2026-12-27 12:43** 12:42:05 实机 wake_pct=16，mn_frames 持续增长。用户确认在叫它，触发一次、cue 提交一次、实际没听到。上行 487 帧均解码，6 段中 empty 5、recognized 1、ignored 6，replies 0；30 秒自动收音截止后自行重连。准备 USB 供电下 RAM 独立外放，WSL ~/bian-v5-stock/check-speaker-506，仅以 GPIO15/16/17 双声道输出固定合成“我在”两遍，测试不写闪存不录音，不能当声音已听到。

**2026-12-27 12:41** 12:41:11 5.0.6 已写入 ota_0，两签署镜像读回均匹配，切换前引导记录 9/10 未变。12:41:42 RAM 工具六项检查通过，收到 NEW 并确认 SPI 启动。12:44:45 前不得复位。12:41:50 公开探测 discovery 403、device 与 hub 均 401、companion 200。当前新槽待握手和 VALID 验证。

**2026-12-27 12:40** 12:40 网关已切至 /opt/bian/releases/1a2b728，哈希核验、--check 与待机检查通过，桥恢复、hello=1。回退用 /opt/bian/stage-1a2b728/before.service 恢复 bian-device.service 然后 daemon-reload 及重启。用户确认动力隔离且仅 USB 供电，COM15 芯片身份、分区、5.0.5 恢复镜像及记录 9/10 VALID 核对通过，备用槽写入中。

**2026-12-27 12:39** 12:38:11 新断开快照 488 解码、segments=5、relative_end=4、empty=4、recognized=1、ignored=5、replies=0。未记录文本，不能认定忽略顺序。修复自动 Vosk 空段消耗唤醒许可，不延长 6 秒时限。test_empty_rover_segment_does_not_spend_or_renew_wake 和 numeric 通过。8249a59 固件双构建一致，两端签名和载荷核对通过，未写板。网关候选 8249a59 因切换时非待机未上线。SSH 核实 offer_release 关闭，rover/main/ota.cc 还要求预置 release_url/release_ver，不可仅开云端报价。普通 USB 接电脑时须关电池总开关，见 docs/bian_rover_kernel_architecture.md 第 91 行，不能仅凭驱动隔离或单个 1N5819 认定可双供电。

**2026-12-27 12:36** codex/bian-wake-input 基线 cf3b8d6。12:34 网关 a93f30f 在线，本次及前次 wakes=0。COM15 已接、用户确认动力隔离。只核对本机加密备份资源分区 index 中 mn7 中文配置，1 个正确唤醒词，阈值 0.25。5.0.5 加载该配置覆盖固件 0.16，之前未核实。5.0.6 移除资源策略覆盖，仅使用编译词和阈值，在注册后设置阈值。新增 wake_pct 表示调用参数（非模型内部读回）和 mn_frames 处理帧计数。计划写 ota_0，保留 5.0.5 ota_1。待双构建、签署、部署、实机及误唤醒验证。

**2026-12-27 10:15** 10:14:40 北京时间已在 vultr-main 上把 bian-device 从 d5581c0 切至 /opt/bian/releases/a93f30f。核对两个文件哈希、--check、待机后切换。10:15:00 实机自动重连成功，hello=1，bridge/device=true，motion=false，待机上传 0。匿名 discovery 403、设备和桥 401、companion 200。未刷机，未改桌面。回退将 /opt/bian/stage-a93f30f/before.service 恢复到 /etc/systemd/system/bian-device.service，systemctl daemon-reload 后重启 bian-device 并验握手。真机分句和听感待验。诊断看 /bian/uplink 或 ?last=1 内 stages.relative_end、overlong、empty、recognized、ignored、synthesis_failed 和 replies。

**2026-12-27 10:13** 分支 codex/bian-vosk-endpoint，基线 2dfecb3。10:13 确认 d5581c0 设备与桥均在线，当前 COM1，无需刷机。5.0.5 前次断开快照有 2 次唤醒与本地提示音提交，最近一轮 251 帧解码，overlong=1，segments=replies=0。实机未分句，噪声原因仍待确认。仅 Vosk 无 guard 自动半双工增加相对静音判据，近 2.4 秒内有至少 120ms 高于尾段中值 3 倍的声音且尾段连续稳定 420ms 时可结束。保留原阈值、15 秒上限和权限。新增 relative_end 计数。3 项端点、超长和断开测试通过。待部署、真人验证，回退 d5581c0，Windows、固件不变。

**00:29 当前有效状态**。硬复位后 00:28:57 网关 d5581c0 的 discovery_auth=3、ws_auth=2、hello=2、device/bridge=true，motion=false。5.0.5 detector=1、local_frames 增长，待机上行 0。截至此时没有 5.0.5 新的现场命中，未验真人对话。下一步只测一次“你好彼岸”停一秒说“你好”，检查 cues（本机 PCM 提交次数）、outputs（其它播放块）、stages 与断开快照，禁止把数字当真人听感。固件 a31c16e、网关 d5581c0、Windows 2f22a44 均在 codex/bian-v5-reconnect，合并核对 git fetch origin main 后 git merge-base --is-ancestor d5581c0 origin/main。第三方仍未开启。

**00:28:40 双槽确认**。COM15 核实 bian 5.0.5 ota_1 序列 10 VALID，5.0.4 ota_0 序列 9 VALID，两签署镜像读回匹配；RTS 复位见正常 SPI 启动。若误唤醒或回归，核实动力隔离、身份与两签署镜像后反向限定 RAM 工具从 5.0.5 切回 5.0.4，禁止擦全片或直接修改 otadata。交接里 12月26日更早的试启动和候选状态已过时。

**00:26:55 实机试启动**。00:25:15 收到工位 NEW 和 SPI 启动，00:25:45 已恢复握手及桥；00:26:11 Windows 已配对在线，设备页旧未连接项消失，保留急停。00:26:55 本地读取 8302 次，唤醒、播放和上行 0 次，尚未确认 5.0.5 听感。设备/Hub 匿名 401、发现403、旧 app 410、软件站点 200。00:28:16 以后待机再查双槽。

**00:24:40 现场**。网关 d5581c0 两文件及旧版哈希核对、配置检查通过，旧连接释放后 00:24:25 上线，桥恢复，回退为 pre-d5581c0.service。5.0.5 两次构建一致，验签及载荷比对通过，ota_1 写入并读回一致，ota_0 5.0.4、引导记录 9/8 未变。

**00:22 网关修复候选**。现场记录无法确认 1006 的具体原因。单独验证当前 Vosk 半双工无 guard 模式的单段 15 秒上限触发会导致连接退出。改为丢弃本次及余下输入直到新 listen，不执行残句，不影响停机与认证。新增 stages 各阶段数字计数与 cues、outputs 白名单，前述诊断脚本打印字段可追加 stages。test_bian_names.Status 的 overlong 和 numeric 两个测试通过。云上以固定合成词验证 eSpeak NG 和 Opus 产生 16 包（不代表实机回复）。固件 a31c16e 构建中。

**00:20:38 实机反馈无提示和回复**。12月27日 00:16:53 断开快照 1006，received=decoded=272、segments=1、listens=1、replies=0。板端累计 wakes=starts=1，sent=283，随后自动重连。出现识别或路由无回复，未确认根因。00:19:42 USB 核实 ota_0 5.0.4 序列9 VALID、ota_1 5.0.3 序列8 VALID 读回匹配。下一版 5.0.5 用本机 SAPI Huihui 固定“我在”合成资源（不是录音，24k mono s16le，约 543ms 含前后静音），960 样点分块输出并累计 cues 和 outputs，唤醒阈值 20 调到 16，监测误唤醒，保持 30 秒硬限。写 ota_1，保留 5.0.4。

**00:16:34 断线恢复实测通过**。00:16:26 确认 detector=1 且 listens/received/wakes 均为 0 后重启 bian-device。8 秒内恢复 bridge=true、device=true，新进程 ws_auth=hello=1，板端 reconnects=1、local_frames=7710、read_failed=sent=0。未人为唤醒，未重启机器人，未恢复收音权限。未验证真人响应。

后续只读诊断，在终端 ssh vultr-main 后执行以下整段。凭据由 systemd 注入，不要打开 env 文件。仅看技术计数，禁止记录原始内容。at 为 UTC Unix 秒。板端统计约 5 秒上报，按本次开机累计，网关 received 等按连接累计。最近断开记录只在该服务进程内存中。若已离线，当前接口 503，查第二条。
```bash
systemd-run --quiet --wait --pipe --collect --property=EnvironmentFile=/etc/bian-device/gateway.env python3 -I -B - <<'PY'
import os, urllib.request as u, json
for suffix in ("", "?last=1"):
    try:
        req=u.Request("http://127.0.0.1:18400/bian/uplink"+suffix,headers={"Authorization":"Bearer "+os.environ["BIAN_LINK_TOKEN"]})
        with u.urlopen(req,timeout=2) as f:
            s=json.load(f)
        info=(s.get("last_disconnect") or {}) if suffix else s
        print("last" if suffix else "live", {k:info[k] for k in ("at","code","board","listens","received","decoded","segments","replies") if k in info})
    except Exception as e:
        print(type(e).__name__,getattr(e,"code",None))
PY
```
判读顺序：local_frames 待机每秒约增 100 只代表读到数据，不能证明声音有效。呼叫后 wakes 不变应查模型命中、有效输入和唤醒词；wakes 增长而 starts 无变化查播放排空与授权；starts 增长后按 captured、encoded、sent、received、decoded、segments、replies 顺序定位。replies 代表发出首包，不证明实机喇叭出声。

**00:15:30 5.0.4 试启动中**。00:14:58 工位 RAM 收到 NEW、SPI 正常，00:15:16 网关在线，00:15:26 设备页可见彼岸机器人、已配对在线、急停入口，旧 Rover 标题不再显示。00:15:14 至 00:15:29 板端 local_frames 从 348 增至 1848，detector=1，read_failed=0，sent=0，待机仅本地处理。公开匿名发现 403、设备/Hub 401、旧 app 410、companion 200。00:17:59 前不复位。待真实语音、断线自动恢复、重启双槽验证。

**00:14:16 现场**。网关 2f22a44 于 00:12:47 上线，回退文件 /opt/bian-v5-stage-20261226/pre-2f22a44.service。WPF 5.0.1+2f22a44 发布并 --verify 渲染通过，旧版正常退出。安装版 runtime/ops/windows.ps1 指向 dist/2f22a44，手动执行 $env:LOCALAPPDATA\BianV5\Start-BianV5.ps1 已启动。回退退出桌面并恢复 BianV5\verify\wpf-2f22a44\before.ps1 到安装版 runtime/ops/windows.ps1，重启同一入口。5.0.4 双构建一致、验签通过，ota_0 读回一致，原槽及引导记录 7/8 未变。

**00:12 开发**。固件 fe4c1ab 主机 voice_path 验证和 RAM 限槽构建通过，双构建中。网关 /bian/uplink?last=1 仅原受权桥可查最近一次断开时间、关闭码、数字统计，内存仅一条，重启清空。当前 /bian/uplink 仍在离线时 503，board 含 detector/local_frames/wakes/starts/captured/read_failed/encoded/sent/dropped/reconnects 和接收时间，replies 仅首个真实音频包发送后计数。test_bian_names.Status.test_board_stats_numeric_only_and_last_disconnect 通过。Windows 5.0.1 页面与侧栏用 V5 pairing 状态，移除旧 /app/ 提示和轮询，不改急停保护。未部署。

**12月27日 00:10 开发中**。基于 2cff84a 建 codex/bian-v5-reconnect，5.0.3 现场未得到回复。23:58:07 到 23:58:45 网关 ws_auth、hello 从 2 增至 3，随后 device=false，失去会话计数，无法确认当时收音。5.0.4 增加待机自动重连、断网撤权、只报数字的麦克风/唤醒/收音/发送诊断，保留 30 秒授权及禁动。计划 ota_0 写 5.0.4 保留 ota_1 5.0.3。后续网关保留末次断开计数、Windows 改用 Hub 配对在线状态，删除旧直连显示。

**23:49:31 当前实机**。5.0.3 硬复位后 23:49:27 已自行接入网关 2e99cc7，discovery_auth=3、ws_auth=2、hello=2，桥在线、禁动，Windows 刷新已配对在线。待机 0 帧。下一步只需现场说“你好彼岸”，等短音和聆听后说“你好”，同步看 /bian/uplink 数量。等确认模型服务商与费用，不得默认批准。任务分支 codex/bian-v5-smooth-speech，合入状态用 git fetch origin main 和 git merge-base --is-ancestor 2e99cc7 origin/main 核对。

**23:48:48 双槽已核实**。COM15 读回 ota_1 序列 8 VALID，bian 5.0.3，ota_0 序列 7 VALID 保留 5.0.2，两份签署镜像均核对匹配。RTS 硬复位后见 SPI 启动。23:48:09 复位前网关 received=0，未验真人听感。需要回退时按工位流程反向限定有效 5.0.3 到已验证 5.0.2，复核身份、隔离动力、签名与镜像后由 RAM 工具切槽，禁止直接改 otadata。

**23:46 试启动在线**。23:45:58 网关发现 2、ws_auth 1、hello 1，23:46:08 Windows 已配对在线。23:46:26 待机 received=0，禁动。未取得听感结论。用户需要流畅自然对话，切勿把连通、时钟测试或提示音替换等同达标。

实时对话实施顺序（尚未启用）
1. 在设备专用网关内独立实现实时语音通道，沿用注册、权限、配对、撤权和匿名计数。仅本地唤醒后限时开麦，静音、断开、撤权、超时立即停止上行及丢弃旧轮输出。禁止下放控制权、共享私人信息或保留音频。禁动不变。
2. 待用户确认百炼地域及试用预算后再配置独立凭据。参考 https://help.aliyun.com/zh/model-studio/qwen3-5-omni-flash-realtime 和 https://help.aliyun.com/zh/model-studio/model-pricing 。试用建议累计 5 元，非每日额度。必须能限定单次音频、历史和最大输出，调用前持久化预扣上限，按实际 usage 结算，中断未回报不退，余额不足或计价不明拒绝。未经确认不计费。
3. Opus 上行解码后分块送入实时模型，首个音频增量到达即组帧下发，避免整轮识别、整句合成串行等待。真实环境短句连续三轮，目标从停说至听见首字中位数低于 1 秒、无首字丢失、无断音、无重复唤醒。分别计时端点、模型首包、首帧发送，真实听感由现场确认。当前板无已验证回声参考，先保留半双工。要自然插话须单独验收 AEC、误触发和立即停止扬声器，失败保持关闭。

**23:45:19** RAM 授权试启动收到 NEW，已见 SPI 启动。23:45:40 网关收到首次有效发现；匿名探测 discovery 403、device 和 hub 401、旧 app 410、companion 200。23:48:20 前不得复位。待 hello 和槽 VALID 核查。

**23:44:37** ota_1 5.0.3 签署镜像写入并读回匹配，原槽及引导记录未改。下一步 RAM 工具仅允许从有效 5.0.2 切到 5.0.3。

**23:44 网关已切换**。ssh vultr-main，/opt/bian/releases/2e99cc7。核对线上 19ed2bc 和新文件 SHA256，--check 通过，重启 bian-device 后桥恢复，禁动。回退将 /opt/bian-v5-stage-20261226/pre-2e99cc7.service 复原至 /etc/systemd/system/bian-device.service，daemon-reload、restart bian-device 并核对桥和设备。固件 717248d 双构建一致，签署后验签与载荷比对通过，COM15 初始记录 7/6 均 VALID，写备用槽中。

**23:43 网关候选**。仅 button-half-v1 非流式有声回复给板端切换预留 1 帧，单调时钟提前 1 帧供给，阻塞后限制追帧，尾部等播完再 stop。test_bian_turns.Turns.test_fixed_packet_clock_moves_end_without_moving_six_second_budget 通过，模拟时钟不等于真人延迟。tests/rover_voice.cc 通过。固件源码 717248d。候选阿里云百炼 Qwen3.5 Omni Flash Realtime，未外发、未付费。后续需确认供应商和总预算、独立授权、限制历史和用量、禁用工具调用，再评估回声与打断。

**23:40 5.0.3 制作中**。现场确认 5.0.2 本地“我在”断续、互动慢。COM15 已重连并确认动力隔离。codex/bian-v5-smooth-speech 基于 e8b25f6，移除合成 OGG 和开麦后的重复提示，单次 150ms PCM 加 60ms DMA 静音尾，保留半双工和限时授权。计划仅写 ota_1，保留 ota_0 5.0.2。云上核实 eSpeak NG、无对话模型、第三方预算 0。用户要求先确认服务商和费用，未批准具体商家或支出。验收分本地提示、收到上行、说完至首字、连续多轮及断网恢复。

**23:30:52 最新状态**。23:30:34 读回 ota_0 序列 7 VALID、项目 bian 5.0.2，ota_1 序列 6 VALID 5.0.1；两份签署镜像均匹配。硬复位后正常启动，23:30:50 云端有效发现累计 7、认证 WS 和 hello 各 5，设备和桥均在线，状态工具已声明，禁动。Windows 刷新仍已配对。上行计数仍为零，尚无现场听到本地确认音或语音回复的证据。下一步先问现场“你好彼岸”后有无“我在”和聆听提示，再按 /bian/uplink 的 received、decoded、segments 区分音频输入、识别、下发。不访问对话内容。无反应需添加板端仅计数的模型初始化、麦克风读取、命中与播放诊断。不要重复刷入相同版本。

**23:28 5.0.2 试启动**。23:27:03 RAM 工具身份比对通过、收到 NEW，单次 RTS 正常 SPI 引导。23:27:45 云端 discovery_auth=6，ws_auth=4，hello=4，device=true，motion=false。23:28:03 Windows V5 刷新显示已配对在线。待机计数为 0。待主人现场测试“你好彼岸”→本机提示“我在”→说“你好”。还要等试启动 180 秒后核对记录及真实重启。

**23:26:28**。137995c 两份构建一致，原签名密钥签署后独立验证通过，%LOCALAPPDATA%/BianV5/recovery-20261226/bian-502-137995c.signed.bin。USB 确认登记硬件、16 MiB 和 5.0.1 当前签名镜像匹配。只写入 ota_0，读回通过，ota_1 和原启动记录未变。待切槽。

**23:24**。固件 137995c 源码在 Ubuntu ~/bian-v5-stock/source-502，双构建输出 ~/bian-v5-stock/137995c，USB RAM 切槽工具在 factory-uart，仅允许从有效 5.0.1 切换至 5.0.2，NVS 只读。主机 g++ -std=c++17 -Irover/main tests/rover_voice.cc 验证静音、非待机、播报、零 epoch 拒绝上传及正常授权通过。确认资源动作、拼音、文本均匹配，模型阈值 0.25。详见 docs/UPLINK.md。切换后要区分本地提示、上行帧、成句和真实播报。

**23:22 免按键唤醒**。codex/bian-v5-button-audio 基于 b0fb075。用户不方便按 BOOT，5.0.1 在线但 0 帧。重新接回 COM15。只查备份中资源目录，确认 mn7_cn 和“你好彼岸”。5.0.2 开发中，启用本地 MultiNet，待机音频用 epoch 0 仅给本地检测，禁止发送唤醒音频。内置本地 eSpeak NG 合成“我在”（非录音），播完再开放有时限的语音会话，发 detect 事件不发唤醒文本。保持禁动和静音撤权。去掉空闲 120 秒错误判掉线逻辑，仍检查传输状态与发送失败。未刷入，回退保持当前 5.0.1，待双构建验签和实机确认。

**最新有效状态 23:14:58**。USB 复查双槽记录 ota_0 序列 5 VALID（bian 5.0.0，f50bf01）、ota_1 序列 6 VALID（bian 5.0.1，f37941f）；两份签署镜像读回匹配。23:14:41 正常硬复位后 23:14:49 云端认证发现累计 4，23:14:56 认证 WS 3、hello 3、device=true、motion=false。Windows V5 刷新后仍显示已配对在线。正常启动这次约 20 秒含观测间隔。实机云端链路与配对已验，接下来优先验证真人短按 BOOT 后能否聆听、出声及打断，再安排启动时延、中文质量、免按唤醒和持续稳定性。模型未启用、禁动、未开放 OTA。无须接回旧服务。旧工作区和加密备份保留，不是运行依赖；源码仍含旧历史资料、开源字体组件和服务内部协议路径。未做整库删除或全盘清理。以下时间快照如与本段冲突以本段为准。

**23:14 已观察 5.0.1 首次握手**。23:13:15 网关有效发现累计 3、认证 WS 2、hello 2，device=true，motion=false，23:13:17 Windows 刷新后显示已配对并在线，无需重新授权。启动至握手约 120 秒，偏慢待查。23:14:04 只读 /bian/uplink 统计显示状态工具已声明，解码帧 0、分段 0，尚不能认定语音可用。仅查询技术计数，永不输出认证信息或语音内容。

**23:12 双 V5 槽**。23:10:26 写入 5.0.1 后再次核对签署镜像读回、ota_0 5.0.0 和 otadata 未变，板上无旧 3.2 应用槽。23:11:15 安装器返回 NEW，主机触发一次 RTS 硬复位，见 SPI_FAST_FLASH_BOOT。23:12:34 未新增 hello，等 180 秒后核对 ota_1 真实状态。正常启动必须增加有效发现、WS 和 hello 并再核对 Windows 在线。旧 3.2.0 只在加密备份，严禁恢复旧运行链。生产 CSV 保留签发时的原字段标签，RAM 安装器按值映射至 bian_board、bian_ws、bian。不能将历史 CSV 直接覆盖到实物。

**23:09 清理和升级**。23:07 已移除当前用户 Run 的 BianRoverServer，改用 Startup 中的 V5 快捷方式。旧守护用专属停止标志退出，Windows 和 WSL 未再监听 8000/8003/8010，18110 新桥保持。旧版桌面进程按 PID 与路径退出，五个桌面旧入口移到 %LOCALAPPDATA%/BianV5/retired-launchers-20261226 并加 .disabled，不要恢复运行。未清理共用 WSL、私人资料或其他工程。23:08 vultr-main 对 bian.hclogo.cn 的旧 /app/、/xiaozhi/ota/、/xiaozhi/v1/ 取消旧映射并返回 410，OpenResty 验证并优雅重载，公网域名本机 TLS 检查三者 410、V5 403/401/401、独立软件站点 200。原配置仅作差异恢复在 /opt/bian-v5-stage-20261226/before-retire-legacy.conf。功能回退以 V5 为限，不恢复旧协议。V5 5.0.1 对应 f37941f，Ubuntu ~/bian-v5-stock/source-501 和 f37941f，双构建一致，当前用户密钥签署 bian-501-f37941f.signed.bin，独立验签及载荷核对通过。23:09:26 开始写入 ota_1，RAM 工具已限定有效 5.0.0 至 5.0.1。

**23:06** 用户明确所有运行链路用新逻辑，不加旧兼容。移除固件的编译时 OTA 默认地址回退、配网页改旧 OTA 入口和显示层旧域名特例，配网名改 Bian。只有经登记的 bian/ota_url 与 bian_ws 用于连接。按新要求清理专用旧服务与启动项，隔离保留加密恢复资料和无关工程。a9d4e54 是中间版本，不刷入。

**23:05 V5 5.0.0 确认有效，继续 5.0.1**。23:03:44 USB 读回 ota_0 序列 5 VALID，镜像匹配 bian 5.0.0，ota_1 序列 4 VALID。正常重启后 discovery_auth=2，ws_auth=hello=1，Windows 先前已配对。用户按 BOOT 未进入聆听，未观察到新握手。检查发现正常启动只发现，按键新建连接还撤销刚发出的授权。5.0.1 改为启动协商一次 WSS 不开麦，保留新按键首次连接期限和断线撤销，tests/rover_voice.cc 加冷启动检查。用户同意让 5.0.0 作机内回退、3.2.0 留电脑加密备份，5.0.1 写 ota_1。等待验证，未写入修复版。

**23:02 实机和 Windows 已接通**。22:56:50 NEW 后等待 180 秒，23:00 串口查到记录仍为 (5, NEW) 和 (4, VALID)，说明安装器发出重启请求未完成正常启动。USB 硬复位观察到 SPI_FAST_FLASH_BOOT，23:00:31 首次认证发现，23:00:41 云端 device=true，rover_events 为 1/1/1，motion=false。未用模拟设备。主人批准配对，打开 Windows V5 设备状态确认窗口后，23:02:05 刷新复核已配对、当前设备在线，未打开共享。当前实机应用 bian 5.0.0 对应 f50bf01，RAM 安装器 1dede98，仅 USB。下一步核验试启动窗口结束后的 ota_0 VALID、重启、按键真实语音和 72 小时观察。不要重复注册、重刷、重置或再次配对。

**22:58 试启动待查**。安装器已确认只有 RAM 应用的逻辑容量小于物理值。现在先读 ESP32-S3 的物理容量核准 16 MiB，再在 RAM 中同步 IDF/ROM 容量，保留验证器。22:56:50 收到 BIAN-FACTORY-NEW，专属新键写入和读回一致、板端镜像验证通过并申请切到 ota_0。用户报告显示动画，云端截至 22:58:46 发现认证、WS 认证、hello 仍 0。待试启动 180 秒后核实记录，切勿将 NEW 视为已接通。

**22:50:56 实机已写入未切槽**。f50bf01 双份构建在 ~/bian-v5-stock/f50bf01，载荷一致，使用同一受保护签名密钥签名，IDF 6.1 和 Windows 4.8.1 验签通过，成品同备份目录 bian-500-f50bf01.signed.bin。仅写入 ota_0 0x20000，读回匹配，确认 ota_1 与 otadata 未变，旧 3.1.0 槽已被替换，3.2.0 仍有效。下一步见 scripts/rover_factory/README.md。

**22:47**。scripts/rover_factory 改为 UART0 43/44 默认控制台，单独编译 IDF APP_BUILD_TYPE_RAM（~/bian-v5-stock/factory-uart/build/bian_factory.bin）。只读试载返回 BIAN-FACTORY-READY，已复位，未下发身份或写闪存。新版本在试启动状态下主动协商一次 WSS，不触发 listen，仍由原有效会话和音频参数检查决定是否标记 VALID。避免 180 秒内必须手动触发语音。须重新构建、签署，22366e9 仅作旧候选。

**22:45**。Ubuntu ~/bian-v5-stock/source 对应 22366e9。isolated-500 下两套固件一致，临时签名/篡改拒绝/合成 NVS 验证通过。实用签名由原 Windows 账户新建专用密钥，%LOCALAPPDATA%/BianV5/recovery-20261226 中 rover-owner-v1.dpapi 仅用 CurrentUser 恢复，严禁输出或提交。rover-owner-v1.pub.pem 配合 IDF 6.1 的 scripts/build_rover.py --verify 已验过 bian-500-22366e9.signed.bin（2625536 字节，载荷一致）。备份同目录。断开后重新枚举 COM15，22:42 仍在旧 ota_1。ROM 只读核实板地址登记匹配，未开硬件 Secure Boot 或 Flash 加密。新增 scripts/rover_factory 仅供一次性 RAM 载入，不得刷入。首次内存握手无响应，未发送登记或写入。切换前先核对串口握手、槽位和签名。

**20:08 USB 安装准备**。用户已明确接受 V5 暂时仅按键、禁动，先接通云。离线比较实机引导与活动应用均逐字节等同 Ubuntu ~/build_xiaozhi/build 归档，旧 sdkconfig 开启回退，未演练物理回退。已将新固件与登记生成器的身份命名空间分离为 bian_board、bian_ws 与 bian，避免旧版读取 V5 凭据，存量离线 CSV 只变更命名空间映射，不重签。首轮 b612102 不得刷入，改用隔离后的构建。构建在 Ubuntu ~/bian-v5-stock/source 干净检出，从同级 env-v5.sh 载入环境。

**20:05 USB 备份完成**。用户再次确认读写和现场条件。CH343 COM15 实测 ESP32-S3 QFN56 v0.2，16 MiB 整片 16777216 字节，读完自动复位，20:05:32 旧版已重新联网。用 scripts/ota_preflight.py partitions 和 esptool 镜像校验确认新旧布局一致，引导器、ota_0 小智 3.1.0、ota_1 小智 3.2.0 校验通过，两条 OTA 记录为 VALID，当前运行 ota_1。未证明物理回退或正式签名。备份仅在本机 %LOCALAPPDATA%/BianV5/recovery-20261226/full-flash.dpapi，限原 Windows 用户用 ProtectedData.Unprotect 及 CurrentUser、空附加熵在受控内存恢复，已解密逐字节比对，移除临时明文。严禁上传，禁读私人内容。尚未写板。独立 Ubuntu SDK v6.1 全部 24 个子模块一致，28 项锁定组件通过 tests/rover_stock.py。字体组件 78/xiaozhi-fonts 仍在清单中，未沿用小智服务。源码归档缺 Git 记录，双构建改用下述分支的干净独立检出。

**20:01 进行中**。主人确认允许读写，仍需先完成可恢复备份和独立新固件验收。19:58:45 在 COM15 发起 esptool 只读整片备份，未做写入。Windows 本人专属 ACL 目录 %LOCALAPPDATA%/BianV5/recovery-20261226，未验完前请勿重复占用端口。rover/CMakeLists.txt 改为 bian 5.0.0 区分旧车，历史验收不沿用。WSL Ubuntu 的 ~/bian-v5-stock 下 SDK fff9895c 已取回，子模块和组件正在准备，Python 3.12.16 已装全锁定依赖、IDF 检查通过，约束文件摘要符合。cd ~/bian-v5-stock && source env-v5.sh，源码 src-500 由 git archive 原始 LF 导出，工具只读复用匹配的 Xtensa、ULP 和 ROM。未发行或安装候选。

**2026-12-26 19:57 新固件替换优先**。codex/bian-v5-board-replacement 基于 9f63e43。用户已明确用本仓 rover/ 直接替换旧工程，禁止开发旧固件兼容层，旧镜像只用于恢复。新功能在 V5 实现。Windows 在接线前仅 COM1，接线后新增 CH343 COM15，驱动正常，尚未打开串口或确认芯片。串口操作前确认 OTA 空闲、动力隔离和重启备份许可。Windows 只读工具为用户目录 .espressif/python_env/idf5.3_py3.11_env/Scripts/python.exe -I -B -m esptool（4.8.1）。不要打印标识、内存或 NVS，不上传备份。WSL Ubuntu 独立备料目录 ~/bian-v5-stock，开始获取 rover/UPSTREAM.md 锁定 SDK 和 Python 环境，不改 /opt/esp 或旧项目。没有写板、修改云端或停止运行服务。

**实机现场进度 18:19–18:21**。分支 codex/bian-live-rover-baseline 基于 8548860。主人已确认在场联网。18:19:34 对既有目标只读 GET /api/status 成功，3.2.0、编译 22:30:38、运行 ota_1、下一写入槽 ota_0，吻合旧版接口与历史记录。下一写入槽是否可启动未知。18:20 邻居表硬件地址与云端登记一致，不能代替身份认证。Windows 桥正常，18:13:11 起至首次现场查询，云端三项有效事件均为零。旧工程 912f021 发现请求缺新认证头，不可只换 URL。未查明实际旧语音后端。
- 详见 [现场核对和首次迁移条件](docs/OTA_READINESS.md)。优先协调 OTA 会话归属和可恢复的维护通道，电脑只枚举 COM1，未确认 ESP32 串口。暂不写身份、改路由或刷机。此批只有文档与只读核对，无服务或设备改动，无运行回退需求。

**18:13 部署记录**。vultr-main 上 bian-device.service 自北京时间 18:13:11 起使用 /opt/bian/releases/19ed2bc（复制 18c5705 运行包，仅替换网关并加离线检查脚本）。配置预检通过，云端 ready、voice_configured、bridge 均真，Windows 18110 桥已恢复且协议兼容。18:13:38 设备与运动均为假，rover_events 三项全零，仅覆盖重启后 27 秒。公网匿名发现 403、设备路径 401、旧 /app/ 200。未访问实机、未刷机、未改配对。下一步等待主人确认设备在场联网及 OTA 空闲，再只读检查旧 /api/status 中的版本、编译时间、运行与备用槽。首次迁移仍 HOLD。回退前确认设备不在线且单元仍与 /opt/bian-v5-stage-20261226/next.service 一致，将同目录 pre-19ed2bc.service 恢复为 /etc/systemd/system/bian-device.service，systemctl daemon-reload 后只重启 bian-device，核实双端桥。

**机器人优先，2026-12-26 18:12**。codex/bian-rover-preflight 基于 7baccb0。只读参考相邻 bian-update-audit-5ce08fe-ota/docs/OTA_OFFLINE_EVIDENCE.md，12 月 24 日 23:38:31 旧车 3.2.0、ota_1、备用 ota_0、编译时间 22:30:38，仅为历史。候选同版本号，rover/sdkconfig.defaults.esp32s3 默认禁唤醒、底盘只停。当前电脑仅枚举 COM1。禁止通过旧 OTA 脚本跨项目刷入或全量覆盖 NVS。先核对现场与 OTA 占用，按 docs/OTA_READINESS.md 分开验证旧版、唤醒、手控、签名和回退。
- 在 vultr-main 的 /opt/bian-v5-stage-20261226/auth-check 下用 systemd-run --property=PrivateNetwork=yes --property=ProtectSystem=strict --property=EnvironmentFile=/etc/bian-device/gateway.env 指定同目录为工作目录，用 18c5705 的 .venv/bin/python -I -B scripts/check_rover_enrollment.py /etc/bian-device/gateway.toml /var/lib/bian-enrollment/*.csv https://bian.hclogo.cn/bian/discovery/ wss://bian.hclogo.cn/bian/device/v1/ 。仅限管理员和唯一新登记 CSV。已核对客户端、令牌摘要、注册、无报价与路径一致，设备标识格式正确，未证明实物匹配。合成正常、错路由、有报价、吊销检查通过。
- server/bian_gateway.py 新增回环 /health 的 rover_events。discovery_auth 为注册鉴权的发现请求，ws_auth 为已认证升级到 WS，hello 为完成有效握手。仅进程内累计，重启归零，无设备 ID 或内容。tests/test_bian_identity.py 三项通过。rover/main/protocols/websocket_protocol.cc 按需打开音频，device=false 只表示此刻无活动设备。不要拿测试身份或主动探测污染计数。现场按键前后比较增量和 Windows 候选，主人明确确认配对后再验收。

**交接仅维护本文件**，方案见 [V5 发行手册](docs/V5_RELEASE.md)。已核对并移除桌面的重复交接文档，保留 V5 启动快捷方式。分支 codex/bian-v5-voice-handoff 基于 238e33c。合并号以 git log --first-parent origin/main 为准。

用户明确要求全新注册、不迁移旧设备凭据。codex/bian-v5-cloud-auth 从 17c38e8 开始，9b1e28b 收录生产站点四份授权源码和回归，18c5705 修复只读注册库检查，3c5888f 记录生产入口及切换状态。软件站点未换包，软件身份、网页资料、预算和授权库未修改。长期软件授权与设备身份严格隔离。

- 2026-12-26 17:18 北京时间，已在 vultr-main 安装并启用 bian-device.service。代码 /opt/bian/releases/18c5705（9b1e28b 包加只读注册库修复），独立 Python 3.12 和 libopus，专用低权限用户 bian-device，配置和只读注册库在 /etc/bian-device，systemd 单元在 /etc/systemd/system/bian-device.service。配置父目录无需给服务写权限。9b1e28b 不能直接回退运行，它在只读父目录下启动失败。标准源码清单见 scripts/bian_kit.py，设备精简包不含软件 UI。
- OpenResty 在 /opt/1panel/www/conf.d/bian.hclogo.cn.conf 的 HTTPS 块加入 runtime/ops/openresty-device.inc 中三条精确路径。旧 /app/、/xiaozhi/ 和聊天站点保持原样。受信发现 https://bian.hclogo.cn/bian/discovery/ 转到回环 18403；设备 wss://bian.hclogo.cn/bian/device/v1/ 和电脑 wss://bian.hclogo.cn/bian/hub 转到回环 18400。未开放内部诊断。改前配置在 /opt/bian-v5-stage-20261226/pre-v5-bian.conf，仅用于差异对照。回退只移除这次新增三块，先 docker exec OpenResty nginx -t 后再优雅 reload。不要覆盖他人后续配置。
- 已用唯一匹配的板级硬件标识和全新 UUID、设备密钥、桥密钥创建独立注册。没有复用旧授权、没有把测试身份上线。vultr-main 的 /var/lib/bian-enrollment 为仅管理员可读的线下交付目录。仅由 OTA 负责人借受控渠道准备新板配置，不得打印、提交、重签、整块覆盖在用 NVS 或向聊天粘贴。设备密钥与桥密钥严禁混用。设备未写入、没有开 OTA 报价。**不要重复注册。**
- Windows 的桌面「彼岸 V5」已启动 b41e2d0 正式构建。用户专属 DPAPI 保护电脑桥凭据，Start-BianV5.ps1 仅在 Hub 启动时注入，桌面不继承。18110 和云端 18400 两侧均观察到 ready=true、bridge=true、pairing_protocol=compatible。17:54 云端 device=false、voice_configured=true、motion=false。电脑桥已通，未配对真车。当前禁用共享、运动、应用外部调用和升级报价。云端软件伴侣仍独立，不共享设备桥。旧 4.2 和 WSL 仍为在役语音。回退本机时退出 V5 托盘，恢复 data/local-only.toml 到 data/hub.toml，再用 Start-BianV5-local.ps1。不要强杀同名旧程序。
- 关键验证已完成。临时身份授权 16 项通过，包括重启、按提供方隔离、撤销、旧页面失效及换码。node --check、只读注册库单测通过。/opt/bian-v5-stage-20261226/auth-check 是隔离测试目录，临时 Caddy 在 tools/usr/bin/caddy。tests/proxy_offline.py 只对测试 localhost 使用回环解析器，保留 TLS 校验，发现、WSS hello、桥接和拒绝路径通过。生产公网匿名访问新路径依次为 403、401、401，旧页面和聊天页均 200。云主机本地通过实际 TLS 入口带新注册身份查询发现返回 200，地址一致且无固件报价。此检查没有用模拟端冒充已连接的实机。生产站点登录、真人模型、设备出声未验。
- 核对状态可执行 ssh vultr-main 'systemctl is-active bian-device bian-web-e102106'。只读云端回环 http://127.0.0.1:18400/health，只查看 ready、bridge、pairing_protocol、device、voice_configured、motion。不要输出服务环境或私人数据。停用新设备入口时先确认安全停机和回退，按需 systemctl disable --now bian-device，不动软件服务。
- 17:54 在 vultr-main 的 /opt/bian/voice-20261226 安装 Vosk 0.3.45、vosk-model-small-cn-0.22 与源码编译的 eSpeak NG（4870adfa25b1a32b4361592f1be8a40337c58d6c，cmn）。按 docs/LOCAL_VOICE.md 校验，网关服务用户 --check 通过。/etc/bian-device/gateway.toml 已切换 voice-candidate.toml，require_voice=true，cloud_calls_per_day=0，无对话模型。只重启 bian-device，云端状态见上，Windows 18110/ready 再次确认桥已恢复，软件站点服务 active。若需回退，确认无设备、当前配置仍与候选一致后在 /etc/bian-device 内用 cp -p pre-voice-20261226.toml 到临时文件，原子替换 gateway.toml，systemctl restart bian-device，核实两端桥恢复及 voice_configured=false。
- 隔离目录 auth-check 的 tests/voice_offline.py 原先没配对和只读工具，状态查询被正确拒绝。已接入 status_peer，验证真实回环配对、模拟工具调用和读数，未改生产权限或放松门槛。复验用服务账户、PrivateNetwork、独立库路径和合成 Opus。五项必测通过（中断、同连接问候恢复、状态、两项忽略），首包约 2.2 至 5.4 秒。十项中目标达成 5、准确转写 3，严格质量不合格。自动称呼漏听，急停听成几杯，前进误听仍忽略。不得依赖语音停车，保持禁动。结果仅限隔离环境，未证明生产语音往返或实机质量。
- **下一步** 与 OTA 工作线核对新身份写入及可恢复方案，不重复发证。并行按 docs/LOCAL_VOICE.md、docs/ACOUSTIC.md 复核识别和时延，先解决称呼与漏停，独立验收硬件停机。对话模型另按 docs/BIAN_RUNTIME.md 核对资源、授权和预算。真车接通后本人重新确认 Windows 候选；实测断开电脑后的语音、打断和恢复，再整合陪伴、显示、独立手控与停机。不要为追求进度恢复旧凭据或降低 TLS 要求。

## 历史基线（12 月 26 日 17:05 前）

- 主仓 https://github.com/hclg/bian-avatar-hardware 。2026-12-26 17:04 已核对远端 main 包含合并提交 39485996deeba1a0c361d04a278e07d7b3d0f223。集成分支 codex/bian-v5-integration 提交 b41e2d05be542df55768ca695238e446871a197f，父提交 3aeefede 和 2150fd37，含 codex/bian-chat-receipts 的 b1b71d25。后续文档分支 codex/bian-v5-handoff。实时主线用 git ls-remote 核实。
- 此轮解决 9 处合并冲突。新版桌面 5.0.0，独立单实例标识，启动器校验本次 launch 与 runtime，保留新版认证和云端面板，快捷问候与北京时间逻辑进入独立模块。旧镜像不在独立发行清单。源码仍有历史兼容和未迁移功能。
- 项目根目录 C:\Users\HCLG\Projects\bian-avatar-hardware 的 main 已从 4a4e044 快进到 238e33c。四处既有本地改动均保留。新开发先 git status 和 git fetch origin main，再另建 worktree。
- 并行 OTA 与视频陪伴由其他会话推进。先核对它们交付的分支和提交，勿改其目录或服务。早期 codex/companion-flow 的 c373e39 只是隔离工作记录，不能当作已合入或已上线。
- 旧固件历史仓 xiaozhi-esp32 的 main 为 912f021。12 月 26 日 16:01 本地发现日志上报 3.2.0，12:13 有真实配对语音会话，12:16 断开。未直接查询运行槽、编译标识、镜像摘要和资源版本。候选 rover/ 也可能标 3.2.0，默认禁动，不能据版本号认定相同或直接刷写。
- 本次没有刷机、行驶、改现网授权、切机器人路由、停旧服务或清理旧依赖。旧版桌面 4.2、8010 Hub、8000/8003 转发和 WSL app.py 保留。上次核实旧云端两个小智入口均为 502，旧手控网页 200。旧 SSH 隧道持续重试。

## 本机独立运行（命令仍适用，状态见顶部）

桌面快捷方式「彼岸 V5.lnk」。Windows PowerShell 可按以下方式复核。不要读取会话正文或打印环境变量。

```powershell
$b = "$env:LOCALAPPDATA\BianV5"
$v = "$b\releases\integration-01"
$py = "$v\.venv\Scripts\python.exe"
$env:DOTNET_ROOT = "$b\sdk-pinned"
$env:PATH = "$env:DOTNET_ROOT;$env:PATH"
Get-Process Bian_Desktop_V4 -ErrorAction SilentlyContinue | Select-Object Id,Path,Responding
Invoke-RestMethod http://127.0.0.1:18110/ready -NoProxy | Select-Object runtime,ready,bridge,pairing_protocol
# 未运行时从桌面快捷方式启动，或在交互式 pwsh 中运行
# & "$b\Start-BianV5.ps1"
```

- 17:02 核实 localhost:18110 为 standalone，ready=true、bridge=false、pairing_protocol=offline。仅本机独立模式，无本机通用模型、机器人配对或云端桥，云端面板须本人授权。未开启远程应用、运动或共享。旧 8010 仍供实机使用。两版并存时热键可能由旧版占用。
- 入口 Start-BianV5.ps1 设置受信来源 https://bian-chat.hclogo.cn 和独立 .NET，调用 runtime/ops/windows.ps1 -Personal。启动时生成临时桌面令牌，不落盘。安装目录自有 data/hub.toml、data/hub.sqlite、checksums.json。首启进程为提交前同源构建，元数据标 3aeefede。已重编 5.0.0+b41e2d0 并验证渲染，因旧进程锁定目录，安装版启动脚本指向 dist/b41e2d0 下的同名 EXE，17:18 已切换生效。仓内脚本仍使用标准 dist/desktop。不要强杀同名旧进程。
- Python 3.12.14，依赖按 runtime/requirements.lock 校验，aiohttp 3.14.5、psutil 7.2.2。独立 SDK 8.0.428，Desktop Runtime 8.0.34。系统 8.0.400 不符合 global.json。软件包可从本机 wheels 目录离线准备。新发行用 scripts/bian_kit.py 和 docs/OPERATIONS.md，不将安装目录、二进制、私有配置提交。

## SSH 登录和云端

在有授权的原 Windows 用户环境中使用 OpenSSH，别名由用户目录 .ssh/config 管理，依赖已有代理或私钥。禁止打印或复制私钥、软件码、令牌、数据库内容和完整配置。换机需先让管理员配置本人 SSH 权限并核实主机指纹。禁止忽略主机密钥校验。

```powershell
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes vultr-main 'date -Is; systemctl is-active bian-web-e102106; systemctl show bian-web-e102106 -p WorkingDirectory -p ActiveEnterTimestamp'
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes vultr-biz 'date -Is; docker ps --format "{{.Names}}" | grep bian'
```

- 当前主机是 vultr-main，业务机 vultr-biz。旧 gcp-tokyo 文档已过时。业务机 bian-control-hub 容器不能当作新版设备网关。主机系统时间 UTC，换算北京时间加 8 小时。
- https://bian-chat.hclogo.cn/companion/ 是生产软件站点。OpenResty 配置在 /opt/1panel/www/conf.d/bian-chat.hclogo.cn.conf。反代至回环 18371。生产服务 bian-web-e102106.service，目录 /opt/bian-web-e102106/app，入口 server/bian_runtime.py，启动逻辑在上级 ops/live_launch.py。私有状态根目录 /var/lib/bian-web-e102106/private。旧手控 https://bian.hclogo.cn/app/ 与 OpenClaw 共域，不能整站覆盖。
- 12 月 25 日 14:37 生产服务启动。12 月 26 日复核软件模式开启，gateway_inference=off，bridge、move、share_context 关闭，Qwen、AG 分别有配置，未验证本人登录、实际回复或计费。服务名 e102106 不等于发行提交。生产 bian_owner.py、bian_remote.py、runtime/companion/app.js 和 index.html 与旧 b1b71d25 不同，本轮已核对同步。生产有 owner_target、change_owner、owner_grants 等长期授权逻辑。V5 又调整了 bian_dialogue.py、bian_gateway.py。后续发布仍需逐项复核，不能删除长期授权、重签码、清站点数据、修改过期时间或用旧备份覆盖最新撤权及额度账本。
- 隔离测试在 vultr-main 的 /opt/bian-v5-stage-20261226，candidate 是筛选后的测试源码，不是完整发行包。独立 .venv、opus/usr/lib/x86_64-linux-gnu/libopus.so.0、final.log。用 systemd 临时非特权进程、PrivateNetwork 和 PrivateTmp 运行，该隔离目录未启动常驻服务，生产设备实例另见顶部。测试身份不允许上线。

## 开发、验收与回退

```powershell
git status -sb
git worktree list
git fetch origin main
# 替换下面的任务名和新目录名，避免覆盖已有分支
git worktree add --no-track -b codex/任务名 ../bian-新目录 origin/main
# 进入新目录后按需运行
& $py -B scripts/check_bian_runtime.py
& $py -I -B -X utf8 tests/test_bian_release_isolation.py
# 仅涉及桌面时，输出到新目录
# dotnet publish bian-app/native/Bian.csproj -c Release -o <新发行目录>
git diff --check
git diff --cached --check
```

每次只暂存任务文件并更新本文，提交、推送任务分支，合入前再次 fetch，按 AGENTS.md 用 PR 或 --no-ff 合并，禁止强推。合入后核对远端 main 包含变更。项目根目录留有私人配置、临时产物和历史录音风险，不要 git add 全目录。代码、云端、本机、实机四层分别报告。

已测记录：独立导入闭包 30 模块，空目录 Hub 启动、未授权拒绝、合成问候、独立时钟不调用模型。Windows WPF 编译和 --verify 渲染通过，核心回归 64 项中 63 通过、1 跳过。Windows 早期整套 477 项有 27 失败、42 错误、25 跳过，涉及 Linux 权限、编译器、工作进程、语音依赖及当时的旧快答测试，后者已修复。未宣称 Windows 整套通过。Linux 最终隔离回归 526 项，518 通过、8 跳过。模拟与合成测试均不代替真实设备。默认不要重复全量测试。

剩余顺序与验收：
1. 已完成云端生产差异归并和临时授权迁移验证。旧软件站点同源可登录、原授权与撤权保持、预算不重置。失败保留现网原包。
2. 已完成基础设备分包、网关、单车注册、受信入口和 Windows 主动桥。尚缺真车认证与人工确认。软件专用模式不能直接开启设备服务。两实例不可共写数据库、抢同一桥、复用令牌或隐式共享身份。先测试代理与撤销，再本人确认新候选。
3. 迁移独立 ASR、TTS、唤醒、打断、显示和模型降级。实测电脑断开时真人语音、真实播放、下一次恢复和不重复执行。Windows 电脑能力由独立 Hub 授权，模型无直接执行权。
4. 与 OTA 及陪伴工作线合流。先核对签名、分区、恢复介质、手控等价、独立停机和资源兼容。现场凭据与升级许可缺失则 HOLD。联调跨端临时口令、任务回执、表情与视频场景。
5. 各端留可恢复版本，先分端切换。失败时仅停本次新版、恢复匹配路由与配置，授权和预算不倒退。完成真实接管、重启、断网、退回演练及 72 小时稳定性后，再关闭旧守护、转发、隧道和旧 OTA 入口，复验后归档。禁止删除共享 WSL、Python、用户资料或并行会话目录。

参考 docs/V5_RELEASE.md、docs/OPERATIONS.md、docs/BIAN_RUNTIME.md、docs/MODEL_FREE.md、docs/OTA_READINESS.md、docs/ACCEPTANCE.md。旧版手册仅作历史对照，可 git show 4a4e044:AI_SESSION_HANDOFF.md。
