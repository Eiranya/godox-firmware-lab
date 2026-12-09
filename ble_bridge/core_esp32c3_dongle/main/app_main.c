/**
 * @file app_main.c
 * @brief 合宙 CORE-ESP32-C3 (A12) Type-C 外挂三品牌蓝牙桥接固件主入口
 *
 * 核心特性：
 * 1. 双模 Type-C 防变砖机制：开机前 3 秒锁定原生 USB-Serial/JTAG；3 秒后无 PC Host 自动切
 *    GPIO18/19 为 UART1 (115200 8N1) 对接神牛 X3；随时支持 BOOT 长按 1.5s / Web / CLI 双向切换。
 * 2. 硬件 IO：D4(GPIO12) BLE状态灯、D5(GPIO13) 模式/爆闪灯、BOOT(GPIO9) 短按测试/长按切模、
 *    EXT_SYNC(GPIO4) 外部热靴/光敏下降沿 20ms 消抖触发闪光、GPIO6/7 备用排针 UART1。
 * 3. Wi-Fi SoftAP (OpenFlash-BLE-Bridge / 12345678, 192.168.4.1) + NimBLE 5.0 双角色共存。
 * 4. PC USB 交互式 CLI + 0xF0 二进制透传双兼容。
 */

#include "dongle_core.h"

#include <ctype.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "driver/gpio.h"
#include "driver/uart.h"
#include "driver/usb_serial_jtag.h"
#include "driver/usb_serial_jtag_vfs.h"
#include "esp_log.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "hal/usb_serial_jtag_ll.h"
#include "nvs_flash.h"

static const char *TAG = "CORE_C3_DONGLE";

/* ========================================================================= */
/* 全局运行状态                                                               */
/* ========================================================================= */

static SemaphoreHandle_t s_mode_mux  = NULL;
static SemaphoreHandle_t s_stats_mux = NULL;
static TaskHandle_t      s_io_task_h = NULL;

static volatile dongle_mode_t s_mode = DONGLE_MODE_USB_CLI;
static volatile bool          s_user_cli_active = false;
static volatile bool          s_usj_in_use_by_cli = false;

/* 异步模式切换请求（供 Web / 按键回调延迟触发） */
static volatile bool          s_pending_mode_switch = false;
static volatile dongle_mode_t s_pending_target_mode = DONGLE_MODE_USB_CLI;
static volatile int64_t       s_pending_switch_at_ms = 0;

/* LED 活动时间戳 */
static volatile int64_t s_ble_tx_until_ms = 0;
static volatile int64_t s_flash_led_until_ms = 0;

/* 外部同步口中断消抖 */
static volatile int64_t s_last_ext_sync_us = 0;

/* X3 UART1 统计信息 */
static x3_uart_stats_t s_uart_stats;

/* ========================================================================= */
/* 统计与 LED 指示通知                                                        */
/* ========================================================================= */

void dongle_notify_ble_tx_activity(void) {
    s_ble_tx_until_ms = (esp_timer_get_time() / 1000LL) + 220LL;
}

void dongle_notify_flash_activity(void) {
    s_flash_led_until_ms = (esp_timer_get_time() / 1000LL) + 320LL;
    if (s_stats_mux) {
        xSemaphoreTake(s_stats_mux, portMAX_DELAY);
        s_uart_stats.flash_triggers++;
        xSemaphoreGive(s_stats_mux);
    }
}

void dongle_get_uart_stats(x3_uart_stats_t *out) {
    if (!out || !s_stats_mux) return;
    int64_t now_ms = esp_timer_get_time() / 1000LL;
    xSemaphoreTake(s_stats_mux, portMAX_DELAY);
    *out = s_uart_stats;
    out->x3_online = (s_uart_stats.rx_frames > 0U && (now_ms - s_uart_stats.last_rx_ms) < 10000LL);
    xSemaphoreGive(s_stats_mux);
}

void dongle_uart_send_raw(const uint8_t *buf, size_t len) {
    if (!buf || len == 0U) return;
    int written = uart_write_bytes(X3_UART_PORT, (const char *)buf, len);
    if (written > 0 && s_stats_mux) {
        xSemaphoreTake(s_stats_mux, portMAX_DELAY);
        s_uart_stats.tx_bytes += (uint32_t)written;
        s_uart_stats.tx_frames++;
        xSemaphoreGive(s_stats_mux);
    }
}

static void cli_write_all(const uint8_t *data, size_t len) {
    if (!data || len == 0U || s_mode != DONGLE_MODE_USB_CLI || !usb_serial_jtag_is_driver_installed()) {
        return;
    }
    size_t off = 0U;
    int retries = 0;
    while (off < len) {
        if (s_mode != DONGLE_MODE_USB_CLI || !usb_serial_jtag_is_driver_installed()) {
            break;
        }
        size_t chunk = len - off;
        if (chunk > 64U) {
            chunk = 64U; /* 与 USB Full-Speed 64B 端点对齐，逐包稳健输出零截断 */
        }
        int w = usb_serial_jtag_write_bytes(data + off, chunk, pdMS_TO_TICKS(150));
        if (w > 0) {
            off += (size_t)w;
            retries = 0;
        } else {
            retries++;
            if (retries >= 3) {
                break;
            }
            vTaskDelay(pdMS_TO_TICKS(5));
        }
    }
}

void dongle_cli_print(const char *fmt, ...) {
    if (s_mode != DONGLE_MODE_USB_CLI || !usb_serial_jtag_is_driver_installed()) {
        return;
    }

    va_list ap1, ap2;
    va_start(ap1, fmt);
    va_copy(ap2, ap1);
    int needed = vsnprintf(NULL, 0, fmt, ap1);
    va_end(ap1);

    if (needed <= 0) {
        va_end(ap2);
        return;
    }

    if (needed < 256) {
        char sbuf[256];
        vsnprintf(sbuf, sizeof(sbuf), fmt, ap2);
        va_end(ap2);
        cli_write_all((const uint8_t *)sbuf, (size_t)needed);
    } else {
        char *dbuf = (char *)malloc((size_t)needed + 1U);
        if (dbuf) {
            vsnprintf(dbuf, (size_t)needed + 1U, fmt, ap2);
            va_end(ap2);
            cli_write_all((const uint8_t *)dbuf, (size_t)needed);
            free(dbuf);
        } else {
            va_end(ap2);
        }
    }
}

/* ========================================================================= */
/* 双模 Type-C 防变砖切换实现 (USB-Serial/JTAG <-> GPIO18/19 UART1)           */
/* ========================================================================= */

dongle_mode_t dongle_get_mode(void) {
    return s_mode;
}

bool dongle_is_usb_host_connected(void) {
    if (s_mode == DONGLE_MODE_X3_TYPEC) {
        return false;
    }
    return usb_serial_jtag_is_connected();
}

void dongle_request_mode_switch_async(dongle_mode_t new_mode, uint32_t delay_ms) {
    s_pending_target_mode = new_mode;
    s_pending_switch_at_ms = (esp_timer_get_time() / 1000LL) + (int64_t)delay_ms;
    s_pending_mode_switch = true;
}

esp_err_t dongle_set_mode(dongle_mode_t new_mode) {
    if (!s_mode_mux) return ESP_ERR_INVALID_STATE;

    xSemaphoreTake(s_mode_mux, portMAX_DELAY);
    if (s_mode == new_mode) {
        xSemaphoreGive(s_mode_mux);
        return ESP_OK;
    }

    if (new_mode == DONGLE_MODE_X3_TYPEC) {
        /* 切入 Type-C X3 外挂蓝牙模式：释放 USB-Serial/JTAG -> 映射 GPIO18(RX)/19(TX) 给 UART1 */
        if (usb_serial_jtag_is_driver_installed()) {
            const char *notice =
                "\r\n[模式切换] 正在切换 Type-C GPIO18(RX)/19(TX) 为硬件 UART1 (115200 8N1) 对接神牛 X3...\r\n"
                "[防变砖提示] 可通过 Web (http://192.168.4.1) 或长按 BOOT 1.5s 随时切回 PC USB 模式！\r\n";
            usb_serial_jtag_write_bytes(notice, strlen(notice), pdMS_TO_TICKS(80));
            usb_serial_jtag_wait_tx_done(pdMS_TO_TICKS(150));
        }

        /* 先置模式标志让 CLI 任务退出读阻塞 */
        s_mode = DONGLE_MODE_X3_TYPEC;
        for (int i = 0; i < 15 && s_usj_in_use_by_cli; ++i) {
            vTaskDelay(pdMS_TO_TICKS(10));
        }

        /* 降级日志避免往已断开的 VFS 输出，并卸载 USJ 驱动 */
        esp_log_level_set("*", ESP_LOG_ERROR);
        usb_serial_jtag_vfs_use_nonblocking();
        if (usb_serial_jtag_is_driver_installed()) {
            usb_serial_jtag_driver_uninstall();
        }

        /* 彻底关闭 USB PHY pad 和 D+ 1.5K 上拉，避免干扰神牛 X3 串口电平 */
        usb_serial_jtag_ll_phy_enable_pad(false);
        const usb_serial_jtag_pull_override_vals_t no_pull = {
            .dp_pu = false, .dp_pd = false, .dm_pu = false, .dm_pd = false
        };
        usb_serial_jtag_ll_phy_enable_pull_override(&no_pull);

        gpio_reset_pin(ALT_UART_TX_GPIO);
        gpio_reset_pin(ALT_UART_RX_GPIO);
        gpio_reset_pin(TYPEC_UART_RX_GPIO);
        gpio_reset_pin(TYPEC_UART_TX_GPIO);

        /* 绑定 UART1 到 Type-C D+ (GPIO19 TX) 与 D- (GPIO18 RX) */
        ESP_ERROR_CHECK(uart_set_pin(
            X3_UART_PORT,
            TYPEC_UART_TX_GPIO,
            TYPEC_UART_RX_GPIO,
            UART_PIN_NO_CHANGE,
            UART_PIN_NO_CHANGE
        ));
        gpio_pullup_en(TYPEC_UART_RX_GPIO);
        uart_flush_input(X3_UART_PORT);
    } else {
        /* 安全切回 PC USB-Serial/JTAG 模式：UART1 退回备用排针 GPIO6/7 -> 恢复原生 USB PHY */
        gpio_reset_pin(TYPEC_UART_RX_GPIO);
        gpio_reset_pin(TYPEC_UART_TX_GPIO);

        ESP_ERROR_CHECK(uart_set_pin(
            X3_UART_PORT,
            ALT_UART_TX_GPIO,
            ALT_UART_RX_GPIO,
            UART_PIN_NO_CHANGE,
            UART_PIN_NO_CHANGE
        ));
        gpio_pullup_en(ALT_UART_RX_GPIO);
        uart_flush_input(X3_UART_PORT);

        /* 恢复原生 USB-Serial/JTAG PHY，电脑立即重新枚举 COM 口 */
        usb_serial_jtag_ll_phy_disable_pull_override();
        usb_serial_jtag_ll_phy_set_defaults();

        if (!usb_serial_jtag_is_driver_installed()) {
            usb_serial_jtag_driver_config_t usj_cfg = {
                .tx_buffer_size = 2048,
                .rx_buffer_size = 1024,
            };
            usb_serial_jtag_driver_install(&usj_cfg);
        }

        esp_log_level_set("*", ESP_LOG_INFO);
        s_mode = DONGLE_MODE_USB_CLI;

        vTaskDelay(pdMS_TO_TICKS(100));
        dongle_cli_print("\r\n[模式切换] 已切回 PC USB-Serial/JTAG 控制台模式 (备用排针 UART1=GPIO6/7)\r\n> ");
    }

    xSemaphoreGive(s_mode_mux);
    return ESP_OK;
}

/* ========================================================================= */
/* 外部同步中断 (GPIO4 下降沿 + 20ms 消抖) 与 IO 状态服务任务                 */
/* ========================================================================= */

static void IRAM_ATTR ext_sync_isr_handler(void *arg) {
    (void)arg;
    int64_t now_us = esp_timer_get_time();
    if (now_us - s_last_ext_sync_us >= 20000LL) { /* 20ms 硬件消抖窗口 */
        s_last_ext_sync_us = now_us;
        BaseType_t woken = pdFALSE;
        if (s_io_task_h) {
            vTaskNotifyGiveFromISR(s_io_task_h, &woken);
        }
        if (woken) {
            portYIELD_FROM_ISR();
        }
    }
}

static void set_led(gpio_num_t pin, bool on) {
    gpio_set_level(pin, on ? LED_ACTIVE_LEVEL : !LED_ACTIVE_LEVEL);
}

static void io_service_task(void *param) {
    (void)param;
    bool btn_pressed = false;
    bool btn_long_fired = false;
    int64_t btn_down_ms = 0;

    while (true) {
        /* 1) 响应外部热靴/光敏同步中断 (20ms 周期阻塞等待通知) */
        if (ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(20)) > 0) {
            ESP_LOGI(TAG, "EXT_SYNC (GPIO4) 下降沿触发 -> 立即发射常亮灯闪光脉冲!");
            ble_engine_trigger_flash_pulse(0U);
        }

        int64_t now_ms = esp_timer_get_time() / 1000LL;

        /* 2) 处理异步模式切换请求 (来自 Web / 定时切换) */
        if (s_pending_mode_switch && now_ms >= s_pending_switch_at_ms) {
            s_pending_mode_switch = false;
            dongle_set_mode(s_pending_target_mode);
        }

        /* 3) 板载 BOOT 键 (GPIO9 低有效)：短按=闪光测试，长按 1.5s=切换模式 */
        bool low = (gpio_get_level(BTN_BOOT_GPIO) == 0);
        if (low && !btn_pressed) {
            btn_pressed = true;
            btn_long_fired = false;
            btn_down_ms = now_ms;
        } else if (low && btn_pressed) {
            if (!btn_long_fired && (now_ms - btn_down_ms) >= 1500LL) {
                btn_long_fired = true;
                dongle_mode_t next = (s_mode == DONGLE_MODE_USB_CLI)
                                         ? DONGLE_MODE_X3_TYPEC
                                         : DONGLE_MODE_USB_CLI;
                /* 双灯快闪提示模式切换 */
                for (int k = 0; k < 3; ++k) {
                    set_led(LED_BLE_GPIO, true);
                    set_led(LED_MODE_GPIO, true);
                    vTaskDelay(pdMS_TO_TICKS(45));
                    set_led(LED_BLE_GPIO, false);
                    set_led(LED_MODE_GPIO, false);
                    vTaskDelay(pdMS_TO_TICKS(45));
                }
                dongle_set_mode(next);
            }
        } else if (!low && btn_pressed) {
            int64_t held = now_ms - btn_down_ms;
            btn_pressed = false;
            if (!btn_long_fired && held >= 35LL && held < 1500LL) {
                ESP_LOGI(TAG, "BOOT 短按 (%lldms) -> 手动触发常亮灯闪光测试", (long long)held);
                ble_engine_trigger_flash_pulse(0U);
            }
        }

        /* 4) D4 (GPIO12, LED_BLE_GPIO): 快闪=发包, 常亮=已连常亮灯, 慢闪=扫描/待机 */
        bool d4_on = false;
        if (now_ms < s_ble_tx_until_ms) {
            d4_on = (((now_ms / 40LL) & 1LL) == 0);
        } else if (ble_engine_connected_light_count() > 0) {
            d4_on = true;
        } else if (ble_engine_is_scanning()) {
            d4_on = (((now_ms / 250LL) & 1LL) == 0);
        } else {
            d4_on = (((now_ms / 800LL) & 1LL) == 0);
        }
        set_led(LED_BLE_GPIO, d4_on);

        /* 5) D5 (GPIO13, LED_MODE_GPIO): 爆闪=闪光脉冲, 常亮=Type-C X3模式, 灭=PC USB模式 */
        bool d5_on = false;
        if (now_ms < s_flash_led_until_ms || ble_engine_is_flashing()) {
            d5_on = (((now_ms / 30LL) & 1LL) == 0);
        } else {
            d5_on = (s_mode == DONGLE_MODE_X3_TYPEC);
        }
        set_led(LED_MODE_GPIO, d5_on);
    }
}

/* ========================================================================= */
/* UART1 X3 协议接收任务 (兼容 Type-C GPIO18/19 与 备用排针 GPIO6/7)          */
/* ========================================================================= */

static void uart_x3_rx_task(void *param) {
    (void)param;
    x3p_uart_parser_t parser;
    x3p_uart_parser_init(&parser, X3P_ROLE_COPROCESSOR);
    uint8_t rx_buf[64];
    x3p_frame_t frame;

    while (true) {
        int n = uart_read_bytes(X3_UART_PORT, rx_buf, sizeof(rx_buf), pdMS_TO_TICKS(15));
        if (n <= 0) {
            continue;
        }

        xSemaphoreTake(s_stats_mux, portMAX_DELAY);
        s_uart_stats.rx_bytes += (uint32_t)n;
        xSemaphoreGive(s_stats_mux);

        for (int i = 0; i < n; ++i) {
            uint32_t prev_crc = parser.crc_errors;
            if (x3p_uart_parser_feed_byte(&parser, rx_buf[i], &frame)) {
                xSemaphoreTake(s_stats_mux, portMAX_DELAY);
                s_uart_stats.rx_frames++;
                s_uart_stats.last_rx_ms = esp_timer_get_time() / 1000LL;
                if (!frame.is_ack && frame.cmd == X3P_CMD_TELEMETRY_STATUS) {
                    if (x3p_decode_b9_telemetry(frame.payload, frame.len, &s_uart_stats.last_b9)) {
                        s_uart_stats.has_b9 = true;
                    }
                }
                xSemaphoreGive(s_stats_mux);

                ble_engine_handle_x3_frame(&frame);
            } else if (parser.crc_errors != prev_crc) {
                xSemaphoreTake(s_stats_mux, portMAX_DELAY);
                s_uart_stats.crc_errors = parser.crc_errors;
                xSemaphoreGive(s_stats_mux);
            }
        }
    }
}

/* ========================================================================= */
/* PC USB 交互式 CLI 终端 + 二进制 0xF0 帧透传                                */
/* ========================================================================= */

static void cli_print_help(void) {
    dongle_cli_print(
        "\r\n================ 合宙 CORE-ESP32-C3 外挂蓝牙控制台 ================\r\n"
        "  help                                 查看本帮助\r\n"
        "  status                               查看模式/蓝牙/UART/灯光/内存状态\r\n"
        "  scan                                 发起 5 秒 BLE 主动扫描\r\n"
        "  list                                 列出扫描到的设备 (最多32台, 三品牌灯置顶) 与已连灯具\r\n"
        "  conn <idx> [godox|zhiyun|sis|nor]    连接扫描列表中第 idx 台设备\r\n"
        "  disc <idx>                           断开已连第 idx 台灯具\r\n"
        "  cct <K> <bri>                        设置色温(1800-10000)与亮度(0-100)\r\n"
        "  hsi <hue> <sat> <bri>                设置HSI(色相0-360 饱和度0-100 亮度0-100)\r\n"
        "  fx <grp> <sub1> <bri>                设置FX特效组(1-9) 子项(1-10) 亮度(0-100)\r\n"
        "  off                                  关闭所有目标品牌常亮灯\r\n"
        "  flash [ms]                           触发常亮灯闪光脉冲(可选临时脉宽ms)\r\n"
        "  prog <play|stop|preset N>            控制16步灯光编程 (N=0..3)\r\n"
        "  groups                               查看 A..F 组别影子状态与绑定表\r\n"
        "  bind <mac> <A..F|NONE> [0|1|2]       绑定灯具到引闪器组别并保存NVS\r\n"
        "  mesh <netkey32> <appkey32> <dstHex>  配置并保存神牛Mesh密钥到NVS\r\n"
        "  mode <x3|usb>                        切换 Type-C X3 UART1 模式 / PC USB 模式\r\n"
        "  (注: 直接发送二进制 0xF0 0xB0..0xBC 帧也将自动识别解析)\r\n"
        "===================================================================\r\n"
    );
}

static void cli_print_status(void) {
    x3_uart_stats_t us;
    light_live_state_t live;
    flash_sync_cfg_t fc;
    timeline_status_t tl;
    godox_mesh_cfg_t mc;
    dongle_get_uart_stats(&us);
    ble_engine_get_live_state(&live);
    ble_engine_get_flash_cfg(&fc);
    ble_engine_get_prog_status(&tl);
    ble_engine_get_mesh_cfg(&mc);

    char net_hex[33], app_hex[33];
    dongle_format_hex(mc.net_key, 16, net_hex, sizeof(net_hex));
    dongle_format_hex(mc.app_key, 16, app_hex, sizeof(app_hex));

    dongle_cli_print(
        "\r\n--- 系统状态 [%s] ---\r\n"
        "  模式: %s | USB Host: %s | 蓝牙名: %s | App连入: %s\r\n"
        "  热点: %s (密码 %s) | Web: http://192.168.4.1 | STA: %d\r\n"
        "  已连常亮灯: %d / %d | 扫描中: %s | 空闲内存: %lu B\r\n"
        "  UART1: RX=%luB(%lu帧) TX=%luB(%lu帧) CRC错=%lu X3在线=%s\r\n"
        "  当前灯光: mode=%u mask=0x%02X dim=%u%% cct=%uK hue=%u sat=%u fx=%u/%u\r\n"
        "  闪光同步: pulse=%ums peak=%u%%/%uK base=%u%%/%uK v3=%d 触发=%lu次\r\n"
        "  16步编程: %s 预设#%u 步=%u/%u\r\n"
        "  神牛Mesh: dst=0x%04X src=0x%04X iv=%lu seq=%lu\r\n"
        "    NetKey: %s\r\n"
        "    AppKey: %s\r\n",
        DONGLE_FW_VERSION,
        (s_mode == DONGLE_MODE_X3_TYPEC) ? "X3_TYPEC(GPIO18/19)" : "USB_CLI(备用UART=GPIO6/7)",
        dongle_is_usb_host_connected() ? "YES" : "NO",
        DONGLE_BLE_NAME,
        ble_engine_is_app_connected() ? "YES" : "NO",
        DONGLE_WIFI_SSID, DONGLE_WIFI_PASS, web_server_get_sta_count(),
        ble_engine_connected_light_count(), MAX_LIGHT_PEERS,
        ble_engine_is_scanning() ? "YES" : "NO",
        (unsigned long)esp_get_free_heap_size(),
        (unsigned long)us.rx_bytes, (unsigned long)us.rx_frames,
        (unsigned long)us.tx_bytes, (unsigned long)us.tx_frames,
        (unsigned long)us.crc_errors, us.x3_online ? "YES" : "NO",
        live.mode, live.brand_mask, live.dim, live.kelvin, live.hue, live.sat, live.fx_grp, live.fx_sub,
        fc.pulse_ms, fc.peak_dim, fc.peak_cct, fc.base_dim, fc.base_cct, fc.godox_v3_flash ? 1 : 0,
        (unsigned long)us.flash_triggers,
        tl.running ? "运行中" : "已停止", tl.preset_id, tl.cur_step, tl.total_steps,
        mc.dst_addr, mc.src_addr, (unsigned long)mc.iv_index, (unsigned long)mc.seq,
        net_hex, app_hex
    );
}

static void cli_print_list(void) {
    ble_light_peer_t peers[MAX_LIGHT_PEERS];
    size_t pcnt = ble_engine_get_peers(peers, MAX_LIGHT_PEERS);
    dongle_cli_print("\r\n--- 已连接常亮灯 (%u / %d) ---\r\n", (unsigned)pcnt, MAX_LIGHT_PEERS);
    for (size_t i = 0; i < pcnt; ++i) {
        char mac[18];
        dongle_format_mac(peers[i].addr.val, mac);
        dongle_cli_print("  [%u] %-16s %-12s %s handle=0x%04X (%s)\r\n",
                         (unsigned)i, peers[i].name, dongle_brand_name(peers[i].brand),
                         mac, peers[i].write_val_handle,
                         peers[i].write_val_handle ? "就绪" : "发现中");
    }

    ble_scan_item_t *scans = (ble_scan_item_t *)calloc(MAX_SCAN_RESULTS, sizeof(ble_scan_item_t));
    if (!scans) {
        dongle_cli_print("内存不足，无法读取扫描列表。\r\n");
        return;
    }
    size_t scnt = ble_engine_get_scan_list(scans, MAX_SCAN_RESULTS);
    dongle_cli_print("--- BLE 扫描列表 (%u / %d, 已识别三品牌灯具置顶) ---\r\n", (unsigned)scnt, MAX_SCAN_RESULTS);
    for (size_t i = 0; i < scnt; ++i) {
        char mac[18];
        dongle_format_mac(scans[i].addr.val, mac);
        dongle_cli_print("  [%2u] %-18s %-12s %s  %4d dBm\r\n",
                         (unsigned)i, scans[i].name, dongle_brand_name(scans[i].brand),
                         mac, (int)scans[i].rssi);
    }
    free(scans);
}

static void cli_exec_line(char *line) {
    char *argv[8] = {0};
    int argc = 0;
    char *p = line;
    while (*p && argc < 8) {
        while (*p && isspace((unsigned char)*p)) p++;
        if (!*p) break;
        argv[argc++] = p;
        while (*p && !isspace((unsigned char)*p)) p++;
        if (*p) *p++ = '\0';
    }
    if (argc == 0) return;

    const char *cmd = argv[0];
    if (strcmp(cmd, "help") == 0 || strcmp(cmd, "?") == 0) {
        cli_print_help();
    } else if (strcmp(cmd, "status") == 0) {
        cli_print_status();
    } else if (strcmp(cmd, "scan") == 0) {
        ble_engine_start_scan(5000U, false);
        dongle_cli_print("已启动 5 秒 BLE 主动扫描，请稍后输入 list 查看结果。\r\n");
    } else if (strcmp(cmd, "list") == 0) {
        cli_print_list();
    } else if (strcmp(cmd, "conn") == 0 && argc >= 2) {
        int idx = atoi(argv[1]);
        light_brand_t b = BRAND_UNKNOWN;
        if (argc >= 3) {
            if (strcmp(argv[2], "godox") == 0) b = BRAND_GODOX_MESH;
            else if (strcmp(argv[2], "zhiyun") == 0) b = BRAND_ZHIYUN_ZYBL;
            else if (strcmp(argv[2], "sis") == 0) b = BRAND_SIDANDE_SIS;
            else if (strcmp(argv[2], "nor") == 0) b = BRAND_SIDANDE_NOR;
        }
        esp_err_t err = ble_engine_connect_by_index(idx, b);
        dongle_cli_print("连接扫描项 #%d -> %s\r\n", idx, (err == ESP_OK) ? "已发起" : "失败(索引越界?)");
    } else if (strcmp(cmd, "disc") == 0 && argc >= 2) {
        int idx = atoi(argv[1]);
        esp_err_t err = ble_engine_disconnect_peer(idx);
        dongle_cli_print("断开灯具 #%d -> %s\r\n", idx, (err == ESP_OK) ? "已发送断开" : "未找到");
    } else if (strcmp(cmd, "cct") == 0 && argc >= 3) {
        light_live_state_t st;
        ble_engine_get_live_state(&st);
        st.mode = X3P_MODE_CCT;
        st.kelvin = (uint16_t)atoi(argv[1]);
        st.dim = (uint8_t)atoi(argv[2]);
        ble_engine_apply_light(&st, true);
        dongle_cli_print("已下发 CCT: %uK, 亮度 %u%%\r\n", st.kelvin, st.dim);
    } else if (strcmp(cmd, "hsi") == 0 && argc >= 4) {
        light_live_state_t st;
        ble_engine_get_live_state(&st);
        st.mode = X3P_MODE_HSI;
        st.hue = (uint16_t)atoi(argv[1]);
        st.sat = (uint8_t)atoi(argv[2]);
        st.dim = (uint8_t)atoi(argv[3]);
        ble_engine_apply_light(&st, true);
        dongle_cli_print("已下发 HSI: Hue=%u° Sat=%u%% Dim=%u%%\r\n", st.hue, st.sat, st.dim);
    } else if (strcmp(cmd, "fx") == 0 && argc >= 4) {
        light_live_state_t st;
        ble_engine_get_live_state(&st);
        st.mode = X3P_MODE_FX;
        st.fx_grp = (uint8_t)atoi(argv[1]);
        st.fx_sub = (uint8_t)atoi(argv[2]);
        st.dim = (uint8_t)atoi(argv[3]);
        ble_engine_apply_light(&st, true);
        dongle_cli_print("已下发 FX: 组=%u 子项=%u 亮度=%u%%\r\n", st.fx_grp, st.fx_sub, st.dim);
    } else if (strcmp(cmd, "off") == 0) {
        light_live_state_t st;
        ble_engine_get_live_state(&st);
        st.mode = X3P_MODE_OFF;
        st.dim = 0U;
        ble_engine_apply_light(&st, true);
        dongle_cli_print("已下发关灯指令。\r\n");
    } else if (strcmp(cmd, "flash") == 0) {
        uint16_t ms = (argc >= 2) ? (uint16_t)atoi(argv[1]) : 0U;
        ble_engine_trigger_flash_pulse(ms);
        dongle_cli_print("[FLASH] 已触发常亮灯闪光脉冲 (ms=%u, 0表示默认脉宽)\r\n", ms);
    } else if (strcmp(cmd, "groups") == 0) {
        light_group_state_t gs[NUM_MAIN_GROUPS];
        ble_engine_get_groups(gs, NUM_MAIN_GROUPS);
        dongle_cli_print("\r\n--- 引闪器主展示组 (A..F) ---\r\n");
        for (int i = 0; i < NUM_MAIN_GROUPS; ++i) {
            dongle_cli_print("  [%s] %s  %-8s %3u%%  %5uK  mode=%u\r\n",
                             x3p_gid_label(gs[i].gid),
                             gs[i].enabled ? "ON " : "OFF",
                             gs[i].power_label,
                             gs[i].dim, gs[i].kelvin, gs[i].light_mode);
        }
        light_group_binding_t bs[MAX_GROUP_BINDINGS];
        ble_engine_get_bindings(bs, MAX_GROUP_BINDINGS);
        dongle_cli_print("--- NVS 固定绑定表 ---\r\n");
        for (int i = 0; i < MAX_GROUP_BINDINGS; ++i) {
            if (!bs[i].valid) continue;
            char mac[18];
            dongle_format_mac(bs[i].mac, mac);
            dongle_cli_print("  #%d %-16s %-11s %s -> [%s] policy=%s dst=0x%04X\r\n",
                             i, bs[i].name, dongle_brand_name(bs[i].brand), mac,
                             x3p_gid_label(bs[i].gid), dongle_policy_name(bs[i].sync_policy), bs[i].mesh_dst);
        }
    } else if (strcmp(cmd, "bind") == 0 && argc >= 3) {
        uint8_t mac[6];
        if (!dongle_parse_mac(argv[1], mac)) {
            dongle_cli_print("MAC 格式错误，示例: bind AA:BB:CC:DD:EE:FF A 2\r\n");
        } else {
            light_group_binding_t rec;
            memset(&rec, 0, sizeof(rec));
            ble_engine_find_binding_by_mac(mac, &rec, NULL);
            memcpy(rec.mac, mac, 6);
            rec.valid = true;
            rec.gid = dongle_parse_gid_str(argv[2]);
            rec.sync_policy = (argc >= 4) ? (uint8_t)atoi(argv[3]) : SYNC_POLICY_HYBRID_BOTH;
            rec.auto_reconnect = true;
            int slot = -1;
            esp_err_t err = ble_engine_upsert_binding(&rec, &slot);
            dongle_cli_print("绑定 %s -> 组 %s (槽#%d) -> %s\r\n",
                             argv[1], x3p_gid_label(rec.gid), slot, (err == ESP_OK) ? "已保存NVS" : "失败");
        }
    } else if (strcmp(cmd, "prog") == 0 && argc >= 2) {
        if (strcmp(argv[1], "play") == 0) {
            ble_engine_prog_set_running(true);
            dongle_cli_print("16 步时间轴编程已启动。\r\n");
        } else if (strcmp(argv[1], "stop") == 0) {
            ble_engine_prog_set_running(false);
            dongle_cli_print("16 步时间轴编程已停止。\r\n");
        } else if (strcmp(argv[1], "preset") == 0 && argc >= 3) {
            uint8_t pid = (uint8_t)atoi(argv[2]);
            ble_engine_prog_load_preset(pid, true);
            dongle_cli_print("已加载并启动预设 #%u。\r\n", pid);
        } else {
            dongle_cli_print("用法: prog <play|stop|preset 0..3>\r\n");
        }
    } else if (strcmp(cmd, "mesh") == 0 && argc >= 4) {
        godox_mesh_cfg_t mc;
        ble_engine_get_mesh_cfg(&mc);
        if (!dongle_parse_hex(argv[1], mc.net_key, 16) || !dongle_parse_hex(argv[2], mc.app_key, 16)) {
            dongle_cli_print("错误: netkey 与 appkey 必须为 32 位十六进制字符!\r\n");
        } else {
            mc.dst_addr = (uint16_t)strtoul(argv[3], NULL, 16);
            esp_err_t err = ble_engine_set_mesh_cfg(&mc, true);
            dongle_cli_print("神牛 Mesh 密钥更新 (dst=0x%04X) -> %s\r\n",
                             mc.dst_addr, (err == ESP_OK) ? "已保存至 NVS" : "NVS 保存失败");
        }
    } else if (strcmp(cmd, "mode") == 0 && argc >= 2) {
        if (strcmp(argv[1], "x3") == 0 || strcmp(argv[1], "x3_typec") == 0) {
            dongle_set_mode(DONGLE_MODE_X3_TYPEC);
        } else if (strcmp(argv[1], "usb") == 0) {
            dongle_cli_print("当前已在 PC USB 模式。\r\n");
        } else {
            dongle_cli_print("用法: mode <x3|usb>\r\n");
        }
    } else {
        dongle_cli_print("未知命令 '%s'，输入 help 查看帮助。\r\n", cmd);
    }
}

static void usb_cli_task(void *param) {
    (void)param;
    char line[256];
    size_t line_len = 0;
    uint8_t rx[64];

    x3p_uart_parser_t bin_parser;
    x3p_uart_parser_init(&bin_parser, X3P_ROLE_MCU);
    bool in_bin_frame = false;
    int64_t bin_last_ms = 0;
    x3p_frame_t bin_frame;

    while (true) {
        if (s_mode != DONGLE_MODE_USB_CLI || !usb_serial_jtag_is_driver_installed()) {
            line_len = 0;
            in_bin_frame = false;
            vTaskDelay(pdMS_TO_TICKS(50));
            continue;
        }

        s_usj_in_use_by_cli = true;
        int n = usb_serial_jtag_read_bytes(rx, sizeof(rx), pdMS_TO_TICKS(30));
        s_usj_in_use_by_cli = false;

        int64_t now_ms = esp_timer_get_time() / 1000LL;
        if (in_bin_frame && (now_ms - bin_last_ms) > 250LL) {
            in_bin_frame = false;
            x3p_uart_parser_init(&bin_parser, X3P_ROLE_MCU);
        }

        if (n <= 0) {
            continue;
        }

        s_user_cli_active = true;

        for (int i = 0; i < n; ++i) {
            uint8_t b = rx[i];

            /* 二进制 0xF0 扩展帧透明接入（支持上位机直连 USB-C 发 0xF0 帧！） */
            if (!in_bin_frame && line_len == 0U && b == X3P_FRAME_HEADER) {
                in_bin_frame = true;
                x3p_uart_parser_init(&bin_parser, X3P_ROLE_MCU);
            }

            if (in_bin_frame) {
                bin_last_ms = now_ms;
                uint32_t prev_err = bin_parser.crc_errors + bin_parser.invalid_bytes;
                if (x3p_uart_parser_feed_byte(&bin_parser, b, &bin_frame)) {
                    in_bin_frame = false;
                    ble_engine_handle_host_cmd_frame(&bin_frame, false, true);
                    uint8_t ack[2];
                    size_t an = x3p_uart_encode_ack(bin_frame.cmd, ack, sizeof(ack));
                    if (an > 0U) {
                        usb_serial_jtag_write_bytes(ack, an, pdMS_TO_TICKS(30));
                    }
                } else if ((bin_parser.crc_errors + bin_parser.invalid_bytes) != prev_err) {
                    in_bin_frame = false;
                }
                continue;
            }

            /* 文本 CLI 解析 */
            if (b == '\r' || b == '\n') {
                if (line_len > 0U) {
                    usb_serial_jtag_write_bytes("\r\n", 2, pdMS_TO_TICKS(20));
                    line[line_len] = '\0';
                    cli_exec_line(line);
                    line_len = 0U;
                    if (s_mode == DONGLE_MODE_USB_CLI) {
                        dongle_cli_print("> ");
                    }
                }
            } else if (b == 0x08U || b == 0x7FU) {
                if (line_len > 0U) {
                    line_len--;
                    usb_serial_jtag_write_bytes("\b \b", 3, pdMS_TO_TICKS(20));
                }
            } else if (b >= 0x20U && b < 0x7FU) {
                if (line_len + 1U < sizeof(line)) {
                    line[line_len++] = (char)b;
                    usb_serial_jtag_write_bytes(&b, 1, pdMS_TO_TICKS(20));
                }
            }
        }
    }
}

/* ========================================================================= */
/* 开机 3 秒安全检测任务（防变砖核心）                                        */
/* ========================================================================= */

static void boot_autodetect_task(void *param) {
    (void)param;
    dongle_cli_print(
        "\r\n============================================================\r\n"
        "  合宙 CORE-ESP32-C3 Type-C 外挂三品牌蓝牙模块 (%s)\r\n"
        "  蓝牙名: %s | Web 热点: %s (12345678) -> http://192.168.4.1\r\n"
        "  [防变砖窗口] 3 秒内检测 PC USB 主机...\r\n"
        "============================================================\r\n",
        DONGLE_FW_VERSION, DONGLE_BLE_NAME, DONGLE_WIFI_SSID
    );

    vTaskDelay(pdMS_TO_TICKS(3000));

    if (s_mode == DONGLE_MODE_USB_CLI) {
        if (!s_user_cli_active && !usb_serial_jtag_is_connected()) {
            /* 3 秒后未检测到 PC USB Host -> 说明接在神牛 X3 或独立供电上，自动切换 Type-C UART1！ */
            dongle_set_mode(DONGLE_MODE_X3_TYPEC);
        } else {
            dongle_cli_print("[检测完成] 已连接 PC USB 主机 -> 保持 PC USB 控制台模式。\r\n"
                             "输入 help 查看指令，输入 mode x3 切换至神牛 X3 Type-C 模式。\r\n> ");
        }
    }

    vTaskDelete(NULL);
}

/* ========================================================================= */
/* 硬件初始化与主入口                                                         */
/* ========================================================================= */

static void init_hardware_gpio_and_uart(void) {
    /* 1. D4 (GPIO12) & D5 (GPIO13) LED 输出 */
    gpio_config_t led_cfg = {
        .pin_bit_mask = (1ULL << LED_BLE_GPIO) | (1ULL << LED_MODE_GPIO),
        .mode = GPIO_MODE_OUTPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    ESP_ERROR_CHECK(gpio_config(&led_cfg));
    set_led(LED_BLE_GPIO, true);
    set_led(LED_MODE_GPIO, false);

    /* 2. 板载 BOOT 键 (GPIO9) 低有效上拉 */
    gpio_config_t btn_cfg = {
        .pin_bit_mask = (1ULL << BTN_BOOT_GPIO),
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    ESP_ERROR_CHECK(gpio_config(&btn_cfg));

    /* 3. 外部同步输入 EXT_SYNC (GPIO4) 上拉 + 下降沿中断 + 20ms 消抖 */
    gpio_config_t sync_cfg = {
        .pin_bit_mask = (1ULL << EXT_SYNC_GPIO),
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_NEGEDGE,
    };
    ESP_ERROR_CHECK(gpio_config(&sync_cfg));
    ESP_ERROR_CHECK(gpio_install_isr_service(0));
    ESP_ERROR_CHECK(gpio_isr_handler_add(EXT_SYNC_GPIO, ext_sync_isr_handler, NULL));

    /* 4. 原生 USB-Serial/JTAG 驱动（开机先保持 GPIO18/19 归 USB，绝不夺取！） */
    usb_serial_jtag_driver_config_t usj_cfg = {
        .tx_buffer_size = 2048,
        .rx_buffer_size = 1024,
    };
    ESP_ERROR_CHECK(usb_serial_jtag_driver_install(&usj_cfg));

    /* 5. UART1 (115200 8N1) 初始挂载到备用排针 GPIO6(TX)/GPIO7(RX) */
    uart_config_t uart_cfg = {
        .baud_rate = X3P_UART_BAUD,
        .data_bits = UART_DATA_8_BITS,
        .parity = UART_PARITY_DISABLE,
        .stop_bits = UART_STOP_BITS_1,
        .flow_ctrl = UART_HW_FLOWCTRL_DISABLE,
        .source_clk = UART_SCLK_DEFAULT,
    };
    ESP_ERROR_CHECK(uart_driver_install(X3_UART_PORT, 1024, 512, 0, NULL, 0));
    ESP_ERROR_CHECK(uart_param_config(X3_UART_PORT, &uart_cfg));
    ESP_ERROR_CHECK(uart_set_pin(
        X3_UART_PORT,
        ALT_UART_TX_GPIO,
        ALT_UART_RX_GPIO,
        UART_PIN_NO_CHANGE,
        UART_PIN_NO_CHANGE
    ));
    gpio_pullup_en(ALT_UART_RX_GPIO);
}

void app_main(void) {
    esp_err_t ret = nvs_flash_init();
    if (ret == ESP_ERR_NVS_NO_FREE_PAGES || ret == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        ESP_ERROR_CHECK(nvs_flash_init());
    }

    s_mode_mux  = xSemaphoreCreateMutex();
    s_stats_mux = xSemaphoreCreateMutex();
    memset(&s_uart_stats, 0, sizeof(s_uart_stats));

    init_hardware_gpio_and_uart();

    /* 启动 Wi-Fi SoftAP + 内置中文 Web 控制台 (与 NimBLE 共存) */
    ESP_ERROR_CHECK(web_server_init());

    /* 启动 NimBLE 5.0 双角色三品牌蓝牙引擎 */
    ESP_ERROR_CHECK(ble_engine_init());

    /* 启动各后台任务 */
    xTaskCreate(io_service_task, "io_svc", 3072, NULL, 10, &s_io_task_h);
    xTaskCreate(uart_x3_rx_task, "x3_uart_rx", 3072, NULL, 12, NULL);
    xTaskCreate(usb_cli_task, "usb_cli", 5120, NULL, 6, NULL);
    xTaskCreate(boot_autodetect_task, "boot_auto", 3072, NULL, 5, NULL);

    ESP_LOGI(TAG, "合宙 CORE-ESP32-C3 外挂蓝牙固件初始化完成 (空闲堆=%lu B)",
             (unsigned long)esp_get_free_heap_size());
}
