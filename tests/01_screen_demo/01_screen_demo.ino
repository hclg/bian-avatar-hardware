/**
 * 01_screen_demo: ST7789 1.69寸 IPS (240x280) 独立屏幕与微表情测试
 * 
 * 硬件引脚 (纯左侧 J1)：
 *  - CS:  GPIO 10 (J1 Pin 16)
 *  - SDA: GPIO 11 (J1 Pin 17)
 *  - SCL: GPIO 12 (J1 Pin 18)
 *  - DC:  GPIO 13 (J1 Pin 19)
 *  - RES: GPIO 14 (J1 Pin 20)
 *  - BLK: 3.3V 母线 (常亮)
 *  - VCC: 3.3V 母线 (严禁插 5V)
 *  - GND: GND 母线
 */

#include <Arduino.h>
#include <SPI.h>

#define TFT_CS      10
#define TFT_MOSI    11
#define TFT_SCLK    12
#define TFT_DC      13
#define TFT_RST     14

#define SCREEN_W    240
#define SCREEN_H    280
#define ROW_OFFSET  20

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

void drawSmilingEye(int startX, int startY, uint16_t color) {
    for (int x = 0; x < 45; x++) {
        int dx = x - 22;
        int y = startY + (int)(0.06f * dx * dx);
        fillRect(startX + x, y, 1, 8, color);
    }
}

void showNormalEyes() {
    fillRect(0, 0, SCREEN_W, SCREEN_H, 0x0000);
    uint16_t cyan = 0x3DFE;
    // 左眼与右眼
    fillRect(50, 80, 45, 55, cyan);
    fillRect(145, 80, 45, 55, cyan);
    // 高光反光点
    fillRect(60, 88, 12, 12, 0xFFFF);
    fillRect(170, 88, 12, 12, 0xFFFF);
}

void showAlertEyes() {
    fillRect(0, 0, SCREEN_W, SCREEN_H, 0x0000);
    uint16_t gold = 0xFDE0;
    fillRect(50, 75, 45, 65, gold);
    fillRect(145, 75, 45, 65, gold);
    fillRect(66, 100, 14, 16, 0x0000);
    fillRect(161, 100, 14, 16, 0x0000);
}

void showHappyEyes() {
    fillRect(0, 0, SCREEN_W, SCREEN_H, 0x0000);
    uint16_t pink = 0xFBE0;
    drawSmilingEye(50, 105, pink);
    drawSmilingEye(145, 105, pink);
}

void setup() {
    Serial.begin(115200);
    delay(500);
    Serial.println("\n=== 01_screen_demo 启动 ===");

    pinMode(TFT_CS, OUTPUT);
    pinMode(TFT_DC, OUTPUT);
    pinMode(TFT_RST, OUTPUT);

    digitalWrite(TFT_RST, HIGH); delay(50);
    digitalWrite(TFT_RST, LOW); delay(50);
    digitalWrite(TFT_RST, HIGH); delay(120);

    SPI.begin(TFT_SCLK, -1, TFT_MOSI, TFT_CS);
    SPI.beginTransaction(SPISettings(40000000, MSBFIRST, SPI_MODE0));

    writeCmd(0x01); delay(150); // Software reset
    writeCmd(0x11); delay(120); // Sleep out
    writeCmd(0x3A); writeData(0x55); // 16-bit color
    writeCmd(0x36); writeData(0x00); // Orientation
    writeCmd(0x21); delay(10);  // Display inversion on (for IPS)
    writeCmd(0x13); delay(10);  // Normal display mode
    writeCmd(0x29); delay(100); // Display on

    Serial.println("屏幕初始化完成，开始循环展示微表情...");
}

int animState = 0;

void loop() {
    if (animState == 0) {
        Serial.println("[微表情] 状态 0: 平时温柔海青圆眼");
        showNormalEyes();
        delay(2500);
    } else if (animState == 1) {
        Serial.println("[微表情] 状态 1: 好奇金色警觉圆眼");
        showAlertEyes();
        delay(2000);
    } else if (animState == 2) {
        Serial.println("[微表情] 状态 2: 幸福粉红治愈笑眼 (^_^)");
        showHappyEyes();
        delay(2500);
    }
    animState = (animState + 1) % 3;
}
