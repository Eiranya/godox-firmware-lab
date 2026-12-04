#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
斯丹德 (Sidande / PHOTOOLEX) BLE 蓝牙常亮灯协议库（零外部依赖纯 Python）
========================================================================
整合圆桌专家 5 实证逆向成果（来源：官方 com.sidande v1.3.2 UniApp 明文 JS 源码）：

1. 新协议 SIS ("55AA" + CRC-16/MODBUS LE)
   - Service: 0000A002-0000-1000-8000-00805F9B34FB
   - Write:   0000C304-0000-1000-8000-00805F9B34FB
   - Notify:  0000C305-0000-1000-8000-00805F9B34FB
   - 帧格式：[55 AA] [TargetAddr=03] [CmdType] [DataLen:u16be] [Payload:NB] [CRC16_MODBUS:u16le]
   - 支持 5B 标准与 FS/LCP 13B 控灯载荷：
     * Mode 1: CCT + G/M 偏移 (FS/L8H, FS/LAJ)
     * Mode 2: HSI（已修复官方 JS 中 hue=256 边界 Bug -> 正确大端 0x01 0x00！）
     * Mode 3: 全 9 组预设 FX + FS/LCP 彩虹自定义 (8,4) / 流光自定义 (9,4) + 1~24Hz 高频频闪
     * Mode 4: MY 机身收藏 (0x1D 保存 / 0x1E 查询 / 0x1F 删除)
     * Mode 5: MIC 声控拾音 (FS/LCP)
     * Mode 6: STA 静态色预设 (FS/LDB Z25)
   - 完整解码：心跳 0x30、设备信息 0x21、旋钮解锁 0x22、OTA 启动 0x70、广播 & NFC 一碰连、流式解析器
2. 旧协议 Nor_Photo (Nordic UART 6B Little-Endian + XOR)
   - Service: 6E400001-B5A3-F393-E0A9-E50E24DCCA9E
   - Write:   6E400002-B5A3-F393-E0A9-E50E24DCCA9E
   - 帧格式：[Cmd:1B] [Value:u32le] [XOR:1B]
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from .crc_utils import crc16_modbus, xor_checksum

# =============================================================================
# 1. GATT UUID 与协议常量
# =============================================================================

SIS_SERVICE_UUID = "0000A002-0000-1000-8000-00805F9B34FB"
SIS_WRITE_CHAR_UUID = "0000C304-0000-1000-8000-00805F9B34FB"
SIS_NOTIFY_CHAR_UUID = "0000C305-0000-1000-8000-00805F9B34FB"
SIS_ANDROID_MTU = 512

NOR_SERVICE_UUID = "6E400001-B5A3-F393-E0A9-E50E24DCCA9E"
NOR_WRITE_CHAR_UUID = "6E400002-B5A3-F393-E0A9-E50E24DCCA9E"
NOR_NOTIFY_CHAR_UUID = "6E400003-B5A3-F393-E0A9-E50E24DCCA9E"

SIS_SYNC_HEADER = b"\x55\xAA"
SIS_DEFAULT_TARGET_ADDR = 0x03

# SIS 命令字
CMD_LIGHT_CONTROL = 0x01
CMD_QUERY_CURRENT_MODE = 0x06
CMD_QUERY_CCT = 0x07
CMD_QUERY_HSI = 0x08
CMD_QUERY_FX = 0x09
CMD_QUERY_EXT_MODE = 0x0A
CMD_MY_MODE_SAVE = 0x1D
CMD_MY_MODE_LIST = 0x1E
CMD_MY_MODE_DELETE = 0x1F
CMD_QUERY_DEVICE_INFO = 0x21
CMD_KNOB_UNLOCK = 0x22
CMD_STUDIO_MODE_ACK = 0x23
CMD_HEARTBEAT = 0x30
CMD_OTA_START = 0x70
CMD_OTA_DATA = 0x71
CMD_OTA_TRANSFER_DONE = 0x72
CMD_OTA_INSTALL_RESULT = 0x73

# 灯光工作模式
MODE_CCT = 1
MODE_HSI = 2
MODE_FX = 3
MODE_MY = 4
MODE_MIC = 5
MODE_STA = 6

SPEED_MS_TABLE: Dict[int, str] = {
    0: "20ms", 1: "40ms", 2: "100ms", 3: "200ms",
    4: "300ms", 5: "400ms", 6: "500ms", 7: "600ms",
}
DIRECTION_TABLE: Dict[int, str] = {0: "向下 (Face Down)", 1: "向上 (Face Up)"}
STROBE_FREQ_TABLE: Dict[int, str] = {
    0: "OFF", 1: "1Hz", 2: "4Hz", 3: "8Hz", 4: "12Hz",
    5: "14Hz", 6: "16Hz", 7: "18Hz", 8: "20Hz", 9: "22Hz", 10: "24Hz",
}
FLOW_COLOR_PALETTE: Dict[int, Tuple[str, str]] = {
    0: ("红色", "#FF0000"),
    1: ("黄色", "#FF9900"),
    2: ("蓝色", "#006AFF"),
    3: ("绿色", "#00D420"),
    4: ("青色", "#00E1FF"),
    5: ("橙色", "#FF5900"),
    6: ("紫色", "#FF00F6"),
    7: ("黑色/灭", "#434343"),
}
FLOW_LIGHT_MODE_TABLE: Dict[int, str] = {
    0: "跑马 (Marquee)",
    1: "静态常亮 (Static)",
    2: "呼吸 (Breathing)",
    3: "频闪 (Stroboscopic)",
}
STA_MODE_TABLE: Dict[int, Tuple[str, str]] = {
    0: ("2700K", "#F2BE89"),
    1: ("6500K", "#E4EBF2"),
    2: ("蓝色", "#009DFF"),
    3: ("红色", "#FF1717"),
    4: ("橙色", "#FF6202"),
}

FX_COMMON_FULL_COLOR: Dict[Tuple[int, int], str] = {
    (1, 1): "闪光1 (Flash1)",
    (1, 2): "闪光2 (Flash2)",
    (1, 3): "电视屏幕光 (TV Screen)",
    (2, 1): "蜡烛 (Candle)",
    (2, 2): "火焰1 (Flame1)",
    (2, 3): "火焰2 (Flame2)",
    (3, 1): "警车/警示1 (Police/Warning1)",
    (3, 2): "救护车/警示2 (Ambulance/Warning2)",
    (3, 3): "消防车/警示3 (FireTruck/Warning3)",
    (4, 1): "频闪1 (Strobe1)",
    (4, 2): "频闪2 (Strobe2)",
    (4, 3): "频闪3 (Strobe3)",
    (5, 1): "慢速渐变 (Slow Fade)",
    (5, 2): "中速渐变 (Medium Fade)",
    (5, 3): "快速渐变 (Fast Fade)",
    (6, 1): "烟花1 (Firework1)",
    (6, 2): "烟花2 (Firework2)",
    (6, 3): "烟花3 (Firework3)",
    (7, 1): "俱乐部1 (Club1)",
    (7, 2): "俱乐部2 (Club2)",
    (7, 3): "浪漫 (Romantic)",
    (8, 1): "彩虹1 (FS/LCP) / 落日橙",
    (8, 2): "彩虹2 (FS/LCP) / 水星蓝",
    (8, 3): "彩虹3 (FS/LCP) / 暖黄",
    (8, 4): "彩虹自定义 (FS/LCP) / 正白",
    (9, 1): "黎明 (FS/LCP)",
    (9, 2): "日落 (FS/LCP)",
    (9, 3): "晴空 (FS/LCP)",
    (9, 4): "流光自定义 (FS/LCP)",
}

FX_CCT_BI_COLOR: Dict[Tuple[int, int], str] = {
    (1, 1): "闪光1 (Flash1)",
    (1, 2): "闪光2 (Flash2)",
    (1, 3): "电视屏幕光 (TV Screen)",
    (2, 1): "蜡烛 (Candle)",
    (2, 2): "火焰1 (Flame1)",
    (2, 3): "火焰2 (Flame2)",
    (3, 1): "坏灯泡1 (Bad Bulb1)",
    (3, 2): "坏灯泡2 (Bad Bulb2)",
    (3, 3): "坏灯泡3 (Bad Bulb3)",
    (4, 1): "频闪1 (Strobe1)",
    (4, 2): "频闪2 (Strobe2)",
    (4, 3): "频闪3 (Strobe3)",
    (5, 1): "烟花1 (Firework1)",
    (5, 2): "烟花2 (Firework2)",
    (5, 3): "烟花3 (Firework3)",
}


# =============================================================================
# 2. 广播与 NFC 发现解析
# =============================================================================

@dataclass
class SidandeAdvertisement:
    protocol: str  # "SIS" | "NOR_PHOTO"
    device_name: str
    product_series: str
    product_type: str
    product_category: str
    internal_model: Optional[str] = None
    bluetooth_mac: Optional[str] = None
    is_support_com_control: bool = False
    is_support_max_brightness: bool = False
    is_support_knob_unlock: bool = False
    is_support_studio_mode: bool = False

    @property
    def is_lcp(self) -> bool:
        return self.product_series == "FS" and self.product_type == "LCP"


def parse_advertisement(device_name: str, advertis_data: Optional[bytes] = None) -> Optional[SidandeAdvertisement]:
    """解析斯丹德 BLE 广播名与 Manufacturer Data。"""
    if not device_name:
        return None
    if device_name.startswith("SIS"):
        if len(device_name) < 9:
            raise ValueError(f"SIS 设备名长度不足 9 字节: {device_name!r}")
        protocol = "SIS"
        series = device_name[3:5]
        ptype = device_name[6:9]
        category = device_name[6:7]
    elif device_name.startswith("Nor_Photo"):
        protocol = "NOR_PHOTO"
        ptype = device_name[0:9]
        if device_name.endswith("_COB"):
            series = "COB"
        elif device_name.endswith("_CCT"):
            series = "CCT"
        else:
            series = "FULL"
        category = "L"
    else:
        return None

    internal_model = None
    if series == "PB" and ptype in {"C9G", "C9H", "C9J", "C9K", "C9L", "C9M", "C9N", "C9P", "C9Q", "C9R"}:
        internal_model = "CD108"
    elif series == "PB" and ptype == "A9V":
        internal_model = "BS180"
    elif series == "PB" and ptype == "A8Y":
        internal_model = "PH313"
    elif series == "PB" and ptype == "A5Z":
        internal_model = "BS122"
    elif series == "PB" and ptype == "A6A":
        internal_model = "BS123"
    elif series == "DF" or (series == "NC" and ptype == "L7E"):
        internal_model = "flash_light"

    adv = SidandeAdvertisement(
        protocol=protocol,
        device_name=device_name,
        product_series=series,
        product_type=ptype,
        product_category=category,
        internal_model=internal_model,
    )

    if advertis_data and len(advertis_data) >= 2:
        flags = advertis_data[1]
        adv.is_support_max_brightness = bool(flags & 0x04)
        adv.is_support_knob_unlock = bool(flags & 0x08)
        adv.is_support_studio_mode = bool(flags & 0x10)
        if series == "PB" and ptype == "A9V":
            adv.is_support_com_control = bool(flags & 0x02)
        if len(advertis_data) > 2:
            adv.bluetooth_mac = ":".join(f"{b:02X}" for b in advertis_data[2:])
    return adv


def build_nfc_text_record(product_series: str, product_type: str, mac: str) -> str:
    return f"SIS_{product_series}{product_type}_{mac.upper()}"


def parse_nfc_text_record(text: str) -> Dict[str, str]:
    if not text.startswith("SIS_"):
        raise ValueError(f"非斯丹德 NFC 记录: {text!r}")
    parts = text.split("_")
    if len(parts) != 3 or len(parts[1]) < 3:
        raise ValueError(f"NFC 记录格式错误: {text!r}")
    return {
        "product_series": parts[1][:2],
        "product_type": parts[1][2:],
        "product_category": parts[1][2:3],
        "bluetooth_mac": parts[2].upper(),
    }


# =============================================================================
# 3. SIS ("55AA") 核心封包 / 解包与流式解析器
# =============================================================================

@dataclass
class SisFrame:
    target_addr: int
    cmd_type: int
    payload: bytes
    crc: int = 0

    def to_bytes(self) -> bytes:
        return sis_pack_frame(self.cmd_type, self.payload, self.target_addr)

    def to_hex(self) -> str:
        return self.to_bytes().hex().upper()


def sis_pack_frame(cmd_type: int, payload: bytes = b"", target_addr: int = SIS_DEFAULT_TARGET_ADDR) -> bytes:
    """封装 SIS 55 AA 帧（CRC-16/MODBUS 覆盖 TargetAddr..Payload，不含 55 AA，小端附于帧尾）。"""
    if not (0 <= target_addr <= 0xFF):
        raise ValueError(f"target_addr 超出范围: {target_addr}")
    if not (0 <= cmd_type <= 0xFF):
        raise ValueError(f"cmd_type 超出范围: {cmd_type}")
    if len(payload) > 0xFFFF:
        raise ValueError(f"payload 过长: {len(payload)}")
    body = struct.pack(">BBH", target_addr, cmd_type, len(payload)) + payload
    crc = crc16_modbus(body)
    return SIS_SYNC_HEADER + body + struct.pack("<H", crc)


def sis_unpack_frame(raw: bytes) -> SisFrame:
    """解包并严格校验 SIS 55 AA 帧。"""
    if len(raw) < 8:
        raise ValueError(f"SIS 帧过短 ({len(raw)} 字节，最少 8 字节)")
    if raw[:2] != SIS_SYNC_HEADER:
        raise ValueError(f"SIS 帧头错误: 期望 55AA, 实际 {raw[:2].hex().upper()}")
    target_addr, cmd_type, data_len = struct.unpack_from(">BBH", raw, 2)
    expected_total = 2 + 4 + data_len + 2
    if len(raw) != expected_total:
        raise ValueError(f"SIS 帧长度不匹配: DataLen={data_len} (期望 {expected_total}B), 实际 {len(raw)}B")
    body = raw[2:-2]
    payload = raw[6:-2]
    recv_crc = struct.unpack_from("<H", raw, len(raw) - 2)[0]
    calc_crc = crc16_modbus(body)
    if recv_crc != calc_crc:
        raise ValueError(f"SIS CRC-16/MODBUS 校验失败: 收到 0x{recv_crc:04X}, 计算 0x{calc_crc:04X}")
    return SisFrame(target_addr=target_addr, cmd_type=cmd_type, payload=payload, crc=recv_crc)


class SisStreamParser:
    """斯丹德 SIS 增量流式解析器（处理 0xC305 Notify 分片与粘包）。"""

    def __init__(self, max_data_len: int = 1024) -> None:
        self._buf = bytearray()
        self._max_data_len = max_data_len
        self.invalid_count = 0

    def feed(self, chunk: bytes) -> List[SisFrame]:
        self._buf.extend(chunk)
        frames: List[SisFrame] = []
        while len(self._buf) >= 2:
            pos = self._buf.find(SIS_SYNC_HEADER)
            if pos < 0:
                self._buf[:] = b"\x55" if self._buf[-1:] == b"\x55" else b""
                break
            if pos > 0:
                del self._buf[:pos]
            if len(self._buf) < 6:
                break
            data_len = struct.unpack_from(">H", self._buf, 4)[0]
            if data_len > self._max_data_len:
                self.invalid_count += 1
                del self._buf[0]
                continue
            total = 8 + data_len
            if len(self._buf) < total:
                break
            try:
                frames.append(sis_unpack_frame(bytes(self._buf[:total])))
            except ValueError:
                self.invalid_count += 1
                del self._buf[0]
            else:
                del self._buf[:total]
        return frames


# =============================================================================
# 4. SIS 灯光控制命令构造器
# =============================================================================

def _pad_lcp(payload: bytes, is_lcp: bool) -> bytes:
    target_len = 13 if is_lcp else 5
    if len(payload) > target_len:
        raise ValueError(f"载荷长度 {len(payload)} 超出目标长度 {target_len}")
    return payload + b"\x00" * (target_len - len(payload))


def sis_cmd_cct(
    brightness: int,
    cct_kelvin: int,
    color_scale: int = 0,
    *,
    is_lcp: bool = False,
    target_addr: int = SIS_DEFAULT_TARGET_ADDR,
) -> bytes:
    """CCT 色温模式 (Cmd 0x01, Mode 0x01)：brightness 0=关灯, cct_kelvin u16 BE, color_scale=G/M(0..100)。"""
    if not (0 <= brightness <= 255):
        raise ValueError("brightness 必须在 0..255 之间")
    if not (0 <= cct_kelvin <= 0xFFFF):
        raise ValueError("cct_kelvin 必须在 0..65535 之间")
    if not (0 <= color_scale <= 100):
        raise ValueError("color_scale 必须在 0..100 之间")
    p = struct.pack(">BBHB", MODE_CCT, brightness, cct_kelvin, color_scale)
    return sis_pack_frame(CMD_LIGHT_CONTROL, _pad_lcp(p, is_lcp), target_addr)


def sis_cmd_hsi(
    brightness: int,
    hue: int,
    saturation: int,
    *,
    is_lcp: bool = False,
    target_addr: int = SIS_DEFAULT_TARGET_ADDR,
) -> bytes:
    """HSI 全彩模式 (Cmd 0x01, Mode 0x02)：修复官方 JS hue=256 边界 Bug，按标准 uint16 BE 编码 (256->01 00)。"""
    if not (0 <= brightness <= 255):
        raise ValueError("brightness 必须在 0..255 之间")
    if not (0 <= hue <= 360):
        raise ValueError("hue 必须在 0..360 之间")
    if not (0 <= saturation <= 100):
        raise ValueError("saturation 必须在 0..100 之间")
    p = struct.pack(">BBHB", MODE_HSI, brightness, hue, saturation)
    return sis_pack_frame(CMD_LIGHT_CONTROL, _pad_lcp(p, is_lcp), target_addr)


def sis_cmd_fx(
    brightness: int,
    group_number: int,
    item_number: int,
    *,
    is_lcp: bool = False,
    target_addr: int = SIS_DEFAULT_TARGET_ADDR,
) -> bytes:
    """预设 FX 特效 (Cmd 0x01, Mode 0x03)，覆盖全 9 组特效。"""
    if not (0 <= brightness <= 255):
        raise ValueError("brightness 必须在 0..255 之间")
    if not (1 <= group_number <= 9) or not (1 <= item_number <= 4):
        raise ValueError("group_number 应为 1..9，item_number 应为 1..4")
    p = struct.pack(">BBBBB", MODE_FX, brightness, group_number, item_number, 0x00)
    return sis_pack_frame(CMD_LIGHT_CONTROL, _pad_lcp(p, is_lcp), target_addr)


def sis_cmd_custom_rainbow(
    brightness: int,
    speed: int = 2,
    direction: int = 0,
    strobe_freq: int = 0,
    *,
    target_addr: int = SIS_DEFAULT_TARGET_ADDR,
) -> bytes:
    """FS/LCP 彩虹自定义编程光效 (Group 8, Item 4, Len 13B, 支持 1~24Hz 叠加频闪)。"""
    if not (0 <= brightness <= 255):
        raise ValueError("brightness 越界")
    if speed not in SPEED_MS_TABLE:
        raise ValueError(f"speed 必须为 0..7: {speed}")
    if direction not in (0, 1):
        raise ValueError(f"direction 必须为 0 或 1: {direction}")
    if strobe_freq not in STROBE_FREQ_TABLE:
        raise ValueError(f"strobe_freq 必须为 0..10: {strobe_freq}")
    p = struct.pack(">BBBBBBBB", MODE_FX, brightness, 8, 4, 0, speed, direction, strobe_freq) + b"\x00" * 5
    return sis_pack_frame(CMD_LIGHT_CONTROL, p, target_addr)


def sis_cmd_custom_flow(
    brightness: int,
    colors: List[int],
    flow_mode: int,
    *,
    speed: int = 0,
    direction: int = 0,
    breathe_interval: int = 1,
    strobe_freq: int = 0,
    target_addr: int = SIS_DEFAULT_TARGET_ADDR,
) -> bytes:
    """FS/LCP 流光自定义编程光效 (Group 9, Item 4, Len 13B, 跑马/常亮/呼吸/1~24Hz频闪)。"""
    if not (0 <= brightness <= 255):
        raise ValueError("brightness 越界")
    if not (2 <= len(colors) <= 4) or any(c not in FLOW_COLOR_PALETTE for c in colors):
        raise ValueError("colors 必须包含 2..4 个 0..7 的色盘索引")
    if flow_mode not in FLOW_LIGHT_MODE_TABLE:
        raise ValueError(f"flow_mode 必须为 0..3: {flow_mode}")

    c_padded = list(colors) + [0] * (4 - len(colors))
    if flow_mode == 0:
        if speed not in SPEED_MS_TABLE or direction not in (0, 1):
            raise ValueError("跑马模式 speed 须为 0..7 且 direction 须为 0/1")
        p1, p2 = speed, direction
    elif flow_mode == 1:
        p1, p2 = 0, 0
    elif flow_mode == 2:
        if not (1 <= breathe_interval <= 10):
            raise ValueError("呼吸模式 breathe_interval 须为 1..10 (秒)")
        p1, p2 = breathe_interval, 0
    else:
        if strobe_freq not in STROBE_FREQ_TABLE:
            raise ValueError("频闪模式 strobe_freq 须为 0..10")
        p1, p2 = strobe_freq, 0

    p = struct.pack(
        ">BBBBBBBBBBBBB",
        MODE_FX, brightness, 9, 4, 0,
        len(colors), c_padded[0], c_padded[1], c_padded[2], c_padded[3],
        flow_mode, p1, p2,
    )
    return sis_pack_frame(CMD_LIGHT_CONTROL, p, target_addr)


def sis_cmd_my_mode_recall(brightness: int, mode_index: int, *, target_addr: int = SIS_DEFAULT_TARGET_ADDR) -> bytes:
    if not (1 <= mode_index <= 6):
        raise ValueError("mode_index 必须为 1..6")
    return sis_pack_frame(CMD_LIGHT_CONTROL, struct.pack(">BBBBB", MODE_MY, brightness, mode_index, 0, 0), target_addr)


def sis_cmd_mic_pickup(
    brightness: int,
    first_hue: int,
    second_hue: int,
    pickup_mode: int,
    *,
    target_addr: int = SIS_DEFAULT_TARGET_ADDR,
) -> bytes:
    if not (0 <= first_hue <= 360) or not (0 <= second_hue <= 360):
        raise ValueError("拾音色相必须在 0..360 之间")
    if pickup_mode not in (0, 1, 2, 3):
        raise ValueError("pickup_mode 必须为 0..3")
    p = struct.pack(">BBHHB", MODE_MIC, brightness, first_hue, second_hue, pickup_mode) + b"\x00" * 6
    return sis_pack_frame(CMD_LIGHT_CONTROL, p, target_addr)


def sis_cmd_sta_mode(brightness: int, sta_mode: int, *, target_addr: int = SIS_DEFAULT_TARGET_ADDR) -> bytes:
    if sta_mode not in STA_MODE_TABLE:
        raise ValueError("sta_mode 必须为 0..4")
    return sis_pack_frame(CMD_LIGHT_CONTROL, struct.pack(">BBBBB", MODE_STA, brightness, sta_mode, 0, 0), target_addr)


def sis_cmd_query(cmd_type: int, *, target_addr: int = SIS_DEFAULT_TARGET_ADDR) -> bytes:
    return sis_pack_frame(cmd_type, b"\x01", target_addr)


def sis_cmd_my_mode_save(
    slot_index: int,
    mode: int,
    brightness: int,
    value_u16: int,
    extra_u8: int = 0,
    *,
    target_addr: int = SIS_DEFAULT_TARGET_ADDR,
) -> bytes:
    if not (1 <= slot_index <= 6) or mode not in (MODE_CCT, MODE_HSI):
        raise ValueError("slot_index 须为 1..6, mode 须为 1(CCT) 或 2(HSI)")
    p = struct.pack(">BBBHB", slot_index, mode, brightness, value_u16, extra_u8)
    return sis_pack_frame(CMD_MY_MODE_SAVE, p, target_addr)


def sis_cmd_my_mode_delete(mode_index: int, *, target_addr: int = SIS_DEFAULT_TARGET_ADDR) -> bytes:
    if not (1 <= mode_index <= 6):
        raise ValueError("mode_index 必须为 1..6")
    return sis_pack_frame(CMD_MY_MODE_DELETE, bytes([mode_index]), target_addr)


def sis_cmd_knob_unlock(enable: bool, *, target_addr: int = SIS_DEFAULT_TARGET_ADDR) -> bytes:
    return sis_pack_frame(CMD_KNOB_UNLOCK, b"\x01" if enable else b"\x00", target_addr)


def sis_cmd_ota_start_light(
    fw_type_code: int,
    sw_version: int,
    hw_version: int,
    file_size: int,
    crc32_val: int,
    max_pkg_size: int = 512,
    *,
    target_addr: int = SIS_DEFAULT_TARGET_ADDR,
) -> bytes:
    complement = (0xFF - (fw_type_code & 0xFF)) & 0xFF
    p = struct.pack(">HBBHHII", max_pkg_size, fw_type_code, complement, sw_version, hw_version, file_size, crc32_val)
    return sis_pack_frame(CMD_OTA_START, p, target_addr)


def sis_clamp_kelvin(kelvin: int) -> int:
    """将统一色温安全钳位至斯丹德常见支持范围 2500K..9900K。"""
    return max(2500, min(9900, int(kelvin)))


# =============================================================================
# 5. SIS 响应与心跳 0x30 解包器
# =============================================================================

def decode_light_state_payload(
    payload: bytes,
    *,
    product_series: str = "",
    product_type: str = "",
    is_heartbeat: bool = False,
    is_support_max_brightness: bool = False,
) -> Dict[str, object]:
    """解析 Cmd 0x06 响应或 Cmd 0x30 灯光心跳数据区。"""
    if len(payload) < 2:
        raise ValueError("灯光状态载荷不足 2 字节")
    mode = payload[0]
    brightness = payload[1]
    res: Dict[str, object] = {"mode": mode, "brightness": brightness}

    if mode == MODE_CCT and len(payload) >= 4:
        res["color_temperature"] = struct.unpack_from(">H", payload, 2)[0]
        if product_series == "FS" and product_type in ("L8H", "LAJ"):
            res["color_scale"] = payload[4] if len(payload) >= 5 else 50
    elif mode == MODE_HSI and len(payload) >= 5:
        res["color_hue"] = struct.unpack_from(">H", payload, 2)[0]
        res["saturation"] = payload[4]
    elif mode == MODE_FX and len(payload) >= 4:
        grp, item = payload[2], payload[3]
        res["group_number"] = grp
        res["item_number"] = item
        if product_series == "FS" and product_type == "LCP":
            if grp == 8 and item == 4 and len(payload) >= 8:
                res["rainbow_speed"] = payload[5]
                res["rainbow_direction"] = payload[6]
                res["rainbow_strobe_freq"] = payload[7]
            elif grp == 9 and item == 4 and len(payload) >= 13:
                flow_mode = payload[10]
                res["flow_color_count"] = payload[5]
                res["flow_colors"] = list(payload[6:10])
                res["flow_mode"] = flow_mode
                if flow_mode == 0:
                    res["flow_speed"] = payload[11]
                    res["flow_direction"] = payload[12]
                elif flow_mode == 2:
                    res["flow_breathe_interval"] = payload[11]
                elif flow_mode == 3:
                    res["flow_strobe_freq"] = payload[11]
    elif mode == MODE_MY and len(payload) >= 3:
        res["my_mode_item"] = payload[2]
    elif mode == MODE_MIC and len(payload) >= 7:
        res["first_pickup_hue"] = struct.unpack_from(">H", payload, 2)[0]
        res["second_pickup_hue"] = struct.unpack_from(">H", payload, 4)[0]
        res["pickup_mode"] = payload[6]
    elif mode == MODE_STA and len(payload) >= 3:
        res["sta_mode"] = payload[2]

    if is_heartbeat:
        res["max_support_brightness"] = payload[7] if (is_support_max_brightness and len(payload) >= 8) else 100
        if len(payload) >= 10:
            st = payload[9]
            res["is_knob_unlock"] = bool(st & 0x08)
            res["is_studio_mode"] = bool(st & 0x10)
            res["is_disabled_fx_mode"] = bool(st & 0x20)
    return res


def decode_device_info_21(payload: bytes, *, product_category: str = "L") -> Dict[str, object]:
    if len(payload) < 24:
        raise ValueError(f"0x21 响应过短: {len(payload)} 字节")
    flag_byte = payload[0]
    pid_raw = payload[1:7]
    sn_raw = payload[7:20]
    product_id = "******" if pid_raw == b"******" else pid_raw.replace(b"\x00", b"").decode("ascii", errors="replace")
    sn_number = "*************" if sn_raw == b"*************" else sn_raw.replace(b"\x00", b"").decode("utf-8", errors="replace")
    dcm_sw, dcm_hw = struct.unpack_from(">HH", payload, 20)
    info: Dict[str, object] = {
        "flag_byte": flag_byte,
        "product_id": product_id,
        "sn_number": sn_number,
        "dcm_sw_version": dcm_sw,
        "dcm_hw_version": dcm_hw,
        "dcs_sw_version": 0,
        "dcs_hw_version": 0,
    }
    if len(payload) >= 32:
        info["dcs_sw_version"], info["dcs_hw_version"] = struct.unpack_from(">HH", payload, 24)
        if product_category != "C":
            info["bms_sw_version"], info["bms_hw_version"] = struct.unpack_from(">HH", payload, 28)
    return info


def decode_my_mode_list_1e(payload: bytes, *, product_series: str = "FS", product_type: str = "L8H") -> Dict[str, object]:
    if len(payload) < 1:
        raise ValueError("0x1E 响应为空")
    count = payload[0]
    if count == 0:
        return {"count": 0, "selected_index": 0, "items": []}
    if len(payload) < 2 + count * 7:
        raise ValueError(f"0x1E 响应长度不足: count={count}, len={len(payload)}")
    selected_idx = payload[1]
    items = []
    for i in range(count):
        off = 2 + i * 7
        mode_index, _rsv, mode, brightness, val_u16, extra = struct.unpack_from(">BBBBHB", payload, off)
        rec: Dict[str, object] = {
            "mode_index": mode_index,
            "selected": (mode_index == selected_idx),
            "mode": "CCT" if mode == MODE_CCT else "HUE",
            "brightness": brightness,
        }
        if mode == MODE_CCT:
            rec["color_temperature"] = val_u16
            if product_series == "FS" and product_type in ("L8H", "LAJ"):
                rec["color_scale"] = extra
        elif mode == MODE_HSI:
            rec["color_hue"] = val_u16
            if not (product_series == "FS" and product_type == "L2N"):
                rec["saturation"] = extra
        items.append(rec)
    return {"count": count, "selected_index": selected_idx, "items": items}


# =============================================================================
# 6. Nor_Photo 旧协议（Nordic UART / 6 字节 Little-Endian + XOR）
# =============================================================================

NOR_CMD_MODE = 0x01
NOR_CMD_SUB_SELECT = 0x02
NOR_CMD_SUB_VALUE = 0x03
NOR_CMD_BRIGHTNESS = 0x05


def nor_xor_checksum(data: bytes) -> int:
    return xor_checksum(data)


def nor_pack_frame(cmd: int, value_u32: int) -> bytes:
    """封装 Nor_Photo 旧协议 6B 帧：[Cmd:1B][Value:u32le][XOR:1B]。"""
    if not (0 <= cmd <= 0xFF):
        raise ValueError(f"cmd 越界: {cmd}")
    if not (0 <= value_u32 <= 0xFFFFFFFF):
        raise ValueError(f"value_u32 越界: {value_u32}")
    body = struct.pack("<BI", cmd, value_u32)
    return body + bytes([nor_xor_checksum(body)])


def nor_unpack_frame(raw: bytes) -> Tuple[int, int]:
    """解包并校验 Nor_Photo 6B 帧 -> (cmd, value_u32)。"""
    if len(raw) != 6:
        raise ValueError(f"Nor_Photo 帧必须为 6 字节，实际 {len(raw)}")
    calc_xor = nor_xor_checksum(raw[:5])
    if raw[5] != calc_xor:
        raise ValueError(f"Nor_Photo XOR 校验失败: 收到 0x{raw[5]:02X}, 计算 0x{calc_xor:02X}")
    return struct.unpack("<BI", raw[:5])


def nor_set_brightness(brightness: int, device_mode: int) -> List[bytes]:
    return [nor_pack_frame(NOR_CMD_BRIGHTNESS, brightness), nor_pack_frame(NOR_CMD_MODE, device_mode - 1)]


def nor_set_cct(cct_kelvin: int) -> List[bytes]:
    return [nor_pack_frame(NOR_CMD_SUB_SELECT, 1), nor_pack_frame(NOR_CMD_SUB_VALUE, cct_kelvin)]


def nor_set_hue(hue: int) -> List[bytes]:
    return [nor_pack_frame(NOR_CMD_SUB_SELECT, 1), nor_pack_frame(NOR_CMD_SUB_VALUE, hue)]


def nor_set_saturation(saturation: int) -> List[bytes]:
    return [nor_pack_frame(NOR_CMD_SUB_SELECT, 2), nor_pack_frame(NOR_CMD_SUB_VALUE, saturation)]


def nor_set_fx(group_number: int, item_number: int) -> List[bytes]:
    return [nor_pack_frame(NOR_CMD_SUB_SELECT, group_number), nor_pack_frame(NOR_CMD_SUB_VALUE, item_number)]
