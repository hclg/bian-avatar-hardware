// Host only. No IDF, GPIO, serial or motor interface.
#include "guard.h"
#include <cassert>
#include <limits>

using namespace bian;

static void wiring_tests() {
    Wiring w;
    for (int pin : {0,1,2,3,4,5,6,7,10,11,12,13,14,15,16,17,18,19,20,26,32,37,40,45,46}) {
        w.front = pin;
        assert(!valid(w));
    }
    w.front = w.cliff = 8;
    assert(!valid(w));
    w.front = 9;
    w.la = 21;
    assert(!valid(w));
    w.lb = 38;
    assert(valid(w));
    w.imu = true;
    assert(!valid(w));
}

static void injection() {
    // Synthetic harness layout. No pin or threshold is a recommendation.
    Wiring w{true,8,9,21,38,47,48,1,30};
    assert(valid(w));
    Observation s{};
    const auto unknown = faults(s,w,500,false);
    assert((unknown & Missing) && (unknown & OutputUnknown) && (unknown & Stale));
    s.us = 100;
    s.front = s.cliff = Signal::Clear;
    s.counters = true;
    uint8_t raw[14]{};
    raw[4] = 0x40;
    raw[10] = 0xff;
    raw[11] = 0x7d;
    decode(raw,s);
    assert(s.az == 1 && s.gyro_y == -1);
    assert(faults(s,w,200,true) == Uncommissioned);
    assert(faults(s,w,99,true) & Stale);
    assert(faults(s,w,100101,true) & Stale);
    s.ax = 1; s.az = 0;
    assert(faults(s,w,500,true) & Tilt);
    s.ax = 0;
    assert(faults(s,w,500,true) & InvalidAcceleration);
    s.az = std::numeric_limits<float>::quiet_NaN();
    assert(faults(s,w,500,true) & InvalidAcceleration);
    s.cliff = s.front = Signal::Trip;
    s.counters = false;
    auto combined = faults(s,w,500,true);
    assert((combined & Cliff) && (combined & Obstacle) && (combined & EncoderUnknown));
    s.cliff = Signal::Unknown;
    assert(faults(s,w,500,true) & Missing);
}

// Dimensionless linear inverted pendulum about upright with a synthetic wheel
// velocity observation. Never included in the board build. No physical gains.
static double simulate(bool closed, bool dropout) {
    double angle=.03, angular_rate=0, wheel_rate=0;
    constexpr double dt=.002;
    for (int i=0;i<2500;++i) {
        if (dropout && i==40) return std::numeric_limits<double>::quiet_NaN();
        const double accel = closed ? 4*angle+3*angular_rate+.4*wheel_rate : 0;
        if (!std::isfinite(accel) || std::abs(accel)>.5 || std::abs(angle)>.4) return 1;
        angular_rate += (angle-accel)*dt;
        wheel_rate += accel*dt;
        angle += angular_rate*dt;
    }
    return std::abs(angle);
}

int main() {
    wiring_tests();
    injection();
    assert(simulate(false,false)>.4);
    assert(simulate(true,false)<.01);
    assert(!std::isfinite(simulate(true,true)));
}
