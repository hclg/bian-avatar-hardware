/**
 * 04_speaker_max98357a: MAX98357A I2S 数字功放纯音与启动提示音发声测试
 * 
 * 硬件引脚 (纯左侧 J1)：
 *  - DIN (Data):  GPIO 15 (J1 Pin 08)
 *  - BCLK (Clock): GPIO 16 (J1 Pin 09)
 *  - LRC (Word):   GPIO 17 (J1 Pin 10)
 *  - VIN:          ESP32-S3 左侧 Pin 21 (5V 引脚！严禁接 3.3V，确保功率与纯净度)
 *  - GND:          GND 负极母线
 *  - GAIN:         接 GND (默认 9dB 增益)
 *  - SD_MODE:      接 3.3V 母线 (重要：拉高退出休眠模式，彻底使能功放输出)
 */

#include <Arduino.h>
#include <ESP_I2S.h>
#include <math.h>

#define PIN_SPK_DIN   15
#define PIN_SPK_BCLK  16
#define PIN_SPK_LRC   17

#define SAMPLE_RATE   16000
#define BUFFER_SAMPLES 256

I2SClass i2s_spk;
int16_t audioBuf[BUFFER_SAMPLES];

/**
 * 播放指定频率的正弦波声音（带前后平滑淡入淡出，彻底消除开关爆音）
 * @param freqHz 声音频率 (Hz)
 * @param durationMs 持续毫秒数
 * @param volume 振幅 (0 ~ 32767，建议 8000~15000)
 */
void playTone(float freqHz, int durationMs, int16_t volume) {
    int totalSamples = (SAMPLE_RATE * durationMs) / 1000;
    int fadeSamples = (SAMPLE_RATE * 15) / 1000; // 前后各 15ms 淡入淡出
    float phase = 0;
    float phaseInc = (2.0f * PI * freqHz) / SAMPLE_RATE;

    int samplesGenerated = 0;
    while (samplesGenerated < totalSamples) {
        int toGen = min(BUFFER_SAMPLES, totalSamples - samplesGenerated);
        for (int i = 0; i < toGen; i++) {
            float curVol = volume;
            int idx = samplesGenerated + i;

            // 淡入
            if (idx < fadeSamples) {
                curVol *= ((float)idx / fadeSamples);
            }
            // 淡出
            else if (idx > totalSamples - fadeSamples) {
                curVol *= ((float)(totalSamples - idx) / fadeSamples);
            }

            audioBuf[i] = (int16_t)(sin(phase) * curVol);
            phase += phaseInc;
            if (phase >= 2.0f * PI) phase -= 2.0f * PI;
        }

        i2s_spk.write((const uint8_t*)audioBuf, toGen * sizeof(int16_t));
        samplesGenerated += toGen;
    }

    // 播放完成后输出短暂静音缓冲，确保硬件 FIFO 清空
    memset(audioBuf, 0, sizeof(audioBuf));
    i2s_spk.write((const uint8_t*)audioBuf, sizeof(audioBuf));
}

void setup() {
    Serial.begin(115200);
    delay(1000);

    Serial.println("\n==========================================");
    Serial.println("  04_speaker_max98357a: I2S 功放发声测试");
    Serial.println("==========================================");
    Serial.println("正在初始化 MAX98357A I2S 输出通道 (16kHz 16bit Mono)...");

    i2s_spk.setPins(PIN_SPK_BCLK, PIN_SPK_LRC, PIN_SPK_DIN, -1);
    bool ok = i2s_spk.begin(I2S_MODE_STD, SAMPLE_RATE, I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_MONO);

    if (ok) {
        Serial.println(">>> I2S 功放初始化成功！");
        Serial.println("📢 即将开始循环播放测试音：");
        Serial.println("   1. 1000Hz 纯正正弦波 (持续 0.8秒)");
        Serial.println("   2. 彼岸启动灵动四和弦 (C5-E5-G5-C6)");
        Serial.println("若能清晰听到扬声器发声且无破音，说明功放与扬声器完全正常！\n");
    } else {
        Serial.println("❌ 错误：I2S 功放初始化失败，请检查引脚接线！");
    }
}

void loop() {
    // 1. 播放 1kHz 纯正正弦波 (音量适中: 9000)
    Serial.println("🎵 [发声] 1000Hz 标准测试纯音...");
    playTone(1000.0f, 800, 9000);
    delay(400);

    // 2. 播放启动灵动和弦: C5(523Hz), E5(659Hz), G5(784Hz), C6(1046Hz)
    Serial.println("✨ [发声] 彼岸启动治愈四和弦...");
    playTone(523.25f, 150, 10000); // Do
    delay(30);
    playTone(659.25f, 150, 10000); // Mi
    delay(30);
    playTone(783.99f, 150, 10000); // Sol
    delay(30);
    playTone(1046.50f, 350, 12000); // 高音 Do
    
    Serial.println("⏸️ 休息 3 秒后重复播放...\n");
    delay(3000);
}
