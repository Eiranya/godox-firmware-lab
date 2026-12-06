/**
 * @file x3pro_bridge_proto.c
 * @brief 神牛 X3 Pro USART2 (0xF0) 权威扩展协议与全品牌校验算法实现 (纯 C99)
 */

#include "x3pro_bridge_proto.h"

#include <stdio.h>
#include <string.h>

/* 与 X3 Pro STM32U5 Flash 0x080B2074 (C_v1.22) 及 Godox Light APK 100% 一致的 CRC-8/MAXIM-DOW 表 */
static const uint8_t k_crc8_maxim_table[256] = {
    0x00, 0x5E, 0xBC, 0xE2, 0x61, 0x3F, 0xDD, 0x83, 0xC2, 0x9C, 0x7E, 0x20, 0xA3, 0xFD, 0x1F, 0x41,
    0x9D, 0xC3, 0x21, 0x7F, 0xFC, 0xA2, 0x40, 0x1E, 0x5F, 0x01, 0xE3, 0xBD, 0x3E, 0x60, 0x82, 0xDC,
    0x23, 0x7D, 0x9F, 0xC1, 0x42, 0x1C, 0xFE, 0xA0, 0xE1, 0xBF, 0x5D, 0x03, 0x80, 0xDE, 0x3C, 0x62,
    0xBE, 0xE0, 0x02, 0x5C, 0xDF, 0x81, 0x63, 0x3D, 0x7C, 0x22, 0xC0, 0x9E, 0x1D, 0x43, 0xA1, 0xFF,
    0x46, 0x18, 0xFA, 0xA4, 0x27, 0x79, 0x9B, 0xC5, 0x84, 0xDA, 0x38, 0x66, 0xE5, 0xBB, 0x59, 0x07,
    0xDB, 0x85, 0x67, 0x39, 0xBA, 0xE4, 0x06, 0x58, 0x19, 0x47, 0xA5, 0xFB, 0x78, 0x26, 0xC4, 0x9A,
    0x65, 0x3B, 0xD9, 0x87, 0x04, 0x5A, 0xB8, 0xE6, 0xA7, 0xF9, 0x1B, 0x45, 0xC6, 0x98, 0x7A, 0x24,
    0xF8, 0xA6, 0x44, 0x1A, 0x99, 0xC7, 0x25, 0x7B, 0x3A, 0x64, 0x86, 0xD8, 0x5B, 0x05, 0xE7, 0xB9,
    0x8C, 0xD2, 0x30, 0x6E, 0xED, 0xB3, 0x51, 0x0F, 0x4E, 0x10, 0xF2, 0xAC, 0x2F, 0x71, 0x93, 0xCD,
    0x11, 0x4F, 0xAD, 0xF3, 0x70, 0x2E, 0xCC, 0x92, 0xD3, 0x8D, 0x6F, 0x31, 0xB2, 0xEC, 0x0E, 0x50,
    0xAF, 0xF1, 0x13, 0x4D, 0xCE, 0x90, 0x72, 0x2C, 0x6D, 0x33, 0xD1, 0x8F, 0x0C, 0x52, 0xB0, 0xEE,
    0x32, 0x6C, 0x8E, 0xD0, 0x53, 0x0D, 0xEF, 0xB1, 0xF0, 0xAE, 0x4C, 0x12, 0x91, 0xCF, 0x2D, 0x73,
    0xCA, 0x94, 0x76, 0x28, 0xAB, 0xF5, 0x17, 0x49, 0x08, 0x56, 0xB4, 0xEA, 0x69, 0x37, 0xD5, 0x8B,
    0x57, 0x09, 0xEB, 0xB5, 0x36, 0x68, 0x8A, 0xD4, 0x95, 0xCB, 0x29, 0x77, 0xF4, 0xAA, 0x48, 0x16,
    0xE9, 0xB7, 0x55, 0x0B, 0x88, 0xD6, 0x34, 0x6A, 0x2B, 0x75, 0x97, 0xC9, 0x4A, 0x14, 0xF6, 0xA8,
    0x74, 0x2A, 0xC8, 0x96, 0x15, 0x4B, 0xA9, 0xF7, 0xB6, 0xE8, 0x0A, 0x54, 0xD7, 0x89, 0x6B, 0x35
};

/*
 * 神牛 2.4G 0xBC 手动功率码 (0x00..0x82, 0.1 EV 步进) -> 常亮灯视觉感知亮度 (1..100%)
 * 公式: clamp(1, 100, round(100 * 2^(-raw / 20)))
 * 典型档位: 0x00(1/1)=100%, 0x0A(1/2)=71%, 0x14(1/4)=50%, 0x1E(1/8)=35%,
 *          0x28(1/16)=25%, 0x32(1/32)=18%, 0x3C(1/64)=12%, 0x46(1/128)=9%,
 *          0x50(1/256)=6%, 0x5A(1/512)=4%, 0x64(1/1024)=3%, 0x82(1/8192)=1%
 */
static const uint8_t k_godox_pwr_to_dim[131] = {
    100,  97,  93,  90,  87,  84,  81,  78,  76,  73,  71,  68,  66,  64,  62,  59,
     57,  55,  54,  52,  50,  48,  47,  45,  44,  42,  41,  39,  38,  37,  35,  34,
     33,  32,  31,  30,  29,  28,  27,  26,  25,  24,  23,  23,  22,  21,  20,  20,
     19,  18,  18,  17,  16,  16,  15,  15,  14,  14,  13,  13,  12,  12,  12,  11,
     11,  11,  10,  10,   9,   9,   9,   9,   8,   8,   8,   7,   7,   7,   7,   6,
      6,   6,   6,   6,   5,   5,   5,   5,   5,   5,   4,   4,   4,   4,   4,   4,
      4,   3,   3,   3,   3,   3,   3,   3,   3,   3,   3,   2,   2,   2,   2,   2,
      2,   2,   2,   2,   2,   2,   2,   2,   2,   2,   1,   1,   1,   1,   1,   1,
      1,   1,   1
};

static bool is_ext_cmd(uint8_t cmd) {
    return (cmd >= 0xB0U && cmd <= 0xBFU);
}

static bool is_u5_ack_cmd(uint8_t cmd) {
    return (cmd == X3P_CMD_GLOBAL_CTRL) ||
           (cmd == X3P_CMD_GROUP_CTRL) ||
           (cmd == X3P_CMD_DEVICE_NAME) ||
           (cmd >= X3P_CMD_GLOBAL_ENABLE_MODE && cmd <= X3P_CMD_QUERY_STATUS);
}

X3P_API uint8_t x3p_crc8_maxim(const uint8_t *data, size_t len) {
    uint8_t crc = 0x00U;
    if (!data) {
        return 0U;
    }
    for (size_t i = 0; i < len; ++i) {
        crc = k_crc8_maxim_table[crc ^ data[i]];
    }
    return crc;
}

X3P_API uint16_t x3p_crc16_xmodem(const uint8_t *data, size_t len) {
    uint16_t crc = 0x0000U;
    if (!data) {
        return 0U;
    }
    for (size_t i = 0; i < len; ++i) {
        crc ^= (uint16_t)((uint16_t)data[i] << 8);
        for (int b = 0; b < 8; ++b) {
            if (crc & 0x8000U) {
                crc = (uint16_t)((crc << 1) ^ 0x1021U);
            } else {
                crc = (uint16_t)(crc << 1);
            }
        }
    }
    return crc;
}

X3P_API uint16_t x3p_crc16_modbus(const uint8_t *data, size_t len) {
    uint16_t crc = 0xFFFFU;
    if (!data) {
        return 0xFFFFU;
    }
    for (size_t i = 0; i < len; ++i) {
        crc ^= (uint16_t)data[i];
        for (int b = 0; b < 8; ++b) {
            if (crc & 0x0001U) {
                crc = (uint16_t)((crc >> 1) ^ 0xA001U);
            } else {
                crc = (uint16_t)(crc >> 1);
            }
        }
    }
    return crc;
}

X3P_API uint8_t x3p_xor8(const uint8_t *data, size_t len) {
    uint8_t acc = 0x00U;
    if (!data) {
        return 0U;
    }
    for (size_t i = 0; i < len; ++i) {
        acc ^= data[i];
    }
    return acc;
}

X3P_API size_t x3p_uart_encode_frame(
    uint8_t cmd,
    const uint8_t *payload,
    uint8_t payload_len,
    uint8_t *out_buf,
    size_t out_cap
) {
    if (!out_buf) {
        return 0;
    }
    if (is_ext_cmd(cmd) && payload_len > X3P_EXT_MAX_PAYLOAD_LEN) {
        return 0; /* 红雷 #4 硬限：扩展帧严禁超 LEN=16 */
    }
    if (payload_len > 0 && !payload) {
        return 0;
    }
    size_t total = (size_t)payload_len + 4U;
    if (out_cap < total) {
        return 0;
    }
    out_buf[0] = X3P_FRAME_HEADER;
    out_buf[1] = cmd;
    out_buf[2] = payload_len;
    if (payload_len > 0) {
        memcpy(&out_buf[3], payload, payload_len);
    }
    out_buf[3U + payload_len] = x3p_crc8_maxim(out_buf, 3U + payload_len);
    return total;
}

X3P_API size_t x3p_uart_encode_ack(uint8_t cmd, uint8_t *out_buf, size_t out_cap) {
    if (!out_buf || out_cap < 2U) {
        return 0;
    }
    out_buf[0] = X3P_FRAME_HEADER;
    out_buf[1] = cmd;
    return 2U;
}

X3P_API size_t x3p_uart_encode_c1_name(const char *name9, uint8_t *out_buf, size_t out_cap) {
    if (!name9 || strlen(name9) != 9U) {
        return 0;
    }
    return x3p_uart_encode_frame(X3P_CMD_DEVICE_NAME, (const uint8_t *)name9, 9U, out_buf, out_cap);
}

X3P_API void x3p_uart_parser_init(x3p_uart_parser_t *parser, x3p_parser_role_t role) {
    if (!parser) {
        return;
    }
    memset(parser, 0, sizeof(*parser));
    parser->role = (uint8_t)role;
}

X3P_API bool x3p_uart_parser_feed_byte(x3p_uart_parser_t *parser, uint8_t byte, x3p_frame_t *out_frame) {
    if (!parser || !out_frame) {
        return false;
    }

    switch (parser->state) {
        case 0: /* WAIT_HDR */
            if (byte == X3P_FRAME_HEADER) {
                parser->raw_buf[0] = byte;
                parser->pos = 1U;
                parser->state = 1U;
            } else {
                parser->invalid_bytes++;
            }
            return false;

        case 1: /* WAIT_CMD */
            parser->cmd = byte;
            parser->raw_buf[1] = byte;
            parser->pos = 2U;
            if ((parser->role == (uint8_t)X3P_ROLE_MCU && byte == X3P_CMD_MODULE_CTRL) ||
                (parser->role == (uint8_t)X3P_ROLE_COPROCESSOR && is_u5_ack_cmd(byte))) {
                memset(out_frame, 0, sizeof(*out_frame));
                out_frame->cmd = byte;
                out_frame->is_ack = 1U;
                parser->state = 0U;
                return true;
            }
            parser->state = 2U;
            return false;

        case 2: /* WAIT_LEN */ {
            uint8_t max_len = is_ext_cmd(parser->cmd) ? X3P_EXT_MAX_PAYLOAD_LEN : X3P_PARSER_MAX_PAYLOAD;
            if (byte > max_len) {
                parser->invalid_bytes++;
                parser->state = (byte == X3P_FRAME_HEADER) ? 1U : 0U;
                if (parser->state == 1U) {
                    parser->raw_buf[0] = X3P_FRAME_HEADER;
                    parser->pos = 1U;
                }
                return false;
            }
            parser->expected_len = byte;
            parser->raw_buf[2] = byte;
            parser->pos = 3U;
            parser->state = 3U;
            return false;
        }

        case 3: /* WAIT_PAYLOAD_AND_CRC */ {
            size_t total = (size_t)parser->expected_len + 4U;
            parser->raw_buf[parser->pos++] = byte;
            if (parser->pos < total) {
                return false;
            }
            uint8_t calc = x3p_crc8_maxim(parser->raw_buf, total - 1U);
            uint8_t rx_crc = parser->raw_buf[total - 1U];
            parser->state = 0U;
            if (calc == rx_crc) {
                memset(out_frame, 0, sizeof(*out_frame));
                out_frame->cmd = parser->cmd;
                out_frame->len = parser->expected_len;
                out_frame->is_ack = 0U;
                out_frame->crc = rx_crc;
                if (parser->expected_len > 0U) {
                    memcpy(out_frame->payload, &parser->raw_buf[3], parser->expected_len);
                }
                return true;
            }
            parser->crc_errors++;
            parser->invalid_bytes++;
            return false;
        }

        default:
            parser->state = 0U;
            return false;
    }
}

/* ========================================================================= */
/* 上行事件解码 (0xB8 / 0xB9 / 0xBA / 0xBB / 0xBC)                           */
/* ========================================================================= */

X3P_API bool x3p_decode_b8_flash_pulse(const uint8_t *payload, uint8_t len, x3p_evt_flash_pulse_t *out_evt) {
    if (!payload || !out_evt || len != 9U) {
        return false;
    }
    if (payload[1] > 1U || payload[4] > 100U) {
        return false;
    }
    out_evt->fire_cmd = payload[0];
    out_evt->phase = payload[1];
    out_evt->brand_mask = payload[2];
    out_evt->gid = payload[3];
    out_evt->dim = payload[4];
    out_evt->cct_100k = payload[5];
    out_evt->pulse_ticks = (uint16_t)payload[6] | ((uint16_t)payload[7] << 8);
    out_evt->mode = payload[8];
    return true;
}

X3P_API bool x3p_decode_b9_telemetry(const uint8_t *payload, uint8_t len, x3p_telemetry_status_t *out_st) {
    if (!payload || !out_st || len != 12U) {
        return false;
    }
    out_st->ver_code = payload[0];
    out_st->enable = payload[1];
    out_st->brand_mask = payload[2];
    out_st->sync_mode = payload[3];
    out_st->tl_state = payload[4];
    out_st->preset_id = payload[5];
    out_st->cur_step = payload[6];
    out_st->total_steps = payload[7];
    out_st->fl_mode = payload[8];
    out_st->focus_grp = payload[9];
    out_st->fire_count = payload[10];
    out_st->tx_seq = payload[11];
    return true;
}

X3P_API bool x3p_decode_ba_timeline_drive(const uint8_t *payload, uint8_t len, x3p_evt_timeline_drive_t *out_evt) {
    if (!payload || !out_evt || len != 12U) {
        return false;
    }
    if (payload[4] > 100U || payload[8] > 100U) {
        return false;
    }
    out_evt->step_idx = payload[0];
    out_evt->brand_mask = payload[1];
    out_evt->gid = payload[2];
    out_evt->mode = payload[3];
    out_evt->dim = payload[4];
    out_evt->cct_100k = payload[5];
    out_evt->hue = (uint16_t)payload[6] | ((uint16_t)payload[7] << 8);
    out_evt->sat = payload[8];
    out_evt->fx_grp = payload[9];
    out_evt->fx_sub = payload[10];
    out_evt->flags = payload[11];
    return (out_evt->hue <= 360U);
}

X3P_API bool x3p_decode_bb_group_prop(const uint8_t *payload, uint8_t len, x3p_evt_group_prop_mirror_t *out_evt) {
    if (!payload || !out_evt || len != 4U) {
        return false;
    }
    out_evt->gid      = payload[0];
    out_evt->prop_key = payload[1];
    out_evt->prop_val = payload[2];
    out_evt->flags    = payload[3];
    return true;
}

X3P_API bool x3p_decode_bc_group_bind(const uint8_t *payload, uint8_t len, x3p_cmd_group_bind_sync_t *out_cmd) {
    if (!payload || !out_cmd || len < 4U || len > 8U) {
        return false;
    }
    if (payload[0] > X3P_BIND_OP_UNBIND || payload[3] > X3P_BIND_POLICY_HYBRID) {
        return false;
    }
    memset(out_cmd, 0, sizeof(*out_cmd));
    out_cmd->op          = payload[0];
    out_cmd->gid         = payload[1];
    out_cmd->slot_idx    = payload[2];
    out_cmd->sync_policy = payload[3];
    if (len >= 5U) {
        out_cmd->brand_mask = payload[4];
        out_cmd->has_ext = 1U;
    }
    if (len >= 7U) {
        out_cmd->mesh_dst = (uint16_t)payload[5] | ((uint16_t)payload[6] << 8);
    }
    if (len >= 8U) {
        out_cmd->flags = payload[7];
    }
    return true;
}

/* ========================================================================= */
/* 下行/双向命令编码 (0xB0 .. 0xB6, 0xBB, 0xBC)                               */
/* ========================================================================= */

X3P_API size_t x3p_encode_b0_global(const x3p_cmd_b0_global_t *cmd, uint8_t *out_buf, size_t out_cap) {
    if (!cmd || cmd->sync_mode > 2U) {
        return 0;
    }
    uint8_t p[4] = {cmd->enable, cmd->brand_mask, cmd->sync_mode, cmd->fl_mode};
    return x3p_uart_encode_frame(X3P_CMD_GLOBAL_ENABLE_MODE, p, 4U, out_buf, out_cap);
}

X3P_API size_t x3p_encode_b1_realtime(const x3p_cmd_b1_realtime_t *cmd, uint8_t *out_buf, size_t out_cap) {
    if (!cmd || cmd->dim > 100U || cmd->cct_100k < 0x12U || cmd->cct_100k > 0x64U || cmd->mode > 3U) {
        return 0;
    }
    uint8_t p[6] = {cmd->brand_mask, cmd->ch_grp, cmd->power_on ? 1U : 0U, cmd->dim, cmd->cct_100k, cmd->mode};
    return x3p_uart_encode_frame(X3P_CMD_REALTIME_LIGHT_CTRL, p, 6U, out_buf, out_cap);
}

X3P_API size_t x3p_encode_b2_hsi_fx(const x3p_cmd_b2_hsi_fx_t *cmd, uint8_t *out_buf, size_t out_cap) {
    if (!cmd || cmd->hue > 360U || cmd->sat > 100U) {
        return 0;
    }
    uint8_t p[6];
    p[0] = (uint8_t)(cmd->hue & 0xFFU);
    p[1] = (uint8_t)((cmd->hue >> 8) & 0xFFU);
    p[2] = cmd->sat;
    p[3] = cmd->fx_grp;
    p[4] = cmd->fx_sub;
    p[5] = cmd->single_flash_trig;
    return x3p_uart_encode_frame(X3P_CMD_REALTIME_HSI_FX_FLASH, p, 6U, out_buf, out_cap);
}

X3P_API size_t x3p_encode_b3_step(const x3p_cmd_b3_step_t *cmd, uint8_t *out_buf, size_t out_cap) {
    if (!cmd || cmd->step_idx > 15U || cmd->mode > 3U || cmd->dim > 100U ||
        cmd->hue > 360U || cmd->sat > 100U || cmd->dur_ticks == 0U) {
        return 0;
    }
    uint8_t p[14];
    p[0] = cmd->step_idx;
    p[1] = cmd->brand_mask;
    p[2] = cmd->gid;
    p[3] = cmd->mode;
    p[4] = cmd->dim;
    p[5] = cmd->cct_100k;
    p[6] = (uint8_t)(cmd->hue & 0xFFU);
    p[7] = (uint8_t)((cmd->hue >> 8) & 0xFFU);
    p[8] = cmd->sat;
    p[9] = (uint8_t)(cmd->dur_ticks & 0xFFU);
    p[10] = (uint8_t)((cmd->dur_ticks >> 8) & 0xFFU);
    p[11] = cmd->flags;
    p[12] = cmd->fx_grp;
    p[13] = cmd->fx_sub;
    return x3p_uart_encode_frame(X3P_CMD_TIMELINE_WRITE_STEP, p, 14U, out_buf, out_cap);
}

X3P_API size_t x3p_encode_b4_ctrl(
    uint8_t op,
    uint8_t preset_id,
    uint8_t loop_cnt,
    uint8_t total_steps,
    uint8_t *out_buf,
    size_t out_cap
) {
    if (op > X3P_TL_OP_LOAD_PRESET_PLAY || total_steps > 16U) {
        return 0;
    }
    uint8_t p[4] = {op, preset_id, loop_cnt, total_steps};
    return x3p_uart_encode_frame(X3P_CMD_TIMELINE_CTRL, p, 4U, out_buf, out_cap);
}

X3P_API size_t x3p_encode_b5_sync_cfg(const x3p_cmd_b5_sync_cfg_t *cmd, uint8_t *out_buf, size_t out_cap) {
    if (!cmd || cmd->pulse_ticks == 0U || cmd->peak_dim > 100U || cmd->base_dim > 100U ||
        cmd->peak_cct_100k < 0x12U || cmd->peak_cct_100k > 0x64U ||
        cmd->base_cct_100k < 0x12U || cmd->base_cct_100k > 0x64U) {
        return 0;
    }
    uint8_t p[8];
    p[0] = (uint8_t)(cmd->pulse_ticks & 0xFFU);
    p[1] = (uint8_t)((cmd->pulse_ticks >> 8) & 0xFFU);
    p[2] = cmd->peak_dim;
    p[3] = cmd->peak_cct_100k;
    p[4] = cmd->base_dim;
    p[5] = cmd->base_cct_100k;
    p[6] = cmd->flags;
    p[7] = cmd->sync_gid;
    return x3p_uart_encode_frame(X3P_CMD_FLASH_SYNC_CFG, p, 8U, out_buf, out_cap);
}

X3P_API size_t x3p_encode_b6_query(uint8_t query_type, uint8_t *out_buf, size_t out_cap) {
    return x3p_uart_encode_frame(X3P_CMD_QUERY_STATUS, &query_type, 1U, out_buf, out_cap);
}

X3P_API size_t x3p_encode_bb_group_prop(const x3p_evt_group_prop_mirror_t *evt, uint8_t *out_buf, size_t out_cap) {
    if (!evt) {
        return 0;
    }
    uint8_t p[4] = {evt->gid, evt->prop_key, evt->prop_val, evt->flags};
    return x3p_uart_encode_frame(X3P_CMD_GROUP_PROP_MIRROR, p, 4U, out_buf, out_cap);
}

X3P_API size_t x3p_encode_bc_group_bind(const x3p_cmd_group_bind_sync_t *cmd, uint8_t *out_buf, size_t out_cap) {
    if (!cmd || cmd->op > X3P_BIND_OP_UNBIND || cmd->sync_policy > X3P_BIND_POLICY_HYBRID) {
        return 0;
    }
    uint8_t p[8];
    p[0] = cmd->op;
    p[1] = cmd->gid;
    p[2] = cmd->slot_idx;
    p[3] = cmd->sync_policy;
    if (cmd->has_ext) {
        p[4] = cmd->brand_mask;
        p[5] = (uint8_t)(cmd->mesh_dst & 0xFFU);
        p[6] = (uint8_t)((cmd->mesh_dst >> 8) & 0xFFU);
        p[7] = cmd->flags;
        return x3p_uart_encode_frame(X3P_CMD_GROUP_BIND_SYNC, p, 8U, out_buf, out_cap);
    }
    return x3p_uart_encode_frame(X3P_CMD_GROUP_BIND_SYNC, p, 4U, out_buf, out_cap);
}

/* ========================================================================= */
/* 神牛 2.4G 组号 & 0xBC 功率码编解码工具                                     */
/* ========================================================================= */

X3P_API int x3p_gid_to_idx(uint8_t gid) {
    if (gid >= 0x0AU && gid <= 0x0FU) {
        return (int)(gid - 0x0AU); /* 0..5 -> A..F */
    }
    if (gid <= 0x09U) {
        return (int)(gid + 6U);    /* 6..15 -> 0..9 */
    }
    return -1;
}

X3P_API uint8_t x3p_idx_to_gid(int idx) {
    if (idx >= 0 && idx < 6) {
        return (uint8_t)(0x0AU + idx);
    }
    if (idx >= 6 && idx < 16) {
        return (uint8_t)(idx - 6);
    }
    return X3P_GID_NONE;
}

X3P_API const char *x3p_gid_label(uint8_t gid) {
    static const char *const k_af[6] = {"A", "B", "C", "D", "E", "F"};
    static const char *const k_09[10] = {"0", "1", "2", "3", "4", "5", "6", "7", "8", "9"};
    if (gid >= 0x0AU && gid <= 0x0FU) {
        return k_af[gid - 0x0AU];
    }
    if (gid <= 0x09U) {
        return k_09[gid];
    }
    if (gid == X3P_GID_ALL) {
        return "ALL";
    }
    return "-";
}

X3P_API uint8_t x3p_godox_power_to_dim(uint8_t power_raw) {
    if (power_raw == 0xFFU) {
        return 0U;
    }
    if (power_raw == 0xFEU) {
        return 100U; /* 1.1/1 超频满放 */
    }
    if (power_raw <= 0x82U) {
        return k_godox_pwr_to_dim[power_raw];
    }
    return 1U;
}

X3P_API uint8_t x3p_dim_to_godox_power(uint8_t dim) {
    if (dim == 0U) {
        return 0xFFU;
    }
    if (dim >= 100U) {
        return 0x00U;
    }
    uint8_t best_idx = 0U;
    uint8_t best_diff = 255U;
    for (uint8_t i = 0U; i <= 0x82U; ++i) {
        uint8_t v = k_godox_pwr_to_dim[i];
        uint8_t diff = (v > dim) ? (uint8_t)(v - dim) : (uint8_t)(dim - v);
        if (diff < best_diff) {
            best_diff = diff;
            best_idx = i;
            if (diff == 0U) {
                break;
            }
        }
    }
    return best_idx;
}

X3P_API size_t x3p_format_godox_power(uint8_t power_raw, char *out, size_t cap) {
    if (!out || cap == 0U) {
        return 0U;
    }
    int n = 0;
    if (power_raw == 0xFFU) {
        n = snprintf(out, cap, "OFF");
    } else if (power_raw == 0xFEU) {
        n = snprintf(out, cap, "1.1/1");
    } else if (power_raw > 0x82U) {
        n = snprintf(out, cap, "1/8192");
    } else {
        unsigned int q = (unsigned int)(power_raw / 10U);
        unsigned int rem = (unsigned int)(power_raw % 10U);
        if (rem == 0U) {
            unsigned int denom = 1U << q;
            n = snprintf(out, cap, "1/%u", denom);
        } else {
            unsigned int denom = 1U << (q + 1U);
            unsigned int plus = 10U - rem;
            n = snprintf(out, cap, "1/%u+0.%u", denom, plus);
        }
    }
    if (n < 0) {
        out[0] = '\0';
        return 0U;
    }
    return ((size_t)n < cap) ? (size_t)n : (cap - 1U);
}
