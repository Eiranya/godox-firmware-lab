# -*- coding: utf-8 -*-
"""允许通过 `python -m flasher ...` 运行统一刷机命令行工具。"""
from flasher.godox_flash import main

if __name__ == "__main__":
    raise SystemExit(main())
