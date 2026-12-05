"""tools.macflash -- macOS 原生刷写器（G3 / Godox IAP，HID 0483:572B）。

模块划分：

    transport.py   hidapi 封装：枚举 / 打开 / write(65B) / read(timeout_ms)
    protocol.py    组帧、1024 B 分块与每块 sum、刷写状态机
    container.py   G3 V2.0 容器（A1 设备）的判定与打包
    cli.py         命令行入口（--list / --probe / --dry-run / --flash）

只读入口是 ``cli.py --probe``；真正写入必须显式 ``--yes-i-understand``。
ACK 语义来自静态审计推断（G3 读回调 0x4072b0 未反编译），未经实机验证。
"""

__all__ = ["transport", "protocol", "container", "cli"]
