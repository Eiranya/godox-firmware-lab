# 神牛 X3 / X3 Pro 悬浮引闪器 & 幻梦 AI 修图（Android · v2.1.0）

配合手机**原厂相机专业模式（Pro Mode）**使用的原生 Kotlin 悬浮窗引闪 + 端侧 AI 修图 App，无任何 WebView / H5 依赖，直接安装即可使用：

- **Godox X3 全系（C/S/N/F/O/L）**：通过 **Type-C USB OTG** 有线直连（需刷入本仓库 `keypatch/x3_usb_trigger.py` 生成的固件补丁，亚毫秒级触发，100% 保留 G3 升级且可与私有密钥补丁 0 冲突叠加）。
- **Godox X3 Pro 全系（C/S/N/F/O）**：通过 **BLE 蓝牙**无线直连（原厂固件直接支持，利用 `0xFFF1` 触发 `PA1` 硬件中断极速引闪，`0xFEC7` 下发 `0xF0 A0/A1` 分组功率与造型灯参数）。
- **幻梦 AI 修图（100% 原生 Kotlin UI）**：内置原生修图工作流，支持 **GRS 云端（国内直连 / 海外站）** 与 **New API** 双渠道、4 槽参考图输入、预设模板、历史记录与本地画廊；API Key 仅保存在本机 `SharedPreferences`，不上传任何第三方服务器。

> [!TIP]
> **直接下载安装包**：仓库已附带最新调试版 APK：[`out/GodoxX3FloatingTrigger-debug.apk`](out/GodoxX3FloatingTrigger-debug.apk)（Android 8.0+ / API 26+，可直接传到手机安装）。

---

## 1. 为 X3 生成并刷入 Type-C USB 引闪补丁（X3 Pro 可跳过此步）

在仓库根目录执行：

```powershell
# 生成全 6 型号（C/S/N/F/O/L）独立 USB 引闪固件
tools\python\python.exe keypatch\x3_usb_trigger.py --model all

# 若需与已有 keypatch 私有密钥固件叠加（0 字节冲突）：
tools\python\python.exe keypatch\x3_usb_trigger.py --model x3c --input <已打keypatch的固件.bin>

# 离线 Unicorn 2.1.4 全系机器码验证（55/55 PASS）
tools\python\python.exe keypatch\verify_x3_usb_trigger.py
```

产物位于 `keypatch/out/usb_trigger/`，使用神牛官方 **G3** 刷入即可。

---

## 2. 从源码自行编译 APK

需要 **JDK 17 / 21** 与 **Android SDK 34**（`compileSdk = 34`）：

1. 用 **Android Studio** 打开 `android_trigger/` 目录并点击 **Run**；
2. 或在命令行执行：
   ```powershell
   ./gradlew assembleDebug
   ```
   > Windows 若仓库位于含中文路径下，建议将 `android_trigger/` 复制到纯英文临时目录再运行 Gradle，可避免 AAPT2 路径编码报错。
3. 产物位于 `app/build/outputs/apk/debug/app-debug.apk`。

---

## 3. 原厂相机专业模式使用与同步校准

1. **连接设备**：
   - **X3**：用双头 Type-C（支持 OTG 数据）线连接手机与开机状态的 X3，App 自动弹窗请求 USB 权限，点允许即可。
   - **X3 Pro**：打开 X3 Pro 蓝牙，在 App 中选择 **X3 Pro BLE**，填写 6 位蓝牙密码（出厂默认 `000000`），点「连接引闪器」。
2. **授予权限**：在 App 中依次开启「悬浮窗权限」和「无障碍快门联动服务」，然后点「启动悬浮窗并打开原厂相机」。
3. **原厂相机专业模式关键参数（避开电子卷帘快门黑边）**：
   - **快门速度（S）**：设为 **`1/15s ~ 1/30s`**（确保 CMOS 存在全画幅同时曝光窗口）。
   - **对焦（AF/MF）**：切换为 **MF（手动对焦）** 或锁定对焦（AF-L），避免每次拍照重新对焦引起延迟波动。
   - **ISO / 白平衡**：锁定低 ISO（50~100）和固定色温（5500K），由闪光灯凝固主体。
4. **标定快门与微调延迟 `Δt`**：
   - 点悬浮窗右上角 `⚙` → `🎯 标定原厂相机快门位置`，把红圈拖到原厂相机快门按钮上点「锁定快门」。
   - 按悬浮窗 **`⚡ 闪光快门`** 试拍：若画面偏暗或出现黑带，按 `-5 / +5 / -1 / +1` 微调 `Δt`（一般手机在 `40ms ~ 120ms` 之间），直到全画幅均匀吃满闪光（参数自动永久保存）。

---

## 4. 幻梦 AI 修图配置说明

1. 进入 App 底部 **「AI 修图」→「设置」**。
2. 按你手头的 API Key 来源填写对应渠道：
   - **GRS 云端**：填写 GRSAI 官网（`grsai.dakka.com.cn` 国内站 / `grsaiapi.com` 海外站）签发的 API Key，可点「查积分」即时校验 Key 有效性与剩余积分；
   - **New API**：填写任意 OpenAI 兼容中转站 / 自建 New API 的 Base URL 与 API Key，可一键拉取可用模型列表。
3. 切回「生成」页选择对应平台与模型，导入照片即可一键修图。
