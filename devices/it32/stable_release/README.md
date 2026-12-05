# iT32 V1.18 正式发布版复现基线

本目录收录 [ggssghatsys-beep 发布的 iT32 V1.18 1/1024 正式版](https://github.com/ggssghatsys-beep/godox-low-power-firmware/tree/33644894be9f8fa674ebbbe186c3623281296408)的补丁源码，包含五卡口群拍、八槽预设、16 组和佳能单灯手动功率回写修复。此版修复群拍开启时 Go 未同步，以及异常新增组记录导致整套预设无法调用的问题。构建时使用自行下载的 [神牛 iT32 V1.18 原厂镜像](https://godox.com/product-e/iT32-X5.html)。

## 复现正式版

使用 Python 3.12，从仓库根目录运行。输入可为原厂 ZIP 或 BIN，输出写入新的文件路径。

```sh
python -m pip install capstone==5.0.9 keystone-engine==0.9.2
python devices/it32/stable_release/build_stable.py --input /path/to/Godox_iT32_V1.18.zip --output /path/to/iT32_V1.18.bin
```

构建器核对原厂镜像的 SHA-256、X5 子镜像和正式版输出的 SHA-256。正式版的输出校验值如下。

```text
9d4f97d13b800c192f454c015ce9a79692b96384ba0a464fdb7ec8d98f4d6fd8
```

## 与工坊抗重放版本的接入状态

工坊在这个稳定基线上应用自己的 KEY、抗重放和 X5 子固件补丁。本次同步更新了工坊生成器内使用的基线增量。单独运行上面的构建命令可复现独立发布的 1/1024 版本。

## 正式版离线检查

独立版重建文件与已发布文件逐字节匹配。五卡口仿真覆盖群拍开关两种状态下的预设调用和旧存档读取，另通过佳能和尼康的触屏调用仿真。贡献者已实机确认独立版修复。

工坊生成器在抗重放开启和关闭时均通过构建与产物验证。本次基线更新与原工坊补丁的写入位置互不重叠。工坊组合版的实际无线联动仍待实机确认。
