# 🌸 Bian Rover V2.0 双云容灾、跨端 App 与电脑全控智能体交付清单

## 1. 本次已完成的核心升级

### 1.1 云端 & GitHub 全量同步
- **GitHub (`git@github.com:hclg/xiaozhi-esp32.git`)**：已提交并推送 `v3.1.0` + `v3.2.0` 全套源码（`912f021`）。
- **GCP 东京 (`gcp-tokyo`)**：已将最新固件 `bian_rover_v3.1.0.bin`、`bian_rover_v3.2.0.bin`、`deploy_rover_ota.py` 及架构文档同步至 `/opt/1panel/apps/openclaw/OpenClaw/data/workspace/projects/bian-avatar-hardware/`。

### 1.2 双云容灾架构（本地优先 + 云端自动切换）
- **固件 (`v3.2.0`)**：已通过无线 OTA 升级至机器人 `ota_1` 槽位（[ota.cc](file:///C:/Users/HCLG/Projects/xiaozhi-esp32/main/ota.cc)）。开机或断线时优先以 `3s` 超时连接本地 `192.168.1.6:8003`，若本地离线或带出门连手机热点，自动无缝切换至 **`https://bian.hclogo.cn/xiaozhi/ota/`** ➔ **`wss://bian.hclogo.cn/xiaozhi/v1/`**。
- **GCP 东京云端服务**：已在 `gcp-tokyo` 部署 `bian-xiaozhi-server.service`（CPU 版 PyTorch 轻量运行）及 `OpenResty` 反向代理，实测 `https://bian.hclogo.cn/xiaozhi/ota/` 返回 `200 OK`。

### 1.3 跨端 App（手机 PWA + Windows 桌面端）
- **手机端（PWA）**：直接用手机浏览器打开 **`https://bian.hclogo.cn/app/`**，点击「添加到主屏幕」即可作为独立 App 使用。
- **Windows 桌面端**：双击 [Bian_Desktop_App.bat](file:///C:/Users/HCLG/Projects/bian-app/Bian_Desktop_App.bat) 即可打开独立桌面窗口（源码位于 [index.html](file:///C:/Users/HCLG/Projects/bian-app/index.html)）。

### 1.4 电脑全控智能体（PC Agent + 华硕 Z690 远程开机）
- **远程开机（WoL）**：固件 `v3.2.0` 新增 `self.system.wake_pc` MCP 工具，可向华硕 Z690 `I225-V`（`A0:36:BC:B9:23:62`）广播 Wake-on-LAN 魔术包。
- **Windows 全控 Agent**：[pc_control_agent.py](file:///C:/Users/HCLG/Projects/xiaozhi-server/pc_control_agent.py)（端口 `8010`）已集成进 `bian_server_daemon.py` 后台常驻守护，受 Bearer Token（[pc_agent_token.txt](file:///C:/Users/HCLG/Projects/xiaozhi-server/data/pc_agent_token.txt)）保护，支持锁屏、睡眠、关机/重启、打开软件、执行 PowerShell、文件检索与截屏。
