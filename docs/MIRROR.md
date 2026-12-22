# 本机偏好与可选 Hindsight 对照

**默认只用 SQLite。** 两端任务示例默认关闭。启用本机任务不要求安装对照服务、SDK 或模型。见[桌面用法](LOCAL_TASKS.md#可撤销的记忆对照)和[分包命令](OPERATIONS.md#记忆退出与恢复)。这里的网关和 Hub 都是项目实际 HTTP、WS 入口，设备、对照服务和所有偏好均为临时模拟。禁止对实际记忆库运行故障用例。

## 复现与因果

- 7242eaf 上先运行新增的 9 个异步回归，出现 13 个失败断言。对照占用普通请求时，关闭或读取已删除字段返回忙。换会话后仍保留授权。相同字段的历史召回按文本重复计命中。只返回成功标记、错误库号、数量异常、含异步操作的写入都缺少充分核验。
- 临时服务处理 DELETE 后主动断开，旧版计量为一次删除，接口实际收到两次。aiohttp 3.14.5 的连接断开重试会重新进入客户端中间件。现在每次对照尝试只允许第一次进入发送过程，新的人工清除仍单独计量。
- 另测网关未开启条件读取的场景，断开设备后换连接，原授权依然生效。4efe89c 为任务连接单独传递现有会话号，失效时撤销对照和旧语音偏好提案，不开启传感器权限。新回归还复现了在召回等待期间本机已忘记，但旧确认最后返回“已保存”。现在回复前重读当前事实，变化时提示重新核对。
- 本次授权只触发新确认的本机写入。对照不能修改事实、授权或共享聊天。未明确开启、丢回执、重连与重启都没有自动上传任务。工具只接收临时生成的文字，使用独立数据库、随机令牌和回环端口。所有模式禁止桌面执行和提供方调用。

## 回执与恢复

保留、召回、删除按 [1.3.3 OpenAPI](https://github.com/hindsightai/hindsight/blob/2d0bbd5099bc9e232d76b88bd86351c4b228d0c1/hindsight-docs/static/openapi.json) 和[固定服务端实现](https://github.com/hindsightai/hindsight/blob/2d0bbd5099bc9e232d76b88bd86351c4b228d0c1/hindsight-api-slim/hindsight_api/api/http.py#L9256-L9272)核对。仅允许显式配置的本机 IP 回环端口，不接受重定向或环境代理。每次建连上限 250 ms，总预算 1.5 s，回复限 64 KiB。

| 情况 | 本机处理 |
|---|---|
| 正常同步写入 | 先持久化可能在途状态。只有成功、指定 bank、恰好 1 项、同步完成且无排队操作才召回。仅接受本次文档、无重复结果 ID、完整字段值一致的命中。服务若省略可选文档号，无法证明命中。 |
| 写入前连接失败 | 停用，保留待清理标记。有效连接失败证据可排除本次已发送。核准原服务后可手动清理。 |
| 丢失写入回执、超时、取消、异步或不明确的写入 | 停用并持久化可能的迟到写入。故障接口先挂起写入，先回删除成功，再使迟到写入落地。程序仍显示最终删除未确认，重启不补传，不向旧库重新授权。旧版迁移时有待清理项也保守处理。 |
| 删除响应缺失或矛盾 | 保持未确认。仅接受 200 JSON、布尔成功、无矛盾字段的回执。可选数量必须是非负整数，可选消息必须与固定版本该库的成功消息一致。有已确认同步写入时，重新检查原实例后手工再清除一次可恢复。 |
| 正在关闭、配对变化或注销 | 不等待旧召回才撤权，迟到结果不计命中。已提交本机更改不回滚。退出不发清理请求，原库和未决状态留在本机。 |

删除确认的范围只到当前服务接口。若写入结果不确定，单次 DELETE 不能证明没有迟到任务，保持隔离，无自动解封或自动重试。要结束这一未决项，需另外获准核实原实例身份、该专用库是否还有在途操作、清除后的留存与备份策略。当前固定 API 的删除响应不提供写入终止证明。勿删状态库、手工改标记或切换地址绕过。SQLite 的遗忘指应用层删除和不再读回，不能证明操作系统、WAL 或备份的介质擦除。

## 离线复核

在项目运行依赖环境执行，不需要网络、登录账号、麦克风或模型。仅使用已批准的本地 Opus 供协议握手，不发音频。临时端口只绑定 127.0.0.1。

```sh
python -I -B tests/memory_offline.py --opus "$OPUS_LIBRARY"
python -I -B -W error -m unittest discover -s tests -p 'test_bian_mirror.py'
```

### 可选官方客户端

在一次性测试环境核对 [MIT 客户端](https://github.com/hindsightai/hindsight/blob/2d0bbd5099bc9e232d76b88bd86351c4b228d0c1/hindsight-clients/python/pyproject.toml)和 [PyPI 1.3.3](https://pypi.org/project/hindsight-client/1.3.3/)。源码测试锁仅适用于本次 CPython 3.12、macOS arm64，避免混入目标角色的运行依赖。备料机可按下面前两条命令下载公开材料，离线环境从创建临时环境开始。使用独立的空目录，变量指向测试材料。禁止在生产环境安装或用真实服务代替回环接口。

```sh
python3.12 -m pip download --only-binary=:all: --require-hashes -r tests/requirements-mirror-sdk.lock -d "$SDK_WHEELS"
curl -fL https://raw.githubusercontent.com/hindsightai/hindsight/2d0bbd5099bc9e232d76b88bd86351c4b228d0c1/hindsight-docs/static/openapi.json -o "$SPEC"
python3.12 -m venv "$SDK_ENV"
"$SDK_ENV/bin/python" -I -m pip install --no-index --find-links "$SDK_WHEELS" --require-hashes -r tests/requirements-mirror-sdk.lock
"$SDK_ENV/bin/python" -I -m pip check
"$SDK_ENV/bin/python" -I -B tests/memory_offline.py --opus "$OPUS_LIBRARY" --sdk-openapi "$SPEC"
```

OpenAPI SHA-256 为 `1b55108d167a7ae6f079f729be69957be714d268abbc8a28373a8415d5a5fa36`。脚本核对摘要、版本、路径和请求响应模型。官方客户端单独调用写入、召回和删除，使用同一受控接口实现。另用生成模型解析项目适配器的请求和故障接口构造的响应。该对照不验证实际服务的抽取质量、排队语义、鉴权、数据清除或上游计费。没有 SDK 时常规检查照跑，明确选择 SDK 但缺材料时失败。
