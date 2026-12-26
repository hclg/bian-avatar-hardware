#include "fixture.h"
#include "speaker_status.h"
#include "manual.h"
#include <cassert>
#include <climits>

using namespace bian;

struct Reading { uint16_t RangeMilliMeter; uint8_t RangeStatus; };
struct Fake {
    Reading data{};
    bool ready{true}, fail{}, stuck{};
    static int poll(Fake* p, uint8_t* out) { *out = p->ready; return 0; }
    static int read(Fake* p, Reading* out) { *out = p->data; return p->fail; }
    static int clear(Fake* p, uint32_t) { p->ready = false; return p->stuck; }
};
using Sensor = Vl53l0x<Fake*, Reading>;

int main() {
    struct Codec {
        int level;
        int output_volume() const { return level; }
    } codec{35};
    assert(SpeakerStatus(&codec) == R"({"audio_speaker":{"volume":35}})");
    for (int volume : {0, 100}) {
        codec.level = volume;
        assert(SpeakerStatus(&codec) == R"({"audio_speaker":{"volume":)" + std::to_string(volume) + "}}");
    }
    for (int volume : {-1, 101}) {
        codec.level = volume;
        assert(SpeakerStatus(&codec) == R"({"available":false})");
    }
    assert(SpeakerStatus<Codec>(nullptr) == R"({"available":false})");
    Fake front{{100, 0}}, floor{{50, 0}};
    Sensor a(&front, Fake::poll, Fake::read, Fake::clear);
    Sensor b(&floor, Fake::poll, Fake::read, Fake::clear);
    Wiring w{true,8,9,21,38,47,48,1,30};
    Observation old{}, good{};
    good.us = 20000;
    good.front = good.cliff = Signal::Clear;
    good.az = 1;
    good.imu = good.counters = old.counters = true;
    old.us = 10000;
    good.forward = a.sample(good.us);
    good.floor = b.sample(good.us);
    FixtureLimits limits{50,20,80,10,30,50000};
    assert(simulated_clear(good, old, w, limits, good.us, true));
    assert(!simulated_clear(good, old, w, {}, good.us, true));
    assert(!a.sample(20001).valid);
    front.ready = true;
    front.fail = true;
    assert(!a.sample(20002).valid);
    front.ready = true;
    front.fail = false;
    front.data.RangeStatus = 1;
    assert(!a.sample(20003).valid);
    front.ready = front.stuck = true;
    front.data.RangeStatus = 0;
    assert(!a.sample(20004).valid);
    front.ready = true;
    front.stuck = false;
    assert(!a.sample(20005).valid);

    for (int i = 0; i < 13; ++i) {
        Manual m;
        m.connect("fixture", 1);
        auto clear = [&](const Observation& s, int64_t now, bool ok) {
            return simulated_clear(s, old, w, limits, now, ok);
        };
        assert(m.request("fixture", 0, 1, "prepare", "", 20000, clear(good, 20000, true)));
        assert(m.request("fixture", 2, 2, "arm", "forward", 20001, clear(good, 20001, true)));
        assert(m.request("fixture", 2, 3, "pulse", "forward", 20002, clear(good, 20002, true)));
        auto bad = good;
        int now = 20003;
        switch (i) {
            case 0: bad.cliff = Signal::Trip; break;
            case 1: bad.forward.valid = false; break;
            case 2: bad.floor.mm = 81; break;
            case 3: bad.floor.mm = 19; break;
            case 4: bad.forward.mm = 49; break;
            case 5: bad.left = INT_MIN; break;
            case 6: bad.right = INT_MAX; break;
            case 7: bad.gyro_y = 31; break;
            case 8: bad.floor.us = old.us; break;
            case 9: bad.az = -1; break;
            case 10: bad.counters = false; break;
            case 11: now = 80000; break;
            case 12: break; // output failure
        }
        m.tick(now, clear(bad, now, i != 12));
        assert(!m.output.left && !m.output.right);
        assert(!m.request("fixture", 2, 4, "pulse", "forward", now + 1, true));
        assert(m.output.pulses == 1);
    }
}
