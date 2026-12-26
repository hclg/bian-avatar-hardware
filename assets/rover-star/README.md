# 彼岸车屏星形发夹表情候选

**HOLD，限离线检查。** 此目录包含为 180 × 180 车屏表情区域制作的 4 × 3 图集。以桌面 Art/star.png 为角色参考，用内置图像生成工具制作新表情。它是本次新增的候选设计，开发分支 c2e750c 的桌面图并没有随应用固件自动写入车屏。

表情按行从左到右依次为

- neutral、relaxed、sleepy、happy
- laughing、winking、loving、embarrassed
- thinking、surprised、crying、angry

导出器以完整表情帧切换和独立粒子动画展示眨眼、欢笑、思考等状态。每个 GIF 含 4 帧、全局色表、透明色和循环扩展。实际车屏亮度、颜色、切换与内存占用需要另行验证。

## 仅离线构建

在已有 Windows .NET 8 Desktop SDK 与 Python 3 环境中，从仓库根目录运行。将输出放在仓库外的全新目录。无需连接设备。

```powershell
$work = Join-Path $env:LOCALAPPDATA ('BianDesktop\Star-' + (Get-Date -Format yyyyMMddHHmmss))
New-Item -ItemType Directory -Path $work -ErrorAction Stop
dotnet run --project scripts/rover-star/Export.csproj -c Release -- assets/rover-star/expressions.png "$work\gif"
python scripts/rover-star/pack.py ..\custom_assets.bin ..\partition-table.bin "$work\gif" "$work\star.hold"
```

打包器只接受已核对摘要的本地归档和分区表。它检查长度、条目边界、校验和、21 条表情引用和 12 个动图，并复核索引、语音模型与字体原样保留。输出只创建一次。禁止提交语音模型、设备分区、私有配置和本地打包产物。

## 发布前还缺什么

- 当前 V3 设备的应用分区有两个，资源分区只有一个。按 912f021 的资源下载实现，写入时会擦除原有资源扇区。应用回滚无法恢复该分区。
- 未证明本地归档等于实车资源。需另行授权后，通过 USB 只读备份实车 assets 分区，复核摘要、表情映射与唤醒模型。不要读取 NVS。不同基线须单独审查，不能放宽打包器检查。
- 需要实机适配和恢复演练，核实屏幕显示、唤醒、语音、内存和供电中断后的恢复途径。文件校验和不代表发布签名。本次未验证刷写，也未更改固件升级门槛。
