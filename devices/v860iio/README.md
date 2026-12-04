# Godox V860IIO (V1.4) — G1 `.fri` 私有密钥补丁档案

## 1. 固件与容器身份

- **设备 ID**：`v860iio`
- **设备类型**：`flash`（闪光灯）
- **官方固件文件**：`devices/v860iio/firmware/V860IIO_V1.4.fri`
- **`.fri` 文件长度**：208,822 字节（原位补丁后长度 100% 不变）
- **`.fri` SHA-256**：`bacbbb78674d3a697032bdca11fa5be3e0c68eaea0bfdedcd98772c86e91f385`
- **容器头型号 / 标志**：`V860IIO` / `arch_flag=0`（ATxmega128 系列（>64 KiB Flash，IHEX 含 type 02 段记录））
- **展开 AVR 镜像长度**：74,220 字节（基址 `0x00000` 连续无空洞）
- **容器编解码**：整文件按 4 字节循环右移 `ROR8(plain[i], (2, 3, 4, 5)[i % 4])`，明文结构为 `15B 型号 + 1B arch_flag + 16B MD5(ihex) + 大写 CRLF Intel HEX`（见 `keypatch/fri.py`）。

## 2. 射频同步字函数定位

| 项目 | 地址 / 值 |
|---|---|
| `rf_set_id(uint8_t id)` | `0x0F306..0x0F339`（52 B）|
| `__udivmodhi4`（ROM 除法） | `0x11292` |
| `CC2500_WriteReg(reg=r24, val=r22)` | `0x0EEE8` |
| `CC2500_WriteCmd(cmd=r24)` | `0x0EE6A` |
| `delay_us(us=r25:r24)` | `0x0ED1C` |
| `ID` SRAM 地址 | `0x3755` |
| `KEY_FLAG` SRAM 地址 | `0x3753`（开启值 `2`）|

全镜像仅在 `CC2500_Init`（默认 `0xC3/0x68`）与 `rf_set_id` 两处共 4 次写 CC2500 `SYNC1(0x04)/SYNC0(0x05)`，无其他运行期覆盖路径。

## 3. 非 CH/ID 开关设计

- **开关项**：`LIGHT=ON`（C.Fn 索引 `5`，SRAM `0x3753`，原厂随 EEPROM 掉电持久化）。
- **开启密钥**：将开关设为 `LIGHT=ON`（值 `2`），CC2500 同步字立即切换为 16 位私有 `KEY`。
- **恢复原厂**：切回其余档位即立即恢复原厂公式 `50024 // (ID + 1)`；CH（1–32）与 ID（OFF/01–99）完全保留原厂功能。
- **即时生效门补丁**：
  - `0x0AF42`: `e2c5` -> `0000`
  - `0x0BBAE`: `fec5` -> `0000`
- **读者屏蔽 / 保护补丁**：
  - `0x0E55E` (`reader`): `80915337` -> `80e00000` — 背光任务读 LIGHT(0x3753) 固定为常数 0
  - `0x0E57E` (`reader`): `80915337` -> `80e00000` — 背光任务读 LIGHT(0x3753) 固定为常数 0

## 4. 功率表 / 1/512 潜能审计

- 经 `.data` 段 IGBT 脉宽表逆向审计，本机工厂标定表严格为 22 档（`1/128..1/1`，1/3 EV 步进），ROM 内无 `1/256` 或 `1/512` 工厂标定条目，故不解锁 1/512。

## 5. 验证方式

模块 `verify()` 通过纯标准库 `fri.py` 容器校验 + 逐字节差异审计 + 内置 ATxmega AVR 指令级解释器 `AvrEmu` 真机码执行，验证 KEY-ON、KEY-OFF（走固件自身 ROM `__udivmodhi4`）、原厂 5 步序列自证以及开关即时生效/读者屏蔽/EEPROM 持久化全链路。
