# Godox X1T-N (V25) — G1 `.fri` 私有密钥补丁档案

## 1. 固件与容器身份

- **设备 ID**：`x1tn`
- **设备类型**：`trigger`（引闪器/接收器）
- **官方固件文件**：`devices/x1tn/firmware/X1T-N_V25.fri`
- **`.fri` 文件长度**：167,511 字节（原位补丁后长度 100% 不变）
- **`.fri` SHA-256**：`e158589b9d21e832ba90ee9a6f83bcd17b5a8558f5cc04181295da9d4636aba8`
- **容器头型号 / 标志**：`X1T-N` / `arch_flag=1`（ATxmega64/32 系列（<=64 KiB Flash））
- **展开 AVR 镜像长度**：59,540 字节（基址 `0x00000` 连续无空洞）
- **容器编解码**：整文件按 4 字节循环右移 `ROR8(plain[i], (2, 3, 4, 5)[i % 4])`，明文结构为 `15B 型号 + 1B arch_flag + 16B MD5(ihex) + 大写 CRLF Intel HEX`（见 `keypatch/fri.py`）。

## 2. 射频同步字函数定位

| 项目 | 地址 / 值 |
|---|---|
| `rf_set_id(uint8_t id)` | `0x0BF8E..0x0BFC5`（56 B）|
| `__udivmodhi4`（ROM 除法） | `0x0E32E` |
| `CC2500_WriteReg(reg=r24, val=r22)` | `0x0B120` |
| `CC2500_WriteCmd(cmd=r24)` | `0x0B0A2` |
| `delay_us(us=r25:r24)` | `0x0AF24` |
| `ID` SRAM 地址 | `0x26A5` |
| `KEY_FLAG` SRAM 地址 | `0x26A2`（开启值 `1`）|

全镜像仅在 `CC2500_Init`（默认 `0xC3/0x68`）与 `rf_set_id` 两处共 4 次写 CC2500 `SYNC1(0x04)/SYNC0(0x05)`，无其他运行期覆盖路径。

## 3. 非 CH/ID 开关设计

- **开关项**：`C.Fn-08 (BEEP)=ON`（C.Fn 索引 `8`，SRAM `0x26A2`，原厂随 EEPROM 掉电持久化）。
- **开启密钥**：将开关设为 `C.Fn-08 (BEEP)=ON`（值 `1`），CC2500 同步字立即切换为 16 位私有 `KEY`。
- **恢复原厂**：切回其余档位即立即恢复原厂公式 `50024 // (ID + 1)`；CH（1–32）与 ID（OFF/01–99）完全保留原厂功能。
- **即时生效门补丁**：
  - `0x081A4`: `2b3029f4` -> `233029f0`
  - `0x08E2C`: `9ec5` -> `0000`
- **读者屏蔽 / 保护补丁**：
  - `0x0BD0C` (`reader`): `8091a226` -> `80e00000` — 遥控蜂鸣器发送任务读 C.Fn-08 (BEEP)(0x26A2) 固定为 0

## 5. 验证方式

模块 `verify()` 通过纯标准库 `fri.py` 容器校验 + 逐字节差异审计 + 内置 ATxmega AVR 指令级解释器 `AvrEmu` 真机码执行，验证 KEY-ON、KEY-OFF（走固件自身 ROM `__udivmodhi4`）、原厂 5 步序列自证以及开关即时生效/读者屏蔽/EEPROM 持久化全链路。
