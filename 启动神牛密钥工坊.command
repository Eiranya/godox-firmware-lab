#!/bin/zsh
# ============================================================
#  神牛密钥工坊 · macOS 双击启动器
#  ------------------------------------------------------------
#  对齐 Windows 侧的「启动神牛密钥工坊.bat」：
#    1. 没有 .venv 就先建虚拟环境并安装 requirements.txt；
#    2. 在 18780–18799 里用 Python socket.bind 探第一个空闲端口；
#    3. 启动 studio/server.py --host 127.0.0.1 --port <port> --open。
#  失败时打印可读错误并等待用户按键，避免窗口一闪而过（模拟 .bat 的 pause）。
#
#  只加不改：本文件是 macOS 新增入口，不触碰任何 Windows 启动链。
# ============================================================
set -e

# ------------------------------------------------------------
# 失败处理：打印原因 -> 等按键 -> 非 0 退出（等价于 .bat 的 pause）
# 定义在 cd 之前：`dirname` 缺失导致 cd 失败时也要能打可读错误
# ------------------------------------------------------------
abort() {
  printf '\n%s\n\n' "$1" >&2
  # 只有从终端双击（stdin 是 tty）时才等按键；管道/CI 下直接退出，避免卡住无人值守进程
  if [ -t 0 ]; then
    printf '按任意键关闭此窗口 ...'
    # zsh: read -k 1 读单个字符；EOF 时不让 set -e 直接炸掉
    read -k 1 || true
    printf '\n'
  fi
  exit 1
}

SCRIPT_DIR="$(dirname "$0")"
# 不校验的话，PATH 里没有 dirname 时 REPO_ROOT 会变成错误的路径，后续报错里全是误导信息
cd "$SCRIPT_DIR" || abort "[错误] 无法进入脚本所在目录: ${SCRIPT_DIR:-<空>}"

REPO_ROOT="$PWD"
PY="$REPO_ROOT/.venv/bin/python"
REQ="$REPO_ROOT/requirements.txt"
SERVER="$REPO_ROOT/studio/server.py"
PORT_FIRST=18780
PORT_LAST=18799

# ------------------------------------------------------------
# 在 18780..18799 里找第一个能 bind 的空闲端口（不用 netstat）
# 成功打印端口号；全被占用则打印空并返回非 0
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

echo "============================================================"
echo "  神牛密钥工坊 (Godox Key Studio) · macOS 启动器"
echo "============================================================"
echo

# ------------------------------------------------------------
# 1) 准备 Python 环境（已存在则跳过，做到可重复执行）
# ------------------------------------------------------------
if [ ! -x "$PY" ]; then
  echo "[信息] 未发现 .venv，开始首次准备 ..."
  if ! command -v python3 >/dev/null 2>&1; then
    abort "[错误] 未检测到 python3。请先安装 Python 3.10+（推荐：brew install python@3.13，或从 python.org 下载安装包）。"
  fi

  echo "[信息] 创建虚拟环境 .venv ..."
  if ! python3 -m venv "$REPO_ROOT/.venv"; then
    abort "[错误] 创建虚拟环境失败。若提示缺少 ensurepip，请先安装完整版 Python（python.org 安装包或 brew install python）。"
  fi
  PY="$REPO_ROOT/.venv/bin/python"
  if [ ! -x "$PY" ]; then
    abort "[错误] 虚拟环境创建后仍找不到 $PY，请删除 .venv 后重试。"
  fi

  echo "[信息] 安装依赖（capstone / unicorn / pillow）..."
  "$PY" -m pip install --upgrade pip || echo "[提示] pip 自更新失败，继续尝试安装依赖。"
  if ! "$PY" -m pip install -r "$REQ"; then
    abort "[错误] 依赖安装失败。请检查网络后重试，或手动执行：$PY -m pip install -r \"$REQ\""
  fi

  # hidapi 只被 mac 原生刷写器（tools/macflash）使用；装不上不影响密钥工坊 UI
  "$PY" -m pip install -q hidapi \
    || echo "[提示] hidapi 安装失败：密钥工坊可正常使用，但 tools/macflash 刷写器暂不可用（可稍后执行 $PY -m pip install hidapi）。"
fi

echo "[信息] Python : $PY"

# ------------------------------------------------------------
# 2) 选端口：PORT 环境变量优先（与 scripts/start_studio.sh 一致），
#    否则在 18780..18799 里找第一个可 bind 的空闲端口
# ------------------------------------------------------------
if [ -n "${PORT:-}" ]; then
  case "$PORT" in
    *[!0-9]*|'') abort "[错误] PORT 必须是纯数字端口，收到：$PORT" ;;
  esac
else
  if ! PORT="$(find_free_port)"; then
    abort "[错误] 端口 $PORT_FIRST–$PORT_LAST 全部被占用，无法启动本地服务。请释放端口或用 PORT=<端口> 指定后重试。"
  fi
fi

echo "[信息] 监听端口: $PORT"
echo "[信息] 启动后将自动在默认浏览器打开 http://127.0.0.1:$PORT/"
echo "[提示] 关闭本窗口或按 Ctrl+C 即可停止本地服务。"
echo

# ------------------------------------------------------------
# 3) 启动服务（前台运行，Ctrl+C 即停）
# ------------------------------------------------------------
set +e
"$PY" "$SERVER" --host 127.0.0.1 --port "$PORT" --open
EXIT_CODE=$?
set -e

if [ "$EXIT_CODE" -ne 0 ]; then
  abort "[异常] 服务已退出，错误码: $EXIT_CODE"
fi
