# Godox XPro-N (V1.7) — 固件逆向与私有密钥补丁说明

## 1. 固件身份与容器格式

| 项目 | 数值 |
|---|---|
| 设备 ID | `xpron`（引闪器） |
| 型号 / 版本 | `Godox XPro-N` / `V1.7` |
| 原厂固件 | `devices/xpron/firmware/Xpro-N V1.7.dfu` |
| 容器格式 | ST DfuSe v1.1a (`.dfu`，单 Target 单 Element，16B `UFD` Suffix + 按位取反 CRC32) |
| 文件总长 / 裸镜像长 | 47,669 B / 47,360 B |
| MCU / 加载基址 | ARM Cortex-M0 (Thumb-1) / `0x08003000` |
| 原厂 `.dfu` SHA256 | `f5e163b2abe5ed33eb8faeb3e2e99d44ff492111bec7f8c2a13ba4b5a324737c` |
| 裸 payload SHA256 | `6de8d7194fd353e49855988ea29291ba0bb040ee2d4d19af038408dd2a48c564` |
| 刷写工具 | 官方 Godox G2 升级软件（输出已是完整合法 `.dfu`，无需额外容器打包） |

## 2. CC2500 同步字函数与核心地址

- `SYNC_FN`（`rf_set_id(uint8_t id)`）：`0x0800BA38..0x0800BA6F`（56 B，尾部 `+0x34` 为原厂 `.word 50024` / `0x0000C368`）
- `__aeabi_uidiv`：`0x080030F0`
- `CC2500_WriteReg`：`0x0800D14A`
- `CC2500_Strobe`：`0x0800D204`
- `delay_us`：`0x0800CEF8`
- `SETTINGS_BASE`：`0x20000DD8`（`ID` = `settings[9]`）

## 3. 非 CH/ID 私有密钥开关与补丁点

- **开关项**：`C.Fn LIGHT (背光)` → `settings[3] = RAM 0x20000DDB`（随原厂参数自动持久化）
  - `ON`（值 `2`）：`SYNC1/SYNC0 = 私有 KEY`
  - `OFF`（非 `2`）：恢复原厂公式 `50024 // (ID + 1)`，官方 CH 与 ID 功能 100% 保持完整
- **即时刷新**：在 Cortex-M0 向量表保留槽 `vec[4..10]` (`0x08003010`) 注入共享 hook，C.Fn 递减 `0x0800467A` 与递增 `0x08009700` 均通过 `BL` 调入实现即时刷新
- **原厂读者屏蔽**：
- `0x0800359E` (`f878` -> `0020`)：背光任务读者#1：settings[3](LIGHT) 固定为 0（背光保持 12sec 档）
- `0x080035B2` (`f878` -> `0020`)：背光任务读者#2：settings[3](LIGHT) 固定为 0（背光保持 12sec 档）

## 4. 使用与离线验证

```powershell
# 打补丁并运行完整 ST DfuSe CRC32 + Unicorn Cortex-M0 机器码执行验证
tools\python\python.exe -c "import sys; sys.path.insert(0,'keypatch'); import devices.xpron as m; d=open(m.DEVICE['image'],'rb').read(); p,_=m.apply(d,0x6B21); res=m.verify(p,0x6B21); print(sum(x[0] for x in res),'/',len(res),'PASS'); assert all(x[0] for x in res)"
```
