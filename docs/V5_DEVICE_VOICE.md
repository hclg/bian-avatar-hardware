# 彼岸 V5 设备语音和共用模型

2026-12-27 北京时间。实时版本、交接和回退记录见 [AI_SESSION_HANDOFF](../AI_SESSION_HANDOFF.md)。本页适用于已登记单机。

```text
ESP32-S3 本地唤醒 → 5.0.9 固定离线人声 → 授权的半双工 Opus
    → bian-device → Vosk → 寻址和本地命令
    → 登记语音的普通聊天 → /run/bian-models/chat.sock
    → bian-models → Web 同一份配置、凭据来源、两本限额账
    → 默认 Qwen 或明确说“深度思考”走 AG
    → bian-melo → 24 kHz PCM → Opus → 实机
```

网页自身授权仍由 bian-web-e102106 处理。Windows Hub 负责配对和本机能力，未自动合并 Windows、网页、机器人三方历史。模型提供方接收本轮识别文本及同提供方最近两轮内、120 秒以内的对话。不得上传录音或为模型开放设备指令。切换提供方不会自动转发另一家对话。模型输出只作答复。自然连续多轮、打断和网络抖动仍需独立验收。

## 云端复核

使用已授权系统账户执行 `ssh -o BatchMode=yes -o StrictHostKeyChecking=yes vultr-main`。只读取 systemd 服务状态、授权 /bian/uplink 和 /bian/uplink?last=1 中数字计数。不要打印环境、密钥、原始配置和私人日志。

- 设备单元 bian-device 使用 /etc/bian-device/gateway.toml，开启 device_models=true，保持 address=enforce、text_input=false、share_context=false、运动关闭。它本身不持有模型密钥。设备本地 cloud_calls_per_day=0 不代表共享适配器也为零。
- bian-models 使用 /opt/bian/models-20261227，基础运行依赖与 9f3c257 相同。启动入口 [bian_device_models.py](../server/bian_device_models.py)。[单元模板](../scripts/bian-models.service) 配合 /etc/systemd/system/bian-models.service.d/providers.conf。只从系统中 bian-web-e102106.service 复用 BIAN_QWEN_KEY 和 BIAN_AG_KEY 两条 LoadCredential 引用。不得将值写入文件或命令行。套接字校验内核报告的 bian-device UID。Web 主配置位于 /var/lib/bian-web-e102106/private/gateway.toml。改配置后适配器拒绝继续使用旧快照，重新核对目标和额度并同步重启。变更凭据引用时一同更新 drop-in。
- 日限按现有 SQLite 跨进程预扣，硅基 Qwen/Qwen3-8B 每天 200 次，ag1.hclogo.cn 的 gemini-4-hydrogen-low 每天 20 次。日限属于网页和设备合计，不保证免费，未核实账户价格。失败不自动换供应商。两次合成探针分别成功，不能据此认定上游别名对应的底层模型版本。
- [bian-melo](../scripts/bian-melo.service) 位于 /opt/bian/voice-melo-20261227，Python 3.12 venv，sherpa-onnx 和 sherpa-onnx-core 1.12.40，numpy 1.26.4。用 [MeloTTS 转换包](https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-melo-tts-zh_en.tar.bz2)，核对交接内 SHA256，保留包内 LICENSE。复制 scripts/melo.py 和 melo.sh 至该目录，脚本 LF，melo.sh 0755。在 [tts] 使用该目录下的 melo.sh 和 vits-melo-tts-zh_en/model.onnx，移除旧 engine 与 data。私有 socket /run/bian-melo/voice.sock。重启时先等 socket 就绪，冷启动约十秒。设备和软件密钥均不传给合成进程。
- 设备发布按 [OTA 手册](OTA_READINESS.md)。固件提示音在 rover/main/bian_ready.s16le。固定句“我在。”使用同一模型离线生成，转 24 kHz 单声道，裁静音并保留起止缓冲，峰值 14500。不能用唤醒音证明模型成功。
- Windows 按 global.json 锁定的 .NET SDK 8.0.428 发布 bian-app/native/Bian.csproj 到新 dist 子目录。先创建空的验收目录再传 --verify。核对运行中的 EXE 图标、桌面与本机两份彼岸 V5.lnk 的 IconLocation 以及 runtime/ops/windows.ps1 中的实际 EXE 路径。同一时间仅运行一套 Hub。

## 2026-12-27 听感与交互实验

主人已听到实机故事，仍反馈声音品质差、交互不自然。13:37 和 13:38 两次会话均有 qwen_reply=1、replies=1，板端输出 126、177 帧为累计值。会话结束见重连，需继续区分本地授权到期关闭与网络错误。未验证设备 AG 口令、长会话、弱网及喇叭实际音质。

所有试听文件仅用固定合成句“我在。今天想听个故事，还是想和我聊聊天？”，没有采集用户音频。电脑 %LOCALAPPDATA%/BianV5/voice-check-509 下 A.wav 在役模型原始 44.1k，A24.wav 为网关 24k，Opus.wav 为仓库 Codec 60ms 编解码并补偿 6.5ms 前瞻的模拟，Wake.wav 为 509 内嵌提示。A24、Opus 均 3.71 秒，峰值 15983、16863，均方根 -20.3、-20.5 dBFS，零满幅样点。该比较不含真实网络、ESP 解码和功放。B.wav 和 C.wav 为 [Kokoro v1.1 zh INT8](https://k2-fsa.github.io/sherpa/onnx/tts/pretrained_models/kokoro.html) 的 sid 3 和 22，24k。vultr-main 的 voice-melo-20261227 常驻目录下 audition 子目录仅供离线对比，无服务。模型包来自 k2-fsa/sherpa-onnx tts-models，SHA256 6ea79a9e7384721688b715d0fd4075a057559ca98e82b17760ead993918c777c。冷载 4.82 秒，单线程、CPUQuota=120%、MemoryMax=480M，生成 4.45 和 5.03 秒音频分别用 11.30 和 12.67 秒。一次样本，存在问号词元警告。保留现网，不将生成速度推及其他机器。

### 下一批建议与验收

1. 对照试听与用户自愿上传的喇叭录音。若仅外放破音，先查功放电源、声腔、I2S 缓冲、丢帧和播放增益。若原声不满意，先确定目标音色。可预生成常用短句，动态长句不得使用无法实时合成的串行路径。
2. 目前模型收齐并校验全文才合成整句。先保留完整回答安全校验，按中文标点分句、后台预合成下一句，同一回复只发一次播放起止。记录结束讲话、识别完成、首字、首包、板端开播和欠载计数。目标为短问首声中位数 1.5 秒内，首句之后不断音。无法达标时再评估具备合适推理资源的 [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) 或 [CosyVoice](https://github.com/FunAudioLLM/CosyVoice)，不能把模型宣传延迟当实机指标。
3. [Pipecat Smart Turn](https://github.com/pipecat-ai/smart-turn) 支持中文和 CPU 量化版。先在现有能量分段后旁路评估，比较犹豫停顿、半句话、背景声和完整问句，不能扩展授权或代替急停。只在独立语音窗口内允许跟问，区分结束会话与断网。
4. 真正打断参考 [Espressif ESP-SR AFE](https://docs.espressif.com/projects/esp-sr/en/latest/audio_front_end/README.html)。先做 24k 播放参考与 16k 麦克风时序对齐，再对比消回声前后自唤醒、漏唤醒和插话。未验收前保持半双工与禁动。分项开关回退到本文基线，任何新增外部服务另核费用。

## 13:48 分句与延迟调整（替代上一节第 2 项的整段合成）

在役 002e5ac 新增 voice_flow=true，只作用于已接受的设备语音对话。保留完整模型输出校验，按中文标点分句，避免单独播出几个字的引子。首段就绪后发送并预取一段，只有一次播放开始和结束。无合适标点时仍会一次性合成。发送由提前一帧调整到三帧，无法消除大于预留时长的抖动。常驻服务将 44.1k 音频经带限重采样输出 24k，语速倍率 1.02 调成 0.98，并限制增益。板内固定应答未变。

SSH 只核授权 /bian/uplink 和 ?last=1 中的 stages。asr_finish_ms 是分段完成后等待识别结束的耗时，不包括采集、切段和上行。model_ms 包括适配器往返和完整回答，first_pcm_ms 是首段合成与转换，end_to_packet_ms 从处理分段开始到第一次交付套接字。parts 为分句数，prefetch_wait_ms 为发完前段数据后等合成的总时间，可部分被已排队音频覆盖。send_late_ms 是连接内发送迟到的最大值，不代表板端实际断声。多个计数与最新一次时长可能来自不同轮次。无实机声学回采与缓冲欠载遥测，不要推断喇叭首声或声学间隔。

回退方式和隔离对照见 [项目交接](../AI_SESSION_HANDOFF.md)。单独停用分句时移除 voice_flow 配置键后按空闲切换流程重启。不要配置 false，当前校验只接受缺省或 true。
