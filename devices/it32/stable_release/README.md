# iT32 V1.18 发布基线

工坊 iT32 生成器目前以 [T.hiery (@ggssghatsys-beep) 的预设与造型灯待机版](https://github.com/ggssghatsys-beep/godox-low-power-firmware/releases/tag/it32-v1.18-preset-page)（commit `75ceac8`）为基线。它包括 P1–P8 自定义预设（可分别勾选储存功率、焦距与造型灯）、群拍开关冷启动记忆、远控造型灯手势与主控浅睡待机修复、下拉快捷菜单「联调」（整体/选定组调光及数值页上滑返回记忆）、五卡口群拍、循环拨轮、16 组逐组变焦、24 mm 首格修正与 `1/1024`。独立 BIN 的 SHA-256 为 `5224dc87280c61d3552e1e2ce20cbc498bfaea83e9aaf84a3208d46da1aa2185`。

[这一版的完整构建源码和步骤](https://github.com/ggssghatsys-beep/godox-low-power-firmware/tree/75ceac8/iT32/source/preset-page)从原厂镜像重建相同的 BIN。工坊生成器通过 `keypatch/devices/it32_pr3_delta.py` 应用经过 SHA-256 校验的对应增量，再叠加工坊 KEY、128 位三层抗重放、隐藏光控 OPT、索尼 MI 热靴防死机保护与 7 份 X5 子固件同步字补丁。为避开新版造型灯/待机 overlay 与预设页区，工坊新增代码洞放置在只读扇区零引用空闲区 `0x08091800..0x08093FFF`（`ext_cave_va = 0x08091900`，总容量 `9,984 B`）。

已离线验证抗重放开启/关闭及索尼 MI 热靴护栏全组合构建，并通过 Unicorn 仿真验收。

## 本目录的历史源码

本目录下已有的 `build_stable.py` 和模块可重建 [旧的预设调用修复版](https://github.com/ggssghatsys-beep/godox-low-power-firmware/tree/33644894be9f8fa674ebbbe186c3623281296408)，校验值为 `9d4f97d13b800c192f454c015ce9a79692b96384ba0a464fdb7ec8d98f4d6fd8`。当前工坊生成器使用上面的预设与造型灯待机版基线。
