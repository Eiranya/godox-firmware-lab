# -*- coding: utf-8 -*-
"""Godox AD100Pro II（基于原厂 V1.07 / RF433 双模固件）—— 私有密钥补丁模块。

硬件与架构特征
--------------
* Cortex-M4 Thumb-2，App 链接基址 ``0x0800C000``（357,004 B，前 48 KB 为厂商 bootloader）；
* 双 CC2500 2.4G 无线同步字入口（``0x0800CEAC`` 与 ``0x08016BB4``，原厂公式 ``50024 // (ID + 1)``）；
* 复用原厂菜单「Delay / 延时」（``settings[+0x0A]``，RAM ``0x200009B6``，EEPROM 磨损环自动持久化）作为私有密钥开关：
  * ``Delay = OFF (0)`` -> 原厂同步字 ``50024 // (ID + 1)``；
  * ``Delay != OFF (>0)`` -> 私有同步字 ``KEY ^ (ID & 0x7F)``，并通过屏蔽延时触发门控 ``0x0800E99C`` 实现**零延时立闪**；
  * 保留向量槽 ``0x0800C01C``（``vecs[7..10]``）注入 14 B 实时轮询钩子，切换开关毫秒级重设 CC2500。

共用引擎：``keypatch/families/cm4_proii.py``。
"""
from __future__ import annotations

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_KEYPATCH_DIR = os.path.dirname(_HERE)
if _KEYPATCH_DIR not in sys.path:
    sys.path.insert(0, _KEYPATCH_DIR)

from families.cm4_proii import (  # noqa: E402
    BASE,
    MaskGate,
    ProIIStudioSpec,
    ProIISyncFn,
    apply_spec,
    verify_spec,
)

DEVICE = {
    "id": "ad100proii",
    "name": "Godox AD100Pro II",
    "kind": "flash",
    "model": "AD100Pro II",
    "firmware_version": "V1.07",
    "image": "AD100ProII_RF433V1_07.bin",
    "base": BASE,
    "sha256": "5dd2dd434e0ca531a57fd5ad397a9de1cf4e8acf2374aa6bfc5d7fed17c135dc",
    "out_name": "AD100ProII_RF433V1_07_key{key:04X}.bin",
    "container_name": "AD100ProII_V1.07_key{key:04X}_container.bin",
    "notes": (
        "复用菜单「Delay / 延时」（settings[+0x0A]，RAM 0x200009B6，Flash 磨损环自动持久化）作为 2.4G 私有密钥开关："
        "关(OFF) -> 原厂 50024/(ID+1)；开(任意非 0 值) -> SYNC=KEY^(ID&0x7F)，并已屏蔽延时触发门控（0x0800E99C），开启后仍零延时立闪。"
        "双 CC2500 同步字入口（0x0800CEAC / 0x08016BB4）全覆盖 + vecs[7..10] 毫秒级即时生效，完整保留 CH/ID/光控/HSS/造型灯/433MHz。"
    ),
    "usage": {
        "on": "进入菜单「Delay / 延时」设为任意非 OFF 值（如 0.01s）即启用私有密钥（已屏蔽真实延时，零延迟立闪）",
        "tip": "不占用 CH / ID / 造型灯 / 蜂鸣器；切换后毫秒级即时重配 CC2500 且断电自动保存至 Flash",
        "toggle": "菜单「Delay / 延时」：OFF = 原厂模式；非 OFF = 私有密钥模式",
        "on_state": "双 CC2500 同步字立即切换为 KEY^(ID&0x7F)，延时触发门控已屏蔽，立闪无延迟",
        "off_state": "立即恢复原厂同步字公式 50024/(ID+1)",
        "indicator": "菜单中 Delay 非 OFF 表示私有密钥已开启",
        "side_effect": "占用 Delay 延时引闪菜单项作为密钥开关（实际不延时）；其余无线/CH/ID/HSS/造型灯/蜂鸣器 100% 原厂",
        "persistence": "是（随原厂 Flash 磨损环 EEPROM 自动保存，恢复出厂自动复位为 OFF）",
    },
}

SPEC = ProIIStudioSpec(
    device_id="ad100proii",
    model="AD100Pro II",
    version="V1.07",
    file_size=357004,
    file_sha256="5dd2dd434e0ca531a57fd5ad397a9de1cf4e8acf2374aa6bfc5d7fed17c135dc",
    settings_addr=0x200009AC,
    id_off=0x12,
    mask_off=0x0A,
    cache_off=0x0B,
    rf_state_addr=0x200000B8,
    sync1=ProIISyncFn(
        label="RF1(Sub/外部模块)",
        fn_va=0x0800CEAC,
        strobe_va=0x08015520,
        write_reg_va=0x08015536,
        delay_va=0x0801516C,
        orig_hex="70b504464cf26836362008f033fb332008f030fb4ff47a75284608f051f9641cb6fbf4f4210a042008f02ffbe1b2052008f02bfb142008f043f9332008f01afb284608f03df93a2008f014fbbde87040342008f00fbb0000",
    ),
    sync2=ProIISyncFn(
        label="RF2(内置2.4G CC2500)",
        fn_va=0x08016BB4,
        strobe_va=0x0801FE5C,
        write_reg_va=0x0801FD7E,
        delay_va=0x0801FAD4,
        orig_hex="70b506464cf26834362009f04df9332009f04af94ff47a75284608f081ff761cb4fbf6f4210a042009f0cff8e1b2052009f0cbf8142008f073ff332009f034f9284608f06dff3a2009f02ef9bde87040342009f029b90000",
    ),
    poll_hook_va=0x08016558,
    poll_orig_4b=bytes.fromhex("a07cf97a"),
    poll_nop_va=None,
    poll_nop_orig_2b=None,
    poll_base_reg=7,
    poll_strb_va=0x08016566,
    mask_gates=(
        MaskGate(
            cbz_va=0x0800E99C,
            orig_2b=bytes.fromhex("18b1"),
            target_va=0x0800E9A6,
            desc="屏蔽 Delay(settings[+0x0A]) 延时触发门控：cbz -> b 0x0800E9A6（开启 KEY 后仍零延迟立闪）",
        ),
    ),
    power_note="AD100Pro II V1.07 原厂基准接入（双 CC2500 私有密钥 + 实时轮询 + Delay 零副作用开关）。",
    ext=None,
)

KEY_FLAG_ADDR = SPEC.settings_addr + SPEC.mask_off
KEY_FLAG_ON_VALUE = 1


def apply(data: bytes, key: int, options: dict | None = None) -> tuple[bytes, list[dict]]:
    return apply_spec(SPEC, DEVICE, data, key, options=options)


def verify(patched: bytes, key: int, options: dict | None = None) -> list[tuple[bool, str]]:
    return verify_spec(SPEC, DEVICE, patched, key, options=options)
