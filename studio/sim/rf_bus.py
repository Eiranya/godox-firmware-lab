# -*- coding: utf-8 -*-
"""VirtualRFBus — 神牛 2.4G 虚拟空气总线。

模拟 CC2500 空中广播信道：
- 发送端发出 AirFrame（频道 CH 1..32、16 位硬件 SYNC 字、2~4 字节 payload）；
- 总线逐台遍历影棚内所有其他节点：
  1. 若节点为引闪器（TX 端）或 muted：标记 status = "muted"
  2. 若接收频道 != 发送频道：标记 status = "blocked_channel"（射频频率不重合）
  3. 若接收 SYNC != 发送 SYNC：标记 status = "blocked_sync"（CC2500 硬件同步字层直接丢弃！）
  4. 频道与 SYNC 均匹配：标记 status = "accepted"，调用目标节点真机/模型接收处理，产出效果
     ("flash" | "beep" | "power_sync" | "model_lamp" | "none")。
- 保留最近 500 条环形抓包日志，供前端实时抓包监视器消费。
"""
from __future__ import annotations

import os
import sys
import threading
import time
from collections import deque
from datetime import datetime
from typing import Any

from . import protocol
from .firmware_store import REPO_ROOT

_KEYPATCH_DIR = os.path.join(REPO_ROOT, "keypatch")
if _KEYPATCH_DIR not in sys.path:
    sys.path.insert(0, _KEYPATCH_DIR)
import antireplay  # noqa: E402


class _ReplayAttackerProxy:
    """虚拟重放攻击发射端占位节点（ESP32-S3 SDR / HackRF）。"""

    def __init__(self, mode: str, label: str, key: int | None = None, rf_id: int | None = None):
        self.node_id = "__attacker_%s__" % mode
        self.device_id = mode
        self.label = label
        self.firmware_mode = "attacker"
        self.key = key
        self.rf_id = rf_id
        self.kind = "trigger"

    def is_anti_replay_active(self) -> bool:
        return False


class VirtualRFBus:
    """线程安全的 2.4G 虚拟空中总线与 500 条环形抓包器（含 3 层 SPECK-64/128 抗重放物理/链路层验证）。"""

    def __init__(self, maxlen: int = 500):
        self._lock = threading.RLock()
        self._seq = 0
        self._log: deque[dict[str, Any]] = deque(maxlen=max(50, int(maxlen)))
        self._stats = {
            "total_frames": 0,
            "accepted": 0,
            "blocked_sync": 0,
            "blocked_channel": 0,
            "blocked_antireplay": 0,
            "blocked_replay": 0,
            "blocked_mac": 0,
            "blocked_esp_phy": 0,
            "muted": 0,
        }

    def broadcast(
        self,
        tx_node,
        channel: int,
        sync: int,
        payload: bytes,
        nodes: list,
        *,
        burst_tag: str = "single",
        uc_source: str = "unicorn",
        tx_trace: list[str] | None = None,
        is_replay_attack: bool = False,
        attack_mode: str = "",
        replay_meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ch = protocol.clamp_channel(channel)
        sync_int = int(sync) & 0xFFFF
        raw_payload = bytes(payload)

        ar_active_tx = (
            not is_replay_attack
            and callable(getattr(tx_node, "is_anti_replay_active", None))
            and bool(tx_node.is_anti_replay_active())
        )

        ar_ctr: int | None = None
        ar_tx_id: int | None = None
        ar_epoch: int | None = None
        if is_replay_attack and isinstance(replay_meta, dict):
            anti_replay_frame = bool(replay_meta.get("anti_replay"))
            on_air_payload = raw_payload
            plaintext_hex = str(replay_meta.get("plaintext_hex") or raw_payload.hex().upper())
            pktlen = int(replay_meta.get("pktlen") or len(on_air_payload))
            white_data = bool(replay_meta.get("white_data"))
            airtime_us = float(
                replay_meta.get("airtime_us")
                or (antireplay.AIRTIME_250K_12B_4PRE_US if anti_replay_frame else 384.0)
            )
            freq_offset_khz = int(replay_meta.get("freq_offset_khz") or 0)
            ar_ctr = replay_meta.get("ar_ctr")
            ar_tx_id = replay_meta.get("ar_tx_id")
            ar_epoch = replay_meta.get("ar_epoch")
            base_dec = protocol.decode_frame(bytes.fromhex(plaintext_hex)) if plaintext_hex else protocol.decode_frame(raw_payload)
            decoded = dict(base_dec)
            if anti_replay_frame:
                decoded["summary"] = "[重放 %s · 12B SPECK CTR#%s] %s" % (
                    attack_mode.upper() or "REPLAY",
                    ar_ctr if ar_ctr is not None else "?",
                    base_dec.get("summary", ""),
                )
            else:
                decoded["summary"] = "[重放 %s · 4B 明文] %s" % (
                    attack_mode.upper() or "REPLAY",
                    base_dec.get("summary", ""),
                )
        elif ar_active_tx:
            frame12, ctr_val, p4 = tx_node.pack_antireplay_frame(raw_payload, channel=ch)
            anti_replay_frame = True
            on_air_payload = frame12
            plaintext_hex = p4.hex().upper()
            pktlen = antireplay.SECURE_PKTLEN
            white_data = True
            airtime_us = antireplay.AIRTIME_250K_12B_4PRE_US
            freq_offset_khz = int(tx_node.freq_offset_khz())
            ar_ctr = int(ctr_val)
            ar_tx_id = int(getattr(tx_node, "tx_id", 0)) & 0x03
            ar_epoch = int(getattr(tx_node, "ar_epoch", 1))
            base_dec = protocol.decode_frame(p4)
            decoded = dict(base_dec)
            decoded["summary"] = "[12B SPECK CTR#%d TX%d %+dkHz] %s" % (
                ar_ctr, ar_tx_id, freq_offset_khz, base_dec.get("summary", ""),
            )
            if burst_tag in ("single", "key_frame"):
                burst_tag = "antireplay_frame"
        else:
            anti_replay_frame = False
            on_air_payload = raw_payload
            plaintext_hex = raw_payload.hex().upper()
            pktlen = len(raw_payload)
            white_data = False
            airtime_us = 384.0
            freq_offset_khz = 0
            decoded = protocol.decode_frame(raw_payload)

        sync_kind, sync_label = protocol.classify_sync(
            sync_int,
            getattr(tx_node, "key", None),
            rf_id=getattr(tx_node, "rf_id", None),
        )
        base_freq_mhz = protocol.channel_to_freq_mhz(ch)
        freq_mhz = round(base_freq_mhz + (freq_offset_khz / 1000.0), 3)
        now = time.time()
        ts_iso = datetime.fromtimestamp(now).astimezone().isoformat(timespec="milliseconds")

        with self._lock:
            self._seq += 1
            seq = self._seq

        frame: dict[str, Any] = {
            "seq": seq,
            "ts": round(now * 1000),
            "ts_iso": ts_iso,
            "tx_node_id": tx_node.node_id,
            "tx_device": tx_node.device_id,
            "tx_label": tx_node.label,
            "tx_firmware_mode": tx_node.firmware_mode,
            "channel": ch,
            "freq_mhz": freq_mhz,
            "freq_offset_khz": freq_offset_khz,
            "sync": sync_int,
            "sync_hex": "0x%04X" % sync_int,
            "sync1_hex": "0x%02X" % ((sync_int >> 8) & 0xFF),
            "sync0_hex": "0x%02X" % (sync_int & 0xFF),
            "sync_kind": sync_kind,
            "sync_label": sync_label,
            "payload_hex": on_air_payload.hex().upper(),
            "plaintext_hex": plaintext_hex,
            "pktlen": pktlen,
            "white_data": white_data,
            "airtime_us": airtime_us,
            "anti_replay": anti_replay_frame,
            "ar_ctr": ar_ctr,
            "ar_tx_id": ar_tx_id,
            "ar_epoch": ar_epoch,
            "is_replay_attack": bool(is_replay_attack),
            "attack_mode": attack_mode or None,
            "source_seq": (replay_meta or {}).get("source_seq") if is_replay_attack else None,
            "decoded": decoded,
            "burst_tag": burst_tag,
            "uc_source": uc_source,
            "tx_trace": list(tx_trace or []),
            "deliveries": [],
        }

        deliveries: list[dict[str, Any]] = []
        c_acc = c_bsync = c_bch = c_bar = c_breplay = c_bmac = c_muted = 0

        for rx in nodes:
            if rx.node_id == tx_node.node_id:
                continue
            rx_ch = protocol.clamp_channel(rx.channel)
            rx_sync = int(rx.sync_word) & 0xFFFF
            rx_ar = bool(
                callable(getattr(rx, "is_anti_replay_active", None))
                and rx.is_anti_replay_active()
            )
            base_entry = {
                "node_id": rx.node_id,
                "device_id": rx.device_id,
                "label": rx.label,
                "kind": rx.kind,
                "rx_channel": rx_ch,
                "rx_sync": rx_sync,
                "rx_sync_hex": "0x%04X" % rx_sync,
                "rx_exec_mode": rx.exec_mode,
                "rx_anti_replay": rx_ar,
            }

            if rx.muted or rx.kind == "trigger":
                c_muted += 1
                reason = "节点已静音" if rx.muted else "引闪器(TX端不响应闪光帧)"
                deliveries.append({
                    **base_entry,
                    "status": "muted",
                    "effect": "none",
                    "reason": reason,
                    "detail": {},
                })
                continue

            if rx_ch != ch:
                c_bch += 1
                deliveries.append({
                    **base_entry,
                    "status": "blocked_channel",
                    "effect": "none",
                    "reason": "频道不匹配 (TX CH%02d %.1fMHz ≠ RX CH%02d %.1fMHz)" % (
                        ch, base_freq_mhz, rx_ch, protocol.channel_to_freq_mhz(rx_ch)
                    ),
                    "detail": {},
                })
                continue

            if rx_sync != sync_int:
                c_bsync += 1
                deliveries.append({
                    **base_entry,
                    "status": "blocked_sync",
                    "effect": "none",
                    "reason": "CC2500 硬件同步字拦截 (TX 0x%04X ≠ RX 0x%04X)" % (sync_int, rx_sync),
                    "detail": {},
                })
                continue

            # 3 层抗重放物理层 / 密码学层门禁
            if anti_replay_frame and not rx_ar:
                c_bar += 1
                deliveries.append({
                    **base_entry,
                    "status": "blocked_antireplay",
                    "effect": "none",
                    "reason": "抗重放物理层隔离 (12B 白化/频偏 %+dkHz 安全帧 ≠ 普通 4B 接收)" % freq_offset_khz,
                    "detail": {"pktlen": pktlen, "white_data": white_data, "freq_offset_khz": freq_offset_khz},
                })
                continue

            if not anti_replay_frame and rx_ar:
                c_bar += 1
                deliveries.append({
                    **base_entry,
                    "status": "blocked_antireplay",
                    "effect": "none",
                    "reason": "灯端已开启抗重放保护，拒绝普通 4B 未白化明文帧",
                    "detail": {"rx_anti_replay": True, "pktlen": pktlen},
                })
                continue

            if anti_replay_frame and rx_ar:
                rx_off = int(rx.freq_offset_khz())
                if rx_off != freq_offset_khz:
                    c_bar += 1
                    deliveries.append({
                        **base_entry,
                        "status": "blocked_antireplay",
                        "effect": "none",
                        "reason": "密钥频偏隔离 (TX %+dkHz ≠ RX %+dkHz)" % (freq_offset_khz, rx_off),
                        "detail": {"tx_offset_khz": freq_offset_khz, "rx_offset_khz": rx_off},
                    })
                    continue

                ver = rx.verify_antireplay_frame(on_air_payload, channel=ch)
                if not ver.get("accepted"):
                    v_reason = str(ver.get("reason") or "replay_detected")
                    if v_reason == "resync_armed":
                        deliveries.append({
                            **base_entry,
                            "status": "resync_armed",
                            "effect": "none",
                            "reason": "KeeLoq 重同步待确认 (CTR=%d 超窗 >4096，等待紧邻帧 CTR+1)" % int(ver.get("ctr") or 0),
                            "detail": ver,
                        })
                    elif v_reason == "replay_detected":
                        c_breplay += 1
                        deliveries.append({
                            **base_entry,
                            "status": "blocked_replay",
                            "effect": "atk_alarm",
                            "reason": "重放攻击拦截！触发 ATK 告警 (CTR=%d <= last=%d, TX_ID=%d)" % (
                                int(ver.get("ctr") or 0),
                                int(ver.get("last_ctr") or 0),
                                int(ver.get("tx_id") or 0),
                            ),
                            "detail": {**ver, "atk_alarm": True},
                        })
                    else:
                        c_bmac += 1
                        deliveries.append({
                            **base_entry,
                            "status": "blocked_mac",
                            "effect": "atk_alarm",
                            "reason": "SPECK-64/128 32-bit MAC 验签失败！篡改帧拦截并触发 ATK 告警 (%s)" % v_reason,
                            "detail": {**ver, "atk_alarm": True},
                        })
                    continue

                plain4 = bytes(ver["payload4"])
                rx_frame = dict(
                    frame,
                    payload_hex=plain4.hex().upper(),
                    decoded=protocol.decode_frame(plain4),
                )
                rx_res = rx.on_rf_receive(rx_frame)
                c_acc += 1
                resync_prefix = "KeeLoq 双帧重同步成功！· " if ver.get("reason") == "resync_ok" else ""
                base_reason = rx_res.get("reason") or (
                    "SPECK 验签通过 (CTR=%d TX_ID=%d)" % (int(ver["ctr"]), int(ver["tx_id"]))
                )
                detail = dict(rx_res.get("detail") or {})
                detail.update({
                    "ar_ctr": int(ver["ctr"]),
                    "tx_id": int(ver["tx_id"]),
                    "resync_ok": ver.get("reason") == "resync_ok",
                    "decrypted_hex": plain4.hex().upper(),
                })
                deliveries.append({
                    **base_entry,
                    "status": "accepted",
                    "effect": rx_res.get("effect", "none"),
                    "reason": resync_prefix + base_reason,
                    "detail": detail,
                })
                continue

            # 普通模式：频道与 16 位硬件 SYNC 字均匹配 -> 递交给接收端真机/模型处理
            rx_res = rx.on_rf_receive(frame)
            c_acc += 1
            deliveries.append({
                **base_entry,
                "status": "accepted",
                "effect": rx_res.get("effect", "none"),
                "reason": rx_res.get("reason") or (
                    "SYNC 匹配 0x%04X @ CH%02d (%.1f MHz)" % (sync_int, ch, base_freq_mhz)
                ),
                "detail": rx_res.get("detail") or {},
            })

        frame["deliveries"] = deliveries
        with self._lock:
            self._log.append(frame)
            self._stats["total_frames"] += 1
            self._stats["accepted"] += c_acc
            self._stats["blocked_sync"] += c_bsync
            self._stats["blocked_channel"] += c_bch
            self._stats["blocked_antireplay"] += c_bar
            self._stats["blocked_replay"] += c_breplay
            self._stats["blocked_mac"] += c_bmac
            self._stats["muted"] += c_muted
        return frame

    def replay_attack(
        self,
        nodes: list,
        *,
        mode: str = "hackrf",
        frame_seq: int | None = None,
        tamper: bool = False,
    ) -> dict[str, Any]:
        """交互式重放攻击模拟器：支持 esp_sdr（403.2us 物理上限）与 hackrf（完整 12B 录包重放）。"""
        atk_mode = str(mode or "hackrf").strip().lower()
        if atk_mode in ("esp", "esp32", "esp-sdr", "esp_sdr"):
            atk_mode = "esp_sdr"
        elif atk_mode in ("hackrf", "sdr", "cc2500"):
            atk_mode = "hackrf"
        else:
            raise ValueError("不支持的重放攻击模式: %s（可选 esp_sdr / hackrf）" % mode)

        with self._lock:
            items = list(self._log)
        src: dict[str, Any] | None = None
        if frame_seq is not None and int(frame_seq) > 0:
            want_seq = int(frame_seq)
            for f in reversed(items):
                if f.get("seq") == want_seq:
                    src = f
                    break
        else:
            for f in reversed(items):
                if not f.get("is_replay_attack"):
                    src = f
                    break
        if src is None:
            raise ValueError("暂无可重放的历史抓包帧，请先点击引闪器 TEST 发射一帧")

        airtime_us = float(
            src.get("airtime_us")
            or (antireplay.AIRTIME_250K_12B_4PRE_US if src.get("anti_replay") else 384.0)
        )
        raw_bytes = bytes.fromhex(src["payload_hex"])
        if tamper and len(raw_bytes) > 0:
            ba = bytearray(raw_bytes)
            ba[-1] ^= 0x01
            raw_bytes = bytes(ba)

        # 物理层反制：ESP32-S3 esp32_iq_tx 片上 IQ 发射缓冲上限仅 403.2us
        if atk_mode == "esp_sdr" and airtime_us > antireplay.ESP32_IQ_TX_LIMIT_US:
            now = time.time()
            ts_iso = datetime.fromtimestamp(now).astimezone().isoformat(timespec="milliseconds")
            reason = "ESP32-S3 403.2us IQ 缓冲溢出"
            detail_reason = "%s（目标 12B 安全帧空口 %.1fus > %.1fus 硬上限，物理发射失败）" % (
                reason, airtime_us, antireplay.ESP32_IQ_TX_LIMIT_US
            )
            with self._lock:
                self._seq += 1
                seq = self._seq
                atk_frame: dict[str, Any] = {
                    "seq": seq,
                    "ts": round(now * 1000),
                    "ts_iso": ts_iso,
                    "tx_node_id": "__attacker_esp_sdr__",
                    "tx_device": "esp_sdr",
                    "tx_label": "ESP32-S3 SDR (50元重放器)",
                    "tx_firmware_mode": "attacker",
                    "channel": src["channel"],
                    "freq_mhz": src["freq_mhz"],
                    "freq_offset_khz": src.get("freq_offset_khz", 0),
                    "sync": src["sync"],
                    "sync_hex": src["sync_hex"],
                    "sync1_hex": src["sync1_hex"],
                    "sync0_hex": src["sync0_hex"],
                    "sync_kind": src["sync_kind"],
                    "sync_label": src["sync_label"],
                    "payload_hex": raw_bytes.hex().upper(),
                    "plaintext_hex": src.get("plaintext_hex", ""),
                    "pktlen": int(src.get("pktlen") or len(raw_bytes)),
                    "white_data": bool(src.get("white_data")),
                    "airtime_us": airtime_us,
                    "anti_replay": bool(src.get("anti_replay")),
                    "ar_ctr": src.get("ar_ctr"),
                    "ar_tx_id": src.get("ar_tx_id"),
                    "ar_epoch": src.get("ar_epoch"),
                    "is_replay_attack": True,
                    "attack_mode": "esp_sdr",
                    "attack_blocked_phy": True,
                    "source_seq": src["seq"],
                    "decoded": {"kind": "attack_blocked", "summary": detail_reason},
                    "burst_tag": "replay_esp_blocked",
                    "uc_source": "phy_limit",
                    "tx_trace": [detail_reason],
                    "deliveries": [],
                }
                self._log.append(atk_frame)
                self._stats["total_frames"] += 1
                self._stats["blocked_esp_phy"] += 1
            return {
                "ok": True,
                "attack_mode": "esp_sdr",
                "transmitted": False,
                "physically_blocked": True,
                "airtime_us": airtime_us,
                "limit_us": antireplay.ESP32_IQ_TX_LIMIT_US,
                "reason": reason,
                "detail": detail_reason,
                "source_seq": src["seq"],
                "frame": atk_frame,
            }

        # HackRF（或针对 4B 非保护帧 <= 403.2us 的 ESP-SDR）：原样重放录制字节到空中总线
        label = "ESP32-S3 SDR 重放" if atk_mode == "esp_sdr" else ("HackRF 篡改重放" if tamper else "HackRF 录包重放")
        proxy = _ReplayAttackerProxy(atk_mode, label)
        btag = "replay_esp" if atk_mode == "esp_sdr" else ("replay_hackrf_tamper" if tamper else "replay_hackrf")
        atk_frame = self.broadcast(
            proxy,
            channel=src["channel"],
            sync=src["sync"],
            payload=raw_bytes,
            nodes=nodes,
            burst_tag=btag,
            uc_source="replay_attack",
            tx_trace=["Replay #%d (%s, %dB, %.1fus)" % (src["seq"], atk_mode, len(raw_bytes), airtime_us)],
            is_replay_attack=True,
            attack_mode=atk_mode,
            replay_meta={
                "anti_replay": bool(src.get("anti_replay")),
                "plaintext_hex": src.get("plaintext_hex", ""),
                "pktlen": int(src.get("pktlen") or len(raw_bytes)),
                "white_data": bool(src.get("white_data")),
                "airtime_us": airtime_us,
                "freq_offset_khz": int(src.get("freq_offset_khz") or 0),
                "ar_ctr": src.get("ar_ctr"),
                "ar_tx_id": src.get("ar_tx_id"),
                "ar_epoch": src.get("ar_epoch"),
                "source_seq": src["seq"],
            },
        )
        blocked_cnt = sum(
            1 for d in atk_frame["deliveries"]
            if d["status"] in ("blocked_replay", "blocked_mac", "blocked_antireplay")
        )
        accepted_cnt = sum(
            1 for d in atk_frame["deliveries"]
            if d["status"] == "accepted" and d.get("effect") != "none"
        )
        return {
            "ok": True,
            "attack_mode": atk_mode,
            "transmitted": True,
            "physically_blocked": False,
            "airtime_us": airtime_us,
            "limit_us": antireplay.ESP32_IQ_TX_LIMIT_US,
            "source_seq": src["seq"],
            "tampered": bool(tamper),
            "blocked_count": blocked_cnt,
            "triggered_count": accepted_cnt,
            "frame": atk_frame,
        }

    def get_log(self, limit: int = 100, since_seq: int = 0) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._log)
        if since_seq > 0:
            items = [f for f in items if f["seq"] > since_seq]
        lim = max(1, min(500, int(limit)))
        return items[-lim:]

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {
                **self._stats,
                "buffered": len(self._log),
                "last_seq": self._seq,
            }

    def clear(self) -> None:
        with self._lock:
            self._log.clear()
            for k in self._stats:
                self._stats[k] = 0
