#include <esp_log.h>
#include <esp_err.h>
#include <esp_timer.h>
#include <esp_ota_ops.h>
#include <esp_system.h>
#include <nvs.h>
#include <nvs_flash.h>
#include <driver/gpio.h>
#include <esp_event.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>

#include "application.h"
#include "boot_policy.h"

#define TAG "main"

extern "C" void app_main(void)
{
    // Never erase device identity on startup failure. A pending image needs
    // a real gateway hello with matching audio before its health deadline.
    esp_ota_img_states_t state;
    if (esp_ota_get_state_partition(esp_ota_get_running_partition(), &state) == ESP_OK &&
        state == ESP_OTA_IMG_PENDING_VERIFY) {
        static esp_timer_handle_t watchdog;
        esp_timer_create_args_t args{};
        args.name = "trial";
        args.callback = [](void*) {
            esp_ota_img_states_t current;
            const bool pending = esp_ota_get_state_partition(esp_ota_get_running_partition(), &current) != ESP_OK ||
                                 current != ESP_OTA_IMG_VALID;
            if (bian::trial(pending, false, true) == bian::Trial::Rollback) {
                esp_ota_mark_app_invalid_rollback_and_reboot();
                esp_restart();
            }
        };
        ESP_ERROR_CHECK(esp_timer_create(&args, &watchdog));
        ESP_ERROR_CHECK(esp_timer_start_once(watchdog, bian::kTrialUs));
    }
    ESP_ERROR_CHECK(nvs_flash_init());

    // Initialize and run the application
    auto& app = Application::GetInstance();
    app.Initialize();
    app.Run();  // This function runs the main event loop and never returns
}
