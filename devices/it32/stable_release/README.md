# iT32 V1.18 发布基线

工坊 iT32 生成器目前以 [T.hiery (@ggssghatsys-beep) 的联调优化版](https://github.com/ggssghatsys-beep/godox-low-power-firmware/releases/tag/it32-v1.18-link-controls)（commit `9daa965`）为基线。它包括下拉快捷菜单「联调」（整体/选定组调光及数值页上滑返回记忆）、息屏跟随整机待机、五卡口群拍、八槽预设、循环拨轮、16 组逐组变焦、24 mm 首格修正与 `1/1024`。独立 BIN 的 SHA-256 为 `774a913f329cbc7f0c51e108b27258b7ac806379ce30099c02c423470d962604`。

[这一版的完整构建源码和步骤](https://github.com/ggssghatsys-beep/godox-low-power-firmware/tree/9daa965/iT32/source/link)从原厂镜像重建相同的 BIN。工坊生成器通过 `keypatch/devices/it32_pr3_delta.py` 应用经过 SHA-256 校验的对应增量，再叠加工坊 KEY、128 位三层抗重放、隐藏光控 OPT、索尼 MI 热靴防死机保护与 7 份 X5 子固件同步字补丁。为避开新版联调/变焦 overlay（`0x080A2B00..0x080AB029`），工坊新增代码洞放置在 `0x080AB040`（`ext_cave_va = 0x080AB100`，至 `0x080AC000` 余量约 724 B）。

已离线验证抗重放开启/关闭及索尼 MI 热靴护栏全组合构建，并通过 Unicorn 仿真验收。

## 本目录的历史源码

本目录下已有的 `build_stable.py` 和模块可重建 [旧的预设调用修复版](https://github.com/ggssghatsys-beep/godox-low-power-firmware/tree/33644894be9f8fa674ebbbe186c3623281296408)，校验值为 `9d4f97d13b800c192f454c015ce9a79692b96384ba0a464fdb7ec8d98f4d6fd8`。当前工坊生成器使用上面的联调优化版基线。
