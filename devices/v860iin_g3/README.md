# Godox V860II-N (G3 主板，Nikon，V2.0) 固件补丁档案

Godox V860II-N（G3 改版主板，STM32F0 Cortex-M0）2.4 GHz 无线链路使用 TI CC2500 兼容收发芯片，支持 Master TX 主控与 Slave RX 从机双模式；原厂固件将引闪 ID 换算为 16 位硬件同步字（`sync = 50024 / (ID + 1)`）。

本目录对应 **V860N2_V2.0.bin**（80,736 B，sha256 `a77016486670a3c4...`）的私有密钥与 **Master TX + Slave RX 双端三层纵深抗重放**原位补丁规格；实现位于 [`keypatch/devices/v860iin_g3.py`](../../keypatch/devices/v860iin_g3.py)（基于共享引擎 [`keypatch/families/cm0_flash.py`](../../keypatch/families/cm0_flash.py)）。

> ⚠️ 请先阅读仓库根目录 [`DISCLAIMER.md`](../../DISCLAIMER.md)。本仓库不分发任何原厂固件；刷机前请保留同版本原厂 `.bin` 以便随时回滚。
> **🔴 主板版本严格区分**：本模块 **仅适用于 G3 主板（USB HID `0483:572B` / Godox G3 识别，固件为 `.bin`）**；老款 G1 主板（AVR / `.fri` / Godox G1 识别）请使用 [`v860iin`](../v860iin/README.md)，切勿跨代混刷！
> **离线验证状态**：静态逐字节校验 + 原厂 diff 边界校验 + Unicorn Cortex-M0 机器码实测（抗重放双端闭环 **23/23 PASS**，纯密钥版 **15/15 PASS**，含 C.Fn Page 2 LCD 帧缓冲实拍验证）。

---

## 1. 固件 / 硬件速查

| 项目 | 值 |
|---|---|
| 固件文件 | `V860N2_V2.0.bin`，80,736 B，sha256 `a77016486670a3c49361c131dae2826c17406404445de2f3e0d009da9ea6ede7` |
| 镜像基址 | `0x08003000`（app 区间 `0x08003000–0x08016B5F`） |
| MCU 架构 | ARM Cortex-M0 / Thumb-1（STM32F0，G3 Legacy HID 刷写） |
| C.Fn 设置区 | `settings` 基址 `0x20001030`（原厂 `0..8` 共 9 项；新增第 10 项 `KEY` = `settings[9]` @ `0x20001039`；`ID` = `settings[7]` @ `0x20001037`） |
| 射频同步字 | `SYNC_FN = 0x08010D94`（56 B）；`__aeabi_uidiv = 0x080030F0`、`CC2500_WriteReg = 0x0801417E`、`WriteStrobe = 0x0801424C`、`delay_us = 0x08013EE2` |
| 输出命名 | `V860N2_V2.0_key{key:04X}.bin`（原位同长度 80,736 B，支持本软件内置 G3 刷机台直刷） |

---

## 2. 独立 C.Fn 第 10 项 `KEY` 与双端抗重放（零占用原厂功能）

原厂 C.Fn 菜单共 9 项（`0..8`，第 3 页仅含项 8，第 2 行留空）。本补丁将 C.Fn 菜单无缝扩展至 10 项（`0..9`），在第 3 页第 2 行新增独立 **`KEY`** 项，**100% 保留原厂全部 9 项 C.Fn 功能**：

| C.Fn `KEY` 值 | 硬件同步字（CC2500 SYNC1/0） | Master TX / Slave RX 行为 |
|---|---|---|
| **`OFF` (`0`)** | `50024 / (ID + 1)` | 原厂公开模式与 4B 明文空口帧，完全兼容原厂引闪器与闪光灯 |
| **`ON` (`1`)** | `KEY ^ (ID & 0x7F)` | 私有密钥模式，保留 CH + ID (01..99) 双维隔离，防陌生引闪器串闪 |
| **`AR` (`2`，默认开启)** | `KEY ^ (ID & 0x7F)` + 12B SPECK 帧 | **双端三层纵深抗重放**：Slave RX 验签 12B SPECK-64/128 滚动码 + 32-bit MAC + `W=4096` 窗 + 封堵盲闪；Master TX 发射 12B SPECK 认证帧（支持多机位 `TX_ID 0..3`，拦截 1B `0xD5` 预装帧并扩展 STX 延时至 `1000us`） |

### 持久化与细节防护

- **原生掉电持久化**：原厂 `Flash_Pack @ 0x08004EC4` 与 `Flash_Unpack @ 0x080146FC` 已原生读写 `settings[9]`（记录字节 `+0x37`），扩展开机合法性校验至 `0..9`。
- **双路径出厂复位清零**：C.Fn 复位（`0x08005874`）与双键 CLEAR（`0x0800CBDA`）均同步清零 `KEY = OFF`。
- **防越界与版本显示**：滚动条查表索引安全钳位至 `min(idx, 8)`；C.Fn 顶栏版本号由 `Ver 2.0` 原位更新为 `V9.1.2`。

---

## 3. 离线验证结果

| 模式 | 验证项 | 结果 |
|---|---:|---|
| 默认（`anti_replay=true`, `tx_id=0..3`） | 23 项（静态字节 + diff 边界 + Unicorn SYNC/C.Fn/ID/Flash Pack-Unpack/双路径 Reset/滚动条钳位/Page 2 LCD 帧缓冲 + Master TX -> Slave RX 12B SPECK 端到端闭环 + 盲闪封堵） | **23/23 PASS** |
| 纯密钥（`anti_replay=false`） | 15 项（静态 + diff + Unicorn SYNC/C.Fn/Flash/Reset/LCD 渲染） | **15/15 PASS** |
