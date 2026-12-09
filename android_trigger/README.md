# OpenFlash 悬浮引闪（适配 X3 / X2T / XProII / X3 Pro） & Aurora 常亮灯协同（Android · v3.0.0）

纯原生 Kotlin Android 应用（无 WebView / H5 依赖），直接融合 **引闪器控制 + 四品牌 BLE 常亮灯协同 + 16 步灯光编程 + 相机悬浮窗 + 幻梦 AI 修图**：

- **X3 / X2T / XProII 全系（共 22 款，Type-C USB OTG 直连）**：统一 Type-C USB 2.0 FS HID 协议（`VID 0x0483 / PID 0x572B`，配合 `keypatch/x3_usb_trigger.py`、`keypatch/trigger_usb_trigger` / `keypatch/trigger_usb_hid.py` 或 `studio` 生成的一体化固件）：
  - **手机 → 引闪器（X3 × 6 / X2T × 10 / XProII × 6）**：亚毫秒级触发引闪、调 A–F / 0–9 组功率与色温、开关造型灯、切 CH/ID、0x05 → 0x85 v2 握手；
  - **X3 → 手机（反向协同）**：X3 物理机身屏幕/拨轮调参及相机热靴快门经 EP1 IN 毫秒级反推手机，实时联动对应组别的蓝牙常亮灯同步调参或爆闪；全部型号关机 G3 刷机 100% 保留。
- **X3 Pro 全系（C/S/N/F/O）**：原生 BLE 双向直连（`0xFFF1` 触发硬件 `PA1` 极速引闪、`0xFEC7` 下发 `0xF0 A0/A1` 参数、`0xFEC8` 订阅 `0xF0 0xBB / 0xB8 / 0xA1` 机身状态回传），同时 BLE 扫描支持 `X2T / XProII` 广播名识别。
- **四品牌原生 BLE 常亮灯中控（Aurora Studio 极简无 Emoji SVG 界面）**：
  - **神牛 Godox BLE Mesh**：完整 SIG Mesh AES-CCM 加密 Proxy `0x1828`（支持 V3 `0xF7` 硬件单次触发闪光）；
  - **智云 Zhiyun ZYBL**：`0xFEE9` 免配对明文直连（PL103 G60 / X100 / M20C 自动识别 Profile）；
  - **斯丹德 Sidande**：SIS `0xA002`（5B/LCP 13B，已修复 `hue=256` 边界 Bug）与旧协议 Nor_Photo `6E400001`；
  - **爱图仕 / Amaran Telink BLE SIG Mesh（含 Pano 60c 等全系）**：`0x1828/0x2ADD/0x2ADE` 加密 Proxy + Telink 4-byte MIC Whitelist 握手 + Beacon IV Index 自动同步，支持 `2300–10000K` CCT/G-M、HSI 全彩与 `0x8F` 单包爆闪脉冲（在灯具设置中填入所属 Mesh 网络的 NetKey / AppKey / 节点地址或群组 `C000` 即可直连控制）；
  - 支持将多盏灯**固定绑定至引闪器 Group A–F**，独立切换 **常亮 / 闪光 / 协同** 策略，内置 **16 步灯光编程时间轴**（含 4 套影棚预设与快门步进触发）。

> [!TIP]
> **从神牛密钥工坊（`studio`）一站式下载**：启动 `启动神牛密钥工坊.bat` 后，点击页面右上角 **「手机协同 App · X3 固件」** 即可一键下载最新版 APK（[`out/GodoxX3FloatingTrigger-debug.apk`](out/GodoxX3FloatingTrigger-debug.apk)）以及 X3 全系双向固件。

---

## 1. 为 X3 生成并刷入双向 USB HID 协同固件

方式一（推荐）：在 **神牛密钥工坊（`studio`）** 勾选你的 X3 型号（`usb_trigger` 默认启用），直接生成「私有密钥 + 抗重放 + 16 组 + Type-C 双向 USB 协同」合体固件，用神牛官方 **G3** 刷入。

方式二（纯原厂加双向 USB 协同）：在 `studio` 顶栏弹窗直接下载对应型号 `*_usb_trigger.bin`，或命令行执行：

```powershell
tools\python\python.exe keypatch\x3_usb_trigger.py --model all
tools\python\python.exe keypatch\verify_x3_usb_trigger.py
```

---

## 2. 离线编译 APK 与跑通单元测试

需要 **JDK 21** 与 **Android SDK 34**（`compileSdk = 34`）：

```powershell
# Windows 仓库位于中文路径下时，复制到纯英文临时目录再跑 Gradle：
./gradlew testDebugUnitTest assembleDebug
```
