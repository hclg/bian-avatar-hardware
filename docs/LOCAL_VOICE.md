# 本地中文链路

[多解码器恢复与本机备料](MULTI.md)仅用于网关的可选只读实验。两个开关均默认关闭。为缩短启动和重启时间，可在获准的离线环境用随包工具生成并核验本机合成模板特征。不得写入真人录音或身份信息。

[分进程复核](CLOCKS.md)含云端和 Windows 端独立离线自检。两端临时安装包均可执行 `python -I tests/clock_selftest.py`。新增本地只停独立推理会话 isolated_stop 与 Hub 时间统计 hub_timing 均默认关闭。

[连续打断诊断和回退](PHASES.md)默认关闭。网关 TOML 顶层 `voice_timing = true` 可开启内存阶段计数，授权读取的快照由 `python -I server/bian_phase.py` 从标准输入离线汇总。独立实验 `[asr]` 下的 `barge_primary = true` 仅适用于本地 `acoustic_v2`，仅可提出只停请求。正式板播报期间无上行，不能依赖语音制动。

[原生解码复验](STREAM.md)含可选原生解码对照和连续流、播放、断线、前置静音与缺件恢复。网关探针只读取合成或清单锁定的公开单音，严格语音未通过。

新增[可选开放词汇识别与真实小模型自检](SHORT.md#断网复核与退回)。独立 inference 介质可用 --small 明确选择 0.5B 版本，默认 1.5B 与合并语音包规格保持不变。真实条件规划和严格语音仍未通过。

[中文独立关键词实验和离线导入](DETECTION.md#离线备料与复跑)用同一批已核验的可选模型另建流式只停支路。未改善漏停，保持关闭。没有可靠上行时不得依赖语音停止。

此前[跨音色与双讲复核](ACOUSTIC.md)保留同批音频及失败明细。新合成盲测仍漏停 18/40，语音质量未通过，维持实验开关关闭及实物禁动。

可选只读 Paraformer、独立声学停词及 70 条语音对照见[本轮复核](SPEECH_RECHECK.md)。仍有漏停和误停，默认不开启。

## 固定的 Linux x86_64 导入路径

按 [分端交付](OPERATIONS.md) 的清单格式准备以下材料。仅限已取得授权的自有环境，第三方二进制、权重、私有许可证、配置和密钥均不入 Git。官方条款及各包附带声明优先，依赖、字典、数据和再分发需单独核准。SHA-256 标识字节，不能证明来源或授权。

| 清单名和版本 | 来源、许可与输入布局 |
|---|---|
| asr 0.3.45 | [Vosk API](https://github.com/alphacep/vosk-api) 为 Apache-2.0，使用 [PyPI Linux x86_64 wheel](https://pypi.org/project/vosk/0.3.45/#files)，直接使用原 wheel，摘要 25e025093c4399d7278f543568ed8cc5460ac3a4bf48c23673ace1e25d26619f |
| voice 0.22 | [官方表](https://alphacephei.com/vosk/models) 标记 Apache-2.0 的 [中文小模型](https://alphacephei.com/vosk/models/vosk-model-small-cn-0.22.zip)，原 ZIP，下载样本摘要 3af8b0e7e0f835ae9d414ce5df580237a3cfb08d586c9fbbb0f7ff29ad5b14ba |
| tts 1.52.0 | [eSpeak NG](https://github.com/espeak-ng/espeak-ng/tree/4870adfa25b1a32b4361592f1be8a40337c58d6c) 程序 GPL-3.0-or-later，核对 [cmn](https://github.com/espeak-ng/espeak-ng/blob/1.52.0/docs/languages.md)。用核准的目标发行版或按该提交文档构建，准备 ZIP，仅含 bin/espeak-ng、share/espeak-ng-data/ 完整数据和 licenses/。保留匹配源码及许可，核对第三方数据例外。动态库需在目标机另备并经审查，不能只拷一个程序。 |
| opus | 与目标系统匹配的 libopus.so 实体文件，保留[许可](https://opus-codec.org/license/)和发行版依赖。 |
| llm 与 inference 可选 | [Qwen2.5 1.5B Instruct GGUF](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) 标注 Apache-2.0，固定下文 revision 的 Q4_K_M，官方 LFS 摘要 6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e。配合下文固定提交的 [llama.cpp](https://github.com/ggml-org/llama.cpp) MIT，分别提供原 GGUF 和 llama-server ELF。自编译产物及 Opus、TTS 没有通用摘要，按目标环境独立核验、记录批准版本和哈希。 |

```sh
python scripts/bian_kit.py prepare "$OUT" --role gateway --target linux --assets "$LIST" --wheels "$LINUX_WHEELS"
python scripts/bian_kit.py verify "$OUT" --digest "$MANIFEST_SHA"
python scripts/bian_kit.py voice "$OUT" "$NEW_STOCK" --digest "$MANIFEST_SHA"
```

需要可选推理时在最后一行加 --inference。使用未安装的已核验介质。导入只处理文件，不执行导入物。把输出的 voice_digest 独立保管。网关 TOML 顶层设 voice_stock 为新目录绝对路径和 voice_digest 为可信摘要，移除手写 asr、tts、libopus 和 fallback。离线模式不要配置云服务。启动与 --check 均重新校验完整树、架构、执行权限、发音数据、模型及库，之后才加载 Vosk 与 Opus。推理程序可先执行 `python scripts/local_llm.py "$NEW_STOCK/bin/llama-server" "$NEW_STOCK/model.gguf" --check --voice-digest "$VOICE_DIGEST"`。在获准的目标环境另验本机动态依赖、字典和合成 WAV，上述标准 Vosk 包的 --check 不合成语音，不向外部服务推理。顶层可选 stock_process_isolation = true。手配识别器可选 [asr] 下的 process_isolation = true。[受管进程](RECOVERY.md)在 --check 时实际加载再退出，另配 Paraformer 的 stop_guard 会调用本机合成器建模板。任一缺件、变更或错误架构应拒绝启动，从受信任介质导入另一新目录，核对摘要后再切换。保留原目录可回退。测试使用合成 ELF 头及 ZIP，不代表目标平台运行或权重效果。

## 既有手工配置与兼容路径

目标为 Linux x86_64 自有主机和 CPU 推理，安装前核验架构、授权、来源及摘要。下面是接口组合，不是已验证的硬件性能。禁止将真实语音或密钥打入交付包。

1. 备料机可从 [Vosk 0.3.45](https://github.com/alphacep/vosk-api/blob/cf2560c9f8a49d3d366b433fdabd78c518231bec/src/vosk_api.h) 对应的可信 Linux wheel 取 libvosk.so 及其依赖。另从[官方中文模型表](https://alphacephei.com/vosk/models) 获取 vosk-model-small-cn-0.22，按许可保留声明。离线导入后目录应含 am/final.mdl 等完整文件。启动预检实际装载库和模型。网关按 16 kHz 单声道帧送入独立识别器，只有终稿进入意图判定。
2. 准备 [eSpeak NG 1.52.0](https://github.com/espeak-ng/espeak-ng/tree/4870adfa25b1a32b4361592f1be8a40337c58d6c) 及匹配的 cmn 数据目录。通过本地命令行合成每句 WAV，再封装 Opus。按实际软件包许可处理程序、依赖和语音数据，不附带音色。现场测试 `espeak-ng --voices=cmn`。
3. 自行取得 [llama.cpp](https://github.com/ggml-org/llama.cpp/tree/7c28a74e0783f4bb74a246fb9f19bf212139e365) 的 llama-server 和[固定版本中文模型](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/blob/91cad51170dc346986eccefdc2dd33a9da36ead9/qwen2.5-1.5b-instruct-q4_k_m.gguf)，核对模型卡和许可。在本地执行 `python scripts/local_llm.py /绝对路径/llama-server /绝对路径/模型.gguf --check` 校验文件，去掉 --check 才会启动本地推理。可用同接口服务替代。
4. 按 [分端交付](OPERATIONS.md) 导入经确认的归档，核准机器上各程序和数据路径后，将 [语音示例](../runtime/voice-local.example.toml) 的顶层配置放在网关首个表之前，ASR、TTS、LLM 各表替换同名表。无共享上下文的流式语音按句播报。已共享的会话在保存前校验 epoch，完整回复后再播放。语音活动与能量分段不提供声学回声消除、声纹验证或远场保证。模型推理失败时保留规则与状态，合成失败退到屏显。ASR 不可用时没有语音急停。
5. 云提供方除显式 HTTPS 配置外还要指定顶层 `cloud_calls_per_day` 和可写 `budget_database`。默认额度零。按 UTC 日和数据库合计，每个云端请求及失败、备用重试均先占一次， SQLite 不可用时拒绝云请求。本地不计入。请求上限不能直接保证金额，用 `bian_meter.py` 分端核对真实账单。首音只记录首次发包，不能作为耳边听感时延。

## 实际离线语音验收

在获准的隔离测试机预先核准引擎与数据后，用网关包的 Python 3.12 执行下列命令。只使用脚本内固定的十次合成输入，禁用对话模型、外部桥、文本注入和外设。通过 status_peer 在回环内配对内存 Hub，模拟设备仅提供只读状态工具，核实查询发生且回复与合成读数一致。Python 网络审计只允许回环，另用系统隔离限制原生程序。测试通过真实 WS 发送 16 kHz 单声道 Opus 帧，读取网关 24 kHz Opus，验证打断后同一连接的新一轮、状态查询和背景拒答。脚本只打印合成样本的终稿、寻址和耗时。按键模式提供明确发话信号，自动模式不提供称呼提示。发包无实时节流，roundtrip_ms 从发送输入到收到首个非静音包，first_ms 从网关提交分段到首次发包，均不含现场拾音和扬声器。

```sh
.venv/bin/python tests/voice_offline.py --stock "$NEW_STOCK" --digest "$VOICE_DIGEST"
# 另跑质量门槛，任一转写或任务目标不符都应非零退出
.venv/bin/python tests/voice_offline.py --stock "$NEW_STOCK" --digest "$VOICE_DIGEST" --strict
```

默认只要求关键链路通过。须同时报告 exact 与 goals 的分母，检查急停、称呼漏识别，任一误识别都不能据此放行运动。脚本不接车，即使正确识别急停也不应返回实车制动成功。缺件时先检查 --stock 目录和可信摘要，尤其不要丢失中文模型自带的空 ivector/online_cmvn.conf。手写 TTS 配置的 data 必须显式指向 espeak-ng-data 的上级目录。Hub 不接受 ASR/TTS 配置。

### macOS arm64 隔离复核

[PyPI Vosk 0.3.44](https://pypi.org/project/vosk/0.3.44/#files) 提供 macOS universal2，使用该版本仅做本地接口验证，Linux 包继续锁定 0.3.45。先在独立目录从官方来源取得上表中的中文 ZIP、该 wheel 和 eSpeak NG 源码，核对来源、许可、下列摘要及固定提交。构建使用 CMake 4.0.3、Ninja 1.11.1 和 AppleClang，CMake 会获取 [Sonic 固定依赖](https://github.com/waywardgeek/sonic/tree/fbf75c3d6d846bad3bb3d456cbc5d07d9fd8c104)，保留对应源码与声明。无需安装服务。下例在备料目录运行，所有变量用绝对路径。

```sh
set -eu
echo '029d0b3d6a5cff874c575b8a5814a4cccfb37608cff52e846c02a8c67a882801  vosk.whl' | shasum -a 256 -c -
echo '3af8b0e7e0f835ae9d414ce5df580237a3cfb08d586c9fbbb0f7ff29ad5b14ba  cn.zip' | shasum -a 256 -c -
unzip vosk.whl 'vosk/libvosk.dyld'
unzip cn.zip
git clone --depth 1 --branch 1.52.0 https://github.com/espeak-ng/espeak-ng.git espeak
test "$(git -C espeak rev-parse HEAD)" = 4870adfa25b1a32b4361592f1be8a40337c58d6c
cmake -S espeak -B speech -G Ninja -DCMAKE_POLICY_VERSION_MINIMUM=3.5 -DBUILD_SHARED_LIBS=OFF \
  -DUSE_MBROLA=OFF -DUSE_LIBPCAUDIO=OFF -DUSE_LIBSONIC=OFF -DUSE_SPEECHPLAYER=OFF \
  -DUSE_ASYNC=OFF -DBUILD_TESTING=OFF -DESPEAK_BUILD_MANPAGES=OFF
cmake --build speech -j 5
VECLIB_MAXIMUM_THREADS=1 sandbox-exec -p '(version 1)(allow default)(deny network-outbound)(allow network-outbound (remote ip "localhost:*"))' \
  "$PYTHON" "$REPO/tests/voice_offline.py" --library "$PWD/vosk/libvosk.dyld" \
  --model "$PWD/vosk-model-small-cn-0.22" --binary "$PWD/speech/src/espeak-ng" \
  --data "$PWD/speech" --opus "$OPUS_LIBRARY"
```

显式路径模式只用于独立核验过的本机材料，不替代 Linux 介质摘要和平台校验。没有系统级回环隔离时，先在受控测试网络建立相同边界。

### Debian 13 amd64 归档复核

在隔离备料目录可用 [Debian 13 的 espeak-ng](https://packages.debian.org/trixie/amd64/espeak-ng/download)、[数据包](https://packages.debian.org/trixie/amd64/espeak-ng-data/download) 和 [libespeak-ng1](https://packages.debian.org/trixie/amd64/libespeak-ng1/download) 的 1.52.0+dfsg-5 版本，配合 [libopus0](https://packages.debian.org/trixie/libopus0) 1.5.2-2。核对发行版签名清单及每个 deb 的 SHA-256，按包内 copyright 核对 GPL 和个别文件例外并保留源码和声明。以下操作只拆包，不安装。示例假设目录内仅有下列四个已核准的 deb，使用独立空目录。版本变化须重新审核。

```sh
set -eu
printf '%s\n' \
'b64da7b5e21b3540a5cfe5a2fd5c650f6f366ffccb9b810eb337ea4677435d31  espeak-ng_1.52.0+dfsg-5_amd64.deb' \
'7c239b30e419897313b5b8c98123cf3ec871cfedbf43bbb956b985a492e37f19  espeak-ng-data_1.52.0+dfsg-5_amd64.deb' \
'845886095f5be3ba7680c8e15de068f76d67600275cbd7b6f6c7d00e53c05b34  libespeak-ng1_1.52.0+dfsg-5_amd64.deb' \
'794056db33d71b2ac4bd8b5a4eb23b627bcb8a49d123c33b6e841a996253a067  libopus0_1.5.2-2_amd64.deb' | sha256sum -c -
mkdir root tts-tree
for pkg in espeak-ng_1.52.0+dfsg-5_amd64.deb espeak-ng-data_1.52.0+dfsg-5_amd64.deb \
  libespeak-ng1_1.52.0+dfsg-5_amd64.deb libopus0_1.5.2-2_amd64.deb
do
  dpkg-deb -x "$pkg" root
done
mkdir tts-tree/bin tts-tree/share tts-tree/licenses
cp root/usr/bin/espeak-ng tts-tree/bin/
cp -R root/usr/lib/x86_64-linux-gnu/espeak-ng-data tts-tree/share/
cp root/usr/share/doc/espeak-ng/copyright tts-tree/licenses/
cp root/usr/lib/x86_64-linux-gnu/libopus.so.0.10.1 opus
(cd tts-tree && python3.12 -m zipfile -c ../tts.zip bin share licenses)
```

用 opus 与 tts.zip 实际摘要填介质清单，tts 版本填上游 1.52.0。该 ZIP 只包含程序和数据，目标系统还须依法备齐相同版本的 libespeak-ng1、libpcaudio0、libsonic0、libc6 和递归依赖。保留各包许可。目标机在隔离环境跑验收工具才可确认动态链接与执行。导入允许 bin/ 和 share/ 目录项，拒绝额外可执行文件、链接与路径穿越。

## 分端可选推理

下文是原介质验收。后续已在隔离开发机实际加载 0.5B、1.5B，PC 4B 自检超时。见[离线模型复验](MODEL_REPLAY.md)。目标系统与设备仍须独立验证。

网关和 Windows 分机各自的 127.0.0.1 只到达该机。语音只读实验不使用对话模型。需要动态规划时，将 [planner] 放在 Windows Hub 配置，顶层启用 agent 和独立 profile，每日上限应单独设置。网关的 agent 仅用于显式开启桥接后的语音提议。SQLite 保存在 Windows 本机，对照服务可省略。两端的可选 [llm] 与 Windows [planner] 示例均使用本机别名 bian-local。没有配置时只保留确定性入口。

如需推理，按上文固定版本分别核准 CPU 单文件程序和 GGUF，放入相应目标的 inventory。推理介质中 inference 必须是目标平台的独立可执行文件，llm 是同一 Q4_K_M。以下离线检查只复制、核对清单摘要和文件头，不启动服务。示例变量为绝对路径，Windows 可在 PowerShell 设置同名变量。

```sh
python -B scripts/bian_kit.py inference "$MEDIA" "$OUT" --digest "$TRUSTED_MANIFEST_SHA256"
# 在匹配目标上使用刚输出并经独立保存的 INFERENCE_DIGEST
# Windows Hub
python -B scripts/local_llm.py "$OUT/llama-server.exe" "$OUT/model.gguf" --check --inference-digest "$INFERENCE_DIGEST"
# Linux 网关
python -B scripts/local_llm.py "$OUT/llama-server" "$OUT/model.gguf" --check --inference-digest "$INFERENCE_DIGEST"
```

使用未安装、摘要与受信副本一致的目标介质及新的外部目录。Hub 导入不要求 Vosk 或任何 TTS。Linux 仍可用 voice --inference 一并导入，配套使用 --voice-digest。分端独立包仅支持静态或已备齐系统运行库的 x64 程序。不能将带额外 DLL 的压缩包改名充当程序。头部和哈希检查无法证明动态库、CPU 指令支持、真实权重装载或推理质量。未在开发机执行真实推理服务。
