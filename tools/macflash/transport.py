"""transport.py -- hidapi 封装：G3 / Godox IAP 设备的枚举、打开、读写。

目标设备（见 keypatch/dev/g3/FINDINGS.md §4.1）：

    VID 0x0483 / PID 0x572B   HID，仅按 VID/PID 枚举，不做任何型号识别

设计约束：
  * 依赖 PyPI 的 ``hidapi`` 包（import 名是 ``hid``）；macOS arm64 有
    ``cp3xx-macosx_11_0_arm64`` 预编译 wheel，无需 Xcode / 编译器。
  * 导入失败时抛出 :class:`TransportUnavailable`，消息里直接给 ``pip install hidapi``
    的可读修复指令——不要抛裸 ImportError，否则上层只能看到一行 traceback。
  * 本模块只做「传输」，不含任何协议/状态机语义（见 protocol.py）。

用法::

    devices = transport.enumerate()
    with transport.open(devices[0]["path"]) as dev:
        dev.write(protocol.build_frame(0xA0))
        reply = dev.read(200)          # None = 超时
"""

from __future__ import annotations

from typing import Optional

# G3 `hid_enumerate(0x0483, 0x572B)`，见 FINDINGS.md §4.1
VID = 0x0483
PID = 0x572B

#: HID report 长度（含 report ID 首字节），与 G3 的 hid_write(handle, buf, 0x41) 一致
REPORT_LEN = 65

#: 一句可直接复制的修复命令（按当前解释器拼出，避免 multi-python 混淆）
_HID_INSTALL_CMD = "python -m pip install hidapi"

_HID_IMPORT_HINT = (
    "[错误] 缺少 hidapi 依赖，无法访问 USB HID 设备（0483:572B）。\n"
    "  修复：%s\n"
    "  macOS arm64 有预编译 wheel，无需 Xcode / 编译工具链。\n"
    "  若你只是想刷固件又不想装 Python 依赖，可改用官方 Godox G3 升级软件（Windows 侧仍首选）。"
    % _HID_INSTALL_CMD
)


class TransportError(RuntimeError):
    """HID 传输层错误（打开失败 / 写入失败 / 设备掉线）。"""


class TransportUnavailable(TransportError):
    """hidapi 不可用，或本机找不到 0483:572B 设备。"""


try:  # pragma: no cover - 依赖本机环境
    import hid  # type: ignore
except Exception as _exc:  # noqa: BLE001 - 任何导入失败都转成可读提示
    hid = None  # type: ignore
    _HID_IMPORT_ERROR: Optional[BaseException] = _exc
else:
    _HID_IMPORT_ERROR = None


def _require_hid() -> None:
    """确保 hidapi 可用，否则抛出带修复指令的 TransportUnavailable。"""
    if hid is None:
        detail = f"（底层原因: {_HID_IMPORT_ERROR}）" if _HID_IMPORT_ERROR else ""
        raise TransportUnavailable(_HID_IMPORT_HINT + detail)


def _to_text(value: object) -> str:
    """hidapi 的 path / serial 是 bytes，统一转成可打印字符串。"""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    if value is None:
        return ""
    return str(value)


def is_available() -> bool:
    """hidapi 是否可用（不触碰 USB）。"""
    return hid is not None


def enumerate() -> list[dict]:
    """枚举所有 0483:572B HID 设备。

    Returns:
        ``[{"path": str, "serial": str}, ...]``；无设备时返回空列表。
        path 可直接传给 :func:`open`（hidapi 的 ``open_path`` 需要原始 bytes，
        本模块在内部再编码回 bytes）。
    """
    _require_hid()
    assert hid is not None  # for type checkers
    try:
        raw = hid.enumerate(VID, PID)
    except Exception as exc:  # noqa: BLE001
        raise TransportUnavailable(f"[错误] 枚举 HID 设备失败: {exc}") from exc

    devices: list[dict] = []
    for item in raw or []:
        devices.append(
            {
                "path": _to_text(item.get("path")),
                "serial": _to_text(item.get("serial_number")),
            }
        )
    return devices


class Transport:
    """一个已打开的 HID 连接。

    只暴露协议层需要的三个动作：``write`` / ``read`` / ``close``。
    """

    def __init__(self, device: "hid.device", path: str) -> None:
        self._device = device
        self.path = path

    # ------------------------------------------------------------------
    def write(self, data: bytes) -> int:
        """写入恰好 65 字节的 HID report（首字节是 report ID 0x00）。

        Raises:
            TransportError: 长度不符或写入失败。
        """
        if len(data) != REPORT_LEN:
            raise TransportError(f"report 长度必须为 {REPORT_LEN} 字节，实际 {len(data)}")
        try:
            written = self._device.write(bytes(data))
        except Exception as exc:  # noqa: BLE001
            raise TransportError(f"写入 HID report 失败: {exc}") from exc
        if isinstance(written, int) and written < 0:
            raise TransportError(f"写入 HID report 失败（hidapi 返回 {written}）")
        return int(written)

    # ------------------------------------------------------------------
    def read(self, timeout_ms: int = 100) -> Optional[bytes]:
        """读取一个 report。

        Args:
            timeout_ms: 超时（毫秒）。

        Returns:
            读到的字节（长度可能为 64 或 65，取决于设备是否带 report ID），
            超时返回 ``None``。
        """
        if timeout_ms < 0:
            raise ValueError("timeout_ms 不能为负数")
        try:
            data = self._device.read(REPORT_LEN, int(timeout_ms))
        except Exception as exc:  # noqa: BLE001
            raise TransportError(f"读取 HID report 失败: {exc}") from exc
        if not data:
            return None
        return bytes(data)

    # ------------------------------------------------------------------
    def close(self) -> None:
        """关闭连接（幂等）。"""
        try:
            self._device.close()
        except Exception:  # noqa: BLE001 - 关闭失败不影响上层
            pass

    # ------------------------------------------------------------------
    def __enter__(self) -> "Transport":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def __repr__(self) -> str:
        return f"Transport(path={self.path!r})"


def open(path: str) -> Transport:  # noqa: A001 - 与需求约定的 API 名保持一致
    """按枚举得到的 path 打开设备。

    Args:
        path: :func:`enumerate` 返回的 ``path``。

    Raises:
        TransportUnavailable: hidapi 不可用或打开失败（设备被拔出/被其他程序占用）。
    """
    _require_hid()
    assert hid is not None
    if not path:
        raise TransportUnavailable("[错误] 空的设备 path，无法打开 HID 设备。")

    device = hid.device()
    try:
        device.open_path(path.encode("utf-8") if isinstance(path, str) else path)
    except Exception as exc:  # noqa: BLE001
        try:
            device.close()
        except Exception:  # noqa: BLE001
            pass
        raise TransportUnavailable(
            f"[错误] 打开 HID 设备失败（{path}）: {exc}\n"
            "  常见原因：设备已拔出 / 被官方 G3 或其他程序占用 / 未进入升级模式。"
        ) from exc

    # 阻塞式 read（带 timeout 参数）语义更可控，与 G3 的 1 ms 轮询等价
    try:
        device.set_nonblocking(False)
    except Exception:  # noqa: BLE001 - 部分后端不支持，忽略
        pass

    return Transport(device, path)
