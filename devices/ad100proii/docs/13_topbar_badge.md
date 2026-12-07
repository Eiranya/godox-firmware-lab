# 13 — AD100 Pro II 主屏顶部 KEY 色块徽标：地形图与设计（复刻 AD200 Pro II 同款）

> 状态：**已实施并通过全部离线验证**（keypatch/devices/ad100proii.py，实施状态见 §10）。
> 分析工具：`devices/ad100proii/badge_scan1.py` ~ `badge_scan6.py`（capstone 线性扫描 + BL 调用者扫描，可复跑）。
> 参照实现：`keypatch/devices/ad200proii_mask.py` §2C（0x08037332 创建注入 + 0x08036754 周期刷新注入）。

## 0. 结论（TL;DR）

| 问 | 答 |
|---|---|
| 主屏是哪个 page id | **page 1**（构建函数 `0x0802E34C`，页面结构 `0x200003E8`） |
| 主屏周期刷新函数 | **`0x08012BEC`**（仅重绘时被调；每 tick 真正的挂点是主循环 `0x0802C1D2: bl 0x080147A4`） |
| 注入点 | **2 个**：C1 = 构建尾 `0x0802EECA`（10 B）；T1 = 主循环 `0x0802C1D2`（4 B `bl`） |
| uwTick 等价物 | **有**：SysTick 末尾 `0x08010114` 累加，`uwTick = 0x200001F0`（u32，ms）→ 呼吸可行 |
| 空间 | 尾部镜像再延长至 `0x08065C00`，徽标代码 ~500 B @ `0x08065600..` |
| RAM | 句柄 `0x200005A4`、状态缓存 `0x200005A8`、不透明度缓存 `0x200005A9`（`0x20000500..0x20000600` 全镜像零字面量引用，05 号文档已证） |

---

## 1. 主屏 page id 与构建函数

### 1.1 证据链（page 1 = 主屏）

1. **重绘分发 `0x080147A4`**（主循环每 tick 调，见 §2）：`cur_page(0x200002EC)==1` 分支
   `0x0801482C: ldr r0,[0x08014874]; bl 0x08012BEC`，字面量 **`[0x08014874] = 0x200003E8`**
   —— 与 05 号文档「页面结构体基址」一致。
2. 菜单页点击分发器（08 §7.1）：`cur_page==1 → 主屏分支`。
3. 功率显示（10 号文档）：主屏刷新读 `[0x20000116]/[0x20000117]`（本地/无线功率码），其调用者
   `0x08012EC6..0x08012F20` 就在 `0x08012BEC` 函数体内，尾部 `0x08012F26: b.w 0x08013918`。
4. 构建函数表 `0x08034A74`：`table[1] = 0x0802E34D`（thumb → `0x0802E34C`）。
   构建尾 `0x0802EEC6: bl 0x08012BEC`（建完立即刷一次）——构建产物与刷新函数读的句柄完全对应。

> page 0（`0x0802DD20`）同为 0x140×0xAC 容器页（疑似开机 logo/引导页）；菜单页 = page 2（`0x0802EEFC`，05 号文档已证）。

### 1.2 构建函数全貌 `0x0802E34C..0x0802EED0`（约 2.9 KB，r0 = 0x200003E8）

主容器 `+0x04`：**0x140×0xAC（320×172，主屏上半区）**，`0x0802E35C set_size(0x140,0xAC)`。
页结构句柄在构建期间随 r4 漂移（`adds/subs r4,#0xC/4/0x3C`），下表偏移已折算为
**相对 0x200003E8 的绝对偏移**（与刷新函数读取口径一致）。坐标为静态推定，语义以 10 号文档 + 刷新函数交叉核对为准：

| 结构偏移 | 创建点 | 元素 | 布局 | 备注 |
|---|---|---|---|---|
| +0x04 | 0x0802E35C | **主容器** | 320×172 | 徽标父对象 |
| +0x38 | 0x0802E388 | 左上面板 obj | set_pos(4,7)，圆角 50 | 0x08025300/5EB2/5DC2/5CD0 样式簇 |
| +0x54 | 0x0802E3D4 | 频道/组 label | set_pos(4,0xE)，白字 | 左上大字 |
| +0x60 | 0x0802E414 | 模式序号 label（set_text_fmt） | set_pos(r5+0x14,8) | r5=4/0x1A 随界面开关 |
| +0x64 | 0x0802E47E | 模式名 label | set_pos(4,8)，三态文本（TTL/M/MULTI） | 文本源按 `[0x20000090]&3` |
| +0x4C | 0x0802E4E8 | 模式图标底板 obj | set_pos(4,8) | |
| +0x40/+0x44/+0x48 | 0x0802E530/5CC/574 | 备用图标底板 obj ×3 | (3,…) 多为隐藏 | 按 `[r7+1/3/5]` 显隐 |
| +0x68 | 0x0802E622 | 图标 label | set_pos(3, r5) | |
| +0x74 | 0x0802E676/6C2 | 底板 obj（双分支） | (3, r5-0x26) | |
| +0x78 | 0x0802E710 | 图标 label | set_pos(3, r5-0xA) | |
| +0x7C | 0x0802E744 | label（align_to +0x78, mode 0x15） | | |
| +0x6C | 0x0802E7FE | 功率区标题 label（set_text_fmt） | set_pos(0xE,0x3F) | |
| +0x70 | 0x0802E888 | 右侧 label | set_pos(0x102,0x24) | |
| +0x80 | 0x0802E926 | 隐藏底板 obj | （隐藏 flag 置 1） | |
| +0x84 | 0x0802E964 | 右上状态 label | set_pos(0x120,0xB)，宽度随模式 10/6/12/20 | 顶右，不挡中部 |
| +0x8C | 0x0802EBA4 | 功率 label（10 号文档 "OFF"/隐藏） | set_pos(0x82,0x3F) | |
| +0x90/+0x94/+0x98 | 0x0802EA68/AA8/A28 | 功率大字/数字 label 簇 | align(1, 0x4B/0x6D/0x5C, 0x40) | |
| +0xA0 | 0x0802EAE8 | label（align_to +0x94） | | |
| +0xA4 | 0x0802EB2E | **t0.1 持续时间 label**（10 号文档 label1） | align_to +0x94 | |
| +0x1C/+0x20 | 0x0802EBEE/ECEC | 圆角提示 label ×2 | set_pos(0xE,0x8F)/(0x32,0x93) | |
| +0x78(重) / +0x70(重) / +0x74(重) / +0x6C(重) | 0x0802ED4C/ED8C/EE0A/EE4A | 底部持续时间/分组 label 簇 | align(8,-5,3) / align_to(0x10/0x11) | r4 已复位后建 |
| **构建尾** | 0x0802EEBE..EED0 | 见 §3.1 C1 | | |

**顶部布局结论**：顶条被左（+0x54 频道大字 @x=4）与右（+0x84 @x=0x120）占用，
**顶部中央 x≈100..220 空闲**——徽标 TOP_MID 落位不遮任何原厂元素（AD200 用 y=44 避状态栏；AD100 建议起始 y=6，真机微调）。

---

## 2. 主屏刷新链与每 tick 挂点

```
主循环（0x0802C1B8 循环头，r5 标志==1 唤醒）
  0x0802C1D2  bl 0x080147A4            ← 每 tick 唯一 UI 入口（原厂字节 e8 f7 e7 fa）
      0x080147A4 重绘分发：
        0x080147EE  bl 0x0802B838      ← lv_timer_handler（每 tick 必跑）
        重绘标志 [0x2000011B] != 0 时按 cur_page 分发：
          page 1 → bl 0x08012BEC   ← 主屏刷新（含功率/持续时间更新 0x08013918 tail-call）
          page 2 → bl 0x08012F94   ← 菜单刷新（05 号文档 P3 所指）
```

- 主屏刷新 `0x08012BEC` **只在重绘标志置位时跑**（与 AD200 的 0x08036754 每 tick 周期刷新不同源）。
- 因此徽标的「显隐/文本/呼吸」**不能挂在 0x08012BEC**；正确挂点是主循环调用分发器的
  **`bl` 本身：0x0802C1D2**（每 tick 必经，等效 AD200 的周期刷新语义）。

---

## 3. 注入点（2 个，共 14 字节原厂代码改写）

### 3.1 C1 — 主屏构建尾钩（创建徽标 label）

| VA | 原字节 | 说明 |
|---|---|---|
| `0x0802EECA` | `60 68 bd e8 f8 43 fb f7 ea bc`（10 B） | `ldr r0,[r4,#4]` + `pop.w {r3,r4,r5,r6,r7,r8,sb,lr}` + `b.w 0x0802A8A8`（失效重绘 tail） |

补丁：`0x0802EECA` 写 `b.w badge_create`（4 B）+ 6 B nop 填充。
`badge_create` 尾部**重植原 10 B**（此时 r4 = 0x200003E8，由 `0x0802EEBE: subs r4,#0x3C` 恢复，父容器 `[r4,#4]` 直取）。
> ⚠ 实施勘误（§10.4）：重植仅适用于前 6 B（ldr/pop.w 与位置无关）；末条 `b.w invalidate`
> 是 PC 相对编码，照搬字节会指错目标，须在 badge_create 尾按新地址重编码。

> 与 X3 的 pop.w-4 教训对照：本点 pop.w 在**我们替换区内**且被整体重植，无「入口 push 寄存器集」恢复问题；
> 徽标函数自身 `push {r4,lr}` / `pop {r4,lr}` 自平衡（r5..sb 在该点已死，原 pop.w 会重写）。

### 3.2 T1 — 主循环每 tick 钩（徽标 poll + 呼吸）

| VA | 原字节 | 说明 |
|---|---|---|
| `0x0802C1D2` | `e8 f7 e7 fa`（bl 0x080147A4） | 主循环每 tick 的 UI 入口调用 |

补丁：改写为 `bl badge_poll`；`badge_poll` 尾部 `b.w 0x0800147A4` → `b.w 0x080147A4`（补回被替换的调用，lr 未破坏，分发器直接返回 0x0802C1D6）。
`badge_poll` 内部 `push {r4,lr}` … `pop {r4,lr}` 自平衡，r0-r3 由调用约定可破坏。

### 3.3 原厂代码总改写量

C1 10 B + T1 4 B = **14 B，2 个补丁点**。不触碰 0x08012BEC / 0x080147A4 / 分发表 / 页面结构体。

---

## 4. LVGL 接口表（AD100 Pro II 实测地址）

### 4.1 薄包装（`mov r3,r2 / mov r2,r1 / movs r1,#prop / b.w 0x0802A45E`，prop 与 AD200 同编号）

| VA | prop | 语义 |
|---|---|---|
| 0x0802A73E | 0x0B | RADIUS |
| 0x0802A734 | 0x10 | PAD_TOP |
| 0x0802A72A | 0x12 | PAD_LEFT |
| 0x0802A6CC | 0x21 | BG_OPA |
| 0x0802A6D6 | 0x30 | BG_COLOR（push 形式，r1=lv_color 结果；菜单行「橙色底」同款） |
| 0x0802A75C | 0x55 | TEXT_COLOR（push 形式，r1=lv_color 结果） |
| 0x0802A792 | 0x56 | TEXT_OPA |
| 0x0802A774 | 0x57 | TEXT_FONT |
| — | 0x11 / 0x13 | **PAD_BOTTOM / PAD_RIGHT 无薄包装**：直接调公共实现 `0x0802A45E(obj, prop, value, 0)` |

### 4.2 对象/文本接口

| VA | 语义 | 证据 |
|---|---|---|
| 0x08026268 | lv_label_create(parent) | 构建函数 23 处 |
| 0x08026B3C | lv_label_set_text(obj, str) | 10 号文档 |
| 0x08026BAA | lv_label_set_text_fmt(obj, fmt, …) | 10 号文档 |
| **0x08027160** | **lv_obj_align(obj, align, x_ofs, y_ofs)** | 本体：`bl 0x0802A674(prop 9=ALIGN)` + `b.w 0x0802A486(set_pos)`；构建内 `align(1,x,y)=TOP_LEFT`、`align(8,-5,3)=RIGHT_MID` 与 v8.3 编号一致 |
| 0x0802A486 | lv_obj_set_pos(obj, x, y) | 05 号文档 |
| 0x0802A4C4 | lv_obj_set_size(obj, w, h) | 05 号文档 |
| 0x08027040 | lv_obj_add_flag(obj, 1)（隐藏） | 构建函数 |
| 0x08027816 | lv_obj_clear_flag(obj, 1)（显示） | 构建函数 |
| 0x08021882 | lv_color_make(rgb) | 刷新函数 0xFF0000/0 实参 |
| 0x0802A8A8 | lv_obj_invalidate | C1 原 tail 跳转目标 |

**徽标字体固定 ASCII `0x0803B1D4`**（07 号文档：U+0020..U+007E 全覆盖，含 K/E/Y；中文大字体 0x08042CD8 无 K/E/Y）。

---

## 5. 空间方案

### 5.1 尾部镜像布局（现况 + 新增）

现况（keypatch/devices/ad100proii.py 常量）：`TAIL_BASE 0x08065000`，代码至 ~`0x08065400` 前，
数据区 `0x08065400..0x08065418`（图标 EE A4 8C 00 / "KEY" / "OFF" / "ON" / "AR" / KEY word），`TAIL_END 0x08065600`。

**徽标新布局（镜像延长至 `0x08065C00`，+1.5 KB，机制已真机验证可再延长）**：

```
0x08065600  badge_create      创建 label + 字体 + align + style + apply + 重植 C1 原 10B      82 B
0x08065700  badge_style       RADIUS16/PAD×4/BG_OPA255（0x11/0x13 走公共实现）               70 B
0x08065800  badge_apply       读状态 → 显隐 + 文本(KEY/AR) + 字色/块色                      190 B
0x08065900  （保留槽）        第五轮取消闪烁：原呼吸段删除，整槽 256 B 填 NOP（零调用者）     256 B
0x08065A00  badge_poll        T1 入口：守卫(cur_page==1, 句柄非0) + apply                 42 B
0x08065A80  badge_empty_str   00（"" 隐藏态文本，1 B）
0x08065A90  （余量 ~350 B，供后续 AR 全功能/其他尾部功能）
```

复用现数据区已有字符串：`"KEY" @ 0x08065404`、`"AR" @ 0x08065410`。
镜像总长 0x08065C00-0x0800C000 = 0x59800 = 366,080 B（对齐 1024 块：358 块 = 366,592 B，实现时按 keypatch 现行 out_size 规则取齐）。

### 5.2 RAM 选址

| 地址 | 用途 | 依据 |
|---|---|---|
| 0x200005A4 (word) | 徽标 label 句柄 | |
| 0x200005A8 (byte) | 已下发状态缓存（0xFF=未初始化） | 0x20000500..0x20000600 全镜像零字面量引用（08 §7.3）+ 菜单 14 号工程 Unicorn 限域写观察仅占用 0x20000590..0x200005A0 |
| ~~0x200005A9~~ | ~~呼吸不透明度缓存~~ **第五轮删除**（色块常亮，无逐帧样式写；选址随之释放） | |

### 5.3 时基侦查记录（呼吸已取消，仅存档）

> 第五轮按用户要求取消色块闪烁，本节的 uwTick/帧计数器时基结论**不再被任何代码使用**，
> 仅保留作后续可选功能的侦查记录（如未来重启呼吸，可复用下述地址）。

SysTick_Handler（向量 15 → `0x08016E88: b.w 0x08010114`）末尾为 `uwTick += uwTickFreq`（与 AD200 0x08010F04 同构）：

```
0x08010114  ldr r0,[pc,#8]   ; 0x200001E8（uwTickFreq u8 在 +0）
0x08010116  ldr r1,[r0,#8]   ; uwTick
0x08010118  ldrb r2,[r0]     ; uwTickFreq
0x0801011A  add r1,r2 / str r1,[r0,#8]
```

→ **uwTick = `0x200001F0`**（ms）。`HAL_GetTick` 包装 `0x080100AC`。呼吸算法照抄 AD200：
开机 5 s 内（uwTick<5000）与 AR 态呼吸，32 ms 一级 32 级三角波，51..246；其余常亮 255。
实施前 Unicorn 跑一次 boot 确认 `[0x200001E8]==1`。

---

## 6. 设计（单胶囊，样式常量直接抄 AD200）

- **形态**：独立圆角胶囊 label，不占任何原厂主屏元素；父 = 主容器 `[0x200003E8+4]`；
  `lv_obj_align(label, 2 /*TOP_MID*/, 0, 6)`。
- **状态机**（读三态字节 `0x200005A0`，>2 钳 0）——**双配色定稿（与 AD200 逐项一致，用户确认）**：
  - 0 关 → 隐藏（add_flag 1，或文本 "" + 双 OPA 0）；
  - 1 开 → 显示，文本 **"KEY"**，块色 lv_color_make(0x00FD9F0A)（KEY 金）+ 黑字；
  - 2 AR → 显示，文本 **"AR"**，块色 lv_color_make(0x0000E5FF)（**AR 青**）+ 黑字（颜色代码 +20 B）。
- **样式常量**（= AD200）：radius 16、PAD_H 8、PAD_V 5、BG_OPA 255、
  字占块高约 70%，字体一律 ASCII 0x0803B1D4（不动字号）。
- **更新策略**：badge_apply 内先比对 0x200005A8 缓存，未变直接返回（零 LVGL 写）；变化才落显隐/文本/颜色。
- **常亮（第五轮定稿）**：**无呼吸**。`badge_style` 一次性下发 `BG_OPA=255`，此后
  `badge_apply`/`badge_poll` 均不写任何不透明度（BG_OPA 恒 255、TEXT_OPA 恒默认 255）→
  状态 1/2 常亮、状态 0 隐藏。原 `badge_breathe` 段与 0x200005A9 缓存已按用户要求删除（§10.8）。
- **持久化联动**：无需新增——12 号文档 K2 已在 boot 恢复 0x200005A0，poll 首帧自动显示恢复后的状态。
- **实现形态选择**：单 label + 按状态切 bg 颜色与文本（推荐，省 RAM/句柄，改动仅 badge_apply 内
  两条 `lv_color_make` 分支）；备选两预建 label 切显隐（句柄 +4 B）。推荐前者：AD100 的
  BG_COLOR 薄包装 0x0802A6D6 与文本/显隐接口均已实测可用，切色与切文本同帧完成。
- **selftest 断言**：金 = 0xFD9F0A = 16621322、青 = 0x00E5FF = 58879（与 AD200 断言同款）。

---

## 7. 完整改动清单草案（实施单输入）

| # | 位置 | 动作 | 字节 |
|---|---|---|---|
| C1 | 0x0802EECA | `b.w badge_create` + 6 B nop（原 10 B 移入 badge_create 尾） | 10 |
| T1 | 0x0802C1D2 | `bl badge_poll`（poll 尾 `b.w 0x080147A4`） | 4 |
| S | 0x08065600..0x08065A91 | 徽标 5 函数 + 空串（§5.1） | ~545 |
| M | TAIL_END 0x08065600 → 0x08065C00 | 镜像延长（0xFF 填充） | +1536 |

总计：**2 个原厂补丁点（14 B 原厂指令改写）+ ~545 B 尾部新增**。RAM +6 B（0x200005A4..A9）。

## 8. 风险与运行时确认项

| # | 项 | 等级 | 缓解 |
|---|---|---|---|
| 1 | TOP_MID=2 / align_to 模式编号是否与 v8.3 标准一致 | 低 | 实施时 Unicorn 限域跑 badge_create，断言 label 坐标 ≈ (160-宽/2, 6) |
| 2 | `[0x200001E8]`(uwTickFreq) 运行时是否为 1 | 低 | Unicorn boot 仿真断言；呼吸失败自动退化为常亮（不影响显隐主功能） |
| 3 | 0x200005A4..A9 运行时写者 | 低 | 限域写观察复跑（08 §7.3 同法，区间扩到 0x200005B0） |
| 4 | 徽标 y=6 与原厂元素视觉重叠 | 低 | 顶部中央静态推定空闲；真机看效果后可调 y（常量单点改） |
| 5 | pad 0x11/0x13 无薄包装、直调公共实现 0x0802A45E 的 r3 参数语义 | 低 | Unicorn 断言胶囊实际内边距；不行就只设 0x10/0x12 + set_size 定宽 |
| 6 | C1 点 r5..sb 已死的假设（pop.w 会重写） | 低 | capstone 复核 0x0802EEC0..0x0802EECA 无 r5+ 读取；badge_create 只用 r0-r3/r4 |
| 7 | 镜像再延长后 G3 接受 | 低 | 与 08 §6 同机制，已验证两次延长 |

## 9. 复跑工具

```bash
env -u _ -u BASH_ENV -u PYTHONPATH TMPDIR=$HOME/wb-tmp .venv/bin/python devices/ad100proii/badge_scan1.py  # 向量表/页表/主循环
# badge_scan2/3: SysTick+uwTick; badge_scan4: SysTick 字面量; badge_scan5: 重绘分发; badge_scan6: 主屏构建全量反汇编
```

## 10. 实施状态（2026-12-05，全部按 §6 样式定稿落地）

### 10.1 落地内容

| 项 | 结果 |
|---|---|
| C1 构建尾钩 | `0x0802EECA` 10B（`ldr r0,[r4,#4]` + `pop.w {r3-r9,lr}` + `b.w invalidate`）整体替换为 `b.w badge_create` + 3×nop；**ldr/pop.w 原字节重植（与位置无关），末条 b.w 按 badge_create 尾地址重编码**——原字节直植会把 invalidate 指到 0x08061024 野地址（Thumb b.w 为 PC 相对编码，Unicorn 实证后修正），见 §3.1 勘误 |
| T1 每 tick 钩 | `0x0802C1D2` 4B `bl 0x080147A4` → `bl badge_poll`；poll 尾 `pop {r4,lr}` + `b.w 0x080147A4` 补回分发器（lr 恢复 0x0802C1D7，分发器返回主循环 0x0802C1D6） |
| 徽标各段 | **当前（第五轮，见 §10.8）**：`badge_create@0x08065600`(82B) / `badge_style@0x08065700`(70B) / `badge_apply@0x08065800`(190B) / `0x08065900` 保留槽(256B, NOP) / `badge_poll@0x08065A00`(42B)，槽位定址，段间缝隙补 nop，空串占位 0x08065A80。（第一轮曾为 create/style/apply/breathe/poll 5 段，呼吸段已于第五轮删除） |
| 镜像延长 | TAIL_END 0x08065600 → **0x08065C00**（第三次延长，机制真机已验证两次）；IMAGE_OUT_SIZE = 0x59C00 = **367616 B** |
| 样式 | 单 label 胶囊：align(TOP_MID=2, 0, 6)、radius16、PAD_LEFT/RIGHT=8、PAD_TOP/BOTTOM=5、BG_OPA255、ASCII 字体 0x0803B1D4；状态 1 = "KEY" + 金 0x00FD9F0A(16621322) 黑字，状态 2 = "AR" + 青 0x0000E5FF(58879) 黑字，状态 0 = add_flag 隐藏 |
| PAD 0x11/0x13 | 直调公共实现 `0x0802A45E(obj, prop, value, selector=0)`——反汇编实证 r3 = style selector 透传三处子调用（`mov r4,r1/mov r5,r2/mov r7,r3`），factory 全部以 r2=0（=LV_PART_MAIN）调用，风险项 5 解除 |
| ~~呼吸~~ | **第五轮已按用户要求取消并删除全部代码（见 §10.8）：色块常亮，BG_OPA 恒 = badge_style 下发的 255，apply/poll 零不透明度写。** 历史：uwTick=0x200001F0、`(tick>>5)&0x1F` 三角波 51..246、0x200005A9 去抖 |
| RAM | **当前**：句柄 0x200005A4 / 状态缓存 0x200005A8（0x200005A9 随呼吸删除而释放）；原厂全镜像字面量引用计数 0（复验）；Unicorn 限域写观察：完整主屏构建对 0x20000590..0x200005A8 的写入仅徽标 2 槽，菜单池/状态字节零运行时写者（风险项 3 解除） |

### 10.2 验证结果

- selftest `--key AE2D` 全套 **ALL PASS**（ad100proii 63 项检查全绿，既有 46 项零回归；
  ad200proii_mask / x3c / x3s / ad100 同跑通过）。
- 新增断言（verify 内）：徽标 C1/T1 字节与 capstone 跳转目标解析、5 段线性回读 + bl/b.w
  目标白名单（create 重植 6B 原厂尾 + 重编码 invalidate；poll 尾补回分发器；style 含
  prop 0x11/0x13）、金/青配色常量双 movw/movt、C1/T1 原厂锚点（10B+4B）、RAM 字面量零引用；
  Unicorn 调用级 5 条：**B1 完整主屏构建流程（原厂 0x0802E34C 全函数 → C1 钩子 → badge_create
  全序列**，非孤测——align(TOP_MID,0,6)/字体/radius16/PAD×4/BG_OPA255/首帧状态 0 隐藏/限域写观察）、
  B2 poll 三态分支（显隐/文本/配色/缓存去抖/守卫：cur_page!=1 或句柄 0 时分发器仍必达）、
  B3' 色块常亮（第五轮替代旧 B3：badge_poll 100 拍零 BG_OPA/零 TEXT_OPA + 状态切换正确）、
  B4 T1 原位链路（0x0802C1D2 启动 → poll → 分发器恰 1 次 → lr 恢复 0x0802C1D7）。
- `patch --device ad100proii --key AE2D --verify` 双构建逐字节一致（确定性）。
- **产物**：`keypatch/out/AD100ProII_RF433V1_07_keyAE2D.bin`（367616 B，
  sha256 `8d4e0f3ca34da3ec0f76d1215fbc97c8ebebe3b453dfd4b16448163384300587`）。

### 10.3 风险项处置对照（§8）

| # | 项 | 处置 |
|---|---|---|
| 1 | TOP_MID 编号 | Unicorn B1 断言 align 调用 (2, 0, 6) 直达 0x08027160（本体签名 obj/align/x/y 反汇编核对）✅ |
| 2 | uwTickFreq 运行时是否 1 | **已离线实证 = 1**（第二轮 14 号侦查：Region$$Table .data LMA 为 RLE 压缩流，Python 复刻 0x0800C1C4 解码器解出 1000 B 全量初值，uwTickFreq=1 / SystemCoreClock=16 MHz，见 §10.5）；但真机呼吸仍异常（§10.5），常亮方案兜底 |
| 3 | 0x200005A4..A9 写者 | 静态字面量零引用复验 + Unicorn 限域写观察（B1）双证 ✅ |
| 4 | y=6 视觉重叠 | 静态推定顶部中央空闲（§1.2）；真机看效果，常量单点改 BADGE_Y_OFS |
| 5 | 0x11/0x13 r3 语义 | 反汇编实证 r3=style selector，factory 同款 r2=0 调用；B1 断言直调序列 ✅ |
| 6 | C1 点 r5..sb 已死 | badge_create 全程不压栈（重植 pop.w 恢复调用方现场），r4 经 r5 备份回写；B1 全流程跑通 ✅ |
| 7 | 镜像再延长 | 第三次延长（366080→367616），同 08 §6 机制 ✅ |

### 10.4 新增勘误（对 §3.1/§5.1 的实施修正）

1. **C1 重植的 b.w 必须重编码**：Thumb-2 `b.w` 为 PC 相对编码，原 10B 中末 4B
  （`fb f7 ea bc`）照搬到 badge_create 尾会指向 0x08061024（野地址）。正确做法：
  仅照搬前 6B（ldr + pop.w，与位置无关），b.w 在 badge_create 尾 0x08065650 处重编码
  （目标仍 0x0802A8A8）。
2. **§5.1 badge_poll 尾**：应表述为 `pop {r4,lr}` + `b.w 0x080147A4`（16 位 POP 无
  LR 位，bit8 是 PC——`pop {r4,lr}` 需 32 位 `pop.w {r4,lr}` 编码；若误编成
  `pop {r4,pc}` 会跳过分发器直接返回主循环）。

### 10.5 真机症状修复：呼吸 → 常亮（2026-12-05 第二轮；第五轮已彻底删除呼吸代码，见 §10.8）

> **⚠ 状态：本节描述的 `BREATHE_EN` 开关与三角波回退实现已在第五轮删除**——用户第五轮明确
> 要求「取消色块闪烁，删除相关代码」，最终形态 = 无条件常亮（无开关、无呼吸段）。以下为
> 第二轮的侦查与权衡记录，仅供追溯。

**用户真机反馈**（刷 8d4e0f3c… 版）：①KEY/AR 色块没颜色显示灰；②闪烁偏慢；③闪烁时文字偏灰。
初判假设「uwTick 节拍单位 = N ms（SysTick 慢 N 倍 → 三症状同源）」——**14 号侦查证伪**：

| 证据点 | 地址 | 结论 |
|---|---|---|
| 向量 [15] SysTick_Handler | `0x08016E88` | `b.w 0x08010114` |
| 累加体 | `0x08010114` | `uwTick(0x200001F0) += uwTickFreq(0x200001E8, byte)` |
| HAL_GetTick | `0x080100AC` | `ldr =0x200001E8; ldr r0,[r0,#8]` 返回 uwTick |
| HAL_InitTick | `0x08010158` | `SysTick_Config(SystemCoreClock / (1000/uwTickFreq))` |
| SysTick_Config | `0x080108A0` | `mov.w r4,#-0x1fff2000`（=0xE000E000）→ LOAD=[+0x14]、VAL=[+0x18]、CTRL=7 |
| **uwTickFreq 初值** | Region 表 `0x08063198..0x080631B8` | .data VMA 0x20000000 / LMA 0x080631B8 / size 0x3E8；LMA 为 **RLE 压缩流**（handler `0x0800C1C4`，控制字节低 4 位=literal 段长-1、高 4 位=repeat 段长-1，0 时扩展字节），Python 复刻解码 1000 B 精确吻合 → **uwTickFreq=1**、uwTickPrio=0x10、SystemCoreClock 初值=16 MHz |

**结论：uwTick 节拍 = 1 ms/拍**（SysTick_Config(clk/1000) 恒 1ms；SystemCoreClock 校准偏差只会使 tick 偏快，不会偏慢）。「节拍慢 N 倍」假设不成立，真机呼吸失效根因**离线不可证**（候选：SysTick 未启动 → uwTick 冻结于 <5000 区间永远呼吸；或 LVGL 对 BG_OPA<255 的半透明合成导致灰感观感）。

**处置（方案 b，颜色正确优先）**：`badge_breathe` 重写为常亮——BG_OPA 恒 255（状态 0→0 兜底）、
**TEXT_OPA 永不写**（LVGL 默认 255，黑字恒不透明，不再被呼吸连带），保留 0x200005A9 去抖；
旧三角波实现原样保留为 `_asm_badge_breathe_wave`，`BREATHE_EN = False`（改 True 一键恢复呼吸，
留作真机调参）。badge_apply 的文字部分本就恒定（黑字），零改动。

**断言同步**：B3 改为「不透明度端点」（st0→0 / st1/st2/垃圾→255、TEXT_OPA 零写）+ 同值零写去抖；
breathe 段 bl 目标白名单收敛为 `{LVG_ATTR6CC}`（BREATHE_EN=True 时恢复 {LVG_ATTR6CC, LVG_TEXT_OPA}）。

**验证**：selftest `--key AE2D` 全套 ALL PASS（ad100proii **63 项全绿**，既有断言零回归）；
`patch --device ad100proii --key AE2D --verify` 双构建逐字节一致（确定性）。

**产物**：`keypatch/out/AD100ProII_RF433V1_07_keyAE2D.bin`（367616 B），
新 sha256 `6f60cef42427b89600a7e122ac24f1723e02b83fdbf34bc058dafd98dace35b4`
（§10.2 的 8d4e0f3c… 为修复前版本）。

复跑侦查脚本：`devices/ad100proii/systick_probe.py` ~ `systick_probe11.py`（只读）。

### 10.6 第三轮呼吸调参（已作废 —— 第五轮取消闪烁，2026-12-06）

> **⚠ 状态：整节已被第五轮（15_fix_history.md R5）取代。** 用户第五轮真机反馈明确要求
> 「取消色块闪烁，删除相关代码」，因此 §10.6 / §10.7 描述的三角波呼吸与 5 秒转常亮机制
> **已从代码中全部删除**（含常量、汇编段、poll 调用、断言、RAM 计数器），色块改为常亮。
> 本节仅作历史记录保留，**不代表当前实现**。当前实现见 §10.8。

第三轮曾把第二轮帧计数器方案（badge_poll 自增 0x200005AD）的参数调为：

| 参数 | 第二轮 | 第三轮 | 说明 |
|---|---|---|---|
| BADGE_BREATHE_SHIFT | 1（idx=(phase>>1)&0x1F，64 poll/来回） | 3（idx=(phase>>3)&0x1F，256 poll/来回，约 4× 减速） | 真机 poll ≈ 帧率，64 拍太快 |
| 步进/波谷 | tri*6+165（165..255，深度 ~35%..100%） | tri*11+90（90..255） | 波谷 165→90，闪烁更明显 |
| TEXT_OPA | 恒不写 | 不变 | 黑字全程不透明 |
| 0x200005A9 去抖 | 保留 | 不变 | 每 idx 档恰一次样式写 |

### 10.7 第四轮呼吸增量（已作废 —— 第五轮取消闪烁，2026-12-06）

> **⚠ 状态：已删除。** 原「开机 ≈5s 后停止闪烁转常亮」方案（`RAM_BADGE_UPTIME = 0x200005AE`
> + `BADGE_STOP_POLLS = 320`）连同 phase 计数器一起按用户要求移除。以下为历史记录。

原增量：与 AD200 Pro II 的自定义呼吸行为同步（AD200 原实现：uwTick<5000ms 内呼吸、之后
常亮 255）。AD100 因 uwTick 真机冻结，用帧计数器近似等效：uptime++ → state==0 → 0；
state≠0 且 uptime<320 → 第三轮三角波；uptime≥320 → 恒 255（phase 冻结）。

### 10.8 第五轮：取消闪烁，色块常亮（2026-12-06，15_fix_history.md R5）

用户第五轮原话要点：「取消色块闪烁，删除相关代码」——常亮即可。实施：

- **删除**（无残留，grep `breathe|BADGE_BREATHE|RAM_BADGE_PHASE|RAM_BADGE_UPTIME|
  BADGE_STOP_POLLS|RAM_BADGE_OPA` 全文件零命中）：
  `BREATHE_EN` / `BADGE_BREATHE_SHIFT` / `BADGE_BREATHE_STEP` / `BADGE_BREATHE_FLOOR` /
  `BADGE_STOP_POLLS` / `RAM_BADGE_PHASE`(0x200005AD) / `RAM_BADGE_UPTIME`(0x200005AE) /
  `RAM_BADGE_OPA`(0x200005A9) 八个常量；`_asm_badge_breathe` 与 `_asm_badge_breathe_wave`
  两个汇编段；badge_poll 内的 `bl badge_breathe` 调用；badge_create 内的 opa 缓存预置；
  旧 B3 五条呼吸断言。
- **保留槽**：原 `BADGE_BREATHE_VA` 改名 `BADGE_RESERVED_VA = 0x08065900`，仅作 poll 槽边界；
  整槽 256 B 由段间 NOP（`00 BF`）填充，capstone 回读零分支目标（断言）。
- **常亮保障**：`badge_style` 一次性下发 `BG_OPA = 255`（prop 0x21），此后 apply/poll 均不写
  任何不透明度 → 状态 1/2 常亮、状态 0 隐藏；`TEXT_OPA` 全链路零写（黑字恒不透明）。
- **新断言 B3'**（替代旧 B3）：badge_poll → badge_apply 全链路 **100 拍**，断言
  「零 `LVG_ATTR6CC`(0x0802A6CC) 调用 + 零 `LVG_TEXT_OPA`」，同时状态切换 50 次
  （1/2 → SHOW+文本+颜色 34 次、0 → HIDE 16 次）全部正确、50 次同态重入零 LVGL 写、
  分发器 0x080147A4 每拍必达（100/100）、限域写仅 0x200005A8（50 次）。
  静态侧另加：badge_style 含 BG_OPA=255、badge_apply / badge_poll / 保留槽内零
  `bl 0x0802A6CC`。
- 段布局（字节实测）：badge_create 82 B / style 70 B / apply 190 B / 保留槽 256 B(NOP) /
  poll 42 B；徽标代码止于 0x08065A2A（原 0x08065A91）。

验证：`verify(full=True)` 83/83 全 PASS；`selftest --key AE2D` ad100proii 87 项全 PASS。
产物 `keypatch/out/AD100ProII_RF433V1_07_keyAE2D.bin`（368,640 B），
sha256 `66445a8079676a66cd8572cfd71357d0afd7ac21ac89c989f6793543566ebd23`
（磁盘复读值与内存哈希一致）。
