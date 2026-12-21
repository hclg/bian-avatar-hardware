# 本地中文链路

目标为 Linux x86_64 自有主机和 CPU 推理，安装前核验架构、授权、来源及摘要。下面是接口组合，不是已验证的硬件性能。禁止将真实语音或密钥打入交付包。

1. 备料机可从 [Vosk 0.3.45](https://github.com/alphacep/vosk-api/blob/cf2560c9f8a49d3d366b433fdabd78c518231bec/src/vosk_api.h) 对应的可信 Linux wheel 取 libvosk.so 及其依赖。另从[官方中文模型表](https://alphacephei.com/vosk/models) 获取 vosk-model-small-cn-0.22，按许可保留声明。离线导入后目录应含 am/final.mdl 等完整文件。启动预检实际装载库和模型。网关按 16 kHz 单声道帧送入独立识别器，只有终稿进入意图判定。
2. 准备 [eSpeak NG 1.52.0](https://github.com/espeak-ng/espeak-ng/tree/4870adfa25b1a32b4361592f1be8a40337c58d6c) 及匹配的 cmn 数据目录。通过本地命令行合成每句 WAV，再封装 Opus。按实际软件包许可处理程序、依赖和语音数据，不附带音色。现场测试 `espeak-ng --voices=cmn`。
3. 自行取得 [llama.cpp](https://github.com/ggml-org/llama.cpp/tree/7c28a74e0783f4bb74a246fb9f19bf212139e365) 的 llama-server 和[固定版本中文模型](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/blob/91cad51170dc346986eccefdc2dd33a9da36ead9/qwen2.5-1.5b-instruct-q4_k_m.gguf)，核对模型卡和许可。在本地执行 `python scripts/local_llm.py /绝对路径/llama-server /绝对路径/模型.gguf --check` 校验文件，去掉 --check 才会启动本地推理。可用同接口服务替代。
4. 按 [分端交付](OPERATIONS.md) 导入经确认的归档，核准机器上各程序和数据路径后，将 [语音示例](../runtime/voice-local.example.toml) 的顶层配置放在网关首个表之前，ASR、TTS、LLM 各表替换同名表。无共享上下文的流式语音按句播报。已共享的会话在保存前校验 epoch，完整回复后再播放。语音活动与能量分段不提供声学回声消除、声纹验证或远场保证。模型推理失败时保留规则与状态，合成失败退到屏显。ASR 不可用时没有语音急停。
5. 云提供方除显式 HTTPS 配置外还要指定顶层 `cloud_calls_per_day` 和可写 `budget_database`。默认额度零。按 UTC 日和数据库合计，每个云端请求及失败、备用重试均先占一次， SQLite 不可用时拒绝云请求。本地不计入。请求上限不能直接保证金额，用 `bian_meter.py` 分端核对真实账单。首音只记录首次发包，不能作为耳边听感时延。
