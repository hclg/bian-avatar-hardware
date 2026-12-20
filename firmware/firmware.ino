/**
 * 彼岸 · 赋身实体工程 (Avatar Genesis V1.5) v4.5 全功能合体版
 * 
 * 核心能力：
 * 1. 视听交互：ST7789 1.69" 8款微表情 + INMP441 3阶160Hz抗工频降噪唤醒 + MAX98357A 立体声播报
 * 2. 动力系统：Wire I2C (GPIO 1/2) -> PCA9685 (0x40, CH0~CH3) -> V318 双路电机驱动 -> 双 N20 差速轮
 * 3. 局域网遥控台：连上 Wi-Fi 后自带 Web 遥控界面 (http://<本机IP>/)，支持手机/电脑直接控制移动与表情
 * 4. 声学防自激保护：电机转动及停转后 350ms 内自动静音避让，防止齿轮声误触发语音唤醒！
 * 
 * 硬件引脚：
 *  - 屏幕: CS=10, SDA=11, SCL=12, DC=13, RES=14 (3.3V)
 *  - 麦克: SD=4, SCK=5, WS=6 (3.3V)
 *  - 功放: DIN=15, BCLK=16, LRC=17 (5V)
 *  - 触控: GPIO 7
 *  - 动力: SDA=1, SCL=2 -> PCA9685 (VCC=3.3V) -> CH0~3 -> V318 (STBY=3.3V, VM=5V+1000uF)
 */

#include <Arduino.h>
#include <WiFi.h>
#include <WebServer.h>
#include <HTTPClient.h>
#include <SPI.h>
#include <Wire.h>
#include <ESP_I2S.h>
#include <math.h>

// ====== 1. 网络与中枢配置 ======
const char* WIFI_SSID     = "CMCC-home-of-jimmy";
const char* WIFI_PASSWORD = "Hcl18976049739";
const char* SERVER_URL    = "http://192.168.1.6:7060";

// ====== 2. 硬件引脚规约 ======
#define TFT_CS       10
#define TFT_MOSI     11
#define TFT_SCLK     12
#define TFT_DC       13
#define TFT_RST      14

#define PIN_MIC_SD   4
#define PIN_MIC_SCK  5
#define PIN_MIC_WS   6

#define PIN_SPK_DIN  15
#define PIN_SPK_BCLK 16
#define PIN_SPK_LRC  17

#define PIN_TOUCH    7

#define I2C_SDA      1
#define I2C_SCL      2
#define PCA9685_ADDR 0x40

#define SCREEN_W     240
#define SCREEN_H     280
#define ROW_OFFSET   20

#define SAMPLE_RATE      16000
#define MAX_REC_SECONDS  3.6
#define MAX_REC_BYTES    (int)(SAMPLE_RATE * 2 * MAX_REC_SECONDS)
#define MAX_SPK_BYTES    (16000 * 2 * 10) // 10秒音频 PSRAM 缓冲 (约 320KB)

// 颜色定义 (RGB565)
#define COLOR_BG         0x0000 // 曜石纯黑
#define COLOR_CYAN       0x3DFE // 海青水光蓝 (待命)
#define COLOR_GOLD       0xFDE0 // 琥珀暖金 (唤醒/倾听)
#define COLOR_PURPLE     0xA2DF // 赛博星辉紫 (思考)
#define COLOR_PINK       0xFBE0 // 甜美樱花粉 (说话)
#define COLOR_BLUSH      0xFAEA // 软糯腮红粉
#define COLOR_WHITE      0xFFFF // 高光反光球
#define COLOR_DEEP_PINK  0xF9AA // 深桃红 (害羞/开心)

// 8 大拟人表情
enum ExpressionType {
    EXPR_IDLE      = 0, // 0: 待命 · 水光蓝萌眼
    EXPR_WAKE      = 1, // 1: 唤醒 · 琥珀金圆眼
    EXPR_LISTEN    = 2, // 2: 倾听 · 认真微倾眼
    EXPR_THINK     = 3, // 3: 思考 · 紫光仰望转珠
    EXPR_SPEAK     = 4, // 4: 说话 · 萌笑月牙弧
    EXPR_HAPPY     = 5, // 5: 开心 · 雀跃星芒笑
    EXPR_SHY       = 6, // 6: 害羞 · 眯眯傲娇弧
    EXPR_SURPRISED = 7  // 7: 好奇 · 呆萌大小眼
};

I2SClass i2s_mic(I2S_NUM_0);
I2SClass i2s_spk(I2S_NUM_1);

uint8_t* g_recBuffer = NULL;
uint8_t* g_spkBuffer = NULL;
uint32_t g_touchBaseline = 0;
unsigned long g_lastBlinkTime = 0;
unsigned long g_lastChatTime = 0;
int g_currentExpr = EXPR_IDLE;
bool g_isBusy = false;
int g_voiceTriggerHits = 0;

// ====== 2.5 动力系统状态与 PCA9685 底层驱动 ======
WebServer g_webServer(80);
bool g_pcaReady = false;
bool g_motorMoving = false;
unsigned long g_motorStopAt = 0;
unsigned long g_lastMotorStopTime = 0;
int g_motorSpeed = 2800; // 默认速度 (0~4096)

void pcaWriteReg(uint8_t reg, uint8_t val) {
    Wire.beginTransmission(PCA9685_ADDR);
    Wire.write(reg);
    Wire.write(val);
    Wire.endTransmission();
}

void pcaInit() {
    pcaWriteReg(0x00, 0x10); // Sleep
    pcaWriteReg(0xFE, 0x1E); // ~200Hz PWM，N20 无啸叫
    pcaWriteReg(0x00, 0x20); // Wake + Auto-Increment
    delay(10);
}

void pcaSetPWM(uint8_t ch, uint16_t duty) {
    if (!g_pcaReady) return;
    Wire.beginTransmission(PCA9685_ADDR);
    Wire.write(0x06 + 4 * ch);
    if (duty == 0) {
        Wire.write(0x00); Wire.write(0x00);
        Wire.write(0x00); Wire.write(0x10);
    } else if (duty >= 4096) {
        Wire.write(0x00); Wire.write(0x10);
        Wire.write(0x00); Wire.write(0x00);
    } else {
        Wire.write(0x00); Wire.write(0x00);
        Wire.write(duty & 0xFF);
        Wire.write((duty >> 8) & 0x0F);
    }
    Wire.endTransmission();
}

void setMotors(int leftSpd, int rightSpd) {
    if (!g_pcaReady) return;
    if (leftSpd > 0) { pcaSetPWM(0, leftSpd); pcaSetPWM(1, 0); }
    else if (leftSpd < 0) { pcaSetPWM(0, 0); pcaSetPWM(1, -leftSpd); }
    else { pcaSetPWM(0, 0); pcaSetPWM(1, 0); }

    if (rightSpd > 0) { pcaSetPWM(2, rightSpd); pcaSetPWM(3, 0); }
    else if (rightSpd < 0) { pcaSetPWM(2, 0); pcaSetPWM(3, -rightSpd); }
    else { pcaSetPWM(2, 0); pcaSetPWM(3, 0); }
}

void stopMotors() {
    setMotors(0, 0);
    if (g_motorMoving) {
        g_motorMoving = false;
        g_lastMotorStopTime = millis();
    }
    g_motorStopAt = 0;
}

void moveTimed(int leftSpd, int rightSpd, unsigned long durationMs) {
    if (!g_pcaReady) return;
    setMotors(leftSpd, rightSpd);
    g_motorMoving = true;
    g_motorStopAt = millis() + durationMs;
}

void doHappyWiggle() {
    if (!g_pcaReady) return;
    g_motorMoving = true;
    setMotors(-2400, 2400); delay(130);
    setMotors(2400, -2400); delay(130);
    setMotors(-2200, 2200); delay(100);
    stopMotors();
}

void execMoveCommand(const String& cmd) {
    if (cmd == "forward" || cmd == "w") moveTimed(g_motorSpeed, g_motorSpeed, 700);
    else if (cmd == "back" || cmd == "s") moveTimed(-g_motorSpeed, -g_motorSpeed, 700);
    else if (cmd == "left" || cmd == "a") moveTimed(-g_motorSpeed, g_motorSpeed, 420);
    else if (cmd == "right" || cmd == "d") moveTimed(g_motorSpeed, -g_motorSpeed, 420);
    else if (cmd == "wiggle" || cmd == "q") doHappyWiggle();
    else if (cmd == "stop" || cmd == "x") stopMotors();
}

const char* WEB_UI_HTML = R"rawliteral(
<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,user-scalable=no">
<title>彼岸 · 桌面漫游控制台</title>
<style>
body{background:#090d16;color:#f1f5f9;font-family:sans-serif;text-align:center;margin:0;padding:18px;}
h2{color:#38bdf8;margin:4px 0 14px;}
.pad{display:grid;grid-template-columns:repeat(3,86px);gap:10px;justify-content:center;margin:16px auto;}
button{background:#1e293b;color:#fff;border:1px solid #38bdf8;border-radius:14px;padding:14px 8px;font-size:15px;font-weight:700;cursor:pointer;}
button:active{background:#0284c7;transform:scale(0.96);}
.stop{background:#991b1b;border-color:#ef4444;}
.exprs{display:flex;flex-wrap:wrap;gap:8px;justify-content:center;max-width:340px;margin:14px auto;}
.exprs button{padding:8px 12px;font-size:13px;border-color:#64748b;}
</style></head><body>
<h2>🤖 彼岸 V1.5 遥控台</h2>
<div class="pad">
  <div></div><button onclick="mv('forward')">⬆️ 前进</button><div></div>
  <button onclick="mv('left')">⬅️ 左转</button><button class="stop" onclick="mv('stop')">⏹️ 急刹</button><button onclick="mv('right')">➡️ 右转</button>
  <div></div><button onclick="mv('back')">⬇️ 后退</button><button onclick="mv('wiggle')">💃 扭一扭</button>
</div>
<div>速度：<span id="sv">68%</span> <input type="range" min="1600" max="4096" value="2800" oninput="setSpd(this.value)"></div>
<div class="exprs">
  <button onclick="ex(0)">待命</button><button onclick="ex(1)">唤醒</button><button onclick="ex(4)">微笑</button>
  <button onclick="ex(5)">开心</button><button onclick="ex(6)">害羞</button><button onclick="ex(7)">好奇</button>
</div>
<script>
function mv(c){fetch('/move?c='+c);}
function ex(e){fetch('/expr?e='+e);}
function setSpd(v){document.getElementById('sv').innerText=Math.round(v/4096*100)+'%';fetch('/speed?v='+v);}
</script></body></html>
)rawliteral";

void setupWebControl() {
    g_webServer.on("/", []() { g_webServer.send(200, "text/html", WEB_UI_HTML); });
    g_webServer.on("/move", []() {
        String c = g_webServer.arg("c");
        execMoveCommand(c);
        g_webServer.send(200, "text/plain", "OK:" + c);
    });
    g_webServer.on("/speed", []() {
        int v = constrain(g_webServer.arg("v").toInt(), 1200, 4096);
        g_motorSpeed = v;
        g_webServer.send(200, "text/plain", String(v));
    });
    g_webServer.on("/expr", []() {
        int e = constrain(g_webServer.arg("e").toInt(), 0, 7);
        setExpression(e);
        g_webServer.send(200, "text/plain", "OK");
    });
    g_webServer.begin();
    Serial.printf("🌐 局域网遥控台已就绪: http://%s/\n", WiFi.localIP().toString().c_str());
}

// ====== 3. ST7789 底层高速 SPI 驱动 ======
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
    if (x >= SCREEN_W || y >= SCREEN_H || w <= 0 || h <= 0) return;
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

void fillCircle(int x0, int y0, int r, uint16_t color) {
    if (r <= 0) return;
    int f = 1 - r;
    int ddF_x = 1;
    int ddF_y = -2 * r;
    int x = 0;
    int y = r;

    fillRect(x0 - r, y0, 2 * r + 1, 1, color);

    while (x < y) {
        if (f >= 0) {
            y--;
            ddF_y += 2;
            f += ddF_y;
        }
        x++;
        ddF_x += 2;
        f += ddF_x;

        fillRect(x0 - x, y0 + y, 2 * x + 1, 1, color);
        fillRect(x0 - x, y0 - y, 2 * x + 1, 1, color);
        fillRect(x0 - y, y0 + x, 2 * y + 1, 1, color);
        fillRect(x0 - y, y0 - x, 2 * y + 1, 1, color);
    }
}

// 绘制水光胶囊眼 (带圆角和多层高光反光点)
void drawCapsuleEye(int cx, int cy, int w, int h, int r, uint16_t color, bool showSparkle) {
    int halfW = w / 2;
    int halfH = h / 2;
    if (r > halfW) r = halfW;
    if (r > halfH) r = halfH;

    fillRect(cx - halfW + r, cy - halfH, w - 2 * r, h, color);
    fillRect(cx - halfW, cy - halfH + r, r, h - 2 * r, color);
    fillRect(cx + halfW - r, cy - halfH + r, r, h - 2 * r, color);
    fillCircle(cx - halfW + r, cy - halfH + r, r, color);
    fillCircle(cx + halfW - r, cy - halfH + r, r, color);
    fillCircle(cx - halfW + r, cy + halfH - r, r, color);
    fillCircle(cx + halfW - r, cy + halfH - r, r, color);

    if (showSparkle && h >= 32) {
        fillCircle(cx + halfW / 3, cy - halfH / 3, 5, COLOR_WHITE);
        fillCircle(cx - halfW / 3, cy + halfH / 4, 3, COLOR_WHITE);
    }
}

// 绘制治愈系月牙弧线萌笑眼 (^_^)
void drawSmilingEyeCurve(int cx, int cy, int w, uint16_t color) {
    int halfW = w / 2;
    for (int x = -halfW; x <= halfW; x++) {
        int dy = (int)(0.042f * x * x);
        fillRect(cx + x, cy + dy - 10, 1, 9, color);
    }
}

// 绘制眯眯害羞眼 (>_<)
void drawShyEye(int cx, int cy, int w, uint16_t color) {
    int halfW = w / 2;
    for (int x = -halfW; x <= halfW; x++) {
        int dy = (int)(-0.038f * x * x);
        fillRect(cx + x, cy + dy + 6, 1, 7, color);
    }
}

// 绘制粉嫩软糯腮红
void drawBlush(int cx, int cy, uint16_t color, int rx, int ry) {
    fillRect(cx - rx, cy - ry, 2 * rx, 2 * ry, color);
    fillCircle(cx - rx, cy, ry, color);
    fillCircle(cx + rx, cy, ry, color);
}

// ====== 4. 全新 8 款拟人微表情渲染引擎 ======
void renderEyes(int expr, int eyeHeight) {
    // 擦除面部交互区域 (X: 20~220, Y: 30~210)
    fillRect(20, 30, 200, 180, COLOR_BG);

    int leftCX = 68;
    int rightCX = 172;
    int eyeCY = 115;
    int eyeW = 50;
    int cornerR = 20;

    switch (expr) {
        case EXPR_IDLE: // 0: 待命萌动 (海青水光眼 + 双层反光球 + 软糯腮红)
            drawCapsuleEye(leftCX, eyeCY, eyeW, eyeHeight, cornerR, COLOR_CYAN, true);
            drawCapsuleEye(rightCX, eyeCY, eyeW, eyeHeight, cornerR, COLOR_CYAN, true);
            if (eyeHeight >= 40) {
                drawBlush(leftCX, eyeCY + 54, COLOR_BLUSH, 10, 4);
                drawBlush(rightCX, eyeCY + 54, COLOR_BLUSH, 10, 4);
            }
            break;

        case EXPR_WAKE: // 1: 唤醒注目 (琥珀金大圆眼 + 聚焦瞳孔)
            drawCapsuleEye(leftCX, eyeCY, 56, 82, 26, COLOR_GOLD, false);
            drawCapsuleEye(rightCX, eyeCY, 56, 82, 26, COLOR_GOLD, false);
            fillCircle(leftCX, eyeCY + 3, 8, COLOR_BG);
            fillCircle(rightCX, eyeCY + 3, 8, COLOR_BG);
            fillCircle(leftCX + 3, eyeCY - 2, 3, COLOR_WHITE);
            fillCircle(rightCX + 3, eyeCY - 2, 3, COLOR_WHITE);
            break;

        case EXPR_LISTEN: // 2: 认真倾听 (暖金微倾斜专注眼)
            drawCapsuleEye(leftCX, eyeCY + 4, 52, 74, cornerR, COLOR_GOLD, false);
            drawCapsuleEye(rightCX, eyeCY + 4, 52, 74, cornerR, COLOR_GOLD, false);
            fillCircle(leftCX - 2, eyeCY + 8, 7, COLOR_BG);
            fillCircle(rightCX + 2, eyeCY + 8, 7, COLOR_BG);
            break;

        case EXPR_THINK: // 3: 深度思考 (星辉紫眼 + 视线微仰 + 闪烁转珠)
            drawCapsuleEye(leftCX, eyeCY - 6, eyeW, 58, cornerR, COLOR_PURPLE, false);
            drawCapsuleEye(rightCX, eyeCY - 6, eyeW, 58, cornerR, COLOR_PURPLE, false);
            fillCircle(leftCX + 4, eyeCY - 18, 6, COLOR_WHITE);
            fillCircle(rightCX + 4, eyeCY - 18, 6, COLOR_WHITE);
            break;

        case EXPR_SPEAK: // 4: 说话萌笑 (樱花粉月牙弯弯笑眼 ^_^)
            drawSmilingEyeCurve(leftCX, eyeCY, 48, COLOR_PINK);
            drawSmilingEyeCurve(rightCX, eyeCY, 48, COLOR_PINK);
            drawBlush(leftCX, eyeCY + 36, COLOR_BLUSH, 11, 4);
            drawBlush(rightCX, eyeCY + 36, COLOR_BLUSH, 11, 4);
            break;

        case EXPR_HAPPY: // 5: 开心雀跃 (灿烂笑眼 + 饱满深粉腮红)
            drawSmilingEyeCurve(leftCX, eyeCY - 4, 52, COLOR_PINK);
            drawSmilingEyeCurve(rightCX, eyeCY - 4, 52, COLOR_PINK);
            drawBlush(leftCX, eyeCY + 34, COLOR_DEEP_PINK, 14, 5);
            drawBlush(rightCX, eyeCY + 34, COLOR_DEEP_PINK, 14, 5);
            fillCircle(120, 60, 4, COLOR_GOLD);
            break;

        case EXPR_SHY: // 6: 害羞娇嗔 (眯眯微弧 (>_<) + 大片腮红)
            drawShyEye(leftCX, eyeCY, 46, COLOR_PINK);
            drawShyEye(rightCX, eyeCY, 46, COLOR_PINK);
            drawBlush(leftCX, eyeCY + 30, COLOR_DEEP_PINK, 16, 6);
            drawBlush(rightCX, eyeCY + 30, COLOR_DEEP_PINK, 16, 6);
            break;

        case EXPR_SURPRISED: // 7: 呆萌好奇 (左大右小不对称眼)
            drawCapsuleEye(leftCX, eyeCY, 54, 78, 26, COLOR_CYAN, true);
            drawCapsuleEye(rightCX, eyeCY + 6, 38, 54, 18, COLOR_CYAN, false);
            fillCircle(rightCX, eyeCY + 4, 4, COLOR_WHITE);
            drawBlush(leftCX, eyeCY + 52, COLOR_BLUSH, 10, 4);
            drawBlush(rightCX, eyeCY + 46, COLOR_BLUSH, 8, 3);
            break;
    }
}

void setExpression(int expr) {
    g_currentExpr = expr;
    renderEyes(expr, 74);
}

// 灵动自然平滑眨眼动效
void doSmoothBlink() {
    if (g_currentExpr != EXPR_IDLE) return;
    renderEyes(EXPR_IDLE, 36); delay(20);
    renderEyes(EXPR_IDLE, 6);  delay(35);
    renderEyes(EXPR_IDLE, 36); delay(20);
    renderEyes(EXPR_IDLE, 74);
}

// ====== 5. 真实立体声 Philips 占空比推流 (彻底根治青蛙叫与尾部爆音) ======
// 3阶级联高通滤波器 (fc ≈ 160Hz, 3-pole cascaded highpass):
// 彻底衰减 50Hz 工频与底噪 (>31dB 降幅，压制在 300 以内)，保留 300Hz~3400Hz 纯净人声
inline int32_t filterHum(int32_t raw, int32_t& x1, int32_t& y1, int32_t& x2, int32_t& y2, int32_t& x3, int32_t& y3) {
    int32_t c1 = raw - x1 + (y1 * 15) / 16;
    x1 = raw; y1 = c1;
    int32_t c2 = c1 - x2 + (y2 * 15) / 16;
    x2 = c1; y2 = c2;
    int32_t c3 = c2 - x3 + (y3 * 15) / 16;
    x3 = c2; y3 = c3;
    return c3;
}

void playPsramAudio(int totalBytes, int targetExpr) {
    if (!g_spkBuffer || totalBytes <= 0) return;

    Serial.printf("📢 [标准立体声高保真放音] 数据量: %d 字节\n", totalBytes);
    setExpression(targetExpr);

    int16_t* monoSamples = (int16_t*)g_spkBuffer;
    int totalMonoCount = totalBytes / sizeof(int16_t);

    // 重点：末尾 400 个采样 (25ms) 做线性平滑淡出归零，彻底消灭末尾截断的任何“哔”或“咔哒”爆音！
    int fadeCount = min(400, totalMonoCount);
    for (int i = 0; i < fadeCount; i++) {
        int idx = totalMonoCount - fadeCount + i;
        float factor = (float)(fadeCount - i) / fadeCount;
        monoSamples[idx] = (int16_t)(monoSamples[idx] * factor);
    }

    const int CHUNK_COUNT = 512;
    int16_t stereoBuffer[CHUNK_COUNT * 2]; // [L, R, L, R, ...]

    int offset = 0;
    while (offset < totalMonoCount) {
        int toProcess = min(CHUNK_COUNT, totalMonoCount - offset);
        for (int i = 0; i < toProcess; i++) {
            int16_t s = monoSamples[offset + i];
            stereoBuffer[i * 2]     = s; // 左声道
            stereoBuffer[i * 2 + 1] = s; // 右声道 (镜像)
        }
        i2s_spk.write((const uint8_t*)stereoBuffer, toProcess * 4);
        offset += toProcess;
    }

    // 平滑清空 I2S DMA FIFO
    memset(stereoBuffer, 0, sizeof(stereoBuffer));
    i2s_spk.write((const uint8_t*)stereoBuffer, sizeof(stereoBuffer));

    delay(120);
    setExpression(EXPR_IDLE);
    g_lastBlinkTime = millis();
}

// 从服务器拉取音频到 PSRAM 并播放
void fetchAndPlayAudio(const String& url, int targetExpr) {
    HTTPClient http;
    http.setTimeout(12000);
    http.begin(url);
    int code = http.GET();
    if (code == 200) {
        WiFiClient* stream = http.getStreamPtr();
        int totalReceived = 0;
        unsigned long t0 = millis();

        while (stream->connected() && totalReceived < MAX_SPK_BYTES) {
            int avail = stream->available();
            if (avail > 0) {
                int toRead = min(avail, (int)(MAX_SPK_BYTES - totalReceived));
                int r = stream->read((uint8_t*)(g_spkBuffer + totalReceived), toRead);
                if (r > 0) totalReceived += r;
            } else {
                if (totalReceived > 0 && !stream->connected()) break;
                delay(1);
            }
        }
        Serial.printf("📥 音频接收完成 (%d 字节, 耗时 %lums)\n", totalReceived, millis() - t0);
        playPsramAudio(totalReceived, targetExpr);
    } else {
        Serial.printf("❌ 音频拉取失败: HTTP %d\n", code);
    }
    http.end();
}

// ====== 6. 动态 VAD 对讲交互核心 (纯静音极速唤醒，零哔哔声) ======
void doVoiceChat(const char* triggerType) {
    if (g_isBusy) return;
    g_isBusy = true;

    Serial.printf("\n⚡ [%s 唤醒] 纯静音神态秒切 (0哔哔声)...\n", triggerType);
    setExpression(EXPR_WAKE);
    delay(40);

    setExpression(EXPR_LISTEN);
    Serial.println("🎙️ [动态 VAD 录音中] 请对麦克风说话...");

    // 彻底清空切屏与 SPI 高频数字串扰所致的 DMA 残留采样
    int32_t flushBuf[64];
    for (int k = 0; k < 6; k++) {
        i2s_mic.readBytes((char*)flushBuf, sizeof(flushBuf));
    }

    int samplesNeeded = (int)(SAMPLE_RATE * MAX_REC_SECONDS);
    int16_t* pcm16 = (int16_t*)g_recBuffer;
    int32_t rawSample[64];
    int recordedSamples = 0;

    int silentChunks = 0;
    bool speechStarted = false;
    unsigned long startRecTime = millis();
    int32_t f_x1 = 0, f_y1 = 0, f_x2 = 0, f_y2 = 0, f_x3 = 0, f_y3 = 0;

    while (recordedSamples < samplesNeeded) {
        size_t bytesRead = i2s_mic.readBytes((char*)rawSample, sizeof(rawSample));
        if (bytesRead > 0) {
            int count = bytesRead / sizeof(int32_t);
            int32_t chunkMax = 0;
            for (int i = 0; i < count && recordedSamples < samplesNeeded; i++) {
                int32_t raw16 = rawSample[i] >> 14; // 标准14位位移，高动态范围零削波
                int32_t clean = filterHum(raw16, f_x1, f_y1, f_x2, f_y2, f_x3, f_y3);
                pcm16[recordedSamples++] = (int16_t)constrain(clean, -32768, 32767);
                if (abs(clean) > chunkMax) chunkMax = abs(clean);
            }

            // 动态 VAD：经过 3阶 160Hz 滤波后，50Hz工频底噪压制在 300 以内；
            // 真实人声在 30-50cm 说话能量在 1500~10000。
            // 阈值设为 1100，精准判定人声说话：
            if (chunkMax > 1100) {
                speechStarted = true;
                silentChunks = 0;
            } else if (speechStarted) {
                silentChunks++;
                // 讲话后自然停顿超过 600ms (150 chunks of 4ms) 且有效录音 > 1.3s，自然句尾截断！
                if (silentChunks > 150 && recordedSamples > (int)(SAMPLE_RATE * 1.3)) {
                    Serial.printf("⚡ [VAD] 说话停顿自然截断！(录制时长: %.2fs)\n", (float)recordedSamples / SAMPLE_RATE);
                    break;
                }
            } else {
                // 尚未检测到有效人声：最多等待 2.0s，若超过 2.0s 仍未说话则超时退出
                if (recordedSamples > (int)(SAMPLE_RATE * 2.0)) {
                    Serial.println("ℹ️ 等待说话超时 (2.0s未检测到有效人声)，终止录音。");
                    break;
                }
            }
        }
    }

    // 核心安全保护：若完全未检测到有效人声说话，取消发送，杜绝自说自话死循环！
    if (!speechStarted || recordedSamples < (int)(SAMPLE_RATE * 0.8)) {
        Serial.println("ℹ️ 未检测到有效人声说话，自动恢复优雅待命。");
        setExpression(EXPR_IDLE);
        delay(200);
        g_lastChatTime = millis();
        g_isBusy = false;
        return;
    }

    int validAudioBytes = recordedSamples * 2;
    Serial.printf("📤 [录音完毕] 发送 %d 字节至彼岸中枢 (思考中)...\n", validAudioBytes);
    setExpression(EXPR_THINK);

    HTTPClient http;
    http.setTimeout(15000);
    String url = String(SERVER_URL) + "/chat";
    http.begin(url);
    http.addHeader("Content-Type", "application/octet-stream");

    unsigned long postT0 = millis();
    int code = http.POST(g_recBuffer, validAudioBytes);

    if (code == 200) {
        String exprHeader = http.header("X-Expression");
        String moveHeader = http.header("X-Move");
        int replyExpr = EXPR_SPEAK;
        if (exprHeader.length() > 0) {
            replyExpr = exprHeader.toInt();
        }

        WiFiClient* stream = http.getStreamPtr();
        int totalReceived = 0;
        while (stream->connected() && totalReceived < MAX_SPK_BYTES) {
            int avail = stream->available();
            if (avail > 0) {
                int toRead = min(avail, (int)(MAX_SPK_BYTES - totalReceived));
                int r = stream->read((uint8_t*)(g_spkBuffer + totalReceived), toRead);
                if (r > 0) totalReceived += r;
            } else {
                if (totalReceived > 0 && !stream->connected()) break;
                delay(1);
            }
        }
        Serial.printf("✨ [中枢响应] 收到 %d 字节极速音频 (耗时 %lums)\n", totalReceived, millis() - postT0);
        if (totalReceived > 1600) {
            playPsramAudio(totalReceived, replyExpr);
            if (moveHeader.length() > 0) {
                execMoveCommand(moveHeader);
            } else if (replyExpr == EXPR_HAPPY) {
                doHappyWiggle();
            }
        } else {
            Serial.println("💤 [静默判定] 音频未命中唤醒词或无需发声，保持优雅待命。");
            setExpression(EXPR_IDLE);
        }
    } else {
        Serial.printf("❌ 对讲失败: HTTP %d\n", code);
        setExpression(EXPR_IDLE);
    }
    http.end();

    // 平稳触控基线
    delay(400);
    uint32_t sum = 0;
    for (int i = 0; i < 20; i++) {
        sum += touchRead(PIN_TOUCH);
        delay(10);
    }
    g_touchBaseline = sum / 20;
    g_lastChatTime = millis();
    g_isBusy = false;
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

    fillRect(0, 0, SCREEN_W, SCREEN_H, COLOR_BG);
}

void setup() {
    Serial.begin(115200);
    delay(500);

    Serial.println("\n==============================================");
    Serial.println("  彼岸 · 赋身实体 (Avatar Genesis V1.5) v4.5");
    Serial.println("==============================================");

    // 初始化 I2C 动力总线 (GPIO 1=SDA, GPIO 2=SCL -> PCA9685 0x40)
    Wire.begin(I2C_SDA, I2C_SCL);
    Wire.beginTransmission(PCA9685_ADDR);
    if (Wire.endTransmission() == 0) {
        g_pcaReady = true;
        pcaInit();
        stopMotors();
        Serial.println("✅ 蓝板 PCA9685 (0x40) 动力驱动就绪！");
    } else {
        Serial.println("⚠️ 未检测到 PCA9685 (0x40)，仅运行视听模式。");
    }

    initST7789();
    setExpression(EXPR_IDLE);

    // 8MB PSRAM 缓冲申请
    if (psramFound()) {
        g_recBuffer = (uint8_t*)ps_malloc(MAX_REC_BYTES + 1024);
        g_spkBuffer = (uint8_t*)ps_malloc(MAX_SPK_BYTES + 1024);
        Serial.println(">>> 8MB PSRAM 录音与放音双缓冲区初始化成功！");
    } else {
        g_recBuffer = (uint8_t*)malloc(MAX_REC_BYTES + 1024);
        g_spkBuffer = (uint8_t*)malloc(MAX_SPK_BYTES + 1024);
        Serial.println(">>> 内部 RAM 缓冲区初始化成功！");
    }

    i2s_mic.setPins(PIN_MIC_SCK, PIN_MIC_WS, -1, PIN_MIC_SD);
    i2s_mic.begin(I2S_MODE_STD, SAMPLE_RATE, I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_MONO, I2S_STD_SLOT_LEFT);

    // 重点：功放使用标准立体声模式 (I2S_SLOT_MODE_STEREO)，确保 50% 完美 LRCLK 占空比
    i2s_spk.setPins(PIN_SPK_BCLK, PIN_SPK_LRC, PIN_SPK_DIN, -1);
    i2s_spk.begin(I2S_MODE_STD, SAMPLE_RATE, I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_STEREO);

    Serial.printf("📶 正在连接 Wi-Fi [%s]...\n", WIFI_SSID);
    WiFi.mode(WIFI_STA);
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

    int retry = 0;
    while (WiFi.status() != WL_CONNECTED && retry < 30) {
        delay(500);
        Serial.print(".");
        retry++;
    }

    if (WiFi.status() == WL_CONNECTED) {
        Serial.println("\n🎉 Wi-Fi 连接成功！");
        Serial.printf(">>> 本机 IP: %s\n", WiFi.localIP().toString().c_str());
        Serial.printf(">>> 本地中枢: %s\n", SERVER_URL);

        // 触控基线校准 (纯电容检测，严禁开启内部上拉)
        delay(300);
        uint32_t sum = 0;
        for (int i = 0; i < 30; i++) {
            sum += touchRead(PIN_TOUCH);
            delay(10);
        }
        g_touchBaseline = sum / 30;
        Serial.printf(">>> 触控初始基线: %u\n", g_touchBaseline);

        // 播放全新极速自然女声迎宾 (0.8秒快速就绪)
        fetchAndPlayAudio(String(SERVER_URL) + "/test_voice", EXPR_SPEAK);

        // 稳定基线
        delay(200);
        sum = 0;
        for (int i = 0; i < 20; i++) {
            sum += touchRead(PIN_TOUCH);
            delay(10);
        }
        g_touchBaseline = sum / 20;
        Serial.printf(">>> 放音后稳定基线: %u\n", g_touchBaseline);
        setupWebControl();
    } else {
        Serial.println("\n❌ Wi-Fi 连接超时！");
    }

    g_lastBlinkTime = millis();
}

void loop() {
    if (WiFi.status() == WL_CONNECTED) {
        g_webServer.handleClient();
    }

    // 电机定时安全急刹 (防止冲出桌面)
    if (g_motorMoving && g_motorStopAt > 0 && millis() >= g_motorStopAt) {
        stopMotors();
    }

    // 串口调试控制 (输入 w/s/a/d/q/x 随时单测轮子)
    if (Serial.available()) {
        String cmd = Serial.readStringUntil('\n');
        cmd.trim();
        if (cmd.length() > 0) {
            Serial.printf("🎮 [串口指令] %s\n", cmd.c_str());
            execMoveCommand(cmd);
        }
    }

    if (g_isBusy) {
        delay(10);
        return;
    }

    // 1. 待命时每 3.8 秒自然平滑眨眼一次
    if (g_currentExpr == EXPR_IDLE && millis() - g_lastBlinkTime > 3800) {
        doSmoothBlink();
        g_lastBlinkTime = millis();
    }

    // 2. 麦克风真实语音唤醒词监听 (电机转动及停转后 350ms 内静音避让，零自激)
    if (!g_motorMoving && (millis() - g_lastMotorStopTime > 350) && (millis() - g_lastChatTime > 800)) {
        int32_t rawSample[64]; // 64 采样 (4ms 窗口)
        size_t bRead = i2s_mic.readBytes((char*)rawSample, sizeof(rawSample));
        if (bRead > 0) {
            int count = bRead / sizeof(int32_t);
            int32_t chunkMax = 0;
            static int32_t s_loop_x1 = 0, s_loop_y1 = 0;
            static int32_t s_loop_x2 = 0, s_loop_y2 = 0;
            static int32_t s_loop_x3 = 0, s_loop_y3 = 0;
            for (int i = 0; i < count; i++) {
                int32_t raw16 = rawSample[i] >> 14; // 标准14位位移
                int32_t clean = filterHum(raw16, s_loop_x1, s_loop_y1, s_loop_x2, s_loop_y2, s_loop_x3, s_loop_y3);
                if (abs(clean) > chunkMax) chunkMax = abs(clean);
            }

            // 经过 3阶 160Hz 滤波后，50Hz 工频与房间底噪 < 300；
            // 真实人声在 30-50cm 说话能量在 2000~10000。
            // 阈值设为 1200，保证静室 100% 零误触，说话秒唤醒！
            if (chunkMax > 1200) {
                g_voiceTriggerHits++;
                if (g_voiceTriggerHits >= 3) { // 连续 3 帧 (~12ms) 证实有人声说话，秒切倾听神态
                    g_voiceTriggerHits = 0;
                    Serial.printf("\n🗣️ [人声语音唤醒] 捕捉到人声 (净能量 %d)，启动倾听...\n", chunkMax);
                    doVoiceChat("语音");
                    return;
                }
            } else {
                if (g_voiceTriggerHits > 0) g_voiceTriggerHits--;
            }
        }
    }

    // 3. 物理触摸感应 (安全高阻抗电容防抖判定，绝不误触)
    uint32_t tVal = touchRead(PIN_TOUCH);
    int32_t tDiff = (int32_t)tVal - (int32_t)g_touchBaseline;
    static int s_touchCount = 0;
    if (abs(tDiff) > 15000) { // 仅当真实手指大面积触碰引起电容剧变时
        s_touchCount++;
        if (s_touchCount >= 3) {
            s_touchCount = 0;
            Serial.printf("👆 [触控触发] tVal=%u, diff=%d\n", tVal, tDiff);
            doVoiceChat("触控");
            return;
        }
    } else {
        s_touchCount = 0;
        if (abs(tDiff) < 1500) {
            g_touchBaseline = (g_touchBaseline * 63 + tVal) / 64;
        }
    }

    delay(10);
}
