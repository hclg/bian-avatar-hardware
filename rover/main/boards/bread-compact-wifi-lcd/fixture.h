#pragma once
#include "guard.h"

namespace bian {
// Simulation-only acceptance envelope. No PWM, device handle or GPIO operations.
struct FixtureLimits {
    int front_min{}, floor_min{}, floor_max{}, max_delta{}, max_rate{};
    int64_t max_age{};
};

inline bool simulated_clear(const Observation& s, const Observation& prev, const Wiring& w,
                            const FixtureLimits& limits, int64_t now, bool output_ok) {
    if (!output_ok || !prev.counters || prev.us <= 0 || prev.us >= s.us ||
        limits.front_min <= 0 || limits.floor_min <= 0 || limits.floor_max <= limits.floor_min ||
        limits.max_delta <= 0 || limits.max_rate <= 0 || limits.max_age <= 0 ||
        now - prev.us > limits.max_age || std::abs(s.gyro_y) >= limits.max_rate ||
        faults(s, w, now, output_ok) != Uncommissioned) return false;
    for (auto d : {s.forward, s.floor}) {
        if (!d.valid || d.us <= prev.us || d.us > now || now - d.us > limits.max_age) return false;
    }
    if (s.forward.mm <= limits.front_min || s.floor.mm <= limits.floor_min ||
        s.floor.mm >= limits.floor_max) return false;
    const auto dl = static_cast<int64_t>(s.left) - prev.left;
    const auto dr = static_cast<int64_t>(s.right) - prev.right;
    return std::abs(dl) <= limits.max_delta && std::abs(dr) <= limits.max_delta;
}

#ifdef CONFIG_BIAN_SIM_MANUAL
// Synthetic fixture never changes the physical guard state.
inline bool fixture_ready(int64_t now) {
    Observation s{};
    s.us = now;
    s.front = s.cliff = Signal::Clear;
    s.imu = s.counters = true;
    s.az = 1;
    s.forward = {100, now, true};
    s.floor = {50, now, true};
    auto prev = s;
    prev.us -= 20000;
    Wiring w{};
    w.imu = true;
    w.upright_z = 1;
    w.tilt_limit_deg = 30;
    return simulated_clear(s, prev, w, {50, 20, 80, 10, 30, 50000}, now, true);
}
#endif
}
