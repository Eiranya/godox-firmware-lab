# -*- coding: utf-8 -*-
"""神牛 2.4G 空中协议编解码与硬件常量表。

依据 AD200 Pro II V1.05 / AD100 Pro V1.2 / AD200 Pro V1.60 / X3-C V1.38 逆向实测：
- 32 信道精确 FREQ2/FREQ1/FREQ0 寄存器表（26 MHz 晶振，2413.000 ~ 2464.500 MHz）
- 原厂 ID 同步字编码公式：sync = 50024 // (ID + 1)  (ID = 0..99)
- 16 分组真实线缆字节：0..9 -> 0x00..0x09，A..F -> 0x0A..0x0F，ALL -> 0x50
- 短命令帧 0xD5：[0xD5, cmd, arg0, arg1]
- 属性帧 0xA9：[0xA9, group_byte, prop_key, prop_val]
- 功率范围：1.1/1 (满放超频) ~ 1/1024（支持 0.1 EV 步进，-10..91 十进刻度；0..90 向后兼容 1/512..1/1）
"""
from __future__ import annotations

import re

# 原厂 ID -> 16 位 CC2500 SYNC 字公式分子
ID_NUMERATOR = 50024
MIN_CHANNEL = 1
MAX_CHANNEL = 32
MIN_RF_ID = 0
MAX_RF_ID = 99

# 32 信道精确表（实测 AD100 Pro 0x0800DAAC / 0x0800DACC / 0x0800DAEC，CH=1..32）
# 每项: (ch, freq2, freq1, freq0, freq_mhz)
CHANNEL_TABLE: tuple[tuple[int, int, int, int, float], ...] = (
    (1,  0x5C, 0xCE, 0xC4, 2413.000),
    (2,  0x5C, 0xDD, 0x89, 2414.500),
    (3,  0x5C, 0xEC, 0x4E, 2416.000),
    (4,  0x5D, 0x00, 0x00, 2418.000),
    (5,  0x5D, 0x0E, 0xC4, 2419.500),
    (6,  0x5D, 0x1D, 0x89, 2421.000),
    (7,  0x5D, 0x31, 0x3B, 2423.000),
    (8,  0x5D, 0x40, 0x00, 2424.500),
    (9,  0x5D, 0x56, 0x27, 2426.750),
    (10, 0x5D, 0x62, 0x76, 2428.000),
    (11, 0x5D, 0x71, 0x3B, 2429.500),
    (12, 0x5D, 0x87, 0x62, 2431.750),
    (13, 0x5D, 0x93, 0xB1, 2433.000),
    (14, 0x5D, 0xA2, 0x76, 2434.500),
    (15, 0x5D, 0xB3, 0xB1, 2436.250),
    (16, 0x5D, 0xC4, 0xEC, 2438.000),
    (17, 0x5D, 0xD3, 0xB1, 2439.500),
    (18, 0x5D, 0xE9, 0xD8, 2441.750),
    (19, 0x5D, 0xF6, 0x27, 2443.000),
    (20, 0x5E, 0x04, 0xEC, 2444.500),
    (21, 0x5E, 0x1B, 0x13, 2446.750),
    (22, 0x5E, 0x27, 0x62, 2448.000),
    (23, 0x5E, 0x36, 0x27, 2449.500),
    (24, 0x5E, 0x4C, 0x4E, 2451.750),
    (25, 0x5E, 0x58, 0x9D, 2453.000),
    (26, 0x5E, 0x67, 0x62, 2454.500),
    (27, 0x5E, 0x7D, 0x89, 2456.750),
    (28, 0x5E, 0x89, 0xD8, 2458.000),
    (29, 0x5E, 0x98, 0x9D, 2459.500),
    (30, 0x5E, 0xAE, 0xC4, 2461.750),
    (31, 0x5E, 0xBB, 0x13, 2463.000),
    (32, 0x5E, 0xC9, 0xD8, 2464.500),
)

_CH_BY_NUM = {row[0]: row for row in CHANNEL_TABLE}
_CH_BY_REGS = {(row[1], row[2], row[3]): row[0] for row in CHANNEL_TABLE}

# 短命令帧 0xD5 命令定义
CMD_KEY_BEEP = 0x00       # X3-C 开启密钥模式提示音短帧 [D5 00]
CMD_TEST_FIRE = 0x09      # TEST 测试引闪
CMD_SHUTTER_FIRE = 0x19   # 相机快门引闪
CMD_HSS_FIRE = 0x1A       # 高速同步(HSS)引闪
CMD_PREFLASH = 0x21       # 预闪 / TTL 测光
CMD_MULTI_FIRE = 0x29     # 频闪 / 模拟闪光
CMD_BEEP_OFF = 0x80       # 关闭蜂鸣器
CMD_BEEP_ON = 0x81        # 开启蜂鸣器
CMD_MODEL_OFF = 0x88      # 关闭造型灯
CMD_MODEL_ON = 0x89       # 开启造型灯

SHORT_CMDS: dict[int, tuple[str, str, str]] = {
    # cmd: (code_name, zh_desc, effect)
    CMD_KEY_BEEP:     ("key_beep",     "密钥开启嘀响提示音", "beep"),
    CMD_TEST_FIRE:    ("test_fire",    "TEST 测试引闪",     "flash"),
    CMD_SHUTTER_FIRE: ("shutter_fire", "快门同步引闪",      "flash"),
    CMD_HSS_FIRE:     ("hss_fire",     "高速同步 HSS 引闪", "flash"),
    CMD_PREFLASH:     ("preflash",     "TTL 预闪测光",      "flash"),
    CMD_MULTI_FIRE:   ("multi_fire",   "频闪 / 模拟引闪",   "flash"),
    CMD_BEEP_OFF:     ("beep_off",     "关闭蜂鸣器",        "beep_config"),
    CMD_BEEP_ON:      ("beep_on",      "开启蜂鸣器",        "beep_config"),
    CMD_MODEL_OFF:    ("model_off",    "关闭造型灯",        "model_lamp"),
    CMD_MODEL_ON:     ("model_on",     "开启造型灯",        "model_lamp"),
}

# 属性帧 0xA9 键值定义
PROP_MODEL_LAMP = 0xB1    # 造型灯/组模式开关
PROP_PAIR = 0xB4          # 配对/握手
PROP_MODE = 0xC0          # 工作模式 (0=M, 1=TTL, 2=MULTI, 3=OFF)
PROP_POWER = 0xD1         # 闪光功率 / 常亮灯亮度 (0..100%)
PROP_TTL_COMP = 0xD2      # TTL 曝光补偿 EV (-3.0..+3.0 -> 0..60)
PROP_LED_SWITCH = 0xD3    # 常亮灯/造型灯分组开关 (0=OFF, 1=ON)
PROP_LED_MODE = 0xD6      # 常亮灯调光模式 (0=手动, 1=比例 PROP, 2=闪光待机0%)
PROP_LED_CCT = 0xD8       # 常亮灯色温 CCT (2800K..6500K)

PROP_KEYS: dict[int, tuple[str, str]] = {
    PROP_MODEL_LAMP: ("modeling_lamp", "造型灯"),
    PROP_PAIR:       ("pair",          "配对握手"),
    PROP_MODE:       ("mode",          "闪光模式"),
    PROP_POWER:      ("power",         "功率/亮度"),
    PROP_TTL_COMP:   ("ttl_comp",      "TTL 补偿"),
    PROP_LED_SWITCH: ("led_switch",    "常亮灯开关"),
    PROP_LED_MODE:   ("led_mode",      "常亮灯模式"),
    PROP_LED_CCT:    ("led_cct",       "常亮灯色温"),
}

GROUP_ALL_BYTE = 0x50
GROUP_NAMES: tuple[str, ...] = (
    "A", "B", "C", "D", "E", "F",
    "0", "1", "2", "3", "4", "5", "6", "7", "8", "9",
)
# 真实硬件 16 分组线缆编码（AD200 Pro II / X3 / AD100 Pro 实测）
# 0..9 -> 0x00..0x09, A..F -> 0x0A..0x0F, ALL -> 0x50
GROUP_TO_BYTE: dict[str, int] = {
    "0": 0x00, "1": 0x01, "2": 0x02, "3": 0x03, "4": 0x04,
    "5": 0x05, "6": 0x06, "7": 0x07, "8": 0x08, "9": 0x09,
    "A": 0x0A, "B": 0x0B, "C": 0x0C, "D": 0x0D, "E": 0x0E, "F": 0x0F,
    "ALL": GROUP_ALL_BYTE,
}
BYTE_TO_GROUP: dict[int, str] = {v: k for k, v in GROUP_TO_BYTE.items()}

# 功率整档（每 10 刻度 = 1.0 EV；0 = 1/512, 10 = 1/256, ..., 90 = 1/1 向后兼容；
# 向下扩展 -10 = 1/1024, -9..-1 = 1/1024+0.1 .. 1/1024+0.9；
# 向上扩展 91 = 1.1/1 途径 A 安全满放超频档）
POWER_DENOMS = (512, 256, 128, 64, 32, 16, 8, 4, 2, 1)
POWER_DENOMS_ALL = (1024,) + POWER_DENOMS
MIN_POWER_TENTHS = -10    # 1/1024
MAX_POWER_TENTHS = 91     # 1.1/1 (安全满放超频档)


def clamp_channel(ch: int) -> int:
    try:
        v = int(ch)
    except (TypeError, ValueError):
        v = 1
    return max(MIN_CHANNEL, min(MAX_CHANNEL, v))


def clamp_rf_id(ident: int) -> int:
    try:
        v = int(ident)
    except (TypeError, ValueError):
        v = 0
    return max(MIN_RF_ID, min(MAX_RF_ID, v))


def channel_info(ch: int) -> dict:
    c = clamp_channel(ch)
    _, f2, f1, f0, mhz = _CH_BY_NUM[c]
    return {
        "channel": c,
        "freq_mhz": mhz,
        "freq2": "0x%02X" % f2,
        "freq1": "0x%02X" % f1,
        "freq0": "0x%02X" % f0,
    }


def channel_to_freq_mhz(ch: int) -> float:
    return _CH_BY_NUM[clamp_channel(ch)][4]


def channel_to_regs(ch: int) -> tuple[int, int, int]:
    _, f2, f1, f0, _ = _CH_BY_NUM[clamp_channel(ch)]
    return f2, f1, f0


def regs_to_channel(freq2: int, freq1: int, freq0: int) -> int | None:
    return _CH_BY_REGS.get((freq2 & 0xFF, freq1 & 0xFF, freq0 & 0xFF))


def regs_to_freq_mhz(freq2: int, freq1: int, freq0: int) -> float:
    word = ((freq2 & 0xFF) << 16) | ((freq1 & 0xFF) << 8) | (freq0 & 0xFF)
    return round(word * 26.0 / 65536.0, 3)


def encode_public_sync(ident: int) -> int:
    """原厂 16 位硬件同步字公式：50024 // (ID + 1)。"""
    return ID_NUMERATOR // (clamp_rf_id(ident) + 1)


def encode_private_sync(private_key: int, ident: int) -> int:
    """密钥模式 16 位硬件同步字公式：(KEY ^ (ID & 0x7F)) & 0xFFFF。

    - ID = 0 (OFF) 时退化为 KEY 本身；
    - ID = 1..99 时与 KEY 异或，使同一把 KEY 下不同 CH/ID 依然完全物理隔离。
    """
    return (int(private_key) ^ (clamp_rf_id(ident) & 0x7F)) & 0xFFFF


def sync_to_bytes(sync: int) -> tuple[int, int]:
    s = int(sync) & 0xFFFF
    return (s >> 8) & 0xFF, s & 0xFF


def public_sync_to_id(sync: int) -> int | None:
    s = int(sync) & 0xFFFF
    for ident in range(MIN_RF_ID, MAX_RF_ID + 1):
        if ID_NUMERATOR // (ident + 1) == s:
            return ident
    return None


def classify_sync(sync: int, private_key: int | None = None, rf_id: int | None = None) -> tuple[str, str]:
    """返回 (kind, human_label)。kind 为 'private_key' | 'public_id' | 'custom'。"""
    s = int(sync) & 0xFFFF
    if private_key is not None:
        pk = int(private_key) & 0xFFFF
        if rf_id is not None and s == encode_private_sync(pk, rf_id):
            rid = clamp_rf_id(rf_id)
            if rid == 0:
                return "private_key", "私有密钥 0x%04X (ID=00)" % s
            return "private_key", "私有密钥 0x%04X (KEY^ID%02d)" % (s, rid)
        if s == pk:
            return "private_key", "私有密钥 0x%04X" % s
        # 反查 KEY ^ id 是否命中 0..99
        cand_id = s ^ pk
        if 0 <= cand_id <= MAX_RF_ID:
            return "private_key", "私有密钥 0x%04X (KEY^ID%02d)" % (s, cand_id)
    pub_id = public_sync_to_id(s)
    if pub_id is not None:
        return "public_id", "原厂 ID=%02d (0x%04X)" % (pub_id, s)
    return "private_key", "自定义 SYNC 0x%04X" % s


def encode_group_byte(group: str | int) -> int:
    """将 16 分组名编码为神牛 2.4G 真实组字节：0..9->0x00..0x09, A..F->0x0A..0x0F, ALL->0x50。"""
    if isinstance(group, bool):
        return GROUP_ALL_BYTE
    if isinstance(group, int):
        if group == GROUP_ALL_BYTE:
            return GROUP_ALL_BYTE
        if 0x00 <= group <= 0x0F:
            return group
        return GROUP_ALL_BYTE
    g = str(group or "ALL").strip().upper()
    if g in ("", "ALL", "*"):
        return GROUP_ALL_BYTE
    return GROUP_TO_BYTE.get(g, GROUP_ALL_BYTE)


def decode_group_byte(b: int) -> str:
    """将神牛 2.4G 真实组字节解码为 16 分组名：0x00..0x09->0..9, 0x0A..0x0F->A..F, 0x50->ALL。"""
    v = int(b) & 0xFF
    if v in BYTE_TO_GROUP:
        return BYTE_TO_GROUP[v]
    return "0x%02X" % v


def clamp_power_tenths(tenths: int) -> int:
    try:
        v = int(tenths)
    except (TypeError, ValueError):
        v = 50  # 默认 1/16
    return max(MIN_POWER_TENTHS, min(MAX_POWER_TENTHS, v))


def format_power(tenths: int) -> str:
    """将 -10..91 刻度格式化为 '1/1024' ~ '1/1' 及满放超频 '1.1/1'（0='1/512'..90='1/1' 完全兼容）。"""
    t = clamp_power_tenths(tenths)
    if t >= MAX_POWER_TENTHS:
        return "1.1/1"
    if t < 0:
        frac = t + 10
        return "1/1024" if frac == 0 else "1/1024+0.%d" % frac
    step = t // 10
    frac = t % 10
    denom = POWER_DENOMS[step]
    if frac == 0 or step == len(POWER_DENOMS) - 1:
        return "1/%d" % denom
    return "1/%d+0.%d" % (denom, frac)


def parse_power(value: str | int | float) -> int:
    """将 '1/1024', '1/16', '1/128+0.3', '1/512', '1.1/1' 或刻度整数解析为 -10..91 整数刻度。"""
    if isinstance(value, bool):
        return 50
    if isinstance(value, int):
        return clamp_power_tenths(value)
    if isinstance(value, float):
        return clamp_power_tenths(round(value))
    text = str(value or "").strip().replace(" ", "")
    if not text:
        return 50
    if re.fullmatch(r"[+-]?\d+", text):
        return clamp_power_tenths(int(text))
    if text.upper() in ("1.1/1", "1.1/1OD", "1.1/1(OD)", "1.1/1_OD"):
        return MAX_POWER_TENTHS
    frac_tenths = 0
    base = text
    if "+" in text:
        base, frac_s = text.split("+", 1)
        try:
            frac_tenths = int(round(float(frac_s) * 10))
        except ValueError:
            frac_tenths = 0
    elif "-" in text:
        base, frac_s = text.split("-", 1)
        try:
            frac_tenths = -int(round(float(frac_s) * 10))
        except ValueError:
            frac_tenths = 0
    if base.upper() in ("1.1/1", "1.1/1OD", "1.1/1(OD)"):
        return clamp_power_tenths(MAX_POWER_TENTHS + frac_tenths)
    if base.startswith("1/"):
        try:
            denom = int(base[2:])
            if denom == 1024:
                return clamp_power_tenths(-10 + frac_tenths)
            if denom in POWER_DENOMS:
                idx = POWER_DENOMS.index(denom)
                return clamp_power_tenths(idx * 10 + frac_tenths)
        except ValueError:
            pass
    return 50


def encode_power_byte(tenths: int) -> int:
    """将 -10..91 刻度编码为 0xA9 0xD1 单字节（0..90 -> 0x00..0x5A；91 -> 0x5B=1.1/1；-10..-1 -> 0xF6..0xFF）。"""
    return clamp_power_tenths(tenths) & 0xFF


def decode_power_byte(b: int) -> int:
    """将 0xA9 0xD1 单字节解码为 -10..91 刻度。

    同时兼容模拟器刻度与实机 2.4G 射频功率码：
    - 0x5B (91) 或 0xFE (实机 1.1/1 超频码) -> 91 ('1.1/1')
    - 0xF6 (-10) 或 0x64 (实机 1/1024 衰减码) -> -10 ('1/1024')
    - 0xF7..0xFD, 0xFF -> -9..-3, -1 ('1/1024+0.1' .. '1/1024+0.9')
    - 0x00..0x5A -> 0..90 ('1/512' .. '1/1')
    """
    v = int(b) & 0xFF
    if v in (0x5B, 0xFE):
        return MAX_POWER_TENTHS
    if v == 0x64:
        return MIN_POWER_TENTHS
    if v >= 0xF6:
        v -= 256
    return clamp_power_tenths(v)


def encode_short_frame(cmd: int, arg0: int = 0, arg1: int = 0, length: int = 4) -> bytes:
    """构造 0xD5 短命令帧（常规 4 字节；X3-C 提示音帧可为 2 字节 [D5 00]）。"""
    if length == 2:
        return bytes([0xD5, cmd & 0xFF])
    return bytes([0xD5, cmd & 0xFF, arg0 & 0xFF, arg1 & 0xFF])


def encode_prop_frame(group: str | int, prop_key: int, prop_val: int) -> bytes:
    """构造 0xA9 属性帧：[0xA9, group_byte, prop_key, prop_val]。"""
    return bytes([0xA9, encode_group_byte(group), prop_key & 0xFF, prop_val & 0xFF])


def encode_power_frame(group: str | int, power: str | int) -> bytes:
    tenths = parse_power(power)
    return encode_prop_frame(group, PROP_POWER, encode_power_byte(tenths))


def decode_frame(payload: bytes | bytearray | str) -> dict:
    """把 2~4 字节空中帧 payload 解码为结构化字典。"""
    if isinstance(payload, str):
        raw = bytes.fromhex(payload.replace(" ", ""))
    else:
        raw = bytes(payload)
    raw_hex = raw.hex().upper()
    spaced = " ".join("%02X" % b for b in raw)

    if len(raw) >= 2 and raw[0] == 0xD5:
        cmd = raw[1]
        arg0 = raw[2] if len(raw) > 2 else 0
        arg1 = raw[3] if len(raw) > 3 else 0
        code_name, zh_desc, effect = SHORT_CMDS.get(
            cmd, ("cmd_0x%02x" % cmd, "短命令 0x%02X" % cmd, "none")
        )
        return {
            "raw_hex": raw_hex,
            "kind": "short",
            "frame_type": "0xD5",
            "cmd": "0x%02X" % cmd,
            "cmd_int": cmd,
            "cmd_name": code_name,
            "effect_hint": effect,
            "arg0": arg0,
            "arg1": arg1,
            "group": "ALL",
            "prop_key": None,
            "prop_val": None,
            "power": None,
            "summary": "%s [%s]" % (zh_desc, spaced),
        }

    if len(raw) >= 4 and raw[0] == 0xA9:
        grp = decode_group_byte(raw[1])
        pkey = raw[2]
        pval = raw[3]
        key_name, key_zh = PROP_KEYS.get(pkey, ("prop_0x%02x" % pkey, "属性 0x%02X" % pkey))
        power_tenths = decode_power_byte(pval) if pkey == PROP_POWER else None
        power_str = format_power(power_tenths) if power_tenths is not None else None
        if pkey == PROP_POWER:
            summary = "组 %s 功率/亮度 → %s (raw=%d) [%s]" % (grp, power_str, pval, spaced)
            effect = "power_sync"
        elif pkey == PROP_MODEL_LAMP:
            summary = "组 %s 造型灯 → %s [%s]" % (grp, "ON" if pval else "OFF", spaced)
            effect = "model_lamp"
        elif pkey == PROP_LED_SWITCH:
            summary = "组 %s 常亮灯 → %s [%s]" % (grp, "ON" if pval else "OFF", spaced)
            effect = "model_lamp"
        elif pkey == PROP_LED_MODE:
            mode_lbl = {0: "手动 DIM", 1: "比例 PROP", 2: "闪光同步(待机0%)"}.get(pval, "模式 %d" % pval)
            summary = "组 %s 常亮调光 → %s [%s]" % (grp, mode_lbl, spaced)
            effect = "model_lamp"
        elif pkey == PROP_LED_CCT:
            kelvin = (2800 + pval * 100) if pval <= 72 else (pval * 100)
            summary = "组 %s 常亮色温 → %dK [%s]" % (grp, kelvin, spaced)
            effect = "model_lamp"
        elif pkey == PROP_TTL_COMP:
            ev = round((pval - 30) / 10.0, 1)
            sign = "+" if ev > 0 else ""
            summary = "组 %s TTL 补偿 → %s%.1f EV [%s]" % (grp, sign, ev, spaced)
            effect = "power_sync"
        elif pkey == PROP_MODE:
            mode_str = {0: "M", 1: "TTL", 2: "MULTI", 3: "OFF"}.get(pval, str(pval))
            summary = "组 %s 模式 → %s [%s]" % (grp, mode_str, spaced)
            effect = "power_sync"
        else:
            summary = "组 %s %s = 0x%02X [%s]" % (grp, key_zh, pval, spaced)
            effect = "power_sync"
        return {
            "raw_hex": raw_hex,
            "kind": "prop",
            "frame_type": "0xA9",
            "cmd": None,
            "cmd_int": None,
            "cmd_name": key_name,
            "effect_hint": effect,
            "arg0": raw[1],
            "arg1": pval,
            "group": grp,
            "prop_key": "0x%02X" % pkey,
            "prop_key_int": pkey,
            "prop_val": pval,
            "power": power_str,
            "power_tenths": power_tenths,
            "summary": summary,
        }

    return {
        "raw_hex": raw_hex,
        "kind": "unknown",
        "frame_type": ("0x%02X" % raw[0]) if raw else "empty",
        "cmd": None,
        "cmd_int": None,
        "cmd_name": "raw",
        "effect_hint": "none",
        "arg0": 0,
        "arg1": 0,
        "group": "ALL",
        "prop_key": None,
        "prop_val": None,
        "power": None,
        "summary": "原始帧 [%s]" % spaced,
    }


def channel_catalog() -> list[dict]:
    return [channel_info(row[0]) for row in CHANNEL_TABLE]
