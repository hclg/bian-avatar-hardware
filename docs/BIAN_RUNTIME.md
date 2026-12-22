# 彼岸单仓语音网关与 Windows Hub

这条运行路径使用本仓 Python 服务与现有 WPF。**已有设备可以操控行走**。新路径禁用自动运动，默认不开远程应用，切换需要独立验收。不要同时启动同端口的旧守护程序。本说明不改变运行中的云端、电脑、设备地址或固件。

电脑关机时的独立网页使用[云端伴侣](CLOUD.md)。仅在网关签发当前设备的主人访问码，无需 Hub。手机、桌面与设备各用独立身份。网页默认关闭。

## 1. 运行边界

```text
Rover ─ HTTPS 配置 ─→ 已有受信入口 ─→ 网关回环 8003 /xiaozhi/ota/
      └ WSS Opus/MCP ──────────────→ 网关回环 8000 /xiaozhi/v1/
Windows Hub ─ 主动 WSS 出站 ─────────→ 同一网关 8000 /bian/hub
WPF ─ 回环鉴权 8010 ─→ Windows Hub ─→ 本机 SQLite / 已授权应用
WPF ─ 独立局域网直连 ─→ 原车 /api/status、/api/move 刹车
```

- 一套配置仅服务一个家庭、一辆车、一个 Hub。新入口 `server/bian_runtime.py` 以前台进程运行，每端分别启动，不启动 WSL、SSH 隧道、旧守护或另一端。全部监听回环，云端需自行提供受信的 HTTPS/WSS 反向代理，保留路径、Upgrade、设备和认证请求头，设置长连接超时，禁用请求正文与认证头日志。默认只转发上述三条路径，不发布 8010 或车端控制口。启用网页时仅按配套 Caddyfile.owner 增加四条精确路径。
- 旧仓的 `server/main.py` 是 Arduino HTTP 原型。`server/receiveAudioHandle.py` 等是外部小智的镜像模块。新入口由本仓协议适配器接入，和镜像共用寻址、计量、应用识别，Hub 复用 `bian_session.Session`、`bian_apps` 及桌面 V4 合同。新入口无需另一个小智目录、WSL 或额外的上游管理平台。发版时保留仓库的 `server/`、`runtime/` 及桌面工程，不把私有配置编入包内。旧音色、唤醒应答、插件和全部管理操作未照搬。
- 本仓已引入[正式板源码与构建说明](../rover/UPSTREAM.md)，取自[正式仓 912f0215](https://github.com/hclg/xiaozhi-esp32/tree/912f0215f2683ccf0d3e46f56c29f3ed84651d22)。现车不可直接覆盖。核对 [OTA 请求与设置保存](https://github.com/hclg/xiaozhi-esp32/blob/912f0215f2683ccf0d3e46f56c29f3ed84651d22/main/ota.cc#L74-L239)、[WS 握手](https://github.com/hclg/xiaozhi-esp32/blob/912f0215f2683ccf0d3e46f56c29f3ed84651d22/main/protocols/websocket_protocol.cc#L80-L259)、[二进制头](https://github.com/hclg/xiaozhi-esp32/blob/912f0215f2683ccf0d3e46f56c29f3ed84651d22/main/protocols/protocol.h#L20-L37) 与 [MCP 运动回执](https://github.com/hclg/xiaozhi-esp32/blob/912f0215f2683ccf0d3e46f56c29f3ed84651d22/main/boards/bread-compact-wifi-lcd/compact_wifi_board_lcd.cc#L274-L292)。现场版本须另查。

新板使用 [注册表和离线身份流程](../rover/UPSTREAM.md)，发现也校验令牌，默认不发升级报价。新板无旧 HTTP 控制台。旧版直达刹车只适用于已明确配置旧车地址的桌面，不能用于新板。新板通过已认证 WS 的 stop-v1 或 sim-v1 撤权并请求关闭输出，保留只停 MCP，实物需独立现场断电。

## 2. 准备和验证

在两端各用 Python 3.12 和隔离环境，从仓库根目录执行。以下以 POSIX 为例，Windows 用 `py -3.12 -m venv .venv`、`.venv\Scripts\python.exe` 替换相应命令。先建私有 `data` 目录（已忽略），只允许运行用户读写。

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r runtime/requirements.lock
mkdir -p data
.venv/bin/python tests/test_bian_address.py
.venv/bin/python -m unittest discover -s tests -p 'test_bian_*.py'
```

依赖锁按 Python 3.12 跨平台生成，安装需可达软件源或事先准备匹配 OS/架构的 wheelhouse。离线安装时增加 `--no-index --find-links <离线目录>`。**网关与音频集成测试另需系统 libopus 1.x 共享库**，找不到时在网关 TOML 中指定 `libopus` 的绝对路径，测试进程另设 `BIAN_TEST_OPUS` 指向同一个库。Windows Hub 本身无需 libopus。锁不含 Python、libopus、WPF SDK、语音引擎或任何权重；记录现场版本、来源、授权与 SHA-256。没有批准的权重不做分发。不要把密钥、真实音频、私有 TOML 或数据库提交到仓库。

测试只使用合成文字、生成的音频、假的应用执行器、模拟车和回环临时端口。`test_bian_runtime.py` 测协议、真实 Opus、取消、断连、重放、模型回退、配对与撤销。`test_bian_receive.py` 为外部小智依赖注入替身，验证本仓镜像收音入口。`test_bian_address.py` 的 286 条用例打印旧判定与期望标签分布，含手动、换人、侧聊、引述、否定和灰区。这里的标签覆盖率不能换算成家庭准确率。

## 3. 配置两个角色

将 [网关示例](../runtime/gateway.example.toml) 与 [Hub 示例](../runtime/hub.example.toml) 分别复制到各端 `data` 下，路径以启动时工作目录为基准。密钥通过进程私有环境由系统凭据工具注入，使用不同的高熵随机值（至少 32 个 ASCII 字符）。不要写到 URL、配置文件、终端历史、诊断包或 PR。

| 变量或配置 | 设置位置和含义 |
|---|---|
| `BIAN_DEVICE_ID` 和 `BIAN_CLIENT_ID` | 网关。与当前设备的 Device-Id、Client-Id 一致，配对标识不承担认证。 |
| `BIAN_ROVER_TOKEN` | 网关。设备已保存的独享 WS Bearer 凭据，填不含前缀的值。认证失败禁止降级。 |
| `BIAN_LINK_TOKEN` | 开桥时只给网关和 Windows Hub 使用的专用凭据。`bridge=true` 配合 `bridge_url="wss://网关域名/bian/hub"`，不与设备、桌面或云模型凭据复用。 |
| `BIAN_DESKTOP_TOKEN` | Windows 本机 Hub 和新 WPF 匹配的私有令牌，不转给小车。`/health` 除外，V4 API 要求 Bearer，拒绝浏览器 Origin。 |
| `BIAN_ROVER_URL` | 新模式下只给 WPF 的现场小车基地址，不含 `/api`。未配置时不猜测地址，不能直读或直发刹车。保留原有人工停机手段。 |
| `advertise` | 车能访问的完整 WSS URL，通常为 `wss://网关域名/xiaozhi/v1/`。示例中的回环仅用于同机模拟，不能直接给现场车。 |
| `version` | 无更新响应中的 WS 协议号，默认 1。支持 v1 裸帧、v2 16 字节头、v3 4 字节头。协商单声道 16 kHz 输入、24 kHz 输出，支持 10/20/40/60 ms，拒绝不匹配帧。 |
| `share_context` | 两端均为 true 且 WPF 主动配对才共享最近两轮和保存的称呼。共享范围包含网关，启用云模型还可能进入发送给提供方的上下文。默认关闭。 |
| `app` 和 `apps` | 网关 `app=true`，配对后 Windows 端 `apps=["qqmusic","wegame"]` 只开放所列别名。使用原固定目录，进程存在不保证播放、登录或窗口置前。 |
| `move` | 旧版开关已失效，始终关闭自动运动。旧底盘拒绝远程自动授权，保留原人工控制和直达刹车。 |
| `manual_sim` | 仅网关、Hub 和模拟设备全部显式启用时支持[单次内存点动](MANUAL.md)。无物理动作授权。 |
| `address` | `enforce` 使用新规则。`shadow` 记录新旧寻址不同，普通对话保留旧选择；`legacy` 不记录比较。后两者都保留明确的拒绝、授权和副作用限制。 |
| `text_input` | 仅模拟器需要时打开，接受 `listen.state=text` 和可选 `event_id`，默认关闭。音频链路不要求文字输入。 |

**旧车模式兼容前置**　`GET/POST /xiaozhi/ota/` 只对配置中的设备标识返回 WS 地址、版本和时间，不返回升级包、激活指令或新令牌。正式固件会保存下发配置，现有 WS 凭据应预先核准。缺凭据、旧服务动态签发短时票据、无法匹配设备标识或设备尚未信任网关证书时，不要切流。先在原有受信管理流程确认兼容，不能仅凭可读的设备 ID 发放令牌。没有实现新设备配网、凭据注册或签发。现有固件仍可能使用原来的备用服务，停主服务不等于断网隔离。

**运行入口**　仅在将来明确安排的目标环境使用。先运行模拟车，再安排现场切换。

```sh
# 云端
.venv/bin/python server/bian_runtime.py data/gateway.toml
# Windows 的独立终端
.venv\Scripts\python.exe server\bian_runtime.py data\hub.toml
dotnet build bian-app/native/Bian.csproj -c Release
```

WPF 沿用目标框架 net8.0-windows 和回环端口 BIAN_HUB_PORT（默认 8010）。使用已有受控的 .NET SDK 和匹配桌面运行时。[微软支持周期](https://dotnet.microsoft.com/en-us/platform/support/policy/dotnet-core)列出维护期限，正式投产前应单独评估迁移。启动生成的 `Bian_Desktop_V4.exe` 前给 WPF 注入桌面令牌，这样本机 Hub 不可用时不会启动旧相邻目录的 Python。设置令牌后桌面使用独立的 `hub-settings.json`，称呼只保存在 Hub，旧版桌面已保存的设置、称呼和历史数据不会自动删除。未设置令牌时暂停中枢访问，不启动其他工程。WPF 本机固有快捷键与应用入口仍在本机处理。`/api/v4/stream` 返回兼容客户端的单条最终 JSON，暂无逐字增量。旧管理网页、高权限控制、整套旧插件未开放。

### 语音配对与重新发现

要恢复完整电脑协同，云端网关、Windows Hub 和桌面使用同批版本，至少包含 996c551 的配对修正。出站桥在原凭据校验之外协商 `bian-pair-v2`。从 89e6193 或 f2ab2e4 等未协商版本升级，先前保存的 12 位和 32 位绑定都须重新确认。换 Client-Id、轮换令牌或主动解绑也要重新确认。同版、同一有效注册在没有解绑时可沿用已确认的绑定。旧提案码、候选、记忆对照同意和点动票均不能用于新连接。

1. 在 Windows 的设备页看“跨端续聊”。协议不兼容或 Hub 不能返回新版配对状态时，按提示成套升级并重新配对。不要用旧桌面判断新版桥兼容性。仅在另获现场授权后更换实际版本。
2. 确认本机账号、注册的设备和客户端归属。设备先连或 Hub 先连均可，在线候选可直接点“确认配对当前语音设备”，阅读共享提示后单独确认。若归属不明，关闭两端共享，点“解除语音共享”。这会丢弃旧候选和旧授权，并请求撤权。不能凭此确认机械停稳。
3. 若已先解绑且设备仍在线，点“重新发现语音设备”。网关只复核当前已认证的连接，不读传感器、不向模型发问、不打开共享。看到新候选后，再按第 2 步明确确认。单纯刷新不会找回旧候选。无需先问私密问题、改数据库或重启。
4. 若离线，先检查网关注册、设备握手和桥连接。出站桥断开时 Hub 每 3 秒尝试重连。重新握手可产生新候选。若发现或确认未获回执，点“刷新连接”核对当下状态，再决定是否重做。过时的窗口和旧候选不能确认新连接。配对后共享仍须两端同意，任务及记忆对照需各自授权。

本机带桌面令牌的 `GET /api/v4/state` 中，`pairing.stored` 区分无记录、历史短标识和保存的长标识（none / legacy / saved）。`online` 表示兼容桥上已收到设备握手，`authorized` 表示当前设备与有效绑定相符。仅后者为真时兼容字段 `prefs.paired` 才非空。收到离线通知会收回在线状态。状态快照有传播延时，发现与确认各自重新核对设备、登记凭据、连接代次和本机会话。`candidate` 是本次确认用的随机值，不能用于识别设备归属或授权运动。

**共享和记忆**　解除配对使旧 epoch 失效。可在桌面输入“记住我叫小山”“我叫什么”“忘掉我的称呼”。只有显式称呼与 Hub 原有偏好、配对和任务信息持久化至 SQLite，近期对话只在内存，桌面命令“忘掉我的称呼”同时清当次 Hub 会话。此功能用于单人家庭，不是声纹验证。私密环境优先关闭共享。桥断开时网关仍可独立对话，Windows 应用不可用。

**连接与读数**　/health 中的 bridge 仅表示 Hub 桥连接。device 仅表示握手完成且仍有效的设备会话，断开后 uplink 为 disconnected。/ready 另核配置和注册状态。两者都不能证明设备已收音或停稳。仅限内部鉴权访问的 /bian/uplink 中 status_tool 为 advertised 只代表发现工具，音量须按本次查询回读。旧版两工具板缺工具时保持未知。新版正式板只回当前软件音量设定，无法据此回答电量、整机概况或带时标的条件任务。见[代理与重连验收](OPERATIONS.md#代理与重连验收)。

### 文字请求去重与澄清

- 私有条件的入口、规则优先和兼容开关见[只读条件怎么用](LOCAL_TASKS.md#只读条件怎么用)。未启用任务的示例配置不具备读数、规划或记忆权限。
- Windows 客户端每次新发言和每次快捷取消分别生成随机 event_id。Hub 的 POST /api/v4/chat 和 /api/v4/stream 在认证后共用事件表。自有客户端如需传递同一条消息，保留同一编号。每个新意图使用独立的随机编号，不要使用原句或用户信息作为编号。未带编号的旧客户端仍可用，但没有这层保证。
- 非空字符串上限 64 字符，按角色和范围对编号取摘要，不保存原文或回复。桌面范围为 profile，网关范围为设备和客户端。Hub 在任务、记账和推理前登记，跨重启窗口 120 秒。每库最多 1024 个在期记录，每个实例最多 16 个待登记请求。重复返回 HTTP 409，不重放结果。过载、存储争用或登记时会话已改变返回 503。本次是否完成仍须核对，禁止自动换编号补发。急停和撤权绕过登记。取消任务仍按编号去重，防止迟到的取消影响新任务。
- 网关模拟文字输入原有的进程内去重继续有效。启用持久云额度时，同一预算库另表保留短期事件摘要。无持久库或使用内存库时，重启不保留对应记录。网关丢弃重复请求，不缓存状态、确认码或动作。反向桥再按本轮 trace 拒绝换了信封编号的重复任务，Hub 重启会使旧会话失效。窗口期外、调用方另发新编号或恢复旧库均不能提供永久去重。
- 同一编号在同一范围即使换了内容也拒绝，同文不同编号按新任务处理。120 秒从首次登记起，重复不续期。进程内保留单调时钟保护，持久库跨重启依赖正确墙钟。运行中丢失已使用的库或表会拒绝登记，不重建后继续执行。已登记的本机摘要还能阻断行丢失后的同号重投。库被还原、重启同时丢历史、跨平台时钟跳变、窗口届满和无编号请求不提供恰好一次保证。
- 新版网关对带编号的文字任务和直接打开应用给 Hub 传递事件摘要。Hub 在本机库按 profile 和设备另行拦截换桥接信封的重复请求。旧网关、无事件号的音频、纯网关处理且无持久库的场景不具备这层重启保护。应用已启动仍可能丢失回执或超时，未知时先在电脑核实，不自动重发。日志中 tool.desktop 是直接启动调用次数，网关的 tool.local 是请求次数，两个阶段不可相加当作启动次数。正式任务按任务记录另核对。
- 模糊状态请求先在本地澄清，明确叫名后才查询。例如“彼岸，状态？”后说“彼岸，那音量呢？”。每次重新读取，播放前复核配对和时效。澄清不授予免叫名的读数权限。两端均同意共享时，普通短时续问也不能单凭上一句取出电脑历史，必须直接称呼。原有受限语音只读窗口不延长，不能转成动作许可。

## 4. 语音、模型和费用

[本地流式语音、CPU 文本推理及云调用上限](LOCAL_VOICE.md)。云调用还须配置持久日限额，默认零。

示例未启用任何模型。无 ASR 时只有协议和显示降级，不能识别真实语音；无 TTS 仅发屏幕文字与结束事件；无 LLM 仅提供状态、简答、允许的确定性技能和不可用提示。需要先准备下面任一组适配器，系统不会下载模型、推测线上地址或自动选择外网。

- 本地 `[asr]` 对接支持标准输入 WAV 的 [whisper.cpp CLI](https://github.com/ggml-org/whisper.cpp/blob/master/examples/cli/cli.cpp)，参数 `-m 模型 -l zh -nt -np -f -`。本地 `[tts]` 对接支持 `--model 模型 --output_file -` 的 [Piper CLI](https://github.com/rhasspy/piper/blob/master/src/cpp/main.cpp)，标准输入 UTF-8，输出单声道 PCM16 WAV。使用批准的本地二进制与模型绝对路径。按轮启动可能增加冷启动开销，不同版本的标准流需现场验证。
- 也可分别配置本机已启动的兼容服务。`url` 为回环 HTTP 的 API 根地址，例如 `http://127.0.0.1:8080/v1`。选择网络方式时删除同节 `binary`。ASR 使用 `/audio/transcriptions` 表单 model/file，读 JSON text；TTS 用 `/audio/speech` 的 model/voice/input/response_format=wav。LLM 请求 `/chat/completions`，无需工具接口。`[fallback]` 仅用于文本模型失败后的一次显式备选，工具不重试。备用地址去掉末尾斜杠后如与已尝试的地址相同且模型名相同，本轮跳过，不会为相同模型多花一次额度。
- 任一提供方要访问外部服务都需显式 `cloud=true` 和 HTTPS，使用专用环境变量名 `key_env`。启用云 ASR 会发送候选语音，云文本会发送问题与选取的历史，云 TTS 会发送回答。使用自有服务替换下面的占位值，禁用时删除整节。不要把家庭数据发给未授权服务。

在配置顶层指定本角色每天 UTC 的外部请求次数和持久文件。下例仅展示语法，次数由负责人决定，默认 0。每次对外尝试先占一次，失败不退，备用提供方另算。ASR、TTS 与聊天共用同一端额度。Hub 和网关不会共享文件，总上限需分配到两端。进程不能用内存数据库、符号链接或同日回退的计数器重新获得额度。重装或恢复备份时保留最新的独立额度文件，跨进程重启后不能识别已被删除的历史。规划器另有本地 calls_per_day 限制。

```toml
cloud_calls_per_day = 10
budget_database = "data/gateway-budget.sqlite"

[llm]
url = "https://provider.invalid/v1"
model = "choose-model"
cloud = true
key_env = "BIAN_MODEL_KEY"
```

### 两端离线对账

网关和 Hub 分别设置顶层 `journal`，示例为 `data/usage.jsonl`、`data/desktop-usage.jsonl`。默认不写盘。桌面发起的问答由 Hub 记账，桌面没有第三份额度。规划器的 `calls_per_day` 按本地 profile 单列。可选回环记忆对照属于 `tool.mirror`，它的服务端用量单列，不占这里的外部模型额度。此限额无法约束另一个进程在其上游发起的调用。

- 每个实际尝试有随机 `request_id`。同一轮的 ASR、聊天、备用和分句 TTS 都要分别数。服务事件按角色和 `turn` 去重，转存到另一份日志须保留原尝试 ID 与 `owner`。整行和尝试的重复数分别见 `duplicate_lines`、`duplicate_attempts`。同一编号事实冲突时仅保留先读项供排错。文字的 120 秒投递去重独立执行，汇总不会扣额度或触发重发。
- `[prices]` 的 `input/cached/output` 按每百万 token，输入扣除已列出的缓存量。无缓存拆分按全部未缓存估算。流式累计用量同次覆盖，合计矛盾或最终缓存数量非法时撤销原估价。备用单价加 `fallback_` 前缀。`seconds` 按 16 kHz 单声道 PCM16 字节数除以 32000，`characters` 按 Unicode 码点，`[tts] double_han=true` 将 U+4E00 至 U+9FFF 算两次。音频和文本只估请求量。失败时保留提交量，费用未知。服务自己的最低计费单位、取整和折扣在本工具之外。
- 只合并同一币种的记录。单价变化须轮转日志，旧估价不会重算。显式零费率可得零，未定价或无有效用量记未知。`local` 仅表示本地路径没有在应用内另计按量 API 费，不含电费、硬件、人工或其他服务。无日志不能证明免费。

**导出。** 使用受控副本和已获准的数据目录，等请求结束、写日志完成并确认两端 `journal_ok`。两端各自在包根目录按实际 `budget_database` 路径执行。导出只读，文件含随机账本编号和该库全部 UTC 日计数。没有启用云额度的端跳过导出。未初始化、旧库还没有账本编号或库不可读时会失败，不能用空文件代替或为了导出发起收费请求。

```sh
# 网关
.venv/bin/python -I -B server/bian_meter.py --snapshot data/gateway-budget.sqlite > gateway-counts.json
```

```powershell
# Windows Hub
.\.venv\Scripts\python.exe -I -B server/bian_meter.py --snapshot data/hub-budget.sqlite | Set-Content -Encoding ascii hub-counts.json
```

**核对。** 只将必要的脱敏日志和计数副本放入同一个受限离线目录。禁止传输额度数据库、配置或令牌。以下用网关包举例，Hub 包也可换用上面的 Python。核对全部历史需包含两个库对应的所有轮转日志。只看日志时省略两个 `--budget`，此时 `budget.checked=false`。

```sh
.venv/bin/python -I -B server/bian_meter.py usage.jsonl desktop-usage.jsonl \
  --budget gateway-counts.json --budget hub-counts.json
```

1. 看 `budget`。同一账本、该端预留时的 UTC 日和当日序号共同定位一笔。正常时 `reserved = matched = logged`，差异及冲突均为 0。`without_record` 提示已占额但日志缺失，可能是提交后取消、写盘失败或缺历史文件。`without_reservation` 表示日志找不到相应计数，`conflicts` 表示多个不同请求共用一笔，`unlinked` 包括无凭据关联的旧记录。检查快照范围及恢复记录，不自动退款、补扣或重放。两台机器的时钟和额度独立，不按时间戳、文本或用户配对。
2. 看 `by_role` 中的 `cloud_attempts` 与 `budget_denied`，再按 `by_stage` 检查传输观测。`not_sent` 为未观察到发请求头，`sending` 为已进入发送但未收到响应头，`response` 为已有响应头但未完成正常读取，`complete` 为读完正常响应体或流结束标志。这些状态均不能单独证明对方实际处理、计费或执行成功。超时可能已经发生费用。
3. `costs_and_counts.known_cost` 仅为可计价小计。空日志、坏行、冲突、未定价或启用核对后有缺口时 `recorded_cost=null`。有值也只覆盖所给记录。用量不全或无已核验结果时 `cost_per_verified` 仍为空。`verified` 按服务事件计，普通回答和运动回执不计入核验成功。首音只到网关发包。实际账单须另行获准核实。日志含时间和关联编号，应限制权限和保留期。演练见[分包对照](OPERATIONS.md#无音频分端对照)。

## 5. 降级、回退和现场准入

- 本地能量分句（`threshold` 为 PCM 振幅，约 420 ms 尾静音，单句最长 15 秒），按键可显式 stop。播报时按固件 abort 或 listen start 中断。无声学回声消除或说话人识别模型。兼容识别服务若可信地给出布尔 `echo/media/overlap` 与 `speaker`，在 `[asr]` 打开 `evidence=true` 才采纳。换人清会话上下文，本连接不再共享或执行非停止动作。输入文本不会被解析成授权。短时跟问窗口 6 秒，需要重新叫名或按键才能请求动作。
- “停止播报”与“急停”分流。听到明确停止词无需动作授权，依赖设备在线、ASR 可用以及新板完成协议协商或旧车已发现 MCP。**待机没有上行音频、网络中断、播放期间设备未送音或识别失败时不能保证语音停车**。现有车端实际运动能力和物理保护不由网关替代。本版不发自动行走指令，不支持巡逻、任意参数、模型直接执行、OTA 或关机。若设备提供状态，回读双轮输出。回执未知时不补发，绝不据此推断车轮静止。文字事件的有界去重见上文。重启后仍须重新确认设备状态。停止、取消或断开无法撤回已经提交的系统操作。
- 切换前备份旧路由、数据库、设备 WS 地址与凭据映射，保留早先人工控制与物理停机手段。新旧服务用不同端口做只读对照，不双发。回退时撤销未用许可、现场确认静止、停新入口、恢复原地址和认证路由、恢复旧桌面与配置，再验真实对话和控制。若车已缓存新 WS 地址，须确保其原有配置查询路径仍可返回旧地址。切换地址、移动与刷写分别审批。
- 外部小智镜像接入须整组同步，不要单独替换一个文件。`scripts/check_bian_runtime.py` 默认检查本仓入口，显式 --legacy-root 才核对旧目录。外部根目录加入 `bian_legacy.py`、`bian_meter.py` 和 `addressee_detector.py`，按原映射更新收音、hello、桥接、模型和快捷操作。仅旧桥显式配置 `BIAN_LEGACY_HUB`（HTTPS 或回环），仍使用原有凭据文件。`bian_address / bian_journal / bian_prices` 在旧连接配置中设置。主机只有在自己完成独立认证和授权后才能设置 `bian_authenticated` 与 `bian_grants`，默认无动作权限。仅语音轮关闭 SDK 隐式重试。若所有候选模型支持用量流式返回，在旧 OpenAI 提供方配置加 `bian_stream_usage: true`，否则缺失的用量单列。旧双模型的智能体按 `agent_input/agent_cached/agent_output` 计价，退回主模型按主模型单价计。主仓新入口不采用这些外部目录。

### 待现场逐项记录

- [ ] 两端冷启动，核对依赖、权限、密钥轮换、无代理日志泄漏，确认不启用云提供方时无意外外部模型请求。
- [ ] 对照当前板型、版本、分区、已有凭据与服务路由。先用模拟器，再在获准环境核对 OTA 无更新、真实 hello、声音、插话、掉线重连。无更新响应也可能改变设备连接目标。
- [ ] 受保护台架核对原车人工操作、轮向、刹车和物理静止；重复、过期、换人、撤销、断链后不得新启动。禁止在桌边或人宠附近试车。
- [ ] Windows 验证配对、解配、临时口令、应用路径和实际进程，确认改名和删除，核对掉线不给假回执。WPF 交叉编译不能代替 Windows 测试。
- [ ] 先在合成语料对照，再经同意采集家庭匿名统计。至少 30 小时背景、600 次有效寻址，分距离、电视、多人和电机噪声统计，目标误回应 ≤0.2 次/小时、漏答 ≤5%、未授权动作 0 次。对比真人首音 p95、打断、单位任务费用和电表，不从测试替身推断实际降本。

## 急停回归

升级时先确认现场静止、停用旧版自动运动路径、清空旧进程及缓存许可并复核两端版本。勿混跑旧版 Hub 与网关。桌面急停并行通知 Hub，刹车直达车端，不等桥接。自动运动禁令独立于通知送达；无法撤回已由旧软件送到旧车的包。通过 `python tests/desktop_stop.py` 在临时目录构建 .NET 8 无界面客户端，联测真实 Hub、网关和回环假车。需与音频回归相同的系统 Opus 配置。
