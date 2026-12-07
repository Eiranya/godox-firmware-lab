# -*- coding: utf-8 -*-
"""Godox G1 / G2 / G3 统一固件刷写引擎与工具包。

纯 Python 标准库实现（Windows 下通过 ctypes 原生对接 hid.dll / setupapi.dll /
winusb.dll / STTub30.sys / libusb0.sys，零第三方依赖；Linux/macOS 自动回退可选
pyusb / hidapi）。

涵盖全部三代神牛闪光灯 / 引闪器刷机协议：
- G1: Atmel XMEGA USB DFU (FLIP v2), VID 0x03EB / PID 0x2FEA & 0x2FED, .fri 容器
- G2: STM32 ST DfuSe v1.1a, VID 0x0483 / PID 0xDF11, .dfu 容器
- G3: Godox USB HID IAP (Legacy & V2.0), VID 0x0483 / PID 0x572B, 裸 .bin & V2.0 容器
"""
from __future__ import annotations

__version__ = "1.0.0"

from flasher.firmware_probe import (
    G3_CONTAINER_MAGIC,
    FirmwareInfo,
    check_compatibility,
    inspect_firmware,
    pack_g3_v2_container,
    unpack_g3_v2_container,
)
from flasher.usb_transport import (
    G1_PIDS,
    G1_VID,
    G2_PID,
    G2_VID,
    G3_PID,
    G3_VID,
    DeviceInfo,
    DfuControlTransport,
    HidTransport,
    TransportError,
    open_device_transport,
    scan_devices,
)
from flasher.engine import (
    FlashJob,
    FlashProgress,
    FlasherManager,
    flash_firmware,
)

__all__ = [
    "__version__",
    "G1_VID",
    "G1_PIDS",
    "G2_VID",
    "G2_PID",
    "G3_VID",
    "G3_PID",
    "G3_CONTAINER_MAGIC",
    "FirmwareInfo",
    "DeviceInfo",
    "DfuControlTransport",
    "HidTransport",
    "TransportError",
    "FlashProgress",
    "FlashJob",
    "FlasherManager",
    "inspect_firmware",
    "check_compatibility",
    "pack_g3_v2_container",
    "unpack_g3_v2_container",
    "scan_devices",
    "open_device_transport",
    "flash_firmware",
]
