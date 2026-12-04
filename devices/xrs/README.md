# Godox XRS（Sony 接收器）V1.04 私有密钥补丁说明

## 1. 固件身份
- **设备 ID**：`xrs`
- **型号 / 卡口**：XRS（Sony 接收器）
- **固件版本**：V1.04
- **原厂镜像**：`devices/xrs/firmware/XRS_V1.04.bin`
- **架构 / 格式**：ARM Cortex-M4 (Thumb-2)，G3 V2.0 容器（总长 54,335 B，payload 54,296 B，内嵌文件名 `XRS_V1.04.bin`）
- **原厂 SHA256**：`e941eec0106db5a35865d3809c402310eb37de60dd8d42758be85efea8c53422`
- **共用补丁引擎**：[`keypatch/families/trigger_cm0_m4.py`](../../keypatch/families/trigger_cm0_m4.py)（profile=`cm4_xr`）
- **设备模块**：[`keypatch/devices/xrs.py`](../../keypatch/devices/xrs.py)

## 2. 开关用法（100% 保留官方 CH 与 ID）
- **切换方式**：菜单 STBY 设为 OFF 开启，设为 60 / 30 / 90 关闭（按 +/- 即时生效）
- **开启状态（KEY ON）**：CC2500 同步字切换为私有 KEY，仅响应同密钥引闪器
- **关闭状态（KEY OFF）**：恢复原厂公式 50024/(ID+1)，正常兼容原厂引闪器
- **视觉指示**：菜单 STBY 项显示 OFF
- **副作用**：自动休眠固定为原厂 60 分钟档
- **断电记忆**：是（随原厂参数区自动保存并断电记忆）

## 3. 补丁清单
| 地址 | 长度 | 说明 |
| --- | --- | --- |
| `0x0800988A` | 10 B | `rf_set_sync+2` 计算段改 `bl 0x08005064`（`WriteReg+delay+SCAL` 100% 原样保留） |
| `0x080099EE` | 2 B | 自动休眠读者改 `movs r3, #0`（锁定 60 分钟档，零副作用） |
| `0x08005F46` | 4 B | 菜单 `-` 键写设置后即时刷新同步字 |
| `0x08007DBE` | 4 B | 菜单 `+` 键写设置后即时刷新同步字 |
| `0x08005064` | 64 B | 未使用中断陷阱槽：`calc_sync_stub(menu[2]==3 -> KEY)` + `-`/`+` 即时刷新桩 |
| `footer MD5` | 16 B | 通过 `keypatch/container.py` 重算 G3 V2.0 容器 MD5，文件总长保持 54,335 B 不变 |

## 4. 关键地址参考
- `rf_set_sync`：`0x08009888`
- `CC2500_WriteReg`：`0x0800C634`
- `delay_us`：`0x0800BEF8`
- `CC2500_Strobe`：`0x0800C71C`
- 开关字节地址：`0x200001C6`（ON 值 = `3`）
- 当前 ID 地址：`0x200000B9`

## 5. 生成与离线验证
使用仓库内置 Python（含 Unicorn 仿真器）直接调用模块：

```powershell
tools\python\python.exe -c "import sys; sys.path.insert(0, 'keypatch'); from devices import xrs; raw = open('devices/xrs/firmware/XRS_V1.04.bin', 'rb').read(); patched, log = xrs.apply(raw, 0xD798); res = xrs.verify(patched, 0xD798); print(len(log), 'patches'); [print('PASS' if ok else 'FAIL', msg) for ok, msg in res]; assert all(ok for ok, _ in res)"
```

## 6. 刷入与回滚
- 使用神牛官方 **Godox G3** 升级软件刷入打补丁后的镜像。
- 回滚方式：重新刷入未修改的原厂文件 `XRS_V1.04.bin` 即可 100% 还原。
