/**
 * 06_servos_cloud_deck: MG90S 双轴舵机云台旋转与 90° 回中校准测试
 * 
 * 硬件引脚 (纯左侧 J1)：
 *  - 水平旋转舵机 (Yaw):   GPIO 18 (J1 Pin 11)
 *  - 俯仰上下舵机 (Pitch): GPIO 8  (J1 Pin 12)
 *  - 供电:                 独立 5V 供电，共地
 * 
 * 核心功能：
 *  - 初始先平滑回中 (90度 / 90度)，方便进行物理齿盘装配定位
 *  - 左右平滑摇头扫描 (45° ~ 135°)
 *  - 上下点头仰俯扫描 (70° ~ 110°)
 */

#include <Arduino.h>

#define PIN_SERVO_YAW    18
#define PIN_SERVO_PITCH  8

// ESP32-S3 原生 LEDC PWM 舵机驱动配置
#define PWM_FREQ         50     // 50Hz 标准舵机频率 (周期 20ms)
#define PWM_RES          16     // 16位精度 (0 ~ 65535)
#define CH_YAW           0
#define CH_PITCH         1

// 舵机脉宽对应 (0.5ms ~ 2.5ms 对应 0° ~ 180°)
// 20ms 周期对应 65535，故 1ms 约为 3277 点
uint32_t angleToDuty(int angle) {
    angle = constrain(angle, 0, 180);
    // 脉宽微秒: 500us + (angle * 2000 / 180)
    uint32_t us = 500 + (angle * 2000) / 180;
    // duty = (us * 65535) / 20000
    return (us * 65535) / 20000;
}

void setYaw(int angle) {
    ledcWrite(PIN_SERVO_YAW, angleToDuty(angle));
}

void setPitch(int angle) {
    ledcWrite(PIN_SERVO_PITCH, angleToDuty(angle));
}

void setup() {
    Serial.begin(115200);
    delay(1000);

    Serial.println("\n==========================================");
    Serial.println(" 06_servos_cloud_deck: 双轴舵机云台校准");
    Serial.println("==========================================");

    // ESP32-S3 Arduino 3.x ledcAttach
    ledcAttach(PIN_SERVO_YAW, PWM_FREQ, PWM_RES);
    ledcAttach(PIN_SERVO_PITCH, PWM_FREQ, PWM_RES);

    Serial.println(">>> 舵机回中基准位: 水平=90°，俯仰=90°");
    setYaw(90);
    setPitch(90);
    delay(2000);
    Serial.println(">>> 进入平滑巡检模式：左右扭头 + 上下点头...\n");
}

void loop() {
    // 1. 水平摇头测试 (60° -> 120° -> 90°)
    Serial.println("↔️ 水平左右环视...");
    for (int a = 90; a >= 60; a--) { setYaw(a); delay(20); }
    for (int a = 60; a <= 120; a++) { setYaw(a); delay(20); }
    for (int a = 120; a >= 90; a--) { setYaw(a); delay(20); }
    delay(1000);

    // 2. 俯仰点头测试 (75° -> 105° -> 90°)
    Serial.println("↕️ 俯仰上下打量...");
    for (int a = 90; a >= 75; a--) { setPitch(a); delay(20); }
    for (int a = 75; a <= 105; a++) { setPitch(a); delay(20); }
    for (int a = 105; a >= 90; a--) { setPitch(a); delay(20); }
    delay(1500);
}
