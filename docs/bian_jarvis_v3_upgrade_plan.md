# 🌸 Bian OS V3.0 — 全知全能「贾维斯伙伴」全新升级方案

## 1. 先定位你截图里「客户端报错 + 啥都控制不了」的 3 个真凶

1. **`TypeError: Failed to fetch`（客户端全红、本地 Web 却正常）**：
   - `Bian_Jarvis_App.exe` 之前是用 `file:///` 本地文件打开的，而小车 `192.168.1.144` 没有处理浏览器跨域预检请求（`HTTP OPTIONS`）；手机端 `https://bian.hclogo.cn/app/` 则是 HTTPS 页面无法直接请求局域网 HTTP。结果所有按钮都被浏览器安全策略直接拦截！
2. **彼岸（AI 大脑）根本没有「操控电脑的工具」**：
   - 之前只做了 9 句写死的关键词直通，大模型（Qwen / AG 4h-low）的工具列表里**并没有注册电脑控制插件**，所以你说“帮我查下电脑桌面文件 / 看看我屏幕上报错是什么 / 打开某个软件点哪里”，她完全无能为力。
3. **没有「眼睛」和「自身全状态感知」**：
   - 她看不到你的电脑屏幕，也看不到自己当前连的是本地还是云端、CPU/内存/网络/小车各模块的完整状态，更无法通过文字+语音双向驱动一切。

---

## 2. Bian OS V3.0 全新架构：「统一网关中枢 + 具身全控智能体」

```mermaid
flowchart TB
    subgraph UI["跨端贾维斯客户端 (零跨域 · 同源直通)"]
        EXE["Windows 桌面端<br/>Bian_Jarvis_App.exe<br/>(直连 http://127.0.0.1:8010)"]
        Mobile["手机端 App (PWA)<br/>https://bian.hclogo.cn/app/<br/>(经安全反向隧道直通家里)"]
    end

    subgraph Hub["Bian Hub 统一控制中枢 (PC 常驻 :8010)"]
        Proxy["同源反向代理<br/>/api/rover/* ➔ 192.168.1.144<br/>/api/pc/* ➔ 本机全控引擎<br/>/api/status ➔ 全域状态聚合"]
        PC["PC 全控引擎 (键鼠/窗口/软件/Shell/剪贴板)"]
        Vision["视觉感知引擎<br/>实时截屏 + 多模态看图 (AG 4h-low)"]
        Tunnel["GCP 安全反向隧道<br/>外网手机 ➔ gcp-tokyo ➔ 家里中枢"]
    end

    subgraph Brain["彼岸双模型大脑 (xiaozhi-server)"]
        Qwen["日常极速对话<br/>Qwen2.5-7B (~300ms)"]
        AG["智能体规划 & 看图思考<br/>AG gemini-4-hydrogen-low"]
        Tools["新增 7 大 LLM 原生智能体插件<br/>看电脑屏幕 · 控键鼠 · 启停软件<br/>执行命令 · 查文件 · 查全局状态 · 控小车"]
    end

    subgraph Body["物理身体 (Bian Rover V1.5)"]
        ESP["ESP32-S3 (v3.2.0)<br/>底盘运动 · 12态表情 · 休眠 · WoL开机"]
    end

    EXE --> Proxy
    Mobile --> Tunnel --> Proxy
    Proxy --> ESP
    Proxy --> PC
    Proxy --> Vision
    ESP <--> Brain
    Brain <--> Tools
    Tools --> PC
    Tools --> Vision
    Tools --> Proxy
```

---

## 3. 四大核心升级模块

### 模块 A：彻底干掉 `Failed to fetch` —— 统一同源中枢 (`Bian Hub :8010`)
- 把 [pc_control_agent.py](file:///C:/Users/HCLG/Projects/xiaozhi-server/pc_control_agent.py) 升级为 **`Bian Hub` 统一网关**：
  - 直接在 `http://127.0.0.1:8010/` 托管中文贾维斯 HUD 页面（不再用 `file:///`！）；
  - 所有小车请求由中枢转发：`/api/rover/status`、`/api/rover/move`、`/api/rover/power`、`/api/rover/ota_check` ➔ 后台自动请求 `192.168.1.144`；
  - **彻底消灭 CORS 跨域与 HTTPS 混合内容报错**，按钮 100% 必通！
  - `Bian_Jarvis_App.exe` 启动时自动检测后台中枢是否在线，没开就自动拉起再开窗。

### 模块 B：赋予彼岸「真正操控电脑 + 看懂屏幕」的原生 AI 工具
在 `xiaozhi-server/plugins_func/functions/` 中新增原生智能体插件（直接注册进大模型工具列表，**不再靠写死关键词**，你说任何自然语言她都能自己规划调用！）：

| 智能体工具名 | 能力说明 | 语音示例 |
| :--- | :--- | :--- |
| `pc_see_screen` | **截取当前电脑屏幕并送入多模态 AG 模型分析** | “彼岸，看看我电脑屏幕上现在显示的是什么 / 这报错啥意思？” |
| `pc_control_mouse_keyboard` | **键鼠自动化**：移动/点击/双击/右键/滚轮/输入文字/快捷键（`Ctrl+C`/`Alt+Tab`/`Win+D` 等） | “帮我点一下屏幕中间 / 切回上一个窗口 / 最小化所有窗口” |
| `pc_manage_app` | **软件与网页操控**：打开任意软件、关闭进程、直接用浏览器打开指定网页或搜索 | “帮我打开 B 站 / 打开 VS Code / 把微信关掉” |
| `pc_run_shell` | **PowerShell 执行器**：查文件、整理桌面、看系统资源、跑脚本（高危删除/格式化默认拦截） | “看看我 C 盘还剩多少空间 / 帮我找桌面上最新的 pdf” |
| `pc_power_control` | **电脑电源与音量**：调音量/静音/播放暂停、锁屏、睡眠、定时关机/取消关机 | “电脑声音调大一点 / 暂停音乐 / 锁一下屏” |
| `bian_self_awareness` | **全域自检状态感知**：一次聚合读取电脑 CPU/内存/磁盘/活动窗口 + 小车 Wi-Fi/版本/槽位/PCA9685 + 本地/云端服务器状态 | “汇报一下你和电脑现在的所有状态” |

### 模块 C：全新升级「贾维斯战术中枢 HUD」界面
1. **实时电脑屏幕微缩图**：在 HUD 里直接看到当前电脑画面，支持一键截屏让彼岸分析。
2. **全域状态雷达**：一眼看全 **小车状态**（在线/版本/槽位/Wi-Fi/PCA9685）+ **电脑状态**（CPU/内存/磁盘/当前前台窗口）+ **双云大脑状态**（本地服务器 / 东京云端 / 当前活跃模型）。
3. **文字指令聊天框**：除了对着小车说话，直接在桌面 `.exe` 或手机 App 里打字也能指挥彼岸控电脑、控小车、看屏幕。
4. **一键快捷操控台**：外骨骼遥控 + 电脑键鼠/音量/电源/常用软件 + 无线 OTA。

### 模块 D：外网手机 ⇄ 家里电脑 & 小车彻底互通（安全反向隧道）
- 在 `bian_server_daemon.py` 中增加一条轻量 **SSH 反向隧道**（`ssh -R 18010:127.0.0.1:8010 gcp-tokyo`，免安装额外软件，直接复用你已配好的 `gcp-tokyo` 免密密钥），由 `OpenResty` 在 `https://bian.hclogo.cn/app/` 统一反代并加上 **Token 密码登录锁**。
- 效果：**哪怕你在外面逛街，打开手机 App 也能看到家里电脑屏幕、遥控小车、让小车发 WoL 魔术包把你电脑远程开机！**
- 顺手拉起刚才 502 的 `gcp-tokyo` 云端 `bian-xiaozhi-server.service` 并同步最新代码到 GitHub。

---

## 4. 验证计划
1. **零报错验证**：打开桌面 `Bian_Jarvis_App.exe`，实测小车遥测、底盘移动、OTA 检查、电脑 CPU/内存/活动窗口、截屏预览全部返回 `200 OK`（彻底告别 `Failed to fetch`）。
2. **语音全控实测**：语音测试「汇报一下你和电脑现在的状态」「看看我电脑屏幕上有什么」「帮我打开记事本」「把电脑音量调小点」「向前走一步」。
3. **全量同步**：全部代码同步推送至 `hclg/bian-avatar-hardware` GitHub 仓库与 `gcp-tokyo` 云端。
