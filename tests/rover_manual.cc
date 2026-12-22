#include "manual.h"
#include <cassert>
#include <chrono>
#include <iostream>

int main(int argc, char**) {
    bian::Manual m;
    if (argc == 1) {
        for (int i = 0; i < 1000; ++i) {
            m.connect("session", i);
            assert(m.request("session", 0, 1, "prepare", "", 1, true));
            auto token = m.fence();
            assert(!m.request("old", token, 2, "arm", "forward", 2, true));
            assert(m.request("session", token, 2, "arm", "forward", 2, true));
            assert(!m.request("session", token, 2, "pulse", "forward", 2, true));
            auto count = m.output.pulses;
            switch (i % 5) {
                case 0: m.stop(); break;
                case 1: m.disconnect(); break;
                case 2: m.tick(300002, true); break;
                case 3: m.tick(3, false); break;
                case 4: m.connect("next", i + 100); break;
            }
            // Exercise stop/fault/session fencing before natural timeout as well.
            const auto now = i % 5 == 2 ? 300003 : 4;
            assert(!m.request("session", token, 3, "pulse", "forward", now, true));
            assert(m.output.pulses == count && !m.output.left && !m.output.right);
        }
        m.connect("s", 7);
        assert(m.request("s", 0, 1, "prepare", "", 1, true));
        assert(!m.request("s", 8, 2, "arm", "forward", 3000001, true));
        assert(m.request("s", 0, 3, "prepare", "", 3000010, true));
        auto fence = m.fence();
        assert(m.request("s", fence, 4, "arm", "forward", 3000011, true));
        assert(!m.request("s", fence, 5, "pulse", "turn_right", 3000012, true));
        assert(!m.request("s", fence, 6, "pulse", "forward", 3000013, true));
        assert(!m.output.pulses);
        m.connect("s", 1);
        assert(m.request("s", 0, 1, "prepare", "", 0, true));
        assert(m.request("s", 2, 2, "arm", "forward", 1, true));
        assert(m.request("s", 2, 3, "pulse", "forward", 2, true));
        assert(m.output.left == 1 && m.output.right == 1);
        assert(!m.request("s", 2, 3, "pulse", "forward", 50000, true));
        m.tick(100001, true);
        assert(m.output.left == 1 && m.output.right == 1);
        m.tick(100002, true);
        assert(!m.output.left && !m.output.right && m.output.pulses == 1);
        return 0;
    }
    std::string session, op, action;
    uint32_t seq, fence;
    if (argc == 4) std::cout << "entry" << std::endl;
    std::cin >> session;
    m.connect(session, 42);
    if (argc == 3 || argc == 4) std::cout << "ready" << std::endl;
    while (std::cin >> seq >> fence >> op >> action) {
        auto now = std::chrono::duration_cast<std::chrono::microseconds>(
            std::chrono::steady_clock::now().time_since_epoch()).count();
        bool ok = m.request(session, fence, seq, op, action, now, true);
        std::cout << ok << ' ' << m.fence() << ' ' << m.output.left << ' '
                  << m.output.right << ' ' << m.output.pulses << std::endl;
    }
}
