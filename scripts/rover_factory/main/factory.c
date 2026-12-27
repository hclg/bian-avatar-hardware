// One-time, tethered RAM application. Never flash this utility.
#include <string.h>
#include <ctype.h>
#include "driver/uart.h"
#include "esp_mac.h"
#include "esp_flash.h"
#include "esp_flash_chips/esp_flash_types.h"
#include "bootloader_flash_config.h"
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
    return rc == ESP_OK && !strcmp(buf, value);
}

static bool provision(enrollment_t *e) {
    reply("STEP-1\n");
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
    reply("STEP-2\n");
    uint32_t logical = 0, physical = 0;
    if (esp_flash_get_physical_size(NULL, &physical) != ESP_OK || physical != 0x1000000 ||
        esp_flash_get_size(NULL, &logical) != ESP_OK || !logical || logical > physical) {
        reply("STEP-0\n");
        return false;
    }
    // A RAM boot lacks the flash image header used to size the ROM and IDF
    // descriptors. Use the detected size only on this verified 16 MiB target.
    if (logical < physical) {
        bootloader_flash_update_size(physical);
        esp_flash_default_chip->size = physical;
        if (esp_flash_get_size(NULL, &logical) != ESP_OK || logical != physical) return false;
        reply("STEP-6\n");
    }
    const esp_partition_t *old = esp_ota_get_boot_partition();
#ifdef BIAN_GRANT_507
    esp_app_desc_t app;
    esp_ota_img_states_t state;
    if (!old || old->address != 0x20000 || old->subtype != ESP_PARTITION_SUBTYPE_APP_OTA_0 ||
        esp_ota_get_state_partition(old, &state) != ESP_OK || state != ESP_OTA_IMG_VALID ||
        esp_ota_get_partition_description(old, &app) != ESP_OK ||
        strncmp(app.project_name, "bian", sizeof(app.project_name)) ||
        strncmp(app.version, "5.0.6", sizeof(app.version))) return false;
#else
    const esp_partition_t *next = esp_partition_find_first(ESP_PARTITION_TYPE_APP,
            ESP_PARTITION_SUBTYPE_APP_OTA_0, "ota_0");
    esp_app_desc_t app;
    esp_ota_img_states_t state;
    if (!old || old->address != 0x410000 || old->subtype != ESP_PARTITION_SUBTYPE_APP_OTA_1 ||
        esp_ota_get_state_partition(old, &state) != ESP_OK || state != ESP_OTA_IMG_VALID ||
        esp_ota_get_partition_description(old, &app) != ESP_OK ||
        strncmp(app.project_name, "bian", sizeof(app.project_name)) ||
        strncmp(app.version, "5.0.5", sizeof(app.version)) ||
        !next || next->address != 0x20000 || next->size != 0x3f0000 ||
        esp_ota_get_partition_description(next, &app) != ESP_OK ||
        strncmp(app.project_name, "bian", sizeof(app.project_name)) ||
        strncmp(app.version, "5.0.6", sizeof(app.version))) return false;
#endif
    reply("STEP-3\n");
    if (nvs_flash_init() != ESP_OK) return false;
    reply("STEP-4\n");
    nvs_handle_t n;
    if (nvs_open("bian_board", NVS_READONLY, &n) != ESP_OK || !field(n, "uuid", e->uuid)) return false;
    nvs_close(n);
    if (nvs_open("bian_ws", NVS_READONLY, &n) != ESP_OK ||
        !field(n, "url", e->ws) || !field(n, "token", e->token)) return false;
    int32_t version = 0;
    esp_err_t rc = nvs_get_i32(n, "version", &version);
    if (rc != ESP_OK || version != 1) return false;
    nvs_close(n);
    if (nvs_open("bian", NVS_READONLY, &n) != ESP_OK || !field(n, "ota_url", e->ota)) return false;
    nvs_close(n);
    reply("STEP-5\n");
#ifdef BIAN_GRANT_507
    // Bootstrap only. Never select a boot partition or modify enrollment.
    const char *url = "https://bian.hclogo.cn/bian/firmware/5.0.7.bin";
    if (nvs_open("bian", NVS_READWRITE, &n) != ESP_OK) return false;
    bool ok = !field(n, "attempted_ver", "5.0.7") &&
        nvs_set_str(n, "release_url", url) == ESP_OK &&
        nvs_set_str(n, "ota_channel", "signed-v5") == ESP_OK &&
        nvs_set_str(n, "release_ver", "5.0.7") == ESP_OK &&
        nvs_commit(n) == ESP_OK;
    nvs_close(n);
    if (!ok || nvs_open("bian", NVS_READONLY, &n) != ESP_OK) return false;
    ok = field(n, "release_url", url) && field(n, "release_ver", "5.0.7") &&
         field(n, "ota_channel", "signed-v5");
    nvs_close(n);
    return ok;
#else
    return esp_ota_set_boot_partition(next) == ESP_OK;
#endif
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
    // The host issues exactly one hardware reset after NEW. A software reset
    // can keep the ROM download strap latched after a RAM-only boot.
}
