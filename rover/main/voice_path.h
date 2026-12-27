#pragma once

#include <atomic>
#include <cstdint>

// Shared by the S3 board and the host wire fixture. No speech classifier,
// motion grant, clock, hardware driver, packet content or device ID here.
namespace bian {
// One per owning task. Reset DMA / predictor state before the first frame of
// a different turn. A failed reset never marks that turn as ready.
class AudioBoundary {
    uint32_t epoch_ = 0;
public:
    template<class Reset>
    bool bind(uint32_t epoch, Reset reset) {
        if (epoch == epoch_) return true;
        if (!reset()) return false;
        epoch_ = epoch;
        return true;
    }
};

class VoicePath {
    // Bit 0 permits an explicit button session. Bit 1 permits a listening turn.
    // Every closure changes the epoch, including when a send is already queued.
    std::atomic<uint32_t> state_{0}, since_{0};
    std::atomic<bool> muted_{false};

    void close(bool preserve) {
        auto old = state_.load();
        while (!state_.compare_exchange_weak(old, ((old & ~3u) + 4u) | (preserve ? old & 1u : 0u))) {}
    }

public:
    static constexpr const char* capability = "button-half-v1";
    std::atomic<bool> speaker_watch{false};
    std::atomic<uint32_t> reawakened{0}, interrupted{0}, suppressed{0};
    std::atomic<uint32_t> wake_pct{0}, mn_frames{0};
    std::atomic<uint32_t> cues{0}, outputs{0}, gap_ms{0}, rx_lost{0};
    std::atomic<uint32_t> local_frames{0}, wakes{0}, starts{0}, reconnects{0};
    static constexpr uint32_t window_ms = 30000; // Software privacy limit, never renewed by TTS.
    std::atomic<uint32_t> captured{0}, read_failed{0}, encoded{0}, dropped{0}, sent{0}, local{0};

    template<class Stop>
    bool down(bool in_chat, Stop emergency) {
        emergency(); // Local chassis revocation before scheduling, WS or recognition.
        ++local;
        bool consume = in_chat || (state_.load() & 1u);
        revoke();
        return consume;
    }
    void revoke() { close(false); }
    void pause() { close(true); }
    void opening(bool replacing, uint32_t now) {
        // Only a fresh, unconsumed button click can span the first handshake.
        // Never retain a live turn, renew its deadline or resurrect a revoked click.
        auto old = permit(now);
        if (replacing || !old || (old & 2u)) {
            revoke();
            return;
        }
        const auto fresh = old + 4u;
        state_.compare_exchange_strong(old, fresh);
    }
    void mute(bool muted) {
        muted_ = muted;
        revoke(); // Unmuting is never permission to resume.
    }
    bool local_only(bool detector, bool processing) const {
        return detector && !processing && !muted_ && !(state_.load() & 3u);
    }
    // Only the local detector can consume playback-time samples (epoch zero).
    bool monitor(bool detector, bool processing, uint32_t now) const {
        return detector && !processing && speaker_watch.load() && permit(now) && !epoch(now);
    }
    bool readdress(bool matched, bool linked, uint32_t now) {
        auto old = permit(now);
        if (!matched || !linked || !old) return false;
        // A fresh explicit keyword retires the old capture; it cannot transmit
        // until a new listen acknowledgment and playback drain.
        if (!state_.compare_exchange_strong(old, ((old & ~3u) + 4u) | 1u)) return false;
        since_.store(now);
        return true;
    }
    bool wake(bool idle, bool playback_idle, bool matched, uint32_t now) {
        return idle && playback_idle && matched && click(now);
    }
    bool click(uint32_t now) {
        auto old = state_.load();
        if (muted_ || (old & 1u)) return false;
        since_ = now;
        return state_.compare_exchange_strong(old, (old + 4u) | 1u);
    }
    bool expired(uint32_t now) const {
        return (state_.load() & 1u) && now - since_.load() >= window_ms;
    }
    uint32_t permit(uint32_t now) const {
        auto value = state_.load();
        return !muted_ && (value & 1u) && now - since_.load() < window_ms ? value : 0;
    }
    bool listen(uint32_t permit_id, uint32_t now, bool ready, bool drained) {
        if (!permit_id || (permit_id & 2u) || permit(now) != permit_id || !ready || !drained)
            return false;
        return state_.compare_exchange_strong(permit_id, permit_id | 2u);
    }
    uint32_t epoch(uint32_t now) const {
        auto current = permit(now);
        return current & 2u ? current : 0;
    }
    bool accept(uint32_t id, uint32_t now) const { return id && id == epoch(now); }
    bool capture(uint32_t id, uint32_t now, bool ok) {
        if (!ok) { ++read_failed; return false; }
        if (!accept(id, now)) { ++dropped; return false; }
        ++captured;
        return true;
    }
    template<class Send>
    bool transmit(uint32_t id, uint32_t now, bool connected, Send send) {
        if (!connected) { revoke(); ++dropped; return false; }
        if (!accept(id, now)) { ++dropped; return true; } // discard stale, drain the next packet
        if (!send()) { revoke(); ++dropped; return false; }
        ++sent;
        return true;
    }
};

// Downlink liveness watch for idle WSS connections. Prevents waking into a
// silently dead half-open TCP socket when NAT or cross-border links drop.
class LinkWatch {
    std::atomic<bool> active_{false};
    std::atomic<uint32_t> last_rx_ms_{0};

public:
    static constexpr uint32_t probe_ms = 12000;
    static constexpr uint32_t stale_ms = 25000;
    static constexpr uint32_t send_stall_ms = 3000;

    void open(uint32_t now) {
        last_rx_ms_.store(now, std::memory_order_relaxed);
        active_.store(true, std::memory_order_release);
    }
    void close() {
        active_.store(false, std::memory_order_release);
    }
    void touch(uint32_t now) {
        last_rx_ms_.store(now, std::memory_order_relaxed);
    }
    bool active() const {
        return active_.load(std::memory_order_acquire);
    }
    bool needs_probe(uint32_t now) const {
        return active() && (now - last_rx_ms_.load(std::memory_order_relaxed) >= probe_ms);
    }
    bool stale(uint32_t now) const {
        return active() && (now - last_rx_ms_.load(std::memory_order_relaxed) >= stale_ms);
    }
    static bool stalled_send(uint32_t elapsed_ms) {
        return elapsed_ms >= send_stall_ms;
    }
};

inline VoicePath& voice_path() {
    static VoicePath path;
    return path;
}
} // namespace bian

#ifdef ESP_PLATFORM
#include <esp_timer.h>
namespace bian {
inline uint32_t audio_ms() { return static_cast<uint32_t>(esp_timer_get_time() / 1000); }
}
#endif
