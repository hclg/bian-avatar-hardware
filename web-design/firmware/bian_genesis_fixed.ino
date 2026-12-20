/**
 * 彼岸 · 赋身实体 (Avatar Genesis) — 视+听+触 三感融合全功能固件
 * 硬件：ESP32-S3 N16R8 (全纯左侧 J1 引脚)
 *  - 屏幕: CS=10, SDA=11, SCL=12, DC=13, RES=14
 *  - 麦克: SD=4, SCK=5, WS=6
 *  - 触控: GPIO 7 (插一根悬空杜邦线即可)
 */

#include <Arduino.h>
#include <SPI.h>
#include <ESP_I2S.h>

#define TFT_CS      10
#define TFT_MOSI    11
#define TFT_SCLK    12
#define TFT_DC      13
#define TFT_RST     14

#define PIN_MIC_SD   4
#define PIN_MIC_SCK  5
#define PIN_MIC_WS   6

#define PIN_TOUCH    7   // 左侧 Pin 07：电容触控神经引脚

#define SCREEN_W    240
#define SCREEN_H    280
#define ROW_OFFSET  20

I2SClass i2s_mic;

// 原生高速 SPI 刷屏
void writeCmd(uint8_t cmd) {
    digitalWrite(TFT_DC, LOW);
    digitalWrite(TFT_CS, LOW);
    SPI.transfer(cmd);
    digitalWrite(TFT_CS, HIGH);
}

void writeData(uint8_t data) {
    digitalWrite(TFT_DC, HIGH);
    digitalWrite(TFT_CS, LOW);
    SPI.transfer(data);
    digitalWrite(TFT_CS, HIGH);
}

void setAddrWindow(uint16_t x0, uint16_t y0, uint16_t x1, uint16_t y1) {
    writeCmd(0x2A);
    writeData(x0 >> 8); writeData(x0 & 0xFF);
    writeData(x1 >> 8); writeData(x1 & 0xFF);
    writeCmd(0x2B);
    writeData((y0 + ROW_OFFSET) >> 8); writeData((y0 + ROW_OFFSET) & 0xFF);
    writeData((y1 + ROW_OFFSET) >> 8); writeData((y1 + ROW_OFFSET) & 0xFF);
    writeCmd(0x2C);
}

void fillRect(int x, int y, int w, int h, uint16_t color) {
    if (x >= SCREEN_W || y >= SCREEN_H) return;
    if (x + w > SCREEN_W) w = SCREEN_W - x;
    if (y + h > SCREEN_H) h = SCREEN_H - y;

    setAddrWindow(x, y, x + w - 1, y + h - 1);
    digitalWrite(TFT_DC, HIGH);
    digitalWrite(TFT_CS, LOW);
    uint8_t hi = color >> 8;
    uint8_t lo = color & 0xFF;
    for (int i = 0; i < w * h; i++) {
        SPI.transfer(hi);
        SPI.transfer(lo);
    }
    digitalWrite(TFT_CS, HIGH);
}

// 绘制单只月牙微笑眼 (治愈 ^_^ 曲线)
void drawSmilingEye(int startX, int startY, uint16_t color) {
    for (int x = 0; x < 45; x++) {
        int dx = x - 22;
        int y = startY + (int)(0.06f * dx * dx);
        fillRect(startX + x, y, 1, 8, color);
    }
}

// 绘制三大神态 (0=待命眨眼, 1=好奇睁大, 2=摸头眯眯眼)
void drawEyes(int mode) {
    fillRect(45, 55, 155, 75, 0x0000); // 局部擦除眼睛区域

    if (mode == 2) {
        // 【模式 2：被摸头享受】粉红治愈笑眼
        uint16_t pink = 0xFBE0;
        drawSmilingEye(50, 75, pink);
        drawSmilingEye(145, 75, pink);
    } else if (mode == 1) {
        // 【模式 1：声音惊动】金黄好奇大圆眼
        uint16_t gold = 0xFDE0;
        fillRect(50, 60, 45, 55, gold);
        fillRect(145, 60, 45, 55, gold);
        fillRect(66, 80, 14, 16, 0x0000);
        fillRect(161, 80, 14, 16, 0x0000);
    } else {
        // 【模式 0：平时待命】海青色温柔圆眼
        uint16_t cyan = 0x3DFE;
        fillRect(50, 60, 45, 55, cyan);
        fillRect(145, 60, 45, 55, cyan);
        fillRect(60, 68, 12, 12, 0xFFFF);
        fillRect(170, 68, 12, 12, 0xFFFF);
    }
}

void initST7789() {
    pinMode(TFT_CS, OUTPUT);
    pinMode(TFT_DC, OUTPUT);
    pinMode(TFT_RST, OUTPUT);

    digitalWrite(TFT_RST, HIGH); delay(50);
    digitalWrite(TFT_RST, LOW); delay(50);
    digitalWrite(TFT_RST, HIGH); delay(120);

    SPI.begin(TFT_SCLK, -1, TFT_MOSI, TFT_CS);
    SPI.beginTransaction(SPISettings(40000000, MSBFIRST, SPI_MODE0));

    writeCmd(0x01); delay(150);
    writeCmd(0x11); delay(120);
    writeCmd(0x3A); writeData(0x55);
    writeCmd(0x36); writeData(0x00);
    writeCmd(0x21); delay(10);
    writeCmd(0x13); delay(10);
    writeCmd(0x29); delay(100);

    fillRect(0, 0, SCREEN_W, SCREEN_H, 0x0000);
    drawEyes(0);
    fillRect(20, 195, 200, 16, 0x2104); // 底部音量外槽
}

bool initMic() {
    i2s_mic.setPins(PIN_MIC_SCK, PIN_MIC_WS, -1, PIN_MIC_SD);
    return i2s_mic.begin(I2S_MODE_STD, 16000, I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_MONO, I2S_STD_SLOT_LEFT);
}

uint32_t g_touchBaseline = 30000;

void setup() {
    Serial.begin(115200);
    delay(500);

    Serial.println("\n=================================");
    Serial.println("🌊 彼岸 · 赋身实体 (全感官融合点火版)");
    Serial.println("=================================");

    initST7789();
    initMic();

    // 校准触摸静电基线
    uint32_t sum = 0;
    for (int i = 0; i < 10; i++) {
        sum += touchRead(PIN_TOUCH);
        delay(20);
    }
    g_touchBaseline = sum / 10;
    Serial.printf("[触控] 静态基线校准值: %u\n", g_touchBaseline);
}

int currentMode = 0; // 0=待命, 1=警觉, 2=抚摸
unsigned long alertStartTime = 0;
unsigned long lastSerialTime = 0;
int lastBarW = 0;

void loop() {
    // 1. 读取麦克风
    int32_t rawBuf[64];
    size_t bytesRead = i2s_mic.readBytes((char*)rawBuf, sizeof(rawBuf));
    int maxPeak = 0;
    if (bytesRead > 0) {
        int samples = bytesRead / 4;
        for (int i = 0; i < samples; i++) {
            int val = abs(rawBuf[i] >> 16);
            if (val > maxPeak) maxPeak = val;
        }
    }

    // 2. 读取触摸电容 (碰触金属针脚读数会明显暴涨)
    uint32_t touchVal = touchRead(PIN_TOUCH);
    bool isTouched = (touchVal > (g_touchBaseline + 6000)) || (touchVal > g_touchBaseline * 1.3f);

    // 3. 优先级决策：摸头杀 > 拍手惊动 > 平静待命
    if (isTouched) {
        if (currentMode != 2) {
            currentMode = 2;
            drawEyes(2); // 瞬间变成粉红色月牙微笑眯眯眼！
            Serial.printf("💆 [摸头中...] 读数: %u (基线: %u) 彼岸幸福眯眼 ^_^\n", touchVal, g_touchBaseline);
        }
    } else if (maxPeak > 1200 && currentMode != 2) {
        if (currentMode != 1) {
            currentMode = 1;
            alertStartTime = millis();
            drawEyes(1); // 瞬间变成金色好奇大眼睛！
            Serial.printf("⚡ [声音惊动] 峰值: %d 彼岸好奇睁大双眼！\n", maxPeak);
        }
    } else {
        if (currentMode == 2 || (currentMode == 1 && millis() - alertStartTime > 1200)) {
            currentMode = 0;
            drawEyes(0); // 恢复温柔海青眼
        }
    }

    // 4. 底部跳动音量条
    int barW = map(constrain(maxPeak, 40, 3000), 40, 3000, 0, 196);
    if (barW != lastBarW) {
        fillRect(22, 197, 196, 12, 0x0000);
        if (barW > 0) {
            uint16_t c = (barW > 120) ? 0xF800 : ((barW > 60) ? 0xFDE0 : 0x07E0);
            fillRect(22, 197, barW, 12, c);
        }
        lastBarW = barW;
    }

    // 5. 串口日志打卡
    if (millis() - lastSerialTime > 600) {
        Serial.printf("[状态] 触摸:%5u(基准%5u) | 声音:%4d | 状态:%s\n",
                      touchVal, g_touchBaseline, maxPeak,
                      currentMode == 2 ? "被摸头(TOUCHED)" : (currentMode == 1 ? "警觉(ALERT)" : "待命(NORMAL)"));
        lastSerialTime = millis();
    }

    delay(10);
}
