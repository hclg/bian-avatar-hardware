# 彼岸云端伴侣与 Windows 协同

电脑关机时，主人可以用手机或电脑浏览器访问自有云的 `/companion/`。文字问候、时间、帮助由网关处理。要查设备或发送播报、停播、只停请求，机器人还须有当前有效的认证 WebSocket 连接。**云端无法唤醒离线设备**。正式板按键开启短会话，半双工播报期间没有语音上行。页面不会开麦、延长会话、修改主备地址或开启电机。

## 版本与权限

- 在 #6 的 `5418371` 上增量升级。单个网关实例服务一台已登记设备、一个当前主人授权和一个可选 Hub。主人是限时持码身份，独立于设备、桥和桌面凭据。没有公开签发、配对、通用指令、方向、任意文件、脚本或桌面转发接口。默认配置和原 Caddyfile 均不开网页。
- 主机与备机是设备配置的发现和 WS 入口。备用发现只处理不可达或服务故障，备用 WS 在连接故障后按设备策略尝试。Windows Hub 只主动出站连接已配置的网关，电脑上下线不会切换设备地址。主备没有分布式事件账本。只在一个已核实的活动入口启用主人授权，换机前关闭旧入口、核对注册与吊销、额度和去重库，并重新签发。不要向两端重复提交未知结果的请求。
- 浏览器不继承桌面权限。连接在线、配对生效和允许转交问题是三项独立条件。没有协商配对协议的旧 Hub 显示需升级。支持 `bian-pair-v2` 但不能证明本次能力的 #6 Hub 显示未核实，浏览器不向其派发问题。原版桥和独立桌面手控仍按原限制工作。旧车缺少按键半双工声明时禁止主动推送音频。缺少状态工具或只停能力时对应操作不可用。
- 不把本机历史、偏好和私人记忆迁云。浏览器聊天只返回文字，模型文字没有执行权限。输入文字会到网关。页面不持久化访问码、聊天或音频，退出或离页清除本页状态。对话不是用户档案。代理、模型和运行环境也应关闭敏感日志、同步和表单保存。

## 先准备云端

以下是经授权维护时的步骤。本次验证仅使用隔离临时目录。先按[分端交付](OPERATIONS.md)分别核对网关包和依赖，保留上一个可用版本及其匹配配置。需要可信 HTTPS 域名和证书链、受保护的状态目录、校准时钟、独立设备注册、可用的设备上行和 Python 3.12、libopus。不要把设备、手机或桌面凭据带入安装包。仅文字规则无需启用语音模型、任何付费服务或 Windows。

1. 在网关版本目录，从 `runtime/gateway.example.toml` 复制私有配置为 `data/gateway.toml`。按[运行手册](BIAN_RUNTIME.md)设置真实 WSS 的 advertise、当前注册库 registry、BIAN_DEVICE_ID 和 BIAN_CLIENT_ID。仍在旧版令牌模式时沿用独立的 BIAN_ROVER_TOKEN。先保留 `bridge=false` 或继续使用原有独立桥令牌。不得拿设备令牌登录网页。以下是顶层字段示例，域名替换为已有受信 origin，默认 HTTPS 端口省略，禁用路径、尾斜杠和通配符。独立 owner_database 文件须可写，升级与回退均须保留最新状态。生产目录建议使用版本目录外的绝对路径。

```toml
owner_origin = "https://robot.example.invalid"
owner_database = "data/owner.sqlite"
move = false
agent = false
app = false
share_context = false
```

2. 在相同工作目录与受控私有环境内离线核对并签发，访问码仅输出到新文件。签发前另行核实领取人和设备归属。用受保护的单独渠道交付，一次领取后删除交接文件。不要使用 URL、聊天记录、日志或命令行参数传递访问码。签发新码使旧码失效，默认 24 小时，可设 1 至 168 小时。服务保存摘要和有效期，轮换设备凭据或更换 Client-Id 后须重新签发。

```sh
umask 077
.venv/bin/python -B server/bian_runtime.py data/gateway.toml --check
.venv/bin/python -B server/bian_owner.py grant data/gateway.toml \
  --device "$BIAN_DEVICE_ID" --client "$BIAN_CLIENT_ID" --hours 24 \
  --output data/owner-once.txt
```

3. 网关沿用 `server/bian_runtime.py data/gateway.toml`。仅在已获准的代理上显式选择 `runtime/ops/Caddyfile.owner` 和 `--adapter caddyfile`，设置 BIAN_DOMAIN、BIAN_CERT、BIAN_CERT_KEY 及匹配的 BIAN_VOICE_PORT、BIAN_OTA_PORT。严格保留 Host、Origin、Authorization 和 WebSocket 子协议。仅增加 `/companion/`、`/companion/app.css`、`/companion/app.js`、`/companion/api`，不转发前缀通配、8010、健康状态、数据库或管理接口。禁用缓存、跨源访问和请求内容日志。回环 `/ready` 在启用网页时允许 Hub 离线，仍检查原有必需资源。就绪不代表已授权、设备在线或模型有应答。
4. 在手机或电脑进入同源 HTTPS 的 `/companion/`，输入专用访问码。页面每 4 秒在前台查询连接，也可手动刷新。机器人和桥的 WS 心跳分别为 20 和 15 秒，网络黑洞须等协议超时才能判定失联。电脑未连接时程序、文件、私人记忆和审批不可用，页面不会排队或补做。失联时页面停用操作，超时、迟到或无回执均须人工核实。

## 能力与费用

| 操作 | 实际路径与确认范围 |
|---|---|
| 文字 | 先走问候、时间和帮助规则。可选网关回环主模型只收本题，故障不切换。没有网关本地模型时，可在配对与双端同意后单次选择电脑回环模型。没有可用模型时明确提示。 |
| 查音量或电量 | 当前设备必须声明 `self.get_device_status`。逐次调用，只接受本次有效会话和请求号、两秒内的非冲突读数。工具存在也可能没有电量，缺字段时提示不可用，不读缓存。 |
| 播报 | 须已声明 `button-half-v1` 且网关配有可信本地 TTS。使用原 Opus 下行，避免插入正在处理的语音。仅报告发送情况，设备没有出声确认。 |
| 中止播报 | 中断网关播报。无法保证清空设备端已缓冲音频。不会请求制动。 |
| 请求制动 | 独立于普通问答排队，优先撤权。新板只发 stop，核对当前会话、序号及 250 毫秒内双方输出为零的回执。兼容旧工具只发送固定 brake。不能代替本机手控、物理急停或现场确认。 |

浏览器不调用外部提供方或备用付费模型，不发送私有历史。回环模型和本地 TTS 须由运营方另行验证无外发，示例默认未配置。保留两端独立计量、原语音调用的各端预算和审批。普通请求带随机事件号及当前设备会话证明，两个角色各自在本地去重 120 秒，存储异常或繁忙时拒绝。优先停机和停播单独去重，内存最多 1024 条，满时淘汰最早记录以保留新制动请求。桥重连或重新配对使旧电脑选择失效。不同事件号、窗口以外、跨实例或还原旧库不保证去重。没有自动失败重发或跨端补执行。

## 再接入 Windows

1. 采用匹配版本的 Hub 与桌面。若网关之前未配置桥，维护时启用 `bridge=true` 及独立 BIAN_LINK_TOKEN。在 Windows 私有配置中设 `bridge_url="wss://robot.example.invalid/bian/hub"`，匹配桥令牌，另配本机 BIAN_DESKTOP_TOKEN。桌面仍只访问回环 Hub。
2. 核实当前设备、客户端与操作者。按[配对与重新发现](BIAN_RUNTIME.md#语音配对与重新发现)在桌面确认在线候选。如历史绑定来源不明先解除语音共享，再点重新发现并确认当前设备。更换客户端、凭据、无效旧配对需要重新确认。同版同一有效注册可在重连后恢复当前已确认的绑定，旧审批和旧事件不能沿用。
3. 仅在允许接收单条普通文字问题时，在 Hub 顶层启用 `owner_chat=true` 并按示例配置本机回环 `[llm]`。默认关闭。浏览器每次单独勾选，电脑不可用或本次授权变化时不补交。配对不让网页访问本机工具、私人记忆、审批或程序。

## 撤权与回退

在原网关目录用当前配置执行以下本机命令。确认返回成功、旧码在网页刷新后失效。若不能操作授权库，先撤掉代理的网页路由。撤权不能收回已经交付的文字、音频或设备请求。

```sh
.venv/bin/python -B server/bian_owner.py revoke data/gateway.toml \
  --device "$BIAN_DEVICE_ID" --client "$BIAN_CLIENT_ID"
```

撤下四条浏览器路由并恢复默认 Caddyfile，移除 owner_origin、owner_database 和 Hub 的 owner_chat。必要时恢复 #6 同批角色包及其原配置，保留最新注册、撤权、去重及预算记录。核实旧访问码失效、原有发现和 WS 仍受鉴权、电脑仍须配对。不要回灌旧库或重发结果未知的请求。此变更不需要刷机。

## 离线复验

用两套独立的本平台 host 离线安装包。在网关安装目录执行以下命令。依赖已核实来源的 Caddy、支持 `-addext` 的 OpenSSL、libopus 和相邻的本机测试 Hub **安装包**，不连接另一台电脑。临时目录生成一次性证书和身份。仅使用回环，测试进程会自行退出。使用同一份网关包和 Hub 包在目标平台验证时须提供该平台能执行的二进制。

```sh
.venv/bin/python -I -B tests/companion_offline.py --hub "$HUB_KIT" \
  --caddy "$CADDY" --opus "$OPUS"
```

附加 `--previous-hub "$HUB6_KIT"` 可检验 #6 旧版握手不具备浏览器能力。附加 `--browser-python "$PLAYWRIGHT_PYTHON" --chromium "$CHROME" --screens "$NEW_DIR"` 使用已备的 Playwright Python 与无头 Chromium，桌面 1360×900、手机 390×844，输出只含合成场景的页面截图。仅离线测试使用临时本地证书和空白浏览器上下文。不要对真实主机运行。仓库内 `tests/verify_delivery.py` 带 `--caddy` 时还会执行不含浏览器的分包回环。
