# V5 单机首次安装工具

此工程只为受控工作台上的 ESP32-S3 首次接入编译。运行在 RAM，不能当作固件写入闪存。限制为现有 16 MiB 布局、原有效 bian 5.0.1 ota_1 和已写入并校验的 bian 5.0.2 ota_0。仅服务本次登记的正式域名。不要作为常驻服务、网络升级入口或通用刷机脚本使用。

- 在独立空目录复制本目录的 CMakeLists.txt、sdkconfig.defaults、main/。按 rover/UPSTREAM.md 使用锁定 SDK 与 Python，设 IDF_TARGET=esp32s3 后运行 idf.py build。核对 CONFIG_APP_BUILD_TYPE_RAM=y、回滚开启、应用镜像校验已链接。产物只允许 load_ram，忽略构建系统通用的烧录提示。
- 先取得可恢复整片备份，核对实物身份、动力隔离、原有效槽、表布局和签名。由可信主机验证签署公钥、镜像字节与双构建载荷，只将签署应用写入空闲的 ota_0。再次核对读回值、otadata 和原有效槽。工具自身的镜像校验不能代替主机的发行签名检查。
- 通过专用 USB 在 UART0 115200 8N1 载入。仅在本次载入并收到 BIAN-FACTORY-READY 后，受控主机可在 20 秒内发送一次 347 字节记录。Python struct 格式为 <6s37s44s128s128sI，依次为实机 STA 地址原始六字节、规范 UUID、令牌、设备 WSS、HTTPS 发现地址和前 343 字节的 zlib.crc32。文本字段为 ASCII、零填充。CRC 只检测传输错误。物理串口没有加密，请从管理员专用渠道在内存中构造，禁止终端回显、命令行传密、串口转发或录制。原 CSV 的 uuid、token、url、ota_url 分别用于上述文本字段，协议版本须为 1。不要传桥凭据。
- 仅以 NVS_READONLY 检查 bian_board、bian_ws、bian 的指定键，缺失或异值均拒绝，不补写身份。HOLD 或无回执要先检查实际启动槽。不得直接擦除 NVS。NEW 只说明 IDF 已接受试启动，不能当作联网成功。本版本不会软件复位，须由主机在收到 NEW 后通过 RTS 硬复位一次，观察正常 SPI_FLASH_BOOT 或 SPI_FAST_FLASH_BOOT 标记。若已进入 PENDING_VERIFY，禁止重复复位，先等待试启动窗口。
- 5.0.2 在试启动与正常启动时均主动发送一次不收音的 hello。核对真实发现、握手、槽状态 VALID、Hub 配对和实际唤醒和按键语音。若仍未验证，不停旧回退服务。失败保留 5.0.1 和 USB 通道，先等 180 秒回退并核实 5.0.1，不以重启代替回退确认。
