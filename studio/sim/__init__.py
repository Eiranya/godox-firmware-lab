# -*- coding: utf-8 -*-
"""studio/sim — 神牛全系 14 设备统一硬件模拟器后端包。

分层执行架构：
- Tier-1 全机 Unicorn 模拟器：AD100 Pro / AD200 Pro / X3-C / X3-S
  通过 importlib.util.spec_from_file_location 隔离模块名加载，避免 cc2500.py / machine.py 冲突。
- Tier-2 函数级 Unicorn 机器码执行器：AD300 / V1C / V1S / V860IIIC / V860IIIS /
  X3Pro / X3ProS / X2T-C (剥离 G3 容器) / X2T-S / AD200ProII(固件就位时)。
- Tier-3 精确协议数学模型：当设备缺失原厂固件或 Unicorn 不可用时自动降级并显式标注
  exec_mode = "protocol_model"。
"""
from __future__ import annotations

from .manager import SimError, StudioSimManager
from .router import handle_sim_request

__all__ = [
    "SimError",
    "StudioSimManager",
    "handle_sim_request",
]
