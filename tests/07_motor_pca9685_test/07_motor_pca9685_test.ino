/*
 * 彼岸 (Bian Rover V1.5) — 蓝板 PCA9685 + 红板 V318 + 双 N20 电机免库极简测试程序
 * 无需安装任何第三方库！仅使用 ESP32 内置 Wire.h！
 *
 * 接线核对：
 *   ESP32 GPIO 1 (右4针) ➔ 蓝板 PCA9685 SDA (短边左3针)
 *   ESP32 GPIO 2 (右5针) ➔ 蓝板 PCA9685 SCL (短边左4针)
 *   蓝板 VCC ➔ 3.3V   | 蓝板 GND ➔ GND (共地)
 *   蓝板黄针 CH0 ➔ 红板 AIN1 (左3针)
 *   蓝板黄针 CH1 ➔ 红板 AIN2 (左2针)
 *   蓝板黄针 CH2 ➔ 红板 BIN1 (左5针)
 *   蓝板黄针 CH3 ➔ 红板 BIN2 (左6针)
 *   红板 STBY (左4针) ➔ 3.3V (必接!)
 *   红板 VM (右1针) ➔ 5V + 1000uF 电容 | 红板 GND ➔ GND
 *   红板 AO1/AO2 ➔ 左 N20 电机 | 红板 BO1/BO2 ➔ 右 N20 电机
 */

#include <Wire.h>

#define I2C_SDA      1
#define I2C_SCL      2
#define PCA9685_ADDR 0x40

void pcaWriteReg(uint8_t reg, uint8_t val) {
  Wire.beginTransmission(PCA9685_ADDR);
  Wire.write(reg);
  Wire.write(val);
  Wire.endTransmission();
}

void pcaInit() {
  // 复位并开启 Auto-Increment (0x20)，退出睡眠模式
  pcaWriteReg(0x00, 0x10); // 先进入 Sleep 设置预分频
  pcaWriteReg(0xFE, 0x1E); // 设置 PWM 频率约 ~200Hz (适合 N20 直流电机无啸叫)
  pcaWriteReg(0x00, 0x20); // 唤醒 + 开启寄存器地址自增
  delay(10);
}

// ch: 0~15, duty: 0 (全灭) ~ 4096 (全高)
void pcaSetPWM(uint8_t ch, uint16_t duty) {
  Wire.beginTransmission(PCA9685_ADDR);
  Wire.write(0x06 + 4 * ch);
  if (duty == 0) {
    Wire.write(0x00); Wire.write(0x00);
    Wire.write(0x00); Wire.write(0x10); // Full OFF
  } else if (duty >= 4096) {
    Wire.write(0x00); Wire.write(0x10); // Full ON
    Wire.write(0x00); Wire.write(0x00);
  } else {
    Wire.write(0x00); Wire.write(0x00);
    Wire.write(duty & 0xFF);
    Wire.write((duty >> 8) & 0x0F);
  }
  Wire.endTransmission();
}

// speed: -4096 ~ +4096
void setMotorLeft(int speed) {
  if (speed > 0) {
    pcaSetPWM(0, speed); pcaSetPWM(1, 0);
  } else if (speed < 0) {
    pcaSetPWM(0, 0); pcaSetPWM(1, -speed);
  } else {
    pcaSetPWM(0, 0); pcaSetPWM(1, 0);
  }
}

void setMotorRight(int speed) {
  if (speed > 0) {
    pcaSetPWM(2, speed); pcaSetPWM(3, 0);
  } else if (speed < 0) {
    pcaSetPWM(2, 0); pcaSetPWM(3, -speed);
  } else {
    pcaSetPWM(2, 0); pcaSetPWM(3, 0);
  }
}

void setup() {
  Serial.begin(115200);
  delay(1000);
  Serial.println("\n=== 彼岸 (Bian Rover) 蓝板 PCA9685 + 红板 V318 电机测试 ===");

  Wire.begin(I2C_SDA, I2C_SCL);
  Wire.beginTransmission(PCA9685_ADDR);
  uint8_t err = Wire.endTransmission();

  if (err == 0) {
    Serial.println("✅ 成功检测到蓝板 PCA9685 (地址 0x40)！");
    pcaInit();
  } else {
    Serial.printf("❌ 未检测到 PCA9685 (错误码 %d)！请检查 GPIO 1(SDA)、GPIO 2(SCL)、3.3V 与共地 GND！\n", err);
  }
}

void loop() {
  Serial.println("👉 1. 仅左轮正转 (60% 速度)");
  setMotorLeft(2500); setMotorRight(0);
  delay(2000);

  Serial.println("👉 2. 仅右轮正转 (60% 速度)");
  setMotorLeft(0); setMotorRight(2500);
  delay(2000);

  Serial.println("🚀 3. 双轮同时前进 (75% 速度)");
  setMotorLeft(3000); setMotorRight(3000);
  delay(2000);

  Serial.println("🔄 4. 双轮同时后退 (75% 速度)");
  setMotorLeft(-3000); setMotorRight(-3000);
  delay(2000);

  Serial.println("⏹️ 5. 停车休息 2 秒");
  setMotorLeft(0); setMotorRight(0);
  delay(2000);
}
