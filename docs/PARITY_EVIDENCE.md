# 双端验收记录（截至 bc0a4d4）

后续可选自动切换、本机加密保存和新介质摘要见[最新验收](SESSION_EVIDENCE.md)。以下仅为首轮基线。

2026-12-23。PR 8 叠在 PR 7 的 a36bae1 上。软件代码到 4751e65，另含本次离线预检和断电模型。全部运行在隔离 macOS 环境，网关和 Windows Hub 作为两个独立服务，使用回环网络。未访问机器人，未改线上服务，未调用付费接口。操作入口见[首次启动与重跑命令](SOFTWARE.md)，权限和回执见[双端清单](PARITY.md)。

## 无设备冷启动

[实测输出](evidence/parity/software.txt)来自 [software_offline.py](../tests/software_offline.py)。分别离线安装 host 介质，清空继承配置，临时家目录中用初始化器新建数据库。两个角色分别用 llama-server 在 CPU 运行 Qwen2.5 0.5B Instruct Q4_K_M，模型 SHA-256 为 `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`。模型和运行时需单独准备。无真实或模拟设备、设备身份、注册库或车端令牌。网页通过隔离 Caddy HTTPS 代理访问。两轮提问均由模型回答，第二轮不再提供编号。

|阶段|验证与观察|
|---|---|
|仅电脑|未启动网关。使用 WPF 引用的实际 C# DesktopClient 与本机 Hub 连续问答，两次均为 8832。另用本地接口开启提醒、提出并取消任务、逐次确认饮品偏好并读回茶。随后终止 Hub。|
|仅网关|无 Hub 会话，未登录返回 401，软件身份请求制动返回 403，设备、OTA、桌面与旧站路由未挂载。一个软件码在两个浏览器上下文交错提问。桌面得到 3128、3128，手机得到 8760、8760，互不含另一组编号。|
|授权和接续|加入受信电脑桥。暂停时旧票据失效。恢复后逐次同意，电脑回答 1+1=2。关停 Hub，新问题由网关回答春天的花。重启后新旧票据不同，旧票和重复事件拒绝，新授权再次由电脑回答，撤权后拒绝登录。未知结果不重新派发。|
|后续配对|另用 [test_bian_owner.py](../tests/test_bian_owner.py) 模拟新接设备、配对与撤权。沿用原软件身份和数据库，旧事件重放被拒，软件码不能查询或操作设备。撤销设备主人码后仍能用软件码提问。已注册但离线另测问答和硬件请求不排队。|

模型验收检查答案包含本次随机编号，并排除另一个网页会话的编号。对话质量仍有限。[前次记录](evidence/parity/software-repeat.txt)中桌面首答将 1639 重复一次，追问得到正确的 1639。模型文字没有执行权。网页选电脑只传本题，私密记忆和审批保留在原端，电脑断开后不会将已提交或私人输入改送网关。

## 点击与图像

Chrome 桌面 1360×900 和触摸手机视口 390×844。下表均为实际渲染的 Web 截图。首行使用上述真实模型，其余行使用隔离的协议替身，便于复查连接、状态与回执。

|桌面 Web|手机 Web|
|---|---|
|[Q 版独立会话](evidence/parity/desktop.png)|[Q 版独立会话](evidence/parity/mobile.png)|
|[真人与设备状态](evidence/parity/desktop-portrait.png)|[真人与设备状态](evidence/parity/mobile-portrait.png)|
|[页内小窗](evidence/parity/desktop-float.png)|[模拟硬件回执](evidence/parity/mobile-receipt.png)|

[浏览器输出](evidence/parity/browser.txt)与 [点击脚本](../tests/companion_browser.py) 覆盖登录、形态、浏览器文档画中画和强制页内回退、便签、计时与待办、设置、模拟浏览器语音接口、硬件不可用、读数、停播和制动请求。另经 [companion_offline.py](../tests/companion_offline.py) 对照旧 Hub 5418371，验证旧授权不派发、两次恢复、过期和未知回执、拒绝 14 个重复事件及撤权。模拟的双轮零输出回执不证明实车静止。没有真人麦克风、实际听感或移动系统实测。

## 分端交付与回归

按 [分端运行手册](OPERATIONS.md) 用 Python 3.12、已锁定依赖、离线 NuGet 源和 .NET SDK 8.0.428 执行。两个目标介质各自 prepare 和 verify。再从 Windows 介质的独立副本运行 `python scripts/bian_build.py desktop --source nuget --output "$OUT"`。文件为 PE32+ GUI x86-64，逐字节检查两份角色资源各内嵌一次。下表列本次离线校验值，二进制、模型和私有配置均未提交。

|对象|SHA-256|
|---|---|
|Linux x86-64 gateway 介质 manifest.json，含语音依赖|`036bd21f49553c8a6a120eb72a6d101399e727a4a00d63a4b40b50c96119419e`|
|Windows x64 Hub 介质 manifest.json，含 NuGet 源|`4fb573e020e63634607ff157157a907dbaee4a64375afc1869e072b31a49b459`|
|Bian_Desktop_V4.exe|`2c5178358ea9cf7e70e62a6661b7425e40f09757f979421eef3d6d2fd4edf4df`|
|本机实际安装的 gateway 介质 manifest.json|`0dcedc9f71762396551f5818cc38cb68d8f39253bfd43db90b41e5904f365e5d`|
|本机实际安装的 Hub 介质 manifest.json|`298b0fef7f70a6976bcca07ce6f401d802df3c264f7d296af48b86e8674696b8`|

```sh
python -I -B tests/verify_delivery.py --wheels "$HOST_WHEELS" --feed "$FEED" \
  --opus "$LIBOPUS" --caddy "$CADDY" --targets "$TARGET_WHEELS" --speech-wheels "$SPEECH_WHEELS"
```

[回归摘要](evidence/parity/delivery.txt) 包括 27 个模块依赖闭包、426 项单元测试、C# 客户端和手控模拟、安装与缺依赖恢复、TLS/WSS、计量、离线语音和 77 个多解码场景。真人语音材料未提供。

**待验收** Windows 实机的 PowerShell 个人启动、托盘、WPF 布局、缩放与多屏 DPI、悬浮拖动置顶收起和焦点保持、Win+H 和本地朗读。此处只有跨平台 C# 客户端运行与 WPF 交叉构建记录。目标 Linux 与 Windows 介质尚未在目标系统部署。实车、发布渠道、旧连接兼容与回退均未获现场核验。

## 固件与旧站

[兼容清单及无损迁移](OTA_READINESS.md) 和 [离线预检输出](evidence/parity/ota-hold.json)。同一源码两次独立构建一致，签名仅供临时测试，篡改拒绝与双槽五阶段中断模型通过。新界面无需 OTA。候选 3.2.0 禁止行驶，无法保留现车手控，预检保持 HOLD。未改动 rover、固件或旧 /app/，未合并、发布、切流或刷写。
