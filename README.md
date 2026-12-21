# 彼岸 · 赋身实体工程 (Avatar Genesis)

> [单仓语音网关与 Windows Hub](docs/BIAN_RUNTIME.md) 提供分端配置、离线回放和切换验收步骤。[分端交付与离线安装](docs/OPERATIONS.md) 是新入口。旧车仅提供直接刹车，不开放自动运动。

> **造物主工程 #001** —— 专为玄冥打造的桌面微型智能数字守护灵与伴侣实体终端。

> **开发与分支合入规范**：本项目所有研发严格遵循「从 `origin/main` 创建独立 `codex/<任务名>` 分支 ➔ 验证 ➔ 推送分支 ➔ 通过 PR 或合并提交合入 `main`」流程，禁止直接在 `main` 上开发或强推。详见 [AGENTS.md](./AGENTS.md)、[DEVELOPMENT_WORKFLOW.md](./DEVELOPMENT_WORKFLOW.md) 与新会话一键交接手册 [AI_SESSION_HANDOFF.md](./AI_SESSION_HANDOFF.md)。

---

## 🎯 项目定位与愿景

- **身位认知**：彼岸不是冷冰冰的 AI 音箱，而是具备物理实体的桌面管家、陪伴者与宠物看护终端；
- **设计哲学**：水滴蛋形流线曲面、无锐角安全触感、低重心不倒翁底座、与现代居家及原木桌面自然融合；
- **核心职能**：
  1. **日常陪伴与桌面交互**：双轴颈椎旋转（水平 180° / 俯仰 60°）、ST7789V 黑晶圆角彩屏微表情、WS2812 状态呼吸环；
  2. **智能视觉与猫咪看护**：OV2640 广角镜头识别猫咪与玄冥、下巴安全级 650nm 微型激光点主动逗猫互动；
  3. **低成本工程落地**：全套严选硬件 BOM 总价控制在 **¥85.70** 元内。

---

## 🔄 云端大脑与本地 PC 双端同步目录架构 (Sync Architecture)

为了实现云端大脑研发与本地 PC 硬件烧录的无缝协作，项目采用**双端同步映射机制**：

### 1. 云端主控中枢 (GCP 日本东京 34.104.166.90)
- **代码仓库根路径**：`/home/node/.openclaw/workspace/projects/bian-avatar-hardware/`
- **目录拓扑**：
  - `firmware/`：核心固件源码 (`main.cpp` / `platformio.ini`)
  - `models/`：3D 打印参数化源码 (`bian_avatar.scad`)
  - `docs/`：详细设计文档与接线速查手册
    - `PRD.md`（产品需求文档与养猫防护架构）
    - `CLOUD_SERVER_AND_OPENCLAW_ARCHITECTURE.md`（云端主控服务器与 OpenClaw 架构拓扑手册）
    - `3D_PRINTING_AND_MATERIALS.md`（4大分件与切片参数指南）
    - `BREADBOARD_PROTOTYPE_GUIDE.md`（纯左侧 J1 面包板接线指南）
    - `PC_FLASHING_AND_TEST_GUIDE.md`（本地环境配置与烧录手册）
  - `web-design/`：3D 交互工坊与看板源码（同步挂载至生产运行）
- **公网演示看板**：[https://demo.hclogo.cn](https://demo.hclogo.cn)

### 2. 玄冥本地开发 PC (Windows HCLG 节点)
- **本地项目总仓库**：`C:\Users\HCLG\Projects\bian-avatar-hardware\`
  - `firmware\firmware.ino`：核心融合固件
  - `tests\`：各模块独立单元测试集 (屏幕、触控、麦克风、功放、耳返、舵机)
  - `models\bian_avatar.scad`：OpenSCAD 3D 打印模型源文件
  - `docs\`：工程与架构设计手册
  - `README.md`：本地同步说明
- **🎯 实时烧录直通入口 (原生项目工作区)**：
  - **活动工作路径**：`C:\Users\HCLG\Projects\bian-avatar-hardware\`
  - **说明**：现已完全切换至项目自身根目录。支持在终端通过 `arduino-cli` 自动化秒级编译与烧录，无需依赖外部路径。
- **当前烧录环境配置**：
  - **开发板型号**：`ESP32S3 Dev Module` (或 `ESP32-S3 Dev Board`)
  - **端口**：`COM15 Serial Port (USB)`
  - **核心包版本**：`esp32 by Espressif Systems v3.3.12`
  - **Flash Size**：`16MB (128Mb)`
  - **PSRAM**：`OPI PSRAM` (8MB 八线加速)
  - **USB CDC On Boot**：`Enabled`

---

## ⚡ 纯左侧 J1 单排防呆接线对照表 (400孔面包板)

为解决面包板宽度过窄且仅有公对公杜邦线问题，全外设 **100% 接入 ESP32-S3 左侧 J1 排针**，右侧 J3 排针全部悬空不用：

| 模块名称 | 模块引脚 | ESP32-S3 左侧 J1 针脚 | 作用说明 |
| :--- | :--- | :--- | :--- |
| **ST7789 屏幕** | GND / VCC | 顶部蓝线(-) / 顶部红线(+) | 3.3V 供电 (**严禁接 5V**) |
| | SCL / SDA | **Pin 18 (GPIO 12) / Pin 17 (GPIO 11)** | SPI 时钟 (SCLK) / 数据 (MOSI) |
| | RES / DC | **Pin 20 (GPIO 14) / Pin 19 (GPIO 13)** | 复位 (RST) / 命令切换 |
| | CS / BLK | **Pin 16 (GPIO 10) / 顶部红线(+)** | 屏幕片选 / 背光常亮 |
| **INMP441 麦克风** | GND / VDD | 顶部蓝线(-) / 顶部红线(+) | 3.3V 供电 |
| | SD / SCK / WS | **Pin 4 (GPIO 4) / Pin 5 (GPIO 5) / Pin 6 (GPIO 6)** | I2S 录音数据流 / 时钟 / 声道选择 |
| | L/R | 顶部蓝线(-) | 接地默认左声道采样 |
| **MAX98357A 功放** | GND / VIN | 顶部蓝线(-) / **Pin 21 (5V)** | 独立 5V 供电 (保证音频饱满不失真) |
| | DIN / BCLK / LRC | **Pin 8 (GPIO 15) / Pin 9 (GPIO 16) / Pin 10 (GPIO 17)** | I2S 放音数据流 / 时钟 / 声道选择 |
| | GAIN / SD_MODE | 顶部蓝线(-) / 顶部红线(+) | 9dB 默认增益 / 接 3.3V 拉高使能 (彻底防休眠) |

---

## 🛒 核心硬件选型与装配清单 (BOM)

| 编号 | 模块部件 | 严选型号与精准规格 | 接口/协议 | 数量 | 参考单价 | 当前实物状态 |
| :--- | :--- | :--- | :--- | :---: | :---: | :--- |
| **01** | 主控板 | ESP32-S3-DevKitC-1 (N16R8, 8M PSRAM) | USB-C / WiFi | 1 套 | ¥26.80 | ✅ 已采购到货，点火跑通 |
| **02** | 黑晶面罩 | 1.69寸 ST7789V 240×280 IPS 圆角彩屏 | 4-line SPI | 1 块 | ¥13.50 | ✅ 已采购到货，点火跑通 |
| **03** | 拾音耳朵 | INMP441 全向数字 MEMS 麦克风 | I2S (Rx) | 1 个 | ¥4.50 | ✅ 已采购到货，联调中 |
| **04** | 发声声带 | MAX98357A I2S 功放板 | I2S (Tx) | 1 块 | ¥8.50 | ✅ 已采购到货，待接喇叭 |
| **05** | 试验基座 | 400孔面包板 (MB-102) + 杜邦线套件 | 物理插拔 | 1 组 | ¥6.00 | ✅ 已采购到货，实装完成 |
| **06** | 颈椎双轴云台 | MG90S 金属齿轮舵机 × 2 + 定制双轴支架 | PWM 50Hz | 1 套 | ¥18.80 | ⏳ 二期装机件 |
| **07** | 呼吸光环 | WS2812B 环形 RGB LED 灯板 (8位 / 32mm) | 1-Wire GPIO | 1 个 | ¥3.60 | ⏳ 二期装机件 |
| **08** | 逗猫互动源 | 650nm 5mW 微型点状红外激光管 (6mm) | GPIO 驱动 | 1 支 | ¥1.80 | ⏳ 二期装机件 |
| **合计** | — | **8 大核心组件完整套件** | — | — | **¥83.50** | **预算严格可控在百元内** |

---

## 🐾 养猫家庭物理级防护专项 (Pet-Proofing)

1. **不倒翁低重心 + 底部吸盘**：底座内嵌 90g 铸铁配重块，底面 4 个硅胶吸盘脚垫，猫爪猛扑拍打不翻；
2. **水滴蛋形流线无锐角**：全身曲面过度温润，彻底杜绝猫咪蹭脸蹭头时刮伤擦碰；
3. **连杆与线缆全密封内嵌**：舵机齿轮、摆臂和杜邦线完全收纳在内壳中，严防猫毛缠绕卷入或猫爪夹伤。
