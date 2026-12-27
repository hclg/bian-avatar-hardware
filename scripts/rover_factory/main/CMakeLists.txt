idf_component_register(SRCS "factory.c" PRIV_REQUIRES nvs_flash esp_driver_uart app_update spi_flash bootloader_support)
# IDF omits its normal image validator from RAM apps. Keep full OTA validation.
idf_component_get_property(boot bootloader_support COMPONENT_LIB)
target_sources(${boot} PRIVATE "$ENV{IDF_PATH}/components/bootloader_support/src/esp_image_format.c"
    "$ENV{IDF_PATH}/components/bootloader_support/src/bootloader_utility.c")

if(BIAN_GRANT_507 STREQUAL "ON")
    target_compile_definitions(${COMPONENT_LIB} PRIVATE BIAN_GRANT_507=1)
endif()
