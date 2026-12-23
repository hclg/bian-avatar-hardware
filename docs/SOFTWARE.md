# 没有机器人也能用彼岸

先在自己的主机本地初始化，或向服务维护者领取临时软件码。网页没有开放注册入口。无需创建假车、录入 Device-Id、填写车端令牌、接入麦克风或启动 OTA 监听。新界面不需要机器人固件更新。

|使用方式|最低条件|权限|
|---|---|---|
|电脑单独使用|Windows Hub 安装包、同版 WPF、.NET 8 Desktop x64 和 Python 3.12|每次个人启动生成独立桌面令牌。回环本机模式可提问、改称呼、跟踪构建。启用本机任务后可单独审批偏好和提醒|
|网页单独使用|网关安装包、受保护的新目录、可信 HTTPS 来源、限时软件码|软件问答和浏览器本地功能。不需要电脑桥、设备注册、libopus 或语音包|
|Windows 云端面板|WPF 和受信 BIAN_OWNER_ORIGIN，软件码或设备主人码|和网页相同的作用域，独立输入框，不自动发送本机草稿与历史|
|电脑协同|网关和电脑都有受保护的桥凭据，Windows 主模型已配置，软件转交单独开启|默认逐题同意。另可选择本次会话自动切换，只分享开启后最近两轮普通问答。退出、暂停、撤权、失联或换代后不复用旧票据|
|以后接车|另行获准的设备接入和现场核验，独立签发设备主人码|换码登录才有设备权限。语音桥配对和同意转交问题各自独立|

## 真实推理依赖

两个服务分别使用各自主机 127.0.0.1 的 OpenAI 兼容主模型。示例指向 8080/v1，模型名 bian-local。未准备服务时仅能使用规则与已配置本地功能，不能靠问候证明模型可用。离线介质分别按 [安装手册](OPERATIONS.md) 验证、安装，模型和推理运行时按 [本地推理](LOCAL_VOICE.md) 独立导入，不把用户模型、密钥或私有配置提交或装入通用包。

在独占的受限测试环境中，可用下列命令启动校验摘要后的 Qwen2.5 0.5B Instruct Q4_K_M。仅绑定回环，需匹配版本的 llama-server。共享机器还应使用独立的本地推理密钥文件、同一密钥的环境注入和配置中的 key_env。阻断模型进程外发并核对来源。该小模型供接入验证，回答质量需另评估。

```sh
python scripts/local_llm.py "$LLAMA_SERVER" "$MODEL_GGUF" --small --key-file "$MODEL_KEY_FILE"
```

下列初始化器只写入新目录，不运行模型或改变服务。两端分别在已安装目录执行，使用该端虚拟环境的 Python。将 `key_env = "BIAN_LOCAL_LLM_KEY"` 写入生成配置的 [llm] 节，按上述模型配置在受控进程中注入。单用户隔离回环未启用模型认证时可不设 key_env。Windows 个人模式应在独立进程内运行，始终使用当前用户私有 ACL 目录。

### 分别准备离线模型

本次小规格使用 [固定 Qwen2.5 0.5B Q4_K_M 和 llama.cpp 构建步骤](SHORT.md#真实小模型与可选规划)。对每种目标系统独立核实 CPU 程序和许可，按 [安装手册](OPERATIONS.md) 准备额外的模型介质，inventory 含 `llm` 与 `inference` 两份已核准资料。普通软件包不带权重。以下只使用本地文件，目录变量为绝对路径。角色分别用 gateway / linux 或 hub / windows，Windows 备料时另加 `--nuget "$FEED"`。

```sh
python scripts/bian_kit.py prepare "$MEDIA" --role "$ROLE" --target "$TARGET" --assets "$INVENTORY" --offline --wheels "$WHEELS"
python scripts/bian_kit.py verify "$MEDIA" --digest "$TRUSTED_MANIFEST_SHA256"
python scripts/bian_kit.py inference "$MEDIA" "$MODEL_DIR" --small --digest "$TRUSTED_MANIFEST_SHA256"
```

在目标机使用单独保存的 inference_digest 和新的受保护密钥文件，Windows 的程序名为 llama-server.exe。用当前安装包的 Python 运行。检查成功后去掉 --check 才会启动模型。

```sh
python scripts/local_llm.py "$MODEL_DIR/llama-server" "$MODEL_DIR/model.gguf" --small --check --inference-digest "$INFERENCE_DIGEST" --key-file "$MODEL_KEY_FILE"
```

模型端口默认 8080。两机各自使用独立密钥，勿复用桥或访问码。应用与模型分别启动，模型未就绪或校验失败时先恢复已核验的模型目录，不添加付费兜底。

### 仅 Windows

```powershell
.venv\Scripts\python.exe scripts\bian_init.py pc personal --tasks
.venv\Scripts\python.exe scripts\bian_build.py desktop --source nuget
powershell.exe -NoProfile -File runtime\ops\windows.ps1 -Personal -Config personal\hub.toml
```

已提供匹配的 dist/desktop 可跳过构建。省略 --tasks 不启用任务与显式偏好。主窗口直接提问，进入任务点选命令并发送，确认前用“查看任务”检查内容和时限。桌面输入只使用本机主模型或固定规则，旧 Hub 没有 /api/v4/local 时明确失败，不切旧接口。个人启动不传入旧车地址。原有手控用户继续使用原来的启动方式。

### 仅网关

```sh
umask 077
.venv/bin/python scripts/bian_init.py software private-web --origin https://companion.example.invalid
.venv/bin/python server/bian_runtime.py private-web/gateway.toml --check
.venv/bin/python server/bian_runtime.py private-web/gateway.toml
```

用受信精确 HTTPS 源替换示例，不带路径或尾斜线。只在本机读取 private-web/owner-once.txt，安全交付后删除文件。访问码默认 24 小时，可重复登录直至轮换、撤销或过期。只存摘要和时限。勿放入 URL、启动参数或日志。网页使用 /companion/。Windows 在启动前设 BIAN_OWNER_ORIGIN 为相同来源，然后到「云端」。代理只放行运行包中列明的静态文件和 /companion/api。Caddyfile.software 仅供本机回环验收，真实代理接入另行评审。

```sh
.venv/bin/python server/bian_owner.py revoke private-web/gateway.toml --software
.venv/bin/python server/bian_owner.py grant private-web/gateway.toml --software --output private-web/new.txt
```

同一来源、库和单一软件主人身份。每次登录、重新打开或清除对话使用新的随机会话。网关只给软件模式的本地模型最多两轮上下文，限 32 个临时会话，闲置 15 分钟清掉，重启不恢复。注销清空客户端，不等于立即删除服务器内存。网关未收到原始语音、便签或本页待办。网页听写要求支持 processLocally 的本地中文包和逐次点击，朗读仅 localService 中文音色。系统输入法、Windows 听写的网络权限由操作系统管理。隐私敏感时用文字。

### 等待与重试

发送后可继续输入。第二条留在输入框，等上一轮结束后手动发送。点「停止等待」会切换到新对话并关闭自动模式，迟到回复不会进入新会话。网关可能仍在处理，此时新问题可能收到忙碌提示。失败时「取回原文」只恢复草稿，不会重发。访问码失效需重新登录。网络中断、后台标签页或代理超时都可能让客户端无法确认结果。

本地纯文字主模型的等待时间按顶层 `text_timeout`、已配置的 `timeout`、默认 34 秒的顺序取值。范围大于 0 且不超过 60 秒。Hub 最多等 34 秒，桌面 HTTP 为 38 秒。经电脑桥的单题或自动转交仍须在原 6 秒有效期内返回，慢模型可在 PC 直接提问。Web 收到新版网关预算后额外留 6 秒传输余量，预算不足 8 秒时按 8 秒计算余量起点。旧网关仍按 70 秒等待。若要离线验证 29 秒推理，可在有 40 秒代理预算的隔离副本上将 `text_timeout = 34` 放在首个 TOML 节之前。此项不改变语音或付费模型预算。

### 原样复述和本人跨端续聊

本机个人输入和软件聊天支持明确指明的短编号。试问“请原样记住编号 001001。”再问“请复述刚才的编号。”，或“请原样复述「星星星星」”。受限规则只根据本人输入，保留前导零和重复，缺少唯一编号时请用户澄清。最多回看本会话最近两轮。逐题勾选电脑时只可引用本题。本机原样复述另存两轮临时编号输入，清空会话或改配对时清除，不入语音上下文或私人偏好。自动模式中仍须先核对路由与授权。

默认相互独立。维护者确认单一软件码专属本人且两端都由本人控制时，才可在**新建**软件身份时加 `--personal-continuation`。共享、多人、不能核实归属时不启用。以下两种方式择一。第二条会使旧码及其本机加密便签恢复资格失效，请先在原端妥善处理便签。不可用原访问码作为接续码。

```sh
.venv/bin/python scripts/bian_init.py software private-web --origin https://companion.example.invalid --personal-continuation
.venv/bin/python server/bian_owner.py grant private-web/gateway.toml --software --personal-continuation --output private-web/personal-new.txt
```

1. 两端在同一受信网关各自登录同一有效个人软件码。它验证同一份个人授权，不能鉴别人脸、实际持有人或终端物理身份。旧码、设备主人码、仅本机令牌及自动会话均不开放。自动模式另起会话，关闭后不能带入自动历史。设备页的配对与语音上下文另走原授权。
2. WPF「云端 → 跨端续聊 → 查看最近两轮」或网页「陪伴 → 跨端续聊」。在默认网关问答里选一轮，查看完整原文，确认不含私人数据后生成接续码。只支持短中文普通模型问答。最近两轮含疑似敏感数据也可能无法选择，数字、链接、规则回复、便签、私人记忆、审批和单题电脑回答均不在候选内。文字筛选有局限，请本人核对。
3. 保持发送窗口开启。在另一端上述入口手动输入 16 位临时接续码，点「预览接收」，核对后点「确认并新开对话」。只以选中问答替换目标当前对话。下一题由网关处理，勾选仅这次用电脑不会附带这段上下文。权限、令牌、任务、操作和其他对话均不转交。接续不会调用模型或触发工具。确认后原端仍可独立聊天。
4. 生成起 90 秒内有效，仅首次预览的另一会话可确认。任一端可撤销未接收的码。关闭网页对话框会请求撤销，WPF 点「清除预览并撤销未接收的码」。断网或强退时撤销可能未送达，以过期为准。已接收的内容不可远程收回。重启网关清空临时会话。全局停用时按上文撤销软件码，另行签发不带开关的新码。

### 自动切换与撤销

1. 使用同版网关和 Hub。两端先各自核实本机回环模型。各自检查私有配置，以下项目写在 TOML 顶层，放在 [llm] 前。网关设 `bridge = true`。Windows 示例为
   ```toml
   bridge_url = "wss://companion.example.invalid/bian/hub"
   software_chat = true
   automatic_chat = true
   ```
   软件协同使用双方单独注入的同一 BIAN_LINK_TOKEN，仅给本人的一台电脑使用。仅为可信服务配置独立 /bian/hub 出站桥，不公开 Windows 端口。自动模式默认关闭。只开 software_chat 时仍逐题勾选，电脑只收本题。设备主人另需 owner_chat、当前设备和有效配对。设备权限不能代替软件授权。
2. 在 Windows 设置查看电脑标识。手机或电脑网页选「陪伴 → 自动切换」，WPF 选「云端 → 本次会话自动切换」。仅在标识与自己的电脑一致时确认。软件模式的配对依靠专用受信桥和电脑标识核对，无需机器人。标识用于比对，凭据和数据库须单机保管，复制完整 Hub 环境会破坏这项保证。
3. 默认网关本地模型处理，基础问答始终走规则。开启后，新普通问题先到网关。它仅把本次自动会话最近两轮已确认的普通问答连同新问题交给本次选定的回环主模型。网关、本人电脑可见这些文字。不会读取电脑任务、桌面工具、偏好、审批、其他对话或网页便签。请勿输入私密内容。界面有常见敏感词提示，不能自动识别所有隐私。普通聊天无执行权限。
4. Hub 连接断开或已确认本机模型端口未监听时，新问题由网关回环模型回答。只有原电脑的数据库绑定、策略、授权、用户与会话仍有效，重连后才重新取票优先交给电脑。网关和代理仍须在线，失联判定要等待传输层超时。端口可达不保证模型健康。派发前若状态变化，本题拒绝。派发后失联或超时则结果未知，不改送、不自动重投、不切备用模型。以每条回答的来源为准。
5. 「关闭自动」立即停止使用该凭据并请求清除网关会话。退出、刷新、清空对话、换码、网关重启、电脑重新配对或 Windows 设置暂停都会使原选择不能继续。网络中断时无法通知对方，网关最多保留至闲置超时，复连必须重新校验。电脑端暂停后在网关下次核验时生效，不能撤回已派发内容。恢复接收后需重新核对选择。自动模式最多 32 个活动会话，每个限 1024 次新模型提问，最后一次有效模型回答后闲置 15 分钟失效。浏览器前台每 4 秒更新。不同标签页和设备没有隐式续聊。
6. 全局撤销用上文 `revoke ... --software`。确认旧码失效。若只想回到逐题模式，先关闭当前会话，在电脑暂停，停 Hub 后移除 automatic_chat 并复核配置，重启后恢复软件问答。要完全禁用电脑转交，移除软件和设备问答授权，保留原有其他业务所需配置。必须退回原包时先停当前服务，按 [分端回退](OPERATIONS.md) 启用已验证的上一套兼容版本和配置，保持同一最新授权、预算、去重和本机任务库，不回灌旧库。旧版无法理解自动会话，需重新登录。不要重放未知请求。

### 本机便签、待办与提醒

使用软件码登录网页，在普通模式的消息框试用以下操作。每次只处理一项。「本页工具」会显示结果，可到「记忆」或「任务」核对实际列表。

- 说“记一条便签，聚会在北门”，接着说“说错了，改成聚会在南门”，再问“现在有哪些便签？”
- 说“添加待办：取快递”或“把还书加到待办里”。有多条时说“取消待办”，根据列出的顺序说“第二条”或“算了”。也可直接说“把第一条待办改成取包裹”。“算了”只放弃这次选择，已写入的条目保留。
- 说“十分钟后提醒我休息”“把提醒改成二十分钟后”或“取消提醒”。普通待办没有计时。需要长期可靠的提醒请使用独立工具。

本页指代最多保留两分钟。换话题或改动列表后请明确指定条目。识别到的本页操作只向网关核对授权，不上传正文、工具回执或列表，不交给电脑。自然语言识别有范围限制，隐私内容建议直接使用列表表单。操作反馈为“仅本页”或“保存失败”时请保留这一页。在「记忆」核对后可重试保存，遇到其他页面修改时先核实副本。不要重新提交已经生效的操作。

网页默认仅本页。「记忆 → 开启保存」后只对固定浏览器、来源及本次有效访问码保存加密副本。恢复需登录相同访问码，点「恢复」，确认替换现有临时项。使用 Web Crypto HKDF 和 AES-GCM，密钥由随机访问码和独立用途派生，不存访问码。未登录的页面不读副本。最多 100 项。等到显示保存成功再退出。未启用时刷新即清除，启用后可在记忆页删除副本并停用保存。换码、到期前请先处理原副本，过期后只能在浏览器清理该站点数据。避免共用或不受信任的浏览器和同源脚本。浏览器可能清除数据，备份和扩展不受应用控制。

任务页可添加纯待办和计时提醒。关页后没有后台唤醒，恢复时按原截止时间显示到期项，不重放提醒或执行任务。Windows 本机提醒与偏好按独立 profile 存储，保留本机逐次审批。两端不互传备忘、文件、审批码或提醒。

### 后续独立配对

以后要接入已审核的设备网关时，在原软件服务完整备份和停写后使用同一 owner_origin 与最新 owner_database，在设备网关配置中保留 software_owner=true，移除 software_only，按 [设备权限](CLOUD.md) 另行核实注册和配对。不能同时运行两个活动实例。设备主人和软件主人是库中两条不同的记录，轮换一方不会移除另一方。新进程重新发会话证明，保留去重库，旧事件不重放。设备缺席、注册损坏或需回退时可继续独立软件配置，勿回灌旧数据库。此操作不在本次授权内。

## 空安装回归

在源码根目录使用测试环境 Python 3.12、Playwright、aiohttp、Chrome、Caddy、OpenSSL、.NET 8.0.428 和本机 CPU 推理包。G 和 H 为两个新安装的 host 目录，非介质。下列变量均为绝对路径。测试只在临时目录启动回环进程，无设备模拟。按顺序先测仅 PC，关掉 Hub，再测两种视口独立会话，然后加入软件桥，暂停恢复、断线和重启，最后撤权。加 --mixed 在上述检查后临时创建独立设备登记和设备主人码，测试已绑定无设备会话。配对再掉线另由 test_bian_owner.py 以协议替身测试。

```sh
dotnet build tests/desktop_safety/Brake.csproj --artifacts-path "$OUT/native" --source "$FEED" -c Release
python -B tests/software_offline.py --gateway "$G" --hub "$H" --binary "$LLAMA_SERVER" \
  --model "$MODEL_GGUF" --native "$OUT/native/bin/Brake/release/Brake.dll" \
  --chromium "$CHROME" --caddy "$CADDY" --proxy "$G/runtime/ops/Caddyfile.software" --screens "$OUT/screens" --mixed
```
