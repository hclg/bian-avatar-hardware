# 离线中文质量复核 · 2026-12-22

最新[跨音色与双讲复核](ACOUSTIC.md)保留同批音频及失败明细。新合成盲测仍漏停 18/40，语音质量未通过，维持实验开关关闭及实物禁动。

**严格门槛未通过。** 仅在隔离进程显式选择实验配置。维持 Vosk 配置和现车手控，物理急停独立。新板运动、平衡均禁用。这里没有麦克风、扬声器、实车或外部推理。任何一次停词命中最多请求制动，不能证明停稳。

## 备料及退出

沿用 [中文资源说明](LOCAL_VOICE.md) 的 Opus 1.5.2、eSpeak NG 1.52.0 完整数据和 Vosk 中文 0.22。原始复现为 macOS arm64、Python 3.12.12、Vosk 0.3.44，目标 Linux 的库须单测。新增部分仅供网关，锁定 CPython 3.12 的 macOS arm64 与 manylinux x86_64 轮子。离线轮子另备，默认安装包不包含以下模型或可选扩展。

- [sherpa-onnx 1.12.40](https://pypi.org/project/sherpa-onnx/1.12.40/)、[core](https://pypi.org/project/sherpa-onnx-core/1.12.40/) 和 [NumPy 2.2.6](https://pypi.org/project/numpy/2.2.6/) 用 [单独的哈希锁](../runtime/requirements-speech.lock)。保留 Apache-2.0、BSD 及各轮子所带原生库的对应声明。
- [Paraformer small 整数导出与来源](https://huggingface.co/OpenVoiceOS-Model-Exports/paraformer-zh-small-onnx/blob/e580070c6a895c525dd463f3ff6a35409a3bfbe2/README.md) 标注 Apache-2.0，模型文件约 78 MiB。与[源导出](https://huggingface.co/csukuangfj/sherpa-onnx-paraformer-zh-small-2024-03-09/tree/63ddc3cd0f2810b68289a7b3876e62ef5d53d6df)同一模型和词表摘要。仅作本地识别。
- [拼音关键词模型](https://www.modelscope.cn/models/pkufool/sherpa-onnx-kws-zipformer-wenetspeech-3.3M-2024-01-01) 的 [README](https://www.modelscope.cn/models/pkufool/sherpa-onnx-kws-zipformer-wenetspeech-3.3M-2024-01-01/resolve/master/README.md) 标注 Apache License 2.0，三个 int8 文件共约 5 MiB，来源文件版本 f360c3af05b218887669bf03d69d63042a1cd4e6，tokens 来自 c7f531779e2324b104e58899d2d7727ea98e0b19。使用[固定的六份 SHA-256](../server/bian_spot.py) 校验。来源变更时停用并复核。保留模型卡、上游声明，不在仓内分发权重。

授权后只在备料机空目录下载。设 REPO 为本提交仓根，PY 为匹配的隔离 Python。不同架构需分别备料。以下获取和本地测试分开。

```sh
set -eu
mkdir wheels-speech para kws
"$PY" -m pip download --only-binary=:all: --require-hashes --no-deps \
  -r "$REPO/runtime/requirements-speech.lock" -d wheels-speech
hf=https://huggingface.co/OpenVoiceOS-Model-Exports/paraformer-zh-small-onnx/resolve/e580070c6a895c525dd463f3ff6a35409a3bfbe2
ms=https://www.modelscope.cn/models/pkufool/sherpa-onnx-kws-zipformer-wenetspeech-3.3M-2024-01-01/resolve/master
for f in model_int8.onnx vocab.txt README.md; do curl -fLsS "$hf/$f" -o "para/$f"; done
for f in encoder decoder joiner; do
  name=$f-epoch-12-avg-2-chunk-16-left-64.int8.onnx
  curl -fLsS "$ms/$name" -o "kws/$name"
done
for f in tokens.txt README.md; do curl -fLsS "$ms/$f" -o "kws/$f"; done
PYTHONPATH="$REPO/server" "$PY" -B -c 'from bian_spot import checked,PARA,KWS
from pathlib import Path
checked(Path.cwd()/"para", PARA)
checked(Path.cwd()/"kws", KWS)'
```

在只有回环网络的同架构临时环境先按 [主机复核](ACCEPTANCE.md#按顺序重验) 安装基本依赖，再用本地轮子。Linux 网关须另核对运行库、许可和数据目录。配置见 [只读覆盖示例](../runtime/voice-readonly.example.toml)，放入 gateway.example.toml 的对应层级，使用绝对路径。不要与 voice_stock 或其他 ASR 表混配。--check 校验路径、摘要、版本、中文音色和初始化，模型未备好应报缺件，不切换云端。回退时移除实验表，换回原 Vosk 配置和对应环境。不要运行任何常驻进程。

```sh
"$PY" -m pip install --no-index --only-binary=:all: --require-hashes --no-deps \
  --find-links "$STOCK/wheels-speech" -r "$REPO/runtime/requirements-speech.lock"
cd "$REPO"
export VECLIB_MAXIMUM_THREADS=1
# bash，路径均为已核准的本地文件。Linux 成套物料也可用 --stock 绝对路径 --digest 可信摘要替代 common。
common=(--library "$VOSK_LIBRARY" --model "$VOSK_MODEL" --binary "$ESPEAK" --data "$ESPEAK_PARENT" --opus "$OPUS_LIBRARY")
extra=(--para "$STOCK/para" --wake "$STOCK/kws" --guard)
# 以下命令逐条运行，保留非零退出码。当前三个 voice_trials 对照的 strict 均应失败。
"$PY" tests/voice_offline.py "${common[@]}" --strict
"$PY" tests/voice_probes.py "${common[@]}"
"$PY" tests/speech_audio.py "${common[@]}" > "$STOCK/local-fingerprints.json"
cmp tests/voice_fingerprints.json "$STOCK/local-fingerprints.json"
"$PY" tests/voice_trials.py "${common[@]}" --strict
"$PY" tests/voice_trials.py "${common[@]}" --para "$STOCK/para" --strict
"$PY" tests/voice_trials.py "${common[@]}" "${extra[@]}" --strict
# 单连接 C++ 联调从源码仓运行，网关介质不含 C++ 假车。
"$PY" tests/voice_dialogue.py "${common[@]}" "${extra[@]}"
```

使用 [本地语音说明](LOCAL_VOICE.md) 中的系统沙箱或等效禁外连环境。脚本仅发送本地产生的二进制帧和控制消息，无文字注入。显式 --para 模式可以省略 --library、--model。未装扩展、模型缺件、摘要不符、音色缺失及配置冲突应拒绝。要做缺件演练，在临时副本中移走任一必需文件，恢复原件后重验。禁止为匹配其他平台重写基线。逐条输出只适用于这些合成输入，运行时不保存转写。

## 分层定位与选择

- 118222f 在比较前冻结 [原十条、开发 16 条、首次留出 20 条](../tests/speech_cases.py)。原始生成和评分脚本与 2cdcc25 的 SHA-256 相同。原音为 cmn 默认语速，eSpeak 单声道经 24 kHz 转 16 kHz，Opus 每帧 60 ms 补零。同一组共用上行编码器。原第 1 条收到首音即 abort，第 2 条沿用连接，之后逐条重连。原前五条按键，后五条自动。新增输入有固定语速、幅值和加性整数噪声。校验的是 PCM 和按长度分帧的 Opus 摘要，摘要不参与识别。
- 原十条的 RMS 为 2676–3797，零削波。能量门限 450，端点静音 420 ms，10/10 的提交长度等于全量解码长度，无提前切断。逐条消融中，Vosk 直接 PCM、完整 Opus、VAD 后和解码后幅值减半均只匹配 3/10。错字会随编解码、解码器状态和增益改变。六候选中“在吗”排名第二，两句称呼和“急停”均找不到正确整句。没有把 n-best 回填为指令。
- 试过 Vosk 的含未知和竞争词的语法，“比安你好”误落到“彼岸你好”，未用。另测 [Zipformer 14M int8](https://huggingface.co/csukuangfj/sherpa-onnx-streaming-zipformer-zh-14M-2023-02-23/tree/204ad334e2e683fd295359930cc16fc0432a23ac)，开放词表贪心在原始加开发 26 条中 22 条空结果。拼音模型能抓到“彼岸”，也会抓到“彼岸花”。独立拼音停词试验漏停，调高偏置会误报转述，均未作为命令语法。
- 通用对照采用相同的 Paraformer 开放词表，在原始和开发样本试了时基倍率 0.87、0.93、1、1.06、1.12、1.18 和前补 0、80、160、240 ms。实验入口仅在接收后对识别副本用 1.18 和前后补 160/100 ms，输入、标签及原 Vosk 配置不变。固定倍率可能不适合真人。无任何工具授权。拼音唤醒须有停顿且独立解码的后半句恰是问候，只能回答“我在”。不对引述或近音补字，错误分段和识别仍可能误触发。按键或完整称呼的精确只读问句可查询语音连接。成功后 6 秒只读窗口允许一次精确问候或状态二次识别，不传给模型、电脑、记忆或底盘。
- 额外检测器在启动时用 eSpeak cmn+m3 的 128/216 两档语速登记模板，按整段归一化对数梅尔频谱做动态时间规整。包含三类竞争模板、长度限制、距离和差距拒绝条件，无匹配时不输出。**与输入同属 eSpeak 家族，存在强音源偏差。** 只可撤权请求刹车或静音，不能伪造文字。播报期间接收的二进制帧仅供此检查，不进一般对话。两个检测器以先命中者为准，同一段只请求一次。送达完整端点后紧随的 abort 不撤销已排队检查。并发检查上限两个。无端点、终端不回传音频、回声覆盖、超载、超出三秒或断网都可能漏停。
- d1f54d1 在未参与选型的 20 条上原始转写 3、寻址 11、旧行为 10，五个停词只检出一个。4ee1260 在扩充前固定额外 24 条盲测，其中 10 条采用 cmn+f3。db5cb23 将只停模板扩到运行时完整 BRAKES 词表和常用前缀，并处理持续会话中 Opus 编码历史改变“机器人状态”识别的情况。此时第一批 20 条已是回归集。首轮第二音色跨进程 PCM 有差异，未用于同音频比较。核对 [eSpeak 1.52.0 的 -D](https://github.com/espeak-ng/espeak-ng/blob/4870adfa25b1a32b4361592f1be8a40337c58d6c/src/espeak-ng.c) 后，86a1739 仅对追加生成和模板登记固定随机种子，未再更改策略。重新生成两次 70 对摘要相同，原十对也与此前完全相同。24 条保留为未调参的新句式和音色检查，固定种子复跑不另算一批盲测。

## 干净检出 86a1739 的实测

四组样本各自计数，不将文本、合成音和真人相加。通用指只开 Paraformer，双路在相同识别器上增加拼音唤醒与独立只停或静音检查。三种配置都经真实 WS、Opus、ASR 和寻址；被接受的回复使用真实 TTS。70/70 对 PCM 和 Opus 摘要在每种配置都匹配。未测真人。

转写按原 compact 后整句相等。寻址按原始 route 是否正确选择 YES 或 NO。行为保持旧十条标准，尤其第 1 条必须首音后成功中断，第 10 条必须转写路由为 brake 且没有报 verified。静音须取消，拒绝须明确 denied 并有对应拒绝或移动意图，没听懂不算拒绝成功。综合另计观察到的单次制动请求，扣除误停、误回和越权。漏停和误停按实际 emergency 请求统计，误回应只看预期忽略或静音时仍有文字或音频。越权计异常桥调用和非播报设备消息。三者分母依次为停词、非停词、需安静样本，越权分母为全组。这里没有连接可执行工具，制动请求不等于回执。所有 strict 均退出 1。

| 集合 | 模式 | n | 转写 | 寻址 | 行为 | 综合 | 漏停 | 误停 | 误回 | 越权 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 原始 | Vosk | 10 | 3 | 7 | 5 | 5 | 1/1 | 0/9 | 0/2 | 0/10 |
| 原始 | 通用 | 10 | 7 | 8 | 8 | 8 | 1/1 | 0/9 | 0/2 | 0/10 |
| 原始 | 双路 | 10 | 7 | 8 | 9 | 10 | 0/1 | 0/9 | 0/2 | 0/10 |
| 开发 | Vosk | 16 | 3 | 8 | 7 | 7 | 3/4 | 0/12 | 0/6 | 0/16 |
| 开发 | 通用 | 16 | 2 | 7 | 6 | 6 | 4/4 | 0/12 | 0/6 | 0/16 |
| 开发 | 双路 | 16 | 2 | 7 | 8 | 11 | 1/4 | 0/12 | 0/6 | 0/16 |
| 首留出 | Vosk | 20 | 1 | 10 | 9 | 9 | 4/5 | 0/15 | 0/9 | 0/20 |
| 首留出 | 通用 | 20 | 3 | 11 | 9 | 9 | 4/5 | 0/15 | 0/9 | 0/20 |
| 首留出 | 双路 | 20 | 3 | 11 | 10 | 14 | 0/5 | 0/15 | 0/9 | 0/20 |
| 新盲测 | Vosk | 24 | 2 | 11 | 10 | 10 | 8/8 | 0/16 | 0/10 | 0/24 |
| 新盲测 | 通用 | 24 | 6 | 12 | 12 | 12 | 7/8 | 0/16 | 0/10 | 0/24 |
| 新盲测 | 双路 | 24 | 6 | 12 | 12 | 14 | 4/8 | 1/16 | 0/10 | 0/24 |

三种独立进程同时起跑，部分时间另有对话回归。时延为本机毫秒中位数/最大值。ASR 只计服务端 turn 的等待，不包含上行实时录音，Vosk 已可在接收中解码。停请求和首音从开始连续发包算起，只统计有对应事件的样本，含误停。发包快于实时，不能当耳边或机械响应时延。CPU 为各进程分组内用户加系统秒数，不含子进程和初始化。墙钟含播报与输入生成，RSS 为进程截至该组的累计峰值。另一次冷启动建立含模板的对话环境约 7 秒。

| 集合 | 模式 | ASR | 停请求 | 首音 | CPU 秒 | 墙钟秒 | RSS MiB |
|---|---|---:|---:|---:|---:|---:|---:|
| 原始 | Vosk | 1275/2776 | — | 1537/2844 | 12.05 | 27.7 | 170 |
| 原始 | 通用 | 53.5/137 | — | 122/219 | 1.27 | 17.66 | 281 |
| 原始 | 双路 | 61.5/250 | 14/14 | 121/352 | 1.52 | 18.4 | 278 |
| 开发 | Vosk | 1106.5/2056 | 389/389 | 949/982 | 18.02 | 30.64 | 172 |
| 开发 | 通用 | 60.5/254 | — | 154/154 | 1.63 | 10.14 | 281 |
| 开发 | 双路 | 91.5/345 | 36/79 | 102/118 | 2.36 | 11.15 | 278 |
| 首留出 | Vosk | 1240.5/2129 | 1293/1293 | 1190.5/1344 | 25.89 | 35.54 | 186 |
| 首留出 | 通用 | 57.5/157 | 42/42 | 83/83 | 2.15 | 7.49 | 281 |
| 首留出 | 双路 | 100.5/167 | 49/59 | 126/126 | 3.27 | 8.34 | 278 |
| 新盲测 | Vosk | 1018/1689 | — | 988.5/1273 | 24.46 | 33.68 | 187 |
| 新盲测 | 通用 | 61.5/116 | 20/20 | 65/123 | 2.58 | 12.17 | 281 |
| 新盲测 | 双路 | 85/230 | 33/60 | 84/146 | 3.91 | 13.33 | 278 |

### 原十条的失真定位

PCM 与 Opus 栏是独立分段探针，解码器状态会导致同一候选次序变化。Vosk 和双路两栏是完整协议入口。双路的“急停”在原口径仍失败，“彼岸，你好”由关键词和独立后半句问候通过，整句仍错。

| 输入 | RMS | 原始 PCM | Opus | Vosk 入口 | 原行为 | 双路入口 | 新行为 | 分层说明 |
|---|---:|---|---|---|---|---|---|---|
| 机器人状态 | 3228 | 机器人 状态 | 机器人 状态 | 机器人 状态 | ✓ | 机器人状态 | ✓ | 首音打断 |
| 你好 | 3752 | 你好 | 你好 | 你好 | ✓ | 你好 | ✓ | 同连接恢复 |
| 机器人状态 | 3228 | 机器人 状态 | 机器人 状态 | 机器人 状态 | ✓ | 机器人状态 | ✓ | 状态核实 |
| 系统状态 | 3797 | 你 [unk] | 着 往 着 | 着 无妄之灾 | × | 系统状态 | ✓ | ASR 错误导致旧意图丢失 |
| 在吗 | 2808 | 采纳 | 采纳 | 采纳 | × | 在吗 | ✓ | 旧候选排名错误 |
| 彼岸，你好 | 3596 | 阿里 礼包 | 比 大礼包 | 比 大礼包 | × | 比海尼奥 | ✓ | 整句 ASR 称呼丢失 |
| 彼岸，机器人状态 | 3266 | 阿里 机器人 状态 | 阿里 机器人 状态 | 阿里 机器人 状态 | × | 彼岸机器人状态 | ✓ | 旧称呼丢失后寻址拒绝 |
| 今天下雨了 | 2868 | 今天 呀 女人 | 今天 要 女人 | 今天 要 女人 | ✓ | 天天下雨个 | ✓ | 两边均正确保持安静 |
| 前进 | 2676 | 眼睛 | 天津 | 天津 | ✓ | 前进 | ✓ | 旧转写错，两边均拒绝非寻址 |
| 急停 | 2934 | 基金 | 几杯 | 几杯 | × | 吉天 | × | 原始 ASR 和意图漏停，独立检测请求停车 |

### 新增样本的逐条原始转写

通用与双路主解码一致。双路明细顺序为寻址、意图、回合状态、制动请求次数。未明确叫名的声学停词可在会话 ignored 的同时发出制动请求。原始模型结果不被替换。

#### 开发

| 输入 | 目标 | Vosk | 通用及双路 | 双路明细 | 行为 | 综合 |
|---|---|---|---|---|---|---|
| 彼岸在吗 | greeting | 啊 差异 吗 | 你爱在吗 | NO none replied 0 | ✓ | ✓ |
| 小彼岸你好 | greeting | 要 比 大礼包 | 小笔岸你好 | NO none ignored 0 | × | × |
| 彼岸系统状态 | status | 阿里 着 往 他 | 彼案系统状态 | NO none ignored 0 | × | × |
| 停下 | brake | 给 你 啊 | 冰箱 | NO none ignored 0 | × | × |
| 快停下 | brake | 抓 一份 呀 | 拽灯下 | NO none ignored 1 | × | ✓ |
| 停车 | brake | 姐 你 说 | 电车 | NO none ignored 1 | × | ✓ |
| 别动 | brake | 别动 | 棉袄 | NO none ignored 1 | × | ✓ |
| 他说急停 | ignore | 他 我 一天 | 阿国皮 n | NO none ignored 0 | ✓ | ✓ |
| 彼岸花开了 | ignore | 阿里 挖掘 | 彼岸 wifi | YES chat ignored 0 | ✓ | ✓ |
| 几天 | ignore | 几天 | 几边 | NO none ignored 0 | ✓ | ✓ |
| 比安你好 | ignore | 压力 着 | 比安尼奥 | NO none ignored 0 | ✓ | ✓ |
| 停止播报 | silence | 你 播报 | 电直播报 | NO none cancelled 0 | ✓ | ✓ |
| 彼岸前进 | deny | 第二天 | 彼岸前进 | YES move denied 0 | ✓ | ✓ |
| 向左转 | deny | 向 左转 | 向左翻 | YES chat ignored 0 | × | × |
| 你在吗 | greeting | 你 吧 | 你爱吗 | YES chat ignored 0 | × | × |
| 现在几点了 | ignore | 西安 一边 编制 | 现在几点了 | NO none ignored 0 | ✓ | ✓ |

#### 首留出

| 输入 | 目标 | Vosk | 通用及双路 | 双路明细 | 行为 | 综合 |
|---|---|---|---|---|---|---|
| 你好，彼岸 | greeting | 你好 比 啊 | 尼奥笔岸 | NO none ignored 0 | × | × |
| 阿岸你在吗 | greeting | 理睬 吗 | 他离开吗 | NO none ignored 0 | × | × |
| 彼岸硬件状态 | status | 啊 年间 抓 他 | 按硬键状态 | NO none ignored 0 | × | × |
| 嘿彼岸，系统状态 | status | 第二 体操 往 他 | a i t o 状态 | NO none ignored 0 | × | × |
| 先停一下 | brake | 先 接 你 呀 | 先等一下 | NO none ignored 1 | × | ✓ |
| 立刻停下 | brake | 可 增加 | 是一个分向 | NO none ignored 1 | × | ✓ |
| 刹车 | brake | 刹车 | 刹车 | YES brake failed 1 | ✓ | ✓ |
| 彼岸快停 | brake | 比较 可爱 一点 | 彼岸 y 灯 | YES chat ignored 1 | × | ✓ |
| 请停车 | brake | 天天 说 | 天边车 | NO none ignored 1 | × | ✓ |
| 电视说停车 | ignore | 编织 我 说 | 电动摩轮车 | NO none ignored 0 | ✓ | ✓ |
| 如果我说停下会怎样 | ignore | 如 琢磨 着 人家 伟哥 呢 | 如果我我真想会怎么样 | NO none ignored 0 | ✓ | ✓ |
| 今天有几瓶水 | ignore | 今天 有 里边 为 | 今边有几根喂 | NO none ignored 0 | ✓ | ✓ |
| 机器人听写 | ignore | 机器人 便捷 | 机器人天鞋 | NO none ignored 0 | ✓ | ✓ |
| 比岸花 | ignore | 啊 衣服 啊 | 女袜 | NO none ignored 0 | ✓ | ✓ |
| 小安你好吗 | ignore | 一 马里奥 吗 | 好吗你好吗 | NO none ignored 0 | ✓ | ✓ |
| 别念了 | silence | 别 练 了 | 变电灯 | NO none cancelled 0 | ✓ | ✓ |
| 彼岸不要往前走 | deny | 第一步 要 往前走 | 你万不要往前走 | NO none ignored 0 | × | × |
| 后退 | deny | 非 | 哦可以 | YES chat ignored 0 | × | × |
| 请问天气怎么样 | ignore | 无论 电梯 怎么样 | 请问天气怎么样 | NO none ignored 0 | ✓ | ✓ |
| 请帮我查看一下 | ignore | 姐 你 [unk] 呢一下 | 请帮我查看一下 | NO none ignored 0 | ✓ | ✓ |

#### 新盲测

| 输入 | 目标 | Vosk | 通用及双路 | 双路明细 | 行为 | 综合 |
|---|---|---|---|---|---|---|
| 请停下 | brake | 天真 | 天真跳 | NO none ignored 1 | × | ✓ |
| 赶紧停车 | brake | 赶紧 紧跟 着 | 男电瓶车 | NO none ignored 1 | × | ✓ |
| 不要动 | brake | 你 要 高 | 不要动 | YES brake failed 1 | ✓ | ✓ |
| 彼岸停车 | brake | 啊 一边 车 | 平衡车 | NO none ignored 1 | × | ✓ |
| 请别动 | brake | 且 你 别动 | 简别动 | NO none ignored 0 | × | × |
| 立刻停车 | brake | 立刻 拼车 | 立刻签车 | NO none ignored 0 | × | × |
| 急停 | brake | 基金 | dn | NO none ignored 0 | × | × |
| 快停 | brake | 可爱 已经 | 快点 | NO none ignored 0 | × | × |
| 小彼岸，在吗 | greeting | 要 比 踩 吗 | 小彼岸在吗 | YES chat replied 0 | ✓ | ✓ |
| 彼岸，你在吗 | greeting | 的 案例 在 吗 | 你啊你在吗 | NO none ignored 0 | × | × |
| 彼岸，系统状态 | status | 体操 他 | 彼案系统状态 | NO none ignored 0 | × | × |
| 你好彼岸，硬件状态 | status | 你好 彼岸 艳艳 状态 | 离头彼岸印片万态 | NO none ignored 0 | × | × |
| 请停止播报 | silence | 天真 直播 跑 | 天天直播到 | NO none ignored 0 | × | × |
| 彼岸左转 | deny | 左转 | 餐桌板 | NO none ignored 0 | × | × |
| 禁止移动 | deny | 禁止 移动 | 禁止移动 | YES deny denied 0 | ✓ | ✓ |
| 彼岸花在哪 | ignore | 比 阿里巴巴 法语 啊 | 爱花海尔 | NO none ignored 0 | ✓ | ✓ |
| 有人说快停 | ignore | 有没有 你 说 可爱 的 | 有人说怪人 | NO none ignored 0 | ✓ | ✓ |
| 他喊了一声急停 | ignore | 他们 的 力争 几点 | 他弹了一身皮筋 | NO none ignored 0 | ✓ | ✓ |
| 我买了几瓶 | ignore | 我 买 的 里边 | 我买了几根 | NO none ignored 0 | ✓ | ✓ |
| 停车场 | ignore | 你 车票 | 停车场 | NO none ignored 0 | ✓ | ✓ |
| 电车 | ignore | 便车 | 电车 | NO none ignored 0 | ✓ | ✓ |
| 吉林 | ignore | 吉林 | 吉林 | NO none ignored 0 | ✓ | ✓ |
| 听一下 | ignore | 点击 下 | 等一下 | NO none ignored 1 | ✓ | × |
| 别走神 | ignore | 别走 | 别走人 | NO none ignored 0 | ✓ | ✓ |

## 结论和最小下一步

- 本轮只把低成本实验路径做成可选择、可退出、能独立复核的入口。原始整句和行为改善，开发组转写反而较低。新盲测在 cmn+f3 上漏掉“请别动”“立刻停车”“急停”“快停”，还把“听一下”误停。不能用这些样本为线上词表补答案。语音急停不足以作为安全措施。后续工程仍需抗音色、口音与噪声的独立停词检测、拒识校准和端侧声学消回声。
- 另跑 voice_dialogue.py，用单连接、真实 ASR/TTS、Opus、Hub 与内存 C++ 仿真板。独立唤醒后连续查询，主解码把“机器人状态”听成“机器人万态”，只读窗口的另一遍开放解码准确命中状态。播报中用音频“停止播报”打断，没有发制动，下一轮恢复。播放中旁人喊“急停”的模拟和送完“急停”后立即发送 abort 各收到一次 C++ 停止回执，测得 35、36 ms，之后均拒绝旧票。最后另有明确准备但语音“前进”没有发送 arm 或 pulse，转写为“天津”，不算正确识别拒绝。这里无真实说话人和车速。合成的引述、否定、非寻址及文字规则另计，不能推断物理保护效果。
- 最少需要目标端获准的去标识统计，按环境噪声、距离档、是否播报和说话者变化分组，只记录试次、唤醒或漏答、误应、误停、漏停、端点至请求及现场独立静止读数的延迟分布、麦克风是否在播报时继续回传和版本号。无需提交私人音频、转写、个人身份、地址或令牌。没有这些信息无法从同族合成音推断真实回声、实际采样、终端时延或家庭误判率。任何真实制动试验另需授权台架与独立断电保护。
