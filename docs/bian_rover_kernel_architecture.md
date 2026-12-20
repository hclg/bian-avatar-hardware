# 🌸 彼岸漫游体 V1.5（Bian Rover）完整内核方案与远程更新系统

> [!TIP]
> **当前状态：已编译并实机烧录验收通过（`v3.0.0`）**
> - 设备 IP：`http://192.168.1.144/`（同一局域网下手机/电脑浏览器直接打开即可遥控 + 远程 OTA 升级）
> - 硬件实测：`PCA9685 (0x40)` 在线、`1000 Hz` PWM 就绪、`12` 态 Live2D 动图与「你好彼岸」离线唤醒词完好保留、`xiaozhi-server` 握手通过。

---

## 1. 系统分层内核架构

本内核基于已验证稳定的 ESP-IDF v6.1 + `xiaozhi-esp32` 底层扩展而来，采用**硬实时运动控制 + 语音/视觉多模态交互 + 双槽防变砖远程 OTA**三层解耦架构：

```mermaid
flowchart TB
    subgraph Client["交互与远程更新入口 (LAN)"]
        WebUI["手机/电脑浏览器<br/>http://192.168.1.144/"]
        CLI["一键远程部署脚本<br/>deploy_rover_ota.py"]
        Server["本地 xiaozhi-server<br/>192.168.1.6:8000 (WS) / 8003 (OTA)"]
    end

    subgraph Kernel["Bian Rover V1.5 内核 v3.0.0 (ESP32-S3-N16R8)"]
        subgraph AppLayer["应用与 AI 协同层"]
            Voice["MultiNet 离线唤醒 (你好彼岸)<br/>AFE VAD + 24kHz Opus 语音通道"]
            LVGL["1.69寸 ST7789 渲染引擎<br/>12态透明 Live2D 动图 (PSRAM)"]
            MCP["MCP 工具总线 (6个 Rover 工具)<br/>chassis.move / perform / calibrate / ota"]
            Touch["GPIO 7 电容触摸防误触守护<br/>(内部下拉 + 120ms 消抖)"]
        end

        subgraph MotionLayer["硬实时运动内核 (RoverChassis)"]
            Seq["50Hz FreeRTOS 动作调度器<br/>120ms 软启动斜坡 + 死人开关自动停车"]
            Cal["NVS 轮向/微调/限速校准<br/>(namespace: rover)"]
            I2C["I2C0 总线驱动 (GPIO 1/2 @ 400kHz)<br/>PCA9685 + 二期传感器自动探测"]
        end

        subgraph OtaLayer["三通道零变砖 OTA 引擎 (RoverOtaServer + Ota)"]
            HttpSrv["板载 HTTP 控制台 (Port 80)<br/>/api/ota /api/ota_url /api/ota_check /api/ota_assets_url"]
            SlotMgr["双槽位切换 + 回滚守卫<br/>ota_0 ↔ ota_1 + esp_ota_mark_app_valid"]
        end
    end

    subgraph Hardware["物理执行与感知层"]
        PCA["蓝板 PCA9685 (0x40)<br/>CH0..CH3 1000Hz PWM"]
        V318["红板 V318 H桥驱动<br/>STBY=3.3V, VM=5V"]
        Motors["双 N20 减速电机<br/>AO1/AO2 (左) · BO1/BO2 (右)"]
        AudioLCD["INMP441 麦克风 · MAX98357A 功放<br/>ST7789 1.69寸屏幕"]
        Phase2["二期 I2C 扩展预留<br/>VL53L0X (0x29) · AHT20 (0x38) · MPU6050 (0x68)"]
    end

    WebUI --> HttpSrv
    CLI --> HttpSrv
    CLI --> Server
    Server <--> Voice
    Server <--> SlotMgr
    Voice <--> MCP
    MCP --> Seq
    MCP --> SlotMgr
    Touch --> Seq
    Touch --> LVGL
    HttpSrv --> Seq
    HttpSrv --> SlotMgr
    Seq --> Cal
    Seq --> I2C
    I2C --> PCA
    I2C -.-> Phase2
    PCA --> V318
    V318 --> Motors
    Voice --> AudioLCD
    LVGL --> AudioLCD
```

---

## 2. 硬件接线与实机自检对照表

所有引脚严格对齐你的实拍接线表，并在 [config.h](file:///C:/Users/HCLG/Projects/xiaozhi-esp32/main/boards/bread-compact-wifi-lcd/config.h) 中固化定义：

| 子系统 | ESP32-S3 引脚 | 外设引脚 / 地址 | 实机验证状态 |
| :--- | :--- | :--- | :--- |
| **I2C0 动力与感知总线** | `GPIO 1` (SDA) / `GPIO 2` (SCL) | 蓝板 `PCA9685` (`0x40`) | **已在线验证** (`1000 Hz`, `prescale=5`) |
| **左轮 N20 驱动** | PCA9685 `CH0` / `CH1` | 红板 V318 `AIN1` / `AIN2` ➔ `AO1/AO2` | 12-bit PWM + 软启动 + 主动刹车就绪 |
| **右轮 N20 驱动** | PCA9685 `CH2` / `CH3` | 红板 V318 `BIN1` / `BIN2` ➔ `BO1/BO2` | 12-bit PWM + 软启动 + 主动刹车就绪 |
| **麦克风 (INMP441)** | `GPIO 4` (SD) / `5` (SCK) / `6` (WS) | `VDD=3.3V`, `GND & L/R=GND` | 16kHz AFE + MultiNet 唤醒正常 |
| **功放 (MAX98357A)** | `GPIO 15` (DIN) / `16` (BCLK) / `17` (LRC) | `VIN=5V`, `GND & GAIN=GND` | 24kHz Simplex 无损输出正常 |
| **1.69" IPS 屏幕** | `GPIO 10`(CS)/`11`(MOSI)/`12`(CLK)/`13`(DC)/`14`(RES) | ST7789 240×280, `VCC & BLK=3.3V` | LVGL PSRAM 池 + 12 态动图正常 |
| **电容触摸（选配）** | `GPIO 7` | TTP223 信号脚（高电平有效） | 已启用内部下拉防悬空误触（摸头触发撒娇+扭动） |
| **二期传感器预留** | 复用 `I2C0` (`GPIO 1/2`) | `VL53L0X (0x29)` / `AHT20 (0x38)` / `MPU6050 (0x68)` | 开机及 `/api/probe` 自动探测并热启用 |

> [!IMPORTANT]
> **供电安全规范**
> - **接 USB 线调试/有线烧录时**：保持电池总开关**关闭**（1N5819 肖特基二极管防倒灌保护主板与电脑 USB 口）。
> - **测试车轮运动时**：打开电池总开关为左条 `5V` 轨（V318 `VM`）供电；如果开着 USB 插电测试，也可正常打开电池总开关（1N5819 已隔离 `5V` 轨），但建议拔掉 USB 后走纯无线远程 OTA + 网页遥控体验最佳。

---

## 3. 16MB 双分区零变砖远程更新系统（OTA）

### 3.1 Flash 分区布局与防变砖回滚机制

| 分区名 | 起始地址 | 容量 | 职责与保护策略 |
| :--- | :--- | :--- | :--- |
| `bootloader` | `0x000000` | 32 KB | ESP-IDF v6.1 引导程序（已开启 `CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=y`） |
| `nvs` | `0x009000` | 16 KB | 保存 Wi-Fi、OTA 地址、彼岸轮向校准 (`rover`)、主题设置 |
| `otadata` | `0x00D000` | 8 KB | 记录当前激活槽位（`ota_0` 或 `ota_1`）及 `PENDING_VERIFY` 状态 |
| `ota_0` | `0x020000` | **4032 KB** | 当前运行内核槽位（`v3.0.0` 仅占 2.6 MB，剩余 36%） |
| `ota_1` | `0x410000` | **4032 KB** | 下一次远程更新自动写入的备用槽位，**互不覆盖** |
| `assets` | `0x800000` | **8192 KB** | 12 态 Live2D 透明 GIF + 离线语音唤醒模型（支持独立远程更新） |

**零变砖安全链：**
1. 任何远程 OTA 写入前，内核**自动调用 `RoverChassis::EmergencyStop()` 急停电机并关闭音频 DMA**，防止刷 Flash 期间车体失控或总线抢占。
2. 新固件只写入**非运行槽位**（当前在 `ota_0` 就写 `ota_1`，下次在 `ota_1` 就写 `ota_0`），完整通过 SHA256 与镜像头校验后才切换启动指针。
3. 新内核首次启动后，必须成功连上 Wi-Fi 并完成启动自检才会调用 `esp_ota_mark_app_valid_cancel_rollback()`；**如果新固件崩溃、死循环或无法启动，Bootloader 自动回滚到上一个完好版本**。

### 3.2 三种远程更新方式（以后无需再插 USB 线！）

#### 方式一：浏览器直传 `.bin` 远程刷写（最快，零依赖）
1. 手机或电脑浏览器打开 **`http://192.168.1.144/`**。
2. 在底部「📡 远程 OTA 更新系统」卡片中点击选择编译好的 `xiaozhi.bin`。
3. 点击 **「🚀 浏览器直传内核 .bin 远程烧录」**，屏幕实时显示百分比进度，完成后自动重启进入新槽位。

也可在电脑终端使用一键脚本 [deploy_rover_ota.py](file:///C:/Users/HCLG/Projects/deploy_rover_ota.py)：
```powershell
# 查看机器人在线状态、版本、槽位与 PCA9685 遥测
C:\Users\HCLG\Projects\xiaozhi-server\.venv\Scripts\python.exe C:\Users\HCLG\Projects\deploy_rover_ota.py --mode status

# 直接将新内核无线推送到机器人（无需 USB 线）
C:\Users\HCLG\Projects\xiaozhi-server\.venv\Scripts\python.exe C:\Users\HCLG\Projects\deploy_rover_ota.py --mode push --bin C:\Users\HCLG\Projects\bian_rover_v3.0.1.bin
```

#### 方式二：服务端版本化发布 + 语音/开机自动拉取（正式发版）
服务端 [ota_handler.py](file:///C:/Users/HCLG/Projects/xiaozhi-server/core/api/ota_handler.py) 已修复 WSL 内网 IP 泄漏问题，优先使用 `server.vision_explain` / 请求主机地址拼装可直达下载链接。

```powershell
# 发布 v3.0.1 到 xiaozhi-server/data/bin/ 并立即通知机器人拉取升级
C:\Users\HCLG\Projects\xiaozhi-server\.venv\Scripts\python.exe C:\Users\HCLG\Projects\deploy_rover_ota.py --mode server --version 3.0.1 --bin C:\Users\HCLG\Projects\bian_rover_v3.0.1.bin
```
- **开机自动升级**：机器人每次开机都会向 `http://192.168.1.6:8003/xiaozhi/ota/` 检查是否有更高版本，有则自动下载升级。
- **语音触发升级**：直接对她说 **「你好彼岸，检查一下系统更新」**，AI 会调用 `self.system.check_ota_update` 工具完成无线升级。

#### 方式三：远程单独更新 12 态 Live2D 表情资源包（`assets` 分区）
以后微调彼岸的动图表情包时，同样不用插 USB 线：
```powershell
C:\Users\HCLG\Projects\xiaozhi-server\.venv\Scripts\python.exe C:\Users\HCLG\Projects\deploy_rover_ota.py --mode assets --bin C:\Users\HCLG\Projects\custom_assets.bin
```
或在网页控制台填入 `custom_assets.bin` 的 HTTP URL 并点击 **「URL 远程更新动图资源」**。

---

## 4. 运动控制内核与语音/网页指令速查

### 4.1 动力保护特性（[rover_chassis.cc](file:///C:/Users/HCLG/Projects/xiaozhi-esp32/main/boards/bread-compact-wifi-lcd/rover_chassis.cc)）
- **120 ms 软启动斜坡**：以 50 Hz 周期平滑爬坡 PWM，抑制 N20 电机瞬时堵转浪涌电流，避免拖垮 `5V` 升压板导致 ESP32 重启。
- **死人开关自动停车**：每条运动指令必带 `duration_ms` 超时（默认 600–700 ms，上限 4–10 s），断网或语音中断时自动平稳停车。
- **软件轮向反转校准（免拆线！）**：若实测左轮或右轮方向接反，**无需拆焊或倒插 V318 的 AO1/AO2/BO1/BO2**——直接在网页控制台勾选「左轮反转 / 右轮反转」点击「保存校准 (NVS)」，永久生效。

### 4.2 语音控制（AI 自动调用的 6 个 MCP 工具）

| MCP 工具名 | 功能说明 | 示例语音指令 |
| :--- | :--- | :--- |
| `self.chassis.move` | 前进/后退/左转/右转/急停，支持速度与时长 | “往前走一点”、“向左转”、“停下” |
| `self.chassis.perform` | 表情 + 车身联动编排动作：`wiggle` / `spin_happy` / `nod` / `patrol` / `shy_retreat` | “撒娇扭一扭”、“开心转个圈”、“在桌上巡逻一下” |
| `self.chassis.calibrate` | 持久化校准轮向反转与最大桌面限速 | “把左轮方向反过来” |
| `self.chassis.get_status` | 重扫 I2C 总线并返回底盘与传感器遥测 | “检查一下你的硬件状态” |
| `self.system.check_ota_update` | 立即向服务端检查并执行无线 OTA 升级 | “检查一下有没有系统更新” |
| `self.system.get_kernel_info` | 查询版本号、当前/备用 OTA 分区槽位与控制台地址 | “你现在是什么版本 / 你的 IP 是多少” |

---

## 5. 关键源码与交付文件索引

- **硬件引脚配置**：[config.h](file:///C:/Users/HCLG/Projects/xiaozhi-esp32/main/boards/bread-compact-wifi-lcd/config.h)
- **底盘运动引擎**：[rover_chassis.h](file:///C:/Users/HCLG/Projects/xiaozhi-esp32/main/boards/bread-compact-wifi-lcd/rover_chassis.h) · [rover_chassis.cc](file:///C:/Users/HCLG/Projects/xiaozhi-esp32/main/boards/bread-compact-wifi-lcd/rover_chassis.cc)
- **板载 Web 控制台与三通道 OTA**：[rover_ota_server.h](file:///C:/Users/HCLG/Projects/xiaozhi-esp32/main/boards/bread-compact-wifi-lcd/rover_ota_server.h) · [rover_ota_server.cc](file:///C:/Users/HCLG/Projects/xiaozhi-esp32/main/boards/bread-compact-wifi-lcd/rover_ota_server.cc)
- **板级集成与 MCP 注册**：[compact_wifi_board_lcd.cc](file:///C:/Users/HCLG/Projects/xiaozhi-esp32/main/boards/bread-compact-wifi-lcd/compact_wifi_board_lcd.cc)
- **服务端 OTA 修复与具身提示词**：[ota_handler.py](file:///C:/Users/HCLG/Projects/xiaozhi-server/core/api/ota_handler.py) · [.config.yaml](file:///C:/Users/HCLG/Projects/xiaozhi-server/data/.config.yaml)
- **一键无线部署工具与固件包**：[deploy_rover_ota.py](file:///C:/Users/HCLG/Projects/deploy_rover_ota.py) · [bian_rover_v3.0.0.bin](file:///C:/Users/HCLG/Projects/bian_rover_v3.0.0.bin)
