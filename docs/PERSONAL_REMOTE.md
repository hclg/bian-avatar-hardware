# 永久软件码自用与远端对话

适用基线为 PR 8 的 `2150fd37faf1b67f39a761513da1cdad677a162e`，其文件树与 `b1b71d25e0e72fe49d840702ae3916199bd4ece0` 相同。下列操作交给受信服务管理员。第一阶段可单独发布，完全不需要硅基流动凭据。

## 给本人

- 默认不外发。原码登录网页「陪伴 → 文字模型」或新版 Windows「云端」面板，选择「Gemini 深思考 · 连续对话」。两端各开一段新对话。开通自用后，重登和另一标签页都能直接选，刷新或退出会清空当前会话，需要再次登录和选择模型。
- 无本地模型版可另选「日常快答 · 连续对话」使用硅基流动。两种模型均显示网关配置的模型 ID，回答上方标明实际处理路径。界面无法核实第三方中转商内部使用的权重。
- 「仅本题」只发本题。连续模式只发本题和当前线程该模型开启后最近两轮可复用问答，另有固定系统提示。不发此前普通聊天、其他模型的历史、电脑记录、便签、待办、个人事实或任务。基础问候、时间、帮助由本地规则处理，不消耗模型选择。勿手输隐私或密钥，内容过滤无法覆盖所有表达。
- 切换、退出、撤销、服务重启或上下文闲置 15 分钟会结束接续。上文已失效时本次问题不会自动改发。超时、限流、残缺回答和失败不会加入历史或自动改用其他模型。若出现「未派发」，请核对输入框或取回原文后手动决定是否重发。结果未知时可能已计费。
- 电脑优先仍需另行核对和主动确认。无模型版的电脑或电脑模型离线时，只有明确开启此模式才允许把新问题交给已获准的快答服务，双方不交换历史。自用授权不开放设备、私人记忆、指令或电脑操作。

## 管理员先核对

1. 只给确认由本人独占的当前永久软件码开通。**持有同一码的任何人都能使用已开通的提供方。** 多人共用、归属不清或疑似泄露时保持关闭，使用[逐页审批](MODEL_FREE.md#三原码本人逐页授权)。不要运行初始化、签码、换码或 `grant --online-chat`。无需查看、收取、传送或输出原码。保留 HTTPS 来源（含端口）、身份库、去重记录、AG 额度库和原浏览器站点数据。切换前请本人保存未落盘内容并核对[加密备份](BOOK_BACKUP.md)，管理员对 SQLite 做一致性备份并考虑 WAL。
2. 指定与服务一致的工作目录、运行身份和配置。下文 `$PY` 指向对应软件包虚拟环境的 Python，`$CONFIG` 指向已核实的配置绝对路径。仅在受保护的服务器本地执行管理命令，不开放远程审批 API。`--verified-individual` 表示已人工核实本人、独占和授权范围。
3. 对照基线，网关运行时改动为 `server/bian_remote.py`、`server/bian_owner.py`、`runtime/companion/app.js`、`runtime/companion/index.html`，须成套更新。安装包从相同提交用 `scripts/bian_kit.py` 重建和验清单，保留原有静态资源、代理和目录权限。不要在受清单管理的安装目录内零散覆盖。Windows 变更源为 `bian-app/native/OwnerClient.cs` 和 `OwnerPanel.cs`，重新发布 `Bian_Desktop_V4.exe`，目标 Windows x64 需 .NET 8 Desktop Runtime，使用原可信 `BIAN_OWNER_ORIGIN`。测试程序、开发机配置和测试数据均不发布。

## 第一阶段 · 现有回环网关只开 Gemini

保留 `gateway_inference="transition_ag"`、`software_only=true`、`software_owner=true` 和原回环 `[llm]` 配置，使用 `--transition-ag` 包。保留已有 `[ag]` 的独立 HTTPS 地址、`gemini-` 型号、`BIAN_AG_KEY` 凭据引用和安全注入，`enabled=true`。不加任何 `qwen` 字段。顶层 `cloud_calls_per_day=20`，保留原 `budget_database`。自用仅允许正数且不超过 20，按 UTC 日合计，同一账本包含逐页和自用、Web 和 Windows 的调用。失败或取消可能已占用次数，重新授权不重置计数。

```sh
"$PY" -B server/bian_runtime.py "$CONFIG" --check
"$PY" -B server/bian_remote.py owner-enable "$CONFIG" --provider ag --verified-individual
```

以运行服务实际可见的凭据做预检。核对配置类型、`remote options` 和错误输出，出现 `disabled` 表示该提供方不可用，即使预检退出码为零。审批工具只写身份库，不验证上游可达性或读取密钥。成套重启网关后登录核对自用状态。后续纯授权变更可在线生效，无需改码或重启。普通逐页模式在过渡包中仍仅允许 AG 单题。

## 第二阶段 · 停止云机本地模型，独立开通快答

只有已获得专用凭据、确认服务目标、费用和受控出口，且运维启动器、健康检查和单元依赖已解除本地模型要求后，才切到 `--model-free` 包。参照[独立运行与密钥隔离](MODEL_FREE.md)，保留同源、原身份库、AG 与原额度账本，改为 `gateway_inference="off"`，移除 `[llm]`、回退和语音配置。不要复用 AG 的密钥、额度库或端点。先在隔离副本验证无本地模型仍能启动。仅由凭据目录注入 `BIAN_QWEN_KEY`，不要把值放进 TOML、命令行、环境变量、仓库或日志。

以下为合成测试同型号的示例，实际型号、限额和服务可用性由管理员核定。`qwen_calls_per_day` 为独立请求数，示例值不代表费用授权。此 Qwen 型号会显式关闭思考，未测试真实时延。

```toml
# 顶层，在任何表头之前
qwen_calls_per_day = 5
qwen_budget_database = "/protected/example/qwen-budget.sqlite"

[qwen]
enabled = true
cloud = true
url = "https://api.siliconflow.cn/v1"
model = "Qwen/Qwen3-8B"
credential = "BIAN_QWEN_KEY"
max_tokens = 256
stream = true
include_usage = false
```

切换配置类型后旧授权不匹配，重新核实并分别开通。快答暂未就绪时可先只开 AG，最终版也可省略快答配置。

```sh
"$PY" -B server/bian_runtime.py "$CONFIG" --check
"$PY" -B server/bian_remote.py owner-enable "$CONFIG" --provider ag --verified-individual
"$PY" -B server/bian_remote.py owner-enable "$CONFIG" --provider qwen --verified-individual
```

## 撤销与回退

按需单独执行对应一行。若完整回退，先执行两行。

```sh
"$PY" -B server/bian_remote.py owner-disable "$CONFIG" --provider ag
"$PY" -B server/bian_remote.py owner-disable "$CONFIG" --provider qwen
```

- 仅新增 `owner_remote_grants` 表。授权绑定永久码摘要、来源、配置类型、提供方、规范化地址、精确模型和额度库绝对路径。重开会换授权标识，旧请求和上下文不能沿用。换码或撤销软件码会同时清掉全部自用资格。临时切走配置不会自动删除原绑定，弃用旧目标前务必显式撤销。
- 以上开通、撤销均同时停用该提供方已有的逐页许可，另一方不受影响。需要时仍可重新逐页审批。逐页待批会自动同步，刷新重登仍需新申请。要彻底停用某服务，还需禁用相应配置、凭据和出口。管理员撤销后新请求立即复核，旧页面在下次成功轮询清理。无法追回已外发内容或费用，离线页面无法远程擦除。
- 核对原码登录、另一方独立可用、旧申请不能继续派发、便签能手动恢复。身份库不可用时先隔离出口。需要回退版本时，先停外发并撤销资格，再成套切回 `2150fd37` 对应同模式网关、网页、原配置与 Windows 程序，保留现用数据库及账本，不回灌旧授权快照。已停本地模型的环境可继续使用 `off` 双关闭基础版。不要为了回退自动拉起旧模型或重放请求。

## 回环验收

从仓库根目录在独立测试环境运行，使用 Python 3.12、Playwright、OpenSSL、原生 Chrome 及 .NET 8.0.428。`CHROME` 指向浏览器可执行文件。`$OUT` 指向空的绝对路径。不要传入真实配置或凭据。

```sh
python -B -m unittest discover -s tests -p 'test_bian_remote.py'
dotnet build tests/desktop_safety/Brake.csproj -c Release -o "$OUT/test" -p:BaseIntermediateOutputPath="$OUT/test-obj/"
dotnet publish bian-app/native/Bian.csproj -c Release -p:EnableWindowsTargeting=true -o "$OUT/win-x64"
python -B tests/personal_remote_browser.py --native "$OUT/test/Brake.dll" --screens "$OUT/screens"
```

检查合成上游请求中首答 2 条消息、追问 4 条、最多 6 条（含固定提示和本题），切换与重登回到 2 条。规则、隐私拒绝、过期和撤销均不产生上游调用。限流只调用一次，失败问题不进入追问。过渡包在停止回环替身后仍能独立选择 Gemini。无模型模式不启动本地推理。该验证覆盖浏览器与 .NET 客户端协议，不替代 Windows 实机界面、正式凭据、真实服务质量与现场网络验收。
