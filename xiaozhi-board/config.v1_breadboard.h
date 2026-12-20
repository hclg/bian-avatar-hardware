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

// ====== 4. 外设交互与状态灯 (纯 J1 左侧) ======
#define BUILTIN_LED_GPIO        GPIO_NUM_9   // WS2812 呼吸灯环 (J1 Pin 15)
#define BOOT_BUTTON_GPIO        GPIO_NUM_0   // 板载 Boot 按钮
#define TOUCH_BUTTON_GPIO       GPIO_NUM_3   // TTP223 摸头电容感应 (J1 Pin 13)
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

// ====== 7. 二期 MCP 物联网工具控制引脚 ======
#define LAMP_GPIO               GPIO_NUM_7   // 下巴 650nm 激光逗猫器 (J1 Pin 07)
#define PIN_SERVO_YAW           GPIO_NUM_18  // 水平旋转舵机 (J1 Pin 11)
#define PIN_SERVO_PITCH         GPIO_NUM_8   // 俯仰上下舵机 (J1 Pin 12)

#endif // _BOARD_CONFIG_H_
