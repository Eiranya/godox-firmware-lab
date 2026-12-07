# -*- coding: utf-8 -*-
"""Godox G1 / G2 / G3 自动硬件型号匹配与统一配置映射引擎。

职责：
1. `map_unified_options(device_meta, unified_cfg)`：
   将用户一次配置好的「影棚统一刷机选项」（抗重放 / 独立触摸 KEY / 常亮灯增强 / 功率扩展 / TX_ID）
   自动安全映射到任意一款神牛闪光灯/引闪器的具体 `DEVICE["options"]` 选项字典中，不传该机型不支持的项。
2. `match_connected_device(usb_dev, catalog_rows, queue_ids, done_ids)`：
   综合硬件自报信息（G3 V2.0 device_id / USB ProductString / G1 芯片 PID / G2 Flash 布局）与用户
   勾选的「待刷设备队列」，输出确定性的分级匹配结论与防误刷安全标志 `auto_flash_safe`：
   - `hardware_exact` : 硬件自身上报精确唯一型号（如 G3 V2.0 `iT30ProC`），可全自动安全直刷；
   - `queue_exact`    : 待刷队列中匹配该物理协议/芯片 PID 的未刷设备仅剩 1 台，可全自动安全直刷；
   - `queue_ambiguous`: 待刷队列中有多台同协议且硬件不可区分的设备（如多台 G3 Legacy），
                        严格禁止瞎猜，返回精准候选列表供用户点一下确认；
   - `protocol_only`  : 未配置队列或队列已无匹配项，仅按协议/芯片收窄全部机型候选。
"""
from __future__ import annotations

import os
import re
from typing import Any

from flasher.firmware_probe import G1_ARCH_MAP, inspect_firmware

# 通用的、不含具体机型信息的 USB 描述符字符串（黑名单，避免误匹配）
_GENERIC_USB_STRINGS = {
    "",
    "godox",
    "godox_iap",
    "godox iap",
    "hid iap interface",
    "godox hid",
    "godox g3",
    "godox g3 hid",
    "stm32 bootloader",
    "stm device in dfu mode",
    "usb input device",
    "hid-compliant vendor-defined device",
    "atxmega128b1",
    "atxmega128a1u",
}


def _norm_token(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def infer_catalog_protocol(row: dict[str, Any]) -> str:
    """从 Studio 设备目录条目推算该机型所属刷机协议（G1 / G2 / G3）。"""
    fw = row.get("firmware") or {}
    img = str(fw.get("path") or row.get("image") or row.get("out_name") or "").lower()
    if img.endswith(".fri"):
        return "G1"
    if img.endswith(".dfu"):
        return "G2"
    return "G3"


def infer_catalog_g1_pid(row: dict[str, Any], repo_root: str = "") -> int | None:
    """若该机型为 G1 且本地原厂 .fri 可读，解析其精确目标芯片 PID（0x2FEA 或 0x2FED）。"""
    if infer_catalog_protocol(row) != "G1":
        return None
    fw = row.get("firmware") or {}
    path_abs = fw.get("path_abs") or ""
    if not path_abs and repo_root and fw.get("path"):
        path_abs = os.path.join(repo_root, fw["path"])
    if path_abs and os.path.isfile(path_abs):
        try:
            info = inspect_firmware(path_abs)
            if info.valid and info.expected_pid is not None:
                return info.expected_pid
        except Exception:
            pass
    return None


def map_unified_options(
    device_meta: dict[str, Any],
    unified_cfg: dict[str, Any] | None,
) -> dict[str, Any]:
    """将统一刷机配置自动映射为目标机型支持的 options 字典。

    unified_cfg 支持字段：
    - `min_power`   (str,  默认 "1024") -> "stock" | "512" | "1024" | "8192"
    - `max_power`   (str,  默认 "1.1")  -> "stock" | "1.1" | "1.3"
    - `anti_replay` (bool, 默认 True)   -> anti_replay
    - `touch_ui`    (bool, 默认 True)   -> touch_ui / ui_redesign
    - `led_suite`   (bool, 默认 True)   -> led_mgr / led_prog / led_flash_mode
    - `usb_trigger` (bool, 默认 True)   -> usb_trigger
    - `tx_id`       (str,  默认 "0")    -> tx_id
    - `power_ext`   (bool, 向后兼容旧字段，仅当未显式传 min_power/max_power 时生效)
    """
    if not isinstance(unified_cfg, dict) or not unified_cfg:
        return {}
    specs = device_meta.get("options") or []
    if not isinstance(specs, list) or not specs:
        return {}

    mapped: dict[str, Any] = {}
    ar_on = bool(unified_cfg.get("anti_replay", True))
    touch_on = bool(unified_cfg.get("touch_ui", True))
    led_on = bool(unified_cfg.get("led_suite", True))
    usb_trig_on = bool(unified_cfg.get("usb_trigger", True))
    tx_id = str(unified_cfg.get("tx_id", "0")).strip()

    legacy_pwr = unified_cfg.get("power_ext", True)
    min_pwr = str(unified_cfg.get("min_power") or ("1024" if legacy_pwr else "stock")).strip().lower()
    if min_pwr not in ("stock", "512", "1024", "2048", "4096", "8192"):
        min_pwr = "1024"
    max_pwr = str(unified_cfg.get("max_power") or ("1.1" if legacy_pwr else "stock")).strip().lower()
    if max_pwr not in ("stock", "1.1", "1.3"):
        max_pwr = "1.1"

    for opt in specs:
        if not isinstance(opt, dict):
            continue
        oid = str(opt.get("id") or "")
        otype = str(opt.get("type") or "").lower()
        choices_raw = opt.get("choices") or []
        is_enum = otype == "enum" or bool(choices_raw)
        is_bool = (not is_enum) and (
            otype in ("bool", "boolean") or (not otype and isinstance(opt.get("default"), bool))
        )
        if not oid:
            continue

        if oid == "anti_replay" and is_bool:
            mapped[oid] = ar_on
        elif oid in ("touch_ui", "ui_redesign") and is_bool:
            mapped[oid] = touch_on
        elif oid in ("led_mgr", "led_prog", "led_flash_mode") and is_bool:
            mapped[oid] = led_on
        elif oid == "usb_trigger" and is_bool:
            mapped[oid] = usb_trig_on
        elif oid == "min_power" and is_enum:
            choices = {
                str(c.get("value") if isinstance(c, dict) else c)
                for c in choices_raw
            }
            want_min = "256" if min_pwr == "stock" else min_pwr
            if want_min in choices:
                mapped[oid] = want_min
        elif oid == "unlock_8192" and is_bool:
            mapped[oid] = min_pwr in ("2048", "4096", "8192")
        elif oid == "unlock_1024" and is_bool:
            mapped[oid] = min_pwr in ("1024", "2048", "4096", "8192")
        elif oid == "unlock_512" and is_bool:
            if min_pwr == "stock":
                mapped[oid] = False
            elif min_pwr == "512":
                mapped[oid] = True
            else:
                # 选 1/1024 及更低档时，保留该机型 unlock_512 的原默认语义（如 AD100/AD200 默认 True，兼容型默认 False）
                mapped[oid] = bool(opt.get("default", False))
        elif oid == "overdrive_11" and is_bool:
            mapped[oid] = max_pwr in ("1.1", "1.3")
        elif oid == "overdrive_level" and is_enum:
            choices = {
                str(c.get("value") if isinstance(c, dict) else c)
                for c in choices_raw
            }
            if max_pwr == "stock" and "off" in choices:
                mapped[oid] = "off"
            else:
                want_lv = "1.3" if max_pwr == "1.3" else "1.1"
                if want_lv in choices:
                    mapped[oid] = want_lv
        elif oid == "tx_id" and is_enum:
            choices = {
                str(c.get("value") if isinstance(c, dict) else c)
                for c in choices_raw
            }
            if tx_id in choices:
                mapped[oid] = tx_id
    return mapped


def _exact_match_by_hardware_name(
    hw_name: str,
    catalog_rows: list[dict[str, Any]],
    protocol: str,
) -> list[dict[str, Any]]:
    """按硬件上报的型号字符串（如 G3 V2.0 `iT30ProC`）精确查找目录中的设备。"""
    clean = (hw_name or "").strip()
    if not clean or clean.lower() in _GENERIC_USB_STRINGS:
        return []
    needle = _norm_token(clean)
    if len(needle) < 2:
        return []

    exact_hits: list[dict[str, Any]] = []
    substr_hits: list[dict[str, Any]] = []
    for row in catalog_rows:
        if infer_catalog_protocol(row) != protocol:
            continue
        rid = _norm_token(row.get("id") or "")
        rmodel = _norm_token(row.get("model") or "")
        rname = _norm_token((row.get("name") or "").replace("Godox", ""))
        fw_path = _norm_token(os.path.basename(str((row.get("firmware") or {}).get("path") or "")))
        if needle in (rid, rmodel, rname):
            exact_hits.append(row)
        elif needle and (needle in fw_path or (rmodel and rmodel == needle)):
            substr_hits.append(row)

    if len(exact_hits) == 1:
        return exact_hits
    if len(exact_hits) > 1:
        return exact_hits
    if len(substr_hits) == 1:
        return substr_hits
    return []


def match_connected_device(
    usb_dev: dict[str, Any],
    catalog_rows: list[dict[str, Any]],
    *,
    queue_ids: list[str] | None = None,
    done_ids: list[str] | None = None,
    repo_root: str = "",
) -> dict[str, Any]:
    """对单台已连接 USB 设备执行分级自动型号匹配与防误刷评估。"""
    proto = str(usb_dev.get("protocol") or "").upper()
    vid = int(usb_dev.get("vid_int") or 0)
    pid = int(usb_dev.get("pid_int") or 0)
    g3_v2 = bool(usb_dev.get("g3_v2", False))
    g3_dev_id = str(usb_dev.get("g3_device_id") or "").strip()
    prod_str = str(usb_dev.get("product_string") or "").strip()
    driver_ready = str(usb_dev.get("driver_status") or "ready") == "ready"

    by_id = {str(r["id"]): r for r in catalog_rows if r.get("id")}
    done_set = {str(x) for x in (done_ids or [])}
    pending_queue = [
        by_id[did]
        for did in (queue_ids or [])
        if did in by_id and did not in done_set
    ]

    # 1. 层级 1：硬件直接上报精确型号（G3 V2.0 A1 device_id 或专属 USB ProductString）
    hw_probe_str = g3_dev_id or prod_str
    if hw_probe_str:
        hw_hits = _exact_match_by_hardware_name(hw_probe_str, catalog_rows, proto)
        if len(hw_hits) == 1:
            hit = hw_hits[0]
            hid = str(hit["id"])
            return {
                "confidence": "hardware_exact",
                "auto_flash_safe": driver_ready,
                "matched_device_id": hid,
                "matched_model": hit.get("model") or hit.get("name") or hid,
                "in_queue": hid in (queue_ids or []),
                "already_done": hid in done_set,
                "reason": f"硬件直报型号 '{hw_probe_str}' → 精确识别为 {hit.get('model') or hid}",
                "candidates": [hid],
            }

    # 2. 按协议（+ G1 精确芯片 PID）筛出匹配物理特征的设备集合
    def _matches_hw(row: dict[str, Any]) -> bool:
        if infer_catalog_protocol(row) != proto:
            return False
        if proto == "G1" and pid in (0x2FEA, 0x2FED):
            exp_pid = infer_catalog_g1_pid(row, repo_root=repo_root)
            if exp_pid is not None and exp_pid != pid:
                return False
        return True

    q_hits = [r for r in pending_queue if _matches_hw(r)]
    if len(q_hits) == 1:
        hit = q_hits[0]
        hid = str(hit["id"])
        mcu_note = f" (PID 0x{pid:04X})" if proto == "G1" else ""
        return {
            "confidence": "queue_exact",
            "auto_flash_safe": driver_ready,
            "matched_device_id": hid,
            "matched_model": hit.get("model") or hit.get("name") or hid,
            "in_queue": True,
            "already_done": False,
            "reason": f"检测到 {proto}{mcu_note} 设备，待刷队列中唯一匹配：{hit.get('model') or hid}",
            "candidates": [hid],
        }

    if len(q_hits) > 1:
        names = " / ".join(str(r.get("model") or r["id"]) for r in q_hits[:4])
        return {
            "confidence": "queue_ambiguous",
            "auto_flash_safe": False,
            "matched_device_id": None,
            "matched_model": "",
            "in_queue": True,
            "already_done": False,
            "reason": f"检测到 {proto} 设备（底层协议不上报型号），待刷队列仍有 {len(q_hits)} 台同代设备：{names}，请点选确认防误刷",
            "candidates": [str(r["id"]) for r in q_hits],
        }

    # 3. 队列中无待刷匹配项：给出同协议/同芯片候选
    all_proto = [r for r in catalog_rows if _matches_hw(r)]
    if queue_ids:
        reason = f"检测到 {proto} 设备，但当前待刷队列中已无未刷的 {proto} 机型（可勾选新设备或重置队列）"
    else:
        reason = f"检测到 {proto} 设备（0x{vid:04X}:0x{pid:04X}），请将对应机型加入右侧待刷队列或直接选择"
    return {
        "confidence": "protocol_only" if all_proto else "none",
        "auto_flash_safe": False,
        "matched_device_id": None,
        "matched_model": "",
        "in_queue": False,
        "already_done": False,
        "reason": reason,
        "candidates": [str(r["id"]) for r in all_proto[:24]],
    }
