# iT32 V1.18 发布基线

工坊 iT32 生成器目前以 [ggssghatsys-beep 的逐组变焦发布版](https://github.com/ggssghatsys-beep/godox-low-power-firmware/releases/tag/it32-v1.18-group-zoom)为基线。它包括群拍、预设、16 组变焦和 24 mm 首格修正。独立 BIN 的 SHA-256 为 `806fb35392d4d4dc4fe30e64df0f036ba2843923866485cdce2a4afe8fc1fd17`。

[这一版的完整构建源码和步骤](https://github.com/ggssghatsys-beep/godox-low-power-firmware/tree/5b496d168ca952c06f131c6ac0cc91621bcc4bd8/iT32/source)从原厂镜像重建相同的 BIN。工坊生成器通过 `keypatch/devices/it32_pr3_delta.py` 应用经过 SHA-256 校验的对应增量，再叠加工坊 KEY、抗重放与 X5 子固件补丁。为避开新版变焦代码，工坊新增代码从 `0x080A6900` 开始放置。

已离线验证抗重放选项开启和关闭两种构建，并回放了组合版的 16 组变焦、预设、档位设置与变焦发包。工坊组合版的无线联动仍待实机确认。

## 本目录的历史源码

本目录下已有的 `build_stable.py` 和模块可重建 [旧的预设调用修复版](https://github.com/ggssghatsys-beep/godox-low-power-firmware/tree/33644894be9f8fa674ebbbe186c3623281296408)，校验值为 `9d4f97d13b800c192f454c015ce9a79692b96384ba0a464fdb7ec8d98f4d6fd8`。当前工坊生成器使用上面的逐组变焦发布版。
