# Godox X1R-N (G1) (V22) — G1 `.fri` 私有密钥补丁档案

## 1. 固件与容器身份

- **设备 ID**：`x1rn_g1`
- **设备类型**：`trigger`（引闪器/接收器）
- **官方固件文件**：`devices/x1rn_g1/firmware/X1R_Nikon_V22.fri`
- **`.fri` 文件长度**：42,963 字节（原位补丁后长度 100% 不变）
- **`.fri` SHA-256**：`d57b9ac277fd1767edbbfa59ac1455c4ec4804eddc9b7bbe5b33915cc1bc86ec`
- **容器头型号 / 标志**：`X1R-N` / `arch_flag=1`（ATxmega64/32 系列（<=64 KiB Flash））
- **展开 AVR 镜像长度**：15,258 字节（基址 `0x00000` 连续无空洞）
- **容器编解码**：整文件按 4 字节循环右移 `ROR8(plain[i], (2, 3, 4, 5)[i % 4])`，明文结构为 `15B 型号 + 1B arch_flag + 16B MD5(ihex) + 大写 CRLF Intel HEX`（见 `keypatch/fri.py`）。

## 2. 射频同步字函数定位

| 项目 | 地址 / 值 |
|---|---|
| `rf_set_id(uint8_t id)` | `0x03338..0x03369`（50 B）|
| `__udivmodhi4`（ROM 除法） | `0x03A6C` |
| `CC2500_WriteReg(reg=r24, val=r22)` | `0x026D2` |
| `CC2500_WriteCmd(cmd=r24)` | `0x02654` |
| `delay_us(us=r25:r24)` | `0x024DE` |
| `ID` SRAM 地址 | `0x2173` |
| `KEY_FLAG` SRAM 地址 | `0x2237`（开启值 `1`）|

全镜像仅在 `CC2500_Init`（默认 `0xC3/0x68`）与 `rf_set_id` 两处共 4 次写 CC2500 `SYNC1(0x04)/SYNC0(0x05)`，无其他运行期覆盖路径。

## 3. 非 CH/ID 开关设计

- **开关方式**：运行期**同时按下 `CH + GR`** 组合键在「私有 KEY」与「原厂普通模式」间切换（背光点亮反馈，写入 `EEPROM[6]` 掉电保存）。
- **原厂功能零冲突**：开机时按住 `CH + GR` 仍完整保留官方 ID（00–99）设定模式；日常 `CH`（1–32）、`GR`（A–E）、`TEST` 功能全部不受影响。
- **原位代码洞**：将完全等价的重复出厂复位函数 `0x015E4`（78 B）折叠为 `rjmp 0x01596`，腾出 76 B 原位 Flash 放置 `EEPROM[6]` 启动加载例程与 `CH+GR` 切换例程。
- **空白 EEPROM 安全**：将 `__do_clear_bss` 终点比较 `0x0023C`（`a733` -> `a833`）扩展 1 字节覆盖 `0x2237`，保证未初始化芯片首次上电必处于普通模式。
- **挂钩点**：EEPROM 加载尾跳转 `0x0158E` / `0x01594`；按键分发默认分支 `0x01A1C`。

## 5. 验证方式

模块 `verify()` 通过纯标准库 `fri.py` 容器校验 + 逐字节差异审计 + 内置 ATxmega AVR 指令级解释器 `AvrEmu` 真机码执行，验证 KEY-ON、KEY-OFF（走固件自身 ROM `__udivmodhi4`）、原厂 5 步序列自证以及开关即时生效/读者屏蔽/EEPROM 持久化全链路。
