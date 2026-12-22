# 独立运行验收

最新[正式板上行与独立识别复核](UPLINK.md)将无上行和有音频漏判分开。已见 112 条漏停从 18/40 降至 10/40，新留出漏停 6/30、误停 0/54，称呼与状态仍不达标。实验默认关闭，实物禁动。前轮记录见[跨音色与双讲复核](ACOUSTIC.md)。

**判定**　主仓有自有网关、Windows Hub、WPF 和 ESP32-S3 正式板源码。仍须自备工具链、许可完备的模型与语音资产、Opus、证书和各端独立身份。两个主机可以分开，不要求同机部署。下载源码不等于已部署、已完成现场验收或已经接管原车。已有可操控行走的车继续保留原手控版本。新固件是独立台架候选版本，不能直接替换行走车。

| 范围 | 本仓交付和模拟证据 | 仍须验证或开发 |
|---|---|---|
| 急停 | 用真实无界面 DesktopClient、Hub 和网关复现旧授权问题。新路径拒绝所有自动运动，先走旧车直达刹车，区分无回应、软件反馈、PWM 关闭与物理静止 | 现场全过程时延、独立断电、制动距离。新板无旧 HTTP 控制台。[单步租约与手控](MANUAL.md)仅写模拟执行器。实物驱动未实现或放行 |
| 软件独立 | 运行模块检查、Python 离线安装、干净 NuGet 目录 WPF 交叉发布、进程间配对与解绑、缺依赖和重放负例 | 自有云 TLS、真实 Windows 登录与 UI、备份切回、真实旧车令牌和协议兼容 |
| 语音和成本 | 286 条合成文本寻址对照、真实 Opus 编解码、[70 条真实引擎合成回环及逐条报告](SPEECH_RECHECK.md)、用量归因与请求日限额 | 合成语音的称呼与急停存在漏识别。须在目标端测真实中文识别、打断、首音、每小时误唤醒、漏唤醒、有效任务费用。未做真实声学消回声、声纹认证或费用实测 |
| 固件 | IDF 6.1、指定板和分区、带哈希的组件，默认与模拟引脚编译。临时签名及损坏拒绝、NVS 生成、试启动策略模拟 | 新旧车分开验证，签署、离线灌装、证书、时间同步、屏幕与按键、功放、失联、实际切槽回滚与救援。未附唤醒模型、提示音及商业分发授权 |
| 任务 | [本机模型条件计划](LOCAL_TASKS.md)、桌面单次确认、应用只读重试、SQLite 更正删除、构建与本机定时提醒、可关闭的 Hindsight 对照 | 真实进程结果、各用户隔离、Hindsight 实例与删除回执、备份生命周期。无开放式规划、通用远控或任意脚本 |
| 保护 | 可选 VL53L0X API 适配、MPU-6050、常闭触点和 PCNT。主机注入失测和冲突，模拟互锁 | 安装姿态、机械参数、实际传感器型号与接线、实物闭环、测距驱动选择和安全放行。主动平衡不进固件 |

## 追加复核 · 2026-12-22

见[本轮实测与接续点](RECHECK.md)。同一配置的未签名重建已逐件核对。真实轻量语音链路能执行按键状态查询、打断和恢复，但严格语音质量门槛未通过。禁用实物运动，保留旧车手控和独立急停。下面 d3d3bcb 的旧记录仅作前后比较。

## 首轮记录 · 2026-12-22

基线 7253bb42，分支 codex/bian-guarded-followup，按 #1 → #2 → #3 → #4 → #5 → #6 评审。提交 ab6d7ae 接入手控，71c418e 接入条件规划，29d48df 增加测距和仿真，465350d 补备料和凭据，4cc4aa9 完善用户隔离和急停，d3d3bcb 补断桥在途回归。

- 从远端重新取得 d3d3bcb，macOS arm64 空缓存、Python 3.12 本地 11 个 wheels、系统 Opus、C++17、.NET 8.0.428 和本地 NuGet 源。17 个本仓入口模块检查通过，unittest discover 的 84 项均通过，比基线 64 项多 20 项。另跑两项无界面 .NET 回环，原车直达刹车和新板模拟点动撤权均通过。286 条合成寻址、1000 次故障重放和 13 组传感器及输出故障是用例内部样本，未重复计为测试项。
- 主机两份包分别验证、缺模块拒绝、恢复、离线安装和跨进程回环通过。Linux x86_64 网关及 win-x64 Hub 的目标依赖包分别 prepare、verify 通过，WPF 单文件交叉发布通过。Vosk 官方 wheel 和中文模型下载后核对摘要与归档结构，未加载。Qwen 仅核对固定版本上游摘要。TTS、可选推理及权重的缺件测试使用合成文件。未运行 Windows 图形界面、真实模型、Hindsight 或外部应用。
- 正式板代码树 1d1426ab43a6d0dc3c22d8e80b2eed77eadd1f48 在 4cc4aa9 和 d3d3bcb 完全相同。已在干净的 4cc4aa9 取得 28 个本地锁定组件并重建默认固件。另已交叉构建显式 RAM 仿真配置。应用均为 0x280000，单槽 0x3f0000。缺组件、内容漂移和恢复、临时签名、损坏拒绝、合成 NVS 与模拟试启动策略通过。构建保留上游私有 include 及弃用警告。相同固件源码的两次默认构建应用摘要不同，不保证逐字节复现，每次都要校验并独立审签。
- 本轮只验证备料后可从本地依赖重建。没有做物理断网、真实云与 Windows 联调、生产签署、切流、刷机、实体回退、驱动接线、制动距离或自平衡验收。外部权重、系统运行库、证书、身份及现场保护仍需独立准备。继续工作时先核对 PR 最新头，再按下方顺序重验，现场信息见文末。

## 按顺序重验

在不含邻接项目和开发配置的临时目录展开固定提交。先核验自己取得的依赖，清空 PYTHONPATH 和已有服务令牌，使用全新用户缓存和空 NuGet 目录。仅允许测试进程访问回环。Python 3.12、系统 Opus 1.x、本地 C++17 编译器、匹配 global.json 的 .NET SDK、平台 wheels 和本地 NuGet feed 是测试前置。不要在生产机器执行回归。

```sh
python3.12 -m venv .venv
.venv/bin/python -I -m pip install --no-index --no-cache-dir --require-hashes --find-links "$WHEELS" -r runtime/requirements.lock
export BIAN_TEST_OPUS="$OPUS_LIBRARY"
.venv/bin/python scripts/check_bian_runtime.py
.venv/bin/python -W error -m unittest discover -s tests -p 'test_bian*.py'
.venv/bin/python tests/test_bian_address.py
.venv/bin/python tests/desktop_stop.py
.venv/bin/python tests/desktop_manual.py
.venv/bin/python scripts/bian_build.py desktop --source "$FEED"
```

也可在准备好上述 venv 后用以下命令代替逐项回归。脚本使用临时 HOME、NuGet 缓存和空白安装目录，子进程不继承生产令牌。Python 与 .NET 只使用本地依赖。WPF 检查单文件 PE 输出。两次缺模块负例应在安装目录出现前失败，恢复原件后要能安装。固件另用独立 IDF 环境。要证明断 WAN 还需现场网络隔离。

```sh
.venv/bin/python tests/verify_delivery.py --wheels "$WHEELS" --feed "$FEED" --opus "$OPUS_LIBRARY"
# 换到已备料的 IDF 环境，分别使用不存在的输出目录
python tests/rover_stock.py "$BIAN_IDF_COMPONENTS"
python scripts/compare_rover.py --output dist/recheck
python tests/rover_release.py dist/recheck/one/images/bian.bin
python scripts/build_rover.py --simulation --output dist/rover-sim
```

若只复核安装，依 [分端安装](OPERATIONS.md) 分别 prepare、verify、install 到两个空目录。将 BIAN_TEST_GATEWAY_PACKAGE 和 BIAN_TEST_HUB_PACKAGE 指向**已安装的可信目录**，重跑 `test_bian_process.py` 的 unittest discover。测试从两份包各自的 Python 运行入口，工作目录为临时空目录，注入一次性身份，连接回环假车，核对发现、配对、语音文本提议、桌面确认、本机记忆、解绑和拒绝移动。用例结束终止全部子进程。该用例不验证真实语音质量。另按 [正式板离线构建](../rover/UPSTREAM.md) 在独立 SDK 环境运行 `scripts/build_rover.py` 及 `tests/rover_release.py`，严禁使用开发镜像切换实车。

## 现场交接清单

先按[脱敏预检](BENCH_GUARDS.md#脱敏预检)生成空白表，在现场只补缺失项。以下只列非敏感资料，凭据、生产地址和私人记录留在获准环境。

1. 原车和备用板各自的板号、固件标识、分区与恢复办法、驱动型号和输入真值表、硬断电或使能方式、线束与供电图。注明实测接线、复用冲突和左右方向。不要用旧图替代。
2. 测距、IMU、防坠与编码器具体型号、供电电平、总线隔离、位置和轴向、分辨率。另列轮径、轮距、传动比、质量与重心、制动距离和最坏采样时延。未知项不得默认填值。
3. 获准后先按 [无动力台架](BENCH_GUARDS.md) 分项核验，再单独评审驱动接入、独立失能保护与限速；不装到原车。云和 Windows 分别核验主备 TLS、时钟、身份撤销、配对、静默模式、断连、重启、旧版回退和登录用户隔离。单独跑 [签名与救援](../rover/UPSTREAM.md) 的错包、切槽中断、拒绝失效凭据，原车保留可用手控。
4. 在有权使用的目标机器载入 [中文资源](LOCAL_VOICE.md)，用合成音起步，获准后才采集真实噪声和唤醒统计。测设备端首音、打断、误唤醒、漏答、云账单、观察到的应用结果、长期稳定性和删除回执。任何未知结果单列。此次没有接触目标机器或第三方推理服务。

## 发布门槛与回退

1. 任一组件、哈希、权限或锁不匹配，停止并保留当前稳定版本。没有权重和平台运行时的最小包不标为完整交付。禁止夹带真实语音、生产配置、私钥和个人数据库。
2. 在获准的隔离环境实测自有云和另一台 Windows 主机，分别检查反代、证书、登录启动、预算重启、桥接重连和失败回退，避免两个服务争用端口。按 [本机任务](LOCAL_TASKS.md) 验证二次确认和数据删除，按 [台架门槛](BENCH_GUARDS.md) 验证独立停机。
3. 未获现场许可不切流、不升级。回退优先停机、停新服务、核对旧路由和配套数据库，保持旧自动运动禁用并重新授权。已吊销凭据不能因回滚复活。真实升级、机电验收与运行中的版本应另行留证。
