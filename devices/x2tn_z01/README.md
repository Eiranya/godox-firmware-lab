# Godox X2T-N (Z01 / CM4)（Nikon）V1.33 私有密钥补丁说明

## 1. 固件身份
- **设备 ID**：`x2tn_z01`
- **型号 / 卡口**：X2T-N Z01（Nikon）
- **固件版本**：V1.33
- **原厂镜像**：`devices/x2tn_z01/firmware/X2TN_Z01_V1.33.bin`
- **架构 / 格式**：ARM Cortex-M4 (Thumb-2)，裸 app 镜像（66,900 B，加载基址 `0x08003000`）
- **原厂 SHA256**：`55b8f3562de277cdf91fa398b0bcb3a5f5b5d59265d2e6041d8891304baa7b7d`
- **共用补丁引擎**：[`keypatch/families/trigger_cm0_m4.py`](../../keypatch/families/trigger_cm0_m4.py)（profile=`cm4_cfn`）
- **设备模块**：[`keypatch/devices/x2tn_z01.py`](../../keypatch/devices/x2tn_z01.py)

## 2. 开关用法（100% 保留官方 CH 与 ID）
- **切换方式**：C.Fn 菜单 LIGHT = ON 开启，12sec / OFF 关闭（保存参数即生效，重启自动记忆）
- **开启状态（KEY ON）**：CC2500 同步字切换为私有 KEY，仅触发同密钥闪光灯/接收器
- **关闭状态（KEY OFF）**：恢复原厂公式 50024/(ID+1)，可正常兼容未改原厂灯
- **视觉指示**：C.Fn 菜单显示 LIGHT = ON
- **副作用**：背光灯固定为原厂 12sec 自动熄灭档
- **断电记忆**：是（随原厂参数页自动保存并断电记忆）

## 3. 补丁清单
| 地址 | 长度 | 说明 |
| --- | --- | --- |
| `0x0800C548` | 52 B | 原位改写 CM4 `rf_set_sync`，读取 `RAM[0x2002058C]==2` 切私有 KEY，末尾 `b.w 0x0800C52C` 完整保留原厂 SCAL+延时 |
| `0x080039D2` | 2 B | 背光读者改 `movs r0, #0`（背光锁定 12sec 档） |
| `0x08005060` | 4 B | 参数打包入口 `0x0800505C+4`（`push` 之后）跳往注入桩刷新同步字 |
| `0x0800306C` | 24 B | 未使用中断陷阱槽：保存现场 -> `rf_set_sync(RAM[0x20020584])` -> 复现原指令 -> 返回 |

## 4. 关键地址参考
- `rf_set_sync`：`0x0800C548`
- `CC2500_WriteReg`：`0x080103D2`
- `delay_us`：`0x0801013C`
- `CC2500_Strobe`：`0x080107CE`
- 开关字节地址：`0x2002058C`（ON 值 = `2`）
- 当前 ID 地址：`0x20020584`

## 5. 生成与离线验证
使用仓库内置 Python（含 Unicorn 仿真器）直接调用模块：

```powershell
tools\python\python.exe -c "import sys; sys.path.insert(0, 'keypatch'); from devices import x2tn_z01; raw = open('devices/x2tn_z01/firmware/X2TN_Z01_V1.33.bin', 'rb').read(); patched, log = x2tn_z01.apply(raw, 0xD798); res = x2tn_z01.verify(patched, 0xD798); print(len(log), 'patches'); [print('PASS' if ok else 'FAIL', msg) for ok, msg in res]; assert all(ok for ok, _ in res)"
```

## 6. 刷入与回滚
- 使用神牛官方 **Godox G3** 升级软件刷入打补丁后的镜像。
- 回滚方式：重新刷入未修改的原厂文件 `X2TN_Z01_V1.33.bin` 即可 100% 还原。
