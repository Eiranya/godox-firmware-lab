# Godox X1T-C (V27) — G1 `.fri` 私有密钥补丁档案

## 1. 固件与容器身份

- **设备 ID**：`x1tc`
- **设备类型**：`trigger`（引闪器/接收器）
- **官方固件文件**：`devices/x1tc/firmware/X1T-C_V27.fri`
- **`.fri` 文件长度**：181,199 字节（原位补丁后长度 100% 不变）
- **`.fri` SHA-256**：`a7cc725f0348a013b4255d6e89c6732076720f747b468e93a01958361547c21b`
- **容器头型号 / 标志**：`X1T-C` / `arch_flag=1`（ATxmega64/32 系列（<=64 KiB Flash））
- **展开 AVR 镜像长度**：64,408 字节（基址 `0x00000` 连续无空洞）
- **容器编解码**：整文件按 4 字节循环右移 `ROR8(plain[i], (2, 3, 4, 5)[i % 4])`，明文结构为 `15B 型号 + 1B arch_flag + 16B MD5(ihex) + 大写 CRLF Intel HEX`（见 `keypatch/fri.py`）。

## 2. 射频同步字函数定位

| 项目 | 地址 / 值 |
|---|---|
| `rf_set_id(uint8_t id)` | `0x0B6B2..0x0B6EF`（62 B）|
| `__udivmodhi4`（ROM 除法） | `0x0F870` |
| `CC2500_WriteReg(reg=r24, val=r22)` | `0x0A300` |
| `CC2500_WriteCmd(cmd=r24)` | `0x0A282` |
| `delay_us(us=r25:r24)` | `0x0A10C` |
| `ID` SRAM 地址 | `0x23A8` |
| `KEY_FLAG` SRAM 地址 | `0x23A5`（开启值 `1`）|

全镜像仅在 `CC2500_Init`（默认 `0xC3/0x68`）与 `rf_set_id` 两处共 4 次写 CC2500 `SYNC1(0x04)/SYNC0(0x05)`，无其他运行期覆盖路径。

## 3. 非 CH/ID 开关设计

- **开关项**：`C.Fn-07 (BEEP)=ON`（C.Fn 索引 `7`，SRAM `0x23A5`，原厂随 EEPROM 掉电持久化）。
- **开启密钥**：将开关设为 `C.Fn-07 (BEEP)=ON`（值 `1`），CC2500 同步字立即切换为 16 位私有 `KEY`。
- **恢复原厂**：切回其余档位即立即恢复原厂公式 `50024 // (ID + 1)`；CH（1–32）与 ID（OFF/01–99）完全保留原厂功能。
- **即时生效门补丁**：
  - `0x0A100`: `21f4` -> `0000`
- **读者屏蔽 / 保护补丁**：
  - `0x0B072` (`reader`): `8091a523` -> `80e00000` — 遥控蜂鸣器发送任务读 C.Fn-07 (BEEP)(0x23A5) 固定为 0
  - `0x0B446` (`reader`): `8091a523` -> `80e00000` — 遥控蜂鸣器发送任务读 C.Fn-07 (BEEP)(0x23A5) 固定为 0

## 5. 验证方式

模块 `verify()` 通过纯标准库 `fri.py` 容器校验 + 逐字节差异审计 + 内置 ATxmega AVR 指令级解释器 `AvrEmu` 真机码执行，验证 KEY-ON、KEY-OFF（走固件自身 ROM `__udivmodhi4`）、原厂 5 步序列自证以及开关即时生效/读者屏蔽/EEPROM 持久化全链路。
