# 新板点动与撤权

桌面 POST /api/v4/revoke 只有在收到明确、及时且一致的撤权回执时才返回 ok=true 与 revoked=true。未确认时两项均为 false，outcome=unknown。physical_stop_verified 始终为 false。详见[独立回环与本地诊断](CLOCKS.md)。

原版 [方向键](../bian-app/index.html) 由 mv() 向 /api/rover/move 发四向或刹车请求，旧代理再转到 /api/move。新板沿用四个方向名称，不继承网页的速度、持续时间、动作编排或通用代理。旧车保留原版手控台和原固件，WPF 仍通过 BIAN_ROVER_URL 独立发送 /api/move 刹车并读 /api/status。不要将新镜像用于现车。新板没有开放 HTTP 方向接口。默认 stop-v1 只接受急停，沿用四路关闭策略。远端回执只证明软件受理。失联或任何不确定状态请立即现场停机。

在无动力测试环境中，网关和 Hub 的 TOML 顶层均显式设 manual_sim=true，测试固件显式选 CONFIG_BIAN_SIM_MANUAL=y，或者运行 tests/test_bian_manual.py 的主机 C++ 替身。模拟器无物理输出接口。设备需先通过现有身份认证、建立音频 WS 并配对。在 WPF 设备页选择准备单次点动，三秒内选一个方向。无自动重复，每一步重新准备。语音、模型与原 permit 均不能启动。断桥时桌面直达仅适用于原车，新板依靠本地超时与独立现场停机。

1. 双端 hello 协商 sim-v1。已鉴权桌面 POST /api/v4/manual 发送 {"op":"prepare"}，由 Hub 反向桥转发。设备返回当前会话的序号和新代次，网关只向当前 Hub 返回一次性随机票据。桌面再发 {"op":"pulse","ticket":"本次票据","action":"forward"}。其余方向为 backward、turn_left、turn_right。服务端不接受速度、时长或原始电机参数。
2. 网关消费票据后发送 arm，再次检查桥、会话、时限和撤销状态，收到设备回执才发送同一方向 pulse。设备使用单调时钟，准备三秒，授权最多 300 ms，模拟输出最多 100 ms 后在下次 tick 清零。±1 只表示模拟方向。时间仅用于协议试验，没有推导物理安全阈值。两端需校时，过大偏差拒绝操作。
3. 按键、休眠、断开、撤权、故障和超时使旧授权失效。桌面 stop 与 Hub /api/v4/revoke 独立于模型请求。已送出的指令无法靠网络瞬间撤回。重连不重放。无新协议能力的板拒绝点动。跑 test_bian_board.py 的 1000 次失效重放及 test_bian_manual.py 的真实协议回环。

实物仍需独立使能、急停、看门狗、完整传感器与方向覆盖、驱动真值表、实际布线及制动距离。当前没有现场放行开关。不要把 RAM 输出、PWM 回读或软件应答当作静止证据。

## 回执过期与结果未知

0868fd9 起网关在状态机真正消费回执时再次检查单调时钟。单帧 250 ms、网关票据 2.8 秒、板端 300 ms arm 和最多 100 ms 模拟输出均未延长。Hub 在 800 ms 请求窗口外不接受成功，原 850 ms 外层等待仍作清理保护。有效期也核对墙钟和会话。准备或 arm 失败不得进入 pulse。新请求在撤权未完时保守拒绝。失败只允许停车和使票失效，无自动点动重发。

- HTTP 结果保留 ok。outcome 为 refused 表示本次点动未发出或模拟端明确拒绝。unknown 表示已经可能发出，必须按状态未知处理。桌面提示现场确认静止，不能假设未执行。桥断、旧票、许可过期、迟到、等不到回执、失效、格式不符分别记录原因。新的明确申请必须重新走 prepare。
- 网关内存仅保留最近 64 条帧证据，含操作、序号、阶段和耗时。孤立应答仅记序号及阶段。不保留会话、票据、身份、文本或音频。测试另记主循环 10 ms 定时器最大超调、操作序列、模拟器累计输出差值和并发工作量。主循环抖动不代表某一帧的实际延迟。
- 回归仍有强制正例和严格次数检查。急停后立即申请的竞争用例允许有可解释原因且零输出的安全拒绝。超时无回执不能当成功。另注入准备过期、回执已就绪但事件循环阻塞、桥回复逾期和板端执行后丢回执。已有断桥、重连、在途撤权和 1000 次 C++ 过期、故障及跨会话回放测试继续保留。

在隔离验收机执行下列命令。并发测试用文字急停作为确定的控制事件，另起真实 Vosk 子进程制造负载。真实音频停词到同一 C++ 执行器的路径由 [voice_dialogue.py](../tests/voice_dialogue.py) 单独验证。这里的 c++ 仅对测试翻译单元做语法检查，没有重建固件或打开串口。

```bash
# Python 3.12 隔离环境和编译器见 ACCEPTANCE，common 是 SPEECH_RECHECK 中的 Vosk 参数。
export BIAN_TEST_OPUS="$OPUS_LIBRARY"
python tests/manual_pressure.py --count 10 --workers 2 --stall arm
python tests/manual_pressure.py --count 10 --workers 2 --stall pulse
python tests/verify_delivery.py --wheels "$WHEELS" --feed "$FEED" --opus "$BIAN_TEST_OPUS" >"$LOGDIR/host.log" 2>&1 &
suite=$!
python tests/manual_pressure.py --count 80 --workers 8 --audio "${common[@]}" >"$LOGDIR/load.log" 2>&1
probe=$?
wait "$suite" && test "$probe" = 0
```

运行负载用例时不要与实机、其他工作区或用户服务共享环境。每轮只尝试一次有效票。为验证拒绝重放，测试还提交一次同票的无效请求，绝不在超时后自动重发有效动作。实测分母和差异见 [复核记录](RECHECK.md#急停后点动复核)。
