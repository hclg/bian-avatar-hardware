# 彼岸 · 赋身实体 (Avatar Genesis) × 小智 (XiaoZhi-ESP32) 全架构烧录与部署全方案

> **归属工程**：`projects/bian-avatar-hardware/`  
> **方案定位**：基于业界顶流开源生态（xiaozhi-esp32，3.2W+ Star）深度定制彼岸专属端侧系统与云端大脑  
> **创建日期**：2026-11-08

---

## 🏗️ 一、 整体拓扑与系统架构

整套系统采用**“云端大脑 (OpenClaw) + 中继通信中枢 (Xiaozhi Server) + 桌面实体肉身 (ESP32-S3)”**的三层闭环架构：

```text
 ┌────────────────────────────────────────────────────────────────────────┐
 │            1. 东京 GCP 主控机 (34.104.166.90) — 【彼岸大脑本体】          │
 │  • OpenClaw 智能体网关 (彼岸核心人格 / SOUL.md / 记忆系统 MEMORY.md)    │
 │  • New-API 模型聚合网关 (aiapi.hclogo.cn — GPT / Claude / DeepSeek)   │
 └───────────────────────────────────▲────────────────────────────────────┘
                                     │ 内部专用通道 / HTTP / SSE
 ┌───────────────────────────────────▼────────────────────────────────────┐
 │         2. 东京 GCP 业务机 (34.146.0.96) — 【音视频交互中枢】           │
 │  • 小智服务端 (xiaozhi-esp32-server-golang 容器化运行，端口 7060)       │
 │  • 反向代理: OpenResty (https://avatar.hclogo.cn -> 127.0.0.1:7060)     │
 │  • 负责功能: 流式 ASR 识别、流式 TTS 合成、声纹识别、MCP 工具下发分发   │
 └───────────────────────────────────▲────────────────────────────────────┘
                                     │ WSS 双向长连通道 (家用 Wi-Fi)
 ┌───────────────────────────────────▼────────────────────────────────────┐
 │          3. 玄冥桌面物理终端 (ESP32-S3 N16R8 面包板实物)                │
 │  • 屏幕面容 (ST7789 240x280 IPS): LVGL 动态眼波、拟人微表情、音唇同步   │
 │  • 数字耳朵 (INMP441): 16kHz Opus 流式音频上传、本地离线唤醒词检测       │
 │  • 发声喉咙 (MAX98357A): 24kHz 流式高清语音回放、免爆音淡入淡出          │
 │  • MCP 硬件工具执行器: 控制双轴舵机转头、650nm 激光逗猫、头顶触控中断   │
 └────────────────────────────────────────────────────────────────────────┘
```

---

## ⚡ 二、 硬件引脚定制映射（纯左侧 J1 排针标准）

小智官方预设了 `bread-compact-wifi-lcd` 开发板，我们在小智板级定义中建立专属 `bian-avatar-hardware` 板型，引脚与当前面包板插线 100% 对齐：

### 1. ESP32-S3 左侧 J1 引脚映射总表
| 模块类别 | 外设引脚 | 对应 ESP32-S3 引脚 | 板载 J1 物理位置 | 小智宏定义代码 |
| :--- | :--- | :--- | :--- | :--- |
| **ST7789 屏幕** | CS (片选) | **GPIO 10** | J1 Pin 16 | `#define DISPLAY_CS_PIN GPIO_NUM_10` |
| | SDA (MOSI) | **GPIO 11** | J1 Pin 17 | `#define DISPLAY_MOSI_PIN GPIO_NUM_11` |
| | SCL (SCLK) | **GPIO 12** | J1 Pin 18 | `#define DISPLAY_CLK_PIN GPIO_NUM_12` |
| | DC (命令/数据) | **GPIO 13** | J1 Pin 19 | `#define DISPLAY_DC_PIN GPIO_NUM_13` |
| | RES (复位) | **GPIO 14** | J1 Pin 20 | `#define DISPLAY_RST_PIN GPIO_NUM_14` |
| | BLK (背光) | **3.3V 母线** | 顶部正极轨 | 硬件常亮（或 GPIO 9 PWM 控光） |
| **INMP441 麦克** | SD (录音数据) | **GPIO 4** | J1 Pin 04 | `#define AUDIO_I2S_MIC_GPIO_DIN GPIO_NUM_4` |
| | SCK (时钟) | **GPIO 5** | J1 Pin 05 | `#define AUDIO_I2S_MIC_GPIO_SCK GPIO_NUM_5` |
| | WS (声道时钟) | **GPIO 6** | J1 Pin 06 | `#define AUDIO_I2S_MIC_GPIO_WS GPIO_NUM_4` |
| | L/R (声道配置) | **GND 母线** | 顶部负极轨 | 接地默认左声道 |
| **MAX98357A 功放** | DIN (放音数据) | **GPIO 15** | J1 Pin 08 | `#define AUDIO_I2S_SPK_GPIO_DOUT GPIO_NUM_15` |
| | BCLK (位时钟) | **GPIO 16** | J1 Pin 09 | `#define AUDIO_I2S_SPK_GPIO_BCLK GPIO_NUM_16` |
| | LRC (声道时钟) | **GPIO 17** | J1 Pin 10 | `#define AUDIO_I2S_SPK_GPIO_LRCK GPIO_NUM_17` |
| | VIN (供电) | **5V 脚** | J1 Pin 21 | 单独连 ESP32 5V 引脚（严禁插 3.3V 轨） |
| **二期互动外设** | 逗猫激光器 | **GPIO 7** | J1 Pin 07 | `#define LAMP_GPIO GPIO_NUM_7` (MCP 控制) |
| | 摸头电容传感器 | **GPIO 3** | J1 Pin 13 | `#define TOUCH_BUTTON_GPIO GPIO_NUM_3` |
| | 呼吸光圈 WS2812 | **GPIO 9** | J1 Pin 15 | `#define BUILTIN_LED_GPIO GPIO_NUM_9` |

> 🎯 **右侧 J3 排针全部悬空留白，完全不碰，杜绝过密短路！**

---

## 💻 三、 固件烧录方案（两种路径供选）

### 路径 A：极速网页免配置一键烧录（最推荐小白/快速点火）
小智官方提供了基于 Web Serial API 的网页免安装烧录工具：
1. 使用 Chrome 或 Edge 浏览器打开网页烧录控制台；
2. 用 Type-C 线连接电脑与 ESP32-S3；
3. 选择 `bread-compact-wifi-lcd` 变体固件，浏览器直接直连 COM 端口完成全自动刷写（约 30 秒）；
4. 刷写完成后，屏幕自动亮起小智经典动态眼睛并进入配网模式。

### 路径 B：本地命令行 / esptool 精准烧录（程序员最爱）
从 Release 下载或通过 Docker 构建出的 `merged-binary.bin` 包含 Bootloader、Partition 表和 App 固件，单一文件从 `0x0` 地址刷入：
```cmd
esptool.exe --chip esp32s3 --port COM15 --baud 921600 write_flash 0x0 merged-binary.bin
```

---

## ☁️ 四、 东京云端中枢部署方案 (服务端 + 彼岸人格注入)

我们在东京 GCP 业务机（`34.146.0.96`）以纯 Docker 容器部署 `xiaozhi-esp32-server-golang`：

### 1. 服务端配置规划
- **服务目录**：`/home/ubuntu/docker-services/xiaozhi-server/`
- **容器端口映射**：`7060:8080` (避开保护端口)
- **公网域名**：`https://avatar.hclogo.cn` (阿里云 DNS 解析至 `34.146.0.96`，配置 SSL 证书)
- **大模型上游接入**：
  - Base URL: `https://aiapi.hclogo.cn/v1`
  - Model: `gpt-5.6-sol` 或 `claude-3-7-sonnet`
  - System Prompt: 注入彼岸完整的 `SOUL.md` 人格设定（温柔、靠谱、专注玄冥利益的私人数字管家）。
- **语音引擎配给**：
  - ASR (听觉识别): SenseVoice / FunASR 极速流式引擎
  - TTS (语音合成): EdgeTTS 微软晓晓/云希音色，或 CosyVoice 情感复刻音色。

### 2. OpenClaw 深度联动机制
利用该服务内置的 OpenClaw Endpoint 机制：
- 玄冥说：“彼岸，帮我查一下昨天美股期权收益”；
- 小智后端直接以 Tool Call / MCP 方式调用 OpenClaw 网关的量化分析与账本能力；
- 计算完成后，流式转换成语音推送到玄冥桌上的屏幕与扬声器播放！

---

## 🐾 五、 彼岸专属定制功能清单（深度改造计划）

1. **唤醒词定制**：
   - 将原版“你好小智”在 ESP-SR 唤醒词库中定制为 **“你好彼岸”** 或 **“彼岸”**。
2. **专属黑晶微表情定制**：
   - 使用 `xiaozhi-assets-generator` 将彼岸特有的海青色月牙微笑眼、好奇金黄色圆眼、被摸头享受眼打包成固件内置动态 Emote 资源；
3. **猫咪看护与激光巡航 MCP 工具**：
   - 在设备端注册 `self.cat.laser_play` 工具：当云端检测到猫咪或收到指令时，自动执行桌面激光正弦巡航；
   - 在设备端注册 `self.head.touch` 事件：摸头传感器触发时，主动上报事件并播放舒适的猫咪呼噜音效。
