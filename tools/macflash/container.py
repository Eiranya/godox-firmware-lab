"""container.py -- G3 V2.0 固件容器（仅 A1 / "V2.0 设备" 需要）的判定与打包。

容器布局（keypatch/dev/g3/FINDINGS.md §6.1，已用官方 iT32_V1.18.bin 实测）::

    payload                      真正的固件镜像
    MD5(payload)                 16 字节
    filename                     L 字节 UTF-8，必须（区分大小写地）包含设备 ID 字符串
    L                            u16 小端
    AA 55 66 99 77 88 22 33      8 字节 magic（文件末尾）

G3 在 FUN_00407990 里解析：读末尾 10 字节取 L + magic，在 ``filesize - L - 26``
处取 16 字节摘要并 MD5(前段) 比对，再取 L 字节文件名做 ``indexOf(device_id)``；
真正刷入设备的只有 payload（footer 不写入）。

本模块独立实现（不 import ``keypatch/dev/g3/g3_patch_check.py``，那个脚本是审计
证据，保持原样不动）。
"""

from __future__ import annotations

import hashlib
from typing import Optional

#: 容器末尾 magic
MAGIC = bytes.fromhex("aa55669977882233")

#: magic(8) + u16le 长度(2)
TAIL_LEN = len(MAGIC) + 2

#: footer = magic + L + MD5(payload)
FOOTER_OVERHEAD = TAIL_LEN + 16

#: 容器最小长度（10 字节尾部 + 16 字节 MD5）
MIN_CONTAINER_LEN = TAIL_LEN + 16


def is_container(data: bytes) -> Optional[dict]:
    """判定是否为 V2.0 容器，并返回解析结果。

    Args:
        data: 完整的 .bin 文件内容。

    Returns:
        不是容器（没有 magic 或长度不合法）时返回 ``None``；否则返回::

            {
              "payload": bytes,       # 真正的固件镜像
              "payload_len": int,
              "footer_len": int,      # L + 26，即 payload 之后的字节数
              "name": str,            # 嵌入的文件名（UTF-8 解码，替换非法字节）
              "name_bytes": bytes,
              "name_len": int,        # L
              "digest_hex": str,      # 嵌入的 MD5
              "md5_ok": bool,         # 嵌入 MD5 是否等于 MD5(payload)
              "container_len": int,
            }
    """
    if len(data) < MIN_CONTAINER_LEN or data[-len(MAGIC):] != MAGIC:
        return None

    name_len = int.from_bytes(data[-TAIL_LEN:-len(MAGIC)], "little")
    footer_len = name_len + FOOTER_OVERHEAD
    if len(data) < footer_len:
        # 声明长度比文件本身还长 -> 结构非法，按「不是容器」处理（G3 同样解析失败）
        return None

    payload_end = len(data) - footer_len
    payload = data[:payload_end]
    digest = data[payload_end:payload_end + 16]
    name_bytes = data[payload_end + 16:payload_end + 16 + name_len]

    return {
        "payload": payload,
        "payload_len": len(payload),
        "footer_len": footer_len,
        "name": name_bytes.decode("utf-8", "replace"),
        "name_bytes": name_bytes,
        "name_len": name_len,
        "digest_hex": digest.hex(),
        "md5_ok": hashlib.md5(payload).digest() == digest,
        "container_len": len(data),
    }


def build_container(payload: bytes, name: str) -> bytes:
    """把裸镜像打包成 V2.0 容器。

    Args:
        payload: 裸固件镜像（非空）。
        name: 嵌入文件名（UTF-8 编码后长度必须 <= 0xFFFF）。
            必须包含设备上报的 device ID 子串，否则 G3 报「选择的固件与设备不匹配」。

    Raises:
        ValueError: payload 为空或文件名过长。
    """
    if not payload:
        raise ValueError("payload 为空，无法打包容器")
    encoded = name.encode("utf-8")
    if len(encoded) > 0xFFFF:
        raise ValueError(f"文件名过长（UTF-8 {len(encoded)} 字节 > 65535）")

    digest = hashlib.md5(payload).digest()
    return payload + digest + encoded + len(encoded).to_bytes(2, "little") + MAGIC


def verify_container(data: bytes) -> Optional[dict]:
    """``is_container`` 的语义化别名：容器结构 + MD5 校验。

    Returns:
        非容器返回 ``None``；是容器则返回与 :func:`is_container` 相同的字典，
        调用方需检查 ``md5_ok``。
    """
    return is_container(data)


def name_matches_device(info: dict, device_id: str) -> bool:
    """模拟 G3 的 ``QString::indexOf(device_id)`` 判定（区分大小写）。

    Args:
        info: :func:`is_container` 的返回值。
        device_id: ``--probe`` 从 AA 55 A1 回包里取到的设备 ID。

    Returns:
        嵌入文件名是否包含该设备 ID。
    """
    if not device_id:
        return False
    return device_id in info.get("name", "")
