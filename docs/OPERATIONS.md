# 单仓分端交付

本路径只启动 `server/bian_runtime.py`、WPF 与现场自有代理。按 [运行手册](BIAN_RUNTIME.md) 配置独立凭据。网关另需 libopus，正式音频配置请设 `require_voice=true`。不提供语音时可保留桌面模式。对照旧版需单独选用旧版本，禁止同机同端口双开。旧守护、WSL 启动器、镜像同步检查和旧网页均不参与新入口。

## 一次备料，多次离线验收

1. 在受控备料机用 Python 3.12 和 pip 执行 `python scripts/bian_kit.py prepare OUT --role gateway --target linux` 或 `--role hub --target windows --nuget FEED`。OUT 为全新目录。目标为 x86_64，其他架构在目标同平台用 host。断网备料应加 `--offline --wheels WHEELS`，可选 Linux 语音还需 `--speech-wheels SPEECH_WHEELS`。两种轮包不能混放。会核对文件名与内嵌平台标签，并在无索引和无缓存环境按锁文件解析。跨平台解析不能证明目标系统可以加载二进制。默认只做代码及 Python 依赖包。仅从可信源备料，离线机另备可信 Python 3.12 含 venv、ensurepip，平台依赖及其许可。
2. WPF 使用 global.json 固定的 .NET 8 SDK，win-x64 Windows Desktop Runtime 与匹配的离线引用包。联网备料时设置临时 NUGET_PACKAGES，在干净环境对 Bian.csproj 执行 `dotnet restore -p:EnableWindowsTargeting=true`，从包缓存收集脚本列出的两个 .nupkg 到独立 FEED。离线用 `python scripts/bian_build.py desktop --source nuget`，实际产物在 dist/desktop。构建命令只在提供 BIAN_DESKTOP_TOKEN 时向回环端口 BIAN_HUB_PORT 上报任务，不发送编译输出。
3. `--full --assets inventory.json` 要求预先核准的本地归档。输入为数组，每项包含 name、file（相对清单）、source（无凭据的公开 HTTPS 来源）、version、license（许可及声明路径）、sha256、approved 布尔值。网关至少备 python、opus、asr、tts、voice，Hub 备 python、desktop-runtime、dotnet-sdk 及 FEED。可选本地推理在各自目标介质同时备 llm 和 inference，缺一项即拒绝。独立导入见[本地语音与推理](LOCAL_VOICE.md#分端可选推理)。将模型配置、发音字典、原许可、依赖和安装说明一并置入对应归档。无授权资产不能打包，使用方自行取得后离线导入。工具校验归档字节，不代为授权，不执行安装程序。
4. 通过可信独立渠道交付清单摘要。用已核验的脚本执行 `python scripts/bian_kit.py verify OUT --digest SHA256`，按各归档说明将依赖放到本次版本的专用目录，运行 `python scripts/bian_kit.py install OUT NEW --digest SHA256`。NEW 必须为空缺目录。联网备料与离线安装分开，后者仅从本地 wheels 创建环境并检查依赖和入口。代码包不含配置、令牌、数据库、历史媒体、旧插件或上游目录。校验失败直接弃用该版本目录。

分端轮包备料、离线核对及失联重启演练见[交付复验](STREAM.md#分端交付)。

## 两端上线前检查

- 每端在版本目录运行 `.venv/bin/python server/bian_runtime.py data/gateway.toml --check` 或 Windows 对应解释器与 Hub 配置。只检查静态材料，不主动调用模型。检查 /health、/ready 后仍要跑语音和配对验收。未启用桥和提供方时不能据此宣称链路已接通。
- 云端可参考 runtime/ops/bian.service，独立工作目录固定为 /opt/bian/current，状态与计量写入 /var/lib/bian，配置与凭据由服务用户私有读取。Caddyfile 需自有域名、证书链和私钥路径，端口与 TOML 一致，不暴露桌面或健康端点。
- Windows 以交互用户运行 runtime/ops/windows.ps1，登录启动时由受控启动器注入凭据并调用该脚本，勿把凭据写入任务参数。脚本不改自启动配置。桌面仅在 BIAN_ROVER_URL 明确指定时直连车端，缺令牌不再启动其他工程。
- 备份数据并保留旧版本及原路由。先在模拟环境核对，现场获准后再停止旧版、切换版本目录、验证两端和车端。回退前现场确认停机、停新服务、恢复原路由、配置和同版本数据库。禁止恢复未失效的运动许可。旧版不具备新版安全保证。

## 是否需要相邻仓库

`python scripts/check_bian_runtime.py` 默认只检查已声明的独立入口与本仓导入闭包。历史镜像比对必须显式提供 `--legacy-root`。旧版 HTTP 原型、PC 全控、守护、切换、独立旧桌面和旧 OTA 脚本仅保留用于回退审查。入口默认拒绝，确有需要时仅为旧版隔离进程设置 BIAN_LEGACY_OPT_IN=1，禁止设置成机器级变量或随新服务运行。该开关不构成操作授权。新程序包不含这些入口，旧版不能继承独立版的权限与安全保证。Windows 登录环境仅注入本角色必需变量，避免任意自定义密钥随子进程继承。
