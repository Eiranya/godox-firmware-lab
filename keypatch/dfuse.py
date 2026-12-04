# -*- coding: utf-8 -*-
"""ST DfuSe v1.1a (.dfu) 容器解析与原位重封工具（纯标准库）。

遵循 STMicroelectronics UM0391《DfuSe File Format Specification》规范：
- 11 B DFU Prefix: ``"DfuSe"`` (5B) + bVersion (1B, 0x01) + DFUImageSize (u32 LE) + bTargets (1B)
- N × Target:
  - 274 B Target Prefix: ``"Target"`` (6B) + bAlternateSetting (1B) + bTargetNamed (u32 LE)
    + szTargetName (255B) + dwTargetSize (u32 LE) + dwNbElements (u32 LE)
  - M × Image Element: dwElementAddress (u32 LE) + dwElementSize (u32 LE) + payload
- 16 B DFU Suffix: bcdDevice (u16) + idProduct (u16) + idVendor (u16) + bcdDFU (u16, 0x011A)
  + ``"UFD"`` (3B) + bLength (1B, 16) + dwCRC (u32 LE)

CRC32 规则（USB DFU 1.1 / ST DfuSe）：
    dwCRC = (~zlib.crc32(file_bytes[:-4])) & 0xFFFFFFFF
"""
from __future__ import annotations

import struct
import zlib

DFU_PREFIX_SIG = b"DfuSe"
DFU_PREFIX_FMT = "<5sBIB"
DFU_PREFIX_SIZE = struct.calcsize(DFU_PREFIX_FMT)        # 11

TARGET_PREFIX_SIG = b"Target"
TARGET_PREFIX_FMT = "<6sBI255sII"
TARGET_PREFIX_SIZE = struct.calcsize(TARGET_PREFIX_FMT)  # 274

ELEMENT_HEADER_FMT = "<II"
ELEMENT_HEADER_SIZE = struct.calcsize(ELEMENT_HEADER_FMT)  # 8

DFU_SUFFIX_SIG = b"UFD"
DFU_SUFFIX_FMT = "<HHHH3sBI"
DFU_SUFFIX_SIZE = struct.calcsize(DFU_SUFFIX_FMT)        # 16

MIN_DFU_SIZE = DFU_PREFIX_SIZE + DFU_SUFFIX_SIZE         # 27


class DfuSeError(ValueError):
    """ST DfuSe 容器格式或校验错误。"""


def calc_crc(body_without_crc: bytes | bytearray | memoryview) -> int:
    """计算 ST DfuSe / USB DFU 标准 CRC32（IEEE 802.3 CRC32 按位取反）。"""
    return (~zlib.crc32(body_without_crc)) & 0xFFFFFFFF


def is_dfuse(data: bytes | bytearray, *, check_crc: bool = True) -> bool:
    """快速判断 data 是否为合法的 ST DfuSe v1.1a 容器。"""
    if not isinstance(data, (bytes, bytearray)) or len(data) < MIN_DFU_SIZE:
        return False
    sig, ver, img_size, btargets = struct.unpack_from(DFU_PREFIX_FMT, data, 0)
    if sig != DFU_PREFIX_SIG or ver != 1 or btargets < 1:
        return False
    if img_size != len(data) - DFU_SUFFIX_SIZE:
        return False
    _bcd_dev, _pid, _vid, _bcd_dfu, ufd, blen, dw_crc = struct.unpack_from(
        DFU_SUFFIX_FMT, data, len(data) - DFU_SUFFIX_SIZE
    )
    if ufd != DFU_SUFFIX_SIG or blen != DFU_SUFFIX_SIZE:
        return False
    if check_crc and dw_crc != calc_crc(data[:-4]):
        return False
    return True


def unpack_dfu(data: bytes | bytearray, *, verify_crc: bool = True) -> dict:
    """解析 ST DfuSe v1.1a 容器，返回完整元信息与裸 payload。

    校验：
    - 11B Prefix 签名/版本/DFUImageSize == len(data) - 16；
    - 全部 Target Prefix 与 Element 边界、dwTargetSize 一致性；
    - 16B Suffix 签名 ``UFD``、bLength==16、以及（当 verify_crc=True）CRC32。

    单 Target 单 Element 时，顶层直接给出 ``base_addr`` / ``payload`` /
    ``payload_offset`` / ``payload_size`` 便于上层调用。
    """
    if not isinstance(data, (bytes, bytearray)):
        raise DfuSeError("DfuSe 数据必须是 bytes/bytearray，实际 %s" % type(data).__name__)
    total = len(data)
    if total < MIN_DFU_SIZE:
        raise DfuSeError("DfuSe 文件过短（%d 字节，至少 %d 字节）" % (total, MIN_DFU_SIZE))

    sig, ver, img_size, btargets = struct.unpack_from(DFU_PREFIX_FMT, data, 0)
    if sig != DFU_PREFIX_SIG:
        raise DfuSeError("DfuSe 前缀签名不符: %r（期望 %r）" % (sig, DFU_PREFIX_SIG))
    if ver != 1:
        raise DfuSeError("不支持的 DfuSe 版本: %d（期望 1）" % ver)
    expected_img_size = total - DFU_SUFFIX_SIZE
    if img_size != expected_img_size:
        raise DfuSeError("DFUImageSize 不符: 头声明 %d，实际 len-16=%d" % (img_size, expected_img_size))
    if btargets < 1:
        raise DfuSeError("DfuSe bTargets 为 0")

    # 校验尾部 16B DFU Suffix
    suffix_off = total - DFU_SUFFIX_SIZE
    bcd_dev, id_prod, id_vend, bcd_dfu, ufd, blen, dw_crc = struct.unpack_from(
        DFU_SUFFIX_FMT, data, suffix_off
    )
    if ufd != DFU_SUFFIX_SIG:
        raise DfuSeError("DFU Suffix 签名不符: %r（期望 %r）" % (ufd, DFU_SUFFIX_SIG))
    if blen != DFU_SUFFIX_SIZE:
        raise DfuSeError("DFU Suffix bLength=%d（期望 %d）" % (blen, DFU_SUFFIX_SIZE))

    want_crc = calc_crc(data[:-4])
    crc_ok = (dw_crc == want_crc)
    if verify_crc and not crc_ok:
        raise DfuSeError("DfuSe CRC32 校验失败: 文件 0x%08X != 计算 0x%08X" % (dw_crc, want_crc))

    # 解析全部 Target & Element
    pos = DFU_PREFIX_SIZE
    targets: list[dict] = []
    for t_idx in range(btargets):
        if pos + TARGET_PREFIX_SIZE > suffix_off:
            raise DfuSeError("Target #%d 前缀越界（pos=%d, suffix=%d）" % (t_idx, pos, suffix_off))
        tsig, alt, named, raw_name, tsize, nb_elems = struct.unpack_from(
            TARGET_PREFIX_FMT, data, pos
        )
        if tsig != TARGET_PREFIX_SIG:
            raise DfuSeError("Target #%d 签名不符: %r（期望 %r）" % (t_idx, tsig, TARGET_PREFIX_SIG))
        pos += TARGET_PREFIX_SIZE
        target_data_start = pos
        if pos + tsize > suffix_off:
            raise DfuSeError(
                "Target #%d 数据区越界（start=%d, size=%d, suffix=%d）"
                % (t_idx, target_data_start, tsize, suffix_off)
            )

        elements: list[dict] = []
        for e_idx in range(nb_elems):
            if pos + ELEMENT_HEADER_SIZE > target_data_start + tsize:
                raise DfuSeError("Target #%d Element #%d 头越界" % (t_idx, e_idx))
            el_addr, el_size = struct.unpack_from(ELEMENT_HEADER_FMT, data, pos)
            pos += ELEMENT_HEADER_SIZE
            if pos + el_size > target_data_start + tsize:
                raise DfuSeError(
                    "Target #%d Element #%d 数据越界（off=%d, size=%d）"
                    % (t_idx, e_idx, pos, el_size)
                )
            elements.append({
                "address": el_addr,
                "size": el_size,
                "offset": pos,
                "data": bytes(data[pos:pos + el_size]),
            })
            pos += el_size

        if pos - target_data_start != tsize:
            raise DfuSeError(
                "Target #%d 实际元素总长 %d != dwTargetSize %d"
                % (t_idx, pos - target_data_start, tsize)
            )
        tname = raw_name.split(b"\x00", 1)[0].decode("ascii", errors="replace")
        targets.append({
            "alt_setting": alt,
            "named": bool(named),
            "name": tname,
            "target_size": tsize,
            "elements": elements,
        })

    if pos != suffix_off:
        raise DfuSeError("Target 解析结束位置 %d != Suffix 偏移 %d（存在尾随冗余字节）" % (pos, suffix_off))

    first_el = targets[0]["elements"][0] if targets and targets[0]["elements"] else None
    return {
        "version": ver,
        "total_size": total,
        "image_size": img_size,
        "targets": targets,
        "suffix": {
            "bcd_device": bcd_dev,
            "id_product": id_prod,
            "id_vendor": id_vend,
            "bcd_dfu": bcd_dfu,
            "length": blen,
            "crc": dw_crc,
            "crc_calc": want_crc,
            "crc_ok": crc_ok,
        },
        "base_addr": first_el["address"] if first_el else None,
        "payload_offset": first_el["offset"] if first_el else None,
        "payload_size": first_el["size"] if first_el else None,
        "payload": first_el["data"] if first_el else b"",
        "crc": dw_crc,
        "crc_ok": crc_ok,
    }


def repack_dfu(orig_dfu: bytes | bytearray, new_payload: bytes | bytearray, *,
               target_index: int = 0, element_index: int = 0) -> bytes:
    """原位替换指定 Element 的 payload 并重算标准 DFU CRC32。

    严格保持原文件总长度与所有头/尾元数据（Prefix / Target / Element Header /
    VID / PID / bcdDFU）不变；若传入原始 payload，输出与 orig_dfu 逐字节完全相等。
    """
    info = unpack_dfu(orig_dfu, verify_crc=True)
    if not (0 <= target_index < len(info["targets"])):
        raise DfuSeError("target_index %d 越界（共 %d 个 Target）" % (target_index, len(info["targets"])))
    elems = info["targets"][target_index]["elements"]
    if not (0 <= element_index < len(elems)):
        raise DfuSeError("element_index %d 越界（共 %d 个 Element）" % (element_index, len(elems)))

    el = elems[element_index]
    if len(new_payload) != el["size"]:
        raise DfuSeError(
            "原位重封要求新 payload 长度 %d == 原 Element 长度 %d"
            % (len(new_payload), el["size"])
        )

    out = bytearray(orig_dfu)
    off = el["offset"]
    out[off:off + el["size"]] = new_payload
    new_crc = calc_crc(out[:-4])
    struct.pack_into("<I", out, len(out) - 4, new_crc)
    return bytes(out)
