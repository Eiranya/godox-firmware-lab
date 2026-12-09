/**
 * @file dongle_core.h
 * @brief 合宙 CORE-ESP32-C3 (A12) Type-C 外挂蓝牙桥接固件核心共享定义与跨模块接口 (2.0.0-aurora)
 *
 * 硬件平台：合宙 CORE-ESP32-C3 A12 简约版（ESP32-C3 QFN32 rev v0.4，4MB 复旦微 Flash，DIO 模式）
 * 核心升级：引闪器分组（Group A–F / 0–9）绑定持久化引擎 + 实时属性镜像协同 + Aurora Studio 极简中控台
 */

#ifndef DONGLE_CORE_H
#define DONGLE_CORE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "driver/gpio.h"
#include "driver/uart.h"
#include "esp_err.h"
#include "host/ble_hs.h"

#include "brand_ble_encoders.h"
#include "x3pro_bridge_proto.h"

#ifdef __cplusplus
extern "C" {
#endif

/* ========================================================================= */
/* 硬件引脚规范（合宙 CORE-ESP32-C3 A12 严格约束，禁止 QIO 冲突）             */
/* ========================================================================= */

#define LED_BLE_GPIO          GPIO_NUM_12   /* 板载 D4：慢闪=BLE扫描待机，常亮=已连灯，快闪=发包 */
#define LED_MODE_GPIO         GPIO_NUM_13   /* 板载 D5：灭=PC USB模式，常亮=Type-C X3模式，爆闪=闪光脉冲 */
#define LED_ACTIVE_LEVEL      1             /* 合宙 CORE-ESP32-C3 D4/D5 高电平点亮 */

#define BTN_BOOT_GPIO         GPIO_NUM_9    /* 板载 BOOT 键：低有效上拉，短按=闪光测试，长按1.5s=切换模式 */
#define EXT_SYNC_GPIO         GPIO_NUM_4    /* 外部热靴/PC同步/光敏下降沿触发，内部上拉 + 20ms消抖 */

#define ALT_UART_TX_GPIO      GPIO_NUM_6    /* 备用排针 UART1 TX -> X3 Pro PA3 */
#define ALT_UART_RX_GPIO      GPIO_NUM_7    /* 备用排针 UART1 RX <- X3 Pro PA2 */

#define TYPEC_UART_RX_GPIO    GPIO_NUM_18   /* Type-C D- -> UART1_RX (X3 USART6 TX) */
#define TYPEC_UART_TX_GPIO    GPIO_NUM_19   /* Type-C D+ -> UART1_TX (X3 USART6 RX) */

#define X3_UART_PORT          UART_NUM_1

/* 设备与无线热点标识 */
#define DONGLE_BLE_NAME       "GDBH-C301"          /* 严格 9 字节，匹配 0xF0 0xC1 握手名 */
#define DONGLE_WIFI_SSID      "OpenFlash-BLE-Bridge"
#define DONGLE_WIFI_PASS      "12345678"
#define DONGLE_FW_VERSION     "2.0.0-aurora"

/* 容量上限 */
#define MAX_SCAN_RESULTS      32
#define MAX_LIGHT_PEERS       4
#define MAX_TIMELINE_STEPS    16
#define NUM_TIMELINE_PRESETS  4
#define NUM_MAIN_GROUPS       6             /* 主展示组 A..F (0x0A..0x0F) */
#define NUM_LIGHT_GROUPS      16            /* 完整影子表 A..F + 0..9 */
#define MAX_GROUP_BINDINGS    8             /* NVS 持久化固定绑定表容量 */
#define DEFAULT_BRAND_MASK    (X3P_BRAND_MASK_GODOX_MESH | X3P_BRAND_MASK_ZHIYUN_ZYBL | \
                               X3P_BRAND_MASK_SIDANDE_SIS | X3P_BRAND_MASK_SIDANDE_NOR)

/* ========================================================================= */
/* 枚举与状态结构体                                                           */
/* ========================================================================= */

typedef enum {
    DONGLE_MODE_USB_CLI  = 0,  /* PC 原生 USB-Serial/JTAG 控制台模式（UART1 跑备用 GPIO6/7） */
    DONGLE_MODE_X3_TYPEC = 1   /* Type-C GPIO18/19 硬件 UART1 对接神牛 X3 模式 */
} dongle_mode_t;

typedef enum {
    BRAND_UNKNOWN      = 0,
    BRAND_GODOX_MESH   = 1,
    BRAND_ZHIYUN_ZYBL  = 2,
    BRAND_SIDANDE_SIS  = 3,
    BRAND_SIDANDE_NOR  = 4
} light_brand_t;

/* 灯具与引闪器组别协同策略 */
typedef enum {
    SYNC_POLICY_FOLLOW_CONTINUOUS = 0, /* 常亮跟随：实时跟调亮度/色温/开关，不响应快门爆闪 */
    SYNC_POLICY_FLASH_SYNC        = 1, /* 仅快门闪光：平时压暗 0%，快门按组功率色温爆闪后回 0% */
    SYNC_POLICY_HYBRID_BOTH       = 2  /* 常亮+闪光协同：平时常亮底亮，快门爆闪后自动回到常亮底亮 */
} group_sync_policy_t;

/* 引闪器单组影子状态（共 16 组：idx 0..5 = A..F, idx 6..15 = 0..9） */
typedef struct {
    uint8_t  gid;             /* 0x0A..0x0F (A..F), 0x00..0x09 (0..9) */
    bool     enabled;         /* 组开关/使能状态 */
    uint8_t  x3_mode;         /* 引闪器组模式 (0=OFF, 1=M, 2=TTL, 3=MULTI) */
    uint8_t  light_mode;      /* X3P_MODE_OFF/CCT/HSI/FX */
    uint8_t  power_raw;       /* 神牛 0xBC 功率码 (0x00=1/1..0x82=1/8192, 0xFE=1.1/1, 0xFF=OFF) */
    char     power_label[12]; /* 人类可读功率档位如 "1/4", "1/2+0.3", "1/1", "OFF" */
    uint8_t  dim;             /* 组亮度 0..100 */
    uint8_t  model_dim;       /* 造型灯/常亮底亮 0..100 (0xFF=按 dim*25% 自动推导) */
    bool     model_on;        /* 造型灯/常亮开关 */
    uint16_t kelvin;          /* 色温 1800..10000K */
    uint16_t hue;             /* HSI 色相 0..360 */
    uint8_t  sat;             /* HSI 饱和度 0..100 */
    uint8_t  fx_grp;          /* FX 组 1..9 */
    uint8_t  fx_sub;          /* FX 子项 1..10 */
    int64_t  last_sync_ms;    /* 最近同步时间戳 (ms) */
} light_group_state_t;

/* NVS 持久化：灯具 ↔ 引闪器组别固定绑定项（最多 8 条） */
typedef struct {
    bool          valid;
    uint8_t       mac[6];        /* 真实 BLE MAC 或神牛 Mesh 虚拟节点哨兵 MAC */
    uint8_t       addr_type;
    light_brand_t brand;
    bool          is_lcp;
    char          name[24];
    uint8_t       gid;           /* 0xFF=未绑定, 0x0A..0x0F=A..F, 0x00..0x09=0..9 */
    uint8_t       sync_policy;   /* group_sync_policy_t (0/1/2) */
    uint16_t      mesh_dst;      /* 神牛 Mesh 专属组/单播地址 (0=采用全局默认 dst_addr) */
    bool          auto_reconnect;
} light_group_binding_t;

/* BLE 扫描结果项（最多 32 台，已绑定与三品牌灯置顶） */
typedef struct {
    bool          valid;
    ble_addr_t    addr;
    int8_t        rssi;
    light_brand_t brand;
    bool          is_lcp;
    char          name[24];
    int64_t       last_seen_ms;
} ble_scan_item_t;

/* 已连接常亮灯槽位（最多 4 台） */
typedef struct {
    bool          in_use;
    bool          connected;
    light_brand_t brand;
    bool          is_lcp;
    ble_addr_t    addr;
    uint16_t      conn_handle;
    uint16_t      svc_start_handle;
    uint16_t      svc_end_handle;
    uint16_t      write_val_handle;
    bool          discovering_all;
    char          name[24];
} ble_light_peer_t;

/* 神牛 BLE Mesh 密钥与防回放状态（NVS 持久化） */
typedef struct {
    uint8_t  net_key[16];
    uint8_t  app_key[16];
    uint16_t src_addr;
    uint16_t dst_addr;   /* Unicast 或 Group 地址（默认 0xC001 / 0x0002 等） */
    uint32_t iv_index;
    uint32_t seq;
    uint8_t  ttl;
} godox_mesh_cfg_t;

/* 常亮灯闪光同步配置（NVS 持久化） */
typedef struct {
    uint16_t pulse_ms;        /* 闪光脉冲持续时间 ms (10..5000) */
    uint8_t  peak_dim;        /* 全局回退峰值亮度 0..100 */
    uint16_t peak_cct;        /* 全局回退峰值色温 1800..10000K */
    uint8_t  base_dim;        /* HYBRID 默认回暗底亮比例/值 0..100 */
    uint16_t base_cct;        /* 回暗底色温 1800..10000K */
    uint8_t  brand_mask;      /* 目标品牌掩码 */
    bool     godox_v3_flash;  /* 神牛是否启用 0xF7 硬件单次闪光 */
} flash_sync_cfg_t;

/* 当前实时灯光状态 */
typedef struct {
    uint8_t  mode;        /* X3P_MODE_OFF/CCT/HSI/FX */
    uint8_t  brand_mask;
    uint8_t  dim;         /* 0..100 */
    uint16_t kelvin;      /* 1800..10000 */
    uint16_t hue;         /* 0..360 */
    uint8_t  sat;         /* 0..100 */
    uint8_t  fx_grp;      /* 1..9 */
    uint8_t  fx_sub;      /* 1..10 */
} light_live_state_t;

/* 16 步时间轴步骤项 */
typedef struct {
    uint8_t  brand_mask;
    uint8_t  gid;
    uint8_t  mode;
    uint8_t  dim;
    uint16_t kelvin;
    uint16_t hue;
    uint8_t  sat;
    uint16_t dur_ticks;   /* 单位 5ms */
    uint8_t  flags;
    uint8_t  fx_grp;
    uint8_t  fx_sub;
} timeline_step_t;

/* 时间轴编程运行状态 */
typedef struct {
    bool     running;
    uint8_t  preset_id;
    uint8_t  cur_step;
    uint8_t  total_steps;
    uint8_t  loop_cnt;    /* 0 = 无限循环 */
    uint32_t step_elapsed_ticks;
} timeline_status_t;

/* X3 UART1 统计信息 */
typedef struct {
    uint32_t rx_bytes;
    uint32_t tx_bytes;
    uint32_t rx_frames;
    uint32_t tx_frames;
    uint32_t crc_errors;
    uint32_t flash_triggers;
    bool     x3_online;
    int64_t  last_rx_ms;
    x3p_telemetry_status_t last_b9;
    bool     has_b9;
} x3_uart_stats_t;

/* ========================================================================= */
/* 跨模块公共 API                                                             */
/* ========================================================================= */

/* 模式切换与串口管理 (app_main.c) */
dongle_mode_t dongle_get_mode(void);
bool          dongle_is_usb_host_connected(void);
esp_err_t     dongle_set_mode(dongle_mode_t new_mode);
void          dongle_request_mode_switch_async(dongle_mode_t new_mode, uint32_t delay_ms);
void          dongle_uart_send_raw(const uint8_t *buf, size_t len);
void          dongle_get_uart_stats(x3_uart_stats_t *out);
void          dongle_notify_ble_tx_activity(void);
void          dongle_notify_flash_activity(void);
void          dongle_cli_print(const char *fmt, ...);

/* 通用辅助 */
const char   *dongle_brand_name(light_brand_t brand);
const char   *dongle_policy_name(uint8_t policy);
uint8_t       dongle_parse_gid_str(const char *str);
void          dongle_format_mac(const uint8_t val[6], char out[18]);
bool          dongle_parse_mac(const char *str, uint8_t out[6]);
bool          dongle_parse_hex(const char *hex, uint8_t *out, size_t out_len);
void          dongle_format_hex(const uint8_t *in, size_t len, char *out, size_t out_cap);

/* BLE 双角色引擎 & 灯光/分组/时间轴/闪光/NVS 控制 (ble_engine.c) */
esp_err_t     ble_engine_init(void);
esp_err_t     ble_engine_start_scan(uint32_t duration_ms, bool auto_connect_known);
bool          ble_engine_is_scanning(void);
size_t        ble_engine_get_scan_list(ble_scan_item_t *out, size_t max_items);
size_t        ble_engine_get_peers(ble_light_peer_t *out, size_t max_items);
int           ble_engine_connected_light_count(void);
bool          ble_engine_is_app_connected(void);

esp_err_t     ble_engine_connect_by_index(int scan_idx, light_brand_t override_brand);
esp_err_t     ble_engine_connect_by_mac(const uint8_t mac[6], uint8_t addr_type, light_brand_t override_brand);
esp_err_t     ble_engine_disconnect_peer(int peer_idx);
esp_err_t     ble_engine_disconnect_by_mac(const uint8_t mac[6]);

/* 分组影子状态 & 灯具固定绑定表（NVS 持久化） */
size_t        ble_engine_get_groups(light_group_state_t *out, size_t max_items);
bool          ble_engine_get_group(uint8_t gid, light_group_state_t *out);
esp_err_t     ble_engine_set_group_state(uint8_t gid, const light_group_state_t *st, bool sync_to_x3);
esp_err_t     ble_engine_set_group_policy_batch(uint8_t gid, uint8_t sync_policy);
void          ble_engine_trigger_group_flash(uint8_t gid, uint16_t override_ms);

size_t        ble_engine_get_bindings(light_group_binding_t *out, size_t max_items);
esp_err_t     ble_engine_upsert_binding(const light_group_binding_t *item, int *out_slot);
esp_err_t     ble_engine_unbind_mac(const uint8_t mac[6], bool remove_entry);
esp_err_t     ble_engine_unbind_slot(int slot_idx, bool remove_entry);
bool          ble_engine_find_binding_by_mac(const uint8_t mac[6], light_group_binding_t *out, int *out_slot);
void          ble_engine_make_virtual_mesh_mac(uint16_t mesh_dst, uint8_t out_mac[6]);
bool          ble_engine_is_virtual_mesh_mac(const uint8_t mac[6]);

/* 灯光与闪光控制（支持同时回传 X3 0xF0 0xB1/0xB2） */
void          ble_engine_apply_light(const light_live_state_t *st, bool sync_to_x3);
void          ble_engine_get_live_state(light_live_state_t *out);

void          ble_engine_get_flash_cfg(flash_sync_cfg_t *out);
esp_err_t     ble_engine_set_flash_cfg(const flash_sync_cfg_t *cfg, bool save_nvs);
void          ble_engine_trigger_flash_pulse(uint16_t override_ms);
bool          ble_engine_is_flashing(void);

/* 16 步时间轴编程引擎 */
void          ble_engine_prog_load_preset(uint8_t preset_id, bool auto_play);
void          ble_engine_prog_set_running(bool play);
void          ble_engine_prog_write_step(uint8_t step_idx, const timeline_step_t *step);
void          ble_engine_get_prog_status(timeline_status_t *out);
size_t        ble_engine_get_prog_steps(timeline_step_t *out, size_t max_items);

/* 神牛 Mesh 密钥配置（NVS 持久化） */
void          ble_engine_get_mesh_cfg(godox_mesh_cfg_t *out);
esp_err_t     ble_engine_set_mesh_cfg(const godox_mesh_cfg_t *cfg, bool save_nvs);

/* 协议帧统一入口 */
void          ble_engine_handle_x3_frame(const x3p_frame_t *frame);
bool          ble_engine_handle_host_cmd_frame(const x3p_frame_t *frame, bool from_ble, bool forward_to_x3);
void          ble_engine_notify_app_fec8(const uint8_t *data, size_t len);

/* Wi-Fi SoftAP + Web 控制台 (web_server.c) */
esp_err_t     web_server_init(void);
int           web_server_get_sta_count(void);

#ifdef __cplusplus
}
#endif

#endif /* DONGLE_CORE_H */
