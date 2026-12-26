// One-time, tethered RAM application. Never flash this utility.
#include <string.h>
#include <ctype.h>
#include "driver/uart.h"
#include "esp_mac.h"
#include "esp_ota_ops.h"
#include "esp_rom_crc.h"
#include "nvs_flash.h"

typedef struct __attribute__((packed)) {
    uint8_t mac[6];
    char uuid[37], token[44], ws[128], ota[128];
    uint32_t crc;
} enrollment_t;

static void reply(const char *s) {
    uart_write_bytes(UART_NUM_0, s, strlen(s));
    uart_wait_tx_done(UART_NUM_0, pdMS_TO_TICKS(500));
}

static bool field(nvs_handle_t n, const char *key, const char *value) {
    char buf[128];
    size_t size = sizeof(buf);
    esp_err_t rc = nvs_get_str(n, key, buf, &size);
    if (rc == ESP_ERR_NVS_NOT_FOUND) {
        if (nvs_set_str(n, key, value) != ESP_OK || nvs_commit(n) != ESP_OK) return false;
        size = sizeof(buf);
        rc = nvs_get_str(n, key, buf, &size);
    }
    return rc == ESP_OK && !strcmp(buf, value);
}

static bool provision(enrollment_t *e) {
    uint8_t mac[6];
    if (esp_read_mac(mac, ESP_MAC_WIFI_STA) != ESP_OK || memcmp(mac, e->mac, 6) ||
        esp_rom_crc32_le(0, (uint8_t *)e, offsetof(enrollment_t, crc)) != e->crc ||
        strnlen(e->uuid, 37) != 36 || strnlen(e->token, 44) != 43 ||
        strncmp(e->ws, "wss://bian.hclogo.cn/bian/device/v1/", 128) ||
        strncmp(e->ota, "https://bian.hclogo.cn/bian/discovery/", 128)) return false;
    for (int i = 0; i < 43; ++i) {
        unsigned char c = e->token[i];
        if (!isalnum(c) && c != '_' && c != '-') return false;
    }
    const esp_partition_t *old = esp_ota_get_boot_partition();
    const esp_partition_t *next = esp_partition_find_first(ESP_PARTITION_TYPE_APP,
            ESP_PARTITION_SUBTYPE_APP_OTA_0, "ota_0");
    esp_app_desc_t app;
    esp_ota_img_states_t state;
    if (!old || old->address != 0x410000 || old->subtype != ESP_PARTITION_SUBTYPE_APP_OTA_1 ||
        esp_ota_get_state_partition(old, &state) != ESP_OK || state != ESP_OTA_IMG_VALID ||
        !next || next->address != 0x20000 || next->size != 0x3f0000 ||
        esp_ota_get_partition_description(next, &app) != ESP_OK ||
        strncmp(app.project_name, "bian", sizeof(app.project_name)) ||
        strncmp(app.version, "5.0.0", sizeof(app.version))) return false;
    if (nvs_flash_init() != ESP_OK) return false;
    nvs_handle_t n;
    if (nvs_open("bian_board", NVS_READWRITE, &n) != ESP_OK || !field(n, "uuid", e->uuid)) return false;
    nvs_close(n);
    if (nvs_open("bian_ws", NVS_READWRITE, &n) != ESP_OK ||
        !field(n, "url", e->ws) || !field(n, "token", e->token)) return false;
    int32_t version = 0;
    esp_err_t rc = nvs_get_i32(n, "version", &version);
    if (rc == ESP_ERR_NVS_NOT_FOUND) {
        if (nvs_set_i32(n, "version", 1) != ESP_OK || nvs_commit(n) != ESP_OK) return false;
        rc = nvs_get_i32(n, "version", &version);
    }
    if (rc != ESP_OK || version != 1) return false;
    nvs_close(n);
    if (nvs_open("bian", NVS_READWRITE, &n) != ESP_OK || !field(n, "ota_url", e->ota)) return false;
    nvs_close(n);
    return esp_ota_set_boot_partition(next) == ESP_OK;
}

void app_main(void) {
    uart_config_t cfg = {.baud_rate=115200, .data_bits=UART_DATA_8_BITS,
        .parity=UART_PARITY_DISABLE, .stop_bits=UART_STOP_BITS_1, .source_clk=UART_SCLK_DEFAULT};
    if (uart_param_config(UART_NUM_0, &cfg) != ESP_OK ||
        uart_set_pin(UART_NUM_0, 43, 44, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE) != ESP_OK ||
        uart_driver_install(UART_NUM_0, 1024, 0, 0, NULL, 0) != ESP_OK) return;
    uart_flush_input(UART_NUM_0);
    reply("BIAN-FACTORY-READY\n");
    enrollment_t e = {0};
    bool ok = uart_read_bytes(UART_NUM_0, &e, sizeof(e), pdMS_TO_TICKS(20000)) == sizeof(e)
        && provision(&e);
    explicit_bzero(&e, sizeof(e));
    reply(ok ? "BIAN-FACTORY-NEW\n" : "BIAN-FACTORY-HOLD\n");
    if (ok) esp_restart();
}
