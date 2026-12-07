# macOS 使用指南（godox-firmware-lab）

> 目标平台：macOS 11+（Apple Silicon / Intel 均可，实测机为 macOS arm64 + Python 3.13）。
> 本文只讲 **macOS 特有的东西**。补丁原理、设备支持矩阵、密钥/抗重放设计请看
> 仓库根 [`README.md`](../README.md) 与 [`keypatch/README.md`](../keypatch/README.md)。

---

## 0. 一分钟上手

| 想做什么 | 命令 |
|---|---|
| 图形界面（推荐） | Finder 里**双击**根目录的 `启动神牛密钥工坊.command` |
| 命令行起服务 | `bash scripts/start_studio.sh` |
| 只准备环境（可重复执行） | `bash scripts/setup.sh` |
| 起 X3-C 固件模拟机 | `bash scripts/start_x3_sim.sh` / `bash scripts/stop_x3_sim.sh` |
| 列设备 / 探测 / 刷固件 | `tools/macflash/cli.py` 见 §4 |

> X3-C 模拟机需要 `devices/x3c/firmware/X3_C_v1.38_app.bin`（原厂镜像，`.gitignore` 忽略）。
> 缺这个文件时 `start_x3_sim.sh` 会立刻给出提示并退出，不会干等 60 秒。

`启动神牛密钥工坊.command` 首次运行会自动：创建 `.venv` → `pip install -r requirements.txt`
→（尽力）`pip install hidapi` → 在 `18780–18799` 里挑第一个空闲端口
→ 启动 `studio/server.py --host 127.0.0.1 --port <port> --open`。

> 首次双击若被 Gatekeeper 拦下：在「系统设置 → 隐私与安全性」里点「仍要打开」，
> 或直接改用 `bash scripts/start_studio.sh`（不经过 App 校验）。
> 若提示没有执行权限：`chmod +x 启动神牛密钥工坊.command scripts/*.sh`。

端口被占用时会自动跳到下一个（`18781`、`18782`…）；想固定端口：

```bash
PORT=18900 bash scripts/start_studio.sh   # 或 PORT=18900 ./启动神牛密钥工坊.command（同支持）
```

---

## 1. 和 Windows 侧的对应关系

| Windows | macOS | 说明 |
|---|---|---|
| 双击 `启动神牛密钥工坊.bat` | 双击 `启动神牛密钥工坊.command` | 都会建/复用运行时、探空闲端口、开浏览器 |
| `tools\setup.ps1 -UseSystem` | `bash scripts/setup.sh` | 都是「用系统 Python + 仓库内 `.venv`」，可重复执行 |
| `scripts\start_studio.bat` | `bash scripts/start_studio.sh` | 端口探测逻辑一致（`18780–18799`），不再用 `netstat` |
| `scripts\start_x3_sim.bat`（→ `.ps1`） | `bash scripts/start_x3_sim.sh` | 端口 `18765`，已在运行且 `/api/health` 正常则复用 |
| `scripts\stop_x3_sim.bat`（→ `.ps1`） | `bash scripts/stop_x3_sim.sh` | **只**结束能确认是本项目 `web_server.py` 的进程（首选 `lsof` + `ps` 校验 cmdline；另有**无条件生效**的双确认兜底：监听 `18765` 且 `/api/health` 自报 `service=X3C-Sim`），绝不 `pkill python` |
| 官方 **Godox G3 / V2.0 升级软件** | `tools/macflash/` | 见 §4；协议与 G3 一致，但 ACK 语义未经实机验证 |
| Windows 自带 `tar`/7-Zip/WinRAR | `tar`（bsdtar）/`unar`/`unrar` | `.rar` 固件源需要额外装解压器，见 §3 |

`stop_x3_sim.sh` 的兜底**不依赖 `ps` 是否可用**（无条件生效）：只要该 PID 正在监听 `18765`
**且** `/api/health` 返回 `"service": "X3C-Sim"` 两个条件同时成立，就判定为本项目后端；
缺任一条即跳过不杀。`ps` 可用时会优先用 cmdline 判断（命中则连 health 都不需要）。

**没改动的部分**：所有 `.bat` / `.ps1` / Windows 分支一行未改；macOS 支持是**新增文件**，
外加三处不影响 Windows 行为的最小修补（`studio/fw_fetcher.py` 追加 macOS 解压器候选、
**且仅在 `darwin` 上**把 `unar`/`unrar`/`7z` 提到 bsdtar 之前；`studio/tests/test_ui.mjs` 的浏览器路径按平台选择；
`.gitattributes` 给 `*.sh`/`*.command` 锁定 LF）。

---

## 2. 在 macOS 上跑基线与测试

解释器一律用仓库内 `.venv`：

```bash
.venv/bin/python keypatch/keypatch.py list                 # 看设备清单，x3s 应显示 sha256 OK
.venv/bin/python keypatch/antireplay.py                    # 抗重放离线验证，应全 PASS
.venv/bin/python studio/tests/test_api.py                  # 应 Ran 16 tests / OK（skip 数见下）
.venv/bin/python keypatch/keypatch.py patch --device x3s --key 0xD798 --verify
```

`test_api.py` 的 skip 数**只取决于** `devices/*/firmware/` 里已放置的原厂固件数量
（缺固件的生成类用例会被 `skipTest`）：实测 **无固件 → `skipped=7`；2 份（`ad100pro` / `x3s`）→ `skipped=2`；
3 份（再加 `x3c`）→ `skipped=1`**。`Ran 16 tests` 与 `OK` 结论不变，skip 数变化与平台无关。

`selftest --strict` 会对「缺原厂固件」的设备报 FAIL——这是**缺固件**，不是平台问题；
按需把官方 `.bin` 放进 `devices/<设备>/firmware/` 即可（该目录被 `.gitignore` 忽略）。

UI 回归（可选，需要本机有 Chrome / Edge / Chromium）：

```bash
node studio/tests/test_ui.mjs --url http://127.0.0.1:18780/
# 或显式指定浏览器
EDGE_PATH="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" node studio/tests/test_ui.mjs --url ...
```

**结果：已在 macOS arm64 跑通 17/17**（浏览器自动识别为 `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`）。
若你运行在**受限沙箱**（例如 AI Agent 的工具沙箱）里，headless Chrome 自带沙箱会让渲染进程崩溃并表现为
`CDP timeout: Page.enable` / `Inspector.targetCrashed` —— 这时给 Chrome 加 `--no-sandbox` 即可通过
（本机验证就是这样跑通的）。这是**环境限制，不是适配缺陷**；普通用户在自己终端里不需要任何额外参数。

---

## 3. `.rar` 固件：macOS 默认解不了

官方固件源里有约 **73/243** 是 `.rar`（`.zip` 的直接用内置 zipfile）。mac 默认没有 rar 解压器，
点击「拉取官方固件」时会提示安装方法：

```bash
brew install unar            # 推荐：unar 支持 RAR4/RAR5，不需要 macFUSE
# 备选（只支持 RAR4 部分特性）：brew install unrar
```

> 别装 `macFUSE`：unar 用不到它，而 Apple Silicon 上装 macFUSE 要装内核扩展、重启并降低启动安全等级，是完全不必要的风险。

装完后服务端会按候选列表依次尝试（macOS 上 `unar` 优先，其次 `7z`/`unrar`，最后才是 bsdtar）：
`unar` → `7z` → `unrar` → `tar`（bsdtar，只能解部分 RAR）。
**X3-S 的官方包是 `.zip`**，不装 `unar` 也能正常拉取。

---

## 4. macOS 原生刷写器 `tools/macflash/`

用 Python + hidapi 直接与设备的 IAP 接口（HID **0483:572B**）对话，不依赖 Windows 的 G3。
协议实现依据 [`keypatch/dev/g3/FINDINGS.md`](../keypatch/dev/g3/FINDINGS.md) §4 / §8：
65 字节 report（`AA 55 cmd payload BE32(sum)`）、1024 B/块、16×64 B 数据包、每块 32 位累加和。

### 4.1 三步刷机

```bash
# 0) 依赖（一次性；setup.sh 已尽力安装）
.venv/bin/python -m pip install hidapi

# 1) 列设备（只读）：把设备插上并进入升级模式
.venv/bin/python tools/macflash/cli.py --list

# 2) 探测（只读）：枚举 + 0xA0 握手 ×2 + 读回包，判定 legacy / V2.0 并 dump device ID
.venv/bin/python tools/macflash/cli.py --probe

# 3) 真刷：先空跑看帧序列，再确认刷写
.venv/bin/python tools/macflash/cli.py --dry-run devices/x3s/firmware/X3_S_v1.25_app.bin
.venv/bin/python tools/macflash/cli.py --flash   devices/x3s/firmware/X3_S_v1.25_app.bin --yes-i-understand
```

`--probe` 的结论决定文件形态：

| `--probe` 回包 | 设备类型 | 该刷什么 |
|---|---|---|
| 收到 `AA 55 A1` | V2.0（A1）设备 | **容器格式**（payload + MD5 + 文件名含 device ID + magic）；`--mode v2`（`--mode auto` 会按容器自动选） |
| 没有 `A1` | legacy（旧协议） | **裸 .bin**（原位补丁即可，长度不变）；`--mode legacy` |

`AA 55 A1` 的 payload 前 32 字节（NUL 之前）就是设备 ID 字符串，**区分大小写**，
容器内嵌文件名必须包含它，否则 G3/本工具都会被判「选择的固件与设备不匹配」。
这就是为什么 `--probe` 必须是刷机流程的第一步。

常用参数：

```bash
--ack-policy {any,tolerant,strict}   # 默认 tolerant；见 §4.3
--mode {auto,legacy,v2}              # 块头格式：0x04 legacy / 0x08 V2.0
--trace                              # 打印每个收/发帧与重试
--timeout-ms 5000                    # 单次 ACK 超时（与 G3 的 5000 tick 对齐）
```

其它子命令/工具：

- `python tools/macflash/cli.py --list`：无设备时会给出排查清单（升级模式 / G3 占用接口 / 数据线）。
- `tools/macflash/container.py`：`build_container(payload, name)` / `is_container(data)`，需要打包容器时可直接调用
  （仓库另有审计用的 `keypatch/dev/g3/make_container.py`，两者逻辑一致但互不依赖）。
- `--dry-run` 会打印：块数、每块 sum 与块头 payload、总帧数、是否容器、header cmd。

### 4.2 安全边界（代码里也是硬约束）

1. **`--probe` 只读**：只发 `0xA0` 握手，绝不发 `0x00`（启动）/`0x02`（擦除）/`0x04`/`0x08`（写块）。
2. **`--flash` 缺 `--yes-i-understand` 直接拒绝**：打印救砖指引、退出码 `2`，且**不会打开设备、
   不会发出任何 USB 包**（拒绝发生在 `transport.open()` 之前）。
3. **`--dry-run` 完全不碰 USB**：只做本地分块与求和。
4. 刷前校验：文件存在、非空、若为容器则 MD5 必须正确。

退出码：`0` 成功 / `1` 用法或文件校验失败 / `2` 拒绝刷写 / `3` hidapi 不可用或找不到设备 / `4` 刷写失败。

### 4.3 ACK 语义：**推断，不是实证**

G3（`Godox V2.0.exe`）的 HID 读回调 `0x4072b0` **没有被反编译**。因此
「任何非 `A1` 回包都置 ack 标志」「每块 ack 用 `this+0xc2`」这些都是**静态审计推断**，
没有经过真机抓包 / 逻辑分析仪验证。本工具因此提供三档策略（都带超时重发，最多 3 次）：

| 策略 | 判定 | 适用 |
|---|---|---|
| `any` | 任何 `AA 55` 回包都算 ack（校验和不对只告警） | 设备回包格式与预期不同时 |
| `tolerant`（默认） | 任何**校验和正确**的 `AA 55` 回包都算 ack | 最贴近静态推断 |
| `strict` | 还要求回包 `cmd == 发出 cmd \| 0x01`（并接受块级 `0xC2`） | 想严格验证回包时（可能卡住） |

若真机上 `tolerant` 仍超时，请用 `--trace` 贴出收发帧再决策，不要盲改协议。

---

## 5. 风险与救砖（**必读**）

**风险**

1. **擦除后中断 = 变砖风险**。`cmd 0x02` 被设备接受后 Flash 即被清空；写入过程中拔线、断电、
   USB 抖动都可能导致设备无法启动。刷写时不要碰线、不要合盖、不要切换电源。
2. **设备端可能自校验**。G3 协议**不传输**任何整镜像 CRC/签名，所以补丁不会被 G3 拒绝；
   但设备 bootloader 若自带镜像校验（镜像内 CRC/签名），可能出现「刷入成功但不开机」。
   这是本项目真正的风险点，**不在 G3 侧**。
3. **A1 设备刷裸 bin 会被拒**（错误信息「选择的固件与设备不匹配」，G3 错误码 10）。
   按 §4.1 用容器重刷即可，写块尚未开始，此时设备是安全的。
4. 本文档与刷写器**没有在真机上验证过**（本机无 0483:572B 设备）。首次上机请用**你自己设备的
   原厂固件**先跑一遍 `--probe` + `--dry-run`，确认回包形态和块数正确后再考虑写入。

**救砖（刷入后不开机）**

1. **先不要反复上电**。断开电源，按机型说明进入升级模式：
   通常是**按住机身侧面拨轮 / 对应按键再上电**（X3 系列为侧面拨轮），让设备停在 bootloader。
2. 用**官方 Godox G3（V2.0）升级软件**（Windows，或跑在虚拟机里）连接设备。
   只要它还能枚举到 `0483:572B`，就能刷回原厂 `.bin`：
   「打开文件」→ 选 `devices/<设备>/firmware/` 里的原厂固件 → 「更新」。
3. 若官方工具也识别不到：检查 USB 线/接口，换机器再试；仍不行则考虑
   **SWD / ST-Link 直刷**（需拆机、找焊盘、可能要做读保护解锁，见
   [`keypatch/dev/g3/FINDINGS.md`](../keypatch/dev/g3/FINDINGS.md) §8）。这一步风险明显更高。
4. 刷回原厂后如果仍异常，尝试重新进升级模式再刷一次（部分机型首次擦除后需要重新上电进入 BL）。

**永远先备份**：`devices/<设备>/firmware/` 里的原始 `.bin` 就是你的回滚保险；该目录已被 `.gitignore`
忽略，请自己另外存一份。

---

## 6. 已实测 / 未实测（诚实清单）

**在 macOS arm64 上实测通过**（详见仓库提交说明里的自检输出）：

- `启动神牛密钥工坊.command` / `scripts/*.sh` 语法（`bash -n`）与 `start_studio.sh` 实际起服务 + `/api/health`；
- 基线：`keypatch.py list`、`antireplay.py`、`studio/tests/test_api.py`（`Ran 16 tests` + `OK`；
  skip 数只随 `devices/*/firmware/` 里已放的原厂固件数量变化：无固件 `skipped=7`、2 份 `skipped=2`、3 份 `skipped=1`）、
  `patch --device x3s --key 0xD798 --verify`（输出长度不变）；
- `tools/macflash/cli.py --help` / `--list`（无设备时优雅提示）/ `--dry-run`（989 块、判定 raw）；
- `--flash` 缺 `--yes-i-understand` 时非 0 退出且零 USB 写入；
- `studio/tests/test_ui.mjs`：17/17 通过（macOS 自动识别 Chrome；受限沙箱内需 `--no-sandbox`，见 §2）；
- `scripts/start_x3_sim.sh` / `stop_x3_sim.sh` 的复用、秒退 fail-fast、stop 双向不误杀（用假后端验证）；
- **mock 设备全写入路径**（协议状态机，语义按静态审计推断回包）：happy-path 完整 989 块 / 16,818 帧
  与 `--dry-run` 帧数逐一对应；永不应答按重试预算抛 `AckTimeout`；坏校验和帧被 tolerant 忽略后成功；
  strict 偏紧行为与本文档标注一致；
- **`.rar` 真解压**（libarchive 官方 rar4 v2.0 + rar5 v5 样本）：本机自带 bsdtar 解压成功，
  `_extract_with_external` 端到端返回 `tar` 且文件正确落盘；
- **`启动神牛密钥工坊.command` 首次安装分支**：干净 clone 首跑——`.venv` 自动创建、依赖装齐、
  服务起、浏览器打开并加载 UI；`PORT=<端口>` 环境变量覆盖实测生效（与 `start_studio.sh` 一致）。

**未实测（因为没有真机）**：

- 真实设备上的 `--probe` 回包形态、设备类型判定、device ID 字符串；
- **真机**完整写入路径（握手 / 启动 / 擦除 / 逐块 ACK / 刷完开机）——上面的 mock 全写入路径
  验证的是状态机/重试/容错逻辑，但 **ACK 语义本身仍是静态审计推断**（G3 读回调未反编译），
  最终兼容性只有插真机才能闭环；
- 偏门 RAR 变体（加密 / solid / 特殊压缩）——基础 rar4/rar5 已实解，`unar` 仍是最稳推荐；
- 部分固件源里 73/243 是 `.rar`：sha256 扫描安全网保证「解不全 = 明确失败」，
  但完整流水线（官网下载 → `.rar` → 校验落盘）未端到端跑过。

这些点在你有真机 / 完整 `.rar` 固件源时请依次验证，并把 `--trace` 的输出保存下来。

## 附：验收基线（macOS arm64 实测，基于上游 3b503df）

| 检查 | 实测结果 |
|---|---|
| `python3 keypatch/keypatch.py list` | 全系设备在列（`x3s` / `x3c` 含模拟机入口） |
| `python3 studio/tests/test_api.py` | `Ran 17 tests` / `OK`（skip 数只随已放置的原厂固件数量变化） |
| `python3 keypatch/antireplay.py` | `[PASS] ... 全部通过!` |
| `python3 keypatch/selftest.py --key 0xD798` | 在位设备全部 PASS，其余 SKIP（固件未放置） |
| `patch --device x3s --key 0xD798 --verify` | 输出长度不变 `1,012,268 B`，verify 全 PASS |
| 协议层对拍（`keypatch/dev/g3/` 参考实现） | 84 组控制帧逐字节一致；X3-S 989 块 legacy payload/sum/cmd 逐值一致；容器打包逐字节一致且自解 MD5 通过 |
| `studio/tests/test_ui.mjs` | 17/17（受限沙箱 CI/root 需 `E2E_NO_SANDBOX=1`） |
| `scripts/start_x3_sim.sh` / `stop_x3_sim.sh` | 一键启动 rc=0（缺 `.venv` 自动 setup）、停止优雅不误杀 |
| `tools/macflash/cli.py --list / --probe` | 无设备时优雅提示退出；`--flash` 缺 `--yes-i-understand` 时 `exit=2` 且零设备访问 |
| 语法层 | `py_compile` / `bash -n` / `node --check` 全过；`*.sh` `*.command` 全 LF |
