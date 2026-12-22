#pragma once
#include <cstddef>
#include <cstdint>

namespace bian {
struct Packet {
    const uint8_t* begin{};
    size_t size{};
    uint32_t timestamp{};
};

inline Packet opus(int version, const uint8_t* frame, size_t n) {
    if (!frame || !n) return {};
    auto u32 = [](const uint8_t* b) {
        return (uint32_t(b[0]) << 24) | (uint32_t(b[1]) << 16) | (uint32_t(b[2]) << 8) | b[3];
    };
    uint32_t timestamp = 0;
    size_t offset = 0;
    switch (version) {
        case 1: break;
        case 2:
            offset = 16;
            if (n <= offset || u32(frame) != 0x00020000 || u32(frame+12) != n-offset) return {};
            timestamp = u32(frame+8);
            break;
        case 3:
            offset = 4;
            if (n <= offset || frame[0] != 0 || (u32(frame) & 0xffff) != n-offset) return {};
            break;
        default: return {};
    }
    if (n-offset > 1500) return {};
    return {frame+offset, n-offset, timestamp};
}
}
