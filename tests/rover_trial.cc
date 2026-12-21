#include "boot_policy.h"
#include <cassert>
#include <initializer_list>

int main() {
    using namespace bian;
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
    assert(!healthy(true, 16000, 24000, 60));
    assert(!healthy(true, 24000, 24000, 0));
    assert(trial(true, true, true) == Trial::Rollback);
}
