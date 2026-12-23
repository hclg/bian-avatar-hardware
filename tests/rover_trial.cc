#include "protocols/opus_frame.h"
#include "boot_policy.h"
#include <cassert>
#include <initializer_list>

int main() {
    using namespace bian;
    uint8_t v2[] = {0,2,0,0,0,0,0,0,0,0,0,7,0,0,0,2,1,2};
    uint8_t v3[] = {0,0,0,2,1,2};
    assert(opus(2,v2,sizeof(v2)).timestamp == 7);
    assert(opus(3,v3,sizeof(v3)).size == 2);
    assert(!opus(2,v2,sizeof(v2)-1).size && !opus(3,v3,2).size);
    assert(!opus(1,v3,0).size && !opus(0,v3,sizeof(v3)).size);
    enum class Transport { Timeout, DnsFailed, ConnectFailed, NetworkUnavailable, TlsFailed, AuthRejected };
    assert(unavailable(Transport::ConnectFailed));
    assert(!unavailable(Transport::TlsFailed) && !unavailable(Transport::AuthRejected));
    assert(standby_http(503) && !standby_http(401) && !standby_http(403) && !standby_http(302));
    for (int initial : {0, 1}) {
        for (bool hello : {true, false}) {
            int candidate = 1 - initial;
            int running = candidate;
            bool pending = true;
            for (bool expired : {false, true}) {
                switch (trial(pending, healthy(hello, 24000, 24000, 60), expired)) {
                    case Trial::Rollback: running = initial; pending = false; break;
                    case Trial::Accept: pending = false; break;
                    case Trial::Wait: break;
                }
            }
            assert(!pending && running == (hello ? candidate : initial));
        }
    }
    // Host model of interrupted updates. The bootloader transition on reset
    // while PENDING_VERIFY is an assumption, not a physical power-cut test.
    static_assert(kTrialUs == 180000000);
    enum class Cut { Writing, Verified, Selected, TrialBoot, Confirmed };
    for (int stable : {0,1}) {
        for (auto cut : {Cut::Writing,Cut::Verified,Cut::Selected,Cut::TrialBoot,Cut::Confirmed}) {
            int next = 1 - stable;
            bool attempted = cut >= Cut::Selected;
            int boot = attempted ? next : stable;
            if (cut == Cut::Selected) {
                assert(trial(true,false,false) == Trial::Wait);
                assert(trial(true,false,true) == Trial::Rollback);
                boot = stable; // first boot never achieved a valid hello
            } else if (cut == Cut::TrialBoot) {
                boot = stable; // assumed reset while pending verification
            } else if (cut == Cut::Confirmed) {
                assert(trial(true,healthy(true,24000,24000,60),false) == Trial::Accept);
                assert(trial(false,false,true) == Trial::Wait);
            }
            assert(boot == (cut == Cut::Confirmed ? next : stable));
            if (cut >= Cut::Selected) assert(attempted);
        }
    }
    assert(!healthy(true, 16000, 24000, 60));
    assert(!healthy(true, 24000, 24000, 0));
    assert(trial(true, true, true) == Trial::Rollback);
}
