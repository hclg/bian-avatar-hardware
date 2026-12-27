#include "protocol.h"
#include "voice_path.h"
#include <esp_ota_ops.h>
#include <esp_app_desc.h>
#include <cstdio>
#include "assets.h"

#include <esp_log.h>

#define TAG "Protocol"

void Protocol::AddClientCapabilities(cJSON* root, bool include_text_font) {
    auto capability = Assets::GetInstance().text_font_capability();
    auto features = cJSON_AddObjectToObject(root, "features");
    if (features == nullptr) {
        return;
    }
    cJSON_AddBoolToObject(features, "mcp", true);
    cJSON_AddBoolToObject(features, "mcp_20260728", true);
    cJSON_AddBoolToObject(features, "udp_probe", true);
#if CONFIG_USE_SERVER_AEC
    cJSON_AddBoolToObject(features, "aec", true);
#else
    cJSON_AddBoolToObject(features, "aec", false);
#endif
    cJSON_AddBoolToObject(features, "glyph_push", capability.glyph_push);

    if (!include_text_font || !capability.glyph_push) {
        return;
    }
    auto font = cJSON_AddObjectToObject(root, "text_font");
    if (font == nullptr) {
        return;
    }
    cJSON_AddStringToObject(font, "bundle", capability.bundle.c_str());
    cJSON_AddStringToObject(font, "charset", capability.charset.c_str());
    cJSON_AddNumberToObject(font, "size", capability.size);
    cJSON_AddNumberToObject(font, "bpp", capability.bpp);
}

void Protocol::OnIncomingJson(std::function<void(const cJSON* root)> callback) {
    on_incoming_json_ = callback;
}

void Protocol::OnIncomingAudio(
    std::function<void(std::unique_ptr<AudioStreamPacket> packet)> callback) {
    on_incoming_audio_ = callback;
}

void Protocol::OnAudioChannelOpened(std::function<void()> callback) {
    on_audio_channel_opened_ = callback;
}

void Protocol::OnAudioChannelClosed(std::function<void()> callback) {
    on_audio_channel_closed_ = callback;
}

void Protocol::OnNetworkError(std::function<void(const std::string& message)> callback) {
    on_network_error_ = callback;
}

void Protocol::OnConnected(std::function<void()> callback) { on_connected_ = callback; }

void Protocol::OnDisconnected(std::function<void()> callback) { on_disconnected_ = callback; }

void Protocol::SetError(const std::string& message) {
    error_occurred_ = true;
    if (on_network_error_ != nullptr) {
        on_network_error_(message);
    }
}

void Protocol::SetError(const std::string& message, const std::string& detail) {
    if (detail.empty()) {
        SetError(message);
        return;
    }
    SetError(message + "\n" + detail);
}

void Protocol::SendAbortSpeaking(AbortReason reason) {
    std::string message = "{\"session_id\":\"" + session_id_ + "\",\"type\":\"abort\"";
    if (reason == kAbortReasonWakeWordDetected) {
        message += ",\"reason\":\"wake_word_detected\"";
    }
    message += "}";
    SendText(message);
}

void Protocol::SendWakeWordDetected(const std::string& wake_word) {
    std::string json = "{\"session_id\":\"" + session_id_ +
                       "\",\"type\":\"listen\",\"state\":\"detect\",\"text\":\"" + wake_word +
                       "\"}";
    SendText(json);
}

bool Protocol::SendStartListening(ListeningMode mode, bool detected) {
    std::string message = "{\"session_id\":\"" + session_id_ + "\"";
    message += detected ? ",\"type\":\"listen\",\"state\":\"detect\"" :
                          ",\"type\":\"listen\",\"state\":\"start\"";
    if (mode == kListeningModeRealtime) {
        message += ",\"mode\":\"realtime\"";
    } else if (mode == kListeningModeAutoStop) {
        message += ",\"mode\":\"auto\"";
    } else {
        message += ",\"mode\":\"manual\"";
    }
    message += "}";
    return SendText(message);
}

bool Protocol::SendVoiceStats(bool detector) {
    const auto& p = bian::voice_path();
    const auto* running = esp_ota_get_running_partition();
    esp_ota_img_states_t state;
    const bool valid = running && esp_ota_get_state_partition(running, &state) == ESP_OK &&
                       state == ESP_OTA_IMG_VALID;
    // Public build identity from the signed app descriptor, never a device identifier.
    const auto* app = esp_app_get_description();
    char elf[65]{};
    constexpr char hex[] = "0123456789abcdef";
    for (size_t i = 0; i < 32; ++i) {
        elf[2*i] = hex[app->app_elf_sha256[i] >> 4];
        elf[2*i+1] = hex[app->app_elf_sha256[i] & 15];
    }
    char report[736];
    const int size = snprintf(report, sizeof(report),
        R"({"type":"voice_stats","detector":%u,"local_frames":%u,"wakes":%u,"starts":%u,"captured":%u,"read_failed":%u,"encoded":%u,"sent":%u,"dropped":%u,"reconnects":%u,"cues":%u,"outputs":%u,"wake_pct":%u,"mn_frames":%u,"gap_ms":%u,"rx_lost":%u,"rewakes":%u,"interrupts":%u,"suppressed":%u,"firmware":"%s","slot":%u,"valid":%u,"elf":"%s"})",
        unsigned(detector), unsigned(p.local_frames.load()), unsigned(p.wakes.load()),
        unsigned(p.starts.load()), unsigned(p.captured.load()), unsigned(p.read_failed.load()),
        unsigned(p.encoded.load()), unsigned(p.sent.load()), unsigned(p.dropped.load()),
        unsigned(p.reconnects.load()), unsigned(p.cues.load()), unsigned(p.outputs.load()),
        unsigned(p.wake_pct.load()), unsigned(p.mn_frames.load()), unsigned(p.gap_ms.load()), unsigned(p.rx_lost.load()),
        unsigned(p.reawakened.load()), unsigned(p.interrupted.load()), unsigned(p.suppressed.load()),
        app->version, running ? unsigned(running->address) : 0u, unsigned(valid), elf);
    return size > 0 && size < int(sizeof(report)) && SendText(report);
}

void Protocol::SendStopListening() {
    std::string message =
        "{\"session_id\":\"" + session_id_ + "\",\"type\":\"listen\",\"state\":\"stop\"}";
    SendText(message);
}

void Protocol::SendMcpMessage(const std::string& payload) {
    std::string message =
        "{\"session_id\":\"" + session_id_ + "\",\"type\":\"mcp\",\"payload\":" + payload + "}";
    SendText(message);
}

bool Protocol::IsTimeout() const {
    const int kTimeoutSeconds = 120;
    auto now = std::chrono::steady_clock::now();
    auto duration = std::chrono::duration_cast<std::chrono::seconds>(now - last_incoming_time_);
    bool timeout = duration.count() > kTimeoutSeconds;
    if (timeout) {
        ESP_LOGE(TAG, "Channel timeout %ld seconds", (long)duration.count());
    }
    return timeout;
}
