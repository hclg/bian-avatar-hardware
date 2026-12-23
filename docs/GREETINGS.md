# 问候与双端首次使用

本轮从 PR 8 的 `05b8730` 接续，`da147a7` 记录原版，`0260d36` 为运行代码。测试在临时目录、新建身份和回环服务内进行。没有使用付费模型、现网、实车或现场设备。

## 从这里开始

- 固定版本的 [离线介质安装](https://github.com/hclg/bian-avatar-hardware/blob/0260d3646e10b37c31f9e4ae65ce1be31adcd4b3/docs/OPERATIONS.md#一次备料多次离线验收)、[模型备料](https://github.com/hclg/bian-avatar-hardware/blob/0260d3646e10b37c31f9e4ae65ce1be31adcd4b3/docs/SOFTWARE.md#分别准备离线模型)、[Windows 首次启动](https://github.com/hclg/bian-avatar-hardware/blob/0260d3646e10b37c31f9e4ae65ce1be31adcd4b3/docs/SOFTWARE.md#仅-windows) 和 [网关首次启动](https://github.com/hclg/bian-avatar-hardware/blob/0260d3646e10b37c31f9e4ae65ce1be31adcd4b3/docs/SOFTWARE.md#仅网关)。
- 测试用 [Qwen2.5 0.5B Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/blob/9217f5db79a29953eb74d5343926648285ec7e67/qwen2.5-0.5b-instruct-q4_k_m.gguf) 与 [llama.cpp 源码](https://github.com/ggml-org/llama.cpp/tree/7c28a74e0783f4bb74a246fb9f19bf212139e365) 分开准备。依照[固定构建步骤](SHORT.md#真实小模型与可选规划)核对适用系统、依赖、许可和摘要。PC 与网关分别启动各自的回环服务，模型地址默认 `127.0.0.1:8080/v1`。启动应用不会自动下载或启动模型。
- Windows 个人启动后在「陪伴」输入本机问题。网页使用自有网关的 `/companion/`，先点「第一次使用，没有机器人？」。用限时软件码登录。WPF 的「云端」面板需预设受信 `BIAN_OWNER_ORIGIN`，也需分别登录。仅在两端专属同一人时按[接续签发和撤销](SOFTWARE.md#原样复述和本人跨端续聊)明确开启。设备主人码、桌面令牌、共用授权和自动会话不能接续。

### 实际浏览器画面

|首次使用步骤|桌面 Chrome 1360×900|手机触摸视口 390×844|
|---|---|---|
|登录前展开帮助|[桌面入口](evidence/greetings/desktop-first.png)|[手机入口](evidence/greetings/mobile-first.png)|
|无推理服务，规则问候可用|[桌面提示](evidence/greetings/desktop-missing.png)|[手机提示](evidence/greetings/mobile-missing.png)|
|真人形态|[桌面切换](evidence/greetings/desktop-human.png)|[手机切换](evidence/greetings/mobile-human.png)|
|缺少画中画，页内小窗放大并切回 Q 版|[桌面降级](evidence/greetings/desktop-fallback.png)|[手机降级](evidence/greetings/mobile-fallback.png)|
|桌面选一轮，手机预览|[发起选择](evidence/greetings/desktop-list.png)|[确认前](evidence/greetings/mobile-list.png) · [确认后追问](evidence/greetings/mobile-greeting.png)|
|手机发起，C# 客户端接收|[实际客户端记录](evidence/greetings/software.txt)|[手机选题](evidence/greetings/mobile-subject.png)|

以上图像均取自隔离浏览器的产品页面。PC 图为桌面 Web。Windows 端使用产品 C# 客户端与 WPF 交叉构建核验，尚无 Windows 实机 UI 截图。

## 问候偏差在哪里

1. [原始模板和解码记录](evidence/greetings/original.jsonl) 中，用户先问“春天有哪些花？”，再问“选一种，写一句简短的问候。” 用户允许任选一种，没有指定某个花名。原题是同一会话，没有跨端步骤。模型收到上一轮完整列表和本题各一次，正常停止，首答就是“春天的花，你好！”。未发生删词、裁剪或二次调用。
2. [原版接续](evidence/greetings/baseline.jsonl) 的 `cross-list` 先保留原始问答，再追加另一轮“松岚”，只选第一轮。目标预览逐字等于所选问答。确认后模型只收到系统提示、选中的一轮和本题，仍然输出泛称。另一轮没有进入目标预览或模型。只增加静态提示的隔离试验仍返回“你好！”。
3. [本轮处理](../server/bian_dialogue.py) 只在明确请求写简短问候时解析可见原文。对于“有哪些”紧接“选一种”等场景，从上一轮简单顿号列表取第一个完整项。对指定的引号短语、题目或称呼，读取本题或近两轮本人原文，明确更正以新值为准。取消、冲突、同名难以区分或选中内容没有所指称呼时提示澄清。不从助手猜测中认定用户称呼，不写入个人设置。
4. [实际请求](evidence/greetings/candidate.jsonl) 保留本题，并且仅在该次主模型推理的用户消息末尾附加解析出的短语。例如原题追加“请在问候中原样使用「桃花」。” 系统提示、历史、预览和用户原话存储不变。未调用第二个模型或重试，模型原答直接显示。开放式问候、解释、引用、指定别提等用例不追加内容。此机制只识别有限的中文句式，不能保证任意自然语言约束都被遵守。

[上一轮 18 题复验记录](evidence/greetings/recall.jsonl)也已更新。编号 1639 两轮均由规则回答，模型调用为零。原问候题在这组隔离复验中以一次推理返回“桃花，你好！”。

## 准确性和调用

同一脚本用原版与当前版独立安装包运行，均采用测试用 CPU 模型、温度 0、单并发、三线程。14 组检查包括多轮铺垫和未选干扰项。原版满足 8 组指定用词、澄清或不介入条件，本轮满足 14 组。**其中 9 组真正要求写出问候且无须澄清，兼顾指定内容和问候语的为 5 → 8 组。** 其余 3 组应澄清、2 组只验证解释与引用不会误触问候逻辑。后两组均未触发，不能据此推断解释质量。引文解释题的模型原答仍只是改写题意。

|用例|原版末答|当前末答|组内推理次数 前→后|当前末轮毫秒|
|---|---|---|---:|---:|
|同端选一项|春天的花，你好！|桃花，你好！|2 → 2|250.43|
|跨端选一项|春天的花，你好！|桃花，你好！|3 → 3|366.88|
|指定人名|顾星澜，你好！|顾星澜，你好！|1 → 1|368.75|
|指定花名|银莲花，祝你快乐！|银莲花，你好！|1 → 1|321.02|
|指定短语|海边的风轻轻吹过，带来一丝凉意，让人感到舒适。|海边的风轻轻吹过，带来一丝凉爽。|1 → 1|426.58|
|更正称呼|书禾，你好！|书禾，你好！|3 → 3|367.49|
|取消后追问|你好，苏青。|请指明你想用的称呼或短语，我再写问候。|3 → 1|3.25|
|同名歧义|您好，秋澄。|两位同名，请指明要问候哪位。|2 → 1|11.76|
|明确别提|你好！|你好！|2 → 2|169.03|
|开放问候|你好！|你好！|1 → 1|131.43|
|词义解释|“问候”这个词在中文中通常指用言语表达对某人的敬意或问候。|“问候”这个词在中文中通常指用言语表达对某人的敬意或问候。|1 → 1|1957.59|
|引用原句|请选一种，写一句简短的问候。|请选一种，写一句简短的问候。|1 → 1|548.06|
|跨端题目|你好！|你好，云间小路。|3 → 3|1309.99|
|跨端未选称呼|春天好！|请指明你想用的称呼或短语，我再写问候。|3 → 2|9.84|

14 组累计 **27 → 23 次模型请求，外部服务费用均为 0**。本地 CPU 和机器资源另计。时延为隔离环境逐次读取完整响应的实测值，受机器负载影响。接续生成码、预览、撤销和确认本身不调用模型。每个新问题最多一次推理，澄清和明确取消走本地规则。所有记录只含合成样本，未保留授权或接续码。

### 仍有的限制

- “海边的风”保留了所需短语，输出却是景物描写，问候语义不通过。独立 PC 在花园话题后的最终一次答“桃花为你盛开，祝你春天愉快！”，也曾生成带大量重复、达到上限的长列表。后续“桃花。”或“桃花盛开，春色满园。”选出了花名但没有问候。见[独立样本](evidence/greetings/pc-long-list.jsonl)。不自动重写、删掉重复项或继续试调这道题。
- 只对可识别的短词、清晰的列表和有限的近两轮上下文做辅助。语义、语气、人名识别、隐私筛选与开放表达都不是可靠的身份或安全判断。共享前仍需本人预览。普通问答不发工具、操作或付费兜底请求。

## 双端清单复核

447 项单元测试与分端回归通过。对照[双端功能与权限清单](PARITY.md)，[无设备实测](evidence/greetings/software.txt)、[混版与浏览器模拟](evidence/greetings/browser.txt) 和 [分端回归摘要](evidence/greetings/delivery.txt) 分开记录。

|入口|结果与边界|
|---|---|
|PC 陪伴、设置、云端|先无网关运行产品 DesktopClient，另经 Caddy 临时证书实测 OwnerClient。配置存在而模型尚未启动时提示核对服务、端口和密钥，规则“你好”仍可用。启动回环模型后由用户新问题验证恢复，未补发。|
|桌面及手机 Web|空库软件授权，无注册、机器人或 Hub。两个视口分别打开首次帮助、登录、问答、切换真人及 Q 版、缩放和收起页内小窗、退出和再登录。未配置和已配置但未应答分别提示。缺推理服务用保留但未监听的端口实测。|
|小窗|不支持画中画时原手机窗口放大后遮挡发送。修复后，放大状态下实际检查输入框、发送和底栏导航命中目标。另在支持环境打开 Document PiP。|
|接续、授权与撤销|先发起再预览确认，当前身份和会话受限，检查未选历史不可见。桌面选花名列表，未选的天空问答没有传到手机，手机回答“桃花，你好！”。手机选“风铃草”，C# 接问后回答“风铃草，你好！”。另验预览后撤销、过期、重放、换码、异身份、暂停授权和旧路由。|
|自动切换和费用|有授权才优先电脑。终止 Hub 后网关继续新问题，原电脑恢复后重新核验。无设备软件身份保留，另测登记车离线。计量、断线和重复投递走原回归。|
|私人记忆、审批、任务与计时|实测 PC 本地逐次确认、读回与提醒取消。两种 Web 视口测试本地加密副本、恢复、篡改拒绝、到期提示和删除。没有把这些信息送入接续。|
|语音、朗读和设备|旧 Hub、读数、只停请求、权限、语音入口、计量用隔离替身或离线材料。未用真实麦克风、真人语音、实车或真实设备回执。|
|未验|Windows 图形交互、托盘、悬浮焦点及真实桌面启动，目标操作系统安装，真实手机和现场网络。未部署、合并、刷机或发布外部制品。|

## 复验

在隔离机用 Python 3.12、aiohttp、Playwright、Chrome、Caddy、OpenSSL、.NET 8。G0 为 `05b8730` 的新安装 host 网关，G 与 H 为本轮安装的网关、Hub。使用当前源码中的测试脚本，路径用绝对路径。复用 [完整构建与分端回归命令](CONTINUITY.md#复验命令与交付边界) 和 [空安装回归](SOFTWARE.md#空安装回归)，另执行以下对照。

```sh
python -I -B tests/recall_offline.py --gateway "$G0" --binary "$LLAMA_SERVER" --model "$MODEL_GGUF" --novel 05197282 --greetings --baseline
python -I -B tests/recall_offline.py --gateway "$G" --binary "$LLAMA_SERVER" --model "$MODEL_GGUF" --novel 05197282 --greetings
python -I -B tests/recall_offline.py --gateway "$G" --binary "$LLAMA_SERVER" --model "$MODEL_GGUF" --novel 04607012
python -I -B -W error -m unittest discover -s tests -p 'test_bian_greetings.py'
```

`constraint_met` 记录程序检查，`greeting_marker` 为常见问候词线索。表中还人工核对了末答语义。真实模型即使固定温度也可能出现不同结果。测试不会重试一题来挑选答复。

|制品|SHA-256|
|---|---|
|Linux 网关 manifest.json|`08b76c5a4af9cfaf78ac820f62ac85e63c3bd48855a1c3875ea39d3878c30c1c`|
|Windows Hub manifest.json|`41bc44ac57115ec4c13ea6f9c30a5534014ee300133894641d41672525d19ea3`|
|Windows 介质副本交叉构建 WPF x64|`2329732a6aba40607f93e57187f784e23c55a5c3befa134fcd550e592b681998`|
|实际安装 host 网关 manifest.json|`ffe3bccddeea7963622153da20cb7da0dcab9b2e9d6908d1e1b28ad78f954baf`|
|实际安装 host Hub manifest.json|`f82e23352f2d073888f9cc0d5cc68501feee6943a821907f3f1f253f767fba10`|
