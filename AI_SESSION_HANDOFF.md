# 彼岸机器人（Bian OS V3.0）跨会话 AI 接管与研发交接手册

> **V4 桌面迁移**　新版入口、回退、构建提醒、配对、权限和运行目录以 [V4 桌面手册](docs/BIAN_V4_DESKTOP.md) 为准。下方 V3 的界面、电脑控制权限和启动说明仅作旧版参考。先核对 `/health` 版本和各进程状态，不要假设已经完成服务切换。严禁使用旧版停止脚本批量终止 WSL Python 进程。

> **用途**：当你开启一个新的 AI 开发会话时，只需将本文件（以及 [AGENTS.md](./AGENTS.md)、[DEVELOPMENT_WORKFLOW.md](./DEVELOPMENT_WORKFLOW.md)）交给新的 AI，它即可 100% 接管全部本地代码、固件编译、无线 OTA、桌面 App 打包、云端部署与 GitHub 分支合入流程。
>
> **安全红线**：本文件与 Git 仓库中**严禁写入任何明文 API Key、Bearer Token 或 SSH 私钥**；所有凭据均仅通过本地路径索引读取。

---

## 1. 给新 AI 会话的「一键启动 Prompt」（直接复制粘贴）

```text
请先阅读项目根目录下的以下 3 个文件，全面接管「彼岸机器人（Bian OS V3.0）」的研发与运维上下文：
1. C:\Users\HCLG\Projects\bian-avatar-hardware\AGENTS.md
2. C:\Users\HCLG\Projects\bian-avatar-hardware\DEVELOPMENT_WORKFLOW.md
3. C:\Users\HCLG\Projects\bian-avatar-hardware\AI_SESSION_HANDOFF.md

规则强调：
- 严格执行分支开发流程：从最新 origin/main 拉出 codex/<任务名> 分支 -> 修改验证 -> 推送分支 -> 通过 PR 或 --no-ff 合入 main，禁止直接在 main 开发或强推。
- 修改 xiaozhi-server 或 bian-app 实际运行代码后，务必同步更新 bian-avatar-hardware 中的对应副本并按分支流程合入 GitHub main。
- 严禁提交任何凭据、私有配置（如 data/.config.yaml、pc_agent_token.txt）或临时产物。
- 每次交付分开汇报：代码合入状态 / 服务部署状态 / 机器人 OTA 状态。

阅读完成后先确认已就绪，然后帮我完成以下任务：<在这里写你的新需求>
```

---

## 2. 多工程目录与仓库归属全景

| 工程 / 节点 | 本地或远端路径 | Git 仓库 | 职责说明 |
| :--- | :--- | :--- | :--- |
| **硬件/文档/总控仓库** | `C:\Users\HCLG\Projects\bian-avatar-hardware` | `git@github.com:hclg/bian-avatar-hardware.git` (`main`) | 硬件原型、接线与架构文档、服务端与 App 源码副本（`server/`、`app/` 等） |
| **正式固件仓库** | `C:\Users\HCLG\Projects\xiaozhi-esp32` | `git@github.com:hclg/xiaozhi-esp32.git` (`main`) | ESP32-S3-N16R8 正式固件（ESP-IDF v6.1，当前线上运行 `v3.2.0`） |
| **本地服务端（运行态）** | `C:\Users\HCLG\Projects\xiaozhi-server` | 无独立远程（同步副本到 `bian-avatar-hardware/server/`） | WSL Ubuntu 运行 `app.py`（小智大脑）；Windows `.venv` 运行 `pc_control_agent.py`（Bian Hub V3.0）、`tcp_forwarder.py`、`bian_server_daemon.py` |
| **桌面/网页控制台（运行态）** | `C:\Users\HCLG\Projects\bian-app` | 无独立远程（同步副本到 `bian-avatar-hardware/`） | 中文贾维斯 HUD（`index.html`、`manifest.json`）及打包入口 `bian_jarvis_launcher.py` ➔ `C:\Users\HCLG\Desktop\Bian_Jarvis_App.exe` |
| **云端东京主控节点** | SSH 别名 `gcp-tokyo`（`/opt/1panel/apps/openclaw/OpenClaw/data/workspace/projects/bian-avatar-hardware/`） | 云端同步目录 | OpenResty + 1Panel + `bian-xiaozhi-server.service`，公网域名 `https://bian.hclogo.cn`（双云容灾 + `/app/` 反向隧道入口） |

---

## 3. 硬件与网络拓扑速查

### 3.1 机器人本体（Bian Rover V1.5）
- **主控**：ESP32-S3-N16R8（16MB Flash / 8MB OPI PSRAM）
- **外设**：1.69" ST7789V 屏幕、INMP441 I2S 麦克风、MAX98357A I2S 功放、PCA9685（I2C `GPIO1/2`）+ V318 双路 N20 电机驱动（NVS 已持久化 `left_invert: true`）
- **局域网地址**：`http://192.168.1.144`
  - 状态查询：`GET http://192.168.1.144/api/status`（返回版本、运行分区 `ota_0`/`ota_1`、下一 OTA 分区、编译时间、RSSI、PCA9685 状态）
  - 无线 OTA 刷写：`POST http://192.168.1.144/api/ota`（直接 POST `xiaozhi.bin` 原始二进制流，写入备用分区并自动重启；内置双分区防变砖回滚）
  - URL 拉取 OTA：`POST http://192.168.1.144/api/ota_url`（`{"url":"http://.../xiaozhi.bin"}`）
  - 资源包 OTA：`POST http://192.168.1.144/api/ota_assets_url`（`{"url":"http://.../custom_assets.bin"}`）
  - 服务端版本检查：`POST http://192.168.1.144/api/ota_check`
  - 底盘/动作/电源控制：`POST /api/move`、`POST /api/power`、`POST /api/calibrate`、`POST /api/probe`、`POST /api/reboot`
- **双云容灾**：固件 `v3.2.0` 优先 3 秒超时连接本地 `192.168.1.6:8003`，失败自动切换至云端 `https://bian.hclogo.cn/xiaozhi/ota/` ➔ `wss://bian.hclogo.cn/xiaozhi/v1/`。
- **远程开机（WoL）**：固件内置 `self.system.wake_pc` MCP 工具，向宿主机广播魔术包。

### 3.2 宿主机 PC 与服务端口分配
- **宿主机**：Windows 11，华硕 Z690 主板（Intel I225-V，局域网 IP `192.168.1.6`，MAC `A0:36:BC:B9:23:62`，已开启 WoL）
- **端口规划**：
  - `0.0.0.0:8000`（WebSocket 语音流）与 `0.0.0.0:8003`（HTTP OTA）：由 Windows `tcp_forwarder.py` 监听并转发到 WSL Ubuntu 中的 `xiaozhi-server`
  - `0.0.0.0:8010`：**Bian Hub V3.0**（`pc_control_agent.py`）统一同源网关：
    - `GET /`：托管中文贾维斯 HUD（`bian-app/index.html`），彻底消除 CORS
    - `GET /api/overview`：聚合电脑 CPU/内存/磁盘/窗口 + 小车状态 + 本地/云端服务健康度
    - `GET/POST /api/rover/*`：同源反向代理到 `http://192.168.1.144/api/*`，含 `POST /api/rover/wake_pc`
    - `GET /api/screen.jpg`：实时桌面 JPEG 回传（锁屏时自动返回优雅提示图）
    - `POST /api/pc`：键鼠、中文输入、软件启停、音量/媒体、电源、带安全护栏的 PowerShell、多模态看屏
    - `POST /api/chat`：自然语言指令与状态查询入口
  - `gcp-tokyo:18010`：由 `bian_server_daemon.py` 自动维护 `ssh -N -R 18010:127.0.0.1:8010 gcp-tokyo`，供公网 `https://bian.hclogo.cn/app/` 访问。

---

## 4. AI 大脑核心模块（`xiaozhi-server`）

- **双模型智能路由**（`core/providers/llm/openai/openai.py`）：
  - 日常闲聊主模型：国内低延迟 `Qwen/Qwen2.5-7B-Instruct`
  - 智能体工具 / 视觉看屏 / 深度思考模型：`gemini-4-hydrogen-low`（AG 接口），两者互为自动兜底
- **6 大原生电脑/视觉/自我感知工具**（`plugins_func/functions/bian_pc_agent_tools.py`，已在 `data/.config.yaml` 的 `Intent.function_call.functions` 启用）：
  - `pc_see_screen`、`pc_control_mouse_keyboard`、`pc_manage_app`、`pc_run_shell`、`pc_power_control`、`bian_self_awareness`
- **极速听觉与指向性过滤**：
  - `core/utils/addressee_detector.py`：0ms 快速放行 + 防误触发
  - `data/.config.yaml`：`min_silence_duration_ms: 260`，提升打断与响应流畅度

---

## 5. 常用开发、编译、打包与运维命令

### 5.1 本地全套服务守护（推荐）
- 入口：`C:\Users\HCLG\Projects\xiaozhi-server\.venv\Scripts\python.exe C:\Users\HCLG\Projects\xiaozhi-server\bian_server_daemon.py`
- 说明：一条命令自动拉起 `tcp_forwarder.py`、`pc_control_agent.py`（Bian Hub `:8010`）、`ssh -R 18010` 隧道和 WSL `xiaozhi-server`（`app.py`）。
- 日志目录：`C:\Users\HCLG\Projects\xiaozhi-server\tmp\`（`bian_daemon.log`、`pc_agent.log`、`xiaozhi_server.log`、`tcp_forwarder.log`、`cloud_tunnel.log`）。

### 5.2 固件开发、编译与一键无线 OTA 完整流程（无需插 USB）

1. **在固件仓拉分支并提升版本号**：
   - 进入 `C:\Users\HCLG\Projects\xiaozhi-esp32`，按分支规范从 `origin/main` 创建 `codex/<任务名>`。
   - 核对并递增 `C:\Users\HCLG\Projects\xiaozhi-esp32\CMakeLists.txt` 第 12 行的 `set(PROJECT_VER "3.x.x")`（当前线上为 `3.2.0`）。
   - 板级核心代码位于 `main/boards/bread-compact-wifi-lcd/`（含 `rover_ota_server.cc`、`rover_chassis.cc`、`compact_wifi_board_lcd.cc` 等）。
2. **在 WSL Ubuntu 中使用 ESP-IDF v6.1 编译固件**：
   ```powershell
   wsl -d Ubuntu bash -c "source /opt/esp/esp-idf/export.sh && cd /mnt/c/Users/HCLG/Projects/xiaozhi-esp32 && idf.py build"
   ```
   - 编译产物路径：`C:\Users\HCLG\Projects\xiaozhi-esp32\build\xiaozhi.bin`
3. **升级前检查机器人在线状态（只读）**：
   ```powershell
   C:\Users\HCLG\Projects\xiaozhi-server\.venv\Scripts\python.exe C:\Users\HCLG\Projects\bian-avatar-hardware\scripts\ota_upgrade_rover.py --check-only
   ```
4. **一键无线 OTA 刷写并自动校验分区切换（A/B 双分区防变砖）**：
   ```powershell
   C:\Users\HCLG\Projects\xiaozhi-server\.venv\Scripts\python.exe C:\Users\HCLG\Projects\bian-avatar-hardware\scripts\ota_upgrade_rover.py --bin C:\Users\HCLG\Projects\xiaozhi-esp32\build\xiaozhi.bin --ip 192.168.1.144
   ```
   - 脚本会自动绕过本机系统代理（防止 Mihomo 劫持局域网请求）、校验 ESP32 固件头 `0xE9`、上传 `.bin` 到 `POST http://192.168.1.144/api/ota`、等待小车重启并验证 `running_partition` 已在 `ota_0` ↔ `ota_1` 间成功翻转、`version` 已更新、`pca9685_online: true`。
   - **备用方式**：也可直接在浏览器打开 `http://192.168.1.144/` 或桌面贾维斯 HUD `http://127.0.0.1:8010/` 上传 `xiaozhi.bin`。
   - **极少数离线救砖兜底（USB 线刷）**：仅当设备无法连 Wi-Fi 时接 USB 串口，在 WSL/本机用 `idf.py -p <COM口> flash` 烧录。
5. **OTA 验收通过后再合入固件仓 `main`**：
   - 将 `xiaozhi-esp32` 任务分支推送并合入 `origin/main`，汇报中分开写明「固件代码合入 SHA」与「实机 OTA 版本/分区验证结果」。

### 5.3 重新打包桌面 `.exe`（贾维斯控制台）
```powershell
cd C:\Users\HCLG\Projects\bian-app
pyinstaller --onefile --noconsole --name Bian_Jarvis_App bian_jarvis_launcher.py
Copy-Item dist\Bian_Jarvis_App.exe C:\Users\HCLG\Desktop\Bian_Jarvis_App.exe -Force
```

---

## 6. 本地敏感凭据位置索引（严禁提交到 Git）

新会话如需读取认证信息，直接从以下本地文件读取，**切勿硬编码或提交进仓库**：
- `C:\Users\HCLG\Projects\xiaozhi-server\data\.config.yaml`：LLM（Qwen / AG）、ASR、TTS 及插件配置
- `C:\Users\HCLG\Projects\xiaozhi-server\data\pc_agent_token.txt`：Bian Hub `:8010` 的局域网/公网 Bearer Token（`127.0.0.1` 本机回环免鉴权）
- `C:\Users\HCLG\.ssh\config`：`gcp-tokyo` 云服务器连接配置与私钥路径

---

## 7. 环境已知坑点与避坑清单

1. **Shell 语法**：Windows 默认终端为 **PowerShell 5.1**，不支持 `&&` / `||`，命令串联请用 `;`。
2. **后台进程保活**：在自动化终端中启动 `bian_server_daemon.py` 时必须作为独立后台守护进程启动，否则命令退出会连带清理子进程。
3. **锁屏截屏**：Windows 锁屏时 GDI 截屏会受系统保护，Bian Hub 已处理为返回锁屏提示图（HTTP 200），解锁桌面即恢复实时画面。
4. **GCP 东京资源限制**：`gcp-tokyo` 内存约 3.8 GiB、磁盘空间偏紧（此前剩余 ~5.1 GB），云端部署务必使用轻量依赖（如 CPU 版 PyTorch），并定期清理临时文件与日志。
5. **分支与多仓同步**：所有变更严格按 [AGENTS.md](./AGENTS.md) 与 [DEVELOPMENT_WORKFLOW.md](./DEVELOPMENT_WORKFLOW.md) 走 `codex/<任务名>` 分支合入 `main`。
