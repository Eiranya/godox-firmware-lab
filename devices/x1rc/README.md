# Godox X1R-C (G3)（Canon）V26 私有密钥补丁说明

## 1. 固件身份
- **设备 ID**：`x1rc`
- **型号 / 卡口**：X1R-C（Canon）
- **固件版本**：V26
- **原厂镜像**：`devices/x1rc/firmware/X1R-C_V26.bin`
- **架构 / 格式**：ARM Cortex-M0 (Thumb-1)，裸 app 镜像（24,024 B，加载基址 `0x08003000`）
- **原厂 SHA256**：`caceafa3695ecb6ca02743c80350d5d852974fde5c0556ef4985a9f89bc95559`
- **共用补丁引擎**：[`keypatch/families/trigger_cm0_m4.py`](../../keypatch/families/trigger_cm0_m4.py)（profile=`cm0_x1r`）
- **设备模块**：[`keypatch/devices/x1rc.py`](../../keypatch/devices/x1rc.py)

## 2. 开关用法（100% 保留官方 CH 与 ID）
- **切换方式**：按住 CH 键开机翻转（ON 时全屏段码闪约 1 秒提示，OFF 时直接进主界面）
- **开启状态（KEY ON）**：CC2500 同步字切换为私有 KEY，仅响应同密钥引闪器
- **关闭状态（KEY OFF）**：恢复原厂公式 50024/(ID+1)，正常兼容原厂引闪器
- **视觉指示**：按住 CH 开机切至 ON 时全屏段码亮约 1 秒；切至 OFF 时无全屏段码测试
- **副作用**：原厂隐藏「按住 CH 开机全屏段码测试」分支被复用为开关提示
- **断电记忆**：是（独立写入 STM32 Data EEPROM[6] = 0x08080006，按住 TEST 开机复位清零）

## 3. 补丁清单
| 地址 | 长度 | 说明 |
| --- | --- | --- |
| `0x080070FC` | 56 B | 原位改写 `rf_set_sync`，直读 STM32 Data EEPROM `0x08080006==1` 切私有 KEY（零 RAM 占用） |
| `0x08003852` | 10 B | 按住 `CH` 键开机分支跳往切换桩 |
| `0x08003080` | 56 B | 未使用向量槽：翻转 `EEPROM[6]` -> 刷新同步字 -> ON 时触发全屏段码亮灯提示 |
| `0x08003732` | 4 B | 恢复出厂函数末尾跳往清零桩 |
| `0x08003010` | 16 B | 向量表保留槽 `vec[4..7]`：复现 `ewrite(5,0)` 并清零 `EEPROM[6]=0` |

## 4. 关键地址参考
- `rf_set_sync`：`0x080070FC`
- `CC2500_WriteReg`：`0x080087DE`
- `delay_us`：`0x0800854C`
- `CC2500_Strobe`：`0x080088C8`
- 开关字节地址：`0x08080006`（ON 值 = `1`）
- 当前 ID 地址：`0x20000115`

## 5. 生成与离线验证
使用仓库内置 Python（含 Unicorn 仿真器）直接调用模块：

```powershell
tools\python\python.exe -c "import sys; sys.path.insert(0, 'keypatch'); from devices import x1rc; raw = open('devices/x1rc/firmware/X1R-C_V26.bin', 'rb').read(); patched, log = x1rc.apply(raw, 0xD798); res = x1rc.verify(patched, 0xD798); print(len(log), 'patches'); [print('PASS' if ok else 'FAIL', msg) for ok, msg in res]; assert all(ok for ok, _ in res)"
```

## 6. 刷入与回滚
- 使用神牛官方 **Godox G3** 升级软件刷入打补丁后的镜像。
- 回滚方式：重新刷入未修改的原厂文件 `X1R-C_V26.bin` 即可 100% 还原。
