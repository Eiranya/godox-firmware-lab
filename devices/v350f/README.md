# Godox V350F (V1.0) — 固件逆向与私有密钥补丁说明

## 1. 固件身份与容器格式

| 项目 | 数值 |
|---|---|
| 设备 ID | `v350f`（闪光灯） |
| 型号 / 版本 | `Godox V350F` / `V1.0` |
| 原厂固件 | `devices/v350f/firmware/V350F_V1.0.dfu` |
| 容器格式 | ST DfuSe v1.1a (`.dfu`，单 Target 单 Element，16B `UFD` Suffix + 按位取反 CRC32) |
| 文件总长 / 裸镜像长 | 47,877 B / 47,568 B |
| MCU / 加载基址 | ARM Cortex-M0 (Thumb-1) / `0x08003000` |
| 原厂 `.dfu` SHA256 | `4849573fa9d7386cb2706ad2b606c771e1ce87bdab1268a12b362b53e2ccb97a` |
| 裸 payload SHA256 | `9d8831a8d37feb36e461c75dd70e53f617b534112a04bf77ddb3bb26264b70f4` |
| 刷写工具 | 官方 Godox G2 升级软件（输出已是完整合法 `.dfu`，无需额外容器打包） |

## 2. CC2500 同步字函数与核心地址

- `SYNC_FN`（`rf_set_id(uint8_t id)`）：`0x0800BE84..0x0800BEBB`（56 B，尾部 `+0x34` 为原厂 `.word 50024` / `0x0000C368`）
- `__aeabi_uidiv`：`0x080030F0`
- `CC2500_WriteReg`：`0x0800E01E`
- `CC2500_Strobe`：`0x0800E0DC`
- `delay_us`：`0x0800DDBC`
- `SETTINGS_BASE`：`0x20000467`（`ID` = `settings[4]`）

## 3. 非 CH/ID 私有密钥开关与补丁点

- **开关项**：`C.Fn BL (背光)` → `settings[2] = RAM 0x20000469`（随原厂参数自动持久化）
  - `ON`（值 `2`）：`SYNC1/SYNC0 = 私有 KEY`
  - `OFF`（非 `2`）：恢复原厂公式 `50024 // (ID + 1)`，官方 CH 与 ID 功能 100% 保持完整
- **即时刷新**：原位 2 B 门限修改：C.Fn 递减 `0x08004670` 与递增 `0x08008792` 由 `cmp #4; bne` 改为 `cmp #2; blo`，零代码洞实现改值即时生效
- **原厂读者屏蔽**：
- `0x0800393E` (`b878` -> `0020`)：背光任务读者#1：settings[2](BL) 固定为 0（背光保持 12sec 档）
- `0x08003956` (`b878` -> `0020`)：背光任务读者#2：settings[2](BL) 固定为 0（背光保持 12sec 档）

## 3.5 原厂 1/512 脉宽表审计结论

ROM 手动脉宽表仅含 22 档 1/3 级（`1/128..1/1`），TTL 97 档脉宽表前 25 项（低功率端）已全部钳死于 `32 µs` 硬件 IGBT 下限，不存在未解锁的原厂 1/512 标定脉宽表，故不提供 `unlock_512`。

## 4. 使用与离线验证

```powershell
# 打补丁并运行完整 ST DfuSe CRC32 + Unicorn Cortex-M0 机器码执行验证
tools\python\python.exe -c "import sys; sys.path.insert(0,'keypatch'); import devices.v350f as m; d=open(m.DEVICE['image'],'rb').read(); p,_=m.apply(d,0x6B21); res=m.verify(p,0x6B21); print(sum(x[0] for x in res),'/',len(res),'PASS'); assert all(x[0] for x in res)"
```
