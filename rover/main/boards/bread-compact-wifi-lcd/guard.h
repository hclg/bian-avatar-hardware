#pragma once
#include "range.h"
#include <array>
#include <cmath>
#include <cstdint>

namespace bian {
// Optional diagnostics only. Neither a clear input nor a responding I2C address
// demonstrates that the vehicle is safe to move.
struct Wiring {
    bool imu{};
    int cliff{-1}, front{-1}, la{-1}, lb{-1}, ra{-1}, rb{-1};
    int upright_z{};       // +1/-1 after confirming the actual mount
    int tilt_limit_deg{};  // measured fixture limit; zero means unconfigured
};

constexpr bool input_pin(int n) {
    // Conservative subset. Exclude boot straps, flash/PSRAM, debug, UART/USB,
    // all V1.5 peripherals, GPIO18 lamp and non-existent S3 pins.
    return n == 8 || n == 9 || n == 21 || n == 38 || n == 47 || n == 48;
}

constexpr bool valid(const Wiring& w) {
    const int pins[] = {w.cliff, w.front, w.la, w.lb, w.ra, w.rb};
    for (int i = 0; i < 6; ++i) {
        if (pins[i] == -1) continue;
        if (!input_pin(pins[i])) return false;
        for (int j = 0; j < i; ++j) if (pins[i] == pins[j]) return false;
    }
    if ((w.la == -1) != (w.lb == -1) || (w.ra == -1) != (w.rb == -1)) return false;
    return !w.imu || ((w.upright_z == 1 || w.upright_z == -1) &&
                      w.tilt_limit_deg > 0 && w.tilt_limit_deg < 90);
}

enum class Signal { Unknown, Clear, Trip };
enum Fault : unsigned {
    Missing = 1, Tilt = 2, Cliff = 4, Obstacle = 8, InvalidAcceleration = 16,
    Stale = 32, EncoderUnknown = 64, OutputUnknown = 128, Uncommissioned = 256
};

struct Observation {
    int64_t us{};
    Signal cliff{}, front{};
    bool imu{}, counters{};
    int left{}, right{};
    float ax{}, ay{}, az{}, gyro_y{};
    Range forward{}, floor{};
};

inline int word(const uint8_t* p) {
    const int v = p[0] * 256 + p[1];
    return v >= 32768 ? v - 65536 : v;
}

inline void decode(const uint8_t (&raw)[14], Observation& s) {
    s.ax = word(raw) / 16384.f;
    s.ay = word(raw + 2) / 16384.f;
    s.az = word(raw + 4) / 16384.f;
    s.gyro_y = word(raw + 10) / 131.f;
    s.imu = true;
}

inline unsigned faults(const Observation& s, const Wiring& w, int64_t now, bool pca) {
    unsigned flags = Uncommissioned;
    if (!pca) flags |= OutputUnknown;
    if (!s.counters) flags |= EncoderUnknown;
    if (s.us <= 0 || now < s.us || now - s.us > 100000) flags |= Stale;
    if (s.cliff == Signal::Trip) flags |= Cliff;
    if (s.front == Signal::Trip) flags |= Obstacle;
    if (!valid(w) || !s.imu || !w.imu || s.front == Signal::Unknown || s.cliff == Signal::Unknown)
        flags |= Missing;
    if (w.imu && s.imu) {
        const float norm = std::sqrt(s.ax*s.ax + s.ay*s.ay + s.az*s.az);
        if (!std::isfinite(norm) || norm < .75f || norm > 1.25f || !std::isfinite(s.gyro_y))
            flags |= InvalidAcceleration;
        else if (s.az*w.upright_z <= norm*std::cos(w.tilt_limit_deg*.01745329252f))
            flags |= Tilt;
    }
    return flags;
}
}
