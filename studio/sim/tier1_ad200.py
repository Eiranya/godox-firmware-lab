# -*- coding: utf-8 -*-
"""Tier-1 全机 Unicorn 模拟器：Godox AD200 Pro (STM32F0 / Cortex-M0)。

严格使用 importlib.util.spec_from_file_location 在私有包命名空间 `_godox_sim_ad200.*`
加载 devices/ad200pro/sim/{firmware,device,tracer,cc2500,peripherals,machine}.py，
绝不向 sys.modules 写入裸名 'cc2500' / 'machine' / 'sim'。

真实硬件能力：
- 全机 Unicorn Cortex-M0 启动（支持原厂固件与内存补丁固件无缝切换）
- 实时读取 RAM 0x20000408 16 字节段码 LCD 缓冲（4 COM × 32 SEG = 128 段，对应固件 0x0800CCAC）
  并输出原始 16B hex/bytes、4×32 段码矩阵、结构化译码与 PNG 预览
- 实时写入 RAM 0x2000041F (F8 开关) 与 0x2000041E (ID)，在真机 Unicorn 上调用 0x0800B9AC
  通过 bit-bang SPI 真实更新虚拟 CC2500 寄存器 0x04(SYNC1) / 0x05(SYNC0)
- 真实 CC2500 RX 注入与高压电容充放电/闪光响应
"""
from __future__ import annotations

import importlib.util
import json
import os
import struct
import sys
import threading
import types
from typing import Any

from . import protocol
from .firmware_store import FirmwareStore, REPO_ROOT
from .tier3_model import BaseSimNode, encode_rgb_png, get_group_color

_AD200_SIM_DIR = os.path.join(REPO_ROOT, "devices", "ad200pro", "sim")
_AD200_SYMBOLS = os.path.join(REPO_ROOT, "devices", "ad200pro", "analysis", "symbols.json")
_PKG_NAME = "_godox_sim_ad200"
_MOD_LOCK = threading.Lock()
_LOADED: dict[str, Any] = {}

# AD200 Pro 固件地址常量
ADDR_SYNC_FUNC = 0x0800B9AC
ADDR_SEG_BUF = 0x20000408       # 16 字节段码缓冲 (32 SEG × 4 COM = 128 段)
ADDR_SETTINGS = 0x20000418      # 8 字节原厂设置区 + 扩展区
ADDR_ID_RAM = 0x2000041E        # settings[6] = ID
ADDR_F8_FLAG = 0x2000041F       # settings[7] = 原厂 F8 稳定色温 (COLOR)
ADDR_KEY_FLAG = 0x20000420      # settings[8] = 独立新增 F9 KEY 密钥开关 (1=ON, 0=OFF)
ADDR_DISP_DIV = 0x2000011C      # display_task 分频计数器 (满 10 刷新段码)
ADDR_MAIN_WAKE = 0x200001CF     # TIM14 唤醒主循环标志
ADDR_SENTINEL = 0x0800F900      # Flash 空闲区返回哨兵 (b .)


def _load_isolated_modules() -> dict[str, Any]:
    """把 devices/ad200pro/sim 隔离加载到 _godox_sim_ad200.*。"""
    with _MOD_LOCK:
        if "machine" in _LOADED:
            return _LOADED
        if _PKG_NAME not in sys.modules:
            pkg = types.ModuleType(_PKG_NAME)
            pkg.__path__ = [_AD200_SIM_DIR]
            sys.modules[_PKG_NAME] = pkg
        for mod_name in ("firmware", "device", "tracer", "cc2500", "peripherals", "machine"):
            full = "%s.%s" % (_PKG_NAME, mod_name)
            path = os.path.join(_AD200_SIM_DIR, mod_name + ".py")
            spec = importlib.util.spec_from_file_location(full, path)
            if spec is None or spec.loader is None:
                raise ImportError("无法加载 %s" % path)
            mod = importlib.util.module_from_spec(spec)
            sys.modules[full] = mod
            spec.loader.exec_module(mod)
            _LOADED[mod_name] = mod
        return _LOADED


class _MemoryAD200Firmware:
    """与 devices/ad200pro/sim/firmware.py 的 Firmware 接口完全一致的内存镜像封装。"""

    def __init__(self, rom_bytes: bytes, fw_mod):
        self.path = "<memory:ad200>"
        self.data = bytes(rom_bytes)
        self.base = fw_mod.BASE
        self.size = len(self.data)
        self.image = bytearray(b"\xff" * fw_mod.FLASH_SIZE)
        off = self.base - fw_mod.FLASH_BASE
        self.image[off:off + self.size] = self.data
        self.vector_table = struct.unpack_from("<48I", self.data, 0)
        self.reset_sp = self.vector_table[0]
        self.reset_pc = self.vector_table[1] & ~1
        self.symbols: dict[int, str] = {}
        self.vector_names: list[str] = []
        self._load_symbols()

    def _load_symbols(self):
        if os.path.isfile(_AD200_SYMBOLS):
            try:
                with open(_AD200_SYMBOLS, "r", encoding="utf-8") as fh:
                    d = json.load(fh)
            except Exception:  # noqa: BLE001
                d = {}
            for k, v in d.get("symbols", {}).items():
                try:
                    self.symbols[int(k, 16)] = v
                except ValueError:
                    pass
            for v in d.get("vectors", []):
                self.vector_names.append(v.get("name") or "")
        # 当离线分析符号表未随仓库分发时，保留最小忙等延时入口供模拟器 fast_delays 跳过
        for addr, name in (
            (0x0800C768, "delay_us_1"),
            (0x0800C798, "delay_us_2"),
            (0x0800C7C8, "rcc_delay_short"),
            (0x0800C808, "delay_ms"),
            (0x0800C828, "delay_us_3"),
        ):
            self.symbols.setdefault(addr, name)

    def name(self, addr):
        if addr in self.symbols:
            return self.symbols[addr]
        best = None
        for a in self.symbols:
            if a <= addr and (best is None or a > best):
                best = a
        if best is not None and addr - best < 0x400:
            return "%s+0x%x" % (self.symbols[best], addr - best)
        return None

    def label(self, addr):
        n = self.name(addr)
        return "%s (0x%08x)" % (n, addr) if n else "0x%08x" % addr

    def word(self, addr):
        off = addr - self.base
        if 0 <= off <= self.size - 4:
            return struct.unpack_from("<I", self.data, off)[0]
        return None


def _make_memory_machine(rom_bytes: bytes):
    mods = _load_isolated_modules()
    fw_mod = mods["firmware"]
    mach_mod = mods["machine"]

    class _MemAD200Machine(mach_mod.Machine):
        def __init__(self, blob: bytes):
            self._mem_fw = _MemoryAD200Firmware(blob, fw_mod)
            # 绕过原 __init__ 从磁盘读默认 bin：临时替换 fw_mod.Firmware
            self.fw = self._mem_fw
            self.device = mods["device"].Device()
            self.device.cap_voltage = 330.0
            self.tracer = mods["tracer"].Tracer()
            self.rf = mods["cc2500"].CC2500(self.tracer)
            self._sck_prev = 1
            self._csn = 1
            from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS
            from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_MODE_MCLASS
            self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
            self._map_memory()
            self.bus = mods["peripherals"].PeripheralBus(
                self, mach_mod._Mem(self.uc), self.device, self.tracer
            )
            self.md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
            self.md.detail = False
            self.md.skipdata = True
            self.insn_count = 0
            self.cycle_count = 0
            self.state = "paused"
            self.stop_reason = None
            self.systick_insn_per_ms = 2000
            self.exc_active = False
            self.systick_pending = False
            self.handler_exc = None
            self.breakpoints = set()
            self.watchpoints = {}
            self._code_hook = None
            self._last_pc = None
            self.max_slice_rate = 4000
            self.fast_delays = True
            self._install_hooks()
            self.reset()

    return _MemAD200Machine(rom_bytes)


def decode_segment_buffer(seg_bytes: bytes) -> dict[str, Any]:
    """按 AD200 Pro 固件 0x0800CCAC 真实位映射解码 16 字节段码缓冲。

    固件 0x0800CCAC(r0=com 0..3, r1=seg 0..31):
        byte_idx = seg >> 1
        bit_mask = (0x80 >> com) >> ((seg & 1) * 4)
        RAM[0x20000408 + byte_idx] |= bit_mask
    """
    buf = (bytes(seg_bytes) + bytes(16))[:16]
    matrix: list[list[int]] = [[0] * 32 for _ in range(4)]
    lit_count = 0
    active_segs: list[dict[str, int]] = []
    for seg in range(32):
        bval = buf[seg >> 1]
        nibble_shift = (seg & 1) * 4
        for com in range(4):
            mask = (0x80 >> com) >> nibble_shift
            if bval & mask:
                matrix[com][seg] = 1
                lit_count += 1
                active_segs.append({"com": com, "seg": seg})
    return {
        "addr": "0x%08X" % ADDR_SEG_BUF,
        "size": 16,
        "raw_hex": buf.hex().upper(),
        "raw_bytes": list(buf),
        "nonzero_bytes": sum(1 for b in buf if b),
        "lit_segments": lit_count,
        "total_segments": 128,
        "matrix_4x32": matrix,
        "active_segments": active_segs,
    }


class AD200Tier1Node(BaseSimNode):
    """AD200 Pro 真机 Unicorn 模拟器节点。"""

    tier = 1
    exec_mode = "unicorn_full"
    sync_source = "unicorn_cc2500"

    def __init__(self, node_id: str, store: FirmwareStore, **kwargs):
        super().__init__(node_id, "ad200", store, **kwargs)
        mod = store.get_module("ad200")
        self._key_flag_addr: int = int(getattr(mod, "KEY_FLAG_ADDR", ADDR_KEY_FLAG))
        self._machine = None
        self._fw_bytes: bytes = b""
        self._fw_meta: dict[str, Any] = {}
        self._boot_machine()

    def _boot_machine(self) -> None:
        img, meta = self.store.get_image(
            "ad200",
            firmware_mode=self.firmware_mode,
            key=self.key,
            options=self.options,
        )
        if img is None:
            raise RuntimeError("AD200 Pro 原厂固件未就位")
        self._fw_bytes = img
        self._fw_meta = meta
        m = _make_memory_machine(img)
        # 跑完启动初始化到达主循环
        m.run(max_insns=300_000, stop_on_stall=False)
        # 推进 display_task 渲染真实 16 字节段码缓冲 RAM 0x20000408
        self._machine = m
        self._refresh_display_buffer()
        self._sync_hardware_state()

    def _refresh_display_buffer(self) -> bytes:
        m = self._machine
        if m is None:
            return bytes(16)
        m.write(ADDR_DISP_DIV, b"\x09")
        for _ in range(4):
            m.write(ADDR_MAIN_WAKE, b"\x01")
            m.run(max_insns=100_000, stop_on_stall=False)
            seg = bytes(m.read(ADDR_SEG_BUF, 16))
            if any(seg):
                return seg
        return bytes(m.read(ADDR_SEG_BUF, 16))

    def _call_sync_in_machine(self) -> tuple[int, list[str]]:
        """在真机 AD200 Machine 上执行 0x0800B9AC（保护/恢复现场）更新真实 CC2500 SYNC。"""
        from unicorn.arm_const import (
            UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
            UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
            UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_PRIMASK,
        )

        m = self._machine
        uc = m.uc
        flag_val = 1 if (self.firmware_mode == "patched" and self.key_enabled) else 0
        m.write(ADDR_ID_RAM, bytes([self.rf_id & 0xFF]))
        m.write(self._key_flag_addr, bytes([flag_val]))

        # 保存寄存器现场
        saved = {
            r: uc.reg_read(r)
            for r in (
                UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_PRIMASK,
            )
        }
        saved_exc = (m.exc_active, m.systick_pending)

        # 放返回哨兵并调用 0x0800B9AC(rf_id)
        m.write(ADDR_SENTINEL, b"\xfe\xe7")
        uc.reg_write(UC_ARM_REG_PRIMASK, 1)  # 关中断避免干扰单次函数调用
        uc.reg_write(UC_ARM_REG_R0, self.rf_id & 0xFF)
        uc.reg_write(UC_ARM_REG_LR, ADDR_SENTINEL | 1)
        uc.reg_write(UC_ARM_REG_PC, ADDR_SYNC_FUNC)
        m.exc_active = False
        m.systick_pending = False
        try:
            m.run(max_insns=60_000, until_pc=ADDR_SENTINEL, stop_on_stall=False)
        finally:
            for r, v in saved.items():
                uc.reg_write(r, v)
            m.exc_active, m.systick_pending = saved_exc

        s1 = m.rf.regs.get(0x04, 0) & 0xFF
        s0 = m.rf.regs.get(0x05, 0) & 0xFF
        sync_word = (s1 << 8) | s0
        # 同步频道 FREQ2/1/0 到虚拟 CC2500
        f2, f1, f0 = protocol.channel_to_regs(self.channel)
        m.rf.regs[0x0D] = f2
        m.rf.regs[0x0E] = f1
        m.rf.regs[0x0F] = f0

        trace = [
            "RAM[0x%08X(F9_KEY)]=%d RAM[0x2000041E(ID)]=%d -> BL 0x0800B9AC"
            % (self._key_flag_addr, flag_val, self.rf_id),
            "CC2500 SPI SYNC1=0x%02X SYNC0=0x%02X (0x%04X)" % (s1, s0, sync_word),
        ]
        return sync_word, trace

    def _sync_hardware_state(self) -> None:
        if self._machine is None:
            return
        self.sync_word, self.last_uc_trace = self._call_sync_in_machine()

    def refresh_sync(self) -> int:
        self._sync_hardware_state()
        return self.sync_word

    def _on_config_applied(self, rebuild_needed: bool) -> None:
        if rebuild_needed or self._machine is None:
            self._boot_machine()
        else:
            self._sync_hardware_state()

    def supported_actions(self) -> list[str]:
        return [
            "toggle_key",
            "toggle_anti_replay",
            "set_anti_replay",
            "clear_atk_alarm",
            "reboot_node",
            "press_key",
            "power_up",
            "power_down",
            "set_power",
            "test_flash",
            "toggle_beeper",
            "toggle_modeling",
            "refresh_screen",
            "reset",
        ]

    def perform_action(self, action: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        act = str(action or "").strip().lower()
        p = dict(params or {})
        with self._lock:
            m = self._machine
            if act == "press_key":
                btn = str(p.get("key") or p.get("button") or "MODE").strip().upper()
                m.device.press(btn, True)
                m.run(max_insns=60_000, stop_on_stall=False)
                m.device.press(btn, False)
                seg = self._refresh_display_buffer()
                res = {
                    "action": act,
                    "button": btn,
                    "insn": m.insn_count,
                    "seg_hex": seg.hex().upper(),
                }
                self.last_event = {"kind": "press_key", **res}
                return {"result": res, "tx_burst": []}
            if act == "refresh_screen":
                seg = self._refresh_display_buffer()
                return {
                    "result": {"action": act, "seg_hex": seg.hex().upper()},
                    "tx_burst": [],
                }
            if act == "test_flash":
                m.device.flash()
                m.device.tick(1000)
                return super().perform_action("test_flash", p)
            if act == "reset":
                self._boot_machine()
                return super().perform_action("reset", p)
            return super().perform_action(act, p)

    def on_rf_receive(self, frame: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            m = self._machine
            raw_payload = bytes.fromhex(frame["payload_hex"])
            fifo_pkt = (raw_payload + b"\x00\x00\x00\x00")[:4]
            m.rf.inject_rx(fifo_pkt)
            m.device.inject_rf(self.channel, fifo_pkt)
            m.run(max_insns=40_000, stop_on_stall=False)

            rx_res = self._apply_rx_frame_state(frame)
            if rx_res["effect"] == "flash":
                m.device.flash()
                m.device.tick(500)
            rx_res["detail"]["unicorn_rx"] = {
                "fifo_injected": fifo_pkt.hex().upper(),
                "cap_voltage": round(m.device.cap_voltage, 1),
                "battery_mv": m.device.battery_mv,
                "device_flash_count": m.device.flash_count,
                "insn_count": m.insn_count,
            }
            self.last_uc_trace = [
                "AD200 CC2500 RX <- %s (SYNC=0x%04X)" % (fifo_pkt.hex().upper(), self.sync_word),
                "effect=%s cap=%.1fV insn=%d" % (rx_res["effect"], m.device.cap_voltage, m.insn_count),
            ]
            return rx_res

    def get_screen(self, fmt: str = "json", **kwargs) -> tuple[Any, str]:
        with self._lock:
            m = self._machine
            seg_bytes = bytes(m.read(ADDR_SEG_BUF, 16))
            if not any(seg_bytes):
                seg_bytes = self._refresh_display_buffer()
            seg_info = decode_segment_buffer(seg_bytes)
            key_ram = m.read(self._key_flag_addr, 1)[0]
            f8_ram = m.read(ADDR_F8_FLAG, 1)[0]
            id_ram = m.read(ADDR_ID_RAM, 1)[0]

            if fmt == "png":
                # 渲染 4×32 段码矩阵可视化 PNG（每单元 10×14 px）
                cw, ch_px = 10, 14
                pad = 12
                w = pad * 2 + 32 * cw
                h = pad * 2 + 4 * ch_px
                rgb = bytearray(bytes((14, 18, 24)) * (w * h))
                mat = seg_info["matrix_4x32"]
                for com in range(4):
                    for seg in range(32):
                        color = (242, 164, 62) if mat[com][seg] else (32, 40, 52)
                        x0 = pad + seg * cw + 1
                        y0 = pad + com * ch_px + 2
                        for dy in range(ch_px - 4):
                            row_off = ((y0 + dy) * w + x0) * 3
                            for dx in range(cw - 2):
                                o = row_off + dx * 3
                                rgb[o:o + 3] = bytes(color)
                return encode_rgb_png(w, h, bytes(rgb)), "image/png"

            return {
                "type": "segment_16b",
                "panel_style": self.panel_style,
                "device_id": "ad200",
                "exec_mode": self.exec_mode,
                "segment_buffer": seg_info,
                "png_url": "/api/sim/nodes/%s/screen?format=png" % self.node_id,
                "status_panel": {
                    "mode": self.mode,
                    "power": protocol.format_power(self.power_tenths),
                    "power_tenths": self.power_tenths,
                    "min_power": protocol.format_power(self.min_power_tenths),
                    "max_power": protocol.format_power(self.max_power_tenths),
                    "channel": self.channel,
                    "freq_mhz": protocol.channel_to_freq_mhz(self.channel),
                    "rf_id": self.rf_id,
                    "supports_wireless_id": True,
                    "group": self.group,
                    "group_color": get_group_color(self.group),
                    "supported_groups": list(protocol.GROUP_NAMES),
                    "key_enabled": self.key_enabled,
                    "anti_replay": self.anti_replay,
                    "anti_replay_active": self.is_anti_replay_active(),
                    "atk_alarm": self.atk_alarm,
                    "atk_count": self.atk_count,
                    "ar_ctr": self.ar_ctr,
                    "freq_offset_khz": self.freq_offset_khz(),
                    "firmware_mode": self.firmware_mode,
                    "firmware_version": self.firmware_version,
                    "patched_fw_version": self.effective_fw_version(),
                    "f8_ram": f8_ram,
                    "f9_key_ram": key_ram,
                    "id_ram": id_ram,
                    "sync_hex": "0x%04X" % self.sync_word,
                    "cap_voltage": round(m.device.cap_voltage, 1),
                    "battery_mv": m.device.battery_mv,
                    "beeper": self.beeper,
                    "modeling_lamp": self.modeling_lamp,
                    "flash_count": self.flash_count,
                    "beep_count": self.beep_count,
                },
            }, "application/json"

    def mcu_command(self, cmd: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        c = str(cmd or "regs").strip().lower()
        p = dict(params or {})
        with self._lock:
            m = self._machine
            if c == "regs":
                return {
                    "ok": True,
                    "cmd": c,
                    "exec_mode": self.exec_mode,
                    "regs": m.regs(),
                    "mcu": self.mcu_summary(),
                    "cc2500": m.rf.state(),
                }
            if c == "step":
                n = max(1, min(1000, int(p.get("n") or 1)))
                regs = m.step(n)
                return {"ok": True, "cmd": c, "regs": regs, "mcu": self.mcu_summary()}
            if c == "run":
                n = max(1, min(1_000_000, int(p.get("n") or p.get("insns") or 100_000)))
                reason = m.run(max_insns=n, stop_on_stall=False)
                return {"ok": True, "cmd": c, "reason": reason, "mcu": self.mcu_summary()}
            if c == "read_mem":
                addr = int(str(p.get("addr", "0x20000408")), 0)
                length = max(1, min(1024, int(p.get("len") or 16)))
                data = bytes(m.read(addr, length))
                return {
                    "ok": True,
                    "cmd": c,
                    "addr": "0x%08X" % addr,
                    "len": len(data),
                    "hex": data.hex(),
                    "bytes": list(data),
                }
            if c == "call_sync":
                sync = self.refresh_sync()
                return {
                    "ok": True,
                    "cmd": c,
                    "sync_hex": "0x%04X" % sync,
                    "trace": list(self.last_uc_trace),
                    "mcu": self.mcu_summary(),
                }
            if c == "reset":
                self._boot_machine()
                return {"ok": True, "cmd": c, "mcu": self.mcu_summary()}
            return super().mcu_command(c, p)

    def mcu_summary(self) -> dict[str, Any]:
        m = self._machine
        if m is None:
            return super().mcu_summary()
        seg = bytes(m.read(ADDR_SEG_BUF, 16))
        regs = m.regs()
        return {
            "arch": "Cortex-M0 (STM32F0)",
            "pc": "0x%08X" % regs["pc"],
            "sp": "0x%08X" % regs["sp"],
            "insn_count": m.insn_count,
            "cc2500_sync": "0x%02X%02X" % (m.rf.regs.get(4, 0), m.rf.regs.get(5, 0)),
            "ram_watch": {
                "0x2000041E_ID": m.read(ADDR_ID_RAM, 1)[0],
                "0x2000041F_F8_COLOR": m.read(ADDR_F8_FLAG, 1)[0],
                "0x%08X_F9_KEY" % self._key_flag_addr: m.read(self._key_flag_addr, 1)[0],
                "0x20000408_SEG_HEX": seg.hex().upper(),
                "0x20000408_SEG_NONZERO": sum(1 for b in seg if b),
            },
        }

    def close(self) -> None:
        with self._lock:
            self._machine = None
