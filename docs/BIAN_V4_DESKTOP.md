> 历史兼容版说明。独立桌面使用 [V5 切换手册](V5_RELEASE.md)，不再启动下文的小智环境或连接未授权的旧 Hub。

# 彼岸 Windows 原生桌面 4.2

> [单仓语音网关与 Windows Hub](BIAN_RUNTIME.md) 提供分端配置、离线回放和切换验收步骤。新入口默认关闭运动和远程应用，旧运行方式仍可保留。

## Windows 客户端

桌面入口为 `Bian_Desktop_V4.exe`，使用 .NET 8 WPF，主窗、小窗、动态图形和托盘均直接使用 Windows 桌面组件。无需浏览器、WebView 或网页服务器。程序关闭按钮收至托盘，右键托盘可退出。Ctrl + Alt + B 恢复主窗口，Ctrl + Alt + J 切换至置顶小窗。Esc 取消当前回复和朗读，Ctrl + K 聚焦输入。麦克风按钮调用 Windows 系统听写，请在系统中管理语音权限。

- V4 中枢离线时本机功能仍可用。发送独立对话前会询问是否使用既有的在线模型配置，已提交的请求不会自动补发。直接从机器人读取状态，电脑可执行界面列出的应用和媒体操作，急停会请求底盘并复核输出。独立聊天用本地小智环境加载现有模型配置，通过标准输入传入本次会话，依然需要访问在线模型。文本和凭据不通过命令行传递。
- 连接本机 V4 中枢后可共享已配对的机器人会话，显示构建记录和领取提醒。独立模式下的历史不会自动导入中枢。专注和会议模式抑制桌面朗读，机器人直接语音问答单独处理。
- 本机偏好保存到用户本地应用数据目录的 BianDesktop 文件夹。独立对话保留最近 24 轮内存历史，模型上下文使用最近 6 轮。
- 源码与运行侧分别在总仓和相邻 bian-app 的 native 子目录。桌面程序内嵌 companion.py 和 Art 目录里的两张形象图，只依赖 Windows x64 .NET 8 Desktop Runtime 及本机已有小智 Python 环境。源码构建需要 .NET 8 SDK。

```powershell
dotnet publish bian-app/native/Bian.csproj -c Release -o bian-app/native/bin/publish
python scripts/check_bian_runtime.py --native-voice
```

使用生成的程序加 `--verify <已存在的本地测试目录>` 可在不连接机器人、不执行电脑控制的情况下渲染七个页面、检查形象切换和悬浮窗并导出主窗预览。该检查不调用模型。正常启动不执行此测试。更新时先退出托盘再替换桌面程序。

### 4.2 与现有服务的边界

- 形象、悬浮窗和云端面板取自开发版 c2e750c。本机版沿用原有 V4 中枢。未指定桌面令牌和中枢端口时，按 V4 协议核对固定回环地址的健康信息和会话结构。该检查只确认接口兼容。配置新版令牌或端口后不会自动退回旧协议。
- 本机版云端面板默认来源为 https://bian-chat.hclogo.cn 。核对来源后才可手动连接。网页可访问只能证明静态页面可达。桌面授权、模型对话和机器人接管需分别验证。不要把设备密钥当作登录码。
- 桌面没有开放实车方向点动。已有固件和其他控制入口的权限不受本次改动影响。设备页急停需现场核验。桌面形象不写入车端屏幕。应用和资源分区应分别检查版本、来源、备份与回退条件。
- 语音入口保留绑定、额度、急停、对话对象和危险引用判断。完整匹配唤醒问候、北京时间、日期或星期后直接调用既有合成。已配对设备可在入队后同步时间类问答，唤醒填充词不写入共享历史。
- 日常问答有现成备用模型时，主路单次读等待上限 6 秒，备用 10 秒。保留更严格的配置。该限制针对单次网络读等待，不是整句时限。收到正文或工具调用后不自动重发。智能体和工具回合保留既有超时配置。
- 日志中 [bian-fast] 记录类型和入队耗时，[bian-llm] 记录首次返回内容或切换等待。实测时还需比较唤醒或识别到音频 FIRST 的日志时间差，并结合现场听感。入队计时不含合成和扬声器播放。
- --native-voice 校验原生客户端、图片、语音和中枢镜像。省略时还会核对旧版网页及生成的 dist 文件。请勿提交该产物。

### 连接与跨端续聊

在「设备」页分别检查本机中枢、Rover 和跨端续聊。Rover 的版本和信号来自小车本身，语音则需要本地小智服务。首次唤醒机器人后，语音握手会登记候选设备，不会自动授权共享或读取历史。确认是自己的设备后再点配对。配对与解除配对都会清空中枢当前会话。

“V4 已保存语音设备，等待下次唤醒”表示已保存配对，最近 10 秒没有语音端活动。待机时语音连接可以关闭。验证时先在桌面聊天里约定一个临时口令，唤醒机器人后询问刚才的口令，再检查电脑是否出现这轮语音问答。普通对话共享最近 6 轮上下文，本机直接执行的应用启动和媒体指令不进入共享历史。

在总仓根目录运行以下只读检查。第一条分别检查 8000 的语音服务响应、8003 返回的局域网语音地址和 8010 的 Hub V4 健康状态。第二条检查小车本身。

```powershell
& ..\xiaozhi-server\.venv\Scripts\python.exe ..\xiaozhi-server\bian_server_switch.py --status
python scripts/ota_upgrade_rover.py --check-only
```

如果服务未启动，可运行同一开关的 `--start`。新版守护进程在连续 45 秒未得到有效 Hub 健康响应后，仅尝试重启自己启动的中枢进程。重启中枢会清空内存对话，配对保留。原生客户端向 Hub 和小车发送 JSON 时须提供 Content-Length，避免服务端读到空请求体。

### 用机器人打开 QQ 音乐和 WeGame

连接本地语音服务后，说“你好彼岸”，等它应答，再说“帮我打开 QQ 音乐”或“帮我打开 WeGame”。原生桌面连接中枢时也可以直接输入这两条指令。只有明确的启动请求才会匹配，语音识别产生的“Vgam”按 WeGame 处理。

中枢仅从 Windows 的 Program Files 或 Program Files (x86) 下查找这两个应用。QQ 音乐使用 Tencent 下的 QQMusic 目录，优先选择存在可执行文件的最新数字版本。WeGame 使用 WeGame 目录。自定义安装位置需要单独适配。启动操作不会自动登录、播放歌曲或进入游戏。

排查时检查运行目录的 `tmp/pc_agent.log`。新指令仅记录时间、应用代号和结果。`running` 表示检测到对应路径的进程，窗口可能位于后台。`requested` 表示已提交但暂未观察到进程。`app_not_found` 表示在支持的目录中没有找到程序。`launch_failed` 表示 Windows 启动调用失败。

## 旧版 V4 网页客户端与浏览器托盘入口

以下说明适用于旧版网页和 Python 托盘启动器。它们与原生客户端共享中枢，不能同时注册相同快捷键。

## 日用入口

- Windows 运行旧版 `bian_desktop.py`。它沿用现有 Hub 和 Edge 应用窗口，增加托盘和两个系统快捷键。托盘运行时，Ctrl + Alt + B 唤起主窗，Ctrl + Alt + J 唤起置顶小窗。退出托盘不会关闭 Hub。旧版启动器仍保留。
- 本地页面为 http://127.0.0.1:8010/ 。旧版高级控制台为 http://127.0.0.1:8010/legacy 。新版页面右上角的小窗按钮打开普通弹窗，置顶请使用托盘菜单。
- Ctrl + K 聚焦输入框，Esc 停止桌面听写或朗读。麦克风使用浏览器听写，首次使用需要许可，识别结果填入后手动发送。浏览器不支持时使用 Win + H。可选桌面朗读依赖系统语音，和机器人的音色可能不同。
- 陪伴模式正常提醒。会议和专注暂停桌面朗读及构建主动提醒，不会关闭机器人对直接提问的语音回复。5 分钟内切回时可领取仍未读的结果。关闭桌面后，只有处于活跃本地语音连接的配对机器人可主动领取。
- 机器人与本地小智服务握手后，桌面「设备」页可看到候选设备标识。仅在确认刚才是本人的机器人时配对。配对会清空 Hub 的近期对话。更换设备或不再共享时解除配对。仅支持同一台 PC 上的单用户使用。
- 桌面中可说“系统状态”“打开计算器”“音量小一点”“进入会议”“失败再告诉我”“取消提醒”“构建结果”。控制按明确指令匹配。聊天模型只返回文本。收到控制请求不等于已经观察到执行结果。
- 急停先请求刹车再核对左右轮输出。网络不可达或现场不安全时须使用物理停机手段。禁止把网页急停当作唯一保护。

本机 Hub 无法连接时，桌面程序会尝试打开已安装的离线预览。此时设备状态未知，聊天和控制禁用，界面不会伪造在线数据。恢复后点击「重新连接」。

## 运行与构建

源码位于 bian-app/desktop，安装 Node.js 22 与 npm 后在本仓根目录运行。

```powershell
npm.cmd --prefix bian-app/desktop ci
npm.cmd --prefix bian-app/desktop run build
python -m unittest discover -s tests -p "test_bian_*.py"
python scripts/check_bian_runtime.py
```

Vite 输出单文件 bian-app/desktop/dist/index.html。它作为本机部署产物单独复制，不进 Git。安装后的 Hub 读取相邻的 bian-app 目录。缺少产物时自动回到旧版入口。回退界面可以移开已安装的 dist/index.html。不要回退到包含旧凭据的静态页面。

任务跟踪需要通过以下两个明确的命令之一启动。这些命令只构建，不部署、不自动刷写。固件项目需要先确认 sdkconfig 和实际板型一致。

```powershell
python scripts/bian_build.py desktop
python scripts/bian_build.py firmware
```

仅上报任务类型、唯一编号和退出码，不采集终端内容。当前不监视其他终端启动的任意构建。取消提醒不杀进程。跟踪异常退出的终端可以在任务页结束跟踪并标为结果未知。相同编号的重复上报不会触发二次提醒。任务记录为最近 25 条，已结束记录在新任务启动时清理 30 天前的数据。提醒按单次领取，成功领取不保证音箱确实播放。

Windows 托盘打包在独立虚拟环境执行。

```powershell
python -m pip install -r bian-app/requirements-desktop.txt
python -m PyInstaller --onefile --noconsole --name Bian_Legacy_Web --hidden-import pystray._win32 bian-app/bian_desktop.py
```

## 代码与运行位置

| 总仓库 | 相邻运行目录 |
| --- | --- |
| bian-app/desktop、bian-app/index.html、bian-app/bian_desktop.py | bian-app/ 内同名文件 |
| server/pc_control_agent.py、server/bian_apps.py、server/bian_session.py、server/bian_server_daemon.py、server/bian_server_switch.py | xiaozhi-server/ 根目录 |
| server/helloHandle.py、server/receiveAudioHandle.py | xiaozhi-server/core/handle/ |
| server/bian_voice.py、server/rover_fast_cmd.py | xiaozhi-server/core/utils/ |
| server/bian_pc_agent_tools.py | xiaozhi-server/plugins_func/functions/ |

只读脚本 scripts/check_bian_runtime.py 列出两端不一致的路径。更新前保留运行侧独有修改。部署 Hub 与 WSL 时核对服务进程所属项目。在旧版守护进程仍运行的机器上，不要触发旧版全局停止程序。新版启动器将子进程标准输入与父终端隔离，云端隧道重试不再阻塞本机服务恢复。核对 8010 健康接口中的 Bian-Hub-V4，另查 8000、8003 和实际语音连接。

## 事件、权限与隐私

- 本机页面通过同源 HTTP 和长轮询获取状态修订，桌面聊天使用逐行 JSON 流。主模型使用现有私有配置中的 CustomLLM，首段前失败才走备用模型。当前荧光动画根据状态变化，尚未绑定真实播放音量。
- Hub 保存最近 24 轮内存消息，默认取最近 6 轮用于模型上下文。机器人共享只覆盖本地服务普通问答和特定构建口令。音频、截图与配置不写入任务数据库。清除 Hub 会话不清除其他服务自己的历史。
- 旧版高级界面移除了内嵌鉴权信息和 URL 密钥。新的远程界面要求认证，只显示状态和任务信息。本机以外的旧版敏感接口受限，任意 PowerShell 执行已关闭。电脑快捷操作使用预设别名。敏感能力的逐项审批尚待下一阶段。
- 桥接凭据由 Hub 在本机 data 目录单独生成。不要提交、输出或分享。设备标识摘要只用于选择会话，不能替代对小智设备连接的认证。历史源码中的密钥须由管理者轮换并重新同步已授权设备。
- 云端隧道、本地语音服务和机器人真实接管需要分开验收。设备状态接口可达不能代替真人说话、打断和听到播报的测试。
