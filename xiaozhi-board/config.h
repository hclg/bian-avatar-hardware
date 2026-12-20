#ifndef _BOARD_CONFIG_H_
#define _BOARD_CONFIG_H_

#include <driver/gpio.h>

// ====== 1. 音频采样率 ======
#define AUDIO_INPUT_SAMPLE_RATE  16000
#define AUDIO_OUTPUT_SAMPLE_RATE 24000

// 使用 Simplex 单工独立 I2S 架构 (录音与放音独立声道与时钟)
#define AUDIO_I2S_METHOD_SIMPLEX

#ifdef AUDIO_I2S_METHOD_SIMPLEX

// ====== 2. INMP441 全向数字麦克风 (I2S 输入，纯 J1 左侧) ======
#define AUDIO_I2S_MIC_GPIO_DIN  GPIO_NUM_4   // SD 数据
#define AUDIO_I2S_MIC_GPIO_SCK  GPIO_NUM_5   // SCK 采样时钟
#define AUDIO_I2S_MIC_GPIO_WS   GPIO_NUM_6   // WS 声道时钟

// ====== 3. MAX98357A D类数字功放 (I2S 输出，纯 J1 左侧) ======
#define AUDIO_I2S_SPK_GPIO_DOUT GPIO_NUM_15  // DIN 数据
#define AUDIO_I2S_SPK_GPIO_BCLK GPIO_NUM_16  // BCLK 位时钟
#define AUDIO_I2S_SPK_GPIO_LRCK GPIO_NUM_17  // LRC 声道时钟

#endif

// ====== 4. 触摸与红外空调遥控 (J1 左侧) ======
#define BOOT_BUTTON_GPIO        GPIO_NUM_0   // 板载 Boot 按钮
#define TOUCH_BUTTON_GPIO       GPIO_NUM_3   // TTP223 摸头电容感应 (J1 Pin 13)
#define IR_TX_GPIO              GPIO_NUM_7   // 红外发射管 (控空调/电视，VCC接5V)
#define IR_RX_GPIO              GPIO_NUM_9   // VS1838B 红外学习接收头 (3.3V)
#define BUILTIN_LED_GPIO        GPIO_NUM_NC  // V1.5/V2.0 取消外置灯带
#define VOLUME_UP_BUTTON_GPIO   GPIO_NUM_NC
#define VOLUME_DOWN_BUTTON_GPIO GPIO_NUM_NC

// ====== 5. 1.69寸 ST7789V 240x280 IPS 屏幕 (纯 J1 左侧) ======
#define DISPLAY_CS_PIN          GPIO_NUM_10  // CS 片选 (J1 Pin 16)
#define DISPLAY_MOSI_PIN        GPIO_NUM_11  // SDA 数据 (J1 Pin 17)
#define DISPLAY_CLK_PIN         GPIO_NUM_12  // SCL 时钟 (J1 Pin 18)
#define DISPLAY_DC_PIN          GPIO_NUM_13  // DC 命令/数据 (J1 Pin 19)
#define DISPLAY_RST_PIN         GPIO_NUM_14  // RES 复位 (J1 Pin 20)
#define DISPLAY_BACKLIGHT_PIN   GPIO_NUM_NC  // 背光接 3.3V 硬件常亮

// ====== 6. 1.69寸 ST7789 240x280 IPS 屏幕显示参数 ======
#define LCD_TYPE_ST7789_SERIAL
#define DISPLAY_WIDTH           240
#define DISPLAY_HEIGHT          280
#define DISPLAY_MIRROR_X        false
#define DISPLAY_MIRROR_Y        false
#define DISPLAY_SWAP_XY         false
#define DISPLAY_INVERT_COLOR    true         // IPS 屏必须开启颜色反转
#define DISPLAY_RGB_ORDER       LCD_RGB_ELEMENT_ORDER_RGB
#define DISPLAY_OFFSET_X        0
#define DISPLAY_OFFSET_Y        20           // 1.69寸屏标准 20 像素垂直偏移
#define DISPLAY_BACKLIGHT_OUTPUT_INVERT false
#define DISPLAY_SPI_MODE        0

// ====== 7. V1.5 / V2.0 移动底盘、感知与视觉协同 (右侧 J3) ======
// I2C 1拖4总线 (PCA9685 0x40 + VL53L0X 0x29 + MPU6050 0x68 + AHT20 0x38)
#define I2C_BUS_SDA_GPIO        GPIO_NUM_1
#define I2C_BUS_SCL_GPIO        GPIO_NUM_2

// 3路 TCRT5000 桌面防跌落传感器 (VCC 必须接 3.3V!)
#define CLIFF_FRONT_LEFT_GPIO   GPIO_NUM_38
#define CLIFF_FRONT_RIGHT_GPIO  GPIO_NUM_48
#define CLIFF_REAR_GPIO         GPIO_NUM_47

// UART1 串口连接额头 XIAO ESP32S3 Sense 视觉小板 (避开 43/44 UART0)
#define VISION_UART_TX_GPIO     GPIO_NUM_41
#define VISION_UART_RX_GPIO     GPIO_NUM_42

// PCA9685 16路 PWM 通道分配:
// CH0: 颈部偏航 | CH1: 右肩挥手 | CH2: 左肩托腮 | CH3: 左髋 | CH4: 右髋
// CH5~CH8: DRV8833 双轮驱动 (IN1~IN4), DRV8833 EEP 接 3.3V

#endif // _BOARD_CONFIG_H_
