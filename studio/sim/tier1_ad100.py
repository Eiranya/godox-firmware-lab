# -*- coding: utf-8 -*-
"""Tier-1 全机 Unicorn 模拟器：Godox AD100 Pro (STM32F0 / Cortex-M0)。

严格使用 importlib.util.spec_from_file_location 隔离加载
devices/ad100pro/emu/{cc2500,core,render_screen}.py，绝不向 sys.modules 写入裸名
'cc2500' 或 'core'，避免与 AD200 Pro / X3-C 冲突。

真实硬件能力：
- 全机 Unicorn Cortex-M0 启动（支持原厂固件与内存补丁固件无缝切换）
- RAM 0x200004CC 128×64 1bpp 帧缓冲实时读取（JSON base64/位图 + PNG）
- RAM 0x20000486 (C.Fn KEY 开关) & 0x20000485 (ID) 实时写入并调用真机 0x0800B758
  通过 bit-bang SPI 真实更新虚拟 CC2500 寄存器 0x04(SYNC1) / 0x05(SYNC0)
- 真机调用 0x0800B718 写入 CC2500 FREQ2/1/0 寄存器切换 32 信道
- 物理按键注入（menu/set/up/down/mode/group/ch/power）+ 1/512~1/1 功率调节
- 真实 CC2500 rf_inject_rx() -> GDO0 -> EXTI15 -> IRQ7 -> 0x0800AA74 收包响应！
"""
from __future__ import annotations

import base64
import importlib.util
import os
import sys
import threading
from typing import Any

from . import protocol
from .firmware_store import FirmwareStore, REPO_ROOT
from .tier3_model import BaseSimNode, encode_rgb_png, get_group_color

_AD100_EMU_DIR = os.path.join(REPO_ROOT, "devices", "ad100pro", "emu")
_MOD_LOCK = threading.Lock()
_LOADED: dict[str, Any] = {}

# AD100 Pro 固件地址常量（docs/03_rf_protocol.md & keypatch/devices/ad100.py）
ADDR_SYNC_FN = 0x0800B758      # rf_set_id(id)
ADDR_CH_FN = 0x0800B718        # rf_set_channel(ch_idx_0_to_31)
ADDR_FB = 0x200004CC           # 128x64 1bpp LCD 帧缓冲 (1024 B)
ADDR_SETTINGS = 0x20000480     # 设置区：[0]=beeper/mode, [5]=ID, [6]=KEY_FLAG
ADDR_ID_RAM = 0x20000485
ADDR_KEY_FLAG = 0x20000486
ADDR_RX_FLAG_1B2 = 0x200001B2
ADDR_FLASH_CNT_1C4 = 0x200001C4
ADDR_MODEL_16A = 0x2000016A


def _load_isolated_modules() -> tuple[Any, Any, Any]:
    """用隔离模块名加载 devices/ad100pro/emu/{cc2500,core,render_screen}.py。"""
    with _MOD_LOCK:
        if "core" in _LOADED:
            return _LOADED["cc2500"], _LOADED["core"], _LOADED["render"]

        def _exec(mod_name: str, filename: str):
            path = os.path.join(_AD100_EMU_DIR, filename)
            spec = importlib.util.spec_from_file_location(mod_name, path)
            if spec is None or spec.loader is None:
                raise ImportError("无法加载 %s" % path)
            mod = importlib.util.module_from_spec(spec)
            sys.modules[mod_name] = mod
            spec.loader.exec_module(mod)
            return mod

        cc_mod = _exec("_godox_sim_ad100_cc2500", "cc2500.py")
        core_mod = _exec("_godox_sim_ad100_core", "core.py")

        # render_screen.py 顶部会 `from emu.core import Emulator`，我们仅安全提取
        # 纯函数 render() 逻辑；如果直接加载则先提供临时隔离模块别名避免污染。
        render_mod = None
        try:
            render_path = os.path.join(_AD100_EMU_DIR, "render_screen.py")
            with open(render_path, "r", encoding="utf-8") as fh:
                src = fh.read()
            ns: dict[str, Any] = {}
            # 只保留纯函数部分（避免执行 top-level sys.path.insert / from emu.core）
            filtered_lines = []
            for line in src.splitlines():
                s = line.strip()
                if s.startswith("sys.path.insert") or s.startswith("from emu.core"):
                    continue
                filtered_lines.append(line)
            exec(compile("\n".join(filtered_lines), render_path, "exec"), ns)
            render_mod = ns
        except Exception:  # noqa: BLE001
            render_mod = None

        _LOADED["cc2500"] = cc_mod
        _LOADED["core"] = core_mod
        _LOADED["render"] = render_mod
        return cc_mod, core_mod, render_mod


def _make_isolated_emulator(rom_bytes: bytes):
    cc_mod, core_mod, _ = _load_isolated_modules()

    class _IsolatedAD100Emulator(core_mod.Emulator):
        def __init__(self, blob: bytes):
            self._mem_rom = bytes(blob)
            super().__init__(
                firmware_path="",
                functions_json="",
                trace=False,
                max_trace=1000,
                calib="blank",
            )

        def _load_image(self):
            self.rom = self._mem_rom
            super()._load_image()

        def _init_cc2500(self):
            self.cc2500 = cc_mod.CC2500(self)
            self.cc2500_available = True

    return _IsolatedAD100Emulator(rom_bytes)


class AD100Tier1Node(BaseSimNode):
    """AD100 Pro 真机 Unicorn 模拟器节点。"""

    tier = 1
    exec_mode = "unicorn_full"
    sync_source = "unicorn_cc2500"

    def __init__(self, node_id: str, store: FirmwareStore, **kwargs):
        super().__init__(node_id, "ad100", store, **kwargs)
        self._emu = None
        self._fw_meta: dict[str, Any] = {}
        self._boot_machine()

    def _boot_machine(self) -> None:
        img, meta = self.store.get_image(
            "ad100",
            firmware_mode=self.firmware_mode,
            key=self.key,
            options=self.options,
        )
        if img is None:
            raise RuntimeError("AD100 Pro 原厂固件未就位")
        self._fw_meta = meta
        emu = _make_isolated_emulator(img)
        emu.boot_interactive(warmup=500_000, with_rf=True, settle=100_000, pre_settle=100_000)
        self._emu = emu
        self._sync_hardware_state()

    def _sync_hardware_state(self) -> None:
        """把 ID / KEY_FLAG / Channel 写入真实 RAM 并调用固件函数更新虚拟 CC2500。"""
        emu = self._emu
        if emu is None:
            return
        flag_val = 1 if (self.firmware_mode == "patched" and self.key_enabled) else 0
        emu.write_mem(ADDR_ID_RAM, bytes([self.rf_id & 0xFF]))
        emu.write_mem(ADDR_KEY_FLAG, bytes([flag_val]))
        emu.write_mem(ADDR_SETTINGS, bytes([1 if self.beeper else 0]))
        emu.write_mem(ADDR_MODEL_16A, bytes([1 if self.modeling_lamp else 0]))

        # 记录调用前 SPI 写长度，提取本次真机 bit-bang SPI 写出的 CC2500 寄存器轨迹
        cc = emu.cc2500
        before_n = len(cc.spi_writes)
        emu.call_function(ADDR_SYNC_FN, args=(self.rf_id & 0xFF,), max_insns=60_000)
        emu.call_function(ADDR_CH_FN, args=(self.channel - 1,), max_insns=60_000)
        new_writes = cc.spi_writes[before_n:]

        sync1 = cc.regs.get(0x04, 0) & 0xFF
        sync0 = cc.regs.get(0x05, 0) & 0xFF
        self.sync_word = (sync1 << 8) | sync0
        f2 = cc.regs.get(0x0D, 0) & 0xFF
        f1 = cc.regs.get(0x0E, 0) & 0xFF
        f0 = cc.regs.get(0x0F, 0) & 0xFF

        trace = []
        for reg, val in new_writes:
            if reg in (0x04, 0x05, 0x0D, 0x0E, 0x0F):
                rname = {4: "SYNC1", 5: "SYNC0", 0x0D: "FREQ2", 0x0E: "FREQ1", 0x0F: "FREQ0"}[reg]
                trace.append("SPI WriteReg(0x%02X %s, 0x%02X)" % (reg, rname, val))
        if not trace:
            trace.append(
                "CC2500 regs: SYNC=0x%04X FREQ=%02X/%02X/%02X" % (self.sync_word, f2, f1, f0)
            )
        self.last_uc_trace = trace

    def refresh_sync(self) -> int:
        self._sync_hardware_state()
        return self.sync_word

    def _on_config_applied(self, rebuild_needed: bool) -> None:
        if rebuild_needed or self._emu is None:
            self._boot_machine()
        else:
            self._sync_hardware_state()

    def supported_actions(self) -> list[str]:
        return [
            "toggle_key",
            "press_key",
            "power_up",
            "power_down",
            "set_power",
            "test_flash",
            "toggle_beeper",
            "toggle_modeling",
            "toggle_anti_replay",
            "set_anti_replay",
            "clear_atk_alarm",
            "reboot_node",
            "reset",
        ]

    def perform_action(self, action: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        act = str(action or "").strip().lower()
        p = dict(params or {})
        with self._lock:
            if act == "press_key":
                key_name = str(p.get("key") or p.get("button") or "menu").strip().lower()
                ms = int(p.get("ms") or 80)
                emu = self._emu
                emu.key_press(key_name, ms=ms)
                run_res = emu.run(180_000)
                fb = emu.frame_buffer()
                res = {
                    "action": act,
                    "key": key_name,
                    "ms": ms,
                    "insn": emu.insn_count,
                    "fb_nonzero": sum(1 for b in fb if b),
                    "pc": "0x%08X" % run_res["pc"],
                }
                self.last_event = {"kind": "press_key", **res}
                return {"result": res, "tx_burst": []}
            if act == "reset":
                self._boot_machine()
                return super().perform_action("reset", p)
            return super().perform_action(act, p)

    def on_rf_receive(self, frame: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            emu = self._emu
            raw_payload = bytes.fromhex(frame["payload_hex"])
            # CC2500 AD100 PKTLEN=4，不足 4 字节（如 X3-C 的 [D5 00]）补齐 4 字节注入硬件 RX FIFO
            fifo_pkt = (raw_payload + b"\x00\x00\x00\x00")[:4]
            emu.rf_inject_rx(fifo_pkt)
            emu.run(120_000)
            cc = emu.cc2500
            cnt_1c4 = emu.read_mem(ADDR_FLASH_CNT_1C4, 1)[0]
            flag_1b2 = emu.read_mem(ADDR_RX_FLAG_1B2, 1)[0]
            beeper_ram = emu.read_mem(ADDR_SETTINGS, 1)[0]
            model_ram = emu.read_mem(ADDR_MODEL_16A, 1)[0]

            rx_res = self._apply_rx_frame_state(frame)
            rx_res["detail"]["unicorn_rx"] = {
                "fifo_injected": fifo_pkt.hex().upper(),
                "fifo_consumed": len(cc.rx_fifo) == 0,
                "cc2500_rx_count": cc.rx_count,
                "ram_0x200001C4": cnt_1c4,
                "ram_0x200001B2": "0x%02X" % flag_1b2,
                "ram_0x20000480": beeper_ram,
                "ram_0x2000016A": model_ram,
                "insn_count": emu.insn_count,
            }
            self.last_uc_trace = [
                "CC2500 RX_FIFO <- %s (EXTI15 IRQ7 -> 0x0800AA74)" % fifo_pkt.hex().upper(),
                "FIFO consumed=%s, RAM[0x200001C4]=%d, RAM[0x2000016A]=%d"
                % (len(cc.rx_fifo) == 0, cnt_1c4, model_ram),
            ]
            return rx_res

    def get_screen(self, fmt: str = "json", **kwargs) -> tuple[Any, str]:
        with self._lock:
            emu = self._emu
            fb = bytes(emu.frame_buffer())
            nonzero = sum(1 for b in fb if b)
            rotate = int(kwargs.get("rotate", 90))
            scale = max(1, min(8, int(kwargs.get("scale", 4))))

            if fmt == "png":
                _, _, render_ns = _load_isolated_modules()
                if render_ns and "render" in render_ns:
                    rgb_grid = render_ns["render"](fb, rotate=rotate, scale=scale)
                    h = len(rgb_grid)
                    w = len(rgb_grid[0]) if h else 0
                    rgb = bytearray()
                    for row in rgb_grid:
                        for r, g, b in row:
                            rgb.extend((r, g, b))
                    return encode_rgb_png(w, h, bytes(rgb)), "image/png"
                # 兜底直接按 128x64 渲染
                w, h = 128 * scale, 64 * scale
                rgb = bytearray(w * h * 3)
                for y in range(64):
                    page, bit = y // 8, y % 8
                    for x in range(128):
                        lit = bool(fb[page * 128 + x] & (1 << bit))
                        c = (240, 244, 250) if lit else (14, 18, 24)
                        for dy in range(scale):
                            row_base = ((y * scale + dy) * w + x * scale) * 3
                            for dx in range(scale):
                                o = row_base + dx * 3
                                rgb[o:o + 3] = bytes(c)
                return encode_rgb_png(w, h, bytes(rgb)), "image/png"

            # JSON：返回 1024 B 真实帧缓冲（base64 + hex + 64×128 行位图预览元数据）
            return {
                "type": "oled_128x64_1bpp",
                "panel_style": self.panel_style,
                "device_id": "ad100",
                "exec_mode": self.exec_mode,
                "width": 128,
                "height": 64,
                "fb_addr": "0x%08X" % ADDR_FB,
                "size": len(fb),
                "nonzero_bytes": nonzero,
                "raw_b64": base64.b64encode(fb).decode("ascii"),
                "raw_hex": fb.hex(),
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
                    "cfn_key_ram": emu.read_mem(ADDR_KEY_FLAG, 1)[0],
                    "sync_hex": "0x%04X" % self.sync_word,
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
            emu = self._emu
            if c == "regs":
                return {
                    "ok": True,
                    "cmd": c,
                    "exec_mode": self.exec_mode,
                    "regs": emu.regs_all(),
                    "mcu": self.mcu_summary(),
                    "cc2500": emu.rf_status(),
                }
            if c == "step":
                n = max(1, min(1000, int(p.get("n") or 1)))
                st = emu.step(n)
                return {"ok": True, "cmd": c, "state": st, "mcu": self.mcu_summary()}
            if c == "run":
                n = max(1, min(1_000_000, int(p.get("n") or p.get("insns") or 100_000)))
                st = emu.run(n)
                return {"ok": True, "cmd": c, "state": st, "mcu": self.mcu_summary()}
            if c == "read_mem":
                addr = int(str(p.get("addr", "0x20000480")), 0)
                length = max(1, min(1024, int(p.get("len") or 32)))
                data = bytes(emu.read_mem(addr, length))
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
        emu = self._emu
        if emu is None:
            return super().mcu_summary()
        cc = emu.cc2500
        return {
            "arch": "Cortex-M0 (STM32F0)",
            "pc": "0x%08X" % emu.reg("PC"),
            "sp": "0x%08X" % emu.reg("SP"),
            "insn_count": emu.insn_count,
            "cc2500_sync": "0x%02X%02X" % (cc.regs.get(4, 0), cc.regs.get(5, 0)),
            "cc2500_freq": "%02X/%02X/%02X" % (
                cc.regs.get(0x0D, 0), cc.regs.get(0x0E, 0), cc.regs.get(0x0F, 0)
            ),
            "ram_watch": {
                "0x20000485_ID": emu.read_mem(ADDR_ID_RAM, 1)[0],
                "0x20000486_KEY_FLAG": emu.read_mem(ADDR_KEY_FLAG, 1)[0],
                "0x200001C4_FLASH_TIMER": emu.read_mem(ADDR_FLASH_CNT_1C4, 1)[0],
                "0x200004CC_FB_NONZERO": sum(1 for b in emu.frame_buffer() if b),
            },
        }

    def close(self) -> None:
        with self._lock:
            self._emu = None
