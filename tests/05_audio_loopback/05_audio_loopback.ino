/**
 * 05_audio_loopback: 带【智能静音门限 (Noise Gate) + 柔和降音】的防啸叫耳返
 * 
 * 优化点：
 *  1. 彻底防自激啸叫：环境音低于门限时直接输出静音 (0)，杜绝空气反馈自激刺耳尖叫！
 *  2. 降低音量：大幅调低直通增益 (降为原来的 1/4)，声音温和清晰不刺耳。
 *  3. 平时完全静音，只有你靠近麦克风明显发声时才清晰回放。
 */

#include <Arduino.h>
#include <ESP_I2S.h>

#define PIN_MIC_SD    4
#define PIN_MIC_SCK   5
#define PIN_MIC_WS    6

#define PIN_SPK_DIN   15
#define PIN_SPK_BCLK  16
#define PIN_SPK_LRC   17

#define SAMPLE_RATE   16000
#define CHUNK_SAMPLES 128

// 噪音门限：低于此值判定为环境底噪或空气微小串扰，强制输出静音
#define NOISE_GATE_THRESHOLD 2500

I2SClass i2s_mic(I2S_NUM_0);
I2SClass i2s_spk(I2S_NUM_1);

int32_t rxBuffer[CHUNK_SAMPLES];
int16_t txBuffer[CHUNK_SAMPLES];

unsigned long lastStatsTime = 0;
int maxPeakInPeriod = 0;

void setup() {
    Serial.begin(115200);
    delay(500);

    Serial.println("\n==========================================");
    Serial.println(" 05_audio_loopback: 柔和防啸叫耳返 (静音门限版)");
    Serial.println("==========================================");

    i2s_mic.setPins(PIN_MIC_SCK, PIN_MIC_WS, -1, PIN_MIC_SD);
    i2s_mic.begin(I2S_MODE_STD, SAMPLE_RATE, I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_MONO, I2S_STD_SLOT_LEFT);

    i2s_spk.setPins(PIN_SPK_BCLK, PIN_SPK_LRC, PIN_SPK_DIN, -1);
    i2s_spk.begin(I2S_MODE_STD, SAMPLE_RATE, I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_MONO);

    Serial.println(">>> 柔和耳返已开启：平时保持纯净静音，对麦克风说话才轻声回响。");
}

void loop() {
    size_t bytesRead = i2s_mic.readBytes((char*)rxBuffer, sizeof(rxBuffer));
    if (bytesRead > 0) {
        int samples = bytesRead / sizeof(int32_t);
        int chunkPeak = 0;

        // 1. 扫描当前帧峰值
        for (int i = 0; i < samples; i++) {
            int32_t sample = abs(rxBuffer[i] >> 14);
            if (sample > chunkPeak) chunkPeak = sample;
        }

        if (chunkPeak > maxPeakInPeriod) maxPeakInPeriod = chunkPeak;

        // 2. 智能门限裁决：如果整帧峰值低于门限，直接全帧填 0 静音，彻底斩断正反馈循环
        if (chunkPeak < NOISE_GATE_THRESHOLD) {
            memset(txBuffer, 0, samples * sizeof(int16_t));
        } else {
            // 说话时开启温和输出：衰减为 1/4 音量，饱满柔和，不刺耳
            for (int i = 0; i < samples; i++) {
                int32_t s = rxBuffer[i] >> 14;
                txBuffer[i] = (int16_t)(s / 4);
            }
        }

        i2s_spk.write((const uint8_t*)txBuffer, samples * sizeof(int16_t));
    }

    if (millis() - lastStatsTime >= 400) {
        lastStatsTime = millis();
        if (maxPeakInPeriod >= NOISE_GATE_THRESHOLD) {
            Serial.printf("🗣️ [说话中] 声级: %5d (已柔和播出)\n", maxPeakInPeriod);
        }
        maxPeakInPeriod = 0;
    }
}
