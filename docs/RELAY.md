# 软件码双模型接入与隔离复验

**以下是历史本地模型方案。云网关请改用[无模型包和原码逐页授权](MODEL_FREE.md)。** 新方案下 Qwen 和 AG 分开审批，无需执行下文的签码或本机推理步骤。两者默认关闭。

代码和测试请固定到 `811c70ccaf286fa13a15a5501f85f90d583c67e7`，包含换码前加密备份、原生凭据 ACL 修复和隔离探针。基线 `f0842e871e563334daad920d50556b78cd6ed84b` 可独立取回。原本地配置、软件码和旧网页不会自动获得外发能力。**只验证了真实离线 Qwen 和合成的回环 HTTPS 中转。没有访问真实 AG，未验证 Gemini 的回答、速度、可用别名、计费、目标机或部署。**

**先做[只用假凭据的启动复验](CREDENTIAL_REPLAY.md)，无需换码。** 任何计划性换码或撤销前，先由本人[导出加密文件并逐项预览](BOOK_BACKUP.md)。旧码会失效，新码不能直接读旧浏览器副本。文件可凭独立口令在新码下主动导入。

## 历史证据与新入口

- [旧交接](https://github.com/hclg/bian-avatar-hardware/blob/f0842e871e563334daad920d50556b78cd6ed84b/AI_SESSION_HANDOFF.md#L75-L76)记载日常用远端 Qwen2.5-7B-Instruct，视觉、工具与深思考用 AG 上的 Gemini。[独立旧语音入口](https://github.com/hclg/bian-avatar-hardware/blob/f0842e871e563334daad920d50556b78cd6ed84b/server/main.py#L33-L42)有明确的 SiliconFlow 主机地址和模型名，[非流式调用](https://github.com/hclg/bian-avatar-hardware/blob/f0842e871e563334daad920d50556b78cd6ed84b/server/main.py#L174-L187)直接 POST。未找到这里额外套自建代理的证据。历史的数百毫秒描述来自计划和代码注释，缺少可核验的首字和对照数据。
- [另一路的基址由配置传入](https://github.com/hclg/bian-avatar-hardware/blob/f0842e871e563334daad920d50556b78cd6ed84b/server/openai_llm.py#L64-L72)。[双模型引入提交](https://github.com/hclg/bian-avatar-hardware/blob/ccf7c13d8ea66034026d6c7f9eae113f0d767fdc/server/openai_llm.py#L225-L254)与[固定版](https://github.com/hclg/bian-avatar-hardware/blob/f0842e871e563334daad920d50556b78cd6ed84b/server/openai_llm.py#L260-L287)中，带函数的调用在末角色为 tool、正文超过 28 字或含任务提示时选 agent。建流异常时 agent 可以回主模型，反向依赖另设 fallback。[普通 response](https://github.com/hclg/bian-avatar-hardware/blob/f0842e871e563334daad920d50556b78cd6ed84b/server/openai_llm.py#L201-L214)只用主备。无法从代码推断当时每次请求的线上路径。
- [固定版软件入口](https://github.com/hclg/bian-avatar-hardware/blob/f0842e871e563334daad920d50556b78cd6ed84b/server/bian_owner.py#L724-L773)校验本地模型并只调 primary，不调用这套旧路由。本轮保留机内 Qwen2.5 0.5B 离线配置。没有恢复远端 7B。更大规格的实验见[离线复验](MODEL_REPLAY.md)。

## 选择与授权

|用户选择|普通文本实际送往哪里|上下文|
|---|---|---|
|本地，默认|网关本机主模型|原本地线程最近两轮，不转 Gemini|
|联网 Gemini，仅本题|只请求一次中转|仅当前正文，发送后恢复本地|
|联网 Gemini，连续对话|当前线程新建的联网会话|仅开启后已完成的 Gemini 普通问答，最多两轮|
|按任务选择，仅本题|仅在服务端允许且用户主动选中时，较长问题或解释、分析、规划等交 Gemini，其他交本地|仅当前正文，发送后恢复本地|
|额度检查未通过|默认明确失败。可选在未发出网络请求时交本地，标明降级|仅当前正文|

1. 只有独立软件网关、启用的配置、单独签发的联网软件码和本次用户选择同时具备时才会发给 Gemini。联网不是换主机。电脑单题与自动接续保留原授权和时限，不能和联网选项叠加。前端只接收可选模式和运维填写的本机型号，不能指定 URL、模型 ID、历史正文或 API 密钥。
2. 本页便签、待办和本页提醒先由浏览器核权处理。软件边界、规则和明确事实优先于模型。两种模型均无执行或授权通道。对于疑似凭据、私密指令和已知会话事实值采取额外拒绝措施。识别规则不能发现任意隐私或可靠判断文本真伪，请勿在联网问题中自行输入个人资料。模型文字不能当作操作回执。
3. 联网连续对话使用授权摘要、随机线程和每轮更新的随机引用。引用只在客户端内存中使用，服务端新轮先消费旧引用。成功且适合继续的回复才签发下一条。联网内容不进入本地问答、主题接续、自动切换或事实。切回本地、退出、清空或换线程后客户端丢弃引用，必要时通知网关清除。换码后旧授权失效。丢失通知或中途断开时旧数据可短暂留在进程内，受原 32 个线程与 15 分钟闲置清理限制，重启不恢复。停止等待会换线程。已发出的请求可能仍完成或计费。
4. 非流式为默认。可选上游 SSE 设置 include_usage，严格等待结束标识，前端仍收到整包，不能测首字。只展示可用的助手正文，工具调用、操作承诺、内联思考、空正文和断流不能作为成功。单独的 reasoning_content 被丢弃。长度终止的有效正文单列未完且不写历史，支持取回原文后由用户决定是否本地重答。网关接受的联网正文上限为 8192 字，超界拒收。不会静默截成 180 字。
5. 沿用持久请求去重、单次在途限制和按 UTC 日预留的调用额度。被拒、撤销、超时或取消后的预留不退还。额度为请求次数，不能保证上游费用或实际生成量。已发送或结果不确定时不换别名、不自动重试、不再调用其他模型。已知 usage 用上游实际输入、输出和缓存明细记账，reasoning 是输出子集，独立计数一次。缺失或矛盾的用量不拿字数替代。未核价的联网调用保留未定价，沿用原可选无正文统计，不默认打开磁盘日志。

## 运维隔离副本

1. 使用上方固定提交的全套网关和网页。参考[软件安装](SOFTWARE.md)和[禁用状态的示例](../runtime/relay.example.toml)建立受保护的新目录。不要复用生产身份、数据库、地址或凭据。保留原本机 Qwen 的专用密钥引用与回环端口，按已核对文件填写 display_name。网页展示该配置值，不自动识别权重。开发机未测目标 2 核 3.8 GiB 资源余量，建议从现有本机 0.5B 的同配置单实例验证，不并行加载候选模型。
2. 独立获准后，由运维在受保护的配置副本中填写经核实的 HTTPS v1 基址、单个已核准 Gemini ID 与正整数 cloud_calls_per_day，使用独立持久 budget_database。确认出口仅放行已批准中转。不要同时启用新的付费选项、主备别名或设备入口。网关采用原 25 秒预算，联网上限取本地文字预算和 25 秒的较小值，反代测试预算 40 秒。max_tokens 必须在 64 到 1024，示例 256 需据截断率和实际用量另验。
3. 由服务端运维使用 systemd 的 `LoadCredential=BIAN_AG_KEY:/protected/source` 注入单独密钥。进程只从 `$CREDENTIALS_DIRECTORY/BIAN_AG_KEY` 读取，要求普通独占文件、16 到 4096 个可打印无空格 ASCII 字符。不要复制到浏览器、命令行、版本库、配置正文、日志或其他服务。不得以软件码或旧本地模型密钥替代。配置缺件时启用会失败。服务端在受控的同一凭据上下文中做 `--check`，它仅检查配置和本机资源，不能证明上游可用。
4. 启用 `ag.enabled` 后还需在独立副本为获准的个人新签联网软件码。签发会轮换该库现有码，原个人接续授权不会自动保留。以下仅供独立测试库，路径均由运维指定，输出文件必须尚不存在。不要在真实服务上复用测试步骤。

```sh
umask 077
python server/bian_runtime.py "$TEST_CONFIG" --check
python server/bian_owner.py grant "$TEST_CONFIG" --software --online-chat --output "$NEW_TEST_CODE"
```

5. 先用普通软件码验证无联网选项，再用新码登录，检查本地问答、工具、会话事实、联网单题与连续对话、主动退出、超时与撤销。调试限额和故障只用下面的回环替身。真实中转的任何调用、真实成本和生产放行均需运维另行核验。本轮没有发起。

## 不使用真实 AG 的回归

使用已备 Python 3.12、aiohttp、OpenSSL、Playwright、Chrome、CPU llama-server 和固定 0.5B，变量与[原回归](CHAT_REPLAY.md#隔离复跑)一致。测试过程使用新目录、随机密钥、临时软件码和本机自签证书。浏览器只允许访问测试页。测试中转使用本次证书验证 TLS，模拟敏感输入不会写入证据。

```sh
out=$(mktemp -d)
python -m unittest discover -s tests -p 'test_bian_relay.py'
python -m unittest discover -s tests -p 'test_bian_credentials.py'
python tests/relay_browser.py "$out/desktop"
python tests/relay_browser.py "$out/mobile" --sse
```

- [脱敏结果](evidence/models/relay.jsonl)在桌面 1360×900 走整包 12 次，手机视口 390×844 走上游 SSE 13 次。分别走真实本机 Qwen 两次。每个实际模拟请求占一格预算。页面错误和合成标记泄漏均为零。
- 两端均检查无联网权限的旧码、主动单题与连续、日常和复杂分流、事实先行、本页工具创建纠正与歧义取消、保存失败恢复、切回本地、退出、停止等待及迟到隔离。断流、认证失败、重定向、无回执和空正文均未自动重试。单测另覆限额前置降级、撤销、换码、禁止伪造历史、重启后去重、服务端取消和调用计量。
- 固定模拟样本的 length 请求上限 256，实际报告输入 322、输出 384、总量 706。600 字可见正文完整展示并标注未完，另一次 384 个输出全为思考且无正文，未报成功。SSE 分片 stop、usage 与 [DONE] 的输入 312、输出 211、总量 523，其中 reasoning 183，不额外加 183。缺 [DONE] 拒收。这里的数字来自合成协议样本，不是在线调用记录或质量评分。

## 撤销与回退

仅回退凭据补丁时按[本地模式回退](CREDENTIAL_REPLAY.md#开发机证据与回退)操作，无需重签。完整回退双模型功能时，关闭 `ag.enabled` 或移除整节，保留既有本机配置，使用原程序版本与同版静态文件启动新的隔离进程。撤销不会收回已发出的内容或费用。保留预算和去重库，不重置账本。联网授权仅增加一张绑定当前软件码摘要的表，旧程序不读取该表。若需完整回退可单独取回 `git worktree add --detach ../prior-software f0842e871e563334daad920d50556b78cd6ed84b`。不强推，不合并。

以下只对一次性测试身份演练撤销后重新签发。撤销后要再使用联网功能须另行获准并新签联网码。

```sh
python server/bian_owner.py revoke "$TEST_CONFIG" --software
python server/bian_owner.py grant "$TEST_CONFIG" --software --output "$NEW_LOCAL_CODE"
```
