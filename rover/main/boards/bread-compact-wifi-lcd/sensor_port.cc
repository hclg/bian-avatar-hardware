#include "sensor_port.h"
#include <driver/gpio.h>
#include <esp_timer.h>

namespace bian {
namespace {
bool counter(int a, int b, pcnt_unit_handle_t& unit) {
    if (a < 0 || b < 0) return false;
    pcnt_unit_config_t config{};
    config.high_limit = 30000;
    config.low_limit = -30000;
    config.flags.accum_count = 1;
    if (pcnt_new_unit(&config, &unit) != ESP_OK) return false;
    pcnt_chan_config_t channel{};
    // Count A edges only, invert direction according to B. No distance estimate.
    channel.edge_gpio_num = a;
    channel.level_gpio_num = b;
    pcnt_channel_handle_t input{};
    return pcnt_new_channel(unit, &channel, &input) == ESP_OK &&
        pcnt_channel_set_edge_action(input, PCNT_CHANNEL_EDGE_ACTION_INCREASE,
                                     PCNT_CHANNEL_EDGE_ACTION_DECREASE) == ESP_OK &&
        pcnt_channel_set_level_action(input, PCNT_CHANNEL_LEVEL_ACTION_KEEP,
                                      PCNT_CHANNEL_LEVEL_ACTION_INVERSE) == ESP_OK &&
        pcnt_unit_add_watch_point(unit, config.high_limit) == ESP_OK &&
        pcnt_unit_add_watch_point(unit, config.low_limit) == ESP_OK &&
        pcnt_unit_enable(unit) == ESP_OK && pcnt_unit_clear_count(unit) == ESP_OK &&
        pcnt_unit_start(unit) == ESP_OK;
}

Signal contact(int pin) {
    if (pin < 0) return Signal::Unknown;
    // Normally closed to ground. Open wire and alarm both mean TRIP.
    return gpio_get_level(static_cast<gpio_num_t>(pin)) ? Signal::Trip : Signal::Clear;
}
}

void SensorPort::begin(i2c_master_bus_handle_t bus, Wiring w) {
    if (!valid(w)) return;
    wiring_ = w;
    for (int pin : {w.cliff, w.front}) {
        if (pin < 0) continue;
        gpio_config_t cfg{};
        cfg.pin_bit_mask = 1ULL << pin;
        cfg.mode = GPIO_MODE_INPUT;
        cfg.pull_up_en = GPIO_PULLUP_ENABLE;
        if (gpio_config(&cfg) != ESP_OK) return;
    }
    counters_ = counter(w.la, w.lb, left_) && counter(w.ra, w.rb, right_);
    ready_ = true;
    if (!w.imu) return;
    i2c_device_config_t cfg{};
    cfg.device_address = 0x68;
    cfg.scl_speed_hz = 400000;
    cfg.dev_addr_length = I2C_ADDR_BIT_LEN_7;
    i2c_master_dev_handle_t dev{};
    if (i2c_master_bus_add_device(bus, &cfg, &dev) != ESP_OK) return;
    const uint8_t reg = 0x75;
    uint8_t who{};
    if (i2c_master_transmit_receive(dev, &reg, 1, &who, 1, 10) != ESP_OK || who != 0x68) return;
    // MPU-6050 only. Set awake, +/-250 degrees/s and +/-2g explicitly.
    const uint8_t setup[][2] = {{0x6b, 0x01}, {0x1b, 0}, {0x1c, 0}};
    for (const auto& packet : setup)
        if (i2c_master_transmit(dev, packet, sizeof(packet), 10) != ESP_OK) return;
    imu_ = dev;
}

Observation SensorPort::sample() {
    Observation s;
    if (!ready_) return s;
    s.us = esp_timer_get_time();
    s.cliff = contact(wiring_.cliff);
    s.front = contact(wiring_.front);
    s.counters = counters_ && pcnt_unit_get_count(left_, &s.left) == ESP_OK &&
                 pcnt_unit_get_count(right_, &s.right) == ESP_OK;
    if (forward_) s.forward = forward_->sample(s.us);
    if (floor_) s.floor = floor_->sample(s.us);
    uint8_t data[14]{};
    const uint8_t reg = 0x3b;
    if (imu_ && i2c_master_transmit_receive(imu_, &reg, 1, data, sizeof(data), 10) == ESP_OK)
        decode(data, s);
    return s;
}
}
