> **2026-12-26 补充：生产长期软件授权兼容。** 下文的逐页许可仍可使用。另有仅适用于本人独占、已核验永久软件身份的提供方授权，默认不存在。软件码本身不授予模型或设备权限。server/bian_remote.py 的 owner-enable / owner-disable 仅限离线管理员操作，按提供方独立核实本人意愿、服务目标、模型及预算。开通或撤销会使该提供方旧页面证明失效。禁止为升级而开通、换码或重建数据库。更改模型目标、账本路径、身份或撤权后要重新核对。验收使用 tests/test_bian_remote.py 的合成身份，不对生产执行授权测试。

# 云网关不运行模型，原软件码按页申请远端对话

从 `eff1f9659c66a85cbc36201dd4404a43f48fe25d` 增量开发。后端与打包在 `9b2b818`，完整功能复验提交为 `72dfb70119638677681e2775fbf5ee0b5b98a5dc`。**当前建议只启用无模型、无外发的基础版。** 本文的联网和电脑切换验证均使用合成数据与回环替身。未接触生产，未开通远端服务，未改任何现网软件码、服务或出口。只在获准的本人 Windows 上考虑本地推理。

## 先保护原码和本页资料

1. 本人在原浏览器与原站点先核对码尚有效，把未保存内容存好，按[本页加密备份](BOOK_BACKUP.md)操作并独立预览，再刷新或切包。未保存的临时项可能在退出、刷新或原码真正过期时丢失。不要交出软件码、备份、口令或浏览器副本。
2. 切换必须保持原 HTTPS 来源（含端口）、原软件身份库、绑定、令牌与到期时间。保留去重和用量账本，使用一致的 SQLite 备份并考虑 WAL，别用过时快照覆盖现库。不要在原目录初始化、重新签码、撤销软件身份、续期或清站点数据。新界面登录原码后在「记忆」主动恢复并核对。这个功能不会延长原码有效期或绕开撤权。
3. [旧版签发逻辑](https://github.com/hclg/bian-avatar-hardware/blob/eff1f9659c66a85cbc36201dd4404a43f48fe25d/server/bian_owner.py#L93-L110)先删除同一软件身份和附加授权，再生成新码，并把 `online_owner` 绑定到新令牌。旧码失效，新码无法解开旧副本。因此**不要用旧的 `grant --online-chat`**。新模式拒绝这条签发路径，也不接受旧联网标记代替网页许可。仅追加 `remote_pages` 表管理短期授权，原码及本页加密格式均不变。
4. 一个软件码无法区分所有持有人。仅由受信管理员通过独立渠道核实本人、此页由本人独占、软件身份仍有效且归属明确，逐项批准。不能核实时保持禁用。同码的另一标签页、电脑或旧会话不会自动获得许可。已有访问码泄露或多人共用的风险不由该机制消除。

## 一、先让网关独立运行

[配置示例](../runtime/model-free.example.toml)包含两个默认关闭的选项。首次隔离复验可只放以下顶层配置，目录预先建立并限服务用户访问。示例来源和路径都是占位。

```toml
role = "gateway"
gateway_inference = "off"
software_only = true
software_owner = true
owner_origin = "https://companion.example.invalid"
owner_database = "/protected/test/owner.sqlite"
bridge = false
share_context = false
move = false
timeout = 25
text_timeout = 25
```

- 无 `[llm]`、`[fallback]`、语音、设备或 OTA 设置。旧版裸网关有基础规则，[电脑自动切换](https://github.com/hclg/bian-avatar-hardware/blob/eff1f9659c66a85cbc36201dd4404a43f48fe25d/server/bian_owner.py#L379-L385)、[开放问答](https://github.com/hclg/bian-avatar-hardware/blob/eff1f9659c66a85cbc36201dd4404a43f48fe25d/server/bian_owner.py#L869-L882)与[旧 AG 入口](https://github.com/hclg/bian-avatar-hardware/blob/eff1f9659c66a85cbc36201dd4404a43f48fe25d/server/bian_providers.py#L259-L279)依赖本机模型。新包带 `runtime/model-free` 标记，启动和预检拒绝遗留推理配置。仅监听回环软件端口，不探测旧模型，不启动推理、语音或设备服务。可用问候、时间、会话事实和本页工具。无可选模型时自由问题明确提示。
- **仓内**入口为 `server/bian_runtime.py`。[通用单元](https://github.com/hclg/bian-avatar-hardware/blob/72dfb70119638677681e2775fbf5ee0b5b98a5dc/runtime/ops/bian.service)直接启动它，没有模型依赖。包内 `Caddyfile.software` 只供回环测试。**运维专属**的 `ops/live_launch.py`、实际单元和覆盖文件不在本仓。下列迁移约束来自运维反馈，本轮未读取或改动这些文件。
- 在运维隔离副本先让启动器的运行、预检和健康检查共同识别 `off`，跳过本机模型配置、旧端口、密钥、进程和就绪探测。保留原用户、目录保护、监听口、访问控制、反代和其余校验，可直接按下文调用标准入口。核对完整生效单元及反向依赖，仅解除与旧模型有关的 `After=`、`BindsTo=` 和可能的拉起、预检、自动重启关系。保留其他依赖，不要只清排序关系或套用通用单元覆盖现场隔离。参阅 [systemd 单元依赖语义](https://manpages.ubuntu.com/manpages/noble/man5/systemd.unit.5.html)。
- 暂时保持仅回环出站。先在隔离副本以双关闭配置启动，确认 `/ready`、`/companion/`、登录和便签可用。再停止模拟旧模型，复验进程仍在、旧端口零调用、原码可恢复数据。只有具备另行变更授权并查明无其他依赖时，运维才可按维护流程停用旧推理服务及其启动触发器，核对重启后不回拉。无需搬运旧权重、读取或迁移其密钥。独立运行验收失败时不要进入联网阶段。

## 二、独立配置服务与额度

[旧语音入口](https://github.com/hclg/bian-avatar-hardware/blob/f0842e871e563334daad920d50556b78cd6ed84b/server/main.py#L33-L42)和[非流式请求](https://github.com/hclg/bian-avatar-hardware/blob/f0842e871e563334daad920d50556b78cd6ed84b/server/main.py#L174-L187)只能证明当时的 SiliconFlow 默认值。[另一路](https://github.com/hclg/bian-avatar-hardware/blob/f0842e871e563334daad920d50556b78cd6ed84b/server/openai_llm.py#L64-L72)从配置取得基址。旧版运行时的实际线路、代理、可用授权、速度和费用均不能据此认定。当前没有可复用的已核实 Qwen 凭据。

**先决条件**为书面确认可用账户、服务商与模型、用途、数据处理、额度及费用上限，有单独服务凭据和最小出口策略。未满足就保持对应项禁用。仅在受控配置副本加入下例，正数为示意值，需获批。AG 继续关闭。

```toml
# 以下两项必须放到第一个表头之前
qwen_calls_per_day = 5
qwen_budget_database = "/protected/test/qwen-budget.sqlite"

[qwen]
enabled = true
cloud = true
url = "https://api.siliconflow.cn/v1"
model = "Qwen/Qwen2.5-7B-Instruct"
credential = "BIAN_QWEN_KEY"
max_tokens = 256

[ag]
enabled = false
```

- Qwen 仅允许上述 HTTPS 基址和 7B 标识，使用非流式 `POST /v1/chat/completions`。本机合成复验才用测试来源及 `https://127.0.0.1:<port>/v1`。不借用任何旧密钥、AG 别名、模型或额度。AG 如另获准，使用独立审核的 HTTPS v1 基址和 `gemini-` 标识、`BIAN_AG_KEY`、顶层 `cloud_calls_per_day` 和独立 `budget_database`。参见禁用示例。两者使用不同的持久库及独立注入，配置冲突或启用时日限无效则预检失败。启用但缺少合法凭据时该提供方停用，预检及网页均提示。基础网关仍可启动。
- 凭据仅由运维为该网关服务设置 `LoadCredential=BIAN_QWEN_KEY:/protected/source-for-qwen`。AG 获准时单独配置 `LoadCredential=BIAN_AG_KEY:/protected/source-for-ag`。仅从 systemd 的凭据目录取值，配置只放固定引用。沿用打开同一文件描述符后核对属主、权限和精确服务 UID ACL 的校验。不放到网页、环境变量值、命令行、日志、包或仓库。不得打印请求头、正文、申请串或证明。
- 只为此服务允许获批目标的必要 DNS 与 HTTPS 443。按真实环境用能限制目标域名和端口的受控出口，保持其他访问拒绝、TLS 主机验证、现有回环与反代隔离。`IPAddressAllow=` 匹配地址或网段，不能按域名和端口精确限制，见 [systemd 资源控制](https://manpages.ubuntu.com/manpages/noble/man5/systemd.resource-control.5.html)。禁止全网或共享 CDN 大段放行。请求不读环境代理、不跟随重定向，不能只设代理环境变量。若现有设施无法限定出口，保持关闭。
- 按 UTC 日预留**请求次数**，并非价格上限。一次在途，失败或取消不退预留。`max_tokens` 独立限制为 64 至 1024，不能保证实际计费量。外发文字时限取 `text_timeout` 与 25 秒较小值。可选无正文账本以 `external_provider` 区分，按返回的 usage 计量，推理量已在输出内，不重复累计。页面为本进程汇总。未核价保留未知。需要费用硬限须另有服务商侧保护。

## 三、原码本人逐页授权

1. 在同一受信网页用有效原码登录，「远端许可」选择提供方，再点「生成申请串」。由本人将申请串经独立、已核实的私密渠道交给管理员，保留原页面，不发送软件码。申请串 10 分钟内可批准，绑定来源、当前软件授权摘要、提供方、端点、型号和本页随机证明的摘要。256 位随机证明只在当前页内存使用，经同源 HTTPS 提交给网关，外部推理服务看不到它。申请串本身不能使用模型。
2. 受信管理员在核对本人和申请来源后，用受保护的临时文件 `$REQUEST` 保存单条申请串。在与网关相同的工作目录、配置及数据路径执行下列离线管理命令。`$PY` 指向安装包虚拟环境的 Python。无公开批准接口。`--verified-individual` 表示管理员已完成独立核实，程序无法替代这个步骤。

```sh
"$PY" -B server/bian_remote.py approve "$CONFIG" --provider qwen --request-file "$REQUEST" --verified-individual --minutes 15
```

3. 默认 15 分钟，允许 1 至 60 分钟且不超过原码期限。每个提供方同时仅一页，批准新页会使同一提供方旧许可失效。AG 另用该提供方新生成的申请串和 `--provider ag`。回到原网页「检查许可」，关闭窗口后仍默认「仅规则与本页工具」。由本人明确选「仅本题」或「连续对话」。拒绝或不选择就不外发。本页操作请用普通模式。
4. 「仅本题」不带历史，用完回到默认。「连续对话」只接续开启后同一许可、同一线程及同一提供方最近两轮已完成普通问答，以一次性引用串联。退出此模式、取消或换线程不续发。旧聊天、便签、待办、本页回执、会话事实、设备权限和任务不作为模型上下文。规则和明确事实优先，模型没有工具执行权。对疑似凭据和敏感内容额外拦截，无法识别所有用户手工输入的隐私，勿主动粘贴私人内容。
5. 要单独停用，网页点「撤销本页许可」，或管理员以批准时的申请文件执行下列命令。保管该文件至撤销或到期后安全移除。不要执行旧的软件码撤销命令。

```sh
"$PY" -B server/bian_remote.py revoke "$CONFIG" --provider qwen --request-file "$REQUEST"
```

6. 换码、吊销、原码或短期许可到期都会拒绝后续调用。重新批准不能复活已用证明。网关在派发、额度预留后、结果接收时复查，进程内自动会话和远端历史约每秒复核清理。库中保留失效的摘要用于防重放，不存聊天。网页主动撤销立即清除对应气泡，管理员撤销由页面下次成功轮询感知。离线页面无法远程擦除，断线或关闭可能未送达释放通知，必要时让管理员撤销。已发内容和可能发生的费用无法追回。超时、限流、空答、在途撤权、取消和结果不明均不补发或换提供方。可见截断标未完，不进入历史。刷新或重新登录需新申请。

## 四、Windows 优先和回切

默认 `bridge=false`。只有独立批准的一台 Windows 已配置本机模型和受信出站桥时，才在网关开启 `bridge=true`。按原机制两端单独注入专用 `BIAN_LINK_TOKEN`，Windows Hub 设置 `bridge_url="wss://companion.example.invalid/bian/hub"`、`software_chat=true` 和 `automatic_chat=true`，不公开电脑端口。不要为了联网打开设备、个人接续或上下文共享。单次「仅这次用电脑」不附加远端许可。

新自动模式入口在**网页**。需先有独立 Qwen 许可和在线电脑的有效授权，再核对 Windows 电脑标识、确认对话框的离线外发范围。电脑优先，只有已确认桥断开或其模型端口离线时，新问题才到远端 Qwen。两端各自保留该自动会话中自己最近两轮，彼此不传。原电脑、策略和授权重核通过后，从下一条回切。状态不明、在途失联、端口有监听但答复失败或路由票据变化均不另发。许可失效、退出、关闭、重启或闲置 15 分钟需重新选择。旧 WPF 不签发新网页许可。尚未授权电脑或电脑从未在线时，可独立选择已获准的 Qwen 单次或连续模式。任何情况都不自动选 Gemini 或启动云机本地模型。

## 五、可重复的隔离验收

在全新、只允许回环的开发环境使用 Python 3.12 和已审核、符合 `runtime/requirements.lock` 的离线轮包。`$KIT`、`$INSTALL`、`$FRESH` 指向不同的全新绝对路径。测试进程不要继承任何实际服务环境、身份、数据库或凭据。`$WHEELS` 仅包含目标运行时依赖。`host` 在当前开发平台安装，Linux x86-64 另以 `--target linux` 和对应离线轮包构建。在可信构建端独立记录并传递清单摘要，不从收到的未知包自行决定信任。

```sh
python scripts/bian_kit.py prepare "$KIT" --role gateway --target host --offline --model-free --wheels "$WHEELS"
# DIGEST 取可信构建记录中的 manifest SHA256
python scripts/bian_kit.py verify "$KIT" --digest "$DIGEST"
python scripts/bian_kit.py install "$KIT" "$INSTALL" --digest "$DIGEST"
(
  cd "$INSTALL"
  .venv/bin/python -B scripts/bian_init.py software "$FRESH" --origin https://companion.example.invalid --model-free
  .venv/bin/python -B server/bian_runtime.py "$FRESH/gateway.toml" --check
)
```

仅对空白测试目录用上面的初始化器。预检应显示 `gateway local inference off` 和 `remote options: none`。手工复验时在安装目录用同一环境移除 `--check` 前台启动，核对 `127.0.0.1` 的 `/ready` 后结束测试实例。全链路测试另建隔离目录自行启动，不需要交出软件码。使用已装 Playwright、Chromium、OpenSSL、Caddy、开发依赖与包含 `eff1f96` 历史的源仓。`CHROME` 为浏览器可执行文件路径，`$CADDY` 为审核过的本机程序。

```sh
python -m unittest discover -s tests -p 'test_bian_remote.py'
python tests/model_free_contention.py
CHROME="$CHROME" python tests/model_free_browser.py --gateway "$INSTALL" --caddy "$CADDY"
# 完整历史回归还需原测试依赖和已核实的本地 BIAN_TEST_OPUS
python -m unittest discover -s tests -p 'test_bian_*.py'
```

|复验项|本轮结果|
|---|---|
|无模型构建|开发机 macOS arm64 构建、校验、安装、启动。交叉准备并校验 Linux x86-64 包。清单无模型、llama-server、旧入口和本机推理启动器。旧配置与部分迁移配置各拒绝一次。|
|[桌面和手机证据](https://github.com/hclg/bian-avatar-hardware/tree/codex/bian-chat-receipts/docs/evidence/remote)|Chromium 1360×900 和 390×844 各复验两轮，结果一致。每个视口每轮远端 Qwen 替身 7 次，AG 替身 2 次，电脑替身 3 次。计数含预期的 429、超时、撤权和电脑 503，不能换算为有效回答率。旧模型调用、重发和检测到的合成标记泄漏均为零。|
|原码和恢复|旧网页 `eff1f96` 同一浏览器、同源、临时原码保存加密便签。停止模拟旧模型，在新网页主动恢复，授权前、在途撤销后、双关闭重启后仍可读。身份记录和浏览器密文逐字一致。同码另一标签未获许可。|
|独立许可与接续|真实网关、Caddy 和 Hub 进程连接回环替身。两轮连续问题发往同一提供方。电脑模型离线、桥断开、原电脑恢复、在途失效、换码、旧授权标记、错页、跨提供方、429、401、空答、截断、日限和已消费请求由浏览器或单测覆盖。|
|锁竞争|早期手机回归分别遇到等待自动切换、打开许可和等待撤权测试派发超时，未确认三次同因。另行并发复现授权库短锁被误判成失效。`model_free_contention.py` 在 `9b2b818` 与 `72dfb70` 各用 2,000 次并发读取，一次记录为 135 次误拒降到 0，调度会影响数值。持续锁库的确定性测试拒绝操作并返回 503，原码和草稿仍在。修复后两轮双视口通过。|
|历史回归|`72dfb70` 下 492 项通过，含本轮 8 项。另将历史浏览器脚本的本地模型入口替成回环 HTTP 假服务，旧 AG 整包及上游 SSE 两视口分别收到 12、13 次替身调用，旧加密备份两视口各恢复 5/5。此处无真实模型推理。|

只验证了合成协议、用户可见状态、授权和路由。未验证真实 Qwen 或 AG 的授权、响应质量、首字、时延、定价、限额或用量准确性。Windows 一侧在开发机运行同版 Hub 与假模型，未接真实 Windows、WPF、机器人或设备。未在目标 Linux、运维启动器、真实 systemd 单元及出口策略下运行，不能据此判定现场可直接启用。服务器端原生 LoadCredential 复验需由运维在独立副本按同一流程、以全新假值和回环端点完成。

## 六、失败与回退

1. 停止新的联网选择，先分别用许可撤销命令停用对应页面。确认不再接收新请求，不追发在途或结果未知的问题。恢复仅回环策略，保留账本、去重和身份记录，不复用旧授权表快照。若授权库不可用，先切断外发并隔离服务，恢复后再核验撤销。
2. 优先在同一无模型版本保持 `gateway_inference="off"`，去掉两节提供方或令各自 `enabled=false`，撤去其凭据装载及出口，保留有效的独立数据路径。若为电脑桥故障，另行关闭自动、按原审批停用桥。执行预检并在隔离副本重启，核对 `remote options: none`、无旧端口访问、原码登录、便签恢复和基础问答。
3. 必须回退代码时以 `eff1f9659c66a85cbc36201dd4404a43f48fe25d` 的网页和网关成套回退，另备不含新字段、`[llm]`、`[fallback]` 或 `[ag]` 的纯软件规则配置。预先独立验证旧启动器可脱离本机推理，若仍强依赖旧进程，保持第 2 步关闭状态。旧版本没有新许可功能。本轮实测的是同版双关闭回退，未执行旧版运维回滚。任何回退都不默认恢复云主机推理、外发、续期、换码或重放请求。
