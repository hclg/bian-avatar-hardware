/**
 * 02_touch_sensor: GPIO 7 摸头电容感应与灵敏度基线测试
 * 
 * 硬件引脚：
 *  - 触摸引脚: ESP32-S3 GPIO 7 (J1 Pin 07)
 *  - 交互方式: 将一根公对公杜邦线插在 GPIO 7 上，手指触碰杜邦线裸露金属端
 */

#include <Arduino.h>

#define PIN_TOUCH 7

uint32_t g_baseline = 0;
unsigned long lastPrint = 0;

void setup() {
    Serial.begin(115200);
    delay(1000);

    Serial.println("\n==========================================");
    Serial.println("  02_touch_sensor: GPIO 7 电容触摸感应测试");
    Serial.println("==========================================");
    Serial.println("请保持手指离开 GPIO 7 杜邦线，正在校准静态基线...");

    uint64_t sum = 0;
    const int CALIB_COUNT = 30;
    for (int i = 0; i < CALIB_COUNT; i++) {
        sum += touchRead(PIN_TOUCH);
        delay(20);
    }
    g_baseline = sum / CALIB_COUNT;

    Serial.printf(">>> 基线校准完成! 静态基线值: %u\n", g_baseline);
    Serial.println("现在请用手指触摸/捏住 GPIO 7 杜邦线铜芯测试触发响应！\n");
}

void loop() {
    uint32_t val = touchRead(PIN_TOUCH);
    int32_t diff = (int32_t)val - (int32_t)g_baseline;

    // 判定阈值：读数绝对值偏移超过 3000 或 相对基线升高 20%
    bool isTouched = (abs(diff) > 3000) || (val > g_baseline * 1.20f);

    if (millis() - lastPrint >= 100) {
        lastPrint = millis();

        // 串口绘图器友好输出 (可在 Arduino IDE 工具 -> 串口绘图器 中实时看曲线)
        // 格式: 读数, 基线, 状态(触摸时跳为50000)
        Serial.printf("TouchValue:%u, Baseline:%u, Touched:%d\n", 
                      val, g_baseline, isTouched ? 50000 : 0);

        if (isTouched) {
            Serial.printf("  💆 [检测到摸头!] 读数: %u | 基线: %u | 偏移量: %+d\n", 
                          val, g_baseline, diff);
        }
    }

    delay(10);
}
