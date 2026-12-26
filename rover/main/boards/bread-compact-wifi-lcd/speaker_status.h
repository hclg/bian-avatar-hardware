#pragma once
#include <string>

namespace bian {
// Current software gain setting only. Never infer battery, SPL or a sampling clock.
template <typename Codec>
std::string SpeakerStatus(const Codec* codec) {
    const int value = codec ? codec->output_volume() : -1;
    if (value < 0 || value > 100) return R"({"available":false})";
    return R"({"audio_speaker":{"volume":)" + std::to_string(value) + "}}";
}
}  // namespace bian
