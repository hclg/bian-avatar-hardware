# 彼岸车屏星形发夹表情 · 第二版

**HOLD，仅供离线构建和验证。** 三张透明图集提供 36 个姿态。以桌面原画 `bian-app/native/Art/star.png` 和第一版表情为参考，使用内置图像生成工具制作新增表情和动作帧。显示区域为 180 × 180 像素。

## 屏幕会怎么动

- 保留现有 21 个情绪名，每个名字有独立动图。待机时偶尔眨眼、连续眨眼或左右看。思考时改变视线，睡觉时偶尔打哈欠。动画仅驱动屏幕像素。
- 以前复用其他动图的九个情绪分别为自信、吃到喜欢的食物、搞怪、耍酷、调皮、飞吻、疑惑、震惊和低落。
- 另备 `listening`、`speaking`、`greeting`、`cheering`、`bored` 和 `nodding` 六个动作，供后续显式调用。912f021 的待机和监听都设置 neutral，播放语音时切换状态文字。资源包本身不会根据麦克风音量判断口型或自动派发这六个动作。
- 时间线使用不同长度的停顿。口型为逐帧演示。全部 27 个 GIF 合计 192 帧。演示 GIF 单独串联九段表情，不放进资源包。

## 离线重建

从仓库根目录运行。需要现有 Windows .NET 8 Desktop SDK 和 Python 3。输入文件须来自已核对的本地归档，输出目录必须为全新路径。无需连接设备。

```powershell
$work = Join-Path $env:LOCALAPPDATA ('BianDesktop\Star-' + (Get-Date -Format yyyyMMddHHmmss))
New-Item -ItemType Directory -Path $work -ErrorAction Stop
dotnet run --project scripts/rover-star/Export.csproj -c Release -- assets/rover-star/expressions.png "$work\gif" "$work\preview.gif"
python -B scripts/rover-star/test_pack.py
python -B scripts/rover-star/pack.py ..\custom_assets.bin ..\partition-table.bin "$work\gif" "$work\star.hold"
```

打包器也接受已备份的完整 8 MiB assets 分区。它仅截取头部声明的有效内容并核对 SHA-256，忽略分区尾部。校验标签、文件边界、标记、尺寸、GIF 循环、帧控制和校验和。只有表情索引和图像改变，字体与语音模型逐字节保留。新包有 30 个条目。不要提交完整分区、语音模型、打包产物或私有数据。

## 验证与发布边界

导出器用 WIC 复读每帧。另在主机上用 912f021 的 gifdec.c 测试资源包，替代文件系统、内存和日志接口。开、关解码缓存分别循环两次，逐帧核对尺寸、延时、透明度和重复播放一致性。结构单测不能代替解码测试。

当前车端 assets 只有一个分区，写入时会逐扇区擦除，应用 A/B 回滚不能还原资源。完整备份能提供恢复数据，仍需验证恢复途径。部署前需要复核实际可用的 Flash 映射页、显示内存、颜色、循环速度、唤醒和语音功能，验证中断恢复并取得明确发布许可。不得通过资源更新绕过固件 HOLD。
