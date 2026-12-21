#pragma once

namespace bian {
constexpr unsigned long long kTrialUs = 180'000'000;

enum class Trial { Wait, Accept, Rollback };

constexpr Trial trial(bool pending, bool healthy, bool expired) {
    if (!pending) return Trial::Wait;
    if (expired) return Trial::Rollback;
    return healthy ? Trial::Accept : Trial::Wait;
}

constexpr bool healthy(bool have_session, int received_hz, int output_hz, int frame_ms) {
    return have_session && received_hz == 24000 && output_hz == received_hz &&
           (frame_ms == 20 || frame_ms == 40 || frame_ms == 60);
}
}
