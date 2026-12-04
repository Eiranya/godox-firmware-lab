# Godox X2T-O（Olympus/Panasonic）V1.3 私有密钥补丁说明

## 1. 固件身份
- **设备 ID**：`x2to`
- **型号 / 卡口**：X2T-O（Olympus/Panasonic）
- **固件版本**：V1.3
- **原厂镜像**：`devices/x2to/firmware/X2T-O_V1.3.bin`
- **架构 / 格式**：ARM Cortex-M0 (Thumb-1)，裸 app 镜像（58,092 B，加载基址 `0x08003000`）
- **原厂 SHA256**：`ef518d14eff1870c3f88d8ea2fa7430a23813ec95537edb7c2dc44e948d32142`
- **共用补丁引擎**：[`keypatch/families/trigger_cm0_m4.py`](../../keypatch/families/trigger_cm0_m4.py)（profile=`cm0_cfn`）
- **设备模块**：[`keypatch/devices/x2to.py`](../../keypatch/devices/x2to.py)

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
| `0x0800CD88` | 56 B | 原位改写 `rf_set_sync`，读取 `RAM[0x20000C0A]==2` 切私有 KEY，末尾 `b.n 0x0800CD6C` 完整保留原厂 SCAL+延时 |
| `0x08003A48` | 2 B | 背光读者改 `movs r0, #0`（背光锁定 12sec 档，零副作用） |
| `0x08004EF2` | 4 B | 参数打包入口 `0x08004EF0+2`（`push` 之后）跳往注入桩刷新同步字 |
| `0x08003010` | 28 B | 向量表保留槽 `vec[4..10]`：保存现场 -> `rf_set_sync(RAM[0x20000C02])` -> 复现原指令 -> 返回 |

## 4. 关键地址参考
- `rf_set_sync`：`0x0800CD88`
- `CC2500_WriteReg`：`0x0800EAAA`
- `delay_us`：`0x0800E846`
- `CC2500_Strobe`：`0x0800EB68`
- 开关字节地址：`0x20000C0A`（ON 值 = `2`）
- 当前 ID 地址：`0x20000C02`

## 5. 生成与离线验证
使用仓库内置 Python（含 Unicorn 仿真器）直接调用模块：

```powershell
tools\python\python.exe -c "import sys; sys.path.insert(0, 'keypatch'); from devices import x2to; raw = open('devices/x2to/firmware/X2T-O_V1.3.bin', 'rb').read(); patched, log = x2to.apply(raw, 0xD798); res = x2to.verify(patched, 0xD798); print(len(log), 'patches'); [print('PASS' if ok else 'FAIL', msg) for ok, msg in res]; assert all(ok for ok, _ in res)"
```

## 6. 刷入与回滚
- 使用神牛官方 **Godox G3** 升级软件刷入打补丁后的镜像。
- 回滚方式：重新刷入未修改的原厂文件 `X2T-O_V1.3.bin` 即可 100% 还原。
