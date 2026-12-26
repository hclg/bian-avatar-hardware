#pragma once
#include "guard.h"
#include <driver/i2c_master.h>
#include <driver/pulse_cnt.h>

namespace bian {
class SensorPort {
 public:
    // Bind only before begin(), with independent bus/address selection and lifetime.
    bool attach(RangeBus& front, RangeBus& floor) {
        if (ready_ || &front == &floor) return false;
        forward_ = &front;
        floor_ = &floor;
        return true;
    }
    void begin(i2c_master_bus_handle_t bus, Wiring wiring);
    Observation sample();
    const Wiring& wiring() const { return wiring_; }
 private:
    RangeBus* forward_{};
    RangeBus* floor_{};
    Wiring wiring_{};
    i2c_master_dev_handle_t imu_{};
    pcnt_unit_handle_t left_{}, right_{};
    bool ready_{}, counters_{};
};
}
