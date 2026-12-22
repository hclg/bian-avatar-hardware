// No GPIO, I2S or network. Host codec is explicitly enabled only in the WS audit.
#include "voice_path.h"
#include "protocols/opus_frame.h"
#include "boards/bread-compact-wifi-lcd/manual.h"
#include <cassert>
#include <iostream>
#include <string>
#ifdef BIAN_HOST_CODEC
#include <opus/opus.h>
#endif

static void transitions() {
    bian::AudioBoundary boundary;
    int cycles = 0;
    auto reset = [&] { ++cycles; return true; };
    assert(boundary.bind(5, reset) && boundary.bind(5, reset) && cycles == 1);
    assert(!boundary.bind(9, [] { return false; }));
    assert(boundary.bind(9, reset) && cycles == 2);
    assert(boundary.bind(0, reset) && cycles == 3); // local test never shares voice state
    bian::VoicePath p;
    bian::Manual m;
    m.connect("ram", 100);
    assert(m.request("ram", 0, 1, "prepare", "", 0, true));
    auto key = m.fence();
    assert(m.request("ram", key, 2, "arm", "forward", 1, true));
    assert(m.request("ram", key, 3, "pulse", "forward", 2, true));
    // No uplink or server. A button edge must still stop locally.
    assert(p.down(true, [&] { m.stop(); }));
    assert(!m.output.left && !m.output.right && m.output.pulses == 1);
    assert(!m.request("ram", key, 4, "pulse", "forward", 3, true));
    assert(!p.epoch(0) && !p.listen(0, 1, true, true));
    auto open = [&](uint32_t t) {
        auto permit = p.permit(t);
        assert(!p.listen(permit, t, true, false));
        assert(!p.listen(permit, t, false, true));
        assert(p.listen(permit, t, true, true));
        return p.epoch(t);
    };
    assert(p.click(1));
    auto first = open(1);
    assert(p.capture(first, 2, true));
    assert(!p.capture(first, 2, false));
    p.pause();
    assert(!p.capture(first, 3, true)); // capture completed after playback start
    auto delayed = p.permit(4);
    p.pause(); // another TTS start raced the queued playback-drained notification
    assert(!p.listen(delayed, 4, true, true));
    auto next = open(5);
    int writes = 0;
    auto send = [&] { ++writes; return true; };
    assert(p.transmit(first, 6, true, send) && !writes);
    assert(p.transmit(next, 6, true, send) && writes == 1);
    p.mute(true);
    assert(!p.click(7) && !p.epoch(7));
    p.mute(false);
    assert(!p.listen(next, 7, true, true));
    assert(p.click(8));
    auto live = open(8);
    assert(!p.transmit(live, 9, false, send));
    assert(!p.epoch(10) && p.click(10));
    next = open(10);
    assert(p.transmit(live, 10, true, send) && writes == 1);
    assert(!p.transmit(next, 11, true, [] { return false; }));
    assert(!p.epoch(12));
    assert(p.click(UINT32_MAX - 100));
    auto wrapped = open(UINT32_MAX - 99);
    assert(p.accept(wrapped, 100) && !p.epoch(29899) && p.expired(29899));
    assert(p.down(false, [&] { m.stop(); }) && !p.permit(29900));
    assert(p.local == 2 && p.sent == 1 && p.read_failed == 1);
    const uint8_t payload[] = {0, 2, 0, 0xff};
    for (int v : {1, 2, 3}) {
        auto wire = bian::upstream(v, payload, sizeof(payload), 0xfaffee11);
        auto a = bian::opus(v, reinterpret_cast<const uint8_t*>(wire.data()), wire.size());
        assert(a.size == 4 && a.begin[3] == 255 && a.timestamp == (v == 2 ? 0xfaffee11 : 0));
    }
    assert(bian::upstream(1, payload, 1501, 0).empty());
}

#ifdef BIAN_HOST_CODEC
static void simulate(const std::string& mode) {
    bian::VoicePath p;
    assert(p.click(0));
    assert(p.listen(p.permit(1), 1, true, true));
    int error;
    auto* encoder = opus_encoder_create(16000, 1, OPUS_APPLICATION_AUDIO, &error);
    assert(encoder && error == OPUS_OK);
    assert(opus_encoder_ctl(encoder, OPUS_SET_COMPLEXITY(0)) == OPUS_OK);
    assert(opus_encoder_ctl(encoder, OPUS_SET_DTX(1)) == OPUS_OK);
    if (mode == "playback") p.pause();
    if (mode == "muted") p.mute(true);
    if (mode == "offline") p.revoke();
    uint32_t now = 2;
    int16_t pcm[960]{};
    int count = 0;
    while (std::cin.read(reinterpret_cast<char*>(pcm+count), 320)) {
        auto epoch = p.epoch(now);
        now += 10;
        if (!epoch || !p.capture(epoch, now, mode != "no_input")) continue;
        if ((count += 160) != 960) continue;
        count = 0;
        uint8_t packet[1500];
        int size = opus_encode(encoder, pcm, 960, packet, sizeof(packet));
        assert(size > 0);
        ++p.encoded;
        if (mode == "racing") p.pause();
        auto frame = bian::upstream(3, packet, size, 0);
        if (!p.transmit(epoch, now, true, [&] {
                if (mode == "failed_send") return false;
                std::cout.write(frame.data(), frame.size());
                return std::cout.good();
            })) break;
    }
    opus_encoder_destroy(encoder);
    std::cerr << p.capability << " " << p.captured << " " << p.read_failed << " "
              << p.encoded << " " << p.dropped << " " << p.sent << "\n";
}
#endif

int main(int argc, char** argv) {
    transitions();
#ifdef BIAN_HOST_CODEC
    if (argc == 2) simulate(argv[1]);
#else
    (void)argc;
    (void)argv;
#endif
}
