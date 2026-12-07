#!/usr/bin/env bash
# ============================================================
#  神牛密钥工坊 · macOS 命令行启动器
#  ------------------------------------------------------------
#  对齐 Windows 侧 scripts/start_studio.bat 的行为：
#    - 优先用仓库内 .venv 的解释器，否则用系统 python3；
#    - 在 18780–18799 里探第一个空闲端口（Python socket.bind，不用 netstat）；
#    - 打印同样的信息块，然后前台运行 studio/server.py。
#
#  环境变量：
#      PORT=18900 bash scripts/start_studio.sh    # 强制指定端口（不再探测区间）
#
#  用法（任意位置均可）：
#      bash scripts/start_studio.sh
# ============================================================
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SERVER="$ROOT/studio/server.py"
PORT_FIRST=18780
PORT_LAST=18799

# ------------------------------------------------------------
# 1) 选择解释器（与 .bat 的 tools\python\python.exe -> python 逻辑对应）
# ------------------------------------------------------------
if [ -x "$ROOT/.venv/bin/python" ]; then
  PY="$ROOT/.venv/bin/python"
else
  echo "[环境] 未发现 .venv，自动执行 scripts/setup.sh（首次运行一次性，幂等）..." >&2
  if ! bash "$ROOT/scripts/setup.sh"; then
    echo "[错误] setup.sh 失败。请检查输出；也可手动执行 bash scripts/setup.sh 后重试。" >&2
    exit 1
  fi
  PY="$ROOT/.venv/bin/python"
fi

if [ ! -f "$SERVER" ]; then
  echo "[错误] 找不到服务入口: $SERVER" >&2
  exit 1
fi

# ------------------------------------------------------------
# 2) 端口：PORT 环境变量优先，否则在 18780..18799 里找第一个可 bind 的
# ------------------------------------------------------------
find_free_port() {
  "$PY" - "$PORT_FIRST" "$PORT_LAST" <<'PY'
import socket
import sys

first = int(sys.argv[1])
last = int(sys.argv[2])
for port in range(first, last + 1):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", port))
    except OSError:
        continue
    finally:
        sock.close()
    print(port)
    sys.exit(0)
sys.exit(1)
PY
}

if [ -n "${PORT:-}" ]; then
  RESOLVED_PORT="$PORT"
else
  if ! RESOLVED_PORT="$(find_free_port)"; then
    echo "[错误] 端口 $PORT_FIRST–$PORT_LAST 全部被占用，请释放端口或用 PORT=<端口> 指定。" >&2
    exit 1
  fi
fi

# ------------------------------------------------------------
# 3) 信息块（保持与 .bat 一致的样式）
# ------------------------------------------------------------
echo
echo "  Godox Key Studio"
echo "  ================"
echo "  Python : $PY"
echo "  Server : http://127.0.0.1:$RESOLVED_PORT/"
echo

# ------------------------------------------------------------
# 4) 前台启动（Ctrl+C 即停；退出码透传，便于脚本/CI 判断）
# ------------------------------------------------------------
exec "$PY" "$SERVER" --host 127.0.0.1 --port "$RESOLVED_PORT"
