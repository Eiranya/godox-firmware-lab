#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
智云 (Zhiyun) ZYBL 蓝牙常亮灯协议库（零外部依赖纯 Python）
==========================================================
整合圆桌专家 4 实证逆向成果（来源：ZY Vega 1.1.7 AAB / libzylink.so ARM64 反汇编、
MOLUS G60 (PL103) 8 条真实 TX/RX 抓包、MOLUS X100 与 FIVERAY M20C 实机驱动）：

- GATT Service: 0000fee9-0000-1000-8000-00805f9b34fb
- Write Char:   d44bc439-abfd-45a2-b575-925416129600
- Notify Char:  d44bc439-abfd-45a2-b575-925416129601
- 帧格式：[24 3C] [BodyLen:u16le] [MsgType:u16le][Seq:u16le][Cmd:u16le][Payload] [CRC16-XMODEM:u16le]
  * CRC-16/XMODEM 严格仅覆盖 Body（不含 24 3C 与 BodyLen），结果以小端序附于帧尾！
- 完整支持 3 套机型 Profile：
  1. PL103_DIRECT (MOLUS G60):    target=0x0000, op_write=0x01
  2. X100_M20C    (X100 / M20C):  target=0x8003 (X100) 或 0x8000 (M20C), op_write=0x01
  3. MESH_SDK     (配网后 SDK):   target=0x0001, op_write=0x33
- 支持全指令 0x1001..0x100B、0x0A01/0x0A02 原生 FX、暗态预置 CCT + 19B 极速单次闪光脉冲、流式解析器。
"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass
from enum import IntEnum
from typing import Dict, List, Optional

from .crc_utils import crc16_xmodem

ZHIYUN_SERVICE_UUID = "0000fee9-0000-1000-8000-00805f9b34fb"
ZHIYUN_WRITE_UUID = "d44bc439-abfd-45a2-b575-925416129600"
ZHIYUN_NOTIFY_UUID = "d44bc439-abfd-45a2-b575-925416129601"
ZHIYUN_COMPANY_ID = 0x0905
ZHIYUN_MESH_COMPANY_ID = 0x0059
ZHIYUN_MESH_VENDOR_MODEL = 0x0002
ZHIYUN_MAGIC = b"\x24\x3C"  # "$<"

ZHIYUN_MODEL_PREFIXES: Dict[str, str] = {
    "PL103": "MOLUS G60",
    "PL105": "MOLUS X100",
    "PL107": "MOLUS G100",
    "PL109": "MOLUS G200",
    "PLG105": "MOLUS G300",
    "PLG106": "MOLUS G200D",
    "PL0102": "MOLUS B100",
    "PL0104": "MOLUS B200",
    "PL0106": "MOLUS B300",
    "PL0108": "MOLUS B500",
    "PLX104": "MOLUS X60RGB",
    "PLX105": "MOLUS X60",
    "PLX108": "CINEPEER CX50",
    "PLX109": "CINEPEER CX50RGB",
    "PLX110": "MOLUS X100RGB",
    "PLX113": "MOLUS X200RGB",
    "PLX114": "MOLUS X200",
    "PLM103": "FIVERAY M20C",
    "PLM110": "FIVERAY M60 Ultra",
    "PL113": "CINEPEER C100",
}


@dataclass(frozen=True)
class ZhiyunProfile:
    """智云三类实测目标地址与操作码配置 Profile。"""
    name: str
    target: int
    op_write: int = 0x01
    op_read: int = 0x00


PROFILE_PL103_G60 = ZhiyunProfile("PL103_G60", target=0x0000, op_write=0x01)
PROFILE_X100 = ZhiyunProfile("X100", target=0x8003, op_write=0x01)
PROFILE_M20C = ZhiyunProfile("M20C", target=0x8000, op_write=0x01)
PROFILE_MESH_SDK = ZhiyunProfile("MESH_SDK", target=0x0001, op_write=0x33)


class ZhiyunCmd(IntEnum):
    REGISTER_DEFAULT_GROUP = 0x0006
    NATIVE_FX_MODE = 0x0A01
    NATIVE_FX_JSON = 0x0A02
    BRIGHTNESS = 0x1001
    CCT = 0x1002
    RGB = 0x1003
    HUE = 0x1004
    SATURATION = 0x1005
    CMY_FILTER = 0x1006
    CHROMATICITY = 0x1007
    SLEEP_POWER = 0x1008
    MAX_MODE = 0x1009
    HSI = 0x100A
    BRIGHTNESS_MODE = 0x100B
    IDENTIFY = 0x1101
    REMOTE_VOLTAGE = 0x1201
    REMOTE_FIRMWARE = 0x1202
    DEVICE_MODE = 0x1203
    LOCAL_VOLTAGE = 0x2001
    LOCAL_MTU = 0x2002
    DEVICE_INFO = 0x2003
    EXTRA_INFO = 0x2004
    DEVICE_ID = 0x2005
    FIRMWARE_VERSION = 0x8001


@dataclass(frozen=True)
class ZhiyunFrame:
    cmd: int
    seq: int
    payload: bytes = b""
    msg_type: int = 0x0100  # 0x0100 (00 01)=请求, 0x0001 (01 00)=响应

    def encode(self) -> bytes:
        body = struct.pack("<HHH", self.msg_type & 0xFFFF, self.seq & 0xFFFF, self.cmd & 0xFFFF) + self.payload
        crc = crc16_xmodem(body)
        return ZHIYUN_MAGIC + struct.pack("<H", len(body)) + body + struct.pack("<H", crc)

    @classmethod
    def decode(cls, raw: bytes) -> "ZhiyunFrame":
        if len(raw) < 12 or raw[:2] != ZHIYUN_MAGIC:
            raise ValueError("Invalid Zhiyun frame magic or too short")
        body_len = struct.unpack_from("<H", raw, 2)[0]
        if body_len < 6 or len(raw) != body_len + 6:
            raise ValueError(f"Zhiyun frame length mismatch: body_len={body_len}, total={len(raw)}")
        body = raw[4:-2]
        rx_crc = struct.unpack_from("<H", raw, len(raw) - 2)[0]
        calc_crc = crc16_xmodem(body)
        if rx_crc != calc_crc:
            raise ValueError(f"Zhiyun CRC16-XMODEM mismatch: expected=0x{calc_crc:04x}, got=0x{rx_crc:04x}")
        msg_type, seq, cmd = struct.unpack_from("<HHH", body, 0)
        return cls(cmd=cmd, seq=seq, payload=body[6:], msg_type=msg_type)


class ZhiyunStreamParser:
    """增量流式解析器，抗 BLE Notification 分片、粘包及噪声干扰。"""

    def __init__(self, max_body: int = 1024) -> None:
        self._buf = bytearray()
        self._max_body = max_body
        self.invalid_count = 0

    def reset(self) -> None:
        self._buf.clear()

    def feed(self, chunk: bytes) -> List[ZhiyunFrame]:
        self._buf.extend(chunk)
        frames: List[ZhiyunFrame] = []
        while len(self._buf) >= 2:
            pos = self._buf.find(ZHIYUN_MAGIC)
            if pos < 0:
                self._buf[:] = b"$" if self._buf[-1:] == b"$" else b""
                break
            if pos > 0:
                del self._buf[:pos]
            if len(self._buf) < 4:
                break
            body_len = struct.unpack_from("<H", self._buf, 2)[0]
            if not 6 <= body_len <= self._max_body:
                self.invalid_count += 1
                del self._buf[0]
                continue
            total = body_len + 6
            if len(self._buf) < total:
                break
            try:
                frames.append(ZhiyunFrame.decode(bytes(self._buf[:total])))
            except ValueError:
                self.invalid_count += 1
                del self._buf[0]
            else:
                del self._buf[:total]
        return frames


def zhiyun_func_payload(target: int, op: int, value_bytes: bytes) -> bytes:
    """功能命令通用载荷前缀：[target:u16le][op:u8][value...]。"""
    return struct.pack("<HB", target & 0xFFFF, op & 0xFF) + value_bytes


def zhiyun_cmd_brightness(
    brightness: Optional[float],
    *,
    seq: int = 1,
    target: int = 0x0000,
    op_write: int = 0x01,
    profile: Optional[ZhiyunProfile] = None,
) -> bytes:
    """亮度 0x1001 (19B 极速帧)：None=读查询，否则 float32 LE (0.0..100.0)。"""
    if profile is not None:
        target, op_write = profile.target, profile.op_write
    if brightness is None:
        payload = zhiyun_func_payload(target, 0x00, struct.pack("<f", 0.0))
    else:
        if not (0.0 <= brightness <= 100.0):
            raise ValueError("Zhiyun brightness must be 0..100")
        payload = zhiyun_func_payload(target, op_write, struct.pack("<f", float(brightness)))
    return ZhiyunFrame(ZhiyunCmd.BRIGHTNESS, seq, payload).encode()


def zhiyun_cmd_cct(
    kelvin: Optional[int],
    *,
    seq: int = 1,
    target: int = 0x0000,
    op_write: int = 0x01,
    profile: Optional[ZhiyunProfile] = None,
) -> bytes:
    """色温 0x1002 (17B)：None=读查询，否则 uint16 LE Kelvin (2500..10000)。"""
    if profile is not None:
        target, op_write = profile.target, profile.op_write
    if kelvin is None:
        payload = zhiyun_func_payload(target, 0x00, struct.pack("<H", 0))
    else:
        if not (2500 <= kelvin <= 10000):
            raise ValueError("Zhiyun CCT out of supported range 2500..10000K")
        payload = zhiyun_func_payload(target, op_write, struct.pack("<H", int(kelvin)))
    return ZhiyunFrame(ZhiyunCmd.CCT, seq, payload).encode()


def zhiyun_cmd_rgb(
    r: int,
    g: int,
    b: int,
    *,
    seq: int = 1,
    target: int = 0x0000,
    op_write: int = 0x01,
    profile: Optional[ZhiyunProfile] = None,
) -> bytes:
    """RGB 0x1003：u16le × 3。"""
    if profile is not None:
        target, op_write = profile.target, profile.op_write
    payload = zhiyun_func_payload(target, op_write, struct.pack("<HHH", r, g, b))
    return ZhiyunFrame(ZhiyunCmd.RGB, seq, payload).encode()


def zhiyun_cmd_hue(
    hue: float,
    *,
    seq: int = 1,
    target: int = 0x8000,
    op_write: int = 0x01,
    profile: Optional[ZhiyunProfile] = None,
) -> bytes:
    """单色相 Hue 0x1004 (M20C 实测)：float32 LE (0.0..360.0)。"""
    if profile is not None:
        target, op_write = profile.target, profile.op_write
    if not (0.0 <= hue <= 360.0):
        raise ValueError("Hue must be 0..360")
    payload = zhiyun_func_payload(target, op_write, struct.pack("<f", float(hue)))
    return ZhiyunFrame(ZhiyunCmd.HUE, seq, payload).encode()


def zhiyun_cmd_saturation(
    sat: float,
    *,
    seq: int = 1,
    target: int = 0x8000,
    op_write: int = 0x01,
    profile: Optional[ZhiyunProfile] = None,
) -> bytes:
    """单饱和度 Saturation 0x1005 (M20C 实测)：float32 LE (0.0..100.0)。"""
    if profile is not None:
        target, op_write = profile.target, profile.op_write
    if not (0.0 <= sat <= 100.0):
        raise ValueError("Saturation must be 0..100")
    payload = zhiyun_func_payload(target, op_write, struct.pack("<f", float(sat)))
    return ZhiyunFrame(ZhiyunCmd.SATURATION, seq, payload).encode()


def zhiyun_cmd_hsi(
    hue: float,
    sat: float,
    intensity: int,
    *,
    seq: int = 1,
    target: int = 0x0000,
    op_write: int = 0x01,
    profile: Optional[ZhiyunProfile] = None,
) -> bytes:
    """组合 HSI 0x100A：float32 hue + float32 sat + uint16 intensity。"""
    if profile is not None:
        target, op_write = profile.target, profile.op_write
    if not (0.0 <= hue <= 360.0 and 0.0 <= sat <= 100.0 and 0 <= intensity <= 100):
        raise ValueError("Invalid Zhiyun HSI params")
    payload = zhiyun_func_payload(target, op_write, struct.pack("<ffH", float(hue), float(sat), int(intensity)))
    return ZhiyunFrame(ZhiyunCmd.HSI, seq, payload).encode()


def zhiyun_cmd_chroma_xy(
    gamut: int,
    x: float,
    y: float,
    *,
    seq: int = 1,
    target: int = 0x0000,
    op_write: int = 0x01,
    profile: Optional[ZhiyunProfile] = None,
) -> bytes:
    """色度坐标 0x1007：u8 gamut + float32 x + float32 y。"""
    if profile is not None:
        target, op_write = profile.target, profile.op_write
    payload = zhiyun_func_payload(target, op_write, struct.pack("<Bff", gamut & 0xFF, float(x), float(y)))
    return ZhiyunFrame(ZhiyunCmd.CHROMATICITY, seq, payload).encode()


def zhiyun_cmd_sleep_power(
    value: int,
    *,
    seq: int = 1,
    target: int = 0x8003,
    op_write: int = 0x01,
    profile: Optional[ZhiyunProfile] = None,
) -> bytes:
    """休眠/电源 0x1008（通用安全关灯推荐使用 0x1001 = 0.0f）。"""
    if profile is not None:
        target, op_write = profile.target, profile.op_write
    payload = zhiyun_func_payload(target, op_write, bytes([value & 0xFF]))
    return ZhiyunFrame(ZhiyunCmd.SLEEP_POWER, seq, payload).encode()


def zhiyun_cmd_brightness_with_mode(
    brightness: float,
    device_mode: int,
    *,
    seq: int = 1,
    target: int = 0x0000,
    op_write: int = 0x01,
    profile: Optional[ZhiyunProfile] = None,
) -> bytes:
    """亮度+模式切换 0x100B：float32 brightness + int8 mode (0=OTHER,1=CCT,2=RGB,3=HSI,4=FX)。"""
    if profile is not None:
        target, op_write = profile.target, profile.op_write
    payload = zhiyun_func_payload(target, op_write, struct.pack("<fb", float(brightness), device_mode))
    return ZhiyunFrame(ZhiyunCmd.BRIGHTNESS_MODE, seq, payload).encode()


def zhiyun_cmd_native_fx_mode(control_mode: int, *, seq: int = 1) -> bytes:
    """原生固件特效播控 0x0A01：0=PLAY, 1=PAUSE, 2=STOP。"""
    return ZhiyunFrame(ZhiyunCmd.NATIVE_FX_MODE, seq, bytes([control_mode & 0xFF])).encode()


def zhiyun_cmd_native_fx_json(effect_obj: dict, *, seq: int = 1) -> bytes:
    """原生固件特效 JSON 下发 0x0A02 (<=270B 内联)。"""
    raw_json = json.dumps(effect_obj, separators=(",", ":")).encode("utf-8")
    if len(raw_json) > 270:
        raise ValueError(f"Inline 0x0A02 JSON exceeds 270 bytes ({len(raw_json)})")
    return ZhiyunFrame(ZhiyunCmd.NATIVE_FX_JSON, seq, raw_json).encode()


def zhiyun_cmd_identify(target: int = 0x0000, *, seq: int = 1) -> bytes:
    """寻灯闪烁 0x1101。"""
    return ZhiyunFrame(ZhiyunCmd.IDENTIFY, seq, struct.pack("<H", target & 0xFFFF)).encode()


def zhiyun_cmd_global_query(cmd: ZhiyunCmd, *, seq: int = 1) -> bytes:
    """无载荷全局查询：0x2001/0x2003/0x2005/0x8001。"""
    return ZhiyunFrame(cmd, seq, b"").encode()


def zhiyun_parse_adv_manufacturer_data(raw_md: bytes) -> dict:
    """解析智云广播 Manufacturer Data（含 2B Company ID 0x0905 LE）。"""
    if len(raw_md) < 5:
        raise ValueError("Zhiyun manufacturer data too short")
    company_id = struct.unpack_from("<H", raw_md, 0)[0]
    nul = raw_md.find(b"\x00", 2)
    if nul < 0 or nul + 1 >= len(raw_md):
        raise ValueError("Missing NUL-terminated generation string")
    generation = raw_md[2:nul].decode("ascii", errors="replace")
    id_len = raw_md[nul + 1]
    ident = raw_md[nul + 2 : nul + 2 + id_len]
    user_id = f"{crc16_xmodem(ident):04X}"
    return {
        "company_id": company_id,
        "generation": generation,
        "model": ZHIYUN_MODEL_PREFIXES.get(generation.upper(), "Unknown"),
        "identifier_hex": ident.hex(),
        "derived_user_id": user_id,
    }


def zhiyun_clamp_kelvin(kelvin: int) -> int:
    """将统一色温安全钳位至智云硬件支持范围 2500K..10000K。"""
    return max(2500, min(10000, int(kelvin)))


@dataclass(frozen=True)
class ZhiyunProgramStep:
    delay_ms: int
    description: str
    frame: bytes


def build_zhiyun_flash_pulse_sequence(
    *,
    cct_kelvin: int = 5600,
    baseline_brightness: float = 0.0,
    peak_brightness: float = 100.0,
    pulse_ms: int = 100,
    target: int = 0x0000,
    op_write: int = 0x01,
    seq_start: int = 10,
) -> List[ZhiyunProgramStep]:
    """暗态预置 CCT + 19B 极速单次闪光脉冲序列（避免触发瞬间双事务 >115ms 延迟）。"""
    k = zhiyun_clamp_kelvin(cct_kelvin)
    return [
        ZhiyunProgramStep(
            0,
            f"预置色温 {k}K (暗态预定位)",
            zhiyun_cmd_cct(k, seq=seq_start, target=target, op_write=op_write),
        ),
        ZhiyunProgramStep(
            40,
            f"置待命底光 {baseline_brightness}%",
            zhiyun_cmd_brightness(baseline_brightness, seq=seq_start + 1, target=target, op_write=op_write),
        ),
        ZhiyunProgramStep(
            200,
            f"快门脉冲上升沿 -> {peak_brightness}% (19B 极速帧)",
            zhiyun_cmd_brightness(peak_brightness, seq=seq_start + 2, target=target, op_write=op_write),
        ),
        ZhiyunProgramStep(
            pulse_ms,
            f"脉冲结束下降沿 -> {baseline_brightness}%",
            zhiyun_cmd_brightness(baseline_brightness, seq=seq_start + 3, target=target, op_write=op_write),
        ),
    ]
