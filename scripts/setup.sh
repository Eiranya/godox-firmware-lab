#!/usr/bin/env bash
# ============================================================
#  神牛固件研究工坊 · macOS 环境准备脚本
#  ------------------------------------------------------------
#  对齐 Windows 侧 tools/setup.ps1 的 -UseSystem 分支（用系统 Python，
#  不下载便携运行时）：
#     1. 建仓库内 .venv（已存在则复用）；
#     2. pip install -r requirements.txt；
#     3. 顺带安装 tools/macflash 需要的 hidapi（可选，失败只提示）；
#     4. 打印下一步命令。
#
#  用法（仓库根目录或任意位置均可）：
#      bash scripts/setup.sh
#  可重复执行，第二次只会做增量安装。
# ============================================================
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENV="$ROOT/.venv"
PY="$VENV/bin/python"
REQ="$ROOT/requirements.txt"

step() { printf '[setup] %s\n' "$*"; }

step "仓库根目录: $ROOT"

# ------------------------------------------------------------
# 1) 虚拟环境
# ------------------------------------------------------------
if [ ! -x "$PY" ]; then
  if ! command -v python3 >/dev/null 2>&1; then
    step "错误: 未检测到 python3，请先安装 Python 3.10+（brew install python@3.13 或 python.org 安装包）"
    exit 1
  fi
  step "创建虚拟环境 $VENV ..."
  python3 -m venv "$VENV"
else
  step "复用已存在的虚拟环境 $VENV"
fi

if [ ! -x "$PY" ]; then
  step "错误: 虚拟环境创建失败，找不到 $PY"
  exit 1
fi

# ------------------------------------------------------------
# 2) 依赖
# ------------------------------------------------------------
step "升级 pip ..."
"$PY" -m pip install --upgrade pip

step "安装/更新依赖（capstone / unicorn / pillow）..."
"$PY" -m pip install -r "$REQ"

# hidapi 仅 mac 原生刷写器需要；装不上不阻断环境准备
if "$PY" -c 'import hid' >/dev/null 2>&1; then
  step "hidapi 已就绪（tools/macflash 可用）"
else
  step "安装 hidapi（mac 原生刷写器依赖，可选）..."
  if "$PY" -m pip install hidapi; then
    step "hidapi 安装完成"
  else
    step "警告: hidapi 安装失败，tools/macflash 暂不可用（可稍后重试: $PY -m pip install hidapi）"
  fi
fi

# ------------------------------------------------------------
# 3) 下一步
# ------------------------------------------------------------
step "完成。Python: $PY"
step "运行密钥工坊: $PY studio/server.py --port 18780 --open"
step "或直接双击仓库根目录的 启动神牛密钥工坊.command"
