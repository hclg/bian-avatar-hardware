#include "rover_chassis.h"
#include "voice_path.h"
#include "config.h"
#include "fixture.h"
#include "settings.h"

#include <algorithm>
#include <cmath>
#include <cstdio>

#include <cJSON.h>
#include <esp_log.h>
#include <esp_rom_sys.h>
#include <esp_timer.h>
#include <esp_random.h>

#define TAG "RoverChassis"

// PCA9685 Registers
static constexpr uint8_t PCA9685_MODE1 = 0x00;
static constexpr uint8_t PCA9685_MODE2 = 0x01;
static constexpr uint8_t PCA9685_LED0_ON_L = 0x06;
static constexpr uint8_t PCA9685_ALL_LED_ON_L = 0xFA;
static constexpr uint8_t PCA9685_PRESCALE = 0xFE;

static constexpr uint8_t MODE1_RESTART = 0x80;
static constexpr uint8_t MODE1_AI = 0x20;
static constexpr uint8_t MODE1_SLEEP = 0x10;
static constexpr uint8_t MODE2_OUTDRV = 0x04;

static constexpr int TICK_MS = 20;
constexpr bian::Wiring kWiring = {
#ifdef CONFIG_BIAN_IMU
    true,
#else
    false,
#endif
    CONFIG_BIAN_CLIFF, CONFIG_BIAN_FRONT, CONFIG_BIAN_LA, CONFIG_BIAN_LB,
    CONFIG_BIAN_RA, CONFIG_BIAN_RB, CONFIG_BIAN_UP_Z, CONFIG_BIAN_TILT
};
static_assert(bian::valid(kWiring), "Unverified IMU, partial encoder or reserved/duplicate GPIO");
static_assert(ROVER_CH_AIN1 == 0 && ROVER_CH_AIN2 == 1 && ROVER_CH_BIN1 == 2 && ROVER_CH_BIN2 == 3);
static_assert(ROVER_I2C_SDA_PIN == 1 && ROVER_I2C_SCL_PIN == 2 && ROVER_PCA9685_ADDR == 0x40);

RoverChassis& RoverChassis::GetInstance() {
    static RoverChassis instance;
    return instance;
}

void RoverChassis::LoadCalibration() {
    Settings s("rover", false);
    cal_.left_invert = s.GetInt("l_inv", 0) != 0;
    cal_.right_invert = s.GetInt("r_inv", 0) != 0;
    cal_.left_trim_pct = std::clamp<int>(s.GetInt("l_trim", 100), 50, 150);
    cal_.right_trim_pct = std::clamp<int>(s.GetInt("r_trim", 100), 50, 150);
    cal_.max_speed_pct = std::clamp<int>(s.GetInt("max_spd", 100), 30, 100);
}

void RoverChassis::SaveCalibrationLocked() {
    Settings s("rover", true);
    s.SetInt("l_inv", cal_.left_invert ? 1 : 0);
    s.SetInt("r_inv", cal_.right_invert ? 1 : 0);
    s.SetInt("l_trim", cal_.left_trim_pct);
    s.SetInt("r_trim", cal_.right_trim_pct);
    s.SetInt("max_spd", cal_.max_speed_pct);
}

void RoverChassis::Initialize(gpio_num_t sda_pin, gpio_num_t scl_pin, uint8_t pca_addr, int pwm_freq_hz) {
    std::lock_guard<std::mutex> lock(mutex_);
    if (i2c_ready_) {
        return;
    }

    pca_addr_ = pca_addr;
    pwm_freq_hz_ = std::clamp(pwm_freq_hz, 40, 1500);
    LoadCalibration();

    i2c_master_bus_config_t bus_cfg = {};
    bus_cfg.i2c_port = I2C_NUM_0;
    bus_cfg.sda_io_num = sda_pin;
    bus_cfg.scl_io_num = scl_pin;
    bus_cfg.clk_source = I2C_CLK_SRC_DEFAULT;
    bus_cfg.glitch_ignore_cnt = 7;
    bus_cfg.flags.enable_internal_pullup = true;

    esp_err_t err = i2c_new_master_bus(&bus_cfg, &i2c_bus_);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "Failed to init I2C0 (SDA=%d, SCL=%d): %s", (int)sda_pin, (int)scl_pin, esp_err_to_name(err));
        return;
    }
    i2c_ready_ = true;

    i2c_device_config_t dev_cfg = {};
    dev_cfg.dev_addr_length = I2C_ADDR_BIT_LEN_7;
    dev_cfg.device_address = pca_addr_;
    dev_cfg.scl_speed_hz = ROVER_I2C_FREQ_HZ;
    err = i2c_master_bus_add_device(i2c_bus_, &dev_cfg, &pca_dev_);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "Failed to register PCA9685 at 0x%02X: %s", pca_addr_, esp_err_to_name(err));
    }

    // Probe PCA9685 + Phase 2 sensors (VL53L0X 0x29, AHT20 0x38, MPU6050 0x68)
    pca_online_ = (i2c_master_probe(i2c_bus_, pca_addr_, 50) == ESP_OK);
    tof_online_ = (i2c_master_probe(i2c_bus_, 0x29, 30) == ESP_OK);
    aht20_online_ = (i2c_master_probe(i2c_bus_, 0x38, 30) == ESP_OK);
    mpu6050_online_ = (i2c_master_probe(i2c_bus_, 0x68, 30) == ESP_OK);

    if (pca_online_) {
        pca_online_ = InitPca9685Locked();
    } else {
        ESP_LOGW(TAG, "PCA9685 (0x%02X) not detected on boot (battery switch off? Will auto-probe on move)", pca_addr_);
    }

    ESP_LOGI(TAG, "I2C0 ready (SDA=%d SCL=%d): PCA9685=%d ToF=%d AHT20=%d MPU6050=%d",
             (int)sda_pin, (int)scl_pin, (int)pca_online_, (int)tof_online_, (int)aht20_online_, (int)mpu6050_online_);

    sensors_.begin(i2c_bus_, kWiring);
    if (motion_task_ == nullptr) {
        xTaskCreate(
            [](void* arg) {
                static_cast<RoverChassis*>(arg)->MotionTaskLoop();
                vTaskDelete(nullptr);
            },
            "rover_motion", 4096, this, 3, &motion_task_);
    }
}

bool RoverChassis::ProbeDevices() {
    std::lock_guard<std::mutex> lock(mutex_);
    if (!i2c_ready_ || i2c_bus_ == nullptr) {
        return false;
    }
    bool was_online = pca_online_;
    pca_online_ = (i2c_master_probe(i2c_bus_, pca_addr_, 50) == ESP_OK);
    tof_online_ = (i2c_master_probe(i2c_bus_, 0x29, 30) == ESP_OK);
    aht20_online_ = (i2c_master_probe(i2c_bus_, 0x38, 30) == ESP_OK);
    mpu6050_online_ = (i2c_master_probe(i2c_bus_, 0x68, 30) == ESP_OK);
    if (pca_online_ && !was_online) {
        pca_online_ = InitPca9685Locked();
    }
    return pca_online_;
}

bool RoverChassis::WritePcaRegLocked(uint8_t reg, uint8_t val) {
    if (!pca_dev_) {
        return false;
    }
    uint8_t buf[2] = {reg, val};
    esp_err_t err = i2c_master_transmit(pca_dev_, buf, sizeof(buf), 50);
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "PCA9685 write reg 0x%02X failed: %s", reg, esp_err_to_name(err));
        pca_online_ = false;
        return false;
    }
    return true;
}

bool RoverChassis::ReadPcaRegLocked(uint8_t reg, uint8_t& val) const {
    if (!pca_dev_) {
        return false;
    }
    esp_err_t err = i2c_master_transmit_receive(pca_dev_, &reg, 1, &val, 1, 50);
    return err == ESP_OK;
}

bool RoverChassis::SetPcaChannelLocked(uint8_t ch, uint16_t on_val, uint16_t off_val) {
    if (!pca_dev_ || ch >= 16) {
        return false;
    }
    uint8_t reg = static_cast<uint8_t>(PCA9685_LED0_ON_L + 4 * ch);
    uint8_t buf[5] = {
        reg,
        static_cast<uint8_t>(on_val & 0xFF),
        static_cast<uint8_t>((on_val >> 8) & 0x1F),
        static_cast<uint8_t>(off_val & 0xFF),
        static_cast<uint8_t>((off_val >> 8) & 0x1F),
    };
    esp_err_t err = i2c_master_transmit(pca_dev_, buf, sizeof(buf), 50);
    if (err != ESP_OK) {
        pca_online_ = false;
        return false;
    }
    return true;
}

bool RoverChassis::InitPca9685Locked() {
    if (!pca_dev_) {
        return false;
    }
    // Prescale = round(25MHz / (4096 * freq)) - 1
    int prescale = static_cast<int>(std::lround(25000000.0 / (4096.0 * pwm_freq_hz_))) - 1;
    prescale = std::clamp(prescale, 3, 255);

    if (!WritePcaRegLocked(PCA9685_MODE1, MODE1_SLEEP | MODE1_AI)) return false;
    esp_rom_delay_us(500);
    if (!WritePcaRegLocked(PCA9685_PRESCALE, static_cast<uint8_t>(prescale))) return false;
    if (!WritePcaRegLocked(PCA9685_MODE2, MODE2_OUTDRV)) return false;
    if (!WritePcaRegLocked(PCA9685_MODE1, MODE1_AI)) return false;
    // PCA9685 datasheet mandates >=500us oscillator startup wait after clearing SLEEP.
    // Note: CONFIG_FREERTOS_HZ=100 means pdMS_TO_TICKS(2)==0, so use esp_rom_delay_us + 10ms!
    esp_rom_delay_us(2000);
    vTaskDelay(pdMS_TO_TICKS(10));
    if (!WritePcaRegLocked(PCA9685_MODE1, MODE1_RESTART | MODE1_AI)) return false;
    esp_rom_delay_us(1000);

    // Zero all 16 channels immediately (full OFF bit = 0x1000)
    uint8_t all_off[5] = {PCA9685_ALL_LED_ON_L, 0x00, 0x00, 0x00, 0x10};
    if (i2c_master_transmit(pca_dev_, all_off, sizeof(all_off), 50) != ESP_OK) return false;

    uint8_t rb_mode1 = 0xFF, rb_pre = 0xFF;
    ReadPcaRegLocked(PCA9685_MODE1, rb_mode1);
    ReadPcaRegLocked(PCA9685_PRESCALE, rb_pre);

    pca_online_ = true;
    ESP_LOGI(TAG, "PCA9685 initialized at 0x%02X (%d Hz, prescale=%d, readback MODE1=0x%02X PRE=%u)",
             pca_addr_, pwm_freq_hz_, prescale, rb_mode1, rb_pre);
    return true;
}

void RoverChassis::ApplyMotorPwmLocked(int left_pct, int right_pct, bool active_brake) {
    if (!pca_online_) {
        return;
    }

    // No unverified H-bridge truth table or transient active-brake pulses.
    // Uncommissioned hardware only accepts a request to switch all PWM outputs off.
    if (left_pct != 0 || right_pct != 0) {
        queue_.clear();
        step_active_ = false;
    }
    for (uint8_t ch = 0; ch < 4; ++ch) {
        if (!SetPcaChannelLocked(ch, 0, 0x1000)) pca_online_ = false;
    }
}

void RoverChassis::MotionTaskLoop() {
    while (true) {
        vTaskDelay(pdMS_TO_TICKS(TICK_MS));
        // A single, bounded I2C read outside the command mutex. The IDF bus driver
        // serializes transfers. No network or model call is part of this path.
        auto observation = sensors_.sample();
        std::lock_guard<std::mutex> lock(mutex_);
        last_sample_ = observation;
#ifdef CONFIG_BIAN_SIM_MANUAL
        const auto sim_time = esp_timer_get_time();
        manual_.tick(sim_time, !sleeping_ && bian::fixture_ready(sim_time));
#endif
        const auto flags = bian::faults(last_sample_, kWiring, esp_timer_get_time(), pca_online_);
        if (flags && (step_active_ || cur_left_pct_ || cur_right_pct_ || !queue_.empty())) {
            queue_.clear();
            step_active_ = false;
            cur_left_pct_ = cur_right_pct_ = 0;
            active_action_ = "interlocked";
            ApplyMotorPwmLocked(0, 0, false);
        }
    }
}

bool RoverChassis::DriveRaw(int left_pct, int right_pct, int duration_ms, bool active_brake) {
    return false;  // Never translate simulated pulses into physical drive.
}

bool RoverChassis::Move(const std::string& direction, int speed_pct, int duration_ms) {
    if (direction != "stop" && direction != "brake") return false;
    Stop(false);
    return GetStatus().pwm_off;
}

void RoverChassis::Stop(bool active_brake) {
    std::lock_guard<std::mutex> lock(mutex_);
    manual_.stop();
    queue_.clear();
    step_active_ = false;
    current_step_ = {0, 0, 0, false};
    cur_left_pct_ = 0;
    cur_right_pct_ = 0;
    active_action_ = "idle";
    ApplyMotorPwmLocked(0, 0, active_brake);
    if (active_brake) {
        vTaskDelay(pdMS_TO_TICKS(60));
        ApplyMotorPwmLocked(0, 0, false);
    }
}

void RoverChassis::ManualSession(const std::string& session) {
    std::lock_guard<std::mutex> lock(mutex_);
    if (session.empty()) manual_.disconnect();
    else manual_.connect(session, esp_random());
}

std::string RoverChassis::ManualFrame(const std::string& session, const std::string& op,
                                      const std::string& action, uint32_t seq, uint32_t fence) {
    if (op == "stop") EmergencyStop();
    std::lock_guard<std::mutex> lock(mutex_);
    bool accepted = op == "stop";
#ifdef CONFIG_BIAN_SIM_MANUAL
    // No link from SimOutput to PCA, even in this explicitly synthetic build.
    const auto now = esp_timer_get_time();
    if (!accepted) accepted = manual_.request(session, fence, seq, op, action,
        now, motion_task_ && !sleeping_ && bian::fixture_ready(now));
#endif
    return "{\"type\":\"manual_ack\",\"session_id\":\"" + session +
        "\",\"seq\":" + std::to_string(seq) + ",\"fence\":" + std::to_string(manual_.fence()) +
        ",\"ok\":" + (accepted ? "true" : "false") +
        ",\"left\":" + std::to_string(manual_.output.left) +
        ",\"right\":" + std::to_string(manual_.output.right) + "}";
}

void RoverChassis::EmergencyStop() {
    Stop(false);
    ESP_LOGW(TAG, "PWM off requested; check output readback");
}

void RoverChassis::SetSleep(bool sleep) {
    std::lock_guard<std::mutex> lock(mutex_);
    manual_.stop();
    if (sleep) {
        queue_.clear();
        step_active_ = false;
        current_step_ = {0, 0, 0, false};
        cur_left_pct_ = 0;
        cur_right_pct_ = 0;
        active_action_ = "sleep";
        if (pca_online_) {
            ApplyMotorPwmLocked(0, 0, false);
            WritePcaRegLocked(PCA9685_MODE1, MODE1_SLEEP | MODE1_AI);
        }
        sleeping_ = true;
        ESP_LOGI(TAG, "PCA9685 entered low-power sleep mode");
    } else {
        sleeping_ = false;
        active_action_ = "idle";
        if (i2c_ready_ && i2c_bus_ && i2c_master_probe(i2c_bus_, pca_addr_, 50) == ESP_OK) {
            pca_online_ = InitPca9685Locked();
        }
        ESP_LOGI(TAG, "PCA9685 woke up from sleep mode");
    }
}

bool RoverChassis::IsSleeping() const {
    std::lock_guard<std::mutex> lock(mutex_);
    return sleeping_;
}

bool RoverChassis::PerformAction(const std::string& action_name) {
    return false;  // No motor authorization protocol on this board.
}

bool RoverChassis::SetChannelPwm(uint8_t channel, uint16_t duty_12bit) {
    return false;  // No motor authorization protocol on this board.
}

bool RoverChassis::SetPwmFrequency(int freq_hz) {
    return false;  // No motor authorization protocol on this board.
}

void RoverChassis::SetCalibration(const RoverCalibration& cal) {
    std::lock_guard<std::mutex> lock(mutex_);
    cal_.left_invert = cal.left_invert;
    cal_.right_invert = cal.right_invert;
    cal_.left_trim_pct = std::clamp(cal.left_trim_pct, 50, 150);
    cal_.right_trim_pct = std::clamp(cal.right_trim_pct, 50, 150);
    cal_.max_speed_pct = std::clamp(cal.max_speed_pct, 30, 100);
    SaveCalibrationLocked();
    ESP_LOGI(TAG, "Saved rover calibration: l_inv=%d r_inv=%d l_trim=%d r_trim=%d max_spd=%d",
             (int)cal_.left_invert, (int)cal_.right_invert, cal_.left_trim_pct, cal_.right_trim_pct, cal_.max_speed_pct);
}

RoverCalibration RoverChassis::GetCalibration() const {
    std::lock_guard<std::mutex> lock(mutex_);
    return cal_;
}

RoverStatus RoverChassis::GetStatus() const {
    std::lock_guard<std::mutex> lock(mutex_);
    RoverStatus st;
    st.sample = last_sample_;
    st.faults = bian::faults(last_sample_, kWiring, esp_timer_get_time(), pca_online_);
    st.i2c_ready = i2c_ready_;
    st.pca9685_online = pca_online_;
    st.tof_online = tof_online_;
    st.aht20_online = aht20_online_;
    st.mpu6050_online = mpu6050_online_;
    st.moving = step_active_;
    st.cur_left_pct = cur_left_pct_;
    st.cur_right_pct = cur_right_pct_;
    st.pwm_freq_hz = pwm_freq_hz_;
    if (pca_online_) {
        st.pwm_off = true;
        for (unsigned ch = 0; ch < 4; ++ch) {
            uint8_t off = 0;
            if (!ReadPcaRegLocked(PCA9685_LED0_ON_L + ch * 4 + 3, off) || !(off & 0x10)) {
                st.pwm_off = false;
                break;
            }
        }
        ReadPcaRegLocked(PCA9685_MODE1, st.pca_mode1);
        ReadPcaRegLocked(PCA9685_PRESCALE, st.pca_prescale);
    }
    st.active_action = active_action_;
    st.cal = cal_;
    return st;
}

std::string RoverChassis::GetStatusJson() const {
    RoverStatus st = GetStatus();
    cJSON* root = cJSON_CreateObject();
    cJSON_AddBoolToObject(root, "motion_enabled", false);
    // Volatile aggregate counters only on explicit status query. Never upload audio here.
    const auto& voice = bian::voice_path();
    cJSON_AddStringToObject(root, "uplink", voice.capability);
    cJSON_AddBoolToObject(root, "voice_stop_protection", false);
    cJSON_AddBoolToObject(root, "uplink_open", voice.epoch(bian::audio_ms()) != 0);
    cJSON_AddNumberToObject(root, "mic_chunks", voice.captured.load());
    cJSON_AddNumberToObject(root, "mic_errors", voice.read_failed.load());
    cJSON_AddNumberToObject(root, "opus_encoded", voice.encoded.load());
    cJSON_AddNumberToObject(root, "voice_drops", voice.dropped.load());
    cJSON_AddNumberToObject(root, "ws_sent", voice.sent.load());
    cJSON_AddNumberToObject(root, "button_stops", voice.local.load());
    cJSON_AddNumberToObject(root, "guard_faults", st.faults);
    if (st.sample.forward.valid)
        cJSON_AddNumberToObject(root, "last_front_mm", st.sample.forward.mm);
    if (st.sample.floor.valid)
        cJSON_AddNumberToObject(root, "last_floor_mm", st.sample.floor.mm);
    cJSON_AddBoolToObject(root, "imu_sample", st.sample.imu);
    if (st.sample.imu) {
        cJSON_AddNumberToObject(root, "accel_z_g", st.sample.az);
        cJSON_AddNumberToObject(root, "gyro_y_dps", st.sample.gyro_y);
    }
    if (st.sample.counters) {
        cJSON_AddNumberToObject(root, "encoder_left_raw", st.sample.left);
        cJSON_AddNumberToObject(root, "encoder_right_raw", st.sample.right);
    }
    cJSON_AddBoolToObject(root, "i2c_ready", st.i2c_ready);
    cJSON_AddBoolToObject(root, "pca9685_online", st.pca9685_online);
    cJSON_AddNumberToObject(root, "pca_mode1", st.pca_mode1);
    cJSON_AddNumberToObject(root, "pca_prescale", st.pca_prescale);
    cJSON_AddBoolToObject(root, "pca_awake", st.pca9685_online && ((st.pca_mode1 & MODE1_SLEEP) == 0));
    cJSON_AddBoolToObject(root, "tof_online", st.tof_online);
    cJSON_AddBoolToObject(root, "aht20_online", st.aht20_online);
    cJSON_AddBoolToObject(root, "mpu6050_online", st.mpu6050_online);
    cJSON_AddBoolToObject(root, "moving", st.moving);
    cJSON_AddBoolToObject(root, "pwm_off", st.pwm_off);
    cJSON_AddNumberToObject(root, "cur_left_pct", st.cur_left_pct);
    cJSON_AddNumberToObject(root, "cur_right_pct", st.cur_right_pct);
    cJSON_AddNumberToObject(root, "pwm_freq_hz", st.pwm_freq_hz);
    cJSON_AddStringToObject(root, "active_action", st.active_action.c_str());

    cJSON* cal = cJSON_CreateObject();
    cJSON_AddBoolToObject(cal, "left_invert", st.cal.left_invert);
    cJSON_AddBoolToObject(cal, "right_invert", st.cal.right_invert);
    cJSON_AddNumberToObject(cal, "left_trim_pct", st.cal.left_trim_pct);
    cJSON_AddNumberToObject(cal, "right_trim_pct", st.cal.right_trim_pct);
    cJSON_AddNumberToObject(cal, "max_speed_pct", st.cal.max_speed_pct);
    cJSON_AddItemToObject(root, "calibration", cal);

    char* str = cJSON_PrintUnformatted(root);
    std::string out(str ? str : "{}");
    if (str) cJSON_free(str);
    cJSON_Delete(root);
    return out;
}
