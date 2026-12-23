# 没有机器人也能用彼岸

先在自己的主机本地初始化，或向服务维护者领取临时软件码。网页没有开放注册入口。无需创建假车、录入 Device-Id、填写车端令牌、接入麦克风或启动 OTA 监听。新界面不需要机器人固件更新。

|使用方式|最低条件|权限|
|---|---|---|
|电脑单独使用|Windows Hub 安装包、同版 WPF、.NET 8 Desktop x64 和 Python 3.12|每次个人启动生成独立桌面令牌。回环本机模式可提问、改称呼、跟踪构建。启用本机任务后可单独审批偏好和提醒|
|网页单独使用|网关安装包、受保护的新目录、可信 HTTPS 来源、限时软件码|软件问答和浏览器本地功能。不需要电脑桥、设备注册、libopus 或语音包|
|Windows 云端面板|WPF 和受信 BIAN_OWNER_ORIGIN，软件码或设备主人码|和网页相同的作用域，独立输入框，不自动发送本机草稿与历史|
|电脑协同|网关和电脑都有受保护的桥凭据，Windows 主模型已配置，软件转交单独开启|每个问题单独同意，只传本题，不发送网页历史。退出、暂停、撤权、失联或换代后不复用旧票据|
|以后接车|另行获准的设备接入和现场核验，独立签发设备主人码|换码登录才有设备权限。语音桥配对和同意转交问题各自独立|

## 真实推理依赖

两个服务分别使用各自主机 127.0.0.1 的 OpenAI 兼容主模型。示例指向 8080/v1，模型名 bian-local。未准备服务时仅能使用规则与已配置本地功能，不能靠问候证明模型可用。离线介质分别按 [安装手册](OPERATIONS.md) 验证、安装，模型和推理运行时按 [本地推理](LOCAL_VOICE.md) 独立导入，不把用户模型、密钥或私有配置提交或装入通用包。

在独占的受限测试环境中，可用下列命令启动校验摘要后的 Qwen2.5 0.5B Instruct Q4_K_M。仅绑定回环，需匹配版本的 llama-server。共享机器还应使用独立的本地推理密钥文件、同一密钥的环境注入和配置中的 key_env。阻断模型进程外发并核对来源。该小模型供接入验证，回答质量需另评估。

```sh
python scripts/local_llm.py "$LLAMA_SERVER" "$MODEL_GGUF" --small --key-file "$MODEL_KEY_FILE"
```

下列初始化器只写入新目录，不运行模型或改变服务。两端分别在已安装目录执行，使用该端虚拟环境的 Python。将 `key_env = "BIAN_LOCAL_LLM_KEY"` 写入生成配置的 [llm] 节，按上述模型配置在受控进程中注入。单用户隔离回环未启用模型认证时可不设 key_env。Windows 个人模式应在独立进程内运行，始终使用当前用户私有 ACL 目录。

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

### 电脑上下线与以后接车

双端各自的 TOML 顶层配置。网关设 bridge=true，Hub 设 bridge_url 为专用 wss 端点并显式设 software_chat=true。两端单独注入相同 BIAN_LINK_TOKEN，确保该桥只连接本人的 Hub。只给匹配的受信代理另行启用 /bian/hub。旧 owner_chat、设备配对或拥有软件码均不自动授予此能力。在桌面设置暂停可跨重启保留，恢复仍需每题勾选。问候、时间等基础规则由网关直接答。网页普通问题默认用网关本地模型，明确选电脑时由其回环模型优先处理本题。连接变化时勾选清零，仅对新问题按新授权选择。超时和未知回执不补发、不自动换模型。电脑本机模式、网页软件会话、设备主人、任务审批及语音历史互不继承。

以后要接入已审核的设备网关时，在原软件服务完整备份和停写后使用同一 owner_origin 与最新 owner_database，在设备网关配置中保留 software_owner=true，移除 software_only，按 [设备权限](CLOUD.md) 另行核实注册和配对。不能同时运行两个活动实例。设备主人和软件主人是库中两条不同的记录，轮换一方不会移除另一方。新进程重新发会话证明，保留去重库，旧事件不重放。设备缺席、注册损坏或需回退时可继续独立软件配置，勿回灌旧数据库。此操作不在本次授权内。

## 空安装回归

在源码根目录使用测试环境 Python 3.12、Playwright、aiohttp、Chrome、Caddy、OpenSSL、.NET 8.0.428 和本机 CPU 推理包。G 和 H 为两个新安装的 host 目录，非介质。下列变量均为绝对路径。测试只在临时目录启动回环进程，无设备模拟。按顺序先测仅 PC，关掉 Hub，再测两种视口独立会话，然后加入软件桥，暂停恢复、断线和重启，最后撤权。授权与配对混用另由 test_bian_owner.py 以模拟车测试。

```sh
dotnet build tests/desktop_safety/Brake.csproj --artifacts-path "$OUT/native" --source "$FEED" -c Release
python -B tests/software_offline.py --gateway "$G" --hub "$H" --binary "$LLAMA_SERVER" \
  --model "$MODEL_GGUF" --native "$OUT/native/bin/Brake/release/Brake.dll" \
  --chromium "$CHROME" --caddy "$CADDY" --proxy "$G/runtime/ops/Caddyfile.software" --screens "$OUT/screens"
```
