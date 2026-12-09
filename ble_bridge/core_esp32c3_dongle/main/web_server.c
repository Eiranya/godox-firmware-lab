/**
 * @file web_server.c
 * @brief Wi-Fi SoftAP (OpenFlash-BLE-Bridge / 12345678, 192.168.4.1) + Aurora Studio 中控台 REST API (2.0.0-aurora)
 */

#include "dongle_core.h"
#include "web_ui.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "cJSON.h"
#include "esp_event.h"
#include "esp_http_server.h"
#include "esp_log.h"
#include "esp_mac.h"
#include "esp_netif.h"
#include "esp_system.h"
#include "esp_wifi.h"

static const char *TAG = "WEB_SERVER";

static httpd_handle_t s_httpd = NULL;
static int s_sta_count = 0;

/* ========================================================================= */
/* HTTP JSON 辅助函数                                                         */
/* ========================================================================= */

static esp_err_t send_json_obj(httpd_req_t *req, cJSON *root) {
    char *str = cJSON_PrintUnformatted(root);
    cJSON_Delete(root);
    if (!str) {
        httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "OOM");
        return ESP_ERR_NO_MEM;
    }
    httpd_resp_set_type(req, "application/json; charset=utf-8");
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    esp_err_t ret = httpd_resp_sendstr(req, str);
    free(str);
    return ret;
}

static esp_err_t send_ok_json(httpd_req_t *req, bool ok, const char *err_msg) {
    cJSON *root = cJSON_CreateObject();
    cJSON_AddBoolToObject(root, "ok", ok);
    if (err_msg && err_msg[0]) {
        cJSON_AddStringToObject(root, "err", err_msg);
    }
    return send_json_obj(req, root);
}

static cJSON *read_json_body(httpd_req_t *req) {
    int total = req->content_len;
    if (total <= 0) {
        return cJSON_CreateObject();
    }
    if (total > 1536) {
        return NULL;
    }
    char *buf = (char *)calloc(1, (size_t)total + 1U);
    if (!buf) {
        return NULL;
    }
    int received = 0;
    while (received < total) {
        int r = httpd_req_recv(req, buf + received, total - received);
        if (r <= 0) {
            if (r == HTTPD_SOCK_ERR_TIMEOUT) {
                continue;
            }
            free(buf);
            return NULL;
        }
        received += r;
    }
    cJSON *json = cJSON_Parse(buf);
    free(buf);
    return json;
}

static light_brand_t parse_brand_str(const char *s) {
    if (!s) return BRAND_UNKNOWN;
    if (strcmp(s, "GODOX_MESH") == 0 || strcmp(s, "godox") == 0)  return BRAND_GODOX_MESH;
    if (strcmp(s, "ZHIYUN_ZYBL") == 0 || strcmp(s, "zhiyun") == 0) return BRAND_ZHIYUN_ZYBL;
    if (strcmp(s, "SIDANDE_SIS") == 0 || strcmp(s, "sis") == 0)    return BRAND_SIDANDE_SIS;
    if (strcmp(s, "SIDANDE_NOR") == 0 || strcmp(s, "nor") == 0)    return BRAND_SIDANDE_NOR;
    return BRAND_UNKNOWN;
}

static uint8_t parse_gid_json(const cJSON *v) {
    if (!v) return X3P_GID_NONE;
    if (cJSON_IsString(v) && v->valuestring) {
        return dongle_parse_gid_str(v->valuestring);
    }
    if (cJSON_IsNumber(v)) {
        int iv = v->valueint;
        if (iv >= 0 && iv <= 255) {
            return (uint8_t)iv;
        }
    }
    return X3P_GID_NONE;
}

static uint8_t parse_policy_json(const cJSON *v, uint8_t fallback) {
    if (!v) return fallback;
    if (cJSON_IsNumber(v) && v->valueint >= 0 && v->valueint <= 2) {
        return (uint8_t)v->valueint;
    }
    if (cJSON_IsString(v) && v->valuestring) {
        if (strcmp(v->valuestring, "follow") == 0) return SYNC_POLICY_FOLLOW_CONTINUOUS;
        if (strcmp(v->valuestring, "flash") == 0)  return SYNC_POLICY_FLASH_SYNC;
        if (strcmp(v->valuestring, "hybrid") == 0) return SYNC_POLICY_HYBRID_BOTH;
    }
    return fallback;
}

static const char *mode_to_str(uint8_t m) {
    switch (m) {
        case X3P_MODE_OFF: return "off";
        case X3P_MODE_HSI: return "hsi";
        case X3P_MODE_FX:  return "fx";
        default:           return "cct";
    }
}

static uint8_t parse_mode_json(const cJSON *jm, uint8_t fallback) {
    if (!jm) return fallback;
    if (cJSON_IsString(jm) && jm->valuestring) {
        if (strcmp(jm->valuestring, "off") == 0) return X3P_MODE_OFF;
        if (strcmp(jm->valuestring, "cct") == 0) return X3P_MODE_CCT;
        if (strcmp(jm->valuestring, "hsi") == 0) return X3P_MODE_HSI;
        if (strcmp(jm->valuestring, "fx") == 0)  return X3P_MODE_FX;
    } else if (cJSON_IsNumber(jm) && jm->valueint >= 0 && jm->valueint <= 3) {
        return (uint8_t)jm->valueint;
    }
    return fallback;
}

/* ========================================================================= */
/* HTTP 路由处理函数                                                          */
/* ========================================================================= */

static esp_err_t handle_get_root(httpd_req_t *req) {
    httpd_resp_set_type(req, "text/html; charset=utf-8");
    return httpd_resp_send(req, k_web_ui_html, HTTPD_RESP_USE_STRLEN);
}

static esp_err_t handle_get_status(httpd_req_t *req) {
    cJSON *root = cJSON_CreateObject();
    if (!root) {
        return httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "OOM");
    }

    dongle_mode_t mode = dongle_get_mode();
    cJSON_AddStringToObject(root, "mode", (mode == DONGLE_MODE_X3_TYPEC) ? "x3_typec" : "usb");
    cJSON_AddBoolToObject(root, "usb_connected", dongle_is_usb_host_connected());
    cJSON_AddStringToObject(root, "ble_name", DONGLE_BLE_NAME);
    cJSON_AddStringToObject(root, "fw_version", DONGLE_FW_VERSION);
    cJSON_AddBoolToObject(root, "scanning", ble_engine_is_scanning());
    cJSON_AddBoolToObject(root, "app_connected", ble_engine_is_app_connected());
    cJSON_AddBoolToObject(root, "flashing", ble_engine_is_flashing());
    cJSON_AddNumberToObject(root, "sta_count", s_sta_count);
    cJSON_AddNumberToObject(root, "free_heap", (double)esp_get_free_heap_size());

    /* X3 UART1 统计 */
    x3_uart_stats_t us;
    dongle_get_uart_stats(&us);
    cJSON *ju = cJSON_AddObjectToObject(root, "uart");
    cJSON_AddNumberToObject(ju, "rx_bytes", us.rx_bytes);
    cJSON_AddNumberToObject(ju, "tx_bytes", us.tx_bytes);
    cJSON_AddNumberToObject(ju, "rx_frames", us.rx_frames);
    cJSON_AddNumberToObject(ju, "tx_frames", us.tx_frames);
    cJSON_AddNumberToObject(ju, "crc_errors", us.crc_errors);
    cJSON_AddNumberToObject(ju, "flash_triggers", us.flash_triggers);
    cJSON_AddBoolToObject(ju, "x3_online", us.x3_online);

    /* 当前全局灯光状态（向后兼容） */
    light_live_state_t live;
    ble_engine_get_live_state(&live);
    cJSON *jl = cJSON_AddObjectToObject(root, "light");
    cJSON_AddStringToObject(jl, "mode", mode_to_str(live.mode));
    cJSON_AddNumberToObject(jl, "brand_mask", live.brand_mask);
    cJSON_AddNumberToObject(jl, "dim", live.dim);
    cJSON_AddNumberToObject(jl, "kelvin", live.kelvin);
    cJSON_AddNumberToObject(jl, "hue", live.hue);
    cJSON_AddNumberToObject(jl, "sat", live.sat);
    cJSON_AddNumberToObject(jl, "fx_grp", live.fx_grp);
    cJSON_AddNumberToObject(jl, "fx_sub", live.fx_sub);

    /* 闪光同步配置 */
    flash_sync_cfg_t fc;
    ble_engine_get_flash_cfg(&fc);
    cJSON *jf = cJSON_AddObjectToObject(root, "flash");
    cJSON_AddNumberToObject(jf, "pulse_ms", fc.pulse_ms);
    cJSON_AddNumberToObject(jf, "peak_dim", fc.peak_dim);
    cJSON_AddNumberToObject(jf, "peak_cct", fc.peak_cct);
    cJSON_AddNumberToObject(jf, "base_dim", fc.base_dim);
    cJSON_AddNumberToObject(jf, "base_cct", fc.base_cct);
    cJSON_AddNumberToObject(jf, "brand_mask", fc.brand_mask);
    cJSON_AddBoolToObject(jf, "godox_v3_flash", fc.godox_v3_flash);

    /* 时间轴状态 + 步骤列表 */
    timeline_status_t tl;
    ble_engine_get_prog_status(&tl);
    cJSON *jp = cJSON_AddObjectToObject(root, "prog");
    cJSON_AddBoolToObject(jp, "running", tl.running);
    cJSON_AddNumberToObject(jp, "preset_id", tl.preset_id);
    cJSON_AddNumberToObject(jp, "cur_step", tl.cur_step);
    cJSON_AddNumberToObject(jp, "total_steps", tl.total_steps);

    timeline_step_t *steps = (timeline_step_t *)calloc(MAX_TIMELINE_STEPS, sizeof(timeline_step_t));
    if (steps) {
        size_t sc = ble_engine_get_prog_steps(steps, MAX_TIMELINE_STEPS);
        cJSON *jsteps = cJSON_AddArrayToObject(jp, "steps");
        size_t lim = (tl.total_steps > 0U && tl.total_steps <= sc) ? tl.total_steps : sc;
        for (size_t i = 0; i < lim; ++i) {
            cJSON *so = cJSON_CreateObject();
            cJSON_AddNumberToObject(so, "idx", (int)i);
            cJSON_AddNumberToObject(so, "gid", steps[i].gid);
            cJSON_AddStringToObject(so, "group_label", x3p_gid_label(steps[i].gid));
            cJSON_AddStringToObject(so, "mode", mode_to_str(steps[i].mode));
            cJSON_AddNumberToObject(so, "dim", steps[i].dim);
            cJSON_AddNumberToObject(so, "kelvin", steps[i].kelvin);
            cJSON_AddNumberToObject(so, "hue", steps[i].hue);
            cJSON_AddNumberToObject(so, "sat", steps[i].sat);
            cJSON_AddNumberToObject(so, "dur_ms", (int)steps[i].dur_ticks * 5);
            cJSON_AddNumberToObject(so, "fx_grp", steps[i].fx_grp);
            cJSON_AddNumberToObject(so, "fx_sub", steps[i].fx_sub);
            cJSON_AddItemToArray(jsteps, so);
        }
        free(steps);
    }

    /* 神牛 Mesh 配置 */
    godox_mesh_cfg_t mc;
    ble_engine_get_mesh_cfg(&mc);
    char hex32[33];
    char hex4[8];
    cJSON *jm = cJSON_AddObjectToObject(root, "mesh");
    dongle_format_hex(mc.net_key, 16, hex32, sizeof(hex32));
    cJSON_AddStringToObject(jm, "net_key", hex32);
    dongle_format_hex(mc.app_key, 16, hex32, sizeof(hex32));
    cJSON_AddStringToObject(jm, "app_key", hex32);
    snprintf(hex4, sizeof(hex4), "%04X", mc.dst_addr);
    cJSON_AddStringToObject(jm, "dst_addr", hex4);
    snprintf(hex4, sizeof(hex4), "%04X", mc.src_addr);
    cJSON_AddStringToObject(jm, "src_addr", hex4);
    cJSON_AddNumberToObject(jm, "iv_index", mc.iv_index);
    cJSON_AddNumberToObject(jm, "seq", mc.seq);

    /* 抓取 peers、groups(A..F)、bindings 快照 */
    ble_light_peer_t peers[MAX_LIGHT_PEERS];
    size_t pcnt = ble_engine_get_peers(peers, MAX_LIGHT_PEERS);

    light_group_binding_t *binds = (light_group_binding_t *)calloc(MAX_GROUP_BINDINGS, sizeof(light_group_binding_t));
    if (binds) {
        ble_engine_get_bindings(binds, MAX_GROUP_BINDINGS);
    }

    light_group_state_t *grps = (light_group_state_t *)calloc(NUM_MAIN_GROUPS, sizeof(light_group_state_t));
    cJSON *jgroups = cJSON_AddArrayToObject(root, "groups");
    if (grps) {
        ble_engine_get_groups(grps, NUM_MAIN_GROUPS);
        for (int i = 0; i < NUM_MAIN_GROUPS; ++i) {
            cJSON *go = cJSON_CreateObject();
            cJSON_AddNumberToObject(go, "gid", grps[i].gid);
            cJSON_AddStringToObject(go, "label", x3p_gid_label(grps[i].gid));
            cJSON_AddBoolToObject(go, "enabled", grps[i].enabled);
            cJSON_AddNumberToObject(go, "x3_mode", grps[i].x3_mode);
            cJSON_AddStringToObject(go, "mode", mode_to_str(grps[i].light_mode));
            cJSON_AddNumberToObject(go, "power_raw", grps[i].power_raw);
            cJSON_AddStringToObject(go, "power_label", grps[i].power_label);
            cJSON_AddNumberToObject(go, "dim", grps[i].dim);
            cJSON_AddNumberToObject(go, "model_dim", grps[i].model_dim);
            cJSON_AddBoolToObject(go, "model_on", grps[i].model_on);
            cJSON_AddNumberToObject(go, "kelvin", grps[i].kelvin);
            cJSON_AddNumberToObject(go, "hue", grps[i].hue);
            cJSON_AddNumberToObject(go, "sat", grps[i].sat);
            cJSON_AddNumberToObject(go, "fx_grp", grps[i].fx_grp);
            cJSON_AddNumberToObject(go, "fx_sub", grps[i].fx_sub);
            cJSON_AddNumberToObject(go, "last_sync_ms", (double)grps[i].last_sync_ms);

            uint8_t rep_policy = SYNC_POLICY_HYBRID_BOTH;
            bool has_policy = false;
            cJSON *glights = cJSON_AddArrayToObject(go, "lights");
            if (binds) {
                for (int b = 0; b < MAX_GROUP_BINDINGS; ++b) {
                    if (!binds[b].valid || binds[b].gid != grps[i].gid) continue;
                    if (!has_policy) {
                        rep_policy = binds[b].sync_policy;
                        has_policy = true;
                    }
                    bool is_virt = ble_engine_is_virtual_mesh_mac(binds[b].mac);
                    bool conn = is_virt;
                    bool ready = is_virt;
                    if (!is_virt) {
                        for (size_t p = 0; p < pcnt; ++p) {
                            if (memcmp(peers[p].addr.val, binds[b].mac, 6) == 0) {
                                conn = peers[p].connected;
                                ready = (peers[p].write_val_handle != 0);
                                break;
                            }
                        }
                    }
                    char mac[18];
                    dongle_format_mac(binds[b].mac, mac);
                    cJSON *lo = cJSON_CreateObject();
                    cJSON_AddNumberToObject(lo, "slot", b);
                    cJSON_AddStringToObject(lo, "name", binds[b].name);
                    cJSON_AddStringToObject(lo, "brand", dongle_brand_name(binds[b].brand));
                    cJSON_AddStringToObject(lo, "mac", mac);
                    cJSON_AddBoolToObject(lo, "connected", conn);
                    cJSON_AddBoolToObject(lo, "ready", ready);
                    cJSON_AddNumberToObject(lo, "sync_policy", binds[b].sync_policy);
                    if (binds[b].mesh_dst != 0U) {
                        snprintf(hex4, sizeof(hex4), "%04X", binds[b].mesh_dst);
                        cJSON_AddStringToObject(lo, "mesh_dst", hex4);
                    }
                    cJSON_AddItemToArray(glights, lo);
                }
            }
            cJSON_AddNumberToObject(go, "sync_policy", rep_policy);
            cJSON_AddItemToArray(jgroups, go);
        }
        free(grps);
    }

    /* NVS 持久化绑定表完整输出 */
    cJSON *jbinds = cJSON_AddArrayToObject(root, "bindings");
    if (binds) {
        for (int b = 0; b < MAX_GROUP_BINDINGS; ++b) {
            if (!binds[b].valid) continue;
            bool is_virt = ble_engine_is_virtual_mesh_mac(binds[b].mac);
            bool conn = is_virt;
            bool ready = is_virt;
            if (!is_virt) {
                for (size_t p = 0; p < pcnt; ++p) {
                    if (memcmp(peers[p].addr.val, binds[b].mac, 6) == 0) {
                        conn = peers[p].connected;
                        ready = (peers[p].write_val_handle != 0);
                        break;
                    }
                }
            }
            char mac[18];
            dongle_format_mac(binds[b].mac, mac);
            cJSON *bo = cJSON_CreateObject();
            cJSON_AddNumberToObject(bo, "slot", b);
            cJSON_AddStringToObject(bo, "name", binds[b].name);
            cJSON_AddStringToObject(bo, "mac", mac);
            cJSON_AddNumberToObject(bo, "addr_type", binds[b].addr_type);
            cJSON_AddStringToObject(bo, "brand", dongle_brand_name(binds[b].brand));
            cJSON_AddBoolToObject(bo, "is_lcp", binds[b].is_lcp);
            cJSON_AddNumberToObject(bo, "gid", binds[b].gid);
            cJSON_AddStringToObject(bo, "group_label", x3p_gid_label(binds[b].gid));
            cJSON_AddNumberToObject(bo, "sync_policy", binds[b].sync_policy);
            snprintf(hex4, sizeof(hex4), "%04X", binds[b].mesh_dst);
            cJSON_AddStringToObject(bo, "mesh_dst", hex4);
            cJSON_AddBoolToObject(bo, "auto_reconnect", binds[b].auto_reconnect);
            cJSON_AddBoolToObject(bo, "connected", conn);
            cJSON_AddBoolToObject(bo, "ready", ready);
            cJSON_AddBoolToObject(bo, "virtual", is_virt);
            cJSON_AddItemToArray(jbinds, bo);
        }
    }

    /* 已连灯具列表 (最多 4 台) */
    cJSON *jpeers = cJSON_AddArrayToObject(root, "peers");
    for (size_t i = 0; i < pcnt; ++i) {
        char mac[18];
        dongle_format_mac(peers[i].addr.val, mac);
        uint8_t bgid = X3P_GID_NONE;
        uint8_t bpol = SYNC_POLICY_HYBRID_BOTH;
        if (binds) {
            for (int b = 0; b < MAX_GROUP_BINDINGS; ++b) {
                if (binds[b].valid && memcmp(binds[b].mac, peers[i].addr.val, 6) == 0) {
                    bgid = binds[b].gid;
                    bpol = binds[b].sync_policy;
                    break;
                }
            }
        }
        cJSON *o = cJSON_CreateObject();
        cJSON_AddStringToObject(o, "name", peers[i].name);
        cJSON_AddStringToObject(o, "mac", mac);
        cJSON_AddNumberToObject(o, "addr_type", peers[i].addr.type);
        cJSON_AddStringToObject(o, "brand", dongle_brand_name(peers[i].brand));
        cJSON_AddBoolToObject(o, "is_lcp", peers[i].is_lcp);
        cJSON_AddBoolToObject(o, "connected", peers[i].connected);
        cJSON_AddBoolToObject(o, "ready", peers[i].write_val_handle != 0);
        cJSON_AddNumberToObject(o, "write_handle", peers[i].write_val_handle);
        cJSON_AddNumberToObject(o, "gid", bgid);
        cJSON_AddStringToObject(o, "group_label", x3p_gid_label(bgid));
        cJSON_AddNumberToObject(o, "sync_policy", bpol);
        cJSON_AddItemToArray(jpeers, o);
    }

    /* BLE 扫描列表 (最多 32 台，堆分配防爆栈) */
    cJSON *jscan = cJSON_AddArrayToObject(root, "scan");
    ble_scan_item_t *scans = (ble_scan_item_t *)calloc(MAX_SCAN_RESULTS, sizeof(ble_scan_item_t));
    if (scans) {
        size_t scnt = ble_engine_get_scan_list(scans, MAX_SCAN_RESULTS);
        for (size_t i = 0; i < scnt; ++i) {
            char mac[18];
            dongle_format_mac(scans[i].addr.val, mac);
            uint8_t bgid = X3P_GID_NONE;
            uint8_t bpol = SYNC_POLICY_HYBRID_BOTH;
            bool conn = false;
            if (binds) {
                for (int b = 0; b < MAX_GROUP_BINDINGS; ++b) {
                    if (binds[b].valid && memcmp(binds[b].mac, scans[i].addr.val, 6) == 0) {
                        bgid = binds[b].gid;
                        bpol = binds[b].sync_policy;
                        break;
                    }
                }
            }
            for (size_t p = 0; p < pcnt; ++p) {
                if (peers[p].connected && memcmp(peers[p].addr.val, scans[i].addr.val, 6) == 0) {
                    conn = true;
                    break;
                }
            }
            cJSON *o = cJSON_CreateObject();
            cJSON_AddNumberToObject(o, "index", (int)i);
            cJSON_AddStringToObject(o, "name", scans[i].name);
            cJSON_AddStringToObject(o, "mac", mac);
            cJSON_AddNumberToObject(o, "addr_type", scans[i].addr.type);
            cJSON_AddStringToObject(o, "brand", dongle_brand_name(scans[i].brand));
            cJSON_AddBoolToObject(o, "is_lcp", scans[i].is_lcp);
            cJSON_AddNumberToObject(o, "rssi", scans[i].rssi);
            cJSON_AddBoolToObject(o, "connected", conn);
            cJSON_AddNumberToObject(o, "gid", bgid);
            cJSON_AddStringToObject(o, "group_label", x3p_gid_label(bgid));
            cJSON_AddNumberToObject(o, "sync_policy", bpol);
            cJSON_AddItemToArray(jscan, o);
        }
        free(scans);
    }

    if (binds) {
        free(binds);
    }

    return send_json_obj(req, root);
}

static esp_err_t handle_post_group(httpd_req_t *req) {
    cJSON *j = read_json_body(req);
    if (!j) {
        return send_ok_json(req, false, "invalid json");
    }

    uint8_t gid = parse_gid_json(cJSON_GetObjectItem(j, "gid"));
    if (x3p_gid_to_idx(gid) < 0) {
        cJSON_Delete(j);
        return send_ok_json(req, false, "invalid gid");
    }

    cJSON *jact = cJSON_GetObjectItem(j, "action");
    if (cJSON_IsString(jact) && strcmp(jact->valuestring, "flash") == 0) {
        cJSON *jpms = cJSON_GetObjectItem(j, "pulse_ms");
        uint16_t pms = cJSON_IsNumber(jpms) ? (uint16_t)jpms->valueint : 0U;
        cJSON_Delete(j);
        ble_engine_trigger_group_flash(gid, pms);
        return send_ok_json(req, true, NULL);
    }

    cJSON *jpol = cJSON_GetObjectItem(j, "sync_policy");
    bool has_state_fields = false;
    if (jpol) {
        uint8_t pol = parse_policy_json(jpol, SYNC_POLICY_HYBRID_BOTH);
        ble_engine_set_group_policy_batch(gid, pol);
    }

    light_group_state_t g;
    if (!ble_engine_get_group(gid, &g)) {
        cJSON_Delete(j);
        return send_ok_json(req, false, "group not found");
    }

    cJSON *v;
    bool has_dim = false;
    bool has_pwr = false;

    if ((v = cJSON_GetObjectItem(j, "enabled")) && cJSON_IsBool(v)) {
        g.enabled = cJSON_IsTrue(v);
        if (!g.enabled) g.light_mode = X3P_MODE_OFF;
        else if (g.light_mode == X3P_MODE_OFF) g.light_mode = X3P_MODE_CCT;
        has_state_fields = true;
    }
    if ((v = cJSON_GetObjectItem(j, "mode"))) {
        g.light_mode = parse_mode_json(v, g.light_mode);
        g.enabled = (g.light_mode != X3P_MODE_OFF);
        has_state_fields = true;
    }
    if ((v = cJSON_GetObjectItem(j, "power_raw")) && cJSON_IsNumber(v)) {
        g.power_raw = (uint8_t)(v->valueint & 0xFF);
        g.dim = x3p_godox_power_to_dim(g.power_raw);
        if (g.power_raw == 0xFFU) {
            g.enabled = false;
            g.light_mode = X3P_MODE_OFF;
        } else {
            g.enabled = true;
            if (g.light_mode == X3P_MODE_OFF) g.light_mode = X3P_MODE_CCT;
        }
        has_pwr = true;
        has_state_fields = true;
    }
    if (((v = cJSON_GetObjectItem(j, "dim")) || (v = cJSON_GetObjectItem(j, "bri"))) && cJSON_IsNumber(v)) {
        int dv = v->valueint;
        if (dv < 0) dv = 0;
        if (dv > 100) dv = 100;
        g.dim = (uint8_t)dv;
        if (!has_pwr) {
            g.power_raw = x3p_dim_to_godox_power(g.dim);
        }
        has_dim = true;
        has_state_fields = true;
    }
    if ((v = cJSON_GetObjectItem(j, "model_on")) && cJSON_IsBool(v)) {
        g.model_on = cJSON_IsTrue(v);
        has_state_fields = true;
    }
    if ((v = cJSON_GetObjectItem(j, "model_dim")) && cJSON_IsNumber(v)) {
        int mv = v->valueint;
        g.model_dim = (mv < 0 || mv > 100) ? 0xFFU : (uint8_t)mv;
        has_state_fields = true;
    }
    if (((v = cJSON_GetObjectItem(j, "kelvin")) || (v = cJSON_GetObjectItem(j, "cct"))) && cJSON_IsNumber(v)) {
        g.kelvin = (uint16_t)v->valueint;
        has_state_fields = true;
    }
    if ((v = cJSON_GetObjectItem(j, "hue")) && cJSON_IsNumber(v)) {
        g.hue = (uint16_t)v->valueint;
        has_state_fields = true;
    }
    if ((v = cJSON_GetObjectItem(j, "sat")) && cJSON_IsNumber(v)) {
        g.sat = (uint8_t)v->valueint;
        has_state_fields = true;
    }
    if ((v = cJSON_GetObjectItem(j, "fx_grp")) && cJSON_IsNumber(v)) {
        g.fx_grp = (uint8_t)v->valueint;
        has_state_fields = true;
    }
    if ((v = cJSON_GetObjectItem(j, "fx_sub")) && cJSON_IsNumber(v)) {
        g.fx_sub = (uint8_t)v->valueint;
        has_state_fields = true;
    }
    (void)has_dim;
    cJSON_Delete(j);

    if (has_state_fields) {
        ble_engine_set_group_state(gid, &g, true);
    }
    return send_ok_json(req, true, NULL);
}

static esp_err_t handle_post_bind(httpd_req_t *req) {
    cJSON *j = read_json_body(req);
    if (!j) {
        return send_ok_json(req, false, "invalid json");
    }

    const char *act = "set";
    cJSON *jact = cJSON_GetObjectItem(j, "action");
    if (cJSON_IsString(jact) && jact->valuestring) {
        act = jact->valuestring;
    }

    if (strcmp(act, "remove") == 0 || strcmp(act, "unbind") == 0) {
        bool rem = (strcmp(act, "remove") == 0);
        esp_err_t err = ESP_ERR_INVALID_ARG;
        cJSON *jslot = cJSON_GetObjectItem(j, "slot");
        cJSON *jmac  = cJSON_GetObjectItem(j, "mac");
        if (cJSON_IsNumber(jslot)) {
            err = ble_engine_unbind_slot(jslot->valueint, rem);
        } else if (cJSON_IsString(jmac)) {
            uint8_t mac[6];
            if (dongle_parse_mac(jmac->valuestring, mac)) {
                err = ble_engine_unbind_mac(mac, rem);
            }
        }
        cJSON_Delete(j);
        return send_ok_json(req, err == ESP_OK, err == ESP_OK ? NULL : "unbind failed");
    }

    if (strcmp(act, "add_mesh") == 0) {
        uint16_t dst = 0xC001U;
        cJSON *jdst = cJSON_GetObjectItem(j, "mesh_dst");
        if (cJSON_IsString(jdst) && jdst->valuestring[0]) {
            dst = (uint16_t)strtoul(jdst->valuestring, NULL, 16);
        } else if (cJSON_IsNumber(jdst)) {
            dst = (uint16_t)jdst->valueint;
        }
        if (dst == 0U) dst = 0xC001U;

        light_group_binding_t rec;
        memset(&rec, 0, sizeof(rec));
        rec.valid = true;
        ble_engine_make_virtual_mesh_mac(dst, rec.mac);
        rec.addr_type = BLE_ADDR_PUBLIC;
        rec.brand     = BRAND_GODOX_MESH;
        rec.gid       = parse_gid_json(cJSON_GetObjectItem(j, "gid"));
        rec.sync_policy = parse_policy_json(cJSON_GetObjectItem(j, "sync_policy"), SYNC_POLICY_HYBRID_BOTH);
        rec.mesh_dst  = dst;
        rec.auto_reconnect = false;
        cJSON *jn = cJSON_GetObjectItem(j, "name");
        if (cJSON_IsString(jn) && jn->valuestring[0]) {
            strncpy(rec.name, jn->valuestring, sizeof(rec.name) - 1U);
        } else {
            snprintf(rec.name, sizeof(rec.name), "GD_%04X", dst);
        }
        cJSON_Delete(j);

        int slot = -1;
        esp_err_t err = ble_engine_upsert_binding(&rec, &slot);
        return send_ok_json(req, err == ESP_OK, err == ESP_OK ? NULL : "bind table full");
    }

    /* 默认 set：按 MAC 绑定/更新已有条目 */
    cJSON *jmac = cJSON_GetObjectItem(j, "mac");
    uint8_t mac[6];
    if (!cJSON_IsString(jmac) || !dongle_parse_mac(jmac->valuestring, mac)) {
        cJSON_Delete(j);
        return send_ok_json(req, false, "invalid mac");
    }

    light_group_binding_t rec;
    memset(&rec, 0, sizeof(rec));
    bool existed = ble_engine_find_binding_by_mac(mac, &rec, NULL);
    if (!existed) {
        memcpy(rec.mac, mac, 6);
        rec.gid = X3P_GID_NONE;
        rec.sync_policy = SYNC_POLICY_HYBRID_BOTH;
        rec.auto_reconnect = true;
    }
    rec.valid = true;

    cJSON *v;
    if ((v = cJSON_GetObjectItem(j, "gid"))) {
        rec.gid = parse_gid_json(v);
    }
    if ((v = cJSON_GetObjectItem(j, "sync_policy"))) {
        rec.sync_policy = parse_policy_json(v, rec.sync_policy);
    }
    if ((v = cJSON_GetObjectItem(j, "name")) && cJSON_IsString(v) && v->valuestring[0]) {
        memset(rec.name, 0, sizeof(rec.name));
        strncpy(rec.name, v->valuestring, sizeof(rec.name) - 1U);
    }
    if ((v = cJSON_GetObjectItem(j, "brand")) && cJSON_IsString(v)) {
        light_brand_t pb = parse_brand_str(v->valuestring);
        if (pb != BRAND_UNKNOWN) rec.brand = pb;
    }
    if ((v = cJSON_GetObjectItem(j, "addr_type")) && cJSON_IsNumber(v)) {
        rec.addr_type = (uint8_t)v->valueint;
    }
    if ((v = cJSON_GetObjectItem(j, "is_lcp")) && cJSON_IsBool(v)) {
        rec.is_lcp = cJSON_IsTrue(v);
    }
    if ((v = cJSON_GetObjectItem(j, "mesh_dst"))) {
        if (cJSON_IsString(v) && v->valuestring[0]) {
            rec.mesh_dst = (uint16_t)strtoul(v->valuestring, NULL, 16);
        } else if (cJSON_IsNumber(v)) {
            rec.mesh_dst = (uint16_t)v->valueint;
        }
    }
    if ((v = cJSON_GetObjectItem(j, "auto_reconnect")) && cJSON_IsBool(v)) {
        rec.auto_reconnect = cJSON_IsTrue(v);
    }
    cJSON_Delete(j);

    int slot = -1;
    esp_err_t err = ble_engine_upsert_binding(&rec, &slot);
    return send_ok_json(req, err == ESP_OK, err == ESP_OK ? NULL : "save binding failed");
}

static esp_err_t handle_post_scan(httpd_req_t *req) {
    cJSON *j = read_json_body(req);
    uint32_t dur = 5000U;
    bool auto_conn = false;
    if (j) {
        cJSON *jd = cJSON_GetObjectItem(j, "duration_ms");
        if (cJSON_IsNumber(jd) && jd->valueint >= 1000 && jd->valueint <= 20000) {
            dur = (uint32_t)jd->valueint;
        }
        cJSON *ja = cJSON_GetObjectItem(j, "auto_connect");
        if (cJSON_IsBool(ja)) {
            auto_conn = cJSON_IsTrue(ja);
        }
        cJSON_Delete(j);
    }
    esp_err_t err = ble_engine_start_scan(dur, auto_conn);
    return send_ok_json(req, err == ESP_OK, err == ESP_OK ? NULL : "scan failed");
}

static esp_err_t handle_post_connect(httpd_req_t *req) {
    cJSON *j = read_json_body(req);
    if (!j) {
        return send_ok_json(req, false, "invalid json");
    }

    cJSON *jact = cJSON_GetObjectItem(j, "action");
    if (cJSON_IsString(jact) && strcmp(jact->valuestring, "disconnect") == 0) {
        cJSON *jmac = cJSON_GetObjectItem(j, "mac");
        cJSON *jp   = cJSON_GetObjectItem(j, "peer_index");
        esp_err_t err = ESP_ERR_NOT_FOUND;
        if (cJSON_IsString(jmac)) {
            uint8_t mac[6];
            if (dongle_parse_mac(jmac->valuestring, mac)) {
                err = ble_engine_disconnect_by_mac(mac);
            }
        } else {
            int pidx = cJSON_IsNumber(jp) ? jp->valueint : 0;
            err = ble_engine_disconnect_peer(pidx);
        }
        cJSON_Delete(j);
        return send_ok_json(req, err == ESP_OK, err == ESP_OK ? NULL : "disconnect failed");
    }

    light_brand_t brand = BRAND_UNKNOWN;
    cJSON *jb = cJSON_GetObjectItem(j, "brand");
    if (cJSON_IsString(jb)) {
        brand = parse_brand_str(jb->valuestring);
    }

    esp_err_t err = ESP_ERR_INVALID_ARG;
    cJSON *jidx = cJSON_GetObjectItem(j, "index");
    cJSON *jmac = cJSON_GetObjectItem(j, "mac");
    if (cJSON_IsNumber(jidx)) {
        err = ble_engine_connect_by_index(jidx->valueint, brand);
    } else if (cJSON_IsString(jmac)) {
        uint8_t mac[6];
        if (dongle_parse_mac(jmac->valuestring, mac)) {
            cJSON *jat = cJSON_GetObjectItem(j, "addr_type");
            uint8_t at = cJSON_IsNumber(jat) ? (uint8_t)jat->valueint : BLE_ADDR_PUBLIC;
            err = ble_engine_connect_by_mac(mac, at, brand);
        }
    }
    cJSON_Delete(j);
    return send_ok_json(req, err == ESP_OK, err == ESP_OK ? NULL : "connect failed");
}

static esp_err_t handle_post_light(httpd_req_t *req) {
    cJSON *j = read_json_body(req);
    if (!j) {
        return send_ok_json(req, false, "invalid json");
    }

    light_live_state_t st;
    ble_engine_get_live_state(&st);

    st.mode = parse_mode_json(cJSON_GetObjectItem(j, "mode"), st.mode);

    cJSON *v;
    if ((v = cJSON_GetObjectItem(j, "kelvin")) && cJSON_IsNumber(v))     st.kelvin = (uint16_t)v->valueint;
    if ((v = cJSON_GetObjectItem(j, "cct")) && cJSON_IsNumber(v))        st.kelvin = (uint16_t)v->valueint;
    if ((v = cJSON_GetObjectItem(j, "dim")) && cJSON_IsNumber(v))        st.dim = (uint8_t)v->valueint;
    if ((v = cJSON_GetObjectItem(j, "bri")) && cJSON_IsNumber(v))        st.dim = (uint8_t)v->valueint;
    if ((v = cJSON_GetObjectItem(j, "hue")) && cJSON_IsNumber(v))        st.hue = (uint16_t)v->valueint;
    if ((v = cJSON_GetObjectItem(j, "sat")) && cJSON_IsNumber(v))        st.sat = (uint8_t)v->valueint;
    if ((v = cJSON_GetObjectItem(j, "fx_grp")) && cJSON_IsNumber(v))     st.fx_grp = (uint8_t)v->valueint;
    if ((v = cJSON_GetObjectItem(j, "fx_sub")) && cJSON_IsNumber(v))     st.fx_sub = (uint8_t)v->valueint;
    if ((v = cJSON_GetObjectItem(j, "brand_mask")) && cJSON_IsNumber(v)) st.brand_mask = (uint8_t)v->valueint;

    cJSON_Delete(j);

    ble_engine_apply_light(&st, true);
    return send_ok_json(req, true, NULL);
}

static esp_err_t handle_post_flash(httpd_req_t *req) {
    cJSON *j = read_json_body(req);
    if (!j) {
        return send_ok_json(req, false, "invalid json");
    }

    flash_sync_cfg_t cfg;
    ble_engine_get_flash_cfg(&cfg);
    bool updated = false;
    bool save = false;
    bool save_only = false;
    uint8_t gid = X3P_GID_ALL;

    cJSON *v;
    if ((v = cJSON_GetObjectItem(j, "gid"))) {
        uint8_t g = parse_gid_json(v);
        if (g != X3P_GID_NONE) gid = g;
    }
    if ((v = cJSON_GetObjectItem(j, "pulse_ms")) && cJSON_IsNumber(v))   { cfg.pulse_ms = (uint16_t)v->valueint; updated = true; }
    if ((v = cJSON_GetObjectItem(j, "peak_dim")) && cJSON_IsNumber(v))   { cfg.peak_dim = (uint8_t)v->valueint; updated = true; }
    if ((v = cJSON_GetObjectItem(j, "peak_cct")) && cJSON_IsNumber(v))   { cfg.peak_cct = (uint16_t)v->valueint; updated = true; }
    if ((v = cJSON_GetObjectItem(j, "base_dim")) && cJSON_IsNumber(v))   { cfg.base_dim = (uint8_t)v->valueint; updated = true; }
    if ((v = cJSON_GetObjectItem(j, "base_cct")) && cJSON_IsNumber(v))   { cfg.base_cct = (uint16_t)v->valueint; updated = true; }
    if ((v = cJSON_GetObjectItem(j, "brand_mask")) && cJSON_IsNumber(v)) { cfg.brand_mask = (uint8_t)v->valueint; updated = true; }
    if ((v = cJSON_GetObjectItem(j, "godox_v3_flash")) && cJSON_IsBool(v)) { cfg.godox_v3_flash = cJSON_IsTrue(v); updated = true; }
    if ((v = cJSON_GetObjectItem(j, "save")) && cJSON_IsBool(v))         { save = cJSON_IsTrue(v); }
    if ((v = cJSON_GetObjectItem(j, "save_only")) && cJSON_IsBool(v))    { save_only = cJSON_IsTrue(v); }
    cJSON_Delete(j);

    if (updated || save) {
        ble_engine_set_flash_cfg(&cfg, save);
    }
    if (!save_only) {
        ble_engine_trigger_group_flash(gid, 0U);
    }
    return send_ok_json(req, true, NULL);
}

static esp_err_t handle_post_prog(httpd_req_t *req) {
    cJSON *j = read_json_body(req);
    if (!j) {
        return send_ok_json(req, false, "invalid json");
    }

    cJSON *jact = cJSON_GetObjectItem(j, "action");
    cJSON *jpre = cJSON_GetObjectItem(j, "preset");
    uint8_t pid = cJSON_IsNumber(jpre) ? (uint8_t)jpre->valueint : 0U;

    if (cJSON_IsString(jact)) {
        if (strcmp(jact->valuestring, "play") == 0) {
            ble_engine_prog_set_running(true);
        } else if (strcmp(jact->valuestring, "stop") == 0) {
            ble_engine_prog_set_running(false);
        } else if (strcmp(jact->valuestring, "preset") == 0) {
            ble_engine_prog_load_preset(pid, false);
        } else if (strcmp(jact->valuestring, "preset_play") == 0) {
            ble_engine_prog_load_preset(pid, true);
        } else if (strcmp(jact->valuestring, "write_step") == 0) {
            cJSON *v;
            int idx = 0;
            if ((v = cJSON_GetObjectItem(j, "step_idx")) && cJSON_IsNumber(v)) idx = v->valueint;
            if (idx >= 0 && idx < MAX_TIMELINE_STEPS) {
                timeline_step_t st = {
                    .brand_mask = DEFAULT_BRAND_MASK,
                    .gid        = X3P_GID_ALL,
                    .mode       = X3P_MODE_CCT,
                    .dim        = 80U,
                    .kelvin     = 5600U,
                    .hue        = 0U,
                    .sat        = 100U,
                    .dur_ticks  = 100U,
                    .flags      = 0U,
                    .fx_grp     = 1U,
                    .fx_sub     = 1U,
                };
                if ((v = cJSON_GetObjectItem(j, "gid"))) {
                    uint8_t g = parse_gid_json(v);
                    if (g != X3P_GID_NONE) st.gid = g;
                }
                st.mode = parse_mode_json(cJSON_GetObjectItem(j, "mode"), st.mode);
                if ((v = cJSON_GetObjectItem(j, "dim")) && cJSON_IsNumber(v))    st.dim = (uint8_t)v->valueint;
                if ((v = cJSON_GetObjectItem(j, "kelvin")) && cJSON_IsNumber(v)) st.kelvin = (uint16_t)v->valueint;
                if ((v = cJSON_GetObjectItem(j, "hue")) && cJSON_IsNumber(v))    st.hue = (uint16_t)v->valueint;
                if ((v = cJSON_GetObjectItem(j, "sat")) && cJSON_IsNumber(v))    st.sat = (uint8_t)v->valueint;
                if ((v = cJSON_GetObjectItem(j, "dur_ms")) && cJSON_IsNumber(v)) {
                    int ms = v->valueint;
                    if (ms < 10) ms = 10;
                    if (ms > 60000) ms = 60000;
                    st.dur_ticks = (uint16_t)((ms + 4) / 5);
                }
                if ((v = cJSON_GetObjectItem(j, "fx_grp")) && cJSON_IsNumber(v)) st.fx_grp = (uint8_t)v->valueint;
                if ((v = cJSON_GetObjectItem(j, "fx_sub")) && cJSON_IsNumber(v)) st.fx_sub = (uint8_t)v->valueint;
                ble_engine_prog_write_step((uint8_t)idx, &st);
            }
        }
    } else if (cJSON_IsNumber(jpre)) {
        ble_engine_prog_load_preset(pid, true);
    }
    cJSON_Delete(j);
    return send_ok_json(req, true, NULL);
}

static esp_err_t handle_post_mesh(httpd_req_t *req) {
    cJSON *j = read_json_body(req);
    if (!j) {
        return send_ok_json(req, false, "invalid json");
    }

    godox_mesh_cfg_t cfg;
    ble_engine_get_mesh_cfg(&cfg);

    cJSON *v;
    if ((v = cJSON_GetObjectItem(j, "net_key")) && cJSON_IsString(v) && v->valuestring[0]) {
        if (!dongle_parse_hex(v->valuestring, cfg.net_key, 16)) {
            cJSON_Delete(j);
            return send_ok_json(req, false, "net_key must be 32 hex chars");
        }
    }
    if ((v = cJSON_GetObjectItem(j, "app_key")) && cJSON_IsString(v) && v->valuestring[0]) {
        if (!dongle_parse_hex(v->valuestring, cfg.app_key, 16)) {
            cJSON_Delete(j);
            return send_ok_json(req, false, "app_key must be 32 hex chars");
        }
    }
    if ((v = cJSON_GetObjectItem(j, "unicast")) || (v = cJSON_GetObjectItem(j, "dst_addr"))) {
        if (cJSON_IsString(v) && v->valuestring[0]) {
            cfg.dst_addr = (uint16_t)strtoul(v->valuestring, NULL, 16);
        } else if (cJSON_IsNumber(v)) {
            cfg.dst_addr = (uint16_t)v->valueint;
        }
    }
    if ((v = cJSON_GetObjectItem(j, "src_addr"))) {
        if (cJSON_IsString(v) && v->valuestring[0]) {
            cfg.src_addr = (uint16_t)strtoul(v->valuestring, NULL, 16);
        } else if (cJSON_IsNumber(v)) {
            cfg.src_addr = (uint16_t)v->valueint;
        }
    }
    if ((v = cJSON_GetObjectItem(j, "iv_index")) && cJSON_IsNumber(v)) {
        cfg.iv_index = (uint32_t)v->valuedouble;
    }
    if ((v = cJSON_GetObjectItem(j, "seq")) && cJSON_IsNumber(v)) {
        cfg.seq = (uint32_t)v->valuedouble;
    }
    cJSON_Delete(j);

    esp_err_t err = ble_engine_set_mesh_cfg(&cfg, true);
    return send_ok_json(req, err == ESP_OK, err == ESP_OK ? NULL : "nvs save failed");
}

static esp_err_t handle_post_mode(httpd_req_t *req) {
    cJSON *j = read_json_body(req);
    if (!j) {
        return send_ok_json(req, false, "invalid json");
    }
    cJSON *jm = cJSON_GetObjectItem(j, "mode");
    dongle_mode_t target = dongle_get_mode();
    bool valid = false;
    if (cJSON_IsString(jm)) {
        if (strcmp(jm->valuestring, "usb") == 0) {
            target = DONGLE_MODE_USB_CLI;
            valid = true;
        } else if (strcmp(jm->valuestring, "x3_typec") == 0 || strcmp(jm->valuestring, "x3") == 0) {
            target = DONGLE_MODE_X3_TYPEC;
            valid = true;
        }
    }
    cJSON_Delete(j);
    if (!valid) {
        return send_ok_json(req, false, "mode must be usb or x3_typec");
    }

    dongle_request_mode_switch_async(target, 150U);
    return send_ok_json(req, true, NULL);
}

/* ========================================================================= */
/* Wi-Fi SoftAP 与 HTTP Server 初始化                                         */
/* ========================================================================= */

static void wifi_event_handler(void *arg, esp_event_base_t event_base,
                               int32_t event_id, void *event_data) {
    (void)arg;
    if (event_base == WIFI_EVENT && event_id == WIFI_EVENT_AP_STACONNECTED) {
        wifi_event_ap_staconnected_t *ev = (wifi_event_ap_staconnected_t *)event_data;
        s_sta_count++;
        ESP_LOGI(TAG, "Wi-Fi 客户端接入 " MACSTR " (当前连接数=%d)", MAC2STR(ev->mac), s_sta_count);
    } else if (event_base == WIFI_EVENT && event_id == WIFI_EVENT_AP_STADISCONNECTED) {
        if (s_sta_count > 0) s_sta_count--;
        ESP_LOGI(TAG, "Wi-Fi 客户端断开 (当前连接数=%d)", s_sta_count);
    }
}

static esp_err_t start_http_server(void) {
    httpd_config_t cfg = HTTPD_DEFAULT_CONFIG();
    cfg.max_uri_handlers = 16;
    cfg.stack_size = 6144;
    cfg.lru_purge_enable = true;

    esp_err_t err = httpd_start(&s_httpd, &cfg);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "HTTP Server 启动失败: %s", esp_err_to_name(err));
        return err;
    }

    static const httpd_uri_t uris[] = {
        { .uri = "/",            .method = HTTP_GET,  .handler = handle_get_root },
        { .uri = "/api/status",  .method = HTTP_GET,  .handler = handle_get_status },
        { .uri = "/api/group",   .method = HTTP_POST, .handler = handle_post_group },
        { .uri = "/api/bind",    .method = HTTP_POST, .handler = handle_post_bind },
        { .uri = "/api/scan",    .method = HTTP_POST, .handler = handle_post_scan },
        { .uri = "/api/connect", .method = HTTP_POST, .handler = handle_post_connect },
        { .uri = "/api/light",   .method = HTTP_POST, .handler = handle_post_light },
        { .uri = "/api/flash",   .method = HTTP_POST, .handler = handle_post_flash },
        { .uri = "/api/prog",    .method = HTTP_POST, .handler = handle_post_prog },
        { .uri = "/api/mesh",    .method = HTTP_POST, .handler = handle_post_mesh },
        { .uri = "/api/mode",    .method = HTTP_POST, .handler = handle_post_mode },
    };

    for (size_t i = 0; i < sizeof(uris) / sizeof(uris[0]); ++i) {
        httpd_register_uri_handler(s_httpd, &uris[i]);
    }

    ESP_LOGI(TAG, "Aurora Studio Web 控制台就绪: http://192.168.4.1");
    return ESP_OK;
}

esp_err_t web_server_init(void) {
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_ap();

    wifi_init_config_t wcfg = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&wcfg));
    ESP_ERROR_CHECK(esp_event_handler_instance_register(WIFI_EVENT, ESP_EVENT_ANY_ID, &wifi_event_handler, NULL, NULL));

    wifi_config_t ap_cfg;
    memset(&ap_cfg, 0, sizeof(ap_cfg));
    strncpy((char *)ap_cfg.ap.ssid, DONGLE_WIFI_SSID, sizeof(ap_cfg.ap.ssid) - 1U);
    ap_cfg.ap.ssid_len       = (uint8_t)strlen(DONGLE_WIFI_SSID);
    strncpy((char *)ap_cfg.ap.password, DONGLE_WIFI_PASS, sizeof(ap_cfg.ap.password) - 1U);
    ap_cfg.ap.channel        = 1;
    ap_cfg.ap.max_connection = 4;
    ap_cfg.ap.authmode       = WIFI_AUTH_WPA2_PSK;

    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_AP));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_AP, &ap_cfg));
    ESP_ERROR_CHECK(esp_wifi_start());

    ESP_LOGI(TAG, "Wi-Fi SoftAP 已启动 -> SSID: %s, 密码: %s, IP: 192.168.4.1",
             DONGLE_WIFI_SSID, DONGLE_WIFI_PASS);
    return start_http_server();
}

int web_server_get_sta_count(void) {
    return s_sta_count;
}
