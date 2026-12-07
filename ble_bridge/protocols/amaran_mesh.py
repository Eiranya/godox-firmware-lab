#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
爱图仕 / 艾蒙拉 Amaran (Pano 60c 等全系) Telink BLE SIG Mesh 常亮灯协议库（零外部依赖纯 Python）
============================================================================================
基于开源实机验证协议（Amaran Desktop / Sidus Link Telink BLE SIG Mesh，参考 wesbos/amaran-BLE-control、
R44VC0RP/amcli 与 esp32-firmware/main/telink.c 逐位交叉验证）：

1. 底层安全与组网（直接复用 `godox_mesh` 纯 Python FIPS-197 AES-128 / CMAC / CCM / SIG Mesh 引擎）：
   - GATT Mesh Proxy Service `0x1828` (Data In `0x2ADD` / Data Out `0x2ADE`)
   - BLE Advertising Bearer (`AD Type 0x2A`) 无连接广播载荷
   - Telink 专用 4-byte MIC Proxy Configuration 握手：
     * `Set Filter Type = Whitelist (0x00)` → 等待 `Filter Status` → `Add Addresses (0x01, [0x0001])`
   - Secure Network Beacon (`Proxy Type=0x01, Beacon Type=0x01`) 解析 32-bit 大端 `iv_index`
2. 应用层 Telink 私有 1 字节 Opcode `0x26` + 10 字节载荷（总 Access PDU = 11 字节，恒单包非分片）：
   - `p[0] = sum(p[1..9]) & 0xFF`，`p[9]` 为命令类型：
     * `0x8C`: 开关/休眠 (`p[8] = 0x01` 开 / `0x00` 关)
     * `0x8F`: 纯亮度 0.1% 精度 (`0..1000`, 10-bit，用于 HYBRID 快门闪光同步极速拉升/回暗)
     * `0x82`: CCT + 亮度 + G/M 绿洋红 (`tcct = (kelvin+5)//10`, `gm = -10..+10`; Pano 60c 原生 `2300K..10000K`)
     * `0x81`: HSI 全彩 (`hue = 0..360°`, `sat = 0..100%`, `intensity = 0..1000`; Pano 60c 全彩 RGBWW 原生支持)
     * `0x0E`: 状态查询（回包 `p[9]&0x7F == 0x02` 为 CCT 状态，`0x01` 为 HSI 状态）
3. 本地 Amaran Desktop `amaran.db` 一键只读密钥提取（Windows / macOS，纯标准库 `sqlite3`）：
   - 自动读取 `mesh(net_key, app_key)` 与 `fixtures(mac_address, node_address, name)`。
"""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from . import godox_mesh

# --------------------------------------------------------------------------- #
# GATT / Mesh 常量
# --------------------------------------------------------------------------- #
AMARAN_MESH_PROXY_SERVICE = "00001828-0000-1000-8000-00805f9b34fb"
AMARAN_MESH_PROXY_DATA_IN = "00002add-0000-1000-8000-00805f9b34fb"
AMARAN_MESH_PROXY_DATA_OUT = "00002ade-0000-1000-8000-00805f9b34fb"

AMARAN_TELINK_OPCODE = 0x26
AMARAN_LOCAL_SRC = 0x0001
AMARAN_GROUP_ALL = 0xC000
AMARAN_DEFAULT_TTL = 10

# Telink Proxy PDU 类型与配置操作码
AMARAN_PROXY_TYPE_NETWORK = 0x00
AMARAN_PROXY_TYPE_BEACON = 0x01
AMARAN_PROXY_TYPE_CONFIG = 0x02

AMARAN_PROXY_CFG_SET_FILTER_TYPE = 0x00
AMARAN_PROXY_CFG_ADD_ADDRESSES = 0x01
AMARAN_PROXY_FILTER_WHITELIST = 0x00

# Amaran 命令字（payload[9]）
AMARAN_CMD_STATUS_REQ = 0x0E
AMARAN_CMD_HSI = 0x81
AMARAN_CMD_CCT = 0x82
AMARAN_CMD_ONOFF = 0x8C
AMARAN_CMD_BRIGHTNESS = 0x8F

# Pano 60c / Amaran 全系参数范围
PANO60C_CCT_MIN = 2300
PANO60C_CCT_MAX = 10000
AMARAN_CCT_MIN_K = 800
AMARAN_CCT_MAX_K = 20000
AMARAN_GM_MIN = -10
AMARAN_GM_MAX = 10

# 测试/离线仿真默认密钥（实机需通过 amaran.db 导入或手动填入所属 Mesh 网络密钥）
AMARAN_DEMO_NET_KEY = bytes.fromhex("7dd7364cd842ad18c17c2b820c84c3d6")
AMARAN_DEMO_APP_KEY = bytes.fromhex("63964771734fbd76e3b40519d1d94a48")

_AMARAN_NAME_HINTS = (
    "pano",
    "amaran",
    "aputure",
    "slck",
    "sidus",
    "halo 60",
    "halo 100",
    "t2c",
    "t4c",
    "ace 25",
    "cob 60",
    "150c",
    "300c",
    "200x",
    "100x",
)


def is_amaran_adv_name(name: str) -> bool:
    """判断 BLE 广播名称是否属于爱图仕 / Amaran（含 Pano 60c / 120c / 150c / T2c / Ace 等）。"""
    low = (name or "").strip().lower()
    if not low:
        return False
    return any(tok in low for tok in _AMARAN_NAME_HINTS)


def amaran_clamp_kelvin(kelvin: int, *, min_k: int = PANO60C_CCT_MIN, max_k: int = PANO60C_CCT_MAX) -> int:
    return max(min_k, min(max_k, int(kelvin)))


def amaran_pct_to_intensity(pct: float) -> int:
    """百分比 0.0..100.0% → Amaran 内部亮度 0..1000（0.1% 精度）。"""
    return max(0, min(1000, int(round(float(pct) * 10.0))))


# --------------------------------------------------------------------------- #
# Telink 0x26 10 字节载荷编解码器（逐位对齐 telink.c / telink.ts）
# --------------------------------------------------------------------------- #

def amaran_checksum(payload: bytes) -> int:
    if len(payload) < 10:
        raise ValueError(f"Amaran Telink payload 至少 10 字节，实际 {len(payload)}")
    return sum(payload[1:10]) & 0xFF


def _finalize_10b(buf: bytearray) -> bytes:
    buf[0] = sum(buf[1:10]) & 0xFF
    return bytes(buf)


def amaran_cmd_status_request() -> bytes:
    """构造状态查询载荷 (cmd_type = 0x0E)。"""
    p = bytearray(10)
    p[9] = AMARAN_CMD_STATUS_REQ
    return _finalize_10b(p)


def amaran_cmd_power(on: bool) -> bytes:
    """构造开关/休眠控制载荷 (cmd_type = 0x8C)。"""
    p = bytearray(10)
    p[8] = 0x01 if on else 0x00
    p[9] = AMARAN_CMD_ONOFF
    return _finalize_10b(p)


def amaran_cmd_brightness(pct: float, *, raw_intensity: Optional[int] = None) -> bytes:
    """构造纯亮度控制载荷 (cmd_type = 0x8F, intensity 0..1000)。"""
    v = amaran_pct_to_intensity(pct) if raw_intensity is None else max(0, min(1000, int(raw_intensity)))
    p = bytearray(10)
    p[7] = (v & 0x03) << 6
    p[8] = (v >> 2) & 0xFF
    p[9] = AMARAN_CMD_BRIGHTNESS
    return _finalize_10b(p)


def amaran_cmd_cct(
    pct: float,
    kelvin: int,
    gm: int = 0,
    *,
    raw_intensity: Optional[int] = None,
) -> bytes:
    """构造 CCT + 亮度 + G/M 偏移载荷 (cmd_type = 0x82)。

    - kelvin: 色温（K）；内部按 C 整数除法 `(kelvin + 5) // 10` 压缩为 `tcct`（80..2000，即 800K..20000K）
    - pct: 亮度 0.0..100.0%（或直接传 `raw_intensity=0..1000`）
    - gm: 绿/洋红偏移 `-10..+10`（0=中性，线值 `g = gm + 10` ∈ `0..20`）
    """
    v = amaran_pct_to_intensity(pct) if raw_intensity is None else max(0, min(1000, int(raw_intensity)))
    tcct = (int(kelvin) + 5) // 10
    tcct = max(80, min(2000, tcct))
    g = max(0, min(20, int(round(gm)) + 10))
    gm_flag = 0

    low = (v & 0x03) << 62
    high = (AMARAN_CMD_CCT << 8) | ((v >> 2) & 0xFF)
    if tcct < 1001:
        low |= (tcct & 0x3FF) << 52
        high |= (tcct >> 12) & 0xFF
    else:
        low |= ((tcct + 0x18) & 0x3FF) << 52
        low |= 1 << 42
    low |= (gm_flag & 1) << 43
    low |= (g & 0x7F) << 45

    p = bytearray(10)
    p[0:8] = (low & 0xFFFFFFFFFFFFFFFF).to_bytes(8, "little")
    p[8] = high & 0xFF
    p[9] = (high >> 8) & 0xFF
    return _finalize_10b(p)


def amaran_cmd_hsi(
    pct: float,
    hue_deg: int,
    sat_pct: int,
    *,
    raw_intensity: Optional[int] = None,
) -> bytes:
    """构造 HSI 全彩控制载荷 (cmd_type = 0x81)：hue 0..360°, sat 0..100%, intensity 0..1000。"""
    v = amaran_pct_to_intensity(pct) if raw_intensity is None else max(0, min(1000, int(raw_intensity)))
    h = max(0, min(360, int(round(hue_deg)))) & 0x1FF
    s = max(0, min(100, int(round(sat_pct)))) & 0x7F

    p = bytearray(10)
    p[5] = (s & 0x03) << 6
    p[6] = ((h & 0x07) << 5) | ((s >> 2) & 0x1F)
    p[7] = ((h >> 3) & 0x3F) | ((v & 0x03) << 6)
    p[8] = (v >> 2) & 0xFF
    p[9] = AMARAN_CMD_HSI
    return _finalize_10b(p)


@dataclass(frozen=True)
class AmaranStatus:
    on: bool
    is_hsi: bool
    intensity: int      # 0..1000 (0.1% 精度)
    cct_kelvin: int     # CCT 模式下有效
    gm: int             # -10..+10
    hue: int            # 0..360 (HSI 模式下有效)
    sat: int            # 0..100 (HSI 模式下有效)
    command_type: int   # p[9] & 0x7F (0x02=CCT, 0x01=HSI, 0x0C=OnOff, 0x0F=Brightness)

    @property
    def pct(self) -> float:
        return self.intensity / 10.0


def amaran_decode_status(payload: bytes) -> Optional[AmaranStatus]:
    """解码 10 字节 Telink 状态回包或下发命令载荷（校验 p[0] 求和）。"""
    if len(payload) < 10 or payload[0] != amaran_checksum(payload):
        return None

    cmd = payload[9] & 0x7F
    low = int.from_bytes(payload[0:8], "little")
    high_lo = payload[8]
    on_flag = bool((low >> 8) & 1)

    if cmd == 0x02:  # CCT (cmd 0x82 / reply 0x02)
        cct_raw = (low >> 52) & 0x3FF
        cct_flag = (low >> 42) & 1
        telink_cct = (cct_raw + 1000) if cct_flag else cct_raw
        intensity = ((high_lo << 2) | ((low >> 62) & 0x03)) & 0x3FF
        gm = max(-10, min(10, ((low >> 45) & 0x7F) - 10))
        return AmaranStatus(
            on=True if (payload[9] & 0x80) else on_flag,
            is_hsi=False,
            intensity=min(1000, intensity),
            cct_kelvin=telink_cct * 10,
            gm=gm,
            hue=0,
            sat=0,
            command_type=cmd,
        )

    if cmd == 0x01:  # HSI (cmd 0x81 / reply 0x01)
        sat = min(100, ((payload[6] & 0x1F) << 2) | ((payload[5] >> 6) & 0x03))
        hue = min(360, ((payload[7] & 0x3F) << 3) | ((payload[6] >> 5) & 0x07))
        v = min(1000, (payload[8] << 2) | ((payload[7] >> 6) & 0x03))
        return AmaranStatus(
            on=True if (payload[9] & 0x80) else on_flag,
            is_hsi=True,
            intensity=v,
            cct_kelvin=0,
            gm=0,
            hue=hue,
            sat=sat,
            command_type=cmd,
        )

    if cmd == 0x0C:  # OnOff (0x8C)
        return AmaranStatus(
            on=bool(payload[8]),
            is_hsi=False,
            intensity=0,
            cct_kelvin=0,
            gm=0,
            hue=0,
            sat=0,
            command_type=cmd,
        )

    if cmd == 0x0F:  # Brightness (0x8F)
        v = min(1000, (payload[8] << 2) | ((payload[7] >> 6) & 0x03))
        return AmaranStatus(
            on=v > 0,
            is_hsi=False,
            intensity=v,
            cct_kelvin=0,
            gm=0,
            hue=0,
            sat=0,
            command_type=cmd,
        )

    return None


# --------------------------------------------------------------------------- #
# SIG Mesh 封装 / 解密 / Telink 4B-MIC Proxy Config / Beacon IV Index
# --------------------------------------------------------------------------- #

def amaran_wrap_access_payload(telink_payload_10b: bytes) -> bytes:
    """封装为 11 字节 Access PDU：`[0x26] + payload[10]`（<=11B，永不分片）。"""
    if len(telink_payload_10b) != 10:
        raise ValueError(f"Amaran Telink payload 必须为 10 字节，实际 {len(telink_payload_10b)}")
    return bytes([AMARAN_TELINK_OPCODE]) + telink_payload_10b


def amaran_pack_proxy_pdu(
    telink_payload_10b: bytes,
    net_key: bytes,
    app_key: bytes,
    iv_index: int,
    seq: int,
    src: int = AMARAN_LOCAL_SRC,
    dst: int = AMARAN_GROUP_ALL,
    ttl: int = AMARAN_DEFAULT_TTL,
) -> bytes:
    """将 10 字节 Telink 控制载荷封装并加密为单条 GATT Proxy Network PDU (30 B, 0x00 + 29B NetPDU)。"""
    access = amaran_wrap_access_payload(telink_payload_10b)
    pdus = godox_mesh.mesh_pack_proxy_pdus(access, net_key, app_key, iv_index, seq, src, dst, ttl=ttl)
    assert len(pdus) == 1
    return pdus[0]


def amaran_pack_adv_bearer_pdu(
    telink_payload_10b: bytes,
    net_key: bytes,
    app_key: bytes,
    iv_index: int,
    seq: int,
    src: int = AMARAN_LOCAL_SRC,
    dst: int = AMARAN_GROUP_ALL,
    ttl: int = AMARAN_DEFAULT_TTL,
) -> bytes:
    """将 10 字节 Telink 控制载荷封装为单条 BLE Advertising Bearer AD Structure (`[len][0x2A][NetPDU]`, 31 B)。"""
    proxy_pdu = amaran_pack_proxy_pdu(telink_payload_10b, net_key, app_key, iv_index, seq, src, dst, ttl=ttl)
    return godox_mesh.mesh_pack_adv_bearer_pdu(proxy_pdu[1:])


def amaran_decrypt_proxy_pdu(
    proxy_pdu: bytes,
    net_key: bytes,
    app_key: bytes,
    iv_index: int,
) -> tuple[godox_mesh.DecryptedMeshMessage, bytes]:
    """解密单条 Amaran Proxy PDU，返回 `(DecryptedMeshMessage, telink_10b)`。"""
    if not proxy_pdu or proxy_pdu[0] != AMARAN_PROXY_TYPE_NETWORK:
        raise ValueError("Invalid Amaran Proxy Network PDU header")
    dec = godox_mesh.mesh_decrypt_network_pdu(proxy_pdu[1:], net_key, app_key, iv_index)
    if len(dec.access_payload) != 11 or dec.access_payload[0] != AMARAN_TELINK_OPCODE:
        raise ValueError(f"Unexpected Amaran access payload: {dec.access_payload.hex()}")
    return dec, dec.access_payload[1:]


def amaran_pack_proxy_config_pdu(
    opcode: int,
    parameters: bytes,
    net_key: bytes,
    iv_index: int,
    seq: int,
    src: int = AMARAN_LOCAL_SRC,
    *,
    mic_len: int = 4,
) -> bytes:
    """打包 Telink BLE Mesh Proxy Configuration PDU（`Proxy Type = 0x02`）。

    注意：Amaran / Telink SDK 实机验证使用 4-byte MIC（与标准 SIG Mesh §3.8.7.2 的 8-byte 不同）；
    可通过 `mic_len=8` 切换标准 8-byte MIC 兼容其他代理节点。
    """
    nid, enc_key, priv_key = godox_mesh.mesh_k2(net_key)
    seq_b = (seq & 0xFFFFFF).to_bytes(3, "big")
    src_b = (src & 0xFFFF).to_bytes(2, "big")
    nonce = bytes([0x03, 0x00]) + seq_b + src_b + b"\x00\x00" + (iv_index & 0xFFFFFFFF).to_bytes(4, "big")
    plain = b"\x00\x00" + bytes([opcode & 0x7F]) + parameters
    enc = godox_mesh.aes_ccm_encrypt(enc_key, nonce, plain, mic_len)
    raw_pdu = bytes([((iv_index & 1) << 7) | nid, 0x80]) + seq_b + src_b + enc
    return bytes([AMARAN_PROXY_TYPE_CONFIG]) + godox_mesh.mesh_obfuscate(raw_pdu, priv_key, iv_index)


def amaran_build_proxy_handshake_pdus(
    net_key: bytes,
    iv_index: int,
    seq_start: int,
    src: int = AMARAN_LOCAL_SRC,
    extra_addrs: Sequence[int] = (),
) -> List[bytes]:
    """构造连接 Telink Mesh Proxy 必须发送的两条白名单初始化帧：
    1. Set Filter Type = Whitelist (0x00)
    2. Add Addresses = [src, *extra_addrs] (默认 `[0x0001]`)
    """
    pdu1 = amaran_pack_proxy_config_pdu(
        AMARAN_PROXY_CFG_SET_FILTER_TYPE,
        bytes([AMARAN_PROXY_FILTER_WHITELIST]),
        net_key,
        iv_index,
        seq_start,
        src,
    )
    addrs = [src] + [a for a in extra_addrs if a != src]
    addr_bytes = b"".join((a & 0xFFFF).to_bytes(2, "big") for a in addrs)
    pdu2 = amaran_pack_proxy_config_pdu(
        AMARAN_PROXY_CFG_ADD_ADDRESSES,
        addr_bytes,
        net_key,
        iv_index,
        seq_start + 1,
        src,
    )
    return [pdu1, pdu2]


def amaran_parse_iv_index_from_proxy(data: bytes) -> Optional[int]:
    """从 Proxy Data Out (`0x2ADE`) 通知中的 Secure Network Beacon 解析 32-bit IV Index。"""
    if len(data) < 23:
        return None
    if (data[0] & 0x3F) != AMARAN_PROXY_TYPE_BEACON:
        return None
    if data[1] != 0x01:  # Secure Network Beacon
        return None
    return int.from_bytes(data[11:15], "big")


# --------------------------------------------------------------------------- #
# 本地 Amaran Desktop `amaran.db` 只读一键导入（Windows / macOS）
# --------------------------------------------------------------------------- #

def find_amaran_db() -> Optional[Path]:
    """自动查找本机 Amaran Desktop App 的 SQLite 数据库 `amaran.db`。"""
    home = Path.home()
    roots: List[Path] = []
    if os.name == "nt":
        for env_key in ("APPDATA", "LOCALAPPDATA"):
            base = os.environ.get(env_key)
            if base:
                roots.append(Path(base) / "amaran Desktop")
                roots.append(Path(base) / "Amaran Desktop")
    else:
        roots.append(home / "Library" / "Application Support" / "amaran Desktop")
        roots.append(home / ".config" / "amaran Desktop")

    candidates: List[Path] = []
    for r in roots:
        if r.is_dir():
            candidates.extend(sorted(r.rglob("amaran.db")))
    if not candidates:
        return None
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[0]


def load_amaran_db(db_path: Optional[Path | str] = None) -> Dict[str, Any]:
    """以只读模式解析 `amaran.db`，提取 `net_key`、`app_key` 和已配网灯具列表（如 Pano 60c）。"""
    path = Path(db_path) if db_path is not None else find_amaran_db()
    if path is None or not path.is_file():
        raise FileNotFoundError("未在本机找到 Amaran Desktop 数据库 (amaran.db)，请先在 Amaran App 配网或手动填写 Mesh NetKey/AppKey")

    uri = f"file:{path.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        cur = conn.cursor()
        row = cur.execute("SELECT net_key, app_key FROM mesh LIMIT 1").fetchone()
        if not row or not row[0] or not row[1]:
            raise ValueError("amaran.db 的 mesh 表中未找到有效的 net_key / app_key")
        net_key = str(row[0]).strip().upper()
        app_key = str(row[1]).strip().upper()
        if len(bytes.fromhex(net_key)) != 16 or len(bytes.fromhex(app_key)) != 16:
            raise ValueError("amaran.db 中的 net_key / app_key 长度不是 16 字节")

        lights: List[Dict[str, Any]] = []
        for mac, node_addr, name in cur.execute(
            "SELECT mac_address, node_address, name FROM fixtures WHERE node_address > 1 ORDER BY node_address"
        ):
            try:
                addr = int(node_addr)
            except (TypeError, ValueError):
                continue
            if addr < 2 or not mac:
                continue
            lights.append({
                "name": (str(name).strip() if name else f"Amaran {addr}"),
                "mac": str(mac).strip().upper(),
                "mesh_addr": addr,
                "mesh_addr_hex": f"0x{addr:04X}",
            })
        return {
            "db_path": str(path),
            "net_key": net_key,
            "app_key": app_key,
            "lights": lights,
        }
    finally:
        conn.close()
