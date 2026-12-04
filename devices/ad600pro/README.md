# Godox AD600Pro (V1.9) — 固件逆向与私有密钥补丁说明

## 1. 固件身份与容器格式

| 项目 | 数值 |
|---|---|
| 设备 ID | `ad600pro`（闪光灯） |
| 型号 / 版本 | `Godox AD600Pro` / `V1.9` |
| 原厂固件 | `devices/ad600pro/firmware/AD600pro_V1.90.dfu` |
| 容器格式 | ST DfuSe v1.1a (`.dfu`，单 Target 单 Element，16B `UFD` Suffix + 按位取反 CRC32) |
| 文件总长 / 裸镜像长 | 68,409 B / 68,100 B |
| MCU / 加载基址 | ARM Cortex-M0 (Thumb-1) / `0x08003000` |
| 原厂 `.dfu` SHA256 | `c5ee8043cb2dc86ae2c54558820f21cc44d4b80067bd462a22e72687e72649ac` |
| 裸 payload SHA256 | `19f575d6786d577dbb03bbd21659dd9f729bb1d589f1dc23c6814d8ef376a0e5` |
| 刷写工具 | 官方 Godox G2 升级软件（输出已是完整合法 `.dfu`，无需额外容器打包） |

## 2. CC2500 同步字函数与核心地址

- `SYNC_FN`（`rf_set_id(uint8_t id)`）：`0x0800CAC8..0x0800CAFF`（56 B，尾部 `+0x34` 为原厂 `.word 50024` / `0x0000C368`）
- `__aeabi_uidiv`：`0x080030F0`
- `CC2500_WriteReg`：`0x0800E10E`
- `CC2500_Strobe`：`0x0800E1D0`
- `delay_us`：`0x0800DE9C`
- `SETTINGS_BASE`：`0x20001294`（`ID` = `settings[9]`）

## 3. 非 CH/ID 私有密钥开关与补丁点

- **开关项**：`C.Fn LIGHT` → `settings[4] = RAM 0x20001298`（随原厂参数自动持久化）
  - `ON`（值 `2`）：`SYNC1/SYNC0 = 私有 KEY`
  - `OFF`（非 `2`）：恢复原厂公式 `50024 // (ID + 1)`，官方 CH 与 ID 功能 100% 保持完整
- **即时刷新**：在 Cortex-M0 向量表保留槽 `vec[4..10]` (`0x08003010`) 注入 26 B 共享 hook，C.Fn 递减 `0x08004FA2` 与递增 `0x08009A26` 均通过 `BL` 调入，`LIGHT` 与 `ID` 改值即时刷新
- **原厂读者屏蔽**：
- `0x08003938` (`0a 79` -> `00 22`)：背光任务读 `settings[4]` 固定为 0，保持原厂 12sec 档

## 3.5 可选增强：`unlock_512`（原厂 TTL 1/512 脉宽标定表安全解锁）

ROM 内置 3 个硬件版本（Rev0 / Rev1 / Rev2）的 101 档原厂 TTL 脉宽表 `t3` 与 HSS 表 `t5`：

| 硬件版本 | 原厂 81 档手动表 `t1` (1/256..1/1) | 原厂 101 档 TTL 表 `t3` (1/1024..1/1) | `t3[20:] == t1` | 1/512 (`t3[10]`) | 1/256 (`t3[20]`) | 1/1 (`t3[100]`) |
|---|---|---|---|---:|---:|---:|
| Rev0 | `0x08012BA6` | `0x08012D8C` | 逐元素相等 | `94 µs` | `111 µs` | `5000 µs` |
| Rev1 | `0x08012FC2` | `0x080131A8` | 逐元素相等 | `92 µs` | `111 µs` | `5000 µs` |
| Rev2 | `0x080133DE` | `0x080135C4` | 逐元素相等 | `87 µs` | `107 µs` | `5400 µs` |

启用 `options={"unlock_512": True}` 后安全完成：
1. 全 3 版本 `t1` 指向 `&t3[10]`、`t4` (HSS) 指向 `&t5[10]`（91 档 `1/512..1/1`）；
2. 手动旋钮、Flash 读取、RF 远程接收上限由 `0x50` 放宽至 `0x5A`，7 处常规引闪 + 7 处 HSS 引闪 + t.1 显示基址同步迁移；
3. **稳定色温 (`COLOR=ON`, 81 档 `t2`) 硬件安全保护**：`1/1..1/256` 严格走原厂 `t2` 低压表，`1/512` 区间自动回退标准 509V 满压 + `t3[10..19]` 原厂脉宽，防止越界读取异常电容充电电压；
4. 比例造型灯 81 B 表 `0x080137FA` 钳位 `<= 80`，防止越界读出脏亮度；
5. 原位重写 LCD 分母显示 `0x0800646E` / `0x080064C8`，正确显示 `1/512` 及 0.1 档微调。

## 4. 使用与离线验证

```powershell
# 打补丁并运行完整 ST DfuSe CRC32 + Unicorn Cortex-M0 机器码执行验证
tools\python\python.exe -c "import sys; sys.path.insert(0,'keypatch'); import devices.ad600pro as m; d=open(m.DEVICE['image'],'rb').read(); p,_=m.apply(d,0x6B21); res=m.verify(p,0x6B21); print(sum(x[0] for x in res),'/',len(res),'PASS'); assert all(x[0] for x in res)"
```
