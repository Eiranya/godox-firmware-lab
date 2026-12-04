# Godox XProII-O（Olympus/Panasonic）V1.48 私有密钥补丁说明

## 1. 固件身份
- **设备 ID**：`xpro2o`
- **型号 / 卡口**：XProII-O（Olympus/Panasonic）
- **固件版本**：V1.48
- **原厂镜像**：`devices/xpro2o/firmware/XProIIO_V1.48.bin`
- **架构 / 格式**：ARM Cortex-M0 (Thumb-1)，裸 app 镜像（75,040 B，加载基址 `0x08003000`）
- **原厂 SHA256**：`ca420d386c0e52972f2da0e858f5fbefa12b7adb673a0601c27acfe124efde7a`
- **共用补丁引擎**：[`keypatch/families/trigger_cm0_m4.py`](../../keypatch/families/trigger_cm0_m4.py)（profile=`cm0_cfn`）
- **设备模块**：[`keypatch/devices/xpro2o.py`](../../keypatch/devices/xpro2o.py)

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
| `0x080107C4` | 56 B | 原位改写 `rf_set_sync`，读取 `RAM[0x20001558]==2` 切私有 KEY，末尾 `b.n 0x080107A8` 完整保留原厂 SCAL+延时 |
| `0x08003A46` | 2 B | 背光读者改 `movs r0, #0`（背光锁定 12sec 档，零副作用） |
| `0x080057E2` | 4 B | 参数打包入口 `0x080057E0+2`（`push` 之后）跳往注入桩刷新同步字 |
| `0x08003010` | 28 B | 向量表保留槽 `vec[4..10]`：保存现场 -> `rf_set_sync(RAM[0x200001BC])` -> 复现原指令 -> 返回 |

## 4. 关键地址参考
- `rf_set_sync`：`0x080107C4`
- `CC2500_WriteReg`：`0x080129A2`
- `delay_us`：`0x080126EE`
- `CC2500_Strobe`：`0x08012A90`
- 开关字节地址：`0x20001558`（ON 值 = `2`）
- 当前 ID 地址：`0x200001BC`

## 5. 生成与离线验证
使用仓库内置 Python（含 Unicorn 仿真器）直接调用模块：

```powershell
tools\python\python.exe -c "import sys; sys.path.insert(0, 'keypatch'); from devices import xpro2o; raw = open('devices/xpro2o/firmware/XProIIO_V1.48.bin', 'rb').read(); patched, log = xpro2o.apply(raw, 0xD798); res = xpro2o.verify(patched, 0xD798); print(len(log), 'patches'); [print('PASS' if ok else 'FAIL', msg) for ok, msg in res]; assert all(ok for ok, _ in res)"
```

## 6. 刷入与回滚
- 使用神牛官方 **Godox G3** 升级软件刷入打补丁后的镜像。
- 回滚方式：重新刷入未修改的原厂文件 `XProIIO_V1.48.bin` 即可 100% 还原。
