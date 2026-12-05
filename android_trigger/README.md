# 神牛 X3 / X3 Pro 悬浮引闪器（Android）

配合手机**原厂相机专业模式（Pro Mode）**使用的轻量级悬浮窗引闪 App，同时兼容：
- **Godox X3 全系（C/S/N/F/O/L）**：通过 **Type-C USB OTG** 有线直连（需刷入本仓库 `keypatch/x3_usb_trigger.py` 生成的固件补丁，100% 保留 G3 升级且可与私有密钥补丁 0 冲突叠加）。
- **Godox X3 Pro 全系（C/S/N/F/O）**：通过 **BLE 蓝牙**无线直连（原厂固件直接支持，利用 `0xFFF1` 触发 `PA1` 硬件中断极速引闪，`0xFEC7` 下发 `0xF0 A0/A1` 参数）。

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

## 2. 编译安装 Android APK

1. 用 **Android Studio** 打开 `android_trigger/` 目录（需要 JDK 17+ 与 Android SDK 34）。
2. 连接 Android 手机并点击 **Run**，或命令行执行：
   ```powershell
   ./gradlew assembleDebug
   ```
3. 安装生成的 `app/build/outputs/apk/debug/app-debug.apk`。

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
