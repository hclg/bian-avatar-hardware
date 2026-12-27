# V5 签名无线升级

## 在役单机发布流程

从已授权的 5.0.7 起，无需电脑串口、按键或旧 HTTP OTA。首次迁入见 [工装说明](../scripts/rover_factory/README.md)，禁止对已授权设备再跑工装。默认关闭报价。远端 main 合入不会自动发版。发布影响整个网关，扩到多台前须增加分组和逐台授权。只更新应用槽，分区、引导和资源另行处理。

1. 确认登记设备在线、空闲、禁动、供电稳定且双槽可恢复。只允许严格递增的 V5 三段版本。按 [构建说明](../rover/UPSTREAM.md) 在隔离目录双构建，用原签署身份离线签名，执行 `python scripts/build_rover.py --verify "$SIGNED" --public-key "$PUBLIC"`，比对原始负载，记录签名文件 SHA256 和 ELF 摘要。IDF 软件签名检查生效，未启用硬件 Secure Boot。
2. 只上传已验证签名应用到 vultr-main 私有暂存目录。通过已授权 SSH 登录，使用 [发布工具](../scripts/rover_offer.py)。下例 V、SHA、SIGNED 分别为新版本、签名文件完整摘要、服务器暂存文件绝对路径。先核对脚本版本。发布工具会检查文件和公网 HTTPS 内容，不代替离线验签。

```bash
set -eu
cd /opt/bian/stage-d81cff6
dest="/opt/1panel/www/sites/bian.hclogo.cn/firmware/$V.bin"
test ! -e "$dest"
install -m644 "$SIGNED" "$dest"
python3 -B rover_offer.py stage "$V" "$SHA"
python3 -B rover_offer.py offer "$V" "$SHA" --idle-reboot
```

3. stage 仅开放对应版本的静态路径。offer 重启 bian-device。认证 WS 只提示目标版本，已授权设备空闲时重启一次，认证发现后经 HTTPS 拉取。期间会离线数分钟，勿断电。公网预检也会产生一次完整 GET。验收必须查看授权的 /bian/uplink 中 board 的新版本、切换后的槽、valid=1、刷新时间，5.0.8 起再核对 elf。确认 /health 设备和桥接在线、运动关闭。
4. 验收后关闭窗口，核实设备重连。若尚未报价，仅撤已开放的静态路径。撤报价参数要与发布时一致。

```bash
python3 -B rover_offer.py withdraw "$V" "$SHA" --idle-reboot
python3 -B rover_offer.py unpublish "$V" "$SHA"
```

下载失败先排查网络、签名、版本和容量。相同版本空闲提示不会反复重启，可在尚未试启动且窗口仍开放时人工重启重查。试启动 180 秒内未通过认证和音频参数检查自动回滚，失败版不反复试启动。撤报价不回退已确认应用。已确认版本有问题时发布更高修复版，无法联网才走受控 USB 恢复。网关回退和实际设备版本见 [唯一交接](../AI_SESSION_HANDOFF.md)。

## 历史迁移记录（不作为当前操作步骤）

## 2026-12-26 18:19 北京时间现场补充

主人确认设备在身边并联网。在 scripts/ota_upgrade_rover.py 的既有目标上只读 GET /api/status，未执行该脚本或 POST。设备报告 3.2.0，编译时间 22:30:38，运行 ota_1，下一写入目标 ota_0。旧工程 912f021 的 main/boards/bread-compact-wifi-lcd/rover_ota_server.cc 中 HandleStatus 使用 esp_ota_get_next_update_partition 获取目标。**不能据此认为 ota_0 已保存可启动备份。** 本次没有读取槽内容或签名。版本、时间和接口特征与旧车一致，不能唯一确定构建提交。

本机邻居表中目标的硬件地址与 V5 网关登记匹配，只留比对结论。自 18:13:11 网关进程启动至 18:19 核对，注册鉴权发现、认证 WS、有效 hello 均为零。未证明旧车实际连接哪个服务，也无法由该计数区分未尝试与鉴权失败。

旧工程 main/ota.cc 的 SetupHttp 没有设置发现所需的 Bearer 授权。本仓 [新车发现](../rover/main/ota.cc) 从 bian 读取发现地址，从 websocket 读取令牌，[网关](../server/bian_gateway.py) 还要校验设备与客户端组合。旧车无线推送接口不提供这套身份写入流程。不得只切地址、开放匿名发现或通过旧 HTTP 上传凭据。

下一步由单一实机负责人先核实可用维护通道、实物动力隔离和恢复条件，确认分区表、引导器、镜像和私有配置可恢复。保留已登记身份，设计逐键写入及还原流程，避免整块覆盖。待授权候选保留唤醒、原手控与独立停机能力，验证签名和递增版本后再讨论切槽。接入时比较网关三项计数增量，核对 Windows 候选并由本人确认，另验启动槽、VALID 状态和恢复。以下为此前离线基线。

## 独立 V5 首次安装

新工程的项目名为 bian，版本从 5.0.0 开始。下表的 3.2.0 构建、大小、测试签名及摘要只适用于历史基线。首次安装须重新构建、校验、签署和核实板级恢复条件。目标是完整替换旧应用，不在旧固件上加兼容层。旧镜像仅供故障恢复，不能将版本号更新视作换机成功。

## 核实结果与关口

|核对项|源码和离线证据|仍需以后核实|
|---|---|---|
|基线|正式仓 [912f021](https://github.com/hclg/xiaozhi-esp32/tree/912f0215f2683ccf0d3e46f56c29f3ed84651d22/main/boards/bread-compact-wifi-lcd) 在复核时仍为其默认分支头。该版 DriveRaw 实现非零输出，现车可走是主人提供的基线。本仓 firmware.ino 为原型|实际运行项目、固件版本、手控协议与地址，不能按仓库头推断|
|板与驱动|候选 [config.h](../rover/main/boards/bread-compact-wifi-lcd/config.h) 和正式源码均为 ESP32-S3，bread-compact-wifi-lcd，ST7789 240×280，PCA9685 0x40，GPIO 1/2，400 kHz，PWM 1 kHz，左 0/1、右 2/3。旧手册有直连 GPIO 方案，旧驱动注释同时提及 TB6612/DRV8833|实物驱动丝印、接线、极性、真值表、独立急停及动力隔离。总线响应不能验证这些条件|
|手控|[候选底盘](../rover/main/boards/bread-compact-wifi-lcd/rover_chassis.cc) 只关输出，DriveRaw 不接受行驶。新板桌面单次方向仅 RAM 仿真。旧 /app/、正式固件与旧连接未改|必须保留现车行驶时该候选不合格。需另行验证保留原手控的兼容版本及回退路径|
|分区|[16 MiB 双槽](../rover/partitions/v2/16m.csv)，表 0x8000，NVS 0x9000+0x4000，otadata 0xd000+0x2000，ota_0 0x20000、ota_1 0x410000，各 0x3f0000。应用 2621440 字节，另预留 4096 字节签名区|实际 flash 容量、分区表摘要、当前运行槽及回退槽、上一稳定版摘要与可恢复的私有 NVS 备份。禁止覆盖原分区表和 NVS|
|签名|候选 3.2.0，配置软件签名更新和 bootloader 回退，未开硬件 Secure Boot。测试生成的私钥与签名只在临时目录，验签、篡改拒绝和两套不同合成 NVS 通过|现有引导器、当前镜像的签名信任链、正式离线签署设施和独立受信公钥、发行许可、严格递增版本均未确认。不可发送 unsigned、试签、仿真或全量刷写文件|
|设备认证|[网关](../server/bian_gateway.py) 要求注册表、匹配设备身份及显式 offer_release 才会提供升级元数据。[候选](../rover/main/ota.cc) 比较本地预置版本与 HTTPS 地址，拒绝项目不符、超限、截断与同版本重复试启动|原车能否提供强凭据、核实证书链、客户端身份、吊销与备机一致性。旧发现、软件码和电脑桥均不能代替设备授权|
|试启动|按 [boot_policy.h](../rover/main/boot_policy.h) 与 application.cc，试启动后 180 秒内须有有效认证会话，24 kHz 输出与下行一致、20/40/60 ms 帧。失败触发回退。软件确认不等于机械验收|实机启动、版本、运行槽、映像 VALID、签名与健康回执、现场断电回退及回退后原手控仍须逐项验收|

## 可重复离线演练

按 [固定构建手册](../rover/UPSTREAM.md) 准备 IDF 6.1、锁定工具和离线组件。不要运行旧升级脚本。只在源码根目录使用新输出目录，脚本无升级、连接或串口参数。

```sh
python scripts/compare_rover.py
python tests/rover_stock.py "$BIAN_IDF_COMPONENTS"
python scripts/compare_rover.py --output "$NEW_BUILDS"
python tests/rover_release.py "$NEW_BUILDS/one/images/bian.bin"
python -m unittest discover -s tests -p 'test_bian_board.py'
python -m unittest discover -s tests -p 'test_bian_ota_preflight.py'
python scripts/ota_preflight.py > "$NEW_TEMPLATE"
python scripts/ota_preflight.py "$NEW_BUILDS"
```

预检最后一条预期输出 [HOLD 报告](evidence/parity/ota-hold.json)，退出码 3。退出码 2 代表输入或制品校验失败。脚本核对两次编译的独立清单、当前源码指纹、依赖锁、二进制分区条目、项目名、目标、版本和 ELF 摘要。它只接收本地构建与不含秘密的记录，无发版成功分支。制品自身清单不构成独立信任根。

将来有明确现场授权后，可给上述最后一条加 --evidence 指向按空模板核实的非敏感 JSON，--health 指向经受信渠道取得的启动后记录。健康比对需要 version、project、running_slot、elf、image_state、authenticated_hello、server_hz、output_hz、frame_ms。核对的是另一个槽、bian、候选版本和 ELF、VALID 与音频会话参数，记录本身不证明设备来源。不向仓库提供原始令牌、地址、设备号或备份。

[恢复演练](../tests/rover_trial.cc) 遍历双向切槽和写入中、校验后、选择启动槽后、待确认重启与确认后断电。写入与切槽前保留旧版，待验重启按 IDF 回退策略建模，确认后保留候选。对照 [ESP-IDF OTA 说明](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/system/ota.html) 及固定 SDK 的 bootloader_utility.c，测试实际复用应用健康判定，但没有执行真实引导器或切断硬件电源。以后若安全台架失败，停止报价、保留 attempted_ver 与撤销记录，优先回到已核验的旧槽。两槽异常或无可核实备份时保持隔离，交由有权限的现场人员处理。

## 现网与无损迁移

2026-12-23 只对已授权的 https://bian.hclogo.cn/app/ 执行 HEAD 和 GET，不运行页面脚本。HTTP 200，OpenResty，HTML 的 SHA-256 为 8b604a5c5605f15ebd45447ef314100f9ec83b36d5ce42d7fc48d30235ef2099，仓内 bian-app/index.html 为 4b8127b34dcaab26591b3b95441b861d653b0175c92a1e32fafa8cb0334ba55d。页面有行驶、制动、表情、电源、电脑与 OTA 操作表单，不能据此判定后端在线或已授权。仓库 API 未列出 Actions 工作流和 environments，也没有核实有效发布通道。没有登录服务器、探测凭据、连接设备、修改代理或部署。

1. 先按 [纯软件配置](SOFTWARE.md) 在独立目录、独立回环端口和新来源隔离验收。未来仅在取得发布授权和核对目标架构、证书、域名、代理备份、发布权限、健康与回滚渠道后添加精确页面白名单。优先独立来源，旧站全量保留。同源时必须先审核旧页面脚本、Service Worker、存储与来源信任。
2. 新增入口与旧 /app/、发现、设备 WS 和手控分离。只有电脑协同明确启用时另接 /bian/hub。禁止整站替换、转发 8010 或向已建立的旧 WS 注入消息。软件先独立服务，无兼容上游则只显示硬件不可用。
3. 将来核实既有服务是否能提供受限、鉴权、作用域清晰、带会话号和时限的接口。未证明兼容前不接管、不双写、不复制连接。若必须迁移，在单一受控窗口保留原路由与备份，先核身份与撤权、原手控、回退能力，另获明确授权后才能切换。任何未知结果先核实，禁止向新旧端重发。回退只撤新增入口，保留最新授权、撤权、预算与去重记录，复核旧系统及手控。
