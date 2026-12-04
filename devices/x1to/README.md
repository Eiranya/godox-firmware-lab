# Godox X1T-O (V06) — 固件逆向与私有密钥补丁说明

## 1. 固件身份与容器格式

| 项目 | 数值 |
|---|---|
| 设备 ID | `x1to`（引闪器） |
| 型号 / 版本 | `Godox X1T-O` / `V06` |
| 原厂固件 | `devices/x1to/firmware/X1T-O_V06.dfu` |
| 容器格式 | ST DfuSe v1.1a (`.dfu`，单 Target 单 Element，16B `UFD` Suffix + 按位取反 CRC32) |
| 文件总长 / 裸镜像长 | 41,105 B / 40,796 B |
| MCU / 加载基址 | ARM Cortex-M0 (Thumb-1) / `0x08003000` |
| 原厂 `.dfu` SHA256 | `c435539eca682f2ebfcc59cea08c34be07724fad0933604f2a86913167dbc0e1` |
| 裸 payload SHA256 | `b3740b804babc2d627389c8b353bf04b559a8e1a10d835de94086ff9cdd2f8d2` |
| 刷写工具 | 官方 Godox G2 升级软件（输出已是完整合法 `.dfu`，无需额外容器打包） |

## 2. CC2500 同步字函数与核心地址

- `SYNC_FN`（`rf_set_id(uint8_t id)`）：`0x0800B0B0..0x0800B0E7`（56 B，尾部 `+0x34` 为原厂 `.word 50024` / `0x0000C368`）
- `__aeabi_uidiv`：`0x080030F0`
- `CC2500_WriteReg`：`0x0800C8F2`
- `CC2500_Strobe`：`0x0800C9D4`
- `delay_us`：`0x0800C678`
- `SETTINGS_BASE`：`0x20000398`（`ID` = `settings[10]`）

## 3. 非 CH/ID 私有密钥开关与补丁点

- **开关项**：`C.Fn-07 (BEEP)` → `settings[7] = RAM 0x2000039F`（随原厂参数自动持久化）
  - `ON`（值 `1`）：`SYNC1/SYNC0 = 私有 KEY`
  - `OFF`（非 `1`）：恢复原厂公式 `50024 // (ID + 1)`，官方 CH 与 ID 功能 100% 保持完整
- **即时刷新**：在 Cortex-M0 向量表保留槽 `vec[4..10]` (`0x08003010`) 注入共享 hook，C.Fn 递减 `0x08003FEC` 与递增 `0x080084D8` 均通过 `BL` 调入实现即时刷新
- **原厂读者屏蔽**：
- `0x0800A348` (`a1d0` -> `a1e7`)：屏蔽 C.Fn-07 远端蜂鸣广播：beq 0x0800A28E -> b 0x0800A28E（不干扰远端灯蜂鸣）

## 4. 使用与离线验证

```powershell
# 打补丁并运行完整 ST DfuSe CRC32 + Unicorn Cortex-M0 机器码执行验证
tools\python\python.exe -c "import sys; sys.path.insert(0,'keypatch'); import devices.x1to as m; d=open(m.DEVICE['image'],'rb').read(); p,_=m.apply(d,0x6B21); res=m.verify(p,0x6B21); print(sum(x[0] for x in res),'/',len(res),'PASS'); assert all(x[0] for x in res)"
```
