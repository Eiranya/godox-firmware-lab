# iT32 V1.18 正式发布版复现基线

本目录收录 [ggssghatsys-beep 发布的 iT32 V1.18 1/1024 正式版](https://github.com/ggssghatsys-beep/godox-low-power-firmware/tree/72f79286e7c931afbe5b1679100b865cf004c0a2)的补丁源码，包含五卡口群拍、八槽预设、16 组和佳能单灯手动功率回写修复。构建时使用自行下载的 [神牛 iT32 V1.18 原厂镜像](https://godox.com/product-e/iT32-X5.html)。

## 复现正式版

使用 Python 3.12，从仓库根目录运行。输入可为原厂 ZIP 或 BIN，输出写入新的文件路径。

```sh
python -m pip install capstone==5.0.9 keystone-engine==0.9.2
python devices/it32/stable_release/build_stable.py --input /path/to/Godox_iT32_V1.18.zip --output /path/to/iT32_V1.18.bin
```

构建器核对原厂镜像的 SHA-256、X5 子镜像和正式版输出的 SHA-256。正式版的输出校验值如下。

```text
5503edccafba9d693cc2dc27cb1be771d48074983e91cf1d6d6a90c5a740fa00
```

## 与工坊抗重放版本的接入状态

这是移植基线。工坊的 `it32` 补丁入口和 Studio 继续使用各自现有的生成逻辑，AR 联调待完成。

两套构建使用同一个 V1.18 原厂镜像。在工坊提交 `c8461b6` 上对照输出，容器校验尾段之前有 3,094 个位置被两套补丁改成了不同的字节。关闭工坊侧的低功率、满放、徽标及触控选项后，保留 AR 的构建仍有 2,024 个此类位置，包括公共补丁代码区。后续需要重排代码区、核对共享入口，再分别验证 AR 开启后的接收、主控发射、组别、M 档低功率和预设回写。

## 正式版离线检查

重建文件与已发布文件逐字节匹配。Unicorn 通过了 606 组手动功率步进输入、两个输出定时入口、正式版功率范围内的设置保存恢复，以及 N、S、O、F、L 的触控回归。现有触控夹具在佳能卡口 ID 1 的 Gr 页面得到 4 行，未达到测试期望的 16 行，需要核对夹具的页面初始化，并用实机确认佳能路径。
