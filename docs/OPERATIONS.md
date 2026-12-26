# 单仓分端交付

本路径只启动 `server/bian_runtime.py`、WPF 与现场自有代理。按 [运行手册](BIAN_RUNTIME.md) 配置独立凭据。[纯软件模式](SOFTWARE.md) 无需设备与 libopus。设备网关另需 libopus，正式音频配置请设 `require_voice=true`。不提供语音时可保留桌面模式。对照旧版需单独选用旧版本，禁止同机同端口双开。旧守护、WSL 启动器、镜像同步检查和旧网页均不参与新入口。

已有 `/app/` 时先用[后端隔离预检包](PREVIEW.md)，禁止整站替换。需要电脑关机时保留独立文字问答、按能力查询、播报与只停，请按[云端先行与恢复步骤](CLOUD.md)选择可选的 Caddyfile.owner。默认 Caddyfile 不开放网页。无目标主机时先做[分包、混版和浏览器离线复验](CLOUD.md#离线复验)。

## 一次备料，多次离线验收

1. 在受控备料机用 Python 3.12 和 pip 执行 `python scripts/bian_kit.py prepare OUT --role gateway --target linux` 或 `--role hub --target windows --nuget FEED`。OUT 为全新目录。目标为 x86_64，其他架构在目标同平台用 host。断网备料应加 `--offline --wheels WHEELS`，可选 Linux 语音还需 `--speech-wheels SPEECH_WHEELS`。两种轮包不能混放。会核对文件名与内嵌平台标签，并在无索引和无缓存环境按锁文件解析。跨平台解析不能证明目标系统可以加载二进制。默认只做代码及 Python 依赖包。仅从可信源备料，离线机另备可信 Python 3.12 含 venv、ensurepip，平台依赖及其许可。
2. WPF 使用 global.json 固定的 .NET 8 SDK，win-x64 Windows Desktop Runtime 与匹配的离线引用包。联网备料时设置临时 NUGET_PACKAGES，在干净环境对 Bian.csproj 执行 `dotnet restore -p:EnableWindowsTargeting=true`，从包缓存收集脚本列出的两个 .nupkg 到独立 FEED。离线用 `python scripts/bian_build.py desktop --source nuget`，实际产物在 dist/desktop。构建命令只在提供 BIAN_DESKTOP_TOKEN 时向回环端口 BIAN_HUB_PORT 上报任务，不发送编译输出。
3. `--full --assets inventory.json` 要求预先核准的本地归档。输入为数组，每项包含 name、file（相对清单）、source（无凭据的公开 HTTPS 来源）、version、license（许可及声明路径）、sha256、approved 布尔值。网关至少备 python、opus、asr、tts、voice，Hub 备 python、desktop-runtime、dotnet-sdk 及 FEED。可选本地推理在各自目标介质同时备 llm 和 inference，缺一项即拒绝。独立导入见[本地语音与推理](LOCAL_VOICE.md#分端可选推理)。将模型配置、发音字典、原许可、依赖和安装说明一并置入对应归档。无授权资产不能打包，使用方自行取得后离线导入。工具校验归档字节，不代为授权，不执行安装程序。
4. 通过可信独立渠道交付清单摘要。用已核验的脚本执行 `python scripts/bian_kit.py verify OUT --digest SHA256`，按各归档说明将依赖放到本次版本的专用目录，运行 `python scripts/bian_kit.py install OUT NEW --digest SHA256`。NEW 必须为空缺目录。联网备料与离线安装分开，后者仅从本地 wheels 创建环境并检查依赖和入口。代码包不含配置、令牌、数据库、历史媒体、旧插件或上游目录。校验失败直接弃用该版本目录。

备料只从经验证的轮包和 NuGet 目录逐件复制依赖，不递归带入子目录。生成和复核介质时，assets 下的文件集合及 SHA-256 必须与批准清单一致。准备或安装发生可捕获的异常时，脚本清理本次新建的版本目录，已有目录、替换目录不清理。若收到清理失败提示、进程被强杀或断电，隔离未完成的目录，保留原版，核对故障后改用新目录。不要把目录存在当成成功。安装后环境含新建的虚拟环境和 data，介质的 verify 只用于未安装的原始包。

在隔离的网关安装目录可运行 `.venv/bin/python -B tests/multi_probe.py --faults`。这是本地故障替身，要求 7 行各 11 个情景，受测和对照进程的 starts 与 reaped 分别相等。非零退出时保留首条标准错误 JSON 中的阶段、路别和计数。peer_startup 表示对照未就绪，competition 表示受测通路与健康通路并行检查失败，target_reap 和 peer_reap 表示回收检查失败。不要反复重跑覆盖记录。此命令不连接实机、不识别语音，也不核实硬件制动。

分端轮包备料、离线核对及失联重启演练见[交付复验](STREAM.md#分端交付)。

## 无音频分端对照

在隔离安装的网关包内，用本机回环和临时数据库测试。无需运行常驻网关或另一台电脑，禁止连接实际设备。脚本创建两种角色的应用和临时 HTTP、WS 连接，不使用现用配置。第一条命令只标记真人验收未进行。第二条命令使用内置计数替身和模拟设备验证状态、澄清、记忆更正、取消、重连、重复投递和额度。第三、四条分别检查[联合判断](LOCAL_TASKS.md#电量与音量联合判断)原组和独立文字组。最后两条对照[普通入口和显式规则](LOCAL_TASKS.md#只读条件怎么用)，均无需模型。输出匿名计数，模拟单价仅用于核算逻辑。

```sh
.venv/bin/python -I -B tests/recovery_eval.py --inventory
.venv/bin/python -I -B tests/dialogue_offline.py --opus "$OPUS_LIBRARY"
.venv/bin/python -I -B tests/compound_offline.py --opus "$OPUS_LIBRARY"
.venv/bin/python -I -B tests/compound_offline.py --opus "$OPUS_LIBRARY" --holdout
.venv/bin/python -I -B tests/routing_offline.py --opus "$OPUS_LIBRARY"
.venv/bin/python -I -B tests/routing_offline.py --opus "$OPUS_LIBRARY" --mode rules
```

需要已核准的 Opus 库以建立协议会话，但不发送音频。可选小模型对照另加 `--binary "$BINARY" --binary-sha "$BINARY_SHA" --model "$GGUF"`，只允许已核验的本地 llama-server 和项目锁定的 0.5B 小模型，测试自行启动与关闭临时回环推理。二进制和权重不入包。routing_offline 另选 `--mode ordinary`、`--mode model`、`--mode candidates` 比较已加载模型的普通路由、原文摘抄和候选选择，显式 rules 不加载权重。用模型执行联合判断若有提案或结果不符合原文会输出统计后非零退出。上述检查都不能证明真人语音质量。

### 额度与重投自检

在同一隔离网关包中运行。计数接口只绑定脚本自己的回环端口，不需要密钥、联网或模型。操作均为模拟，退出后删除临时额度库。

```sh
.venv/bin/python -I -B tests/dialogue_offline.py --opus "$OPUS_LIBRARY" --reconcile
```

查看 `control` 和 `replay`。各自 `received` 应为网关 1、Hub 2、独立本地规划 1，`budget.matched` 为 3，`unpriced` 为 2，`recorded_cost` 必须为空。重投不增加请求、预留或模拟启动。见[逐组证据](DIALOGUE.md#双端额度与请求对账)。两个分包都带有同一[计数导出与离线核对命令](BIAN_RUNTIME.md#两端离线对账)，可以在断网时核对已授权的脱敏副本，无需互联、共享时钟或共享数据库。

## 记忆退出与恢复

Windows Hub 的本机偏好需要 `agent=true`、独立 profile 和本机桌面令牌。默认不填 `hindsight`，云网关不接收此设置。初次启用或迁移前核对[本机授权、清除与未确认状态](LOCAL_TASKS.md#可撤销的记忆对照)。无需 Hindsight 或额外 Python 包，可从隔离网关包运行以下检查，脚本临时建立自己的 Hub、网关和故障接口，退出即清理，不读取现用数据库。目标 Windows 无需为此安装 Opus 或 SDK。

```sh
.venv/bin/python -I -B tests/memory_offline.py --opus "$OPUS_LIBRARY"
```

预期 11 组全部通过，缺少 SDK 时 `sdk.status=not_run`。未配置与配置未开启两组均无对照请求。写入回执丢失后只在本机继续，删除接口回执与是否排除迟到写入分别核对。需要额外做官方客户端契约检查时，按[独立测试环境](MIRROR.md)从源码准备。

## 离线自检

在已校验的新安装目录、无生产环境变量的临时环境执行。只允许本机回环。下列命令运行后退出，不读取现用 TOML 或账户，不创建常驻服务。只选择本端对应的两条。

```sh
.venv/bin/python -I tests/defaults_offline.py gateway --opus "$OPUS_LIBRARY"
.venv/bin/python -I tests/clock_selftest.py
```

```powershell
.\.venv\Scripts\python.exe -I tests\defaults_offline.py hub
.\.venv\Scripts\python.exe -I tests\clock_selftest.py
```

第一项只取原始角色样例，临时凭据和空白目录。网关要提供已核准 Opus 绝对路径。旧车模式凭设备标识可发现地址和时间，不能获得固件或令牌，建立 WS 仍需凭据。Hub 验证未认证拒绝、问候、无模型与任务关闭提示、偏好跨重启读回与清除、无桥撤权未知。第二项见[匿名时序诊断](CLOCKS.md#目标端最小自检)，只用内存执行器。二者都不表示已经接入真实设备。

带语音依赖的网关测试包另含[有界回放与独立录音复核](BOUNDED.md#离线复验)。仅用于临时离线测试，轮包不含录音、语音权重或台架配置。网关服务不会自动启动它们。评测失败或材料不覆盖所需场景时，继续禁用实验路径。

数据库、预算、注册表及日志分别用独立文件，不得复用 SQLite 的 -wal、-shm、-journal。配置预检对已有库做只读 quick_check，损坏或重叠时停止，先在副本检查再恢复匹配版本，不能删除限额库重置额度。断线或取消时已提交的预算可能消耗一次额度，没有自动补发。预算 SQLite 和成本日志写入不再占用事件循环。语音端最多保留 64 个待写事件，超过上限或磁盘写失败时健康接口 journal_ok 为假。该字段只说明本进程观察到的写入错误，关闭日志或进程崩溃也可能缺记录。不能仅凭成本文件推断完整账单。

## 代理与重连验收

两端使用同版代码。仅在隔离测试目录执行。第一条命令可在网关安装包内运行，第二条在源码根目录用两份同宿主、已校验并安装的角色包运行。CADDY 指向预先核准的可执行文件，另需支持 req -addext 的 OpenSSL 与本机 Opus。测试不要求生产域名或用户凭据。网关包附带 docs/BOUNDED.md、rover/UPSTREAM.md 和许可文件，构建固件仍需完整仓库及独立 SDK。

```sh
.venv/bin/python -I -B tests/proxy_offline.py --caddy "$CADDY" --opus "$OPUS_LIBRARY"

# 源码检出目录。G 和 H 分别为同宿主网关及 Hub 安装目录的绝对路径
BIAN_TEST_OPUS="$OPUS_LIBRARY" BIAN_TEST_GATEWAY_PACKAGE="$G" BIAN_TEST_HUB_PACKAGE="$H" \
  .venv/bin/python -I -B -W error -m unittest discover -s tests -p 'test_bian_process.py'
BIAN_TEST_OPUS="$OPUS_LIBRARY" .venv/bin/python -I -B -W error -m unittest discover -s tests -p 'test_bian_lifecycle.py'
```

- 代理自检使用临时证书、注册库与端口。用真实 Caddy 适配随包 Caddyfile，仅将监听器限定到回环。直连部分使用 HTTP 和 WS，代理部分校验临时证书并用 HTTPS 和 WSS。两组都应返回 OTA GET/POST 各 200、设备和桥握手各 101、缺失或错用凭据及 Origin 反例 403 和四个 401。七个未公开路径一律 404。不要把健康检查或桌面接口公开。未提供 Caddy 时完整回归会单列缺验。
- 分进程自检启动包内真实网关和 Hub。模拟设备用文字入口，模拟启动和进程查询只记本次次数，模拟记忆服务只统计 HTTP 方法并返回 503。注册表和环境令牌两种模式均须在设备主动关闭后两秒内报告离线，缺撤权回执只显示未知。设备先连时不得依赖共享查询才显示候选。跨重连的旧提案不得执行。相同 Device-Id 更换客户端并重启两端后，旧称呼须在重新配对前不可读。测试对照仅在重新授权、重新提案和确认后收到一次请求。
- 两端升级前备份匹配的配置与数据库，保留最新吊销记录。若需回退，应先关闭共享及对照、撤销旧设备配对，避免将仍有旧授权的数据库交给早期版本。旧版网关与新 Hub 之间不能沿用旧授权。重连不会恢复已解除的配对或旧提案。测试不验证实际 DNS、证书链、用户登录、真实设备和机械停机。

### 配对升级回环

[Windows 配对与恢复步骤](BIAN_RUNTIME.md#语音配对与重新发现)适用于包含 996c551 的成套版本。检查网关和 Hub 各自的 /health 与 /ready。桥已配置且 `bridge=true` 只说明传输连接存在。新版端的 `pairing_protocol=upgrade_required` 和 /ready 503 表示子协议未协商成功，应检查两端版本和代理对 Sec-WebSocket-Protocol 的转发。旧端可能仍报 200。两端 compatible 仍须另外核对设备在线和桌面确认。Hub 未配置桥时本机模式可就绪，无跨端配对。

桌面仅访问本机带鉴权的 /api/v4。先解绑用 `POST /api/v4/update` 发送 `{"op":"pair","value":""}`。在线且无候选时，发 `{"op":"discover"}`，随后用 state 读取新候选。用户核实归属并确认后，才用 `{"op":"pair","value":"本次候选"}` 提交。候选过期或连接变化会拒绝，重新读取状态，不自动重试确认。不要记录令牌、候选或完整状态。发现不改变任务权限，确认会使旧任务和记忆对照授权失效。

在当前源码根目录，使用受信的宿主测试安装包和隔离 .NET 8 SDK。以下命令仅启用临时身份和本机回环。按本页离线 prepare、verify、install 流程为同一宿主分别备好旧、新各两份全新安装，使用独立空目录。G、H 为当前版本，OLD_G、OLD_H 分别代入同一旧提交的网关与 Hub 安装目录。旧版分别选 89e6193 和 f2ab2e4，各运行一次。禁止指向生产目录。源码中的跨版本程序会运行传入目录的解释器和程序，故须先核验全部安装来源。

```sh
BIAN_TEST_OPUS="$OPUS_LIBRARY" "$G/.venv/bin/python" -I -B -W error -m unittest discover -s tests -p 'test_bian_pairing.py'
"$G/.venv/bin/python" -B -W error tests/pairing_upgrade.py \
  --previous-gateway "$OLD_G" --previous-hub "$OLD_H" \
  --gateway "$G" --hub "$H" --opus "$OPUS_LIBRARY"
```

跨版本程序依次验证旧版正控、两种方向混版、成套升级、解绑后原连接重新发现、无界面桌面确认、同版重启与吊销。输出只看断言和结果。配合上节的进程测试覆盖迟连、注册替换和旧任务。该矩阵是直连回环，代理握手另由 proxy_offline 核对子协议及鉴权边界。

## 两端上线前检查

- 每端在版本目录运行 `.venv/bin/python server/bian_runtime.py data/gateway.toml --check` 或 Windows 对应解释器与 Hub 配置。检查配置和本地依赖，不请求外部服务。配置离线识别时会加载模型，启用[进程隔离](RECOVERY.md)还会拉起并关闭受管子进程，启用 stop_guard 会用本地 eSpeak NG 生成合成模板。网关 acoustic_v2 可选[本地特征与多进程](MULTI.md)，分包不附特征和语音资产。检查 /health、/ready 后仍要跑语音和配对验收。未启用桥和提供方时不能据此宣称链路已接通。
- 云端可参考 runtime/ops/bian.service，独立工作目录固定为 /opt/bian/current，状态与计量写入 /var/lib/bian，配置与凭据由服务用户私有读取。Caddyfile 需自有域名、证书链和私钥路径，端口与 TOML 一致，不暴露桌面或健康端点。
- Windows 以交互用户运行 runtime/ops/windows.ps1，登录启动时由受控启动器注入凭据并调用该脚本，勿把凭据写入任务参数。脚本不改自启动配置。桌面仅在 BIAN_ROVER_URL 明确指定时直连车端，缺令牌不再启动其他工程。
- 备份数据并保留旧版本及原路由。先在模拟环境核对，现场获准后再停止旧版、切换版本目录、验证两端和车端。回退前现场确认停机、停新服务、恢复原路由、配置和同版本数据库。禁止恢复未失效的运动许可。旧版不具备新版安全保证。

## 是否需要相邻仓库

`python scripts/check_bian_runtime.py` 默认只检查已声明的独立入口与本仓导入闭包。历史镜像比对必须显式提供 `--legacy-root`。旧版 HTTP 原型、PC 全控、守护、切换、独立旧桌面和旧 OTA 脚本仅保留用于回退审查。入口默认拒绝，确有需要时仅为旧版隔离进程设置 BIAN_LEGACY_OPT_IN=1，禁止设置成机器级变量或随新服务运行。该开关不构成操作授权。新程序包不含这些入口，旧版不能继承独立版的权限与安全保证。Windows 登录环境仅注入本角色必需变量，避免任意自定义密钥随子进程继承。
