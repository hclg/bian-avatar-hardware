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
    bian::VoicePath wake;
    assert(wake.local_only(true, false) && !wake.local_only(true, true));
    assert(!wake.capture(0, 0, true) && !wake.accept(0, 0));
    assert(!wake.wake(false, true, true, 0) && !wake.wake(true, false, true, 0));
    assert(!wake.wake(true, true, false, 0) && !wake.permit(0));
    assert(wake.wake(true, true, true, 1) && !wake.local_only(true, false));
    assert(!wake.listen(wake.permit(2), 2, true, false) && !wake.epoch(2));
    assert(wake.listen(wake.permit(3), 3, true, true) && !wake.accept(0, 3));
    auto first_wake = wake.epoch(3);
    assert(!wake.readdress(false, true, 4) && !wake.readdress(true, false, 4));
    assert(wake.readdress(true, true, 4) && !wake.accept(first_wake, 4));
    wake.speaker_watch = true;
    assert(wake.monitor(true, false, 5) && !wake.monitor(true, true, 5));
    assert(!wake.accept(0, 5) && !wake.capture(first_wake, 5, true));
    assert(!wake.monitor(true, false, 4 + wake.window_ms));
    assert(!wake.readdress(true, true, 4 + wake.window_ms));
    wake.mute(true);
    assert(!wake.monitor(true, false, 6) && !wake.readdress(true, true, 6));
    assert(!wake.local_only(true, false) && !wake.wake(true, true, true, 4));
    bian::VoicePath cold;
    cold.opening(false, 0);
    assert(!cold.permit(0) && cold.click(10));
    auto before = cold.permit(10);
    cold.opening(false, 11);
    assert(!cold.epoch(11) && !cold.listen(before, 11, true, true));
    assert(cold.listen(cold.permit(12), 12, true, true));
    cold.opening(false, 13);
    assert(!cold.permit(13) && cold.click(14));
    cold.opening(true, 15);
    assert(!cold.permit(15) && cold.click(16));
    cold.opening(false, 20);
    assert(!cold.permit(16 + cold.window_ms));
    cold.mute(true);
    cold.opening(false, 21);
    assert(!cold.permit(21));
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
    // Exercise the real BOOT decision and the manual state together, without
    // capture permission, network, MCP, inference or an actuator driver.
    for (int stage : {0,1,2}) {
        for (bool muted : {false,true}) {
            bian::VoicePath voice;
            bian::Manual mock;
            if (muted) voice.mute(true);
            mock.connect("test",42);
            assert(mock.request("test",0,1,"prepare","",0,true));
            const auto old = mock.fence();
            if (stage>=1) assert(mock.request("test",old,2,"arm","forward",1,true));
            if (stage==2) assert(mock.request("test",old,3,"pulse","forward",2,true));
            const auto pulses = mock.output.pulses;
            assert(!voice.down(false,[&] { mock.stop(); }));
            assert(voice.local==1 && !voice.sent && !voice.captured);
            assert(mock.fence()!=old && mock.output.left==0 && mock.output.right==0);
            assert(!mock.request("test",old,4,"arm","forward",3,true));
            assert(!mock.request("test",old,5,"pulse","forward",4,true));
            assert(mock.output.pulses==pulses);
            if (muted) assert(!voice.click(1));
        }
    }
    bian::Manual limited;
    limited.connect("ram",8);
    assert(limited.request("ram",0,1,"prepare","",0,true));
    const auto ticket = limited.fence();
    assert(limited.request("ram",ticket,2,"arm","forward",1,true));
    assert(limited.request("ram",ticket,3,"pulse","forward",2,true));
    limited.tick(100001,true);
    assert(limited.output.left && limited.output.right);
    limited.tick(100002,true);
    assert(!limited.output.left && !limited.output.right);
    assert(!limited.request("ram",ticket,4,"pulse","forward",100003,true));
    const uint8_t payload[] = {0, 2, 0, 0xff};
    for (int v : {1, 2, 3}) {
        auto wire = bian::upstream(v, payload, sizeof(payload), 0xfaffee11);
        auto a = bian::opus(v, reinterpret_cast<const uint8_t*>(wire.data()), wire.size());
        assert(a.size == 4 && a.begin[3] == 255 && a.timestamp == (v == 2 ? 0xfaffee11 : 0));
    }
    assert(bian::upstream(1, payload, 1501, 0).empty());
    bian::LinkWatch lw;
    assert(!lw.active() && !lw.stale(100000) && !lw.needs_probe(100000));
    lw.open(1000);
    assert(lw.active() && !lw.needs_probe(12999) && lw.needs_probe(13000));
    assert(!lw.stale(25999) && lw.stale(26000));
    lw.touch(25500);
    assert(!lw.needs_probe(37499) && lw.needs_probe(37500));
    assert(!lw.stale(50499) && lw.stale(50500));
    // Verify wrap-around safety across UINT32_MAX.
    lw.open(UINT32_MAX - 1000);
    assert(!lw.stale(23998) && lw.stale(23999));
    lw.close();
    assert(!lw.active() && !lw.stale(999999));
    assert(!bian::LinkWatch::stalled_send(2999) && bian::LinkWatch::stalled_send(3000));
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
