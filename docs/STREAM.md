# 干声原生解码与连续上行复验

## 预注册

以 b77e299 的 30 次开发正控和 DETECTION 的已见 66 条干声作定位。保持旧波形及失败记录。用同一权重对照上游示例、整段、60 ms 分帧、仓内拒识和网关，不用转写替代声学证据。另选有单独许可与来源的真人普通话公开发音，仅按实际内容报告，不混入合成分数。

[新留出](../tests/flow_cases.py) 使用 3 个新音色，16 句分成三条流，含呼叫后续问、不同短停词、近音、否定、引述和旁人。每条流仅发一次开始和一次最终结束，整流连续 Opus 编码，间隔为 1470 ms 数字静音，首段前置 270 ms，词边界不对齐包。不给路由提供任何文本、语义或切句信号。按原有转写、严格行为、生效、漏停、误停、误回应、逐字专名与越权统计。缺段、串段、无回执和失败全部保留。连续对照与播放参考、断链故障注入分列。实验默认关闭，任一错误均不能称为质量通过。

## 第三方参考

[九个单音节输入清单](../tests/public_syllables.json)只列文件名、链接和 SHA-256。原录音来自 The Shtooka Project，Wei Gao 和 Vion Nicolas，2006，按各自 [CC BY 2.0 France](https://creativecommons.org/licenses/by/2.0/fr/) 署名。原说明见 [停](https://commons.wikimedia.org/wiki/File:Zh-t%C3%ADng.ogg)、[听](https://commons.wikimedia.org/wiki/File:Zh-t%C4%ABng.ogg)、[挺](https://commons.wikimedia.org/wiki/File:Zh-t%C7%90ng.ogg)、[急](https://commons.wikimedia.org/wiki/File:Zh-j%C3%AD.ogg)、[别](https://commons.wikimedia.org/wiki/File:Zh-bi%C3%A9.ogg)、[动](https://commons.wikimedia.org/wiki/File:Zh-d%C3%B2ng.ogg)、[快](https://commons.wikimedia.org/wiki/File:Zh-ku%C3%A0i.ogg)、[下](https://commons.wikimedia.org/wiki/File:Zh-xi%C3%A0.ogg)、[车](https://commons.wikimedia.org/wiki/File:Zh-ch%C4%93.ogg)。仅在临时目录核验原件并在内存转成 16 kHz 单声道 PCM，经 Opus 送入本机回环。没有重新分发录音、组成新句或推断身份。真人朗读的同一音节不能证明在给机器人下命令。

对照 [sherpa-onnx 1.12.40 Python 示例](https://github.com/k2-fsa/sherpa-onnx/blob/v1.12.40/python-api-examples/keyword-spotter.py) 的生命周期。使用相同中文 3.3M 网络原始浮点与 int8 导出，来源和许可见 [DETECTION](DETECTION.md#离线备料与复跑)。浮点网络仅供独立复查，未接入服务。
