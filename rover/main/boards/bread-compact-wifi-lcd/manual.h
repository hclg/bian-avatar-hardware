#pragma once
#include <cstdint>
#include <string>

namespace bian {
// Values are simulation units, never driver settings. No renewal or queue.
struct SimOutput {
    int left{}, right{};
    unsigned pulses{};
    void off() { left = right = 0; }
    void apply(int l, int r) { left = l; right = r; ++pulses; }
};

class Manual {
    std::string session_, action_;
    uint32_t sequence_{}, fence_{};
    int64_t deadline_{};
    bool prepared_{}, armed_{}, active_{};

public:
    SimOutput output;
    uint32_t fence() const { return fence_; }
    void stop() {
        output.off();
        prepared_ = armed_ = active_ = false;
        deadline_ = 0;
        action_.clear();
        if (++fence_ == 0) session_.clear();
    }
    void connect(const std::string& session, uint32_t nonce) {
        stop();
        sequence_ = 0;
        session_ = session;
        fence_ = nonce;
    }
    void disconnect() { stop(); session_.clear(); }
    void tick(int64_t now, bool safe) {
        if ((prepared_ || armed_ || active_) && (!safe || now >= deadline_ || now < 0)) stop();
    }
    bool request(const std::string& session, uint32_t fence, uint32_t seq,
                 const std::string& op, const std::string& action, int64_t now, bool safe) {
        tick(now, safe);
        if (op == "stop") { stop(); return true; }
        if (op == "prepare" && !session.empty() && session == session_ && safe &&
            now >= 0 && seq > sequence_) {
            stop();
            sequence_ = seq;
            prepared_ = true;
            deadline_ = now + 3000000;
            return true;
        }
        if (session.empty() || session != session_ || fence != fence_ ||
            !seq || seq <= sequence_ || !safe || now < 0) return false;
        sequence_ = seq;
        int l = 0, r = 0;
        if (action == "forward") l = r = 1;
        else if (action == "backward") l = r = -1;
        else if (action == "turn_left") { l = -1; r = 1; }
        else if (action == "turn_right") { l = 1; r = -1; }
        else { stop(); return false; }
        if (op == "arm" && prepared_ && !armed_ && !active_) {
            prepared_ = false;
            armed_ = true;
            action_ = action;
            deadline_ = now + 300000;
            return true;
        }
        if (op != "pulse" || !armed_ || action_ != action) { stop(); return false; }
        armed_ = false;
        active_ = true;
        if (deadline_ > now + 100000) deadline_ = now + 100000;
        output.apply(l, r);
        return true;
    }
};
}
