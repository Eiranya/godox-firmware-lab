# 04 · 同步字逆向与三态分发（原 04 sync_fn + 05 callsites + 19 sync1_site 合并）

> 阅读顺序：§1 原厂函数本体 → §2 调用点 → §3 RF1 补齐 → §4 动态验证。补丁点常量见 `keypatch/devices/ad100proii.py` 的 `PATCH_SITES` / `SYNC_CALL_SITES`。

## 第一部分 · sync_writer 函数逆向（原 04 号）


> 对应 `keypatch/devices/ad100proii.py`。固件 sha256 `5dd2dd43…`，基址 `0x0800C000`。

### 1. 函数本体

| 项 | 值 |
|---|---|
| 入口 | `0x08016BB4`（`push {r4,r5,r6,lr}`） |
| 末尾 | `0x08016C04`（`movs r0,#0x34` + `b.w 0x0801FE5C` 尾调用） |
| 下界 | 下一个函数 `0x08016C0C`，中间 2 B 对齐填充 |
| 参数 | `r0 = ID`（函数内 `mov r6, r0`） |
| 机器码（前 32 B） | `70 b5 06 46 4c f2 68 34 36 20 09 f0 4d f9 33 20 09 f0 4a f9 4f f4 7a 75 28 46 08 f0 81 ff 76 1c b4 fb f6 f4` |

### 2. 调用链

```
sync_writer(0x08016BB4)
├─ strobe(0x0801FE5C)   cmd=0x36 (SIDLE)
├─ strobe(0x0801FE5C)   cmd=0x33 (SCAL)
├─ delay (0x0801FAD4)   n=0x3E8
├─ write_reg(0x0801FD7E) reg=4 ← sync>>8     (SYNC1)
├─ write_reg(0x0801FD7E) reg=5 ← sync&0xFF   (SYNC0)
├─ delay (0x0801FAD4)   n=0x14
├─ strobe(0x0801FE5C)   cmd=0x33 (SCAL)
├─ delay (0x0801FAD4)   n=0x3E8
├─ strobe(0x0801FE5C)   cmd=0x3A
└─ strobe(0x0801FE5C)   cmd=0x34   （尾调用）
```

`write_reg` 是薄包装：`push {r0,r1,r4,lr}; movs r2,#1; add r1,sp,#4; bl burst(0x0801FE74); pop`。
`burst` 内部走 SPI：CS 拉低(`0x0801FEA4`) → 发寄存器号(`0x0801FDCC`) → 循环发字节 → CS 拉高(`0x0801FED8`)。

### 3. 全镜像只有两处写 SYNC1/SYNC0

| 位置 | 场景 | 写入 |
|---|---|---|
| `0x0801FB42` / `0x0801FB4A` | 初始化配置表（顺序写 reg0..reg8） | `SYNC1=0xC3`、`SYNC0=0x68`（=50024 默认值） |
| `0x08016BDC` / `0x08016BE4` | 本函数（运行期按 ID 重算） | `sync = 50024/(ID+1)` |

结论：**运行期只有本函数写同步字**，改它一处即可；初始化表的 0xC3/0x68 随后会被本函数覆盖。

### 4. 调用点（4 处）

`0x0800DF22`、`0x08015AF2`、`0x08016568`、`0x08016E62`。
尚未逐一做动态画像（哪一个是「改 ID/频道后重载」仍需确认）；当前补丁在**所有**调用路径上生效，
因为改的是函数体本身，不依赖调用点。

### 5. 补丁与其依据

| 位置 | 原厂 | 补丁 | 依据 |
|---|---|---|---|
| `0x08016BB8` | `movw r4, #0xC368` | `movw r4, #KEY` | 分母已由下面的 ID 处理替换，这里只需换常量 |
| `0x08016BD2` | `adds r6,#1` + `udiv r4,r4,r6` | `ubfx r6,r6,#0,#7` + `eors r4,r6` | 与 AD200Pro II / AD300Pro II 同语义：`KEY ^ (ID & 0x7F)` |

两处均等长替换（4 B / 6 B），不新增代码洞，输出长度不变。

**为什么不做「关掉 SCAL + 延时」**：本补丁只改同步字、不改频率寄存器（CH 仍是原厂），
保留原厂 strobe/延时序列最安全；若后续要缩短切换延迟再单独评估。

### 6. 验证（`keypatch.py patch --verify` 实测）

```
[PASS] 输出长度不变（357004 B）
[PASS] 补丁点字节与期望一致（movw / ubfx+eors，各等长替换）
[PASS] Unicorn 调用级：SYNC=KEY^(ID&0x7F) [id=0:0xAE2D, id=5:0xAE28, id=37:0xAE08]
[PASS] 原厂自证：50024/(ID+1) [id=0:0xC368, id=5:0x2091, id=37:0x0524]
```

ID 派生值与 AD200Pro II 在同一把密钥下完全一致（`0xAE2D/0xAE28/0xAE08`），
说明两台设备的 `KEY ^ (ID & 0x7F)` 语义对齐，可以互联。

## 第二部分 · 调用点与动态验证（原 05 号）


> 结论：**`0x08016568`（APPLY_C 内）是「改 ID 后重载」的唯一入口**。
> 它带「设置值 vs 运行值」比较，且位于主循环体内，每个 tick 执行一次，改完 ID 下一圈就生效。

### 1. 四个调用点总表

`sync_writer(0x08016BB4)` 全镜像共 4 个 `bl`：

| # | 调用点 | 所属函数 | 传入 ID | 路径语义 | 判定 |
|---|---|---|---|---|---|
| 1 | `0x0800DF22` | APPLY_A `0x0800DEB8` | `settings[+0x12]` | EEPROM 加载后应用一次（函数体里有 `cmp r0,#0x5C` 的页标识遍历） | 上电路径 |
| 2 | `0x08015AF2` | APPLY_B `0x08015AA8` | `settings[+0x12]` | 无条件全量重载（先 `FREQ(settings[+0x11])` 再 `SYNC`），被 4 处调用 | 模式切换 / 无线开关 |
| 3 | **`0x08016568`** | **APPLY_C `0x080164B8`** | `settings[+0x12]` | **变化检测：`settings.id != runtime.id` 时才重写** | ★ **改 ID 后重载** |
| 4 | `0x08016E62` | 小函数 `0x08016E5A` | **硬编码 `0`** | `FREQ(0x20)` + `SYNC(0)` → 频道 32、ID 0，写 `0xFD` 标记 | 恢复出厂 / 无线复位 |

### 2. 为什么是 3 号

### 2.1 APPLY_C 的分发结构

```
0x080164B8  push.w {r4,r5,r6,r7,r8,lr}
            r0 = [0x20000119]         ; 无线初始化标志
            r7 = 0x200000B8           ; 运行镜像结构
            r4 = 0x200009AC           ; 设置结构
            if (无线未初始化) { 置 state、关 RF、发 0x36/0x33、延时、发 0x39、返回 }
            if (runtime.state_c) { state_c = 0; APPLY_B(); }   ; 模式切换 → 无条件重载
            runtime.ch = settings.ch;  runtime.id = settings.id
            if (runtime.flag3) { 计数、置 flag8、写超时值、返回 }
            if (runtime.flag8) { flag8=0; flag5=0; APPLY_B(); 再同步 ch/id }
            if (!settings[+0x0F]) return          ; 无线总开关关闭 → 什么都不写
            ; ↓ 变化检测（本节重点）
0x08016544  if (settings.ch != runtime.ch || runtime.flag9) { runtime.ch = settings.ch; FREQ(settings.ch); }
0x08016558  if (settings.id != runtime.id || runtime.flag9) { runtime.id = settings.id; SYNC(settings.id); }
0x0801656C  runtime.flag9 = 0                 ; 强制刷新标志用完即清
```

### 2.2 字段语义（实测确定）

| 位置 | 字段 | 证据 |
|---|---|---|
| `0x200009AC + 0x11` | 频道 CH | 传给 `0x08016B4C`，该函数写 CC2500 **reg 0x0D/0x0E/0x0F = FREQ2/FREQ1/FREQ0** |
| `0x200009AC + 0x12` | 无线 ID | 传给 `sync_writer`，算出 `50024/(ID+1)` |
| `0x200009AC + 0x0F` | 无线总开关 | 为 0 时整段同步逻辑直接返回 |
| `0x200000B8 + 0x0A` | 运行态频道 | 与 `settings.ch` 比较 |
| `0x200000B8 + 0x0B` | 运行态 ID | 与 `settings.id` 比较 |
| `0x200000B8 + 0x09` | **强制刷新标志** | 为 1 时即使值没变也重写一次，随后清零 |

### 2.3 主循环证据

APPLY_C 的唯一调用者是 `0x0802C1EA`，而这段代码在**主循环体内**：

```
0x0802C1B8  <循环头>  等 tick 标志 == 1
0x0802C1E2  bl ...（一串周期任务）
0x0802C1EA  bl APPLY_C          ; ← 每圈同步一次设置到无线
0x0802C1EE  bl ...（其余周期任务）
0x0802C21A  b  0x0802C1B8       ; ← 回跳，while(1)
```

因此改 ID 不需要重启：写进 `settings[+0x12]` 后，下一圈 `settings.id != runtime.id` 成立 → 立即重写 SYNC。

### 3. 动态验证（`devices/ad100proii/applyc_probe.py`）

直接执行 `0x0801653E..0x0801656E` 的同步段，桩掉 `FREQ` / `SYNC` 记录实参：

```
A  设置id=8 运行id=3 flag9=0 master=1 → SYNC[8]   PASS   （ID 变了 → 重载新 ID）
B  设置id=3 运行id=3 flag9=0 master=1 → SYNC[]    PASS   （未变且不强制 → 幂等跳过）
C  设置id=3 运行id=3 flag9=1 master=1 → SYNC[3]   PASS   （flag9 强制刷新）
D  设置id=8 运行id=3 flag9=0 master=0 → SYNC[]    PASS   （无线总开关关闭 → 不写）
```

复现：

```bash
env -u _ -u BASH_ENV -u PYTHONPATH TMPDIR=$HOME/wb-tmp \
  .venv/bin/python devices/ad100proii/applyc_probe.py
```

### 4. 对 KEY 补丁的意义

当前补丁改的是 `sync_writer` **内部算法**（`movw r4,#KEY` + `ubfx/eors`），因此**四个调用点都会自动走私有密钥**，不需要额外挂点。这一点很重要：即使 ID 由 APPLY_B 无条件重写、或由 4 号函数复位成 0，算出来的同步字仍是 `KEY ^ (ID & 0x7F)`，不会漏。

将来若要做**三态菜单**（关 / 开 / 抗重放），最省的挂点就是 `0x08016566` 之前：

- 「关」→ 跳过 `bl sync`，让 CC2500 保持工厂同步字（或调原厂算法）；
- 「开」→ 走当前补丁后的 `sync_writer`；
- 「抗重放」→ 需要在 `sync_writer` 之后追加 12 B SPECK 加密与双发，空间要另找代码洞。

选择这里的理由：它是唯一「设置变化 → 应用」的增量路径，改动一处即可覆盖用户改 ID、改频道、切模式三类场景；而 APPLY_A/B 是批量/无条件路径，在那里插判断会被重复执行。

### 5. 工具

| 文件 | 作用 |
|---|---|
| `devices/ad100proii/callsite_map.py` | 全镜像扫 `bl sync_writer`，回溯函数入口，打印调用点上下文与字面量 |
| `devices/ad100proii/applyc_probe.py` | APPLY_C 同步段的四场景动态验证 |

## 第三部分 · RF1 站点补齐与关 KEY 免重启（原 19 号）


> 起因：同步上游 `3b503df` 后发现上游 `keypatch/devices/ad100proii.py` 用 `ProIISyncFn`
> **同时覆盖两个** CC2500 同步字入口（`sync1=0x0800CEAC` / `sync2=0x08016BB4`），而本地
> 只覆盖了 `sync2`。见 `docs/UPSTREAM-ALIGN.md` §3.1。

### 1. 取证

全镜像 `movw #0xC368`（50024）仅两处：

| 站点 | 寄存器 | 所属函数 | 原厂 6 B 除法段 | 后续 |
|---|---|---|---|---|
| `0x08016BB8` | r4 | `0x08016BB4`（RF2 / 内置 CC2500） | `0x08016BD2` `adds r6,#1` + `udiv r4,r4,r6` | 写 SYNC1/0 via `0x0801FD7E` |
| `0x0800CEB0` | r6 | `0x0800CEAC`（RF1 / Sub·外部模块） | `0x0800CECA` `adds r4,#1` + `udiv r4,r6,r4` | 写 SYNC1/0 via `0x08015536` |

- **寄存器角色镜像对称**：RF2 被除数 r4 / id r6；RF1 被除数 r6 / id r4。结果都落在 **r4**
  （两函数后续都是 `lsrs r1,r4,#8`）。
- 两函数前 0x60 字节同构度 62.5%（同逻辑双副本，SPI 辅助函数不同）。
- **调用面（实扫）**：3 个活跃调用点 `0x0800D79E` / `0x0800D7E2` / `0x0800E89A`，三处都是
  `ldrb r0,[rX,#0x12]`（RF 配置块 `0x200009AC+0x12` 的通道 ID）后直接 `bl`；其中
  `0x0800D7C6..D7E2` 就是 **433 通道「地址/ID 变化 → 重写同步字」的配置循环** → 该路径在真机上是活的。
  ★ 坑：本镜像基址是 **0x0800C000**（不是 0），按 0 做全镜像扫描会漏掉全部调用点。

### 2. 实现

| 项 | 内容 |
|---|---|
| S2 补丁 | `0x0800CECA` 6 B（`64 1c b6 fb f4 f4`）→ `b.w sync1_dispatch` + `nop`（`58 f0 19 bd 00 bf`） |
| movw | `0x0800CEB0` 保持原厂 `4c f2 68 36`（关态直接用它跑原厂算法；KEY 不进代码字节） |
| dispatch 槽位 | **复用 `0x08065900`**（闲置的 256 B 保留槽），**镜像大小不变**（仍 368,640 B） |
| 段长 | 48 B（`0x08065900..0x08065930`）；紧随其后的 `resync_rf` @`0x08065930`（20 号文档） |
| 锚点 | 新增 `PATCH_SITES` 两项（movw 锚点校验 + 除法段替换），apply 前强校验原厂字节 |

`sync1_dispatch` 逻辑（与 `tail_sync_dispatch` 等价、寄存器角色互换）：

```
movw/movt r0,#0x200005A0 ; ldrb r0,[r0] ; cmp r0,#0
beq  fact
movw/movt r1,#KEY_WORD  ; ldr r1,[r1]
ubfx r4,r4,#0,#7        ; eors r4,r1        ; b.w 0x0800CED0
fact:
adds r4,r4,#1           ; udiv r4,r6,r4     ; b.w 0x0800CED0
```

### 3. 验证

- `verify(full=True)`：**76 项 0 FAIL**（新增 1 条行为级，其余零回归）。
- **RF1 三态行为级**（Unicorn 直调原厂 `0x0800CEAC`，RF1 专属 SPI 辅助函数单独打桩）：
  - 关态 → 原厂 `50024/(id+1)`：id=0/1/5/0x7F/0xFF → **50024/25012/8337/390/195**
  - 开/AR → `KEY^(id&0x7F)`：KEY=0xAE2D，id=0 → **0xAE2D**
  - 15 组（3 状态 × 5 id）写 SYNC1/SYNC0 逐值对拍全对
- 徽标段 capstone 回读断言同步更新：`0x08065900` 槽的唯一分支目标 = `SYNC1_RESUME`。
- `selftest --key AE2D`：**ALL PASS**（5 台通过 / 117 跳过），差异字节 122 → **128**（+6）。
- 产物：本轮产物 sha `968e7202…` 已由第八轮 `6c58cd18…` 取代（关 KEY 免重启重下发），
  当前交付物与验收项见 `20_keyoff_resync.md`。

### 4. 真机关注点

- 该通道是活的：RF1 在 433 通道配置循环里被调用；「关闭 KEY 后 RF1 停在私有同步字」是真实 bug，
  修复见 `20_keyoff_resync.md`。
- 刷入后按常规验证：2.4G 引闪、**433 引闪**、KEY/AR 切换后免重启恢复、1/1024 与 1.1/1 显示。