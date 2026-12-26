# ESP32-S3 彼岸 V1.5 固件来源和边界

适用于 [正式工程的 bread-compact-wifi-lcd](https://github.com/hclg/xiaozhi-esp32/tree/912f0215f2683ccf0d3e46f56c29f3ed84651d22/main/boards/bread-compact-wifi-lcd)。源自该提交的 MIT 授权代码，保留 [原版权声明](LICENSE) 与 [gifdec 许可](main/display/lvgl_display/gif/LICENSE.txt)。本目录是可独立编译的裁剪分支。仅保留本板入口、中文及英语文本、Wi-Fi、I2S、ST7789 240×280、WS、MCP 和 16 MiB 双槽分区。未导入网页控制端、录音、字体包、表情包、固件二进制、服务地址或密钥。提示音缺省静音，未配置授权唤醒模型时用按键。未启用屏幕录制、下载通知、通用 MCP 工具、网页刷机、蓝牙配网、自动行走或平衡。

## 构建材料

- [ESP-IDF v6.1](https://github.com/espressif/esp-idf/tree/fff9895c82d744c7237be8847347bdd1b07c6643) 及该版本子模块与 tools/tools.json 指定工具。构建主机需 Git、CPython 3.12、CMake 4.0.3、Ninja 1.11.1、Xtensa esp-15.2.0_20251204、esp32ulp 2.38_20240113。保留 IDF 的 Git 元数据。SDK、编译器、原生 wheels 均按目标主机备料。使用独立的 IDF Python 环境，勿与网关混装。已测版本见 [requirements-idf.lock](requirements-idf.lock)。调试符号包缺失会有 GDB 警告，不能据此推断调试可用。
- [dependencies.lock](dependencies.lock) 锁定 IDF 和 28 个组件。自有制品库需保留每包 LICENSE、CHECKSUMS.json、.component_hash 和所有隐藏文件。ESP 音频、ESP-SR、JPEG 等含厂商许可限制。字库、动效、模型等仅在核准后于自有构建环境取用。MIT 仅覆盖相应源码，不能据此允许分发整包或固件。未审核前禁止重新发布。依赖核验失败须核对来源，禁止直接重写哈希绕过。
- 已完成 IDF 环境初始化后在目标仓根运行。联网步骤只在备料机显式执行。将平台专用工具、Python wheels、SDK 与私有组件目录一起归档，独立保存归档签名或可信 SHA-256。空白机先核验外层包，再设置 IDF_PATH、IDF_TOOLS_PATH、IDF_PYTHON_ENV_PATH 与 PATH。在无网环境中从导入的工具链运行以下离线步骤。

```sh
# 仅联网备料机
python -m pip wheel -r rover/requirements-idf.lock -w "$STOCK/wheels"
python scripts/build_rover.py --resolve --output "$STOCK/build"
# 离线机的独立虚拟环境
python -m pip install --no-index --find-links "$STOCK/wheels" -r rover/requirements-idf.lock
export BIAN_IDF_COMPONENTS="$STOCK/build/managed_components"
python scripts/bian_build.py firmware
python tests/rover_release.py dist/rover/bian.bin
```

脚本在临时副本中编译，不调用串口。离线模式拒绝缺包、软链接、文件变化、非指定 IDF 提交或分区溢出，拦截组件管理器常规 HTTP 版本探测。真正断网验收还需在隔离网络跑一次。每次输出到新目录。产物标为 unsigned，禁止拿开发构建直接升级。

## 从公开上游备料的复核步骤

不需要获取其它开发者的私有组件目录。新环境在空目录以 ESP-IDF v6.1 的固定提交初始化子模块，验证 SDK HEAD 和 git submodule status 全部相符。在独立的 Python 3.12 venv 中用上面的 wheel 步骤安装锁定依赖，设置 IDF_PATH、独立的 IDF_TOOLS_PATH 和 IDF_PYTHON_ENV_PATH。由该 SDK 的 tools/idf_tools.py install xtensa-esp-elf esp32ulp-elf esp-rom-elfs 按官方 tools.json 下载并核对本机工具。保留 [IDF 6.1 Python 约束](https://dl.espressif.com/dl/esp-idf/espidf.constraints.v6.1.txt) 在 IDF_TOOLS_PATH 下。设置 ESP_IDF_VERSION=6.1、ESP_ROM_ELF_DIR 指向导入的 ROM 目录，PATH 包含 venv、Xtensa 和 ULP 的 bin。首次 --resolve 从锁文件的公共注册表取得组件，在临时工程编译后校验各组件完整树和依赖锁。已在 macOS arm64 重走此流程。未收录依赖包，外部上游不可达时需要已核准的备料副本。工具链归档及 wheels 的哈希须在备料机另存并独立核验。

凭据轮换和吊销将原摘要写入 retired，拒绝改用另一标识重新迁入相同凭据。旧注册表升级前已遗失的吊销记录不能自动重建。保留最新注册表和吊销账本，切换到备份主机前必须核对主备一致，禁止恢复旧库绕过吊销。

## 配对、迁移和恢复

1. 旧车继续上一个可控版本，不改变其分区、地址和 NVS。保留显式环境变量令牌模式。转到注册表时，管理员在隔离目录提供私有 JSON，字段 device、client 对应实物的 Device-Id、Client-Id。仅使用已获权的旧设备独立凭据文件，执行 `python server/bian_identity.py migrate "$DB" "$IDENTITY" --previous "$SECRET_FILE"`。无独立强令牌则拒绝迁移，安排线下重新注册。旧车若发现接口无法带令牌，显式开启 legacy_discovery，仅返回时间与 WS 地址。禁止给旧车配置镜像。
2. 新板身份由管理员现场核对，每车单独注册。私有 JSON 加入 ws、ota、可选 backup，分别为自有 wss 地址、主和备 https 发现地址。使用 `python server/bian_identity.py enroll "$DB" "$IDENTITY" --output "$PRIVATE/device.csv"`。只在受控私有介质生成。Windows 另设当前操作者专属 ACL。CSV 含秘密，禁止放入仓库、通用交付包、日志、聊天。用 IDF NVS 生成器在隔离环境按 0x4000 生成新板分区。未启用 eFuse 或假定安全存储。旧车不能直接覆盖整块 NVS。
3. 网关设置 registry、BIAN_CLIENT_ID、BIAN_DEVICE_ID，单实例只接一车。V5 使用 bian_board、bian_ws、bian 三个命名空间，旧版 board 和 websocket 不参与新应用认证。已有 V5 早期 CSV 需按字段映射到新命名空间，不能直接生成整分区覆盖在用设备。发现响应不能更改令牌和路由。反代需要公信链可被 IDF CA bundle 验证的证书，匹配 DNS 名，保留 Authorization、Device-Id、Client-Id。主备使用同一受控注册表策略和吊销状态。备用发现仅用于连接不可达或 5xx。若同时预置 ws_backup（独立自有 WSS 服务），主 WS 连接不可达时仅在下次会话尝试一次备用，随后恢复主地址。不因认证拒绝或 TLS 失败降级，不重发旧音频或命令。主备须同步吊销记录。换证前先验证完整链、时钟和新旧信任重叠，私有 CA 必须重新核准固件的信任包，禁止跳过校验。第一次 WS 成功后还需在 Windows Hub 确认候选配对。解绑清会话，撤销设备凭据另用 revoke。
4. 同一 CLI 的 rotate 输出新文件，立即使旧令牌失效，受控维护窗口离线更换车端凭据。revoke 不输出令牌。两者会使活动连接失效。注册表仅存摘要，需限制文件和备份访问，不可恢复已吊销版本。物理遗失立即吊销、解除配对并检查主备一致性。
5. 新板签署及 OTA 默认无报价。受控发布需用隔离签署设施和独立公钥，经 `python scripts/build_rover.py --verify "$SIGNED" --public-key "$PUBLIC"` 验证。只有离线身份中 release 对象与网关 offer_release 表同时指定相同 version（三段数字）、url（HTTPS）才允许评估更新。使用独立只读静态镜像位置。IDF 软件签名检查要求当前运行镜像与候选正确签署。需实物确认可恢复槽、分区表和信任链再开放。禁止现场直接开启硬件 Secure Boot 或烧写 eFuse。拒绝跨项目、错误版本、截断及超限。首次试启动 180 秒内需人工按键完成认证 WS hello 与音频参数校验，未通过触发回滚。中断后不自动重复同版本试启动。
6. 救援只在断电、断开动力、具备备机和备份的受控台架验证。先对照板号、容量、分区偏移、已签署的上一稳定镜像、公钥和备份摘要。优先切回完好槽。两槽损坏时由授权人员按 IDF 离线恢复流程使用该板匹配的 bootloader、分区表、应用和独立备份。未确认 NVS 备份及上一槽健康不得擦写。还需实测掉电、拒绝错证、过期证书、失联、切槽、失效身份及恢复后的配对与急停。

本地签名测试只用临时生成身份并验证镜像、篡改拒绝、NVS 格式与同一启动策略的模拟槽。未执行设备升级、实物密钥灌装、屏幕/麦克风/唤醒、物理刹车或实体回滚。

## 固定提交的独立复建

从干净 Git 检出运行。使用 [IDF 6.1 官方可复现构建](https://github.com/espressif/esp-idf/blob/v6.1/docs/en/api-guides/reproducible-builds.rst) 的 CONFIG_APP_REPRODUCIBLE_BUILD，排除构建时间和绝对路径。保留 PROJECT_VER、应用名、IDF 版本、ELF 摘要和 OTA 软件签名校验，关闭跳过启动镜像校验的配置。未启用硬件 Secure Boot。构建后读取描述符检查项目、版本和 ELF 摘要。脚本不会改写成品。

准备上文的独立工具链与材料。离线机必须保留 SDK 固定 Git 提交和子模块。IDF 6.1 Python 约束的已核验 SHA-256 为 f7932b6e5b8b35823147425ae2812dffbf4be4658c021990d79fc58490e847aa，若上游变化应独立复审并更新锁。离线 wheelhouse 及编译器需按构建平台独立取得并核对归档摘要。不能直接从另一系统搬移虚拟环境。

```sh
git rev-parse HEAD
python scripts/compare_rover.py
python tests/rover_stock.py "$BIAN_IDF_COMPONENTS"
python scripts/compare_rover.py --output "$NEW_DIR"
python tests/rover_release.py "$NEW_DIR/one/images/bian.bin"
```

第一条 Python 命令检查 Python 3.12、锁定包、SDK、子模块、约束、工具版本、ROM ELF 和全部组件。缺件从同版经核准介质恢复，不能覆盖锁。指定 --output 时另建两份独立工程，使用不同绝对路径、空 HOME、临时目录与组件缓存，关闭 ccache，拒绝在已有目录复跑。仅继承工具相关变量，默认不使用 --resolve。可在隔离测试系统额外禁止外连。比较 one/images 与 second-path/images 中的 unsigned.json 和逐件镜像摘要。还会比较实际复制的源码树、sdkconfig、依赖锁、应用与 bootloader 的 ELF 摘要，校验烧录清单中四项固定偏移。FLASH_NONE_ASSETS 下没有单独 assets 镜像，内嵌资源随 bian.bin 比较。分区表中的 assets 空间不表示附带资源。脚本不提供刷写步骤。

签名测试在临时目录对同一未签名镜像签两次，分别核对原始载荷和验签结果。随机签名块和每台设备独有的 NVS 不属于可复现构建比较项。测试只用临时密钥、两套合成身份，验证篡改拒绝和模拟试启动策略。实际密钥保管、设备唯一身份、切槽与实物回滚另行验收。
