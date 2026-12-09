# X3-S（Godox X3 S 引闪器）

Godox **X3-S** TTL 引闪器（Sony 热靴版，与 **X3-C** 同属 X3 平台）的固件逆向档案与
「私有密钥」补丁说明。

> ⚠️ 固件二进制不随仓库分发（`.gitignore` 已忽略 `*.bin`）；请从官方渠道获取后放入
> `devices/x3s/firmware/`。仅对本人合法拥有的设备做互操作研究，见根目录 `DISCLAIMER.md`。

## 机型与固件

| 项目 | 值 |
|---|---|
| 设备 | Godox X3-S 无线引闪器（TTL，Sony） |
| 固件文件 | `devices/x3s/firmware/X3_S_v1.25_app.bin` |
| 版本 | v1.25 |
| 文件大小 | 1,012,268 字节 |
| SHA-256 | `3cd40ef3f91369d3147c538cf6745f9308d82e14ad94c9bad9c8f129e0753e4d` |
| MCU | Artery **AT32F435/437** 平台（与 X3-C 同族：向量表 SP=`0x200477C0`、Reset=`0x08004AF9`） |
| App 链接基址 | `0x08004800`（`file_offset = vaddr - 0x08004800`；前 18 KB 是厂商 bootloader，不在 bin 里） |
| 射频 | TI CC2500 兼容 2.4 GHz GFSK；同步字寄存器 `SYNC1/SYNC0 = CC2500 reg 4/5` |

## 补丁能力（默认 `touch_ui=True, led_mgr=True`：CH+ID 双区分 + 触屏/长按 + 主屏 KEY + 常亮灯 HYBRID + 1/1024~1.1/1）

1. **CH + ID 双区分同步字（`SYNC = KEY ^ eff_id`）**：`eff_id = 0`（当 `ID_OFF_FLAG_RAM(0x20000143) != 0` 即 `ID=OFF` 时）否则 `RAM[0x20000055] & 0x7F`（0..99）；KEY ON 双发第 1 帧、`[D5 00]` 提示音以及常亮灯控制帧均使用 **`KEY ^ eff_id`**（同密钥不同 ID 互不串扰），第 2 帧写 **`50024 // (eff_id + 1)`**，不占 CH/ID；
2. **触屏菜单开关与主屏顶部 `KEY` 金色徽章**：复用原厂「设置 → 引闪距离」改名 **`KEY模式 / KEY Mode`**（`KEY ON`/`KEY OFF`），并经 `topbar_hook_bw=0x0800E27A` / `topbar_update_pop=0x08038488` 在主屏顶部 `x=103` 原生显示 `36×22` 金色 `#FD9F0A` `KEY` 徽章（`font_16=0x08048880`，`KEY_BADGE_RAM=0x2000109C`），KEY ON 点亮 / KEY OFF 隐藏；
3. **掉电记忆与长按实时同步**：点击 `KEY ON`/`KEY OFF` 立即写入原生 Flash 设置区 `0x080F7800`（经 `0x08013A68`）掉电持久化；同时**长按拨轮 / M / C（PA9）≈1.5s** 联动翻转 `RAM_DIST (0x20000056)` 并置位 `0x20000134`，`100ms` UI 定时器同步刷新勾选框与主屏 `KEY` 徽章；
4. **满发射功率锁定**：旁路 `0x080128A0`（`0x46 → 0xFF`），关闭「0-30m 降功率」衰减，开启 `KEY ON` 仍恒定 `PATABLE[0x3E]=0xFF` 1-100m 满功率发射；
5. **机内常亮灯灯具管理 + HYBRID 闪光模式（`led_mgr=True`）**：注入 `0x080EF000`（2,028 B / 4 KiB），挂载在 Slot 13 / Page 14（`LED灯 / LED Lamp`），支持选组（`ALL/A-E`：`0x50`/`10..14`）、开关（`0x89/0x88` + `0xD3` + `0xD6=0`）、DIM（`0..100%`, `0xD1`）、CCT（`2800K..6500K`, `0xD8`）及 **Row 5 `闪灯:开/关 (Flash:ON/OFF)` HYBRID 闪光模式**：开启后空闲发 `0%` 并保存 `saved_dim`，`send_short` 捕获引闪（`0x09/0x19/0x1A/0x21`）发完闪光帧后自动发 `[A9 grp D1 saved_dim]` 恢复常亮灯目标亮度；
6. **完整 `1/1024 ~ 1/1 ~ 1.1/1` 全功率调节**：注入 `0x080F1000`（1,361 B / 4 KiB），`0x64=1/1024 (0.0)`、`0x00=1/1 (10.0)`、`0xFE=1.1/1 (10.1)`；覆盖 `power_step(0x0801A274)`（0.1EV 102 档 / 0.3EV 32 档双向严密保留 `1/1` 不跳档）、进度条/滑块、`format_power(0x0800779C)`/`multi_fmt(0x0800FF18)`、8 项 `Min.Power` 滚轮、`step_cb`、`boot_clamp` 跨重启保护与 ALL 组限制；
7. **可选兼容变体**：默认 **`49/49 PASS`（差异 4,557 B）**；`--opt led_mgr=false`（`_noled`，差异 2,465 B，39/39 PASS）；`--opt touch_ui=false`（`_notouch`，差异 4,235 B，38/38 PASS）；双关差异 2,143 B（28/28 PASS）；`fixed` 模式保持历史对照。

### 补丁点（全部原位，文件长度不变 1,012,268 B，默认 `touch_ui=True, led_mgr=True` 共 4,557 字节差异）

| # | 地址 | 内容 | 说明 |
|---|---|---|---|
| 1 | `0x0801184C` | `send_short` 入口 4 B → `B.W 0x080EE000` | 双发包装 + HYBRID 闪光恢复（`0x09/0x19/0x1A/0x21` + `0x88/0x89`） |
| 2 | `0x080117E8` | `send_property` 入口 4 B → `B.W 0x080EE0??` | 属性帧双发（含 `0xD1/0xD3/0xD6/0xD8`） |
| 3 | `0x080EE000` | 420 B 注入：双发包装（`KEY ^ eff_id` + `50024/(eff_id+1)`）与 HYBRID 恢复 | 空闲闪存（全 0xFF、无引用） |
| 4 | `0x0800CBD0` | 按键扫描入口 4 B → `B.W 0x080EE400` | 每主循环扫描一次 |
| 5 | `0x080EE400` | 374 B 注入：PA9 长按翻转 `RAM_DIST` + `KEY^eff_id` `[D5 00]` + 保存标志 | 空闲闪存 |
| 6 | `0x080117B4` | `dist_cb` 入口 4 B → `B.W 0x080EEC00` | 触摸点击回调钩子 |
| 7 | `0x080EEC00` | 260 B 注入：触屏切换 `RAM_DIST`、`KEY^eff_id` 发 `[D5 00]`、存 Flash | 空闲闪存 |
| 8 | `0x080128A0` | `46 21 → ff 21`（CC2500 PA `0x3E`） | 旁路 0-30m 衰减，锁定 0xFF 满功率 |
| 9 | `0x080ECB14`/`0x080ECBF4`/`0x080114F4`/`0x0801150C` | 界面文本原槽替换 | `KEY Mode` / `KEY模式` / `KEY ON` / `KEY OFF` |
| 10 | `0x08006F10` / `0x08014980` / `0x08015974` | 常亮灯 Page 14 / Slot 13 钩子 | 原生 LVGL 安全挂载，零越界 |
| 11 | `0x080EF000` | 2,028 B 注入：常亮灯灯具管理页 + `Flash:ON/OFF`（`0x200010A0`） | 空闲闪存（4 KiB） |
| 12 | `0x0800E27A` / `0x08038488` / `0x0800779C` / `0x0801A274` 等 18 处 | 主屏 `KEY` 徽章与 `1/1024~1/1~1.1/1` 功率钩子 | 原生顶部栏/滚轮/进度条/ALL组支持 |
| 13 | `0x080F1000` | 1,361 B 注入：主屏 `KEY` 徽章 + 全功率引擎（`0x2000109C`） | 空闲闪存（4 KiB） |

实现要点：

* 双发包装按「蹦床」方式重建被覆盖的 4 字节序言（`push` + `ldr r4,=0x40020414`）后再
  `B.W` 回原函数 +4 —— 原厂组帧/发送逻辑 **100% 保留**；
* 双发白名单与 X3-C 一致（`send_short` 的 `0x09/0x1A/0x21/0x29` + 全部 `send_property`），
  休眠/心跳等帧保持原厂单发，避免密钥帧让灯「滴滴」响；
* 第二帧同步字用 Cortex-M4 硬件 `UDIV` 现算，发完同步字停在普通值（= 原厂同 ID 状态）；
* 按键注入只检测 PA9（拨轮/M/C）长按；**不修改**原厂其它键的长按阈值（`cmp #0x28` /
  `cmp #0x1E` 保持原样），短按/其它键逻辑完全不动；
* 兼容旧触发条件：ID=99 且 ID-OFF 标志=0 时也按密钥模式双发（与 X3-C v3 相同）。

### 与 X3-C 的地址对应（同一套代码，分段平移）

| 函数 | X3-C | X3-S | 平移 |
|---|---|---|---|
| `set_sync` | `0x08014864` | `0x0801474C` | -0x118 |
| `set_channel` | `0x08014814` | `0x080146FC` | -0x118 |
| CC2500 `WriteReg` | `0x08023540` | `0x08023428` | -0x118 |
| `Strobe` / `delay` | `0x08023520` / `0x080232B6` | `0x08023408` / `0x0802319E` | -0x118 |
| 按键扫描 | `0x0800CC30` | `0x0800CBD0` | -0x60 |
| 读键 `gpio_read_key` | `0x08022EB4` | `0x08022D9C` | -0x118 |
| `send_short` | `0x080118B0` | `0x0801184C` | -0x64 |
| `send_property` | `0x0801184C` | `0x080117E8` | -0x64 |
| 低层发送（2B / 4B） | `0x0801712C` / `0x0801708C` | `0x08017014` / `0x08016F74` | -0x118 |
| CC2500 初始化表 | `0x080232BC` | `0x080231A4` | -0x118 |

`set_sync` 函数头 32 字节与 X3-C 对应函数**逐字节相同**；RAM 布局也相同
（ID=`0x20000055`、状态结构=`0x20000030`、界面状态=`0x200003E7` 等两边同址）。
`KEY_ON=0x20001080` 在 X3-S 全镜像无字面量引用；用 X3-C 的 Unicorn 整机模型加载
X3-S 原厂镜像实测：启动 BSS 清零只在 PC=0x08004A88 写一次 0，之后 30 万条指令内无其它写，
**是安全 RAM 字节**。

- 补丁模块：[`keypatch/devices/x3s.py`](../../keypatch/devices/x3s.py)（`apply` 默认 keybtn；
  `apply_fixed` 为 v1；`verify` 自动识别模式）
- 静态证据/复现：[`docs/01_静态证据与复现.md`](docs/01_静态证据与复现.md)
- 过程材料与验证日志：[`keypatch/dev/x3s/NOTES.md`](../../keypatch/dev/x3s/NOTES.md)

## 生成固件

```powershell
# 在仓库根目录执行；密钥必须与灯（AD100 / AD200 / V1C / V860III 等）一致
tools\python\python.exe keypatch\keypatch.py patch --device x3s --key 0xD798 --verify --container

# 或者用设备自己的构建脚本（同时产出 keybtn 默认版 + v1 fixed 历史版 + 容器备用件）
tools\python\python.exe keypatch\dev\x3s\keybtn_build.py
```

产物：

| 文件 | 内容 |
|---|---|
| `keypatch/out/X3_S_v1.25_app_keyD798.bin` | **默认成品**：触屏 `KEY模式` 开关（掉电记忆 + PA 满功率）+ 长按同步 + 双发 |
| `keypatch/out/X3S_v1.25_app_keyD798_container.bin` | G3 容器备用件（内嵌文件名含 `X3S`） |
| `keypatch/out/X3_S_v1.25_app_keyD798_fixed.bin` | v1 固定 KEY（历史/保守方案，无开关） |

## 使用方式

| 场景 | 操作 |
|---|---|
| 开密钥（触屏/长按） | **设置 → `KEY模式 (KEY Mode)` → 点击 `KEY ON`**，或 **长按拨轮/M/C ≈1.5s** → 嘀响 `[D5 00]` 进入密钥模式 |
| 关密钥（触屏/长按） | **点击 `KEY OFF`** 或 **再长按 ≈1.5s** → 静默恢复原厂单发模式 |
| 验证是否开启 | 界面勾选状态实时同步；密钥灯嘀响且双发闪，开启仍保持 CC2500 PA `0xFF` 1-100m 满功率 |
| 重启后 | **掉电永久记忆**（写入 Flash `0x080F7800`；若 `--opt touch_ui=false` 则为 RAM 版重启恢复关闭） |

**前提**：灯端也要刷同一把 KEY 的补丁并打开密钥开关（AD100「KEY」/ AD200「F8」/
V1C、V860III「LIGHT=ON」）。

## 验证（可复现，全部 PASS）

```powershell
tools\python\python.exe keypatch\selftest.py --key 0xD798 --test-options --strict
tools\python\python.exe keypatch\dev\x3s\keybtn_build.py      # 构建 + 模块 verify
tools\python\python.exe keypatch\dev\x3s\keybtn_runtime.py    # 整机模拟器端到端（BSS/按键/双发）
tools\python\python.exe keypatch\dev\x3s\boot_regression.py   # 原厂 vs 补丁启动回归（120 万条指令一致）
tools\python\python.exe keypatch\dev\x3s\analyze.py           # 静态地址映射/反汇编证据
```

* **模块 verify 49 项 PASS**（`noled` 39 项、`notouch` 38 项、`notouch+noled` 28 项 PASS）：入口跳转、注入区、差异范围、原厂长按阈值未改、
  原厂自证、KEY 关单发 / KEY 开双发 / **KEY^eff_id CH+ID 双区分矩阵(`0/1/5/37/99/OFF`)** / LED 开关与 `0x19` 双发 / 白名单外单发 / property 双发 / ID=99 兼容 / 长按切换与 `[D5 00]` `KEY^eff_id` 同步 /
  触屏点击 `KEY ON`/`KEY OFF` 提示音(`KEY^eff_id`)+SYNC+`save_wrap` / 非点击与忙碌屏蔽 / CC2500 PA `0x3E==0xFF` 实跑 /
  4 套字库（EN/CN/Big45/Font16）零缺字 / **常亮灯 Tile 13 + Page 14 + HYBRID 闪灯模式(`09/19/1A/21` 自动恢复 `saved_dim`) + 主屏顶部 `KEY` 徽章 + `1/1024~1/1~1.1/1` 双向不跳档全功率测试 PASS**；
* **整机模拟器（X3-C Unicorn 模型加载 X3-S）**：启动到 main（108,416 条指令）、
  真实按键扫描 + 注入手势、真实组帧函数 + 双发，全部 PASS；
* **启动回归**：原厂 vs 补丁各跑 120 万条指令，最终寄存器与最近 8192 条 PC 轨迹逐条一致；
* **未做**：X3-S 整机 UI 渲染验证（已由字库全覆盖与 Unicorn 回调验证替代，同平台 X3-C 已跑 `demo_x3.py` 启动）与实机刷写验证。

## 风险 / 未确认

1. **无实机验证**：刷写前请用官方 G3 工具确认能识别设备，保留原厂 bin 回滚。
2. **键位映射**沿用 X3-C 实机结论（PA9 = 拨轮/M/C；X3-S 按键扫描代码与 X3-C 逐字节相同）；
   若实机键位不符，改 `keypatch/devices/x3s.py` 的 `BTN0_PORT/BTN0_MASK` 重生成即可。
3. **长按阈值** 30 次扫描 ≈1.5s（与 X3-C 相同，主循环节奏未在 X3-S 实机标定）；
   手感不对改 `BTN_KEYBTN5_TICKS1` 一个常量。
4. **掉电持久化开关**：默认 `touch_ui=True` 复用原生 Flash 设置槽 `RAM_DIST (0x20000056)` 实现掉电记忆，并已旁路 CC2500 PA `0x46 → 0xFF`；原「引闪距离」降功率档位改为满功率 KEY 开关。
5. **双发白名单**沿用 X3-C（0x09/0x1A/0x21/0x29 + property）；若 X3-S 的 Sony 热靴
   触发命令不同，可能需要在白名单里补命令（静态证据见 `keypatch/dev/x3s/NOTES.md`）。
6. 硬件同步字不是密码学认证：SDR 抓包理论上可克隆。

## 复现命令

```powershell
tools\python\python.exe keypatch\keypatch.py list                    # 设备/固件 sha256 状态
tools\python\python.exe keypatch\keypatch.py info --device x3s       # 设备元数据
tools\python\python.exe keypatch\dev\x3s\analyze.py                  # 静态证据 -> analyze.log
tools\python\python.exe keypatch\dev\x3s\unicorn_sync_test.py        # v1 fixed 语义独立交叉验证
tools\python\python.exe keypatch\dev\x3s\keybtn_build.py             # keybtn/fixed 构建 + verify
tools\python\python.exe keypatch\dev\x3s\keybtn_runtime.py           # 整机模拟器端到端
tools\python\python.exe keypatch\dev\x3s\boot_regression.py          # 启动回归
```

## 目录说明

| 路径 | 内容 |
|---|---|
| `firmware/` | 原厂固件（`*.bin` 被 gitignore，仅本地存在） |
| `docs/` | 逆向证据与复现说明 |
| `../../keypatch/devices/x3s.py` | 补丁模块（apply / verify） |
| `../../keypatch/dev/x3s/` | 过程材料：静态证据、构建、整机运行时、启动回归、NOTES |
