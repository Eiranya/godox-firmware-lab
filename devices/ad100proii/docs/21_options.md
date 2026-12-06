# 21 · 功能选项（options）与上游写法对齐

> 2026-12-06。起因：用户要求「所有功能实现选择对齐上游写法，方便生成固件时进行选择」。
> 本文件是该轮规格与验证记录；代码侧唯一真源见 `keypatch/devices/ad100proii.py` 的 `DEVICE["options"]`。

## 1. 上游的写法（对齐目标）

`keypatch/devices/ad200proii_mask.py` 的 `DEVICE["options"]` 是仓库标准形态：

```python
{
    "id": "unlock_1024",
    "label": "解锁 1/1024 超低功率",
    "default": True,
    "filename_tag": {False: "no1024"},
    "desc": "...",
}
```

消费链路（无需设备模块关心）：

| 环节 | 行为 |
|---|---|
| `common.normalize_options(DEVICE, opts)` | 校验未知键、按 `default` 补全、支持 `type="bool" / "enum" / "int"`、`requires` / `conflicts` |
| `keypatch.py --opt key=val`（或 `dev:key=val`） | 解析后传入 `apply()` 与 `verify()` 的 `options` |
| `common.format_out_name(..., opts)` | 非默认值按**声明顺序**追加 `_<tag>`，默认值不加 |
| studio 前端 | 直接读 `DEVICE["options"]` 渲染勾选项 |

## 2. 本设备的选项

| id | 默认 | 关闭时产物后缀 | 打开时做什么 | 关闭时行为 |
|---|---|---|---|---|
| `key_menu14` | `True` | `_nomenu` | 新增菜单第 14 项（关/开/抗重放三态）+ 点击 pack+commit 落盘 + 开机尾钩恢复 | 5 个菜单补丁点 + K2 尾钩全部保持原厂；私有同步字仍生效，只是没有界面开关 |
| `badge` | `True` | `_noui` | 主屏顶部常驻 KEY/AR 胶囊徽标（金/青），状态 0 隐藏 | C1/T1 两处保持原厂，主屏与原厂逐字节一致 |
| `power_pack` | `True` | `_nopower` | 1/1024（0.0）解锁 **+** 1.1/1 安全满放档及 "1.1/1" 分数子屏 | 27 处功率点 + 8 处 OD11 站点全部保持原厂 |

`--key` 始终生效（同步字补丁不属于选项：没有密钥就没有本工具的意义）。

## 3. 为什么 1/1024 与 1.1/1 合成一个选项

不是偷懒，是两者在镜像里**互相咬合**：

- 1/1024 的 F_J 收码钳位需要 `cmp #0x64` 阈值，该阈值由 OD11 的 P6/P7 代码洞承重复刻
  （原 A10/A12 站点已从字节表移除，改由洞内复刻）；
- OD11 的 0x64 放行路径本身依赖 1/1024 档存在；
- OD11 的启用位存放在 `+0x1D` 位域（`KEY&3 | OD11<<2`），由 K2 开机恢复。

拆成两个独立开关时，任一单独关闭都会让另一项退化（已实测：只关 OD11 → F_J `0x5A` 不再
被放行到 `0x64`；只关 1/1024 → OD11 的 0x64 路径失去前置档位）。因此合并为 `power_pack`，
并在 `desc` 里写明原因。

## 4. 实现方式：补丁点条件化，尾部段常驻

- **原厂区**：各功能对应的定长替换按选项跳过；关闭时该处逐字节保持原厂（verify 有断言）。
- **尾部区**：所有自建段仍然生成（`0x08065000..0x08066000`）。
  原因：段地址被大量常量与跳转引用（menu14/refresh/click/activate/sync_dispatch 顺序连排，
  徽标/OD11 用固定槽），按选项删段会让后续段整体漂移，等于把所有地址常量重算一遍。
  未接线的段不被任何补丁点调用，属纯死代码，占用的是本来就延长出来的 0xFF 区。

  代价：全功能关闭时镜像仍是 368,640 B（尾部有未调用代码）。这是刻意的稳定性取舍。

## 5. 与上游 DEVICE 字段的对齐

| 字段 | 取值 |
|---|---|
| `image` | `devices/ad100proii/firmware/AD100ProII_RF433V1_07.bin`（与仓库 22 台一致） |
| `sha256` | `5dd2dd434e0ca531a57fd5ad397a9de1cf4e8acf2374aa6bfc5d7fed17c135dc`（**显式字面量**） |
| `out_size` | `368640`（延长后长度，keypatch 用它校验输出） |
| `out_size` 消费方 | CLI `keypatch.py` / `studio/server.py` / `selftest.py` 三处长度校验均以此声明为准（未声明设备强制等长） |
| `options` | 上表 3 项 |

> **注意上游 `333f108` 的 `image` 是裸文件名 `"AD100ProII_RF433V1_07.bin"`**。`_resolve()` 与
> `_firmware_info()` 都只做 `os.path.join(ROOT, image)`，裸名会指向仓库根；根目录并没有这个
> 文件，所以该设备在上游当前状态 `available=False`。本 PR 未沿用该写法，改用其余 22 台一致的
> 完整相对路径。这一点在 PR 描述里单独说明，供维护者决定。

## 6. 验证矩阵（本机 + 上游快照双重实跑）

| 选项组合 | 断言数 | 结果 | 产物后缀 |
|---|---|---|---|
| 全默认 | 78 | 0 FAIL | 无（sha `6c58cd18…`，与改造前**逐字节相同**） |
| `power_pack=false` | 43 | 0 FAIL | `_nopower` |
| `badge=false` | 68 | 0 FAIL | `_noui` |
| `key_menu14=false` | 55 | 0 FAIL | `_nomenu` |
| 三项全关 | 21 | 0 FAIL | `_nomenu_noui_nopower` |

上游快照（`origin/main` + 本 PR 五个文件）同样复跑：默认 78 / `power_pack=false` 43，均 0 FAIL。

**关键不变量**：默认组合产物 sha256 必须是 `6c58cd18df7278e55d245b0191d61e3c0e57b7e90b17e1dc9826e91a797a226f`
——选项机制只改元数据与断言，不得改动任何补丁字节。这是本轮回归的第一判据。

## 7. 关闭功能的负向断言

`_verify_disabled()` 是新增的通用断言：功能关闭时，逐点核对补丁字节 **等于原厂**。

```python
def _verify_disabled(patched, pairs, label):
    bad = [hex(va) for va, orig in pairs
           if patched[_off(va):_off(va) + len(orig)] != orig]
    return [(not bad, "%s：已关闭（%d 处保持原厂字节）%s" % ...)]
```

它保证「选项写了 false 但补丁照打」这类错误会被抓住，而不是只靠产物 sha 变化间接推断。

## 8. 已知取舍

1. 尾部段常驻 → 关闭功能后镜像不缩小（见 §4）。
2. `power_pack` 合并 → 无法「只要 1/1024、不要 1.1/1」（见 §3）。
3. 选项不影响 `--key`：密钥始终打，关闭菜单只是没有 UI 开关，语义上仍可从别处改状态字节。
