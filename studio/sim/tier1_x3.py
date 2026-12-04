# -*- coding: utf-8 -*-
"""Tier-1 真实 Unicorn 模拟器：Godox X3-C / X3-S (AT32F435 / Cortex-M4)。

核心能力：
1. 隔离加载 devices/x3c/emu/{xmc,machine,demo_x3}.py（使用独立模块名，绝不污染
   sys.modules["machine"] 或 sys.modules["cc2500"]）。
2. 真实 Unicorn 机器码调用：
   - 长按按键 `KEYSCAN_FN` / `btn_update` 真实翻转 `RAM[0x20001080]` (`KEY_ON_FLAG_RAM`)；
     当 X3-C 从 OFF -> ON 时，真实捕获固件向 `TX_BUF_RAM (0x20000152)` 写入的 `[D5 00]`
     提示音帧与 CC2500 SYNC 写入，并广播到 VirtualRFBus！关闭时静默不发帧。
   - 真实执行 `SEND_SHORT` / `SEND_PROP` 机器码，捕获完整双发序列（先私有密钥帧，
     后原厂兼容帧）或普通模式/原厂模式单发序列！
3. X3-C 真实 368×448 RGB565 屏幕预览：按需（`boot_lcd=1` 或 MCU `boot_lcd`）启动隔离的
   AT32F435 `Machine` + XMC 8080 `LcdBus` 解码真实固件开机画面并输出 PNG。
"""
from __future__ import annotations

import importlib.util
import os
import sys
import threading
from typing import Any

from . import protocol
from .firmware_store import FirmwareStore, REPO_ROOT
from .tier3_model import BaseSimNode, encode_rgb_png, get_group_color

_X3C_EMU_DIR = os.path.join(REPO_ROOT, "devices", "x3c", "emu")
_MOD_LOCK = threading.Lock()
_X3C_MODS: dict[str, Any] = {}


def _load_x3c_emu_modules() -> dict[str, Any]:
    """用隔离模块名加载 devices/x3c/emu/{xmc,machine,demo_x3}.py。"""
    with _MOD_LOCK:
        if "machine" in _X3C_MODS:
            return _X3C_MODS

        def _exec_isolated(mod_name: str, filename: str):
            path = os.path.join(_X3C_EMU_DIR, filename)
            spec = importlib.util.spec_from_file_location(mod_name, path)
            if spec is None or spec.loader is None:
                raise ImportError("无法加载 %s" % path)
            mod = importlib.util.module_from_spec(spec)
            sys.modules[mod_name] = mod
            spec.loader.exec_module(mod)
            return mod

        xmc_mod = _exec_isolated("_godox_sim_x3c_xmc", "xmc.py")
        mach_mod = _exec_isolated("_godox_sim_x3c_machine", "machine.py")

        # 安全解析 demo_x3.py 中的 LcdBus / patch_* 辅助函数（不修改 sys.path）
        demo_path = os.path.join(_X3C_EMU_DIR, "demo_x3.py")
        with open(demo_path, "r", encoding="utf-8") as fh:
            src = fh.read()
        filtered = []
        for line in src.splitlines():
            s = line.strip()
            if s.startswith("sys.path.insert") or s.startswith("from machine import Machine"):
                continue
            filtered.append(line)
        demo_ns: dict[str, Any] = {"Machine": mach_mod.Machine, "__file__": demo_path}
        exec(compile("\n".join(filtered), demo_path, "exec"), demo_ns)

        _X3C_MODS["xmc"] = xmc_mod
        _X3C_MODS["machine"] = mach_mod
        _X3C_MODS["demo"] = demo_ns
        return _X3C_MODS


def _parse_x3_calls_to_frames(
    calls: list[tuple],
    payload: bytes,
    default_sync: int,
    private_key: int,
    exec_mode: str,
    ident: int = 0,
) -> list[dict[str, Any]]:
    """把 X3-C / X3-S Unicorn 捕获的 (wreg / send_short / send_prop) 序列转为空中帧列表。"""
    sync_hi = (default_sync >> 8) & 0xFF
    sync_lo = default_sync & 0xFF
    priv_sync = protocol.encode_private_sync(private_key, ident)
    frames: list[dict[str, Any]] = []
    trace_lines: list[str] = []

    for kind, a, b in calls:
        if kind == "wreg":
            if a == 4:
                sync_hi = b & 0xFF
            elif a == 5:
                sync_lo = b & 0xFF
            trace_lines.append("WriteReg(%d, 0x%02X)" % (a, b))
        elif kind in ("send_short", "send_prop"):
            cur_sync = (sync_hi << 8) | sync_lo
            trace_lines.append(kind.upper() + " (SYNC=0x%04X)" % cur_sync)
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
                "trace": list(trace_lines),
            })
        elif kind == "delay":
            trace_lines.append("delay(%d)" % a)

    return frames


class X3Tier1Node(BaseSimNode):
    """Godox X3-C / X3-S 真实 Unicorn 引闪器节点（支持长按切密钥、D5 00 提示帧与双发捕获）。"""

    tier = 1
    exec_mode = "unicorn_full"
    sync_source = "unicorn_sync_fn"

    def __init__(self, node_id: str, device_id: str, store: FirmwareStore, **kwargs):
        if device_id not in ("x3c", "x3s"):
            raise ValueError("X3Tier1Node 仅支持 x3c / x3s，收到 %r" % device_id)
        super().__init__(node_id, device_id, store, **kwargs)
        self._mod = store.get_module(device_id)
        self._image: bytes = b""
        self._fw_meta: dict[str, Any] = {}
        self._active_flag_ram: int = int(getattr(self._mod, "KEY_ON_FLAG_RAM", 0x20001080))
        self._uc_insn_total = 0
        # 懒初始化的 X3-C 真实 368x448 LCD 模拟机
        self._lcd_machine = None
        self._lcd_bus = None
        self._lcd_booted = False
        self._load_image()
        self.refresh_sync()

    def _detect_active_flag_ram(self) -> int:
        """探测当前固件镜像实际读取的 KEY 标志 RAM 地址（兼容独立 KEY 槽与旧 RAM_DIST）。"""
        mod = self._mod
        default_ram = int(getattr(mod, "KEY_ON_FLAG_RAM", 0x20001080))
        if self.firmware_mode != "patched":
            return default_ram
        cands: list[int] = []
        ui_spec = getattr(mod, "UI_SPEC", None)
        for cand in (
            getattr(mod, "KEY_ON_FLAG_RAM", None),
            getattr(mod, "LEGACY_KEY_ON_FLAG_RAM", None),
            getattr(ui_spec, "legacy_key_on_flag_ram", None) if ui_spec else None,
            getattr(ui_spec, "key_on_flag_ram", None) if ui_spec else None,
            getattr(ui_spec, "persisted_key_ram", None) if ui_spec else None,
            getattr(ui_spec, "key_ui_state_ram", None) if ui_spec else None,
        ):
            if isinstance(cand, int) and cand not in cands:
                cands.append(cand)
        runner = mod._uc_run if self.device_id == "x3c" else mod._uc_core_run
        priv_sync = protocol.encode_private_sync(self.key, self.rf_id)
        pub_sync = protocol.encode_public_sync(self.rf_id)
        for cand in cands:
            try:
                res = runner(
                    self._image, mod.SEND_SHORT, (protocol.CMD_TEST_FIRE,),
                    self.rf_id, id_off=0, key_on=1, flag_ram=cand,
                )
            except TypeError:
                return default_ram
            frames = _parse_x3_calls_to_frames(
                res.get("calls") or [],
                protocol.encode_short_frame(protocol.CMD_TEST_FIRE),
                default_sync=pub_sync,
                private_key=self.key,
                exec_mode=self.exec_mode,
                ident=self.rf_id,
            )
            if any(f["sync"] == priv_sync for f in frames):
                return cand
        return default_ram

    def _load_image(self) -> None:
        img, meta = self.store.get_image(
            self.device_id,
            firmware_mode=self.firmware_mode,
            key=self.key,
            options=self.options,
        )
        if img is None:
            raise RuntimeError("%s 原厂固件未就位" % self.device_id)
        self._image = img
        self._fw_meta = meta
        self._active_flag_ram = self._detect_active_flag_ram()
        self._lcd_machine = None
        self._lcd_bus = None
        self._lcd_booted = False

    def _on_config_applied(self, rebuild_needed: bool) -> None:
        if rebuild_needed or not self._image:
            self._load_image()
        self.refresh_sync()

    def _run_uc_tx(self, entry: int, args: tuple) -> dict[str, Any]:
        """在真实 Unicorn 里执行 X3-C / X3-S 的 SEND_SHORT 或 SEND_PROP 机器码。"""
        key_on_int = 1 if (self.firmware_mode == "patched" and self.key_enabled) else 0
        if self.device_id == "x3c":
            res = self._mod._uc_run(
                self._image, entry, args, self.rf_id, id_off=0, key_on=key_on_int,
                flag_ram=self._active_flag_ram,
            )
        else:
            res = self._mod._uc_core_run(
                self._image, entry, args, self.rf_id, id_off=0, key_on=key_on_int,
                flag_ram=self._active_flag_ram,
            )
        self._uc_insn_total += 2500
        return res

    def refresh_sync(self) -> int:
        """通过真机 Unicorn 执行 SEND_SHORT(0x09) 探测当前主发射同步字与双发状态。"""
        pub_sync = protocol.encode_public_sync(self.rf_id)
        res = self._run_uc_tx(self._mod.SEND_SHORT, (protocol.CMD_TEST_FIRE,))
        calls = res.get("calls") or []
        frames = _parse_x3_calls_to_frames(
            calls,
            protocol.encode_short_frame(protocol.CMD_TEST_FIRE),
            default_sync=pub_sync,
            private_key=self.key,
            exec_mode=self.exec_mode,
            ident=self.rf_id,
        )
        if frames:
            self.sync_word = frames[0]["sync"]
            self.last_uc_trace = [
                "%s(%s) -> %d frame(s): %s"
                % (
                    self.device_id.upper(),
                    self.firmware_mode,
                    len(frames),
                    " + ".join("0x%04X" % f["sync"] for f in frames),
                )
            ] + (frames[-1]["trace"] if frames else [])
        else:
            self.sync_word = pub_sync
            self.last_uc_trace = ["Unicorn fallback sync=0x%04X" % pub_sync]
        return self.sync_word

    def build_tx_burst(self, payload: bytes, kind: str = "short") -> list[dict[str, Any]]:
        """真正跑固件 SEND_SHORT / SEND_PROP 机器码，捕获 1 帧（单发）或 2 帧（双发）！"""
        pub_sync = protocol.encode_public_sync(self.rf_id)
        if kind == "prop" and len(payload) >= 4:
            entry = self._mod.SEND_PROP
            args = (payload[1], payload[2], payload[3])
        else:
            entry = self._mod.SEND_SHORT
            cmd = payload[1] if len(payload) >= 2 else protocol.CMD_TEST_FIRE
            args = (cmd,)

        res = self._run_uc_tx(entry, args)
        if res.get("error"):
            raise RuntimeError("%s Unicorn TX 执行失败: %s" % (self.device_id, res["error"]))
        calls = res.get("calls") or []
        frames = _parse_x3_calls_to_frames(
            calls,
            payload,
            default_sync=pub_sync,
            private_key=self.key,
            exec_mode=self.exec_mode,
            ident=self.rf_id,
        )
        if not frames:
            frames = [{
                "sync": pub_sync,
                "payload": payload,
                "burst_tag": "single",
                "uc_source": self.exec_mode,
                "trace": ["SEND (default SYNC=0x%04X)" % pub_sync],
            }]
        frames = self._filter_antireplay_burst(frames)
        self.sync_word = frames[0]["sync"]
        self.last_uc_trace = frames[-1]["trace"]
        return frames

    def _uc_long_press_toggle(self) -> tuple[bool, list[dict[str, Any]], dict[str, Any]]:
        """在真机 Unicorn 中执行 KEYSCAN 长按手势，翻转 RAM[0x20001080] 并捕获 X3-C [D5 00] 帧！"""
        if self.firmware_mode == "original":
            return False, [], {"note": "原厂固件不含长按切密钥补丁", "key_on_after": 0}

        mod = self._mod
        prev_on = 1 if self.key_enabled else 0
        tx_burst: list[dict[str, Any]] = []

        if self.device_id == "x3c":
            _inj, layout = mod.build_btn_injection(self.key, mod.DEFAULT_MODE)
            upd = layout["btn_update"]
            state = {
                "k0": False,
                "k1": False,
                "k2": False,
                "key_on": prev_on,
                "inhibit": 0,
                "id": self.rf_id,
            }
            uc, rec, _hook = mod._uc_btn_env(self._image, state)
            # 清空防抖计数器
            uc.mem_write(mod.BTN_RAM5_CNT16, b"\x00\x00")
            uc.mem_write(mod.BTN_RAM5_STREAK, b"\x00")
            uc.mem_write(mod.KEY_ON_FLAG_RAM, bytes([prev_on]))

            # 真实长按：超过阈值 BTN_KEYBTN5_TICKS1 + BTN_KEYBTN5_DEBOUNCE
            ticks = mod.BTN_KEYBTN5_TICKS1 + mod.BTN_KEYBTN5_DEBOUNCE + 2
            state["k0"] = True
            for _ in range(ticks):
                mod._uc_btn_call(uc, upd)
            state["k0"] = False
            mod._uc_btn_call(uc, upd)
            self._uc_insn_total += ticks * 120

            new_on = mod._uc_read_byte(uc, mod.KEY_ON_FLAG_RAM)
            self.key_enabled = bool(new_on)
            tx_buf = bytes(uc.mem_read(mod.TX_BUF_RAM, 2))
            wreg = list(rec["wreg"])
            beep_sent = len(rec["low_send"]) > 0

            trace = [
                "X3-C KEYSCAN 长按 %d ticks -> RAM[0x20001080]: %d -> %d"
                % (ticks, prev_on, new_on),
                "wreg=%s low_send=%d tx_buf=%s"
                % (
                    ["(%d,0x%02X)" % (r, v) for r, v in wreg],
                    len(rec["low_send"]),
                    tx_buf.hex().upper(),
                ),
            ]
            if beep_sent:
                # 提取固件写入的前一对 (SYNC1, SYNC0) 即发提示音时使用的私有密钥
                s1 = s0 = None
                for reg, val in wreg:
                    if reg == 4 and s1 is None:
                        s1 = val & 0xFF
                    elif reg == 5 and s0 is None:
                        s0 = val & 0xFF
                priv_sync = protocol.encode_private_sync(self.key, self.rf_id)
                beep_sync = ((s1 << 8) | s0) if (s1 is not None and s0 is not None) else priv_sync
                tx_burst.append({
                    "sync": beep_sync,
                    "payload": tx_buf,
                    "burst_tag": "key_beep_hint",
                    "uc_source": self.exec_mode,
                    "trace": trace,
                })
                self.tx_count += 1

            self.refresh_sync()
            self.last_uc_trace = trace
            return True, tx_burst, {
                "ticks": ticks,
                "key_on_before": prev_on,
                "key_on_after": new_on,
                "beep_frame_sent": beep_sent,
                "tx_buf_hex": tx_buf.hex().upper() if beep_sent else None,
                "wreg": [["0x%02X" % r, "0x%02X" % v] for r, v in wreg],
                "sync_hex": "0x%04X" % self.sync_word,
            }

        # x3s：复用 keypatch/devices/x3s.py 的真实 KEYSCAN Unicorn 环境
        uc, state = mod._uc_btn_env(self._image)
        uc.mem_write(self._active_flag_ram, bytes([prev_on]))
        ticks = mod.BTN_KEYBTN5_TICKS1 + mod.BTN_KEYBTN5_DEBOUNCE + 2
        for _ in range(ticks):
            mod._uc_scan(uc, state, True)
        mod._uc_scan(uc, state, False)
        self._uc_insn_total += ticks * 120

        new_on = int(uc.mem_read(self._active_flag_ram, 1)[0])
        self.key_enabled = bool(new_on)
        self.refresh_sync()
        trace = [
            "X3-S KEYSCAN 长按 %d ticks -> RAM[0x%08X]: %d -> %d (SYNC=0x%04X)"
            % (ticks, self._active_flag_ram, prev_on, new_on, self.sync_word)
        ]
        self.last_uc_trace = trace
        return True, [], {
            "ticks": ticks,
            "key_on_before": prev_on,
            "key_on_after": new_on,
            "beep_frame_sent": False,
            "sync_hex": "0x%04X" % self.sync_word,
        }

    def _uc_touch_key_toggle(self, target_on: bool) -> tuple[bool, list[dict[str, Any]], dict[str, Any]]:
        """在真机 Unicorn 中执行 X3-C / X3-S 的 LVGL 触屏回调 dist_cb（KEY ON / KEY OFF）。"""
        if self.firmware_mode == "original":
            return False, [], {"note": "原厂固件不含触屏 KEY 模式补丁", "key_on_after": 0}
        if self.options.get("touch_ui") is False or not hasattr(self._mod, "UI_SPEC"):
            # 若关闭 touch_ui 选项，回退长按拨轮
            if bool(target_on) == self.key_enabled:
                return False, [], {"key_on_before": int(self.key_enabled), "key_on_after": int(self.key_enabled), "beep_frame_sent": False, "sync_hex": "0x%04X" % self.sync_word}
            return self._uc_long_press_toggle()

        from families import x3_family  # noqa: E402

        prev_on = 1 if self.key_enabled else 0
        want_int = 1 if target_on else 0
        target_idx = 0 if target_on else 1
        res = x3_family._uc_dist_cb_run(
            self._mod.UI_SPEC,
            self._image,
            target_idx=target_idx,
            ev_code=4,
            busy=0,
            key_on_before=prev_on,
            ident=self.rf_id,
            id_off=0,
        )
        if res.get("error"):
            raise RuntimeError("%s LVGL 触摸回调 Unicorn 失败: %s" % (self.device_id, res["error"]))

        self._uc_insn_total += 800
        new_on = int(res.get("ram_dist", want_int))
        self.key_enabled = bool(new_on)
        beeps = list(res.get("beeps") or [])
        beep_sent = len(beeps) > 0
        tx_burst: list[dict[str, Any]] = []
        tx_buf_hex = None

        trace = [
            "%s LVGL 触屏点击 %s -> RAM_DIST(0x%08X): %d -> %d (save=%d)"
            % (
                self.device_id.upper(),
                "KEY ON" if target_on else "KEY OFF",
                self._mod.UI_SPEC.ram_dist,
                prev_on,
                new_on,
                int(res.get("save_calls", 0)),
            )
        ]
        if beep_sent:
            pkt = bytes(beeps[0])
            tx_buf_hex = pkt.hex().upper()
            beep_sync = res.get("beep_sync")
            if beep_sync is None:
                beep_sync = protocol.encode_private_sync(self.key, self.rf_id)
            trace.append("TX 提示音短帧 [%s] @ SYNC=0x%04X" % (tx_buf_hex, beep_sync))
            tx_burst.append({
                "sync": beep_sync,
                "payload": pkt,
                "burst_tag": "key_beep_hint",
                "uc_source": self.exec_mode,
                "trace": trace,
            })
            self.tx_count += 1

        self.refresh_sync()
        self.last_uc_trace = trace
        return (new_on != prev_on), tx_burst, {
            "touch_button": "KEY ON" if target_on else "KEY OFF",
            "key_on_before": prev_on,
            "key_on_after": new_on,
            "save_calls": int(res.get("save_calls", 0)),
            "beep_frame_sent": beep_sent,
            "tx_buf_hex": tx_buf_hex,
            "sync_hex": "0x%04X" % self.sync_word,
        }

    def perform_action(self, action: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        act = str(action or "").strip().lower()
        p = dict(params or {})
        with self._lock:
            if act == "touch_key_mode":
                want_on = (not self.key_enabled) if "enabled" not in p else bool(p["enabled"])
                changed, tx_burst, info = self._uc_touch_key_toggle(want_on)
                res = {"action": act, "changed": changed, "key_enabled": self.key_enabled, **info}
                self.last_event = {"kind": "action", "action": act, "result": res}
                return {"result": res, "tx_burst": tx_burst}
            if act in ("long_press_wheel", "toggle_key"):
                if "enabled" in p and bool(p["enabled"]) == self.key_enabled:
                    return {
                        "result": {
                            "action": act,
                            "changed": False,
                            "key_enabled": self.key_enabled,
                            "sync_hex": "0x%04X" % self.sync_word,
                        },
                        "tx_burst": [],
                    }
                changed, tx_burst, info = self._uc_long_press_toggle()
                res = {"action": act, "changed": changed, "key_enabled": self.key_enabled, **info}
                self.last_event = {"kind": "action", "action": act, "result": res}
                return {"result": res, "tx_burst": tx_burst}
            return super().perform_action(act, p)

    # ---- X3-C 真实 368x448 XMC 8080 LCD 预览（懒启动）----
    def _ensure_x3c_lcd_booted(self, max_insns: int = 3_500_000) -> dict[str, Any]:
        if self.device_id != "x3c":
            return {"supported": False, "reason": "仅 X3-C 具备 XMC 8080 全机 LCD 预览"}
        if self._lcd_booted and self._lcd_bus is not None:
            return {
                "supported": True,
                "booted": True,
                "insns": self._lcd_machine.insn_count,
                "n_cmds": len(self._lcd_bus.cmds),
                "n_pixels": self._lcd_bus.n_pixels,
            }
        mods = _load_x3c_emu_modules()
        mach_mod = mods["machine"]
        demo = mods["demo"]
        from unicorn import UC_HOOK_MEM_WRITE

        # 构造内存镜像启动（不写盘）
        img_path = self.store.resolve_image_path("x3c")
        m = mach_mod.Machine(image=img_path, log_fn=lambda _s: None, trace=False)
        # 覆盖为当前内存固件（支持原厂/补丁切换）
        m.uc.mem_write(self._mod.BASE, self._image)
        demo["patch_option_bytes"](m)
        demo["patch_adc"](m, 2600)
        demo["patch_delays"](m)
        demo["map_xmc"](m)
        bus = demo["LcdBus"]()

        def wr(_uc, _access, address, _size, value, _user):
            if address == 0x6C000000:
                bus.write_addr0(value & 0xFF)
            elif address == 0x6C000001:
                bus.write_addr1(value & 0xFF)

        m.uc.hook_add(UC_HOOK_MEM_WRITE, wr, begin=0x6C000000, end=0x6C000002)
        m.boot()
        m.run(max_insns)
        self._lcd_machine = m
        self._lcd_bus = bus
        self._lcd_booted = True
        return {
            "supported": True,
            "booted": True,
            "insns": m.insn_count,
            "n_cmds": len(bus.cmds),
            "n_pixels": bus.n_pixels,
        }

    def _render_lcd_bus_png(self) -> bytes:
        bus = self._lcd_bus
        w, h = bus.w, bus.h
        rgb = bytearray(w * h * 3)
        fb = bus.fb
        for i in range(0, len(fb), 2):
            v = fb[i] | (fb[i + 1] << 8)
            o = (i // 2) * 3
            rgb[o] = ((v >> 11) & 0x1F) << 3
            rgb[o + 1] = ((v >> 5) & 0x3F) << 2
            rgb[o + 2] = (v & 0x1F) << 3
        return encode_rgb_png(w, h, bytes(rgb), compress_level=3)

    def get_screen(self, fmt: str = "json", **kwargs) -> tuple[Any, str]:
        boot_lcd = str(kwargs.get("boot_lcd", "0")).lower() in ("1", "true", "yes")
        with self._lock:
            if self.device_id == "x3c" and (boot_lcd or (fmt == "png" and self._lcd_booted)):
                lcd_info = self._ensure_x3c_lcd_booted()
                if fmt == "png" and self._lcd_bus is not None:
                    return self._render_lcd_bus_png(), "image/png"
            else:
                lcd_info = {
                    "supported": self.device_id == "x3c",
                    "booted": self._lcd_booted,
                    "n_cmds": len(self._lcd_bus.cmds) if self._lcd_bus else 0,
                    "n_pixels": self._lcd_bus.n_pixels if self._lcd_bus else 0,
                }

            if fmt == "png":
                if self.device_id == "x3c" and self._lcd_bus is not None:
                    return self._render_lcd_bus_png(), "image/png"
                return super().get_screen("png", **kwargs)

            return {
                "type": self.profile["screen_type"],
                "panel_style": self.panel_style,
                "device_id": self.device_id,
                "exec_mode": self.exec_mode,
                "width": 368 if self.device_id == "x3c" else 240,
                "height": 448 if self.device_id == "x3c" else 240,
                "lcd_emu": lcd_info,
                "png_url": "/api/sim/nodes/%s/screen?format=png&boot_lcd=1" % self.node_id,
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
                    "groups_state": self._export_groups_state(),
                    "supported_groups": list(protocol.GROUP_NAMES),
                    "key_enabled": self.key_enabled,
                    "anti_replay": self.anti_replay,
                    "anti_replay_active": self.is_anti_replay_active(),
                    "tx_id": self.tx_id,
                    "ar_ctr": self.ar_ctr,
                    "ar_epoch": self.ar_epoch,
                    "freq_offset_khz": self.freq_offset_khz(),
                    "dual_send": False if self.is_anti_replay_active() else True,
                    "firmware_mode": self.firmware_mode,
                    "firmware_version": self.firmware_version,
                    "patched_fw_version": self.effective_fw_version(),
                    "sync_hex": "0x%04X" % self.sync_word,
                    "pub_sync_hex": "0x%04X" % protocol.encode_public_sync(self.rf_id),
                    "modeling_lamp": self.modeling_lamp,
                    "led_dim": self.led_dim,
                    "led_cct": self.led_cct,
                    "tx_count": self.tx_count,
                },
            }, "application/json"

    def mcu_command(self, cmd: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        c = str(cmd or "regs").strip().lower()
        p = dict(params or {})
        with self._lock:
            if c == "boot_lcd":
                insns = max(500_000, min(8_000_000, int(p.get("insns") or 3_500_000)))
                info = self._ensure_x3c_lcd_booted(max_insns=insns)
                return {"ok": True, "cmd": c, "lcd_emu": info, "mcu": self.mcu_summary()}
            if c == "call_sync":
                sync = self.refresh_sync()
                return {
                    "ok": True,
                    "cmd": c,
                    "sync_hex": "0x%04X" % sync,
                    "trace": list(self.last_uc_trace),
                    "mcu": self.mcu_summary(),
                }
            if c == "run" and self._lcd_machine is not None:
                n = max(10_000, min(2_000_000, int(p.get("insns") or p.get("n") or 200_000)))
                self._lcd_machine.run(n)
                return {
                    "ok": True,
                    "cmd": c,
                    "insns": self._lcd_machine.insn_count,
                    "n_pixels": self._lcd_bus.n_pixels if self._lcd_bus else 0,
                    "mcu": self.mcu_summary(),
                }
            return super().mcu_command(c, p)

    def mcu_summary(self) -> dict[str, Any]:
        pc = "0x%08X" % self._lcd_machine.reg("PC") if self._lcd_machine else (
            "0x%08X" % self._mod.SEND_SHORT
        )
        insns = self._uc_insn_total + (self._lcd_machine.insn_count if self._lcd_machine else 0)
        return {
            "arch": "Cortex-M4 (AT32F435)",
            "pc": pc,
            "insn_count": insns,
            "lcd_booted": self._lcd_booted,
            "ram_watch": {
                "0x20000055_ID": self.rf_id,
                "0x20001080_KEY_ON": int(self.key_enabled),
            },
        }

    def close(self) -> None:
        with self._lock:
            self._lcd_machine = None
            self._lcd_bus = None
            self._lcd_booted = False
