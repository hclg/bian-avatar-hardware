#include "opus_frame.h"
#include "boards/bread-compact-wifi-lcd/rover_chassis.h"
#include "boot_policy.h"
#include "websocket_protocol.h"
#include "application.h"
#include "board.h"
#include "settings.h"
#include "system_info.h"

#include <esp_log.h>
#include <arpa/inet.h>
#include <cJSON.h>
#include <cstring>
#include "assets/lang_config.h"

#define TAG "WS"

WebsocketProtocol::WebsocketProtocol() { event_group_handle_ = xEventGroupCreate(); }

WebsocketProtocol::~WebsocketProtocol() { vEventGroupDelete(event_group_handle_); }

bool WebsocketProtocol::Start() {
    // Only connect to server when audio channel is needed
    return true;
}

bool WebsocketProtocol::SendAudio(std::unique_ptr<AudioStreamPacket> packet) {
    if (websocket_ == nullptr || !websocket_->IsConnected()) {
        return false;
    }

    if (version_ == 2) {
        std::string serialized;
        serialized.resize(sizeof(BinaryProtocol2) + packet->payload.size());
        auto bp2 = (BinaryProtocol2*)serialized.data();
        bp2->version = htons(version_);
        bp2->type = 0;
        bp2->reserved = 0;
        bp2->timestamp = htonl(packet->timestamp);
        bp2->payload_size = htonl(packet->payload.size());
        memcpy(bp2->payload, packet->payload.data(), packet->payload.size());

        return websocket_->Send(serialized.data(), serialized.size(), true);
    } else if (version_ == 3) {
        std::string serialized;
        serialized.resize(sizeof(BinaryProtocol3) + packet->payload.size());
        auto bp3 = (BinaryProtocol3*)serialized.data();
        bp3->type = 0;
        bp3->reserved = 0;
        bp3->payload_size = htons(packet->payload.size());
        memcpy(bp3->payload, packet->payload.data(), packet->payload.size());

        return websocket_->Send(serialized.data(), serialized.size(), true);
    } else {
        return websocket_->Send(packet->payload.data(), packet->payload.size(), true);
    }
}

bool WebsocketProtocol::SendText(const std::string& text) {
    if (websocket_ == nullptr || !websocket_->IsConnected()) {
        return false;
    }

    if (!websocket_->Send(text)) {
        ESP_LOGD(TAG, "Private event");
        SetError(Lang::Strings::SERVER_ERROR);
        return false;
    }

    return true;
}

bool WebsocketProtocol::IsAudioChannelOpened() const {
    return websocket_ != nullptr && websocket_->IsConnected() && !error_occurred_ && !IsTimeout();
}

void WebsocketProtocol::CloseAudioChannel(bool send_goodbye) {
    (void)send_goodbye;  // Websocket doesn't need to send goodbye message
    RoverChassis::GetInstance().ManualSession("");
    websocket_.reset();
}

bool WebsocketProtocol::OpenAudioChannel() {
    Settings settings("websocket", false);
    // Retry on the next explicit session. Never replay buffered audio or commands.
    const bool standby = try_standby_;
    try_standby_ = false;
    std::string url = settings.GetString(standby ? "backup_url" : "url");
    std::string token = settings.GetString("token");
    if (!url.starts_with("wss://") || token.size() < 32) return false;
    int version = settings.GetInt("version");
    if (version != 0) {
        version_ = version;
    }

    RoverChassis::GetInstance().ManualSession("");
    websocket_.reset();
    xEventGroupClearBits(event_group_handle_, WEBSOCKET_PROTOCOL_SERVER_HELLO_EVENT);
    session_id_.clear();
    server_sample_rate_ = server_frame_duration_ = 0;
    error_occurred_ = false;

    auto network = Board::GetInstance().GetNetwork();
    websocket_ = network->CreateWebSocket(1);
    if (websocket_ == nullptr) {
        ESP_LOGE(TAG, "Failed to create websocket");
        return false;
    }

    if (!token.empty()) {
        // If token not has a space, add "Bearer " prefix
        if (token.find(" ") == std::string::npos) {
            token = "Bearer " + token;
        }
        websocket_->SetHeader("Authorization", token.c_str());
    }
    websocket_->SetHeader("Protocol-Version", std::to_string(version_).c_str());
    websocket_->SetHeader("Device-Id", SystemInfo::GetMacAddress().c_str());
    websocket_->SetHeader("Client-Id", Board::GetInstance().GetUuid().c_str());

    websocket_->OnData([this](const char* data, size_t len, bool binary) {
        if (binary) {
            if (session_id_.empty() || !on_incoming_audio_) return;
            const auto packet = bian::opus(version_, reinterpret_cast<const uint8_t*>(data), len);
            if (!packet.size) return;
            on_incoming_audio_(std::make_unique<AudioStreamPacket>(AudioStreamPacket{
                .sample_rate = server_sample_rate_,
                .frame_duration = server_frame_duration_,
                .timestamp = packet.timestamp,
                .payload = std::vector<uint8_t>(packet.begin, packet.begin + packet.size)}));
        } else {
            // Parse JSON data
            auto root = cJSON_ParseWithLength(data, len);
            auto type = cJSON_GetObjectItem(root, "type");
            if (cJSON_IsString(type)) {
                if (strcmp(type->valuestring, "hello") == 0) {
                    ParseServerHello(root);
                } else {
                    auto session = cJSON_GetObjectItem(root, "session_id");
                    if (on_incoming_json_ && !session_id_.empty() &&
                        cJSON_IsString(session) && session_id_ == session->valuestring) {
                        if (strcmp(type->valuestring, "manual") == 0) {
                            auto op = cJSON_GetObjectItem(root, "op");
                            auto action = cJSON_GetObjectItem(root, "action");
                            auto seq = cJSON_GetObjectItem(root, "seq");
                            auto fence = cJSON_GetObjectItem(root, "fence");
                            auto number = [](const cJSON* v) {
                                return cJSON_IsNumber(v) && v->valuedouble >= 0 &&
                                    v->valuedouble <= UINT32_MAX &&
                                    static_cast<uint32_t>(v->valuedouble) == v->valuedouble;
                            };
                            if (cJSON_IsString(op) && strcmp(op->valuestring, "stop") == 0 &&
                                (!number(seq) || !number(fence) || !cJSON_IsString(action))) {
                                RoverChassis::GetInstance().EmergencyStop();
                            } else if (cJSON_IsString(op) && cJSON_IsString(action) &&
                                       number(seq) && number(fence)) {
                                auto reply = RoverChassis::GetInstance().ManualFrame(session_id_,
                                    op->valuestring, action->valuestring, seq->valuedouble, fence->valuedouble);
                                std::weak_ptr<WebSocket> peer = websocket_;
                                Application::GetInstance().Schedule([peer, reply]() {
                                    if (auto socket = peer.lock()) socket->Send(reply);
                                });
                            }
                        } else on_incoming_json_(root);
                    }
                }
            } else {
                ESP_LOGE(TAG, "Missing message type");
            }
            cJSON_Delete(root);
        }
        last_incoming_time_ = std::chrono::steady_clock::now();
    });

    // Callbacks run on the transport's receive task, which on 4G modems is the
    // AT event task and cannot send, so the Pong is sent from the main task.
    std::weak_ptr<WebSocket> weak_websocket = websocket_;
    websocket_->OnPing([weak_websocket](const char* data, size_t len) {
        Application::GetInstance().Schedule([weak_websocket, payload = std::string(data, len)]() {
            if (auto websocket = weak_websocket.lock()) {
                websocket->SendPong(payload.data(), payload.size());
            }
        });
    });

    websocket_->OnDisconnected([this]() {
        RoverChassis::GetInstance().ManualSession("");
        ESP_LOGI(TAG, "Websocket disconnected");
        if (on_audio_channel_closed_ != nullptr) {
            on_audio_channel_closed_();
        }
    });

    ESP_LOGD(TAG, "Private event");
    if (auto connected = websocket_->Connect(url.c_str()); !connected) {
        ESP_LOGE(TAG, "Failed to connect to websocket server: %s",
                 connected.error().ToString().c_str());
        try_standby_ = !standby && bian::unavailable(connected.error().code) &&
                       settings.GetString("backup_url").starts_with("wss://");
        SetError(Lang::Strings::SERVER_NOT_CONNECTED);
        return false;
    }

    // Send hello message to describe the client
    auto message = GetHelloMessage();
    if (!SendText(message)) {
        return false;
    }

    // Wait for server hello
    EventBits_t bits =
        xEventGroupWaitBits(event_group_handle_, WEBSOCKET_PROTOCOL_SERVER_HELLO_EVENT, pdTRUE,
                            pdFALSE, pdMS_TO_TICKS(10000));
    if (!(bits & WEBSOCKET_PROTOCOL_SERVER_HELLO_EVENT)) {
        ESP_LOGE(TAG, "Failed to receive server hello");
        SetError(Lang::Strings::SERVER_TIMEOUT);
        return false;
    }

    if (on_audio_channel_opened_ != nullptr) {
        on_audio_channel_opened_();
    }

    return true;
}

std::string WebsocketProtocol::GetHelloMessage() {
    // keys: message type, version, audio_params (format, sample_rate, channels)
    cJSON* root = cJSON_CreateObject();
    cJSON_AddStringToObject(root, "type", "hello");
    cJSON_AddNumberToObject(root, "version", version_);
    AddClientCapabilities(root);
#ifdef CONFIG_BIAN_SIM_MANUAL
    cJSON_AddStringToObject(root, "manual", "sim-v1");
#else
    cJSON_AddStringToObject(root, "manual", "stop-v1");
#endif
    cJSON_AddStringToObject(root, "transport", "websocket");
    cJSON* audio_params = cJSON_CreateObject();
    cJSON_AddStringToObject(audio_params, "format", "opus");
    cJSON_AddNumberToObject(audio_params, "sample_rate", 16000);
    cJSON_AddNumberToObject(audio_params, "channels", 1);
    cJSON_AddNumberToObject(audio_params, "frame_duration", OPUS_FRAME_DURATION_MS);
    cJSON_AddItemToObject(root, "audio_params", audio_params);
    auto json_str = cJSON_PrintUnformatted(root);
    std::string message(json_str);
    cJSON_free(json_str);
    cJSON_Delete(root);
    return message;
}

void WebsocketProtocol::ParseServerHello(const cJSON* root) {
    auto transport = cJSON_GetObjectItem(root, "transport");
    if (!cJSON_IsString(transport)) {
        ESP_LOGE(TAG, "Missing or non-string transport in server hello");
        return;
    }
    if (strcmp(transport->valuestring, "websocket") != 0) {
        ESP_LOGE(TAG, "Unsupported transport: %s", transport->valuestring);
        return;
    }

    auto session = cJSON_GetObjectItem(root, "session_id");
    auto audio = cJSON_GetObjectItem(root, "audio_params");
    auto version = cJSON_GetObjectItem(root, "version");
    if (!session_id_.empty() || !cJSON_IsString(session) || !session->valuestring[0] ||
        !cJSON_IsObject(audio) || !cJSON_IsNumber(version) || version->valuedouble != version_) return;
    auto rate = cJSON_GetObjectItem(audio, "sample_rate");
    auto duration = cJSON_GetObjectItem(audio, "frame_duration");
    auto channels = cJSON_GetObjectItem(audio, "channels");
    auto format = cJSON_GetObjectItem(audio, "format");
    if (!cJSON_IsString(format) || strcmp(format->valuestring, "opus") != 0 ||
        !cJSON_IsNumber(channels) || channels->valuedouble != 1 ||
        !cJSON_IsNumber(rate) || rate->valuedouble != 24000 ||
        !cJSON_IsNumber(duration) || duration->valuedouble != OPUS_FRAME_DURATION_MS) return;
    session_id_ = session->valuestring;
    auto capability = cJSON_GetObjectItem(root, "manual");
    if (cJSON_IsString(capability) && strcmp(capability->valuestring, "sim-v1") == 0 &&
        session_id_.size() == 32 && session_id_.find_first_not_of("0123456789abcdef") == std::string::npos)
        RoverChassis::GetInstance().ManualSession(session_id_);
    server_sample_rate_ = rate->valueint;
    server_frame_duration_ = duration->valueint;

    xEventGroupSetBits(event_group_handle_, WEBSOCKET_PROTOCOL_SERVER_HELLO_EVENT);
}
