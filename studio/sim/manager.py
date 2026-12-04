# -*- coding: utf-8 -*-
"""StudioSimManager — 神牛全系（14 + 100+ 官网扩展）设备统一模拟器影棚管理器。

特性：
- 零硬编码设备白名单：动态遍历 keypatch.devices.list_devices() 支持 100+ 台即插即用
- 线程安全（全局 RLock + 单节点独立 RLock）
- 自动分层分派：
  * Tier-1 (ad100/ad200/x3c/x3s) -> unicorn_full 全机模拟器
  * Tier-2 (既有 10 台 -> unicorn_func；任意新设备导出 Unicorn 接口 -> core_uc)
  * Tier-3 (缺固件 / 无 Unicorn / 无 Unicorn 钩子 -> protocol_model 平滑降级)
- 4 套一键预设影棚：key_isolation / dual_compat / full_studio / x2t_vs_x3
- 统一 2.4G VirtualRFBus 广播与抓包，close() 释放全部资源
"""
from __future__ import annotations

import re
import threading
from collections import OrderedDict
from typing import Any

from . import protocol
from .firmware_store import (
    FirmwareStore,
    TIER1_DEVICES,
    kp_common,
    unicorn_available,
)
from .rf_bus import VirtualRFBus
from .tier1_ad100 import AD100Tier1Node
from .tier1_ad200 import AD200Tier1Node
from .tier1_x3 import X3Tier1Node
from .tier2_uc import Tier2UnicornNode
from .tier3_model import BaseSimNode, ProtocolModelNode

DEFAULT_KEY = 0xD798
_SAFE_NODE_ID = re.compile(r"^[0-9A-Za-z_.-]{1,64}$")


class SimError(Exception):
    """带 HTTP 状态码的模拟器业务错误。"""

    def __init__(self, message: str, status: int = 400, **extra):
        super().__init__(message)
        self.status = status
        self.extra = extra


# 4 套预设影棚定义
PRESET_DEFS: dict[str, dict[str, Any]] = {
    "key_isolation": {
        "id": "key_isolation",
        "name": "防串闪密钥隔离对比",
        "description": "路人原厂 X2T-C（ID=5）引闪只能闪原厂 AD200，无法穿透我的密钥灯 AD100（CC2500 硬件 SYNC 拦截）；我的 X3-C 开启密钥后可精准控制密钥灯。",
        "nodes": [
            {
                "node_id": "x3c-mine",
                "device_id": "x3c",
                "label": "我的 X3-C (密钥开)",
                "firmware_mode": "patched",
                "key_enabled": True,
                "channel": 1,
                "rf_id": 5,
            },
            {
                "node_id": "x2tc-stranger",
                "device_id": "x2tc",
                "label": "路人 X2T-C (原厂)",
                "firmware_mode": "original",
                "key_enabled": False,
                "channel": 1,
                "rf_id": 5,
            },
            {
                "node_id": "ad100-mine",
                "device_id": "ad100",
                "label": "我的 AD100 (密钥灯)",
                "firmware_mode": "patched",
                "key_enabled": True,
                "channel": 1,
                "rf_id": 5,
                "group": "A",
                "power": "1/16",
            },
            {
                "node_id": "ad200-public",
                "device_id": "ad200",
                "label": "普通 AD200 (原厂灯)",
                "firmware_mode": "original",
                "key_enabled": False,
                "channel": 1,
                "rf_id": 5,
                "group": "A",
                "power": "1/8",
            },
        ],
    },
    "dual_compat": {
        "id": "dual_compat",
        "name": "双发兼容演示",
        "description": "X3-C 开启密钥模式按一次 TEST，真机固件连续发出「私有密钥帧 + 原厂 ID 兼容帧」，同时引闪密钥灯 AD100 与普通灯 AD200 / V1S！",
        "nodes": [
            {
                "node_id": "x3c-dual",
                "device_id": "x3c",
                "label": "X3-C (双发密钥开)",
                "firmware_mode": "patched",
                "key_enabled": True,
                "channel": 1,
                "rf_id": 5,
            },
            {
                "node_id": "ad100-key",
                "device_id": "ad100",
                "label": "AD100 Pro (密钥开)",
                "firmware_mode": "patched",
                "key_enabled": True,
                "channel": 1,
                "rf_id": 5,
                "group": "A",
                "power": "1/32",
            },
            {
                "node_id": "ad200-orig",
                "device_id": "ad200",
                "label": "AD200 Pro (原厂)",
                "firmware_mode": "original",
                "key_enabled": False,
                "channel": 1,
                "rf_id": 5,
                "group": "A",
                "power": "1/16",
            },
            {
                "node_id": "v1s-normal",
                "device_id": "v1s",
                "label": "V1S (补丁·LIGHT关)",
                "firmware_mode": "patched",
                "key_enabled": False,
                "channel": 1,
                "rf_id": 5,
                "group": "B",
                "power": "1/64",
            },
        ],
    },
    "full_studio": {
        "id": "full_studio",
        "name": "全系多灯多引闪影棚",
        "description": "集齐 Tier-1 全机（X3-C / AD100 / AD200）、Tier-2 机器码（X3Pro / AD300 / V1C / V860III-S / AD200 Pro II）的完整 8 机协同影棚。",
        "nodes": [
            {
                "node_id": "x3c-main",
                "device_id": "x3c",
                "label": "X3-C 主引闪",
                "firmware_mode": "patched",
                "key_enabled": True,
                "channel": 1,
                "rf_id": 5,
            },
            {
                "node_id": "x3pro-sub",
                "device_id": "x3pro",
                "label": "X3 Pro-C 副引闪",
                "firmware_mode": "patched",
                "key_enabled": True,
                "channel": 1,
                "rf_id": 5,
            },
            {
                "node_id": "ad100-key",
                "device_id": "ad100",
                "label": "AD100 Pro (轮廓灯·密钥)",
                "firmware_mode": "patched",
                "key_enabled": True,
                "channel": 1,
                "rf_id": 5,
                "group": "A",
                "power": "1/128",
            },
            {
                "node_id": "ad200-key",
                "device_id": "ad200",
                "label": "AD200 Pro (主灯·F8开)",
                "firmware_mode": "patched",
                "key_enabled": True,
                "channel": 1,
                "rf_id": 5,
                "group": "A",
                "power": "1/8",
            },
            {
                "node_id": "ad300-key",
                "device_id": "ad300",
                "label": "AD300 Pro (补光·F8开)",
                "firmware_mode": "patched",
                "key_enabled": True,
                "channel": 1,
                "rf_id": 5,
                "group": "B",
                "power": "1/16",
            },
            {
                "node_id": "v1c-key",
                "device_id": "v1c",
                "label": "V1C (发丝灯·LIGHT开)",
                "firmware_mode": "patched",
                "key_enabled": True,
                "channel": 1,
                "rf_id": 5,
                "group": "C",
                "power": "1/64",
            },
            {
                "node_id": "v860iiis-pub",
                "device_id": "v860iiis",
                "label": "V860III-S (原厂对比)",
                "firmware_mode": "original",
                "key_enabled": False,
                "channel": 1,
                "rf_id": 5,
                "group": "A",
                "power": "1/32",
            },
            {
                "node_id": "ad200ii-mask",
                "device_id": "ad200proii_mask",
                "label": "AD200 Pro II (遮罩版)",
                "firmware_mode": "patched",
                "key_enabled": True,
                "channel": 1,
                "rf_id": 5,
                "group": "B",
                "power": "1/16",
            },
        ],
    },
    "x2t_vs_x3": {
        "id": "x2t_vs_x3",
        "name": "单发 X2T vs 双发 X3 对比",
        "description": "X2T-S 开启 BEEP 密钥后严格单发私有 SYNC（只闪密钥灯、普通灯被隔离）；X3-S 开启密钥后双发兼容（密钥灯与普通灯同闪）。",
        "nodes": [
            {
                "node_id": "x2ts-single",
                "device_id": "x2ts",
                "label": "X2T-S (单发密钥开)",
                "firmware_mode": "patched",
                "key_enabled": True,
                "channel": 1,
                "rf_id": 5,
            },
            {
                "node_id": "x3s-dual",
                "device_id": "x3s",
                "label": "X3-S (双发密钥开)",
                "firmware_mode": "patched",
                "key_enabled": True,
                "channel": 1,
                "rf_id": 5,
            },
            {
                "node_id": "ad100-key",
                "device_id": "ad100",
                "label": "AD100 Pro (密钥灯)",
                "firmware_mode": "patched",
                "key_enabled": True,
                "channel": 1,
                "rf_id": 5,
                "group": "A",
                "power": "1/16",
            },
            {
                "node_id": "ad200-orig",
                "device_id": "ad200",
                "label": "AD200 Pro (原厂灯)",
                "firmware_mode": "original",
                "key_enabled": False,
                "channel": 1,
                "rf_id": 5,
                "group": "A",
                "power": "1/16",
            },
        ],
    },
}


def parse_sim_key(value: Any, default: int = DEFAULT_KEY) -> int:
    if value is None or value == "":
        return default
    if isinstance(value, int):
        try:
            return kp_common.validate_key(value)
        except kp_common.PatchError as exc:
            raise SimError(str(exc), status=400)
    text = str(value).strip()
    if not text:
        return default
    try:
        return kp_common.key_from_text(text)
    except kp_common.PatchError as exc:
        raise SimError(str(exc), status=400)


class StudioSimManager:
    """全系（14 + 100+ 官网扩展）设备硬件模拟器影棚总控。"""

    def __init__(self, default_key: int = DEFAULT_KEY):
        self._lock = threading.RLock()
        self.store = FirmwareStore()
        self.bus = VirtualRFBus(maxlen=500)
        self._nodes: OrderedDict[str, BaseSimNode] = OrderedDict()
        self._counters: dict[str, int] = {}
        self.default_key = parse_sim_key(default_key)
        self.active_preset: str | None = None

    # ---- 目录与整体状态 ----
    def list_catalog(self) -> dict[str, Any]:
        presets = [
            {
                "id": p["id"],
                "name": p["name"],
                "description": p["description"],
                "node_count": len(p["nodes"]),
                "devices": [n["device_id"] for n in p["nodes"]],
            }
            for p in PRESET_DEFS.values()
        ]
        devices_list = self.store.list_catalog()
        return {
            "ok": True,
            "unicorn_available": unicorn_available(),
            "device_count": len(devices_list),
            "devices": devices_list,
            "presets": presets,
            "channels": protocol.channel_catalog(),
            "default_key": "0x%04X" % self.default_key,
        }

    # 兼容既有方法名
    catalog = list_catalog

    def studio_state(self) -> dict[str, Any]:
        with self._lock:
            nodes_snap = [n.snapshot() for n in self._nodes.values()]
            preset = self.active_preset
            dkey = self.default_key
        return {
            "ok": True,
            "active_preset": preset,
            "default_key": "0x%04X" % dkey,
            "nodes": nodes_snap,
            "rf_stats": self.bus.stats(),
            "rf_recent": self.bus.get_log(limit=40),
        }

    # ---- 节点工厂（零硬编码白名单，自动支持 100+ 新设备）----
    def _next_node_id(self, device_id: str) -> str:
        n = self._counters.get(device_id, 0) + 1
        while ("%s-%d" % (device_id, n)) in self._nodes:
            n += 1
        self._counters[device_id] = n
        return "%s-%d" % (device_id, n)

    def _instantiate_node(self, node_id: str, device_id: str, kwargs: dict[str, Any]) -> BaseSimNode:
        mod = self.store.get_module(device_id)
        if mod is None:
            known = set(self.store.device_ids())
            if device_id not in known:
                raise SimError("未知设备: %s" % device_id, status=400)
            raise SimError("设备模块加载失败: %s" % device_id, status=500)

        has_uc = unicorn_available()
        has_fw = self.store.get_original(device_id) is not None
        tier, _exec_mode, uc_cap = self.store.classify_execution(device_id, has_fw, has_uc, mod=mod)

        if tier == 1 and device_id in TIER1_DEVICES:
            if device_id == "ad100":
                return AD100Tier1Node(node_id, self.store, **kwargs)
            if device_id == "ad200":
                return AD200Tier1Node(node_id, self.store, **kwargs)
            if device_id in ("x3c", "x3s"):
                return X3Tier1Node(node_id, device_id, self.store, **kwargs)

        if tier == 2 and uc_cap is not None:
            try:
                return Tier2UnicornNode(node_id, device_id, self.store, **kwargs)
            except Exception as exc:  # noqa: BLE001 — 新接入设备动态适配容错降级
                return ProtocolModelNode(
                    node_id,
                    device_id,
                    self.store,
                    fallback_reason="Unicorn 适配器回退 (%s)，使用精确协议数学模型" % exc,
                    **kwargs,
                )

        if not has_uc:
            reason = "当前 Python 环境未安装 Unicorn，降级为精确协议数学模型"
        elif not has_fw:
            path = self.store.resolve_image_path(device_id) or device_id
            reason = "原厂固件未就位 (%s)，降级为精确协议数学模型" % path
        else:
            reason = "设备模块未导出 Unicorn 执行钩子，按 DEVICE 元数据运行精确协议数学模型"
        return ProtocolModelNode(node_id, device_id, self.store, fallback_reason=reason, **kwargs)

    def add_node(self, spec: dict[str, Any]) -> dict[str, Any]:
        device_id = str(spec.get("device_id") or spec.get("device") or "").strip().lower()
        if not device_id:
            raise SimError("缺少 device_id 参数", status=400)

        key_int = parse_sim_key(spec.get("key"), default=self.default_key)
        fw_mode = str(spec.get("firmware_mode") or "patched").strip().lower()
        key_en = bool(spec.get("key_enabled", fw_mode == "patched"))
        node_kwargs: dict[str, Any] = {
            "label": spec.get("label"),
            "firmware_mode": fw_mode,
            "key": key_int,
            "key_enabled": key_en,
            "channel": spec.get("channel", 1),
            "rf_id": spec.get("rf_id", spec.get("id", 5)),
            "group": spec.get("group"),
            "power": spec.get("power", "1/16"),
            "mode": spec.get("mode", "M"),
            "beeper": spec.get("beeper", True),
            "modeling_lamp": spec.get("modeling_lamp", False),
            "muted": spec.get("muted", False),
            "options": spec.get("options"),
        }

        with self._lock:
            req_id = spec.get("node_id")
            if req_id:
                node_id = str(req_id).strip()
                if not _SAFE_NODE_ID.match(node_id):
                    raise SimError("非法 node_id: %r" % req_id, status=400)
                if node_id in self._nodes:
                    raise SimError("node_id 已存在: %s" % node_id, status=409)
            else:
                node_id = self._next_node_id(device_id)

        # 实例化可能耗时 0.2s（AD100/AD200 启动），避免长时间持有全局锁
        node = self._instantiate_node(node_id, device_id, node_kwargs)
        led_patch = {}
        for lk in ("led_dim", "led_saved_dim", "led_cct", "led_flash_mode"):
            if lk in spec and spec[lk] is not None:
                led_patch[lk] = spec[lk]
        if led_patch:
            node.configure(led_patch)
        with self._lock:
            if node_id in self._nodes:
                node.close()
                raise SimError("node_id 并发冲突: %s" % node_id, status=409)
            self._nodes[node_id] = node
            snap = node.snapshot()
        return {"ok": True, "node": snap}

    def _get_node(self, node_id: str) -> BaseSimNode:
        with self._lock:
            node = self._nodes.get(node_id)
        if node is None:
            raise SimError("节点不存在: %s" % node_id, status=404)
        return node

    def remove_node(self, node_id: str) -> dict[str, Any]:
        with self._lock:
            node = self._nodes.pop(node_id, None)
        if node is None:
            raise SimError("节点不存在: %s" % node_id, status=404)
        node.close()
        return {"ok": True, "deleted": node_id}

    def load_preset(self, preset_id: str, key: Any = None) -> dict[str, Any]:
        pid = str(preset_id or "").strip().lower()
        preset = PRESET_DEFS.get(pid)
        if preset is None:
            raise SimError(
                "未知预设: %s（可选: %s）" % (pid, ", ".join(PRESET_DEFS.keys())),
                status=400,
            )
        key_int = parse_sim_key(key, default=self.default_key)

        with self._lock:
            old_nodes = list(self._nodes.values())
            self._nodes.clear()
            self._counters.clear()
            self.default_key = key_int
            self.active_preset = pid
        for old in old_nodes:
            old.close()
        self.bus.clear()

        created: list[dict[str, Any]] = []
        for nspec in preset["nodes"]:
            item = dict(nspec)
            item["key"] = key_int
            res = self.add_node(item)
            created.append(res["node"])

        return {
            "ok": True,
            "preset": {
                "id": preset["id"],
                "name": preset["name"],
                "description": preset["description"],
                "key": "0x%04X" % key_int,
            },
            "nodes": created,
            "rf_stats": self.bus.stats(),
        }

    def update_node_config(self, node_id: str, cfg: dict[str, Any]) -> dict[str, Any]:
        node = self._get_node(node_id)
        clean = dict(cfg or {})
        if "key" in clean and clean["key"] is not None:
            clean["key"] = parse_sim_key(clean["key"], default=node.key)
        if "id" in clean and "rf_id" not in clean:
            clean["rf_id"] = clean["id"]
        node.configure(clean)
        return {"ok": True, "node": node.snapshot()}

    def node_action(self, node_id: str, action: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        node = self._get_node(node_id)
        try:
            out = node.perform_action(action, params or {})
        except ValueError as exc:
            raise SimError(str(exc), status=400)

        frames: list[dict[str, Any]] = []
        tx_burst = out.get("tx_burst") or []
        if tx_burst:
            with self._lock:
                all_nodes = list(self._nodes.values())
            for item in tx_burst:
                frame = self.bus.broadcast(
                    node,
                    channel=node.channel,
                    sync=item["sync"],
                    payload=item["payload"],
                    nodes=all_nodes,
                    burst_tag=item.get("burst_tag", "single"),
                    uc_source=item.get("uc_source", node.exec_mode),
                    tx_trace=item.get("trace"),
                )
                frames.append(frame)

        with self._lock:
            nodes_snap = [n.snapshot() for n in self._nodes.values()]
        return {
            "ok": True,
            "node": node.snapshot(),
            "action_result": out.get("result") or {},
            "frames": frames,
            "nodes": nodes_snap,
            "rf_stats": self.bus.stats(),
        }

    def node_screen(self, node_id: str, fmt: str = "json", **kwargs) -> tuple[Any, str]:
        node = self._get_node(node_id)
        return node.get_screen(fmt=fmt, **kwargs)

    def node_mcu(self, node_id: str, cmd: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        node = self._get_node(node_id)
        res = node.mcu_command(cmd, params or {})
        res["node"] = node.snapshot()
        return res

    def rf_log(self, limit: int = 100, since_seq: int = 0) -> dict[str, Any]:
        return {
            "ok": True,
            "frames": self.bus.get_log(limit=limit, since_seq=since_seq),
            "stats": self.bus.stats(),
        }

    def rf_clear(self) -> dict[str, Any]:
        self.bus.clear()
        return {"ok": True, "stats": self.bus.stats()}

    def close(self) -> None:
        with self._lock:
            nodes = list(self._nodes.values())
            self._nodes.clear()
        for n in nodes:
            try:
                n.close()
            except Exception:  # noqa: BLE001
                pass
        self.store.clear_cache()
