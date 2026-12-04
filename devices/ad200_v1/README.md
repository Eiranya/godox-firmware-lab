# Godox AD200 (V2.6) — 固件逆向与私有密钥补丁说明

## 1. 固件身份与容器格式

| 项目 | 数值 |
|---|---|
| 设备 ID | `ad200_v1`（闪光灯） |
| 型号 / 版本 | `Godox AD200` / `V2.6` |
| 原厂固件 | `devices/ad200_v1/firmware/AD200 V2.6.dfu` |
| 容器格式 | ST DfuSe v1.1a (`.dfu`，单 Target 单 Element，16B `UFD` Suffix + 按位取反 CRC32) |
| 文件总长 / 裸镜像长 | 40,921 B / 40,612 B |
| MCU / 加载基址 | ARM Cortex-M0 (Thumb-1) / `0x08003000` |
| 原厂 `.dfu` SHA256 | `aafad9dc8fc739c1681ad473366bdd10b36ffa1fac91737218f0cf133a1b4af2` |
| 裸 payload SHA256 | `46fd3684f25c8d92c34bf0a7d72c9b58a905cd1037b64a7325f7e65d9218e019` |
| 刷写工具 | 官方 Godox G2 升级软件（输出已是完整合法 `.dfu`，无需额外容器打包） |

## 2. CC2500 同步字函数与核心地址

- `SYNC_FN`（`rf_set_id(uint8_t id)`）：`0x0800B16C..0x0800B1A3`（56 B，尾部 `+0x34` 为原厂 `.word 50024` / `0x0000C368`）
- `__aeabi_uidiv`：`0x080030F4`
- `CC2500_WriteReg`：`0x0800C06E`
- `CC2500_Strobe`：`0x0800C120`
- `delay_us`：`0x0800BE04`
- `SETTINGS_BASE`：`0x2000032C`（`ID` = `settings[6]`）

## 3. 非 CH/ID 私有密钥开关与补丁点

- **开关项**：`C.Fn F6 (t.1)` → `settings[5] = RAM 0x20000331`（随原厂参数自动持久化）
  - `ON`（值 `1`）：`SYNC1/SYNC0 = 私有 KEY`
  - `OFF`（非 `1`）：恢复原厂公式 `50024 // (ID + 1)`，官方 CH 与 ID 功能 100% 保持完整
- **即时刷新**：原位 2 B 门限修改：C.Fn 递减 `0x080042D0` 与递增 `0x08007CA8` 由 `cmp #6; bne` 改为 `cmp #5; blo`，零代码洞实现改值即时生效
- **原厂读者屏蔽**：
- `0x0800490C` (`4979` -> `0021`)：屏蔽 F6(t.1 闪光持续时间显示) 唯一读者：ldrb r1,[r1,#5] -> movs r1,#0

## 3.5 原厂 1/512 脉宽表审计结论

ROM 内置 101 档 TTL 脉宽表（菲涅耳头 0x0800C702: 36..5000µs、裸灯头 0x0800C7CC: 50..5000µs），但圆灯头 H200R 表 0x0800C896 在 idx 0..20 (1/256..1/1024) 全段钳死 143µs 未标定，且手动模式硬编码 22 档 1/3 级离散表（0x0800C67E, 1/128..1/1）+ 固定段码 LCD，故不强开未标定 1/512。

## 4. 使用与离线验证

```powershell
# 打补丁并运行完整 ST DfuSe CRC32 + Unicorn Cortex-M0 机器码执行验证
tools\python\python.exe -c "import sys; sys.path.insert(0,'keypatch'); import devices.ad200_v1 as m; d=open(m.DEVICE['image'],'rb').read(); p,_=m.apply(d,0x6B21); res=m.verify(p,0x6B21); print(sum(x[0] for x in res),'/',len(res),'PASS'); assert all(x[0] for x in res)"
```
