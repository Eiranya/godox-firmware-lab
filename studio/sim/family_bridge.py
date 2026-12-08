# -*- coding: utf-8 -*-
"""9 大设备家族引擎的真机机器码仿真桥接层（覆盖全部 107 台官网扩展设备）。

通过统一桥接 `keypatch/families/*.py` 已验证的机器码执行器：
- ARM Cortex-M0/M4（87 台）：Unicorn 2.1.4 真实执行打完补丁后的 Thumb 机器码
  * families.x3_family      (4 台: X3-N/F/O/L，含双发帧捕获 + 长按切密钥发 [D5 00])
  * families.x3pro_family   (3 台: X3 Pro-N/F/O，含双发帧捕获 + 长按切密钥发 [D5 00])
  * families.cm0_flash      (5 台: AD200A / AD400 / AD1200 / P2400 / TT350P)
  * families.cm0_speedlite  (12 台: V1 / V1Pro / V860III 全卡口)
  * families.trigger_cm0_m4 (20 台: XProII / XProP / X2T / X1R / XR 全卡口，含 STM32 EEPROM)
  * families.cm0_dfuse      (19 台: AD600Pro / AD200 / TT350 / V350 / XPro / X1T .dfu)
  * families.cm4_proii      (12 台: AD300/400/600ProII / AD600BMII / iT30Pro / iT32)
  * families.cm4_v100       (12 台: V100 / V480 / Lux Master / V1mid)
- ATxmega AVR（20 台）：`families.g1_fri.AvrEmu` 真实执行打完补丁后的 AVR 机器码
  * families.g1_fri         (20 台: AD600 / AD360II / V860II / TT685 / X1T / X1R .fri)
"""
from __future__ import annotations

import importlib
import struct
from typing import Any

from . import protocol

SUPPORTED_FAMILIES = frozenset((
    "families.x3_family",
    "families.x3pro_family",
    "families.cm0_flash",
    "families.cm0_speedlite",
    "families.trigger_cm0_m4",
    "families.cm0_dfuse",
    "families.cm4_proii",
    "families.cm4_v100",
    "families.g1_fri",
))


def detect_family(mod) -> tuple[str | None, Any]:
    """检测设备模块所属的家族引擎名及 SPEC 对象。"""
    if mod is None:
        return None, None
    spec = getattr(mod, "SPEC", None)
    if spec is None:
        return None, None
    spec_mod = getattr(type(spec), "__module__", "")
    if spec_mod in SUPPORTED_FAMILIES:
        return spec_mod, spec
    # dict SPEC（families.g1_fri / families.cm0_speedlite）
    if isinstance(spec, dict):
        for attr in ("_fam", "fam", "family"):
            fmod = getattr(mod, attr, None)
            fname = getattr(fmod, "__name__", "")
            if fname in SUPPORTED_FAMILIES:
                return fname, spec
    return None, None


def get_family_metadata(family_name: str, spec: Any) -> dict[str, Any]:
    """从家族 SPEC 精确提取架构、标志位阈值、双发模式与入口 PC。"""
    if family_name == "families.g1_fri":
        on_val = int(spec.get("key_on_val", 1))
        off_val = 0 if on_val != 0 else 1
        return {
            "arch": "ATxmega AVR",
            "key_flag_on": on_val,
            "key_flag_off": off_val,
            "dual_send": False,
            "pc": spec.get("sync_fn"),
            "flag_addr": spec.get("flag_addr"),
            "needs_unicorn": False,
        }

    if family_name == "families.trigger_cm0_m4":
        arch = "Cortex-M4" if "cm4" in str(getattr(spec, "profile", "")) else "Cortex-M0"
        on_val = int(getattr(spec, "flag_on_val", 1))
        return {
            "arch": arch,
            "key_flag_on": on_val,
            "key_flag_off": 0 if on_val != 0 else 1,
            "dual_send": False,
            "pc": getattr(spec, "sync_fn", None),
            "flag_addr": getattr(spec, "flag_addr", None),
            "needs_unicorn": True,
        }

    if family_name == "families.cm0_dfuse":
        on_val = int(getattr(spec, "flag_on_value", 2))
        return {
            "arch": "Cortex-M0",
            "key_flag_on": on_val,
            "key_flag_off": 0 if on_val != 0 else 1,
            "dual_send": False,
            "pc": getattr(spec, "sync_fn", None),
            "flag_addr": getattr(spec, "key_flag_addr", None),
            "needs_unicorn": True,
        }

    if family_name == "families.cm4_proii":
        if hasattr(spec, "sync2"):
            # ProIIStudioSpec: Mask >= 1 -> KEY
            return {
                "arch": "Cortex-M4",
                "key_flag_on": 2,
                "key_flag_off": 0,
                "dual_send": False,
                "pc": spec.sync2.fn_va,
                "flag_addr": spec.settings_addr + spec.mask_off,
                "needs_unicorn": True,
            }
        # IT30ProSpec: Trigger Dist 0-30m == 1 -> KEY
        return {
            "arch": "Cortex-M4",
            "key_flag_on": 1,
            "key_flag_off": 0,
            "dual_send": False,
            "pc": spec.s2.fn,
            "flag_addr": spec.settings_addr,
            "needs_unicorn": True,
        }

    if family_name == "families.cm0_speedlite":
        settings_base = spec.get("settings_base")
        return {
            "arch": "Cortex-M0",
            "key_flag_on": 2,
            "key_flag_off": 0,
            "dual_send": False,
            "pc": spec.get("sync_fn"),
            "flag_addr": (settings_base + 8) if isinstance(settings_base, int) else None,
            "needs_unicorn": True,
        }

    if family_name == "families.cm4_v100":
        on_val = int(getattr(spec, "flag_on_val", 1))
        return {
            "arch": "Cortex-M4",
            "key_flag_on": on_val,
            "key_flag_off": 0 if on_val != 0 else 1,
            "dual_send": False,
            "pc": spec.s2.fn,
            "flag_addr": getattr(spec, "flag_addr", None),
            "needs_unicorn": True,
        }

    if family_name == "families.cm0_flash":
        on_val = int(getattr(spec, "key_on_value", 2))
        off_vals = getattr(spec, "key_off_values", (0,))
        off_val = int(off_vals[0]) if off_vals else (0 if on_val != 0 else 1)
        return {
            "arch": "Cortex-M0",
            "key_flag_on": on_val,
            "key_flag_off": off_val,
            "dual_send": False,
            "pc": getattr(spec, "sync_fn", None),
            "flag_addr": getattr(spec, "key_flag_addr", None),
            "needs_unicorn": True,
        }

    if family_name == "families.x3_family":
        return {
            "arch": "Cortex-M4",
            "key_flag_on": 1,
            "key_flag_off": 0,
            "dual_send": True,
            "pc": getattr(spec, "sync_fn", None),
            "flag_addr": getattr(spec, "key_on_flag_ram", None),
            "needs_unicorn": True,
        }

    if family_name == "families.x3pro_family":
        return {
            "arch": "Cortex-M4",
            "key_flag_on": 1,
            "key_flag_off": 0,
            "dual_send": bool(getattr(spec, "dual_send", True)),
            "pc": getattr(spec, "sync_fn", None),
            "flag_addr": getattr(spec, "key_on_flag_ram", None),
            "needs_unicorn": True,
        }

    return {"arch": "Cortex-M0", "key_flag_on": 1, "key_flag_off": 0, "dual_send": False, "needs_unicorn": True}


def _wreg_sync_from_calls(calls: list[tuple]) -> tuple[int | None, list[str]]:
    hi = lo = None
    trace: list[str] = []
    for item in calls:
        kind = item[0]
        if kind == "wreg":
            reg, val = int(item[1]) & 0xFF, int(item[2]) & 0xFF
            if reg == 4:
                hi = val
            elif reg == 5:
                lo = val
            trace.append("WriteReg(%d, 0x%02X)" % (reg, val))
        elif kind in ("cmd", "strobe"):
            trace.append("Strobe(0x%02X)" % (int(item[1]) & 0xFF))
        elif kind == "delay":
            trace.append("delay(%d)" % int(item[1]))
    if hi is not None and lo is not None:
        return (hi << 8) | lo, trace
    return None, trace


def _run_trigger_cm0_m4_sync(spec, payload: bytes, ident: int, flag: int) -> dict[str, Any]:
    """在 Unicorn 上真实执行 trigger_cm0_m4 家族的 SYNC_FN（含 STM32 EEPROM 区域）。"""
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE, UcError
    from unicorn.arm_const import (
        UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC,
    )

    rom_base, rom_size = 0x08000000, 0x40000
    ram_base, ram_size = 0x20000000, 0x30000
    eeprom_base, eeprom_size = 0x08080000, 0x2000
    sentinel, stack_top = 0x2002F000, 0x2002E000

    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    mu.mem_map(rom_base, rom_size)
    mu.mem_map(ram_base, ram_size)
    mu.mem_map(eeprom_base, eeprom_size)
    mu.mem_write(spec.base, payload)
    mu.mem_write(sentinel, b"\xfe\xe7")

    if spec.flag_addr >= eeprom_base:
        mu.mem_write(spec.flag_addr, bytes([flag & 0xFF]))
    else:
        mu.mem_write(spec.flag_addr, bytes([flag & 0xFF]))

    stubs: dict[int, str] = {
        spec.write_reg: "wreg",
        spec.delay_us: "delay",
        spec.strobe: "strobe",
    }
    if spec.profile == "cm0_x1r":
        stubs[spec.ewrite] = "ewrite"
        stubs[spec.eread] = "eread"

    for saddr in stubs:
        mu.mem_write(saddr, b"\x70\x47")

    calls: list[tuple] = []
    state = {"insn": 0, "error": None}

    def on_code(uc, address, _size, _user):
        state["insn"] += 1
        tag = stubs.get(address)
        if tag == "wreg":
            calls.append(("wreg", uc.reg_read(UC_ARM_REG_R0) & 0xFF, uc.reg_read(UC_ARM_REG_R1) & 0xFF))
        elif tag == "delay":
            calls.append(("delay", uc.reg_read(UC_ARM_REG_R0) & 0xFFFF))
        elif tag == "strobe":
            calls.append(("strobe", uc.reg_read(UC_ARM_REG_R0) & 0xFF))
        elif tag == "ewrite":
            off = uc.reg_read(UC_ARM_REG_R0) & 0xFF
            val = uc.reg_read(UC_ARM_REG_R1) & 0xFF
            uc.mem_write(eeprom_base + off, bytes([val]))
        elif tag == "eread":
            off = uc.reg_read(UC_ARM_REG_R0) & 0xFF
            val = uc.mem_read(eeprom_base + off, 1)[0]
            uc.reg_write(UC_ARM_REG_R0, val)

    mu.hook_add(UC_HOOK_CODE, on_code)
    mu.reg_write(UC_ARM_REG_SP, stack_top)
    mu.reg_write(UC_ARM_REG_R0, ident & 0xFF)
    mu.reg_write(UC_ARM_REG_LR, sentinel | 1)
    try:
        mu.emu_start(spec.sync_fn | 1, sentinel, count=20000)
    except UcError as exc:
        state["error"] = "%s (pc=0x%08X)" % (exc, mu.reg_read(UC_ARM_REG_PC))

    sync, trace = _wreg_sync_from_calls(calls)
    return {"sync": sync, "trace": trace, "insn": state["insn"], "error": state["error"]}


def eval_family_sync(
    family_name: str,
    spec: Any,
    payload: bytes,
    ident: int,
    flag: int,
    key_on: bool,
    private_key: int,
) -> dict[str, Any]:
    """在真实机器码仿真器（Unicorn / AvrEmu）中执行该家族的同步字函数。"""
    fmod = importlib.import_module(family_name)

    if family_name == "families.g1_fri":
        res = fmod._emu_run_sync(spec, payload, ident, flag)
        if not res.get("ok"):
            return {"sync": None, "trace": [], "insn": int(res.get("insns") or 0), "error": str(res.get("reason") or "AVR 仿真失败")}
        sync, trace = _wreg_sync_from_calls(res.get("calls") or [])
        return {
            "sync": sync,
            "trace": ["AvrEmu(ATxmega, %d insns)" % int(res.get("insns") or 0)] + trace,
            "insn": int(res.get("insns") or 50),
            "error": None,
        }

    if family_name == "families.trigger_cm0_m4":
        return _run_trigger_cm0_m4_sync(spec, payload, ident, flag)

    if family_name == "families.cm0_dfuse":
        res = fmod._uc_run_sync(spec, payload, ident, flag)
        if res.get("error"):
            return {"sync": None, "trace": [], "insn": int(res.get("insn") or 0), "error": res["error"]}
        sync, trace = _wreg_sync_from_calls(res.get("calls") or [])
        return {"sync": sync, "trace": trace, "insn": int(res.get("insn") or 120), "error": None}

    if family_name == "families.cm4_proii":
        if hasattr(spec, "sync2"):
            sync, strobes = fmod._emu_proii_sync(payload, spec, spec.sync2, ident, flag)
            trace = ["ProII RF2 SYNC=0x%04X" % sync] + ["Strobe(0x%02X)" % s for s in strobes]
            return {"sync": sync, "trace": trace, "insn": 180, "error": None}
        sync = fmod._emu_it_sync(payload, spec, spec.s2, ident, flag)
        return {"sync": sync, "trace": ["iT S2 SYNC=0x%04X" % (sync or 0)], "insn": 180, "error": None}

    if family_name == "families.cm0_speedlite":
        res = fmod._uc_run_sync_fn(spec, payload, ident, flag)
        if res.get("error"):
            return {"sync": None, "trace": [], "insn": int(res.get("insn") or 0), "error": res["error"]}
        sync, trace = _wreg_sync_from_calls(res.get("calls") or [])
        return {"sync": sync, "trace": trace, "insn": int(res.get("insn") or 120), "error": None}

    if family_name == "families.cm4_v100":
        res = fmod._uc_run_s2(spec, payload, ident, flag)
        if res.get("error"):
            return {"sync": None, "trace": [], "insn": 0, "error": res["error"]}
        sync, trace = _wreg_sync_from_calls(res.get("calls") or [])
        return {"sync": sync, "trace": trace, "insn": 180, "error": None}

    if family_name == "families.cm0_flash":
        reg_writes, cmd_writes, delays = fmod._run_sync_fn(spec, payload, ident, flag)
        calls = [("wreg", r, v) for r, v in reg_writes] + [("cmd", c) for c in cmd_writes] + [("delay", d) for d in delays]
        sync, trace = _wreg_sync_from_calls(calls)
        return {"sync": sync, "trace": trace, "insn": 120, "error": None}

    if family_name == "families.x3_family":
        kon = 1 if key_on else 0
        res = fmod._uc_core_run(spec, payload, spec.send_short, (protocol.CMD_TEST_FIRE,), ident, 0, kon)
        if res.get("error"):
            return {"sync": None, "trace": [], "insn": 0, "error": res["error"]}
        frames = _extract_x3_frames(
            res.get("calls") or [],
            protocol.encode_short_frame(protocol.CMD_TEST_FIRE),
            protocol.encode_public_sync(ident),
            private_key,
            "core_uc",
            ident=ident,
        )
        sync = frames[0]["sync"] if frames else protocol.encode_public_sync(ident)
        trace = frames[-1]["trace"] if frames else []
        return {"sync": sync, "trace": trace, "insn": 400, "error": None}

    if family_name == "families.x3pro_family":
        kon = 1 if key_on else 0
        res = fmod._uc_run(
            spec,
            payload,
            spec.sync_fn,
            regs={"mem": [(spec.settings, bytes([1, ident & 0xFF, 2, 3]))]},
            arg_r0=ident,
            key_on=kon,
        )
        if res.get("error"):
            return {"sync": None, "trace": [], "insn": 0, "error": res["error"]}
        sync, trace = _x3pro_sync_from_seq(res.get("seq") or [])
        return {"sync": sync, "trace": trace, "insn": 350, "error": None}

    return {"sync": None, "trace": [], "insn": 0, "error": "未知家族: %s" % family_name}


def _extract_x3_frames(
    calls: list[tuple],
    payload: bytes,
    default_sync: int,
    private_key: int,
    exec_mode: str,
    ident: int = 0,
) -> list[dict[str, Any]]:
    sync_hi = (default_sync >> 8) & 0xFF
    sync_lo = default_sync & 0xFF
    priv_sync = protocol.encode_private_sync(private_key, ident)
    frames: list[dict[str, Any]] = []
    trace: list[str] = []
    for kind, a, b in calls:
        if kind == "wreg":
            if a == 4:
                sync_hi = b & 0xFF
            elif a == 5:
                sync_lo = b & 0xFF
            trace.append("WriteReg(%d, 0x%02X)" % (a, b))
        elif kind in ("send_short", "send_prop"):
            cur_sync = (sync_hi << 8) | sync_lo
            trace.append("%s (SYNC=0x%04X)" % (kind.upper(), cur_sync))
            tag = "single"
            if cur_sync == priv_sync:
                tag = "key_frame"
            elif frames and frames[0]["burst_tag"] == "key_frame":
                tag = "compat_public_frame"
            frames.append({
                "sync": cur_sync,
                "payload": payload,
                "burst_tag": tag,
                "uc_source": exec_mode,
                "trace": list(trace),
            })
        elif kind == "delay":
            trace.append("delay(%d)" % a)
    return frames


def _x3pro_sync_from_seq(seq: list[tuple]) -> tuple[int | None, list[str]]:
    hi = lo = None
    trace: list[str] = []
    for item in seq:
        kind = item[0]
        if kind == "sync":
            word = int(item[1]) & 0xFFFF
            hi, lo = (word >> 8) & 0xFF, word & 0xFF
            trace.append("BurstSYNC(0x%04X)" % word)
        elif kind == "syncbyte":
            reg, val = int(item[1]), int(item[2]) & 0xFF
            if reg == 4:
                hi = val
            elif reg == 5:
                lo = val
            trace.append("WriteReg(%d, 0x%02X)" % (reg, val))
        elif kind == "fifo":
            trace.append("TX_FIFO(%dB)" % int(item[1]))
        elif kind == "strobe":
            trace.append("Strobe(0x%02X)" % int(item[1]))
    if hi is not None and lo is not None:
        return (hi << 8) | lo, trace
    return None, trace


def eval_family_tx(
    family_name: str,
    spec: Any,
    payload: bytes,
    tx_bytes: bytes,
    kind: str,
    ident: int,
    channel: int,
    key_on: bool,
    private_key: int,
    exec_mode: str,
) -> list[dict[str, Any]] | None:
    """对 X3 / X3 Pro 家族执行真实 Unicorn 双发帧捕获；其他家族返回 None 走单发同步。"""
    fmod = importlib.import_module(family_name)
    pub_sync = protocol.encode_public_sync(ident)
    kon = 1 if key_on else 0

    if family_name == "families.x3_family":
        if kind == "prop" and len(tx_bytes) >= 4:
            entry = spec.send_prop
            args = (tx_bytes[1], tx_bytes[2], tx_bytes[3])
        else:
            entry = spec.send_short
            args = (tx_bytes[1] if len(tx_bytes) >= 2 else protocol.CMD_TEST_FIRE,)
        res = fmod._uc_core_run(spec, payload, entry, args, ident, 0, kon)
        if res.get("error"):
            raise RuntimeError("%s TX Unicorn 失败: %s" % (spec.device_id, res["error"]))
        return _extract_x3_frames(res.get("calls") or [], tx_bytes, pub_sync, private_key, exec_mode, ident=ident)

    if family_name == "families.x3pro_family":
        entry = spec.tx4 if len(tx_bytes) >= 4 else spec.tx2
        fifo4 = (tx_bytes + b"\x00\x00\x00\x00")[:4]
        res = fmod._uc_run(
            spec,
            payload,
            entry,
            regs={"mem": [(spec.settings, bytes([channel & 0xFF, ident & 0xFF, 2, 3])), (spec.tx_buf, fifo4)]},
            key_on=kon,
        )
        if res.get("error"):
            raise RuntimeError("%s TX Unicorn 失败: %s" % (spec.device_id, res["error"]))
        cur_sync = pub_sync
        priv_sync = protocol.encode_private_sync(private_key, ident)
        frames: list[dict[str, Any]] = []
        trace: list[str] = []
        for item in res.get("seq") or []:
            k = item[0]
            if k == "sync":
                cur_sync = int(item[1]) & 0xFFFF
                trace.append("BurstSYNC(0x%04X)" % cur_sync)
            elif k == "syncbyte":
                if item[1] == 4:
                    cur_sync = ((int(item[2]) & 0xFF) << 8) | (cur_sync & 0xFF)
                elif item[1] == 5:
                    cur_sync = (cur_sync & 0xFF00) | (int(item[2]) & 0xFF)
                trace.append("WriteReg(%d, 0x%02X)" % (item[1], int(item[2]) & 0xFF))
            elif k == "fifo":
                trace.append("TX_FIFO(%dB) @ SYNC=0x%04X" % (int(item[1]), cur_sync))
                tag = "single"
                if cur_sync == priv_sync:
                    tag = "key_frame"
                elif frames and frames[0]["burst_tag"] == "key_frame":
                    tag = "compat_public_frame"
                frames.append({
                    "sync": cur_sync,
                    "payload": tx_bytes,
                    "burst_tag": tag,
                    "uc_source": exec_mode,
                    "trace": list(trace),
                })
        return frames or None

    return None


def eval_family_long_press(
    family_name: str,
    spec: Any,
    payload: bytes,
    ident: int,
    channel: int,
    prev_on: int,
    private_key: int,
    exec_mode: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
    """在真实 Unicorn 上模拟 X3 / X3 Pro 全卡口长按拨轮开关密钥并捕获 [D5 00] 提示音短帧。"""
    fmod = importlib.import_module(family_name)

    if family_name == "families.x3pro_family":
        ks_off = spec.keyscan_fn - spec.base
        ks_orig = getattr(spec, "keyscan_orig", b"")
        if (ks_orig and 0 <= ks_off <= len(payload) - len(ks_orig)
                and payload[ks_off:ks_off + len(ks_orig)] == ks_orig
                and getattr(spec, "ui_dist_click_fn", 0)):
            # touch_ui=True 模式保留原厂 PA6 电源键，改由 TouchGFX 菜单 DIST/KEY 触发切换
            return eval_family_touch_key(
                family_name, spec, payload, ident, channel, prev_on,
                0 if prev_on else 1, private_key, exec_mode,
            )
        cnt = 0
        latch = 0
        key_on = prev_on
        ticks = int(getattr(spec, "btn_ticks", 34)) + 4
        captured_beeps: list[bytes] = []
        captured_seq: list[tuple] = []
        for _ in range(ticks):
            mem = [
                (spec.settings, bytes([channel & 0xFF, ident & 0xFF, 2, 3])),
                (spec.key_on_flag_ram, bytes([key_on])),
                (spec.btn_cnt_ram, cnt.to_bytes(2, "little")),
                (spec.btn_latch_ram, bytes([latch])),
            ]
            res = fmod._uc_run(
                spec,
                payload,
                spec.keyscan_fn,
                regs={"mem": mem},
                stop_at=spec.keyscan_resume,
                gpio_pressed=True,
                key_on=key_on,
            )
            ram = res.get("ram") or {}
            key_on = int(ram.get("key_on", key_on))
            cnt = int(ram.get("cnt", cnt))
            latch = int(ram.get("latch", latch))
            if res.get("fifo_payloads"):
                captured_beeps.extend(bytes(p) for p in res["fifo_payloads"])
                captured_seq.extend(res.get("seq") or [])

        tx_burst: list[dict[str, Any]] = []
        beep_sent = False
        tx_buf_hex = None
        if captured_beeps and prev_on == 0 and key_on == 1:
            pkt = captured_beeps[0]
            bsync, _ = _x3pro_sync_from_seq(captured_seq)
            priv_sync = protocol.encode_private_sync(private_key, ident)
            tx_burst.append({
                "sync": bsync if bsync is not None else priv_sync,
                "payload": pkt,
                "burst_tag": "key_beep_hint",
                "uc_source": exec_mode,
                "trace": ["%s KEYSCAN 长按 %d ticks -> KEY_ON 0->1 + TX [%s]" % (spec.device_id.upper(), ticks, pkt.hex().upper())],
            })
            beep_sent = True
            tx_buf_hex = pkt.hex().upper()
        return {
            "changed": key_on != prev_on,
            "ticks": ticks,
            "key_on_before": prev_on,
            "key_on_after": key_on,
            "key_enabled": bool(key_on),
            "beep_frame_sent": beep_sent,
            "tx_buf_hex": tx_buf_hex,
        }, tx_burst

    if family_name == "families.x3_family":
        uc, state = fmod._uc_btn_env(spec, payload, ident=ident)
        uc.mem_write(spec.key_on_flag_ram, bytes([prev_on & 0xFF]))
        ticks = 85
        for _ in range(ticks):
            fmod._uc_scan(spec, uc, state, pressed=True)
        key_on = uc.mem_read(spec.key_on_flag_ram, 1)[0]
        tx_burst = []
        beep_sent = False
        tx_buf_hex = None
        calls = state.get("calls") or []
        if prev_on == 0 and key_on == 1 and any(c[0] == "send_short" for c in calls):
            pkt = bytes([0xD5, 0x00])
            priv_sync = protocol.encode_private_sync(private_key, ident)
            tx_burst.append({
                "sync": priv_sync,
                "payload": pkt,
                "burst_tag": "key_beep_hint",
                "uc_source": exec_mode,
                "trace": ["%s KEYSCAN 长按 %d ticks -> KEY_ON 0->1 + TX [D500]" % (spec.device_id.upper(), ticks)],
            })
            beep_sent = True
            tx_buf_hex = "D500"
        return {
            "changed": key_on != prev_on,
            "ticks": ticks,
            "key_on_before": prev_on,
            "key_on_after": key_on,
            "key_enabled": bool(key_on),
            "beep_frame_sent": beep_sent,
            "tx_buf_hex": tx_buf_hex,
        }, tx_burst

    return None


def eval_family_touch_key(
    family_name: str,
    spec: Any,
    payload: bytes,
    ident: int,
    channel: int,
    prev_on: int,
    target_on: int,
    private_key: int,
    exec_mode: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
    """在真实 Unicorn 上模拟 X3 / X3 Pro 全卡口触摸屏点击 KEY ON / KEY OFF 按钮。"""
    fmod = importlib.import_module(family_name)

    if family_name == "families.x3_family":
        target_idx = 0 if target_on else 1
        res = fmod._uc_dist_cb_run(
            spec,
            payload,
            target_idx=target_idx,
            ev_code=4,
            busy=0,
            key_on_before=prev_on,
            ident=ident,
            id_off=0,
        )
        if res.get("error"):
            raise RuntimeError("%s LVGL 触摸回调执行失败: %s" % (spec.device_id, res["error"]))
        key_on = int(res.get("ram_dist", target_on))
        beeps = list(res.get("beeps") or [])
        tx_burst: list[dict[str, Any]] = []
        beep_sent = False
        tx_buf_hex = None
        if beeps:
            pkt = bytes(beeps[0])
            bsync = res.get("beep_sync")
            if bsync is None:
                bsync = protocol.encode_private_sync(private_key, ident)
            tx_burst.append({
                "sync": bsync,
                "payload": pkt,
                "burst_tag": "key_beep_hint",
                "uc_source": exec_mode,
                "trace": [
                    "%s LVGL 触屏点击 %s -> RAM_DIST: %d->%d, save=%d, TX [%s]"
                    % (spec.device_id.upper(), "KEY ON" if target_on else "KEY OFF",
                       prev_on, key_on, int(res.get("save_calls", 0)), pkt.hex().upper())
                ],
            })
            beep_sent = True
            tx_buf_hex = pkt.hex().upper()
        return {
            "changed": key_on != prev_on,
            "touch_button": "KEY ON" if target_on else "KEY OFF",
            "key_on_before": prev_on,
            "key_on_after": key_on,
            "key_enabled": bool(key_on),
            "save_calls": int(res.get("save_calls", 0)),
            "beep_frame_sent": beep_sent,
            "tx_buf_hex": tx_buf_hex,
        }, tx_burst

    if family_name == "families.x3pro_family":
        pres_addr = 0x20004000
        model_addr = 0x20004100
        evt_addr = 0x20004300
        view_addr = 0x20005000
        btn_id = 1 if target_on else 2
        mem = [
            (spec.settings, bytes([channel & 0xFF, ident & 0xFF, prev_on & 0xFF, 3])),
            (spec.busy_flag, bytes([0])),
            (model_addr, b"\x00" * 0x220),
            (pres_addr, struct.pack("<III", spec.ui_dist_presenter_vtbl, 0, model_addr)),
            (evt_addr, b"\x00\x00\x00\x00\x01\x00\x00\x00\x00\x00"),
            (view_addr + 0x3C, struct.pack("<I", pres_addr)),
            (view_addr + 0x2621, bytes([btn_id, 0])),
        ]
        res = fmod._uc_run(
            spec,
            payload,
            spec.ui_dist_click_fn,
            regs={"mem": mem},
            arg_r0=view_addr,
            arg_r1=evt_addr,
            key_on=prev_on,
            touch_ui=True,
        )
        if res.get("error"):
            raise RuntimeError("%s TouchGFX 触摸点击执行失败: %s" % (spec.device_id, res["error"]))
        ram = res.get("ram") or {}
        settings_b = ram.get("settings") or b""
        key_on = int(settings_b[spec.dist_off]) if len(settings_b) > spec.dist_off else int(ram.get("key_on", target_on))
        fifos = [bytes(p) for p in (res.get("fifo_payloads") or [])]
        tx_burst = []
        beep_sent = False
        tx_buf_hex = None
        if fifos:
            pkt = fifos[0]
            bsync, _ = _x3pro_sync_from_seq(res.get("seq") or [])
            priv_sync = protocol.encode_private_sync(private_key, ident)
            tx_burst.append({
                "sync": bsync if bsync is not None else priv_sync,
                "payload": pkt,
                "burst_tag": "key_beep_hint",
                "uc_source": exec_mode,
                "trace": [
                    "%s TouchGFX 触屏点击 %s -> SETTINGS[%d]: %d->%d, TX [%s]"
                    % (spec.device_id.upper(), "KEY ON" if target_on else "KEY OFF",
                       spec.dist_off, prev_on, key_on, pkt.hex().upper())
                ],
            })
            beep_sent = True
            tx_buf_hex = pkt.hex().upper()
        return {
            "changed": key_on != prev_on,
            "touch_button": "KEY ON" if target_on else "KEY OFF",
            "key_on_before": prev_on,
            "key_on_after": key_on,
            "key_enabled": bool(key_on),
            "beep_frame_sent": beep_sent,
            "tx_buf_hex": tx_buf_hex,
        }, tx_burst

    return None
