#pragma once
#include <cstdint>

namespace bian {
struct Range {
    uint16_t mm{};
    int64_t us{};
    bool valid{};
};

struct RangeBus {
    virtual ~RangeBus() = default;
    virtual Range sample(int64_t now) = 0;
};

// Adapter for a caller-initialised, calibrated VL53L0X in continuous mode.
// Keep the vendor API, bus/enable pins and timing outside the board defaults.
// The same signatures can be supplied by a simulated bus.
template<class Device, class Reading>
class Vl53l0x final : public RangeBus {
    Device dev_;
    int (*ready_)(Device, uint8_t*);
    int (*read_)(Device, Reading*);
    int (*clear_)(Device, uint32_t);
    bool failed_{};
public:
    Vl53l0x(Device dev, int (*ready)(Device, uint8_t*), int (*read)(Device, Reading*),
             int (*clear)(Device, uint32_t))
        : dev_(dev), ready_(ready), read_(read), clear_(clear) {}
    Range sample(int64_t now) override {
        if (!dev_ || failed_ || !ready_ || !read_ || !clear_ || now <= 0) return {};
        uint8_t ready{};
        if (ready_(dev_, &ready) != 0 || ready != 1) return {};
        Reading r{};
        const bool read = read_(dev_, &r) == 0;
        // A failed acknowledgement may leave the same sample pending indefinitely.
        if (clear_(dev_, 0) != 0) failed_ = true;
        if (!read || failed_ || r.RangeStatus != 0 || !r.RangeMilliMeter) return {};
        return {r.RangeMilliMeter, now, true};
    }
};
}
