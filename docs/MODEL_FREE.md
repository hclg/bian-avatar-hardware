# 纯软件网关与独立远端许可

适用于无需本机推理的服务端。包里不含模型、推理启动器、旧语音入口或真实凭据。只在新的隔离目录安装。使用 `runtime/model-free.example.toml` 的禁用配置或 `scripts/bian_init.py software <空白新目录> --origin https://companion.example.invalid --model-free` 初始化全新测试实例。保留现有身份时不要初始化、重新签码、续期或清理站点数据。保持原 HTTPS 来源和原 owner_database、预算与去重库不变。

无 `[llm]`、`[fallback]`、语音或设备配置。明确 `gateway_inference = "off"`。运行 `python server/bian_runtime.py "$TEST_CONFIG" --check`，只检查本机。通过后以同一环境执行去掉 `--check` 的命令，仅监听回环。外部 Qwen 和 AG 各自默认关闭。不要使用未获确认的令牌、旧凭据、别名或上游服务。全部关闭时保留基础问答和本页工具。
