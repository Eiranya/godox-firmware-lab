# -*- coding: utf-8 -*-
"""Godox X3 Pro-O（Olympus / Panasonic 热靴）引闪器 V1.08 —— 私有密钥补丁模块。

基于 `keypatch/families/x3pro_family.py`：
- 默认开启 `touch_ui=True`：将设置页「引闪距离 / Trigger Dist」改名为「锁频模式 / KEY Mode」
  （`0-30m -> KEY ON`、`1-100m -> KEY OFF`），写入持久化 `SETTINGS[2]=0x20001772` 并旁路
  `PA_POWER_FN`（`0x0802F060` / `0x0802F06C`）保持 100% 满发射功率，与长按 PA6 同步；
- 注意本版 `SETTINGS=0x20001770`（相对 C/N/F 版平移 +8 字节），`TX_BUF=0x20001D14`、
  `BUSY_FLAG=0x20001D09`；主镜像数据延展至 `0x081C72A7`，故注入区选在 `0x081C8000`
  （位于 `0x081C72A8..0x081F4000` 擦除态内，0 字面量/分支引用）；
- `touch_ui=False` 纯 RAM 回退槽位于 BSS 尾部未用区 `0x2001A1A8..0x2001A1AC`（`ebss=0x2001A1C8`）。
"""
from __future__ import annotations

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_KEYPATCH_DIR = os.path.dirname(_HERE)
if _KEYPATCH_DIR not in sys.path:
    sys.path.insert(0, _KEYPATCH_DIR)

from families import x3pro_family  # noqa: E402

SPEC = x3pro_family.X3ProSpec(
    device_id="x3proo",
    name="Godox X3 Pro-O",
    model="X3 Pro-O",
    firmware_version="V1.08",
    image="devices/x3proo/firmware/X3pro_O_v1.08_app.bin",
    sha256="875206b6716e1c3f81b4d6306a3433c4efcea9834b78ca97dd48784e2da1606d",
    out_name="X3pro_O_v1.08_app_key{key:04X}.bin",
    container_name="X3pro_O_v1.08_app_key{key:04X}_container.bin",
    image_size=1_931_404,
    sync_fn=0x0802F004,
    sync_patch_addr=0x0802F00A,
    sync_cont=0x0802F014,
    tx4=0x0802ED88,
    tx4_resume=0x0802ED8E,
    tx2=0x0802EDF0,
    tx2_resume=0x0802EDF6,
    rf_pump=0x0802EE60,
    rf_pump_c0=0x0802EEF2,
    rf_pump_c3=0x0802EEC8,
    rf_pump_epi=0x0802EEB4,
    rf_enq=0x0802EF54,
    rf_fifo=0x20001AAC,
    rf_head_ram=0x20001D07,
    rf_dual_ram=0x2001A1AD,
    keyscan_fn=0x08027EA0,
    keyscan_resume=0x08027EA4,
    keyscan_orig=bytes.fromhex("2de9f84f"),
    long_cmp_addr=0x08028366,
    long_cmp_addr2=0x0802854E,
    write_reg=0x0802E6E0,
    strobe=0x0802E850,
    delay_us=0x0802B5FC,
    radio_wake=0x0802EC28,
    gpio_read=0x08032A10,
    gpio_write=0x08032A1C,
    settings=0x20001770,
    busy_flag=0x20001D09,
    tx_buf=0x20001D14,
    key_on_flag_ram=x3pro_family.DEDICATED_KEY_ON_RAM,
    pa6_key_on_flag_ram=0x2001A1A8,
    btn_cnt_ram=0x2001A1AA,
    btn_latch_ram=0x2001A1AC,
    pa_power_fn=0x0802F060,
    pa_patch_addr=0x0802F06C,
    tgfx_texts_base=0x081C5CAC,
    tgfx_indices_base=0x081C51B4,
    tgfx_get_text=0x08075F3C,
    tgfx_tid_off=605,
    tgfx_idx_off_addr=0x081C5B28,
    tgfx_idx_off_orig=bytes.fromhex("cb030000"),
    tgfx_tid_on=606,
    tgfx_idx_on_addr=0x081C5B2C,
    tgfx_idx_on_orig=bytes.fromhex("11040000"),
    menu_cn_addr=0x080B7E08,
    menu_en_addr=0x080B7F9C,
    model_set_setting=0x0807E1E0,
    ui_dist_set_fn=0x080889F8,
    ui_dist_set_orig=bytes.fromhex("8068f5f7f1bb"),
    ui_dist_click_fn=0x08088B38,
    screen_click_fn=0x0809CB34,
    ui_dist_presenter_vtbl=0x080B9E10,
    font33_glist=0x0814DEC8,
    font33_glist_lit=0x0803A0F4,
    font33_gdata=0x08151130,
    font33_gdata_lit=0x0803A0F0,
    font33_n=127,
    font33_n_insn=0x0803A0B6,
    font43_glist=0x0814E5BC,
    font43_glist_lit=0x0803A174,
    font43_gdata=0x081511B0,
    font43_gdata_lit=0x0803A170,
    font43_n=121,
    font43_n_insn=0x0803A136,
    fm_menu_cn_addr=0x080B7EA8,
    fm_menu_en_addr=0x080B8008,
    fm_str_patches=(
        (0x081C647A, "LED闪光灯", "LED常亮灯"),
        (0x081C658E, "氙气闪光灯", "闪光灯模式"),
        (0x081C6126, "LED FlashLight", "LED Lamp"),
        (0x081C6074, "Xenon FlashLight", "Flash Mode"),
    ),
    fm_tids=(
        (78, 33, "LED常亮灯"),
        (80, 33, "闪光灯模式"),
        (79, 27, "LED Lamp"),
        (81, 27, "Flash Mode"),
    ),
    inj_base=0x081C8000,
    inj_size=0x6000,
    extras=x3pro_family.X3ProExtras(
        ver_id="x3pro_o",
        g_groups=0x2000164C,
        g_sys_cfg=0x2000174C,
        snprintf_fn=0x0809EB72,
        font4_glist=0x0814BABC,
        font4_glist_lit=0x080397EC,
        font4_gdata=0x08150F04,
        font4_gdata_lit=0x080397E8,
        font4_n_insn=0x080397BC,
        tid_ch=662,
        topbar_fn=0x080866FC,
        topbar_inv_bw=0x0808693A,
        topbar_inv_tgt=0x0809C658,
        ml_dist_slot=0x080B93D8,
        ml_dist_orig=0x0807CAE5,
        pres_tb=0x080823C0,
        pwr_adj=0x0802BD4C,
        pwr_all_top=0x0802BFBC,
        pwr_all_top_tgt=0x0802C02A,
        pwr_codec_cmp=0x0802C2A8,
        pwr_codec_5a01=0x0802C2D2,
        pwr_codec_5a00=0x0802C2F0,
        sgp_cmp=0x0807DFA4,
        sgp_rej=0x0807E050,
        minp_cmp=0x0807EAE4,
        minp_ok=0x0807EB82,
        step_5a=0x0808D2DA,
        str_512=0x081C62E4,
        gc_fn=0x08078164,
        gc_shift=0x58,
        pm_fn=0x0808293C,
        fmt_fn=0x0808325C,
        ver_addr=0x080B9DA8,
        ver_orig=b"v1.08\x00\x00\x00",
        unpack_settings=0x08023F3C,
        unpack_orig=bytes.fromhex("38b5534c"),
        sv_ctor_tail=0x0808BB78,
        sv_setup_tail=0x0808BDC4,
        sv_sw_va=0x0808BEE4,
        sv_click2_va=0x0808C1C0,
        sv_spacer_lit=0x08065A88,
        sv_item_ctor=0x0807A6B8,
        sv_scroll_add=0x080955D6,
        sv_item_set_icon=0x0807A784,
        sv_item_set_cid=0x0807A39C,
        from_utf8_fn=0x0809EB8C,
        inv_fn=0x0809C658,
        cont_add_fn=0x08094458,
        dist_get_fn=0x080889EC,
        dist_setup_tail=0x08088B30,
        dist_setup_orig=bytes.fromhex("84f8593810bd"),
        dist_click_cmp1=0x08088B68,
        dist_ref_fn=0x08088C08,
        dist_ref_tail=0x08088C38,
        dist_ta_proto=0x79C,
        di_ctor_fn=0x0807AF18,
        di_setid_fn=0x0807AEC8,
        tick_slot=0x080B9500,
        tick_orig=0x080824CD,
        gc_orig_tid=679,
        gc_small_tid=487,
        fmt_orig_tid=624,
        fmt_small_tid=194,
        fmt_ta_delta=0x61D0,
        freq_f2_tbl=0x080AFBB0,
        freq_f1_tbl=0x080AFB8C,
        freq_f0_tbl=0x080AFB68,
        f43_wc_tid=212,
        fdist_wc_tid=616,
        gl_pwr_fn=0x08078D2C,
    ),
)

DEVICE = x3pro_family.make_device_dict(SPEC)


def apply(data: bytes, key: int, options: dict | None = None) -> tuple[bytes, list[dict]]:
    return x3pro_family.apply(SPEC, data, key, options=options)


def verify(patched: bytes, key: int, options: dict | None = None) -> list[tuple[bool, str]]:
    return x3pro_family.verify(SPEC, patched, key, options=options)
