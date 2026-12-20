/**
 * 03_mic_inmp441: INMP441 全向数字 MEMS 麦克风 I2S 拾音与动态声级测试
 * 
 * 硬件引脚 (纯左侧 J1)：
 *  - SD (Data):  GPIO 4 (J1 Pin 04)
 *  - SCK (Clock): GPIO 5 (J1 Pin 05)
 *  - WS (Word):   GPIO 6 (J1 Pin 06)
 *  - L/R:         接 GND (默认左声道采集)
 *  - VDD:         接 3.3V 母线 (严禁插 5V)
 *  - GND:         接 GND 负极母线
 */

#include <Arduino.h>
#include <ESP_I2S.h>

#define PIN_MIC_SD   4
#define PIN_MIC_SCK  5
#define PIN_MIC_WS   6

#define SAMPLE_RATE  16000
#define BUFFER_SIZE  128

I2SClass i2s_mic;
int32_t sampleBuffer[BUFFER_SIZE];
unsigned long lastLogTime = 0;

void printAsciiBar(int peak) {
    int bars = map(constrain(peak, 50, 4000), 50, 4000, 0, 30);
    Serial.print("声级: [");
    for (int i = 0; i < 30; i++) {
        if (i < bars) Serial.print("=");
        else Serial.print(" ");
    }
    Serial.printf("] 峰值: %4d\n", peak);
}

void setup() {
    Serial.begin(115200);
    delay(1000);

    Serial.println("\n==========================================");
    Serial.println("  03_mic_inmp441: 数字麦克风 I2S 拾音测试");
    Serial.println("==========================================");
    Serial.println("正在初始化 I2S 麦克风通道 (16kHz 32bit Mono)...");

    i2s_mic.setPins(PIN_MIC_SCK, PIN_MIC_WS, -1, PIN_MIC_SD);
    bool ok = i2s_mic.begin(I2S_MODE_STD, SAMPLE_RATE, I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_MONO, I2S_STD_SLOT_LEFT);

    if (ok) {
        Serial.println(">>> I2S 麦克风初始化成功！");
        Serial.println("💡 提示：在麦克风旁说话、吹气或拍手，观察声级变化。");
        Serial.println("💡 支持在 Arduino IDE 打开【工具】->【串口绘图器】查看波形！\n");
    } else {
        Serial.println("❌ 错误：I2S 麦克风初始化失败，请检查 SCK/WS/SD 引脚接线！");
    }
}

void loop() {
    size_t bytesRead = i2s_mic.readBytes((char*)sampleBuffer, sizeof(sampleBuffer));
    if (bytesRead > 0) {
        int samples = bytesRead / sizeof(int32_t);
        int maxPeak = 0;
        int64_t sumSq = 0;

        for (int i = 0; i < samples; i++) {
            // INMP441 输出为 24位数据高位对齐于 32位，取高 16 位运算绝对值
            int32_t val = abs(sampleBuffer[i] >> 14);
            if (val > maxPeak) maxPeak = val;
            sumSq += (int64_t)val * val;
        }

        int rms = (int)sqrt(sumSq / samples);

        // 每隔 80ms 刷新一次日志与可视化条
        if (millis() - lastLogTime >= 80) {
            lastLogTime = millis();
            // 串口绘图器格式
            Serial.printf("Peak:%d, RMS:%d\n", maxPeak, rms);

            if (maxPeak > 1500) {
                printAsciiBar(maxPeak);
                Serial.println("  ⚡ [捕捉到声响/拍手!]");
            }
        }
    }
    delay(5);
}
