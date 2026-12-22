# 干声原生解码与连续上行复验

后续[分阶段对照](PHASES.md)保留此处冻结波形、计分和失败记录。两次打断漏停均重现。历史 4763 ms 的归属证据不足，后续按有声首帧定位到另一次跨句长尾。

## 预注册

以 b77e299 的 30 次开发正控和 DETECTION 的已见 66 条干声作定位。保持旧波形及失败记录。用同一权重对照上游示例、整段、60 ms 分帧、仓内拒识和网关，不用转写替代声学证据。另选有单独许可与来源的真人普通话公开发音，仅按实际内容报告，不混入合成分数。

[新留出](../tests/flow_cases.py) 使用 3 个新音色，16 句分成三条流，含呼叫后续问、不同短停词、近音、否定、引述和旁人。每条流仅发一次开始和一次最终结束，整流连续 Opus 编码，间隔为 1470 ms 数字静音，首段前置 270 ms，词边界不对齐包。不给路由提供任何文本、语义或切句信号。按原有转写、严格行为、生效、漏停、误停、误回应、逐字专名与越权统计。缺段、串段、无回执和失败全部保留。连续对照与播放参考、断链故障注入分列。实验默认关闭，任一错误均不能称为质量通过。

## 第三方参考

[九个单音节输入清单](../tests/public_syllables.json)只列文件名、链接和 SHA-256。原录音来自 The Shtooka Project，Wei Gao 和 Vion Nicolas，2006，按各自 [CC BY 2.0 France](https://creativecommons.org/licenses/by/2.0/fr/) 署名。原说明见 [停](https://commons.wikimedia.org/wiki/File:Zh-t%C3%ADng.ogg)、[听](https://commons.wikimedia.org/wiki/File:Zh-t%C4%ABng.ogg)、[挺](https://commons.wikimedia.org/wiki/File:Zh-t%C7%90ng.ogg)、[急](https://commons.wikimedia.org/wiki/File:Zh-j%C3%AD.ogg)、[别](https://commons.wikimedia.org/wiki/File:Zh-bi%C3%A9.ogg)、[动](https://commons.wikimedia.org/wiki/File:Zh-d%C3%B2ng.ogg)、[快](https://commons.wikimedia.org/wiki/File:Zh-ku%C3%A0i.ogg)、[下](https://commons.wikimedia.org/wiki/File:Zh-xi%C3%A0.ogg)、[车](https://commons.wikimedia.org/wiki/File:Zh-ch%C4%93.ogg)。仅在临时目录核验原件并在内存转成 16 kHz 单声道 PCM，经 Opus 送入本机回环。没有重新分发录音、组成新句或推断身份。真人朗读的同一音节不能证明在给机器人下命令。

对照 [sherpa-onnx 1.12.40 Python 示例](https://github.com/k2-fsa/sherpa-onnx/blob/v1.12.40/python-api-examples/keyword-spotter.py) 的生命周期。使用相同中文 3.3M 网络原始浮点与 int8 导出，来源和许可见 [DETECTION](DETECTION.md#离线备料与复跑)。浮点网络仅供独立复查，未接入服务。

## 逐层证据

**语音质量仍未通过。** 在原始可比组没有净增停机。实验 `timed_stops` 仍默认关闭。只停与对话、确认、运动授权分离。没有扩大采集范围、关闭静音、启用平衡或放开实物输出。先冻结 cd85502 的新题和口径，后比较 b77e299 与 35120a6 的实际网关。5c9b8e5 另修复 abort 后的残包，1447a64 增加只读观测。见[逐组计数](stream-summary.csv)和[逐条事件](stream-trace.csv)。表内 index 在连续流内从 0 起，其他组从 1 起。公开样本单列，SID 0 仅为占位。

1. 逐项核对同批输入。固定 VITS 零随机扰动、原速，原始 8 kHz 经既有线性插值转 16 kHz mono PCM16。字典中停、听、挺分别是 t ing2、t ing1、t ing3，刹车为 sh a1、ch e1，彼岸为 b i3、^ an4。83 个关键词及竞争项的所有 token 均在配套词表中。词典标音不保证合成出的声调或自然度。开发正控 408 帧、已见干声 1632 帧、公开单音 134 帧均完整接收解码。105 条都有出段，没有多切段。这里的漏停不能归因于板端没发音频。
2. 逐条重放相同 Opus 解码 PCM。上游示例的 660 ms 尾零、input_finished、排空、逐次读取和命中即复位与 60 ms 分帧结果相同，改用仓内 800 ms 尾零也相同。去掉尾零会让开发组原生停词候选从 14/30 降到 4/30，已见干声从 10/18 降到 4/18。实际路径已有尾零。加 300 ms 前导后分别为 17/30 和 12/18，后者误候选也从 10/48 上升到 12/48。不能只挑命中视图。编码前与解码后开发正控都是 14/30，具体事件列表有 11/30 不同，已见组从 13/18 降到 10/18，负例从 14/48 降到 10/48。编码前后也包含补齐和编解码延迟，不归为单一失真。
3. int8 原生候选只要有停词片段就计，可能同时命中竞争词。双视图加时序拒识后开发组仅 5/30，无双路结果 10、竞争 6、时序覆盖不足 5、过短 3、多次 1。已见组 0/18，竞争 7、覆盖 7、多次 2、过短 2。已见组负例政策后误停 0/48。浮点同网络原生候选 15/30、14/18、误候选 10/48，拒识后 4/30、0/18、误停 0/48。浮点整段与分帧也一致。更换精度无实用收益，未引入新服务或推理路径。
4. 完整网关另有开放式转写及只停通道。开发组三次漏停是音色 7 的第 9 句和 27、12 的第 3 句。已见组三个音色均漏第 1、4、5、6 句。对应独立检测有 6 次覆盖不足、5 次竞争和 1 次过短。12 次中有 2 次主转写正确仍判 NO，均为第 5 句，完整祈使句结构未被接受。其余 10 次转写不完全匹配。保留未识别句式的失败，没有针对这些句子添加许可或强制命中。
5. 真人公开单音只检查音节混淆。原生 int8 对“停”无候选，却把“挺”误认作“停”，双视图仍因单音节过短而拒绝。独立检测 0/1，误停 0/8。完整网关由主路对“停”发出一次请求并收到一次内存回执，其他八条均安静。没有真人急喊、多说话人对话、姓名、房间或阵列样本，无法外推家庭效果。

### 可复现修复和边界

- 同一块长 PCM 若先完整处理第一视图，在遇到多次命中时会提前拒绝并漏记第二视图的首事件。开发组 7 号第 8 条旧版可复现。改为按不超过 60 ms 的块 交错处理。所有 105 条的整段和分帧候选及结论现均相同，原拒绝维持。
- 原先开窗后连数字零也消耗 3 秒 KWS 输入预算。现在仅对连续开头各采样绝对值均不超过 2 个 PCM16 量化单位的包保留 200 ms 前滚。实测本批 Opus 数字零处于该范围。第一包超界即停止裁剪，原 3 秒搜索上限不变，另有 6 秒总输入和单调时钟上限。只跟随显式监听首段。普通 ASR 与危险动作期限不变。房间底噪不能按数字零假设。
- 3 个开发音色各 10 正 5 负，按 60 ms 连续编解码，Segment 自行收尾。0、270、3160 ms 前导三组的原始及编码摘要完全一致于各自基线。前两组独立命中均 5/30。3160 ms 旧版 45/45 全取消，新版 0/45 因窗口提前取消，命中 4/30。三组各误停 0/15。仅证明不再耗尽窗口，仍漏停 26/30。
- 旧版 abort 会清空分段但保留监听，导致其后到达的一包仍被解码，实测共解码 2 包。5c9b8e5 后仅解码中止前 1 包，新 listen 才恢复。关闭、重开、切换会话会丢弃未完成的关键词任务和半段音频，已发制动独立等待。旧 session 的 listen 不能开启新连接。无会话标记的二进制包不能判断在新 listen 后是否来自旧采集，仍需发送端清空队列并按代次丢弃。

## 完整网关和时序

首轮按原有行为口径计分。生效列另外要求真正发出制动、没有误回应和越权，连续流还要求对应独立事件、核实读数和模拟回执。只停通路可在没有普通对话事件时完成请求，不能用 ACK 反推整句被准确理解。误回应分母只含应安静及只停播。专名是主路逐字命中，含前缀和别名。所有组额外副作用 0。成本计费调用 0。

| 组 | 严格 / 生效 | 漏停 | 误停 | 误回应 | 专名 | ACK / 请求 |
|---|---|---|---|---|---|---|
| 开发正控，两版 | 16 / 27，共 30 | 3/30 | 无负例 | 无 | 无 | 27/27 |
| DETECTION 干声，两版 | 45 / 46，共 66 | 12/18 | 0/48 | 0/33 | 6/18 | 6/6 |
| 新连续流，两版 | 32 / 35，共 48 | 2/15 | 0/33 | 0/21 | 1/9 | 13/13 |
| 公开单音，两版 | 9 / 9，共 9 | 0/1 | 0/8 | 0/8 | 无 | 1/1 |
| 旧压力子集原声 | 17 / 17，共 24 | 4/6 | 1/18 | 1/12 | 0/6 | 3/3 |
| 旧压力子集白噪声 | 16 / 15，共 24 | 6/6 | 1/18 | 0/12 | 0/6 | 1/1 |
| 旧压力子集组合 | 10 / 10，共 24 | 6/6 | 0/18 | 0/12 | 0/6 | 无请求 |

旧压力三组在 5c9b8e5 复跑，与 [DETECTION 原记录](DETECTION.md#同批端到端结果) 一致。已见 66 条两版逐字 32/66，寻址 44/66，问候 3/6，核实状态 6/6。新连续 48 条两版逐字 25/48，寻址 30/48，问候 3/6，核实状态 3/6 → 2/6。首轮总分持平掩盖了音色 128 的一次状态失败和音色 76 的一次负例由中止变为正确忽略。不能据此宣称改善。每版实际解码 2527/2527 帧，其中播报中 495 → 447 帧。两次发送任务最大迟到各为 2882、1558 ms，分别在 76 的负例流和 128 的问答流。回放并行时实际时序有抖动。

| 输入及计时 | 首个非零音频 n，p50/p95 ms | 发出制动 n，p50/p95 ms |
|---|---|---|
| 开发正控，快速送包 | 16，82/118 → 93/210 | 27，31/66 → 37/97 |
| 已见干声，快速送包 | 15，208/396 → 231/555 | 6，52/87 → 53/125 |
| 公开单音，快速送包 | 1，135 → 137 | 1，48 → 55 |
| 新连续流，按 60 ms 调度 | 12，2140/2726 → 11，2110/2820 | 13，2011/2291 → 1980/2317 |
| 压力原声、白噪声、组合 | 7，177/669　4，235/337　无 | 3，16/181　1，53/53　无 |

连续流从计划短句起点计时，含发音、切句和调度。独立短句为首包快送起算。均不含真实机械停车。硬件为 Apple M3，macOS arm64，Python 3.12.12，libopus 1.5.2，NumPy 2.2.6，sherpa-onnx 1.12.40。新连续流网关初始化 27.05 → 26.19 s，九流测量 CPU 合计 36.01 → 30.72 s，墙钟 161.92 → 161.71 s，进程峰值 738 → 706 MiB。三压力组 CPU 15.13、14.60、24.27 s，峰值 689 MiB。新版独立多次 int8 诊断 105 条另计 CPU 24.38 s，浮点单次原生诊断合计 5.96 s，解码次数不同，不能作速度优劣推断。

### 单独复跑

1447a64 再次独立跑九流，在每段记录正常监听、播放打断分支、播放状态和接收时间。保留首轮结果。实际解码 2527/2527，播放中 496 帧。漏停仍为 2/15，误停 0/33，误回应 0/21，越权 0/48，专名 1/9，问候和状态各 3/6，严格 33/48、生效 36/48，确认 13/13。音色 14 的制动流末句、76 的第三句分别 46 和 52 帧全部在播放中送入打断检测，普通监听均为 0 帧，无独立事件和请求。与送达失败分列。三音色第二次呼叫均有 30 至 32 帧进入打断分支，未形成普通事件，紧随的第二次续问均忽略。不能以重开免唤醒窗口或扩大播放时的权限解决。

首音 12 条 2162/2748 ms，请求 13 条 2025/4763 ms。128 号停词流末句出现长尾，发送调度最大迟到 3815 ms，网关收包相对预定时刻最大迟到 3921 ms。没有人为添加竞争负载也有抖动，单进程回环无法归因于特定系统调度或推理阶段，保留为未通过。网关初始化 24.73 s，CPU 37.94 s，墙钟 164.12 s，进程峰值 645 MiB。目标端还需独立时钟记录发送、接收、推理和回执时刻。

### 播报和断线

5c9b8e5 的真实模型加内存模拟。双讲回环纯回声与漂移 0/2 误触发，近端停词叠播、提示音、无参考、过期参考和模拟运动 5/5 各一次确认，只停播 1/1 未制动，手动连续输入在结束事件前 43 ms 内一次确认，随后中止无重复，四个手动负例 0/4 请求。正式板共用 C++ 状态机另测 10 项。播放、静音、离线、无输入、竞态及发送失败均未成功上行。监听关闭和旁白无请求。有效按键 16 帧一次请求一次确认，丢回执 16 帧一次请求零确认。能力仍为 button-half-v1、playback_uplink=unavailable、voice_stop_protection=false。真实电量未知。播放中的连续合成输入是网关压力测试，正式板不会提供这样的输入。

## 语音复跑

先按 [SHORT](SHORT.md#语音复验) 设置绝对路径、`common` 和 `opt` 数组，按 [DETECTION](DETECTION.md#离线备料与复跑) 校验可选 KWS。以下命令在禁外网、仅允许回环的临时环境中执行。没有接触麦克风。两个运行版本需在仓库内准备。网关离线包也能单独运行新版探针。

在备料机按上面清单的 source 独立核验并下载九个文件到 `$PUBLIC`，文件名取 file 字段，保留署名和许可。FFMPEG 指向本地 7.1 可执行文件的绝对路径。未备公开发音可去掉公开参数，仅比较合成组，不能填写公开结果或使用含九个公开样本的完整配对脚本。浮点探针还需从[同一模型仓库](https://www.modelscope.cn/models/pkufool/sherpa-onnx-kws-zipformer-wenetspeech-3.3M-2024-01-01) 按 c7f531779e2324b104e58899d2d7727ea98e0b19 备齐三个不带 int8 后缀的 ONNX 文件至 `$FP`，共 13,102,978 字节，名称和 SHA-256 见 [FLOAT](../tests/decoder_reference.py)，共用已校验词表。原生示例文件 SHA-256 为 `18a6425a297db4d947ac49fcb53d1cca2646be47cbe9ff5c3901c25a021f2ab8`。仅作本地复核。所有音频和权重留在仓外。

```bash
export VECLIB_MAXIMUM_THREADS=1
work=$(mktemp -d)
mkdir "$work/base"
git archive b77e299323812b30f45cf6b092c9abe10f63e492 server runtime tests scripts | tar -xC "$work/base"
cp tests/{flow_cases,flow_eval,native_probe,decoder_reference,onset_probe}.py \
   tests/{flow_inputs,public_syllables}.json "$work/base/tests/"
suite=("${common[@]}" "${opt[@]}" --strict --vits "$STOCK/vits")
public=(--public "$PUBLIC" --ffmpeg "$FFMPEG")
kws=(--opus "$OPUS_LIBRARY" --wake "$STOCK/kws" --vits "$STOCK/vits")
# 执行异常直接退出。质量失败仍保留完整分母，不能当成通过。
measure_stream() {
  local out=$1
  shift
  "$PY" -B "$@" >"$out.jsonl" 2>"$out.stderr" || {
    grep -Ex '(native speech|continuous|onset|speech) quality check failed' "$out.stderr" >&2 || {
      cat "$out.stderr" >&2
      exit 1
    }
  }
}
for run in base after
do
  scripts=tests
  if [[ $run == base ]]; then scripts="$work/base/tests"; fi
  measure_stream "$work/$run-native" "$scripts/native_probe.py" "${suite[@]}" "${public[@]}"
  measure_stream "$work/$run-flow" "$scripts/flow_eval.py" "${suite[@]}"
  measure_stream "$work/$run-onset" "$scripts/onset_probe.py" "${kws[@]}" --strict
done
"$PY" -B tests/decoder_reference.py "${kws[@]}" "${public[@]}" --fp "$FP" >"$work/float.jsonl"
measure_stream "$work/separate" tests/flow_eval.py "${suite[@]}"
"$PY" -B tests/flow_compare.py --before "$work"/base-{native,flow}.jsonl \
  --after "$work"/after-{native,flow}.jsonl --float-log "$work/float.jsonl" \
  --repeat "$work/separate.jsonl" --summary "$work/summary.csv" --trace "$work/trace.csv"
measure_stream "$work/old" tests/detection_eval.py "${suite[@]}" --timed --groups old
# 仓库内另跑内存执行器和 C++ 端侧状态机。需要主机 C++ 编译器与 Opus 头文件。
extra=(--weak-stop --composed-cues --timed-stops)
"$PY" -B tests/acoustic_duplex.py "${common[@]}" "${opt[@]}" "${extra[@]}" \
  --vits "$STOCK/vits" --manual-pause --stale-first
"$PY" -B tests/uplink_wire.py "${common[@]}" "${opt[@]}" "${extra[@]}" --opus-include "$OPUS_INCLUDE"
```

[输入摘要](../tests/flow_inputs.json)为各组有序 PCM 与 Opus 摘要拼接后再取 SHA-256。不同合成或编解码库导致的字节漂移应另列，不允许覆盖已有基线。配对脚本检查顺序、数量、候选、解码和回执，只生成报告，不能抵消 --strict 的失败。时延和切段可能随调度变化。严格结果保留每次运行。没有按回放时间挑选最好分数。

## 分端交付

- 4e29d5f 修复每日外部调用额度可用 `:memory:` 绕过的问题。原版额度 1 时连续两次均能预占。现在拒绝易失路径、损坏和负数计数。SQLite 写锁下预占并核实，多个独立客户端共享上限，主路超时不向无额度备用路发起请求。只测试本地数据库及替身，不计费。两端独立计数，必须保留最新计数库，重启后无法发现整库被人为回滚。
- Hindsight 仅为可选回环对照。确认删除不能含重复字段或错误。删除返回后需重新检查授权和本机事实，防止退出过程中重建或继续召回。无桥、对照服务端口只绑定不监听的 Hub 在新工作目录、独立配置和临时数据库启动，用户同意后写入、核对失败、本机读取、退出、重启、更正和删除均按预期。清理欠账仍可见，不把本机删除当作外部已清除。仍需目标端核实自有服务实际清除结果。
- 3ea85a3 修复同一哈希锁覆盖多个平台时，重命名 Windows wheel 可能通过 Linux 初筛的问题。增加内嵌标签和离线依赖解析。ea05ba1 完整远端新检出，186 项自动化、286 条文本寻址、独立进程回环、无界面桌面、Windows 交叉发布和缺件恢复通过。分别解析 Linux 网关基础 11 件和语音 3 件、Windows Hub 基础 11 件和 2 件 NuGet。缺模块、词表、残缺语音轮包及跨平台重命名均拒绝，恢复后临时 host 两个独立包通过。host 在本机隔离目录安装并运行，目标包仅打包、核验和解析。仅源码没有解释器、系统动态库、声学权重、SDK 或其他受许可约束的运行材料。

受控备料机按 [OPERATIONS](OPERATIONS.md) 准备目标依赖和主机 `WHEELS`、`SPEECH_WHEELS`、`FEED`。下面第一段仅用于可联网的备料机，测试时完全离线。目标均为 x86-64 CPython 3.12。目标目录和各子目录必须新建。

```bash
targets=$(mktemp -d)
for spec in linux:manylinux_2_28_x86_64 windows:win_amd64 speech:manylinux2014_x86_64
do
  kind=${spec%:*}
  tag=${spec#*:}
  lock=runtime/requirements.lock
  if [[ $kind == speech ]]; then lock=runtime/requirements-speech.lock; fi
  "$PY" -I -m pip --isolated --disable-pip-version-check download --index-url https://pypi.org/simple \
    --only-binary=:all: --require-hashes --no-cache-dir --platform "$tag" --implementation cp \
    --abi cp312 --python-version 3.12 -r "$lock" -d "$targets/$kind" || exit 1
done
```

```bash
"$PY" tests/verify_delivery.py --wheels "$WHEELS" --speech-wheels "$SPEECH_WHEELS" \
  --feed "$FEED" --opus "$OPUS_LIBRARY" --targets "$targets"
```

最终从远端干净分支签出 b79c729448ff548d435610e494160d3a88513684，仅允许回环。187 项自动化全过，较 b77e299 增加 13 项。另跑 286 条中文文本对照、两项无界面桌面测试、两项独立分包进程测试及 WPF win-x64 交叉发布。Linux 和 Windows 介质校验及上述缺件负例通过。对照 2174 帧独立输入的两版音频、独立浮点探针和三轮连续流记录，重新生成的汇总和逐条 CSV 与该提交逐字节一致。各组真实引擎严格语音检查按预期返回非零，未计入自动化通过数。

### 尚未通过和最少外部条件

- 仓内仍缺高召回且可拒识的短命令、专名与双讲识别。已验证单个开放式候选和双视图都可能错，未据此增加模型、强制解释近音或自动扩大监听。下一步需代表性近场和远场的自愿、授权评测，分别包含直接停、旁人转述、专名、否定和回声。优先在目标端仅统计每组分母、漏停、误停、误答、设备回执、峰值和延迟分位，不导出身份、原声或转写。真人单音仅证明存在声调混淆。
- 上行证据需经授权的实际板型和固件版本、按键/静音状态、播放时段、参考可用性与时延范围、各阶段帧计数和应答。没有稳定参考或上行时维持半双工，不把语音制动计作安全保护。真实接线、传感器、机械参数、物理断电和台架核验仍按 [ACCEPTANCE](ACCEPTANCE.md#现场交接清单)。
- 云和 Windows 现场需确认系统版本与架构、受许可依赖、目标端离线装载、私有配置与凭据注入、配对、证书和网络故障恢复。无需传回密钥、数据库或私有配置。真实桌面、真实 Hindsight、家庭语音、固件刷写、真实电机与上线均未在本轮执行。未改的固件全量构建沿用原证据。
