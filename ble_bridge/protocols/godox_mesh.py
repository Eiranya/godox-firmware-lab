#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
神牛 (Godox) BLE Mesh 常亮灯 & 非 Mesh 引闪器协议库（零外部依赖纯 Python）
==========================================================================
整合圆桌专家 4 实证逆向成果（来源：Godox Light 4.1.0 APK、LK8620/8720/8728B 蓝牙固件、
63 款 MCU 固件反汇编、UL60Bi 7 条真实加密 Proxy PDU 抓包及 Godox Flash 1.3.3）：

1. 完整 FIPS-197 AES-128 ECB / RFC-4493 AES-CMAC / RFC-3610 AES-CCM（纯 Python 零依赖）
2. Bluetooth SIG Mesh 密码学与组网层：
   - s1 / k1 / k2 / k3 / k4、Header Obfuscation、Segmented Upper Transport
   - GATT Proxy 0x1828 (0x2ADD/0x2ADE) & Proxy Configuration (0x02 白名单登录)
   - BLE Advertising Bearer (AD Type 0x2A) 无连接广播直发（零连接群控/闪光同步）
3. 神牛私有 Vendor Model (0x0211:0x0000, Opcode REQ 0x0211F0 / RSP 0x0211F1) 应用层：
   - V2 8B 定长帧与 V3 变长帧 + CRC-8/MAXIM-DOW
   - 全命令覆盖：FE(开关机-极性反转), F0(CCT+G/M+曲线), F1(HSI-小端Hue), F2(8-bit RGBW),
     F3(旧FX), F4(旧色纸), F5(风扇), F7(新参数化FX-含硬件单次触发闪光 trigger=0x01/0x02
     与原生 RGB 色块编程序列 0x0E FadeIn / 0x0F Flow / 0x10 Chase), F8(新色纸),
     F9(16-bit 扩展 RGB), FA(CIE xy), FC(寄存器/Smoothness=OFF), FD(状态/电量/版本)
4. 神牛非 Mesh 引闪器 BLE GATT 协议（0xFFF0/0xFEC0）：
   - 6 位密码挑战认证、Sync/Test 引闪、A1 分组、A0 全局/频闪 Multi、E0 心跳
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from enum import IntEnum
from typing import Dict, List, Optional, Sequence, Tuple

from .crc_utils import crc8_maxim

# =============================================================================
# 1. 纯 Python 零依赖 AES-128 / AES-CMAC / AES-CCM
# =============================================================================

_AES_SBOX = (
    0x63, 0x7C, 0x77, 0x7B, 0xF2, 0x6B, 0x6F, 0xC5, 0x30, 0x01, 0x67, 0x2B, 0xFE, 0xD7, 0xAB, 0x76,
    0xCA, 0x82, 0xC9, 0x7D, 0xFA, 0x59, 0x47, 0xF0, 0xAD, 0xD4, 0xA2, 0xAF, 0x9C, 0xA4, 0x72, 0xC0,
    0xB7, 0xFD, 0x93, 0x26, 0x36, 0x3F, 0xF7, 0xCC, 0x34, 0xA5, 0xE5, 0xF1, 0x71, 0xD8, 0x31, 0x15,
    0x04, 0xC7, 0x23, 0xC3, 0x18, 0x96, 0x05, 0x9A, 0x07, 0x12, 0x80, 0xE2, 0xEB, 0x27, 0xB2, 0x75,
    0x09, 0x83, 0x2C, 0x1A, 0x1B, 0x6E, 0x5A, 0xA0, 0x52, 0x3B, 0xD6, 0xB3, 0x29, 0xE3, 0x2F, 0x84,
    0x53, 0xD1, 0x00, 0xED, 0x20, 0xFC, 0xB1, 0x5B, 0x6A, 0xCB, 0xBE, 0x39, 0x4A, 0x4C, 0x58, 0xCF,
    0xD0, 0xEF, 0xAA, 0xFB, 0x43, 0x4D, 0x33, 0x85, 0x45, 0xF9, 0x02, 0x7F, 0x50, 0x3C, 0x9F, 0xA8,
    0x51, 0xA3, 0x40, 0x8F, 0x92, 0x9D, 0x38, 0xF5, 0xBC, 0xB6, 0xDA, 0x21, 0x10, 0xFF, 0xF3, 0xD2,
    0xCD, 0x0C, 0x13, 0xEC, 0x5F, 0x97, 0x44, 0x17, 0xC4, 0xA7, 0x7E, 0x3D, 0x64, 0x5D, 0x19, 0x73,
    0x60, 0x81, 0x4F, 0xDC, 0x22, 0x2A, 0x90, 0x88, 0x46, 0xEE, 0xB8, 0x14, 0xDE, 0x5E, 0x0B, 0xDB,
    0xE0, 0x32, 0x3A, 0x0A, 0x49, 0x06, 0x24, 0x5C, 0xC2, 0xD3, 0xAC, 0x62, 0x91, 0x95, 0xE4, 0x79,
    0xE7, 0xC8, 0x37, 0x6D, 0x8D, 0xD5, 0x4E, 0xA9, 0x6C, 0x56, 0xF4, 0xEA, 0x65, 0x7A, 0xAE, 0x08,
    0xBA, 0x78, 0x25, 0x2E, 0x1C, 0xA6, 0xB4, 0xC6, 0xE8, 0xDD, 0x74, 0x1F, 0x4B, 0xBD, 0x8B, 0x8A,
    0x70, 0x3E, 0xB5, 0x66, 0x48, 0x03, 0xF6, 0x0E, 0x61, 0x35, 0x57, 0xB9, 0x86, 0xC1, 0x1D, 0x9E,
    0xE1, 0xF8, 0x98, 0x11, 0x69, 0xD9, 0x8E, 0x94, 0x9B, 0x1E, 0x87, 0xE9, 0xCE, 0x55, 0x28, 0xDF,
    0x8C, 0xA1, 0x89, 0x0D, 0xBF, 0xE6, 0x42, 0x68, 0x41, 0x99, 0x2D, 0x0F, 0xB0, 0x54, 0xBB, 0x16,
)
_AES_RCON = (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36)


def _xtime(a: int) -> int:
    return ((a << 1) ^ 0x1B) & 0xFF if (a & 0x80) else (a << 1)


def _aes128_expand_key(key: bytes) -> List[List[int]]:
    if len(key) != 16:
        raise ValueError("AES-128 key must be 16 bytes")
    w = [list(key[i : i + 4]) for i in range(0, 16, 4)]
    for i in range(4, 44):
        temp = list(w[i - 1])
        if i % 4 == 0:
            temp = [
                _AES_SBOX[temp[1]] ^ _AES_RCON[i // 4 - 1],
                _AES_SBOX[temp[2]],
                _AES_SBOX[temp[3]],
                _AES_SBOX[temp[0]],
            ]
        w.append([w[i - 4][j] ^ temp[j] for j in range(4)])
    return [w[r * 4] + w[r * 4 + 1] + w[r * 4 + 2] + w[r * 4 + 3] for r in range(11)]


def aes128_ecb_encrypt_block(key: bytes, block: bytes) -> bytes:
    """FIPS-197 AES-128 单块加密（16B -> 16B）。"""
    if len(block) != 16:
        raise ValueError("AES block must be 16 bytes")
    rk = _aes128_expand_key(key)
    s = [block[i] ^ rk[0][i] for i in range(16)]
    for rnd in range(1, 11):
        t = [
            _AES_SBOX[s[0]],  _AES_SBOX[s[5]],  _AES_SBOX[s[10]], _AES_SBOX[s[15]],
            _AES_SBOX[s[4]],  _AES_SBOX[s[9]],  _AES_SBOX[s[14]], _AES_SBOX[s[3]],
            _AES_SBOX[s[8]],  _AES_SBOX[s[13]], _AES_SBOX[s[2]],  _AES_SBOX[s[7]],
            _AES_SBOX[s[12]], _AES_SBOX[s[1]],  _AES_SBOX[s[6]],  _AES_SBOX[s[11]],
        ]
        if rnd < 10:
            m = [0] * 16
            for c in range(4):
                i = c * 4
                a0, a1, a2, a3 = t[i], t[i + 1], t[i + 2], t[i + 3]
                u = a0 ^ a1 ^ a2 ^ a3
                m[i]     = a0 ^ u ^ _xtime(a0 ^ a1)
                m[i + 1] = a1 ^ u ^ _xtime(a1 ^ a2)
                m[i + 2] = a2 ^ u ^ _xtime(a2 ^ a3)
                m[i + 3] = a3 ^ u ^ _xtime(a3 ^ a0)
            t = m
        k = rk[rnd]
        s = [t[i] ^ k[i] for i in range(16)]
    return bytes(s)


def _xor_bytes(a: bytes, b: bytes) -> bytes:
    return bytes(x ^ y for x, y in zip(a, b))


def _left_shift_1bit(block: bytes) -> bytes:
    val = int.from_bytes(block, "big")
    return ((val << 1) & ((1 << 128) - 1)).to_bytes(16, "big")


def aes_cmac(key: bytes, data: bytes) -> bytes:
    """RFC-4493 AES-128-CMAC。"""
    rb = bytes([0] * 15 + [0x87])
    l_block = aes128_ecb_encrypt_block(key, bytes(16))
    k1 = _left_shift_1bit(l_block)
    if l_block[0] & 0x80:
        k1 = _xor_bytes(k1, rb)
    k2 = _left_shift_1bit(k1)
    if k1[0] & 0x80:
        k2 = _xor_bytes(k2, rb)

    n = (len(data) + 15) // 16
    if n == 0:
        n = 1
        complete = False
    else:
        complete = (len(data) % 16 == 0)

    last_start = (n - 1) * 16
    if complete:
        m_last = _xor_bytes(data[last_start:], k1)
    else:
        rem = data[last_start:]
        padded = rem + b"\x80" + bytes(15 - len(rem))
        m_last = _xor_bytes(padded, k2)

    x = bytes(16)
    for i in range(n - 1):
        y = _xor_bytes(x, data[i * 16 : (i + 1) * 16])
        x = aes128_ecb_encrypt_block(key, y)
    return aes128_ecb_encrypt_block(key, _xor_bytes(x, m_last))


def _ccm_cbc_mac(key: bytes, nonce: bytes, plaintext: bytes, mic_len: int, aad: bytes = b"") -> bytes:
    if len(nonce) != 13:
        raise ValueError("Bluetooth Mesh AES-CCM requires 13-byte nonce (L=2)")
    if mic_len not in (4, 8):
        raise ValueError("mic_len must be 4 or 8")
    l_field = 2
    flags = ((1 if aad else 0) << 6) | (((mic_len - 2) // 2) << 3) | (l_field - 1)
    b0 = bytes([flags]) + nonce + len(plaintext).to_bytes(2, "big")
    x = aes128_ecb_encrypt_block(key, b0)

    if aad:
        aad_buf = len(aad).to_bytes(2, "big") + aad
        if len(aad_buf) % 16:
            aad_buf += bytes(16 - (len(aad_buf) % 16))
        for i in range(0, len(aad_buf), 16):
            x = aes128_ecb_encrypt_block(key, _xor_bytes(x, aad_buf[i : i + 16]))

    if plaintext:
        pt_buf = plaintext + (bytes(16 - (len(plaintext) % 16)) if len(plaintext) % 16 else b"")
        for i in range(0, len(pt_buf), 16):
            x = aes128_ecb_encrypt_block(key, _xor_bytes(x, pt_buf[i : i + 16]))
    return x[:mic_len]


def _ccm_ctr_crypt(key: bytes, nonce: bytes, data: bytes) -> Tuple[bytes, bytes]:
    s0 = aes128_ecb_encrypt_block(key, bytes([0x01]) + nonce + b"\x00\x00")
    out = bytearray()
    ctr = 1
    for i in range(0, len(data), 16):
        si = aes128_ecb_encrypt_block(key, bytes([0x01]) + nonce + ctr.to_bytes(2, "big"))
        chunk = data[i : i + 16]
        out.extend(_xor_bytes(chunk, si[: len(chunk)]))
        ctr += 1
    return bytes(out), s0


def aes_ccm_encrypt(key: bytes, nonce: bytes, plaintext: bytes, mic_len: int, aad: bytes = b"") -> bytes:
    """RFC-3610 AES-128-CCM 加密（13B nonce, 4/8B MIC）。"""
    tag = _ccm_cbc_mac(key, nonce, plaintext, mic_len, aad)
    ct, s0 = _ccm_ctr_crypt(key, nonce, plaintext)
    enc_tag = _xor_bytes(tag, s0[:mic_len])
    return ct + enc_tag


def aes_ccm_decrypt(key: bytes, nonce: bytes, ciphertext_and_tag: bytes, mic_len: int, aad: bytes = b"") -> bytes:
    """RFC-3610 AES-128-CCM 解密并校验 MIC。"""
    if len(ciphertext_and_tag) < mic_len:
        raise ValueError("AES-CCM ciphertext shorter than MIC")
    ct = ciphertext_and_tag[:-mic_len]
    enc_tag = ciphertext_and_tag[-mic_len:]
    pt, s0 = _ccm_ctr_crypt(key, nonce, ct)
    expected_tag = _ccm_cbc_mac(key, nonce, pt, mic_len, aad)
    actual_tag = _xor_bytes(enc_tag, s0[:mic_len])
    if actual_tag != expected_tag:
        raise ValueError("AES-CCM MIC verification failed")
    return pt


# =============================================================================
# 2. Bluetooth SIG Mesh 密钥派生、Proxy 0x1828 与 ADV Bearer (AD Type 0x2A)
# =============================================================================

def mesh_s1(m: bytes) -> bytes:
    return aes_cmac(bytes(16), m)


def mesh_k1(n: bytes, salt: bytes, p: bytes) -> bytes:
    t = aes_cmac(salt, n)
    return aes_cmac(t, p)


def mesh_k2(net_key: bytes, p: bytes = b"\x00") -> Tuple[int, bytes, bytes]:
    """派生 (NID, EncryptionKey, PrivacyKey)。"""
    t = aes_cmac(mesh_s1(b"smk2"), net_key)
    t1 = aes_cmac(t, p + b"\x01")
    t2 = aes_cmac(t, t1 + p + b"\x02")
    t3 = aes_cmac(t, t2 + p + b"\x03")
    return t1[15] & 0x7F, t2, t3


def mesh_k3(net_key: bytes) -> bytes:
    """派生 8 字节 Network ID。"""
    t = aes_cmac(mesh_s1(b"smk3"), net_key)
    return aes_cmac(t, b"id64\x01")[8:]


def mesh_k4(app_key: bytes) -> int:
    """派生 6-bit Application Key Identifier (AID)。"""
    t = aes_cmac(mesh_s1(b"smk4"), app_key)
    return aes_cmac(t, b"id6\x01")[15] & 0x3F


def mesh_obfuscate(network_pdu: bytes, privacy_key: bytes, iv_index: int) -> bytes:
    """Bluetooth Mesh Network Header 混淆 / 反混淆（对称操作）。"""
    privacy_random = network_pdu[7:14]
    privacy_plaintext = bytes(5) + iv_index.to_bytes(4, "big") + privacy_random
    pecb = aes128_ecb_encrypt_block(privacy_key, privacy_plaintext)
    obf = bytes(network_pdu[i] ^ pecb[i - 1] for i in range(1, 7))
    return network_pdu[0:1] + obf + network_pdu[7:]


def mesh_encrypt_access(
    access_payload: bytes,
    app_key: bytes,
    iv_index: int,
    seq: int,
    src: int,
    dst: int,
) -> bytes:
    nonce = (
        bytes([0x01, 0x00])
        + seq.to_bytes(3, "big")
        + src.to_bytes(2, "big")
        + dst.to_bytes(2, "big")
        + iv_index.to_bytes(4, "big")
    )
    aid = mesh_k4(app_key)
    return bytes([0x40 | aid]) + aes_ccm_encrypt(app_key, nonce, access_payload, 4)


def mesh_decrypt_access(
    encrypted_access: bytes,
    app_key: bytes,
    iv_index: int,
    seq: int,
    src: int,
    dst: int,
) -> bytes:
    nonce = (
        bytes([0x01, 0x00])
        + seq.to_bytes(3, "big")
        + src.to_bytes(2, "big")
        + dst.to_bytes(2, "big")
        + iv_index.to_bytes(4, "big")
    )
    return aes_ccm_decrypt(app_key, nonce, encrypted_access[1:], 4)


def mesh_segment_upper_transport(header_byte: int, upper: bytes, seq_zero: int) -> List[bytes]:
    """当 Access Payload > 11B（如 V3 F7/F8/F9/FC）时，按 SIG Mesh 规范分片（12B/片）。"""
    seg_size = 12
    count = (len(upper) + seg_size - 1) // seg_size
    if not 1 <= count <= 32:
        raise ValueError(f"Upper transport PDU too large to segment: {len(upper)} bytes")
    seg_n = count - 1
    seq_zero &= 0x1FFF
    segments: List[bytes] = []
    for seg_o in range(count):
        seg_hdr = bytes([
            0x80 | (header_byte & 0x7F),
            (seq_zero >> 6) & 0x7F,
            ((seq_zero & 0x3F) << 2) | (seg_o >> 3),
            ((seg_o & 0x07) << 5) | seg_n,
        ])
        segments.append(seg_hdr + upper[seg_o * seg_size : (seg_o + 1) * seg_size])
    return segments


def mesh_pack_network_pdu(
    lower_transport_pdu: bytes,
    net_key: bytes,
    iv_index: int,
    seq: int,
    src: int,
    dst: int,
    ttl: int = 10,
    ctl: int = 0,
) -> bytes:
    """打包单条原始 Mesh Network PDU（不含 Proxy 0x00 头，可直接封装 ADV Bearer AD Type 0x2A）。"""
    nid, enc_key, priv_key = mesh_k2(net_key)
    ctl_ttl = ((ctl & 1) << 7) | (ttl & 0x7F)
    seq_b = seq.to_bytes(3, "big")
    src_b = src.to_bytes(2, "big")
    nonce = bytes([0x00, ctl_ttl]) + seq_b + src_b + b"\x00\x00" + iv_index.to_bytes(4, "big")
    plain_net = dst.to_bytes(2, "big") + lower_transport_pdu
    mic_len = 8 if ctl else 4
    enc_net = aes_ccm_encrypt(enc_key, nonce, plain_net, mic_len)
    byte0 = ((iv_index & 1) << 7) | nid
    raw_net_pdu = bytes([byte0, ctl_ttl]) + seq_b + src_b + enc_net
    return mesh_obfuscate(raw_net_pdu, priv_key, iv_index)


def mesh_pack_proxy_pdus(
    access_payload: bytes,
    net_key: bytes,
    app_key: bytes,
    iv_index: int,
    seq: int,
    src: int,
    dst: int,
    ttl: int = 10,
) -> List[bytes]:
    """打包 GATT Proxy Network PDU 列表（自动处理 <=11B 非分片与 >11B 标准分片）。"""
    enc_access = mesh_encrypt_access(access_payload, app_key, iv_index, seq, src, dst)
    if len(access_payload) <= 11:
        lowers = [enc_access]
    else:
        lowers = mesh_segment_upper_transport(enc_access[0], enc_access[1:], seq & 0x1FFF)
    out: List[bytes] = []
    for idx, lower in enumerate(lowers):
        net_pdu = mesh_pack_network_pdu(lower, net_key, iv_index, seq + idx, src, dst, ttl=ttl, ctl=0)
        out.append(b"\x00" + net_pdu)
    return out


def mesh_pack_adv_bearer_pdu(network_pdu: bytes) -> bytes:
    """将单条 Network PDU 封装为 BLE Advertising Bearer AD Structure (AD Type 0x2A = Mesh Message)。"""
    return bytes([len(network_pdu) + 1, 0x2A]) + network_pdu


def mesh_pack_adv_bearer_pdus(
    access_payload: bytes,
    net_key: bytes,
    app_key: bytes,
    iv_index: int,
    seq: int,
    src: int,
    dst: int,
    ttl: int = 10,
) -> List[bytes]:
    """将 Access Payload 直接打包为 1 条或多条 BLE ADV Bearer (AD Type 0x2A) 广播载荷（<=31B）。"""
    proxy_pdus = mesh_pack_proxy_pdus(access_payload, net_key, app_key, iv_index, seq, src, dst, ttl=ttl)
    return [mesh_pack_adv_bearer_pdu(p[1:]) for p in proxy_pdus]


def mesh_pack_proxy_config_pdu(
    opcode: int,
    parameters: bytes,
    net_key: bytes,
    iv_index: int,
    seq: int,
    src: int,
) -> bytes:
    """打包 Mesh Proxy Configuration PDU（白名单过滤初始化与序列号探针用，Proxy Type=0x02）。"""
    nid, enc_key, priv_key = mesh_k2(net_key)
    seq_b = seq.to_bytes(3, "big")
    src_b = src.to_bytes(2, "big")
    nonce = bytes([0x03, 0x00]) + seq_b + src_b + b"\x00\x00" + iv_index.to_bytes(4, "big")
    plain = b"\x00\x00" + bytes([opcode]) + parameters
    enc = aes_ccm_encrypt(enc_key, nonce, plain, 8)
    raw_pdu = bytes([((iv_index & 1) << 7) | nid, 0x80]) + seq_b + src_b + enc
    return b"\x02" + mesh_obfuscate(raw_pdu, priv_key, iv_index)


@dataclass(frozen=True)
class DecryptedMeshMessage:
    src: int
    dst: int
    seq: int
    ttl: int
    access_payload: bytes


def mesh_decrypt_network_pdu(
    network_pdu: bytes,
    net_key: bytes,
    app_key: bytes,
    iv_index: int,
) -> DecryptedMeshMessage:
    """解密单包非分片原始 Mesh Network PDU。"""
    _, enc_key, priv_key = mesh_k2(net_key)
    deobf = mesh_obfuscate(network_pdu, priv_key, iv_index)
    ctl_ttl = deobf[1]
    if ctl_ttl & 0x80:
        raise ValueError("Control PDU (CTL=1) has no Access Payload")
    ttl = ctl_ttl & 0x7F
    seq = int.from_bytes(deobf[2:5], "big")
    src = int.from_bytes(deobf[5:7], "big")
    nonce = bytes([0x00, ctl_ttl]) + deobf[2:7] + b"\x00\x00" + iv_index.to_bytes(4, "big")
    plain_net = aes_ccm_decrypt(enc_key, nonce, deobf[7:], 4)
    dst = int.from_bytes(plain_net[0:2], "big")
    lower = plain_net[2:]
    if lower[0] & 0x80:
        raise ValueError("Segmented Lower Transport PDU requires reassembly")
    access_payload = mesh_decrypt_access(lower, app_key, iv_index, seq, src, dst)
    return DecryptedMeshMessage(src=src, dst=dst, seq=seq, ttl=ttl, access_payload=access_payload)


def mesh_decrypt_proxy_pdu(
    proxy_pdu: bytes,
    net_key: bytes,
    app_key: bytes,
    iv_index: int,
) -> DecryptedMeshMessage:
    """解密单包非分片 Mesh Proxy Network PDU。"""
    if not proxy_pdu or proxy_pdu[0] != 0x00:
        raise ValueError("Expected complete Proxy Network PDU (header 0x00)")
    return mesh_decrypt_network_pdu(proxy_pdu[1:], net_key, app_key, iv_index)


def mesh_reassemble_and_decrypt_proxy_pdus(
    proxy_pdus: Sequence[bytes],
    net_key: bytes,
    app_key: bytes,
    iv_index: int,
) -> DecryptedMeshMessage:
    """重组并解密分片（或多包）Mesh Proxy Network PDUs。"""
    if len(proxy_pdus) == 1:
        try:
            return mesh_decrypt_proxy_pdu(proxy_pdus[0], net_key, app_key, iv_index)
        except ValueError as exc:
            if "Segmented" not in str(exc):
                raise
    _, enc_key, priv_key = mesh_k2(net_key)
    chunks: Dict[int, bytes] = {}
    hdr_byte = 0
    src = dst = ttl = first_seq = 0
    seg_n_expected = -1
    for pdu in proxy_pdus:
        if not pdu or pdu[0] != 0x00:
            raise ValueError("Expected Proxy Network PDU")
        deobf = mesh_obfuscate(pdu[1:], priv_key, iv_index)
        ctl_ttl = deobf[1]
        ttl = ctl_ttl & 0x7F
        seq = int.from_bytes(deobf[2:5], "big")
        src = int.from_bytes(deobf[5:7], "big")
        nonce = bytes([0x00, ctl_ttl]) + deobf[2:7] + b"\x00\x00" + iv_index.to_bytes(4, "big")
        plain_net = aes_ccm_decrypt(enc_key, nonce, deobf[7:], 4)
        dst = int.from_bytes(plain_net[0:2], "big")
        lower = plain_net[2:]
        hdr_byte = lower[0] & 0x7F
        seq_zero = ((lower[1] & 0x7F) << 6) | ((lower[2] >> 2) & 0x3F)
        seg_o = ((lower[2] & 0x03) << 3) | ((lower[3] >> 5) & 0x07)
        seg_n = lower[3] & 0x1F
        seg_n_expected = seg_n
        if seg_o == 0:
            first_seq = (seq & ~0x1FFF) | seq_zero
            if first_seq > seq:
                first_seq -= 0x2000
        chunks[seg_o] = lower[4:]
    upper = b"".join(chunks[i] for i in range(seg_n_expected + 1))
    access_payload = mesh_decrypt_access(bytes([hdr_byte]) + upper, app_key, iv_index, first_seq, src, dst)
    return DecryptedMeshMessage(src=src, dst=dst, seq=first_seq, ttl=ttl, access_payload=access_payload)


def mesh_reassemble_and_decrypt_adv_pdus(
    adv_pdus: Sequence[bytes],
    net_key: bytes,
    app_key: bytes,
    iv_index: int,
) -> DecryptedMeshMessage:
    """从 AD Type 0x2A 广播结构列表剥离前导 [len, 0x2A] 并重组解密。"""
    proxy_equiv: List[bytes] = []
    for ad in adv_pdus:
        if len(ad) < 3 or ad[1] != 0x2A or ad[0] != len(ad) - 1:
            raise ValueError(f"非法 Mesh ADV Bearer AD Structure: {ad.hex()}")
        proxy_equiv.append(b"\x00" + ad[2:])
    return mesh_reassemble_and_decrypt_proxy_pdus(proxy_equiv, net_key, app_key, iv_index)


# =============================================================================
# 3. 神牛 BLE Mesh 常亮灯应用层协议 (V2 定长 8B & V3 变长)
# =============================================================================

GODOX_MESH_PROXY_SERVICE = "00001828-0000-1000-8000-00805f9b34fb"
GODOX_MESH_PROXY_DATA_IN = "00002add-0000-1000-8000-00805f9b34fb"
GODOX_MESH_PROXY_DATA_OUT = "00002ade-0000-1000-8000-00805f9b34fb"
GODOX_MESH_PROV_SERVICE = "00001827-0000-1000-8000-00805f9b34fb"
GODOX_MESH_PROV_DATA_IN = "00002adb-0000-1000-8000-00805f9b34fb"
GODOX_MESH_PROV_DATA_OUT = "00002adc-0000-1000-8000-00805f9b34fb"
GODOX_SIDE_GATT_SERVICE = "0000fff0-0000-1000-8000-00805f9b34fb"
GODOX_SIDE_GATT_CHAR_RW = "0000fff3-0000-1000-8000-00805f9b34fb"

GODOX_COMPANY_ID = 0x0211
GODOX_VENDOR_MODEL_ID = 0x0000
GODOX_OPCODE_REQ = 0x0211F0  # 线字节: F0 11 02
GODOX_OPCODE_RSP = 0x0211F1  # 线字节: F1 11 02
GODOX_ADV_LOCAL_NAME = "GD_LED"

# Telink Fast Provisioning 公开默认网络参数（蓝牙固件 >= 85）
TELINK_FAST_PROV_NET_KEY = bytes.fromhex("a1d7364cd842ad18c17c74656c696e6b")
TELINK_FAST_PROV_APP_KEY = bytes.fromhex("a2964771734fbd76e3b474656c696e6b")
TELINK_FAST_PROV_IV_INDEX = 0x12345678


def godox_crc8(data: bytes) -> int:
    """神牛全系通用 CRC-8/MAXIM-DOW（复用统一 crc_utils）。"""
    return crc8_maxim(data)


def godox_encode_vendor_opcode(opcode: int = GODOX_OPCODE_REQ) -> bytes:
    """24-bit Telink Vendor Opcode 小端编码：0x0211F0 -> F0 11 02。"""
    return opcode.to_bytes(3, "little")


def godox_wrap_access_payload(frame: bytes, opcode: int = GODOX_OPCODE_REQ) -> bytes:
    """将 V2/V3 帧前加 3B Vendor Opcode 组成 SIG Mesh Access Payload。"""
    return godox_encode_vendor_opcode(opcode) + frame


def godox_split_brightness(brightness: float) -> Tuple[int, int]:
    """拆分亮度 0.0–100.0 为 (整数百分比 0–100, 十分位 0–9)。"""
    if not (0.0 <= brightness <= 100.0):
        raise ValueError(f"Godox brightness out of range: {brightness}")
    tenths_total = int((Decimal(str(brightness)) * 10).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return divmod(tenths_total, 10)


def godox_build_v2(sub_cmd: int, end_byte: int, data: bytes) -> bytes:
    """V2 8 字节定长帧：[sub][d0..d4 (FF-padded)][end][crc8]。"""
    if len(data) > 5:
        raise ValueError("V2 data must be <= 5 bytes")
    body = bytes([sub_cmd]) + data + b"\xFF" * (5 - len(data)) + bytes([end_byte])
    return body + bytes([godox_crc8(body)])


def godox_parse_v2(frame: bytes) -> Tuple[int, bytes, int]:
    """校验并解包 V2 8 字节帧 -> (sub_cmd, data_5bytes, end_byte)。"""
    if len(frame) != 8:
        raise ValueError(f"V2 frame must be 8 bytes, got {len(frame)}")
    calc = godox_crc8(frame[:7])
    if calc != frame[7]:
        raise ValueError(f"Godox V2 CRC8 mismatch: expected 0x{calc:02x}, got 0x{frame[7]:02x}")
    return frame[0], frame[1:6], frame[6]


def godox_build_v3(sub_cmd: int, body: bytes) -> bytes:
    """V3 变长帧：[sub][len = len(body)+3][body...][crc8]。"""
    total_len = len(body) + 3
    if total_len > 255:
        raise ValueError("V3 total frame length exceeds 255")
    prefix = bytes([sub_cmd, total_len]) + body
    return prefix + bytes([godox_crc8(prefix)])


def godox_parse_v3(frame: bytes) -> Tuple[int, bytes]:
    """校验并解包 V3 变长帧 -> (sub_cmd, body)。"""
    if len(frame) < 4:
        raise ValueError("V3 frame too short")
    if frame[1] != len(frame):
        raise ValueError(f"V3 length mismatch: header={frame[1]}, actual={len(frame)}")
    if godox_crc8(frame[:-1]) != frame[-1]:
        raise ValueError("Godox V3 CRC8 mismatch")
    return frame[0], frame[2:-1]


# --- 业务命令构造器 ---

def godox_cmd_power(on: bool) -> bytes:
    """开关机 (0xFE)：极性反转！0x00=开灯, 0x01=关灯。"""
    return godox_build_v2(0xFE, 0xFF, bytes([0x00 if on else 0x01]))


def godox_cmd_cct(
    brightness: float,
    kelvin: int,
    *,
    gm: int = 0,
    supports_gm: bool = False,
    curve: int = 0,
) -> bytes:
    """CCT 双色温 (0xF0)：curve 0=Linear, 1=S-Curve, 2=Exp, 3=Log, 0xFF=保持。"""
    pct, tenths = godox_split_brightness(brightness)
    if not (100 <= kelvin <= 25500):
        raise ValueError(f"CCT out of wire range: {kelvin}")
    if not (-100 <= gm <= 100):
        raise ValueError(f"G/M tint out of range: {gm}")
    curve_b = curve if 0 <= curve <= 3 else 0xFF
    return godox_build_v2(
        0xF0,
        tenths,
        bytes([pct, kelvin // 100, (gm + 50) & 0xFF, curve_b, (gm & 0xFF) if supports_gm else 0]),
    )


def godox_cmd_hsi(brightness: float, hue: int, saturation: int, *, mode: int = 0) -> bytes:
    """HSI 全彩 (0xF1)：Hue 为全协议唯一小端 u16le。"""
    pct, tenths = godox_split_brightness(brightness)
    if not (0 <= hue <= 360 and 0 <= saturation <= 100):
        raise ValueError("Invalid HSI bounds")
    return godox_build_v2(0xF1, tenths, bytes([pct, hue & 0xFF, (hue >> 8) & 0xFF, saturation, mode]))


def godox_cmd_rgbw(brightness: float, r: int, g: int, b: int, w: int = 0) -> bytes:
    """8-bit RGBW (0xF2, rgbDisplay=0)。"""
    pct, tenths = godox_split_brightness(brightness)
    if any(not 0 <= c <= 255 for c in (r, g, b, w)):
        raise ValueError("RGBW channel must be 0..255")
    return godox_build_v2(0xF2, tenths, bytes([pct, r, g, b, w]))


def godox_cmd_rgb_wide(
    brightness: float,
    r: int,
    g: int,
    b: int,
    *,
    rgb_type: int = 0,
    extra: Tuple[int, int, int] = (0, 0, 0),
) -> bytes:
    """16-bit 扩展 RGB (0xF9 V3, rgbDisplay=1/2)：每通道 0..1000 大端。"""
    pct, tenths = godox_split_brightness(brightness)
    ch = (r, g, b, *extra)
    if any(not 0 <= c <= 1000 for c in ch):
        raise ValueError("Wide RGB channel must be 0..1000")
    body = bytearray([pct, tenths, rgb_type])
    for c in ch:
        body.extend(c.to_bytes(2, "big"))
    return godox_build_v3(0xF9, bytes(body))


def godox_cmd_xy(brightness: float, x: float, y: float) -> bytes:
    """CIE 1931 xy 色度坐标 (0xFA V3)：坐标 ×10000 大端 u16be。"""
    pct, tenths = godox_split_brightness(brightness)
    if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
        raise ValueError("CIE xy must be 0.0..1.0")
    body = bytes([pct, tenths]) + int(round(x * 10000)).to_bytes(2, "big") + int(round(y * 10000)).to_bytes(2, "big")
    return godox_build_v3(0xFA, body)


def godox_cmd_fx_v2(brightness: int, symbol: int, speed: int = 0, *, app_tenths: Optional[int] = None) -> bytes:
    """旧代特效 (0xF3 V2, effectVersion=0，如 SL60IIBi / TL60 / UL60Bi)。symbol = catalogueId - 1。"""
    if not (0 <= brightness <= 100 and 0 <= symbol <= 255 and 0 <= speed <= 255):
        raise ValueError("Invalid V2 FX params")
    end_b = 0xFF if app_tenths is None else (app_tenths & 0xFF)
    return godox_build_v2(0xF3, end_b, bytes([brightness, symbol, speed]))


class GodoxFxTriggerMode(IntEnum):
    """神牛 V3 FX (Flash/Lightning/Explosion) 硬件触发位域（TP2R/C1 固件反汇编证实）。"""
    AUTO_LOOP = 0x00            # 自动循环
    MANUAL_ARMED = 0x01         # bit0: 手动暗态待命（Phase 0）
    MANUAL_FIRE_ONCE = 0x02     # bit1: 单次高亮度触发闪光后自动回暗态
    MANUAL_ARM_AND_FIRE = 0x03  # bit0|1: 保持手动模式并立即单次触发


def godox_cmd_fx_v3_flash(
    brightness: float,
    *,
    speed: int = 50,
    trigger: int = GodoxFxTriggerMode.MANUAL_FIRE_ONCE,
    mode: int = 0,
    option: int = 0,
    option_value: int = 56,
    gm: Optional[int] = None,
) -> bytes:
    """新版参数化闪光特效 (0xF7 V3, selector=0x00, effectVersion=1)。"""
    pct, tenths = godox_split_brightness(brightness)
    gm_b = (50 if option == 0 else 100) if gm is None else gm
    val_bytes = option_value.to_bytes(2, "big") if option == 1 else bytes([option_value & 0xFF, 0xFF])
    body = bytes([pct, tenths, 0x00, speed, trigger, mode, option]) + val_bytes + bytes([gm_b])
    return godox_build_v3(0xF7, body)


def godox_cmd_fx_v3_lightning(
    brightness: float,
    *,
    frequency: int = 19,
    trigger: int = GodoxFxTriggerMode.MANUAL_FIRE_ONCE,
    twinkling: int = 8,
    temperature: int = 65,
) -> bytes:
    """新版闪电特效 (0xF7 V3, selector=0x01)，支持单次硬件触发位域。"""
    pct, tenths = godox_split_brightness(brightness)
    body = bytes([pct, tenths, 0x01, frequency, trigger, twinkling, temperature])
    return godox_build_v3(0xF7, body)


def godox_cmd_fx_v3_explosion(
    brightness: float,
    *,
    speed: int = 50,
    ember: int = 50,
    trigger: int = GodoxFxTriggerMode.MANUAL_FIRE_ONCE,
    option: int = 0,
    option_value: int = 65,
    gm: Optional[int] = None,
) -> bytes:
    """新版爆炸特效 (0xF7 V3, selector=0x08)，支持单次硬件触发位域。"""
    pct, tenths = godox_split_brightness(brightness)
    gm_b = (50 if option == 0 else 100) if gm is None else gm
    val_bytes = option_value.to_bytes(2, "big") if option == 1 else bytes([option_value & 0xFF, 0xFF])
    body = bytes([pct, tenths, 0x08, speed, ember, trigger, option]) + val_bytes + bytes([gm_b])
    return godox_build_v3(0xF7, body)


@dataclass(frozen=True)
class GodoxColorBlock:
    """神牛 V3 色块编程单元（用于 0x0E FadeIn / 0x0F Flow / 0x10 Chase）。"""
    option: int = 1      # 0=CCT(K//100), 1=Hue(0..360), 2=Unused(FF FF FF FF)
    value: int = 0
    saturation: int = 100

    def to_bytes(self) -> bytes:
        if self.option == 2:
            return b"\xFF\xFF\xFF\xFF"
        if self.option == 1:
            return bytes([1, (self.value >> 8) & 0xFF, self.value & 0xFF, self.saturation])
        return bytes([0, self.value & 0xFF, 0xFF, self.saturation])


def godox_cmd_fx_v3_color_fade_in(
    brightness: float,
    blocks: Sequence[GodoxColorBlock],
    *,
    background: GodoxColorBlock = GodoxColorBlock(1, 0, 100),
    speed: int = 50,
    direction: int = 0,
    color_length: int = 4,
) -> bytes:
    """新版原生序列编程：RGB FadeIn (0xF7 V3, selector=0x0E, GCA:336-378)。"""
    pct, tenths = godox_split_brightness(brightness)
    body = bytearray([
        pct, tenths, 0x0E, speed, direction, color_length,
        0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, len(blocks),
    ])
    body.extend(background.to_bytes())
    for blk in blocks:
        body.extend(blk.to_bytes())
    return godox_build_v3(0xF7, bytes(body))


def godox_cmd_fx_v3_color_flow(
    brightness: float,
    blocks: Sequence[GodoxColorBlock],
    *,
    speed: int = 50,
    direction: int = 0,
    color_length: int = 4,
) -> bytes:
    """新版原生序列编程：RGB Flow (0xF7 V3, selector=0x0F, GCA:393-415)。"""
    pct, tenths = godox_split_brightness(brightness)
    body = bytearray([
        pct, tenths, 0x0F, speed, direction, color_length,
        0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, len(blocks),
    ])
    for blk in blocks:
        body.extend(blk.to_bytes())
    return godox_build_v3(0xF7, bytes(body))


def godox_cmd_fx_v3_color_chase(
    brightness: float,
    blocks: Sequence[GodoxColorBlock],
    *,
    speed: int = 50,
    direction: int = 0,
    color_length: int = 4,
    mode: int = 0,
) -> bytes:
    """新版原生序列编程：RGB Chase (0xF7 V3, selector=0x10, GCA:289-311)。"""
    pct, tenths = godox_split_brightness(brightness)
    body = bytearray([
        pct, tenths, 0x10, speed, direction, color_length, mode,
        0xFF, 0xFF, 0xFF, 0xFF, 0xFF, len(blocks),
    ])
    for blk in blocks:
        body.extend(blk.to_bytes())
    return godox_build_v3(0xF7, bytes(body))


def godox_cmd_gel(
    brightness: float,
    brand: int,
    number: int,
    *,
    version: int = 1,
    temp_mode: int = 0,
    sat: int = 0,
    hue: int = 0,
    sub_brand: int = 0,
) -> bytes:
    """色纸 (Gel) 命令：version=0 -> F4(V2), version=1 -> F8(8B body), version>=2 -> F8(10B body)。"""
    pct, tenths = godox_split_brightness(brightness)
    if version == 0:
        return godox_build_v2(0xF4, tenths, bytes([pct, brand, number & 0xFF, 0x14, 0x14]))
    body = bytearray([pct, tenths, brand, temp_mode]) + number.to_bytes(2, "big") + bytes([sat, hue])
    if version >= 2:
        body.extend(bytes([sub_brand, number & 0xFF]))
    return godox_build_v3(0xF8, bytes(body))


def godox_cmd_fan(mode: int) -> bytes:
    """风扇控制 (0xF5)：0=静音/OFF, 1=自动, 2=低速, 4=中速, 3=高速。"""
    if mode not in (0, 1, 2, 3, 4):
        raise ValueError("Invalid fan mode")
    return godox_build_v2(0xF5, 0xFF, bytes([mode]))


def godox_cmd_status_query(record: int = 0x03) -> bytes:
    """状态记录查询 (0xFD 0x01)：record=0x03/0xA0/0xA3/0xA6(电量)/0xA7。"""
    return godox_build_v2(0xFD, record, b"\x01")


def godox_cmd_version_query(mcu: bool = False) -> bytes:
    """固件版本查询：FD 02 (BT版本) 或 FD 03 (MCU版本)。"""
    return godox_build_v2(0xFD, 0xFF, bytes([0x03 if mcu else 0x02]))


def godox_cmd_smoothness(mode: int) -> bytes:
    """寄存器写入平滑度 (0xFC V3, order=3, reg=4)：0=Default, 1=Smooth, 2=OFF(瞬时跳变)。"""
    return godox_build_v3(0xFC, bytes([0x03, 0x04, 0x01, 0x01, mode]))


def godox_parse_adv_manufacturer_data(md: bytes) -> dict:
    """解析神牛 Mesh 灯具广播 Manufacturer Data（AD Type 0xFF 载荷，不含前导长度与 0xFF）。"""
    if len(md) < 18:
        raise ValueError(f"Godox manufacturer data too short: {len(md)} bytes")
    mac = ":".join(f"{b:02X}" for b in md[0:6])
    radio_id = f"{md[7]:02X}{md[6]:02X}"
    unicast = int.from_bytes(md[8:10], "little")
    fw_ver = md[14] | (md[15] << 8) | (md[16] << 16)
    pa_variant = md[17]
    chip_map = {0: "LK8620", 1: "LK8720", 3: "LK8728B"}
    return {
        "mac": mac,
        "radio_id": radio_id,
        "unicast": unicast,
        "fw_version": fw_ver,
        "pa_variant": pa_variant,
        "bt_chip": chip_map.get(pa_variant, f"Unknown({pa_variant})"),
        "supports_extended_bearer": fw_ver >= 41,
        "supports_fast_provisioning": fw_ver >= 85,
    }


@dataclass(frozen=True)
class GodoxProgramStep:
    delay_ms: int
    description: str
    frame: bytes


def build_godox_oneshot_flash_sequence(
    *,
    cct_kelvin: int = 5600,
    flash_brightness: float = 100.0,
    mode: int = 1,
) -> List[GodoxProgramStep]:
    """神牛 V3 硬件级单次闪光触发三步序列（关闭平滑 -> 手动暗态待命 -> 单次开火）。"""
    return [
        GodoxProgramStep(0, "关闭调光平滑 (Smoothness=OFF)", godox_cmd_smoothness(2)),
        GodoxProgramStep(
            50,
            f"Flash 手动暗态待命 ({cct_kelvin}K, mode={mode})",
            godox_cmd_fx_v3_flash(
                flash_brightness,
                speed=100,
                trigger=GodoxFxTriggerMode.MANUAL_ARMED,
                mode=mode,
                option=0,
                option_value=cct_kelvin // 100,
            ),
        ),
        GodoxProgramStep(
            200,
            f"快门同步瞬间 -> 单次高亮度触发闪光 ({flash_brightness}%, {cct_kelvin}K)",
            godox_cmd_fx_v3_flash(
                flash_brightness,
                speed=100,
                trigger=GodoxFxTriggerMode.MANUAL_FIRE_ONCE,
                mode=mode,
                option=0,
                option_value=cct_kelvin // 100,
            ),
        ),
    ]


# =============================================================================
# 4. 神牛非 Mesh 引闪器 BLE GATT 协议（Godox Flash 1.3.3: 0xFFF0 / 0xFEC0）
# =============================================================================

GODOX_FLASH_AUTH_SERVICE = "0000fff0-0000-1000-8000-00805f9b34fb"
GODOX_FLASH_AUTH_WRITE = "0000fff1-0000-1000-8000-00805f9b34fb"
GODOX_FLASH_AUTH_NOTIFY = "0000fff4-0000-1000-8000-00805f9b34fb"
GODOX_FLASH_CTRL_SERVICE = "0000fec0-0000-1000-8000-00805f9b34fb"
GODOX_FLASH_CTRL_WRITE = "0000fec7-0000-1000-8000-00805f9b34fb"
GODOX_FLASH_CTRL_NOTIFY = "0000fec8-0000-1000-8000-00805f9b34fb"


def godox_flash_build_auth(radio_code: str, unix_ms: int, rand_val: int) -> bytes:
    """引闪器 6 位蓝牙密码挑战认证帧 (写入 0xFFF1)。"""
    if len(radio_code) != 6 or not radio_code.isdigit():
        raise ValueError("radio_code must be 6 digits")
    if not 1 <= rand_val <= 98:
        raise ValueError("rand_val must be 1..98")
    sec_suffix = (unix_ms // 1000) % 10000
    nonce = 1_000_000 - (rand_val * 10000 + sec_suffix)
    return f"{nonce},Psub,{radio_code}".encode("ascii")


def godox_flash_build_sync(ms_since_2017: int) -> bytes:
    return f"{ms_since_2017},Sync".encode("ascii")


def godox_flash_build_test_fire(ms_since_2017: int) -> bytes:
    return f"{ms_since_2017},Test".encode("ascii")


def godox_flash_build_group_a1(
    group: int,
    mode: int,
    power_decimal: int,
    *,
    modeling_intensity: int = 0,
    beep: bool = False,
    modeling_mode: int = 0,
    compensation: int = 0,
) -> bytes:
    """引闪器分组控制帧 A1 (写入 0xFEC7, 11B 含 CRC-8/MAXIM-DOW)。"""
    pwr_byte = 0x32 if mode == 0 else (100 - power_decimal)
    body = bytes([
        0xF0, 0xA1, 0x07,
        group & 0x0F,
        mode & 0x03,
        pwr_byte & 0xFF,
        modeling_intensity & 0xFF,
        1 if beep else 0,
        modeling_mode & 0xFF,
        compensation & 0xFF,
    ])
    return body + bytes([godox_crc8(body)])


def godox_flash_build_global_a0(
    *,
    beep: bool = False,
    modeling_light: bool = False,
    relative_adj: int = 0,
    multi_enabled: bool = False,
    multi_count: int = 10,
    multi_hz: int = 10,
    multi_power_decimal: int = 50,
    standby: bool = False,
    adj_counter: int = 0,
) -> bytes:
    """引闪器全局与频闪 Multi 控制帧 A0 (写入 0xFEC7, 14B 含 CRC-8/MAXIM-DOW)。"""
    body = bytes([
        0xF0, 0xA0, 0x0A, 0xFF,
        1 if beep else 0,
        1 if modeling_light else 0,
        relative_adj & 0xFF,
        1 if multi_enabled else 0,
        multi_count & 0xFF,
        multi_hz & 0xFF,
        (100 - multi_power_decimal) & 0xFF,
        1 if standby else 0,
        adj_counter & 0xFF,
    ])
    return body + bytes([godox_crc8(body)])
