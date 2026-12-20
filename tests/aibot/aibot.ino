/**
 * 彼岸 · 赋身实体 (Avatar Genesis) 第一阶段视听双联动点火固件
 * 引脚映射: 全量纯左侧 J1 引脚 (零冲突防呆)
 *  - 1.69寸彩屏: GPIO 10(CS), 11(SDA), 12(SCL), 13(DC), 14(RES)
 *  - INMP441麦克: GPIO 4(SD), 5(SCK), 6(WS)
 */

#include <Arduino.h>
#include <SPI.h>
#include <TFT_eSPI.h>
#include <driver/i2s.h>

// ====== 1. 硬件引脚定义 (纯左侧) ======
#define I2S_MIC_SD    4
#define I2S_MIC_SCK   5
#define I2S_MIC_WS    6

TFT_eSPI tft = TFT_eSPI();

// ====== 2. 屏幕拟人眼波绘制 ======
void drawEye(int cx, int cy, int w, int h, bool isAlert, bool isLeft) {
    uint16_t cyanColor = tft.color565(56, 189, 248);  // 彼岸海青色
    uint16_t alertColor = tft.color565(251, 191, 36); // 好奇金黄色

    if (!isAlert) {
        // 平静温柔圆弧眼
        tft.fillRoundRect(cx - w/2, cy - h/2, w, h, w/2, cyanColor);
        tft.fillCircle(cx + (isLeft ? -4 : 4), cy - h/4, 3, TFT_WHITE);
    } else {
        // 听到声音警觉/好奇圆眼
        tft.fillCircle(cx, cy, w/2 + 3, alertColor);
        tft.fillCircle(cx, cy, 4, TFT_BLACK); // 黑色瞳孔
    }
}

void renderFace(bool isAlert) {
    tft.fillScreen(TFT_BLACK);
    int eyeY = 135;
    int leftEyeX = 70;
    int rightEyeX = 170;
    int eyeWidth = 36;
    int eyeHeight = 54;

    drawEye(leftEyeX, eyeY, eyeWidth, eyeHeight, isAlert, true);
    drawEye(rightEyeX, eyeY, eyeWidth, eyeHeight, isAlert, false);
}

void blink() {
    tft.fillScreen(TFT_BLACK);
    tft.drawFastHLine(52, 135, 36, tft.color565(56, 189, 248));
    tft.drawFastHLine(152, 135, 36, tft.color565(56, 189, 248));
    delay(100);
    renderFace(false);
}

// ====== 3. INMP441 I2S 数字麦克风初始化 ======
void initI2SMic() {
    i2s_config_t i2s_config = {
        .mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX),
        .sample_rate = 16000,
        .bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT,
        .channel_format = I2S_CHANNEL_FMT_ONLY_LEFT,
        .communication_format = I2S_COMM_FORMAT_STAND_I2S,
        .intr_alloc_flags = ESP_INTR_FLAG_LEVEL1,
        .dma_buf_count = 4,
        .dma_buf_len = 64,
        .use_apll = false
    };

    i2s_pin_config_t pin_config = {
        .bck_io_num = I2S_MIC_SCK,
        .ws_io_num = I2S_MIC_WS,
        .data_out_num = I2S_PIN_NO_CHANGE,
        .data_in_num = I2S_MIC_SD
    };

    i2s_driver_install(I2S_NUM_0, &i2s_config, 0, NULL);
    i2s_set_pin(I2S_NUM_0, &pin_config);
    Serial.println("[BiAn] INMP441 数字麦克风驱动就绪！");
}

// 读取音量分贝能量
int readAudioPeak() {
    int32_t sampleBuffer[64];
    size_t bytesRead = 0;
    i2s_read(I2S_NUM_0, (char*)sampleBuffer, sizeof(sampleBuffer), &bytesRead, portMAX_DELAY);
    
    int maxVal = 0;
    int samples = bytesRead / 4;
    for (int i = 0; i < samples; i++) {
        int val = abs(sampleBuffer[i] >> 16);
        if (val > maxVal) maxVal = val;
    }
    return maxVal;
}

void setup() {
    Serial.begin(115200);
    delay(500);
    Serial.println("\n🌊 彼岸 · 赋身实体点火启动！");

    // 初始化屏幕
    tft.init();
    tft.setRotation(0);
    tft.fillScreen(TFT_BLACK);
    renderFace(false);
    Serial.println("[BiAn] 屏幕点亮成功！黑晶面容已就绪！");

    // 初始化麦克风
    initI2SMic();
}

unsigned long lastBlink = 0;
bool isAlerting = false;
unsigned long alertStartTime = 0;

void loop() {
    // 实时检测声音分贝
    int peak = readAudioPeak();
    
    // 如果声音大于阈值（拍手、敲桌子、讲话）
    if (peak > 1500 && !isAlerting) {
        Serial.printf("⚡ 侦测到声音冲击: %d，彼岸好奇睁大双眼！\n", peak);
        isAlerting = true;
        alertStartTime = millis();
        renderFace(true); // 切换为好奇/警觉圆眼
    }

    // 声音平息后恢复平静眼
    if (isAlerting && (millis() - alertStartTime > 1500)) {
        isAlerting = false;
        renderFace(false);
    }

    // 平静状态下自然眨眼
    if (!isAlerting && (millis() - lastBlink > 3500)) {
        blink();
        lastBlink = millis();
    }

    delay(20);
}