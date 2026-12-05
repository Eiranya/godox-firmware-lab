"""protocol.py -- G3（Godox Firmware Updater V2.0）HID 刷写协议：组帧 + 状态机。

协议来源：``keypatch/dev/g3/FINDINGS.md`` §4（对 ``Godox V2.0.exe`` 的静态审计，
关键函数 ``FUN_00407610`` = 帧构造、``SendDataLooper`` 0x4082e0 = 状态机）。

一帧（65 字节 HID report，G3 用 ``hid_write(handle, buf, 0x41)``）::

    offset 0      : 0x00                 HID report ID
    offset 1..2   : 0xAA 0x55            帧头
    offset 3      : cmd                 0xA0 / 0x00 / 0x02 / 0x04 / 0x08
    offset 4..60  : payload（最多 57 字节）
    offset 61..64 : BE32( sum(frame[1..60]) )   60 字节累加和，u32 回绕

数据包（每块 16 个，每个 65 字节）::

    [0] = 0x00 report ID, [1..64] = 64 字节固件原始数据（无 AA55 头、无校验和）

块划分（G3 state 8）::

    每块 1024 字节；超出文件末尾（EOF）的字节按 0xFF 计入 sum 并照样发送
    legacy（裸 bin 路径）：cmd = 0x04，块号 > 0xFF 时 cmd = 0x04 | ((idx >> 4) & 0xF0)
                          payload = [idx & 0xFF] + BE32(sum)
    V2.0（A1 容器路径）  ：cmd = 0x08，payload = BE32(idx) + BE32(sum)

ACK 语义（**推断，非实证**，见 ⚠ 注释块）::

    设备回包是去掉 report ID 的同构帧：AA 55 (cmd|0x01) payload ... BE32(sum)，
    G3 只校验 AA/55 + 60 字节和，然后置 ack 标志（0x4072b0 读回调，未反编译）。
"""

from __future__ import annotations

import time
from typing import Callable, Optional

try:  # 作为包使用（python -m tools.macflash.cli）
    from . import container as container_mod
except ImportError:  # 作为脚本使用（python tools/macflash/cli.py）
    import container as container_mod

# ---------------------------------------------------------------- 常量
#: HID report 总长度（含 report ID）
REPORT_LEN = 65
#: report ID 首字节
REPORT_ID = 0x00
#: 每块固件数据 1024 字节
BLOCK_SIZE = 1024
#: 每块拆成 16 个 HID 包
PACKETS_PER_BLOCK = 16
#: 每包 64 字节数据
PACKET_DATA_BYTES = BLOCK_SIZE // PACKETS_PER_BLOCK
#: control 帧可用 payload 长度（offset 4..60）
PAYLOAD_MAX = 61 - 4

CMD_HANDSHAKE = 0xA0
CMD_HANDSHAKE_REPLY = 0xA1
CMD_START = 0x00
CMD_ERASE = 0x02
CMD_BLOCK_LEGACY = 0x04
CMD_BLOCK_V2 = 0x08
#: 块级 ack 标志（G3 用 this+0xc2 表示「一块已收完」）
CMD_BLOCK_ACK_HINT = 0xC2

#: ACK 策略（cli 的 --ack-policy 取值）
ACK_POLICIES = ("any", "tolerant", "strict")

#: 刷写模式
MODES = ("legacy", "v2")

#: 默认超时：G3 用 5000 tick（1 ms 定时器）判失败，约 5 s
DEFAULT_TIMEOUT_MS = 5000
#: 单帧最多重发次数（首次 + 2 次重试，与需求「最多 3 次」一致）
DEFAULT_RETRIES = 3


class ProtocolError(RuntimeError):
    """协议层错误（组帧、容器校验、ACK 超时等）。"""


class AckTimeout(ProtocolError):
    """等待设备 ACK 超时。"""


# ---------------------------------------------------------------- 组帧
def build_frame(cmd: int, payload: bytes = b"") -> bytes:
    """构造一个 65 字节 control 帧。

    Args:
        cmd: 命令字节（0x00–0xFF）。
        payload: 负载，最长 57 字节。

    Returns:
        65 字节 report（首字节为 report ID 0x00）。

    Raises:
        ValueError: cmd 越界或 payload 过长。
    """
    if not isinstance(cmd, int) or not 0 <= cmd <= 0xFF:
        raise ValueError(f"cmd 必须是 0x00–0xFF 的整数，实际 {cmd!r}")
    if len(payload) > PAYLOAD_MAX:
        raise ValueError(f"payload 最长 {PAYLOAD_MAX} 字节，实际 {len(payload)}")

    buf = bytearray(REPORT_LEN)
    buf[0] = REPORT_ID          # offset 0：HID report ID
    buf[1] = 0xAA               # offset 1
    buf[2] = 0x55               # offset 2
    buf[3] = cmd                # offset 3
    buf[4:4 + len(payload)] = payload
    checksum = sum(buf[1:61]) & 0xFFFFFFFF   # 60 字节和，u32 回绕
    buf[61:65] = checksum.to_bytes(4, "big")
    return bytes(buf)


def build_data_packet(chunk: bytes) -> bytes:
    """构造一个 65 字节数据包：``[0x00] + 64 字节数据``。

    Args:
        chunk: 恰好 64 字节的固件数据。

    Raises:
        ValueError: 长度不是 64。
    """
    if len(chunk) != PACKET_DATA_BYTES:
        raise ValueError(f"数据包必须 {PACKET_DATA_BYTES} 字节，实际 {len(chunk)}")
    return bytes([REPORT_ID]) + bytes(chunk)


def frame_checksum(data_without_report_id: bytes) -> int:
    """计算 60 字节累加和（帧内 offset 0..59，即去掉 report ID 后的前 60 字节）。"""
    return sum(data_without_report_id[:60]) & 0xFFFFFFFF


# ---------------------------------------------------------------- 分块 / 求和
def block_sums(data: bytes) -> list[dict]:
    """按 G3 规则切块并计算每块的和。

    超出文件末尾的字节按 0xFF 计入（G3 0x408700 ``add edi,0xFF``）。

    Args:
        data: 要发送的固件 payload（容器情况下不含 footer）。

    Returns:
        每块一个字典::

            {
              "index": int,              # 块号，从 0 起
              "sum": int,                # Σ byte[0..1023]（不足按 0xFF），u32 回绕
              "legacy_cmd": int,         # 0x04 或 0x04 | ((idx >> 4) & 0xF0)
              "legacy_payload": bytes,   # [idx & 0xFF] + BE32(sum)
              "v2_cmd": int,             # 常量 0x08
              "v2_payload": bytes,       # BE32(idx) + BE32(sum)
            }
    """
    total = len(data)
    block_count = (total + BLOCK_SIZE - 1) // BLOCK_SIZE
    result: list[dict] = []

    for index in range(block_count):
        base = index * BLOCK_SIZE
        checksum = 0
        for offset in range(BLOCK_SIZE):
            pos = base + offset
            checksum = (checksum + (data[pos] if pos < total else 0xFF)) & 0xFFFFFFFF

        legacy_cmd = CMD_BLOCK_LEGACY
        if block_count > 0xFF:
            legacy_cmd = CMD_BLOCK_LEGACY | ((index >> 4) & 0xF0)

        result.append(
            {
                "index": index,
                "sum": checksum,
                "legacy_cmd": legacy_cmd,
                "legacy_payload": bytes([index & 0xFF]) + checksum.to_bytes(4, "big"),
                "v2_cmd": CMD_BLOCK_V2,
                "v2_payload": index.to_bytes(4, "big") + checksum.to_bytes(4, "big"),
            }
        )
    return result


def padded_block(data: bytes, index: int) -> bytes:
    """取第 ``index`` 块的 1024 字节数据，不足部分用 0xFF 填充。"""
    base = index * BLOCK_SIZE
    chunk = data[base:base + BLOCK_SIZE]
    if len(chunk) < BLOCK_SIZE:
        chunk = chunk + b"\xFF" * (BLOCK_SIZE - len(chunk))
    return chunk


def block_packets(data: bytes, index: int) -> list[bytes]:
    """取第 ``index`` 块的 16 个 65 字节数据包。"""
    chunk = padded_block(data, index)
    return [
        build_data_packet(chunk[i * PACKET_DATA_BYTES:(i + 1) * PACKET_DATA_BYTES])
        for i in range(PACKETS_PER_BLOCK)
    ]


def total_frame_count(block_count: int) -> int:
    """一次完整刷写要发送的 report 总数。

    2（握手）+ 1（全 0 report）+ 2（0x00 / 0x02）+ 每块 (1 块头 + 16 数据包)。
    """
    return 2 + 1 + 2 + block_count * (1 + PACKETS_PER_BLOCK)


# ---------------------------------------------------------------- 回包解析
def parse_response(data: Optional[bytes]) -> Optional[dict]:
    """解析设备回包。

    设备回包是「去掉 report ID 的同构帧」，但 hidapi 在某些平台会把 report ID
    一并返回，因此这里同时接受 64 字节裸帧与 65 字节带 ID 帧。

    Args:
        data: :meth:`transport.Transport.read` 的返回值。

    Returns:
        合法帧返回 ``{"cmd", "payload", "checksum", "checksum_ok", "raw"}``；
        不是 AA 55 帧时返回 ``None``（校验和不正确时 ``checksum_ok == False``）。
    """
    if not data:
        return None

    frame = bytes(data)
    if len(frame) == REPORT_LEN and frame[0] != 0xAA:
        frame = frame[1:]          # 去掉 report ID
    if len(frame) < 64:
        return None
    if frame[0] != 0xAA or frame[1] != 0x55:
        return None

    declared = int.from_bytes(frame[60:64], "big")
    actual = frame_checksum(frame)
    return {
        "cmd": frame[2],
        "payload": frame[3:60],
        "checksum": declared,
        "checksum_ok": declared == actual,
        "raw": bytes(data),
    }


def device_id_from_reply(parsed: dict) -> str:
    """从 AA 55 A1 回包里取设备 ID 字符串。

    G3 用 ``QString::fromUtf8_helper(payload, strnlen(payload, 32))``：
    payload 里第一个 NUL 之前的 UTF-8 字符串，最长 32 字节，原样使用
    （不 trim、不做大小写转换），见 FINDINGS.md §6.4。
    """
    raw = parsed.get("payload", b"")[:32]
    return raw.split(b"\x00", 1)[0].decode("utf-8", "replace")


# ---------------------------------------------------------------- 状态机
def _drain(transport, timeout_ms: int, trace: Optional[Callable[[str, bytes], None]] = None) -> list[dict]:
    """把当前缓冲区里的回包读干净（握手阶段可能出现 AA 55 A1）。"""
    replies: list[dict] = []
    deadline = time.monotonic() + max(timeout_ms, 1) / 1000.0
    while time.monotonic() < deadline:
        data = transport.read(20)
        if data is None:
            break
        if trace:
            trace("RX", data)
        parsed = parse_response(data)
        if parsed is not None:
            replies.append(parsed)
    return replies


def _wait_ack(
    transport,
    sent_cmd: int,
    ack_policy: str,
    timeout_ms: int,
    trace: Optional[Callable[[str, bytes], None]] = None,
) -> dict:
    """等一个 ACK。

    ⚠ **诚实标注**：G3 的读回调（0x4072b0）未被反编译，FINDINGS.md 里
    「任何非 A1 回包都置 ack 标志」是静态推断而非实测。因此这里提供三档策略：

    * ``any``      —— 任何 AA 55 回包都算 ack（校验和错误只告警）；
    * ``tolerant`` —— 任何**校验和正确**的 AA 55 回包都算 ack（默认，最贴近推断）；
    * ``strict``   —— 还要求回包 ``cmd == 发出 cmd | 0x01``（最严格，可能卡住）。

    Raises:
        AckTimeout: 超时未收到满足策略的 ACK。
    """
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        data = transport.read(20)
        if data is None:
            continue
        if trace:
            trace("RX", data)
        parsed = parse_response(data)
        if parsed is None:
            continue
        # 0xA1 是握手回包（设备 ID），任何策略下都不是 ack
        if parsed["cmd"] == CMD_HANDSHAKE_REPLY:
            continue

        if ack_policy == "any":
            return parsed
        if not parsed["checksum_ok"]:
            continue
        if ack_policy == "strict" and parsed["cmd"] != (sent_cmd | 0x01):
            # 块级 ack 在 G3 里用 this+0xc2 标志，设备实际回显的 cmd 未实证，
            # 这里额外接受 0xC2，避免 strict 在真实设备上必然卡死（仍标注为推断）。
            if parsed["cmd"] != CMD_BLOCK_ACK_HINT:
                continue
        return parsed

    raise AckTimeout(
        f"等待 ACK 超时（{timeout_ms} ms，cmd=0x{sent_cmd:02X}，策略={ack_policy}）"
    )


def _send_with_ack(
    transport,
    frame: bytes,
    sent_cmd: int,
    ack_policy: str,
    timeout_ms: int,
    retries: int,
    trace: Optional[Callable[[str, bytes], None]] = None,
) -> dict:
    """发一帧并等 ACK，超时则重发（最多 ``retries`` 次）。"""
    last_error: Optional[AckTimeout] = None
    for attempt in range(1, retries + 1):
        if trace:
            trace("TX", frame)
        transport.write(frame)
        try:
            return _wait_ack(transport, sent_cmd, ack_policy, timeout_ms, trace)
        except AckTimeout as exc:
            last_error = exc
            if attempt < retries:
                if trace:
                    trace("RETRY", bytes([attempt]))
    raise AckTimeout(
        f"{last_error}；已重试 {retries} 次仍失败。"
        " 提示：--probe 是唯一可信的设备类型判定入口，"
        "刷写前请先确认设备回包形态（可用 --trace 观察）。"
    )


def _send_block(
    transport,
    header_frame: bytes,
    header_cmd: int,
    packets: list[bytes],
    ack_policy: str,
    timeout_ms: int,
    retries: int,
    trace: Optional[Callable[[str, bytes], None]] = None,
) -> dict:
    """发一个完整块（块头 + 16 个数据包）并等 ack。

    G3 的 state 8 是「发块头 → 发满 1024 B → 清 ack → state 9 等 ack」，
    所以 ack 必须在数据包发完之后再等。重试时整块重发。
    """
    last_error: Optional[AckTimeout] = None
    for attempt in range(1, retries + 1):
        if trace:
            trace("TX", header_frame)
        transport.write(header_frame)
        for packet in packets:
            if trace:
                trace("TX", packet)
            transport.write(packet)
        try:
            return _wait_ack(transport, header_cmd, ack_policy, timeout_ms, trace)
        except AckTimeout as exc:
            last_error = exc
            if attempt < retries and trace:
                trace("RETRY", bytes([attempt]))
    raise AckTimeout(f"{last_error}；块级 ack 重试 {retries} 次仍失败。")


def flash(
    transport,
    data: bytes,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    ack_policy: str = "tolerant",
    mode: str = "legacy",
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
    retries: int = DEFAULT_RETRIES,
    trace: Optional[Callable[[str, bytes], None]] = None,
) -> dict:
    """按 G3 的 ``SendDataLooper`` 顺序刷写。

    序列（FINDINGS.md §4.3）::

        握手 0xA0 ×2 -> 全 0 report -> 等 10 tick -> cmd 0x00 -> cmd 0x02
        -> 逐块（块头 + 16×64B）-> 结束

    Args:
        transport: 已打开的 :class:`transport.Transport`。
        data: 完整的 .bin 内容（容器会先剥掉 footer，只刷 payload）。
        progress_cb: ``progress_cb(done_blocks, total_blocks)``。
        ack_policy: ``any`` / ``tolerant`` / ``strict``，默认 ``tolerant``。
        mode: ``legacy``（cmd 0x04，裸 bin）或 ``v2``（cmd 0x08，A1 设备）。
        timeout_ms: 单次 ack 超时。
        retries: 单帧/单块最多发送次数（含首次）。
        trace: ``trace(direction, raw_bytes)``，``direction`` 为 TX / RX / RETRY。

    Returns:
        统计字典（块数、payload 长度、footer 长度、握手阶段看到的设备 ID 等）。

    Raises:
        ValueError: 参数非法 / 镜像为空。
        ProtocolError: 容器 MD5 校验失败。
        AckTimeout: 设备不按预期回 ACK。
    """
    if ack_policy not in ACK_POLICIES:
        raise ValueError(f"ack_policy 必须是 {ACK_POLICIES} 之一，实际 {ack_policy!r}")
    if mode not in MODES:
        raise ValueError(f"mode 必须是 {MODES} 之一，实际 {mode!r}")
    if retries < 1:
        raise ValueError("retries 必须 >= 1")
    if not data:
        raise ValueError("固件镜像为空，拒绝刷写")

    # ---- 容器判定（A1 设备只接受容器；容器 footer 不写入设备）
    payload = bytes(data)
    footer_len = 0
    info = container_mod.is_container(payload)
    if info is not None:
        if not info["md5_ok"]:
            raise ProtocolError(
                "容器 MD5 校验失败：文件尾部嵌入的 MD5 与 payload 不匹配，"
                "按 G3 的逻辑会被判为「与设备不匹配」，拒绝刷写。"
            )
        payload = info["payload"]
        footer_len = info["footer_len"]

    blocks = block_sums(payload)
    stats = {
        "mode": mode,
        "payload_len": len(payload),
        "footer_len": footer_len,
        "blocks": len(blocks),
        "total_frames": total_frame_count(len(blocks)),
        "device_id": "",
        "ack_policy": ack_policy,
    }

    # ---- 1) 握手：cmd 0xA0 ×2（G3 FUN_00407ff0 连发两次）
    handshake = build_frame(CMD_HANDSHAKE)
    if trace:
        trace("TX", handshake)
    transport.write(handshake)
    time.sleep(0.02)
    if trace:
        trace("TX", handshake)
    transport.write(handshake)
    time.sleep(0.05)

    # 读掉握手期回包（可能是 AA 55 A1，带设备 ID）
    for reply in _drain(transport, 80, trace):
        if reply["cmd"] == CMD_HANDSHAKE_REPLY and not stats["device_id"]:
            stats["device_id"] = device_id_from_reply(reply)

    # ---- 2) 一个 65 字节全 0 report，然后等 10 tick（≈10 ms）
    zero_report = bytes(REPORT_LEN)
    if trace:
        trace("TX", zero_report)
    transport.write(zero_report)
    time.sleep(0.010)

    # ---- 3) 启动（cmd 0x00）/ 擦除（cmd 0x02），payload 均为空
    _send_with_ack(transport, build_frame(CMD_START), CMD_START, ack_policy,
                   timeout_ms, retries, trace)
    _send_with_ack(transport, build_frame(CMD_ERASE), CMD_ERASE, ack_policy,
                   timeout_ms, retries, trace)

    # ---- 4) 逐块发送
    for block in blocks:
        index = block["index"]
        if mode == "v2":
            header_cmd = block["v2_cmd"]
            header_frame = build_frame(header_cmd, block["v2_payload"])
        else:
            header_cmd = block["legacy_cmd"]
            header_frame = build_frame(header_cmd, block["legacy_payload"])

        _send_block(
            transport,
            header_frame,
            header_cmd,
            block_packets(payload, index),
            ack_policy,
            timeout_ms,
            retries,
            trace,
        )
        if progress_cb is not None:
            progress_cb(index + 1, len(blocks))

    return stats


def dry_run_summary(data: bytes, mode: str = "auto") -> dict:
    """生成 ``--dry-run`` 需要的摘要（不接触任何 USB 设备）。

    Args:
        data: 完整 .bin 内容。
        mode: ``auto`` / ``legacy`` / ``v2``；``auto`` 时容器 -> v2，裸 bin -> legacy。

    Returns:
        含 payload / 容器信息 / 块列表 / 帧总数的字典。
    """
    info = container_mod.is_container(data)
    payload = info["payload"] if info is not None else bytes(data)
    resolved = mode
    if mode == "auto":
        resolved = "v2" if info is not None else "legacy"
    blocks = block_sums(payload)
    return {
        "file_size": len(data),
        "container": info,
        "payload_len": len(payload),
        "footer_len": info["footer_len"] if info is not None else 0,
        "mode": resolved,
        "blocks": blocks,
        "total_frames": total_frame_count(len(blocks)),
    }
