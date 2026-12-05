#!/usr/bin/env bash
# ============================================================
#  X3-C 固件调试模拟机 · macOS 一键启动
#  ------------------------------------------------------------
#  行为对齐 devices/x3c/emu/start_x3_sim.ps1（不是逐行翻译）：
#    1. 端口固定 18765（可用 PORT 覆盖）；
#    2. 端口已被「本项目的 web_server.py」监听且 /api/health 正常 -> 直接复用；
#       被本项目的陈旧实例占用但无响应 -> 校验进程身份后清理并重启；
#       被别的程序占用 -> 报错退出，绝不误杀；
#    3. 否则后台启动 web_server.py，PID 写入 $TMPDIR/x3sim.pid；
#    4. 等 /api/health 就绪（最多 60 s），最后打开浏览器。
#
#  进程身份校验（macOS 无 Get-CimInstance CommandLine）：
#    - 首选 `ps -o command=` 判断命令行是否包含 web_server.py（与 .ps1 语义一致）；
#    - 若 ps 不可用（例如受限沙箱返回 EPERM），退化为
#      「该 PID 正在监听 18765 且 /api/health 返回 service=X3C-Sim」双重确认，
#      两者同时成立才认作本项目后端。
#
#  用法：
#      bash scripts/start_x3_sim.sh
#      PORT=18766 bash scripts/start_x3_sim.sh
# ============================================================
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SERVER="$ROOT/devices/x3c/emu/web_server.py"
PORT="${PORT:-18765}"
URL="http://127.0.0.1:$PORT/"
PID_FILE="${TMPDIR:-/tmp}/x3sim.pid"
LOG_FILE="${TMPDIR:-/tmp}/x3sim-backend.log"

info() { printf '%s\n' "$*"; }
err()  { printf '%s\n' "$*" >&2; }

listening_pid() {
  # 只查 LISTEN 状态的监听者 PID（macOS 自带 lsof）
  lsof -nP -iTCP:"$1" -sTCP:LISTEN -t 2>/dev/null | head -n 1
}

cmdline_of() {
  # 完整命令行；无权限/进程不存在时输出空
  ps -o command= -p "$1" 2>/dev/null | head -n 1
}

ps_available() {
  ps -o command= -p $$ >/dev/null 2>&1
}

is_our_server() {
  case "$(cmdline_of "$1")" in
    *web_server.py*) return 0 ;;
    *) return 1 ;;
  esac
}

health_json() {
  curl -fsS --max-time 3 --noproxy '*' "${URL}api/health" 2>/dev/null
}

health_ok() {
  health_json | grep -q '"ok"'
}

health_is_x3sim() {
  health_json | grep -q '"service": *"X3C-Sim"'
}

# 双重确认：监听 18765 的 PID + health 自报 service=X3C-Sim（ps 不可用时的兜底）
is_our_server_fallback() {
  local pid="$1"
  [ "$pid" = "$(listening_pid "$PORT")" ] || return 1
  health_is_x3sim
}

stop_our_server() {
  # 只在「进程身份确认」的前提下结束进程
  local pid="$1"
  if ! is_our_server "$pid" && ! is_our_server_fallback "$pid"; then
    err "[警告] 无法确认 PID $pid 是本项目 web_server.py，拒绝结束它。"
    return 1
  fi
  kill -TERM "$pid" 2>/dev/null || true
  local i=0
  while [ "$i" -lt 20 ]; do
    if ! kill -0 "$pid" 2>/dev/null; then
      return 0
    fi
    sleep 0.2
    i=$((i + 1))
  done
  if is_our_server "$pid" || is_our_server_fallback "$pid"; then
    kill -KILL "$pid" 2>/dev/null || true
  fi
  return 0
}

# ------------------------------------------------------------
# 0) 前置检查
# ------------------------------------------------------------
info '============================================='
info '  Godox X3-C v1.38 固件调试模拟机  一键启动'
info '============================================='

if [ -x "$ROOT/.venv/bin/python" ]; then
  PY="$ROOT/.venv/bin/python"
else
  info "[环境] 未发现 .venv，自动执行 scripts/setup.sh（首次运行一次性，幂等）..."
  if ! bash "$ROOT/scripts/setup.sh"; then
    err "[错误] setup.sh 失败。请检查输出；也可手动执行 bash scripts/setup.sh 后重试"
    exit 1
  fi
  PY="$ROOT/.venv/bin/python"
fi

if [ ! -f "$SERVER" ]; then
  err "[错误] 找不到后端: $SERVER"
  exit 1
fi

command -v lsof >/dev/null 2>&1 || { err "[错误] 缺少 lsof，无法安全探测端口占用"; exit 1; }
command -v curl >/dev/null 2>&1 || { err "[错误] 缺少 curl，无法探测 /api/health"; exit 1; }

# ------------------------------------------------------------
# 1) 后端：已在运行且健康则复用，否则启动（先精确清理本项目的陈旧实例）
# ------------------------------------------------------------
NEED_START=1
EXISTING_PID="$(listening_pid "$PORT")"

if [ -n "$EXISTING_PID" ]; then
  if health_ok && health_is_x3sim; then
    info "[后端] 已在运行且健康 (PID $EXISTING_PID), 直接复用"
    NEED_START=0
  elif is_our_server "$EXISTING_PID" || is_our_server_fallback "$EXISTING_PID"; then
    info "[后端] 发现无响应的旧实例 (PID $EXISTING_PID), 清理后重启"
    stop_our_server "$EXISTING_PID"
    sleep 0.3
  elif ! ps_available; then
    err "[错误] 端口 $PORT 被 PID $EXISTING_PID 占用，但当前环境无法读取进程命令行（ps 被拒绝），"
    err "       无法确认它是不是本项目的模拟机后端。为安全起见不做处理。"
    err "       手动确认后可执行：kill $EXISTING_PID   或   换端口：PORT=18766 bash scripts/start_x3_sim.sh"
    exit 1
  else
    err "[错误] 端口 $PORT 被其他程序占用 (PID $EXISTING_PID): $(cmdline_of "$EXISTING_PID")"
    err "       请先关闭该程序, 或改用其他端口（PORT=<端口> bash scripts/start_x3_sim.sh）。"
    exit 1
  fi
fi

if [ "$NEED_START" -eq 1 ]; then
  # 模拟机需要 X3-C 原厂镜像才能启动（machine.py 的 DEFAULT_IMAGE），先给可读提示，
  # 免得白等 60 秒才看到一条 FileNotFoundError。
  X3C_FW="$ROOT/devices/x3c/firmware/X3_C_v1.38_app.bin"
  if [ ! -f "$X3C_FW" ]; then
    err "[错误] 缺少模拟机固件: $X3C_FW"
    err "       请把官方 X3-C v1.38 原厂 app 镜像放到 devices/x3c/firmware/X3_C_v1.38_app.bin"
    err "       （该目录被 .gitignore 忽略；网页端「拉取官方固件」可自动补齐）。"
    exit 1
  fi

  info "[后端] 启动中 ... (端口 $PORT)"
  # nohup + 重定向：脚本退出/关闭终端后模拟机继续跑，由 stop 脚本负责收尾
  nohup "$PY" "$SERVER" --port "$PORT" >"$LOG_FILE" 2>"$LOG_FILE.err" </dev/null &
  STARTED_PID=$!
  printf '%s\n' "$STARTED_PID" >"$PID_FILE"

  READY=0
  BACKEND_DIED=0
  i=0
  while [ "$i" -lt 120 ]; do
    if health_ok; then
      READY=1
      break
    fi
    # fail-fast：后端秒退（缺固件 / 端口冲突 / 导入失败）时不要白等满 60 s
    if ! kill -0 "$STARTED_PID" 2>/dev/null; then
      BACKEND_DIED=1
      break
    fi
    sleep 0.5
    i=$((i + 1))
  done

  if [ "$READY" -ne 1 ]; then
    if [ "$BACKEND_DIED" -eq 1 ]; then
      err "[错误] 后端启动后立即退出（PID $STARTED_PID 已结束）, 日志: $LOG_FILE / $LOG_FILE.err"
    else
      err "[错误] 后端 60 秒内未就绪, 日志: $LOG_FILE / $LOG_FILE.err"
    fi
    # 启动失败：进程已退出则清掉 pid 文件，避免留下死 PID
    if ! kill -0 "$STARTED_PID" 2>/dev/null; then
      rm -f "$PID_FILE"
    fi
    exit 1
  fi
  info "[后端] 已就绪 (PID $STARTED_PID), 日志: $LOG_FILE"
fi

# ------------------------------------------------------------
# 2) 浏览器预览
# ------------------------------------------------------------
info '[预览] 打开浏览器 ...'
open "$URL" >/dev/null 2>&1 || err "[提示] 自动打开浏览器失败，请手动访问 $URL"

info ''
info "  模拟机地址: $URL"
info '  启动后会自动运行约 800 万条指令绘制开机画面, 随后暂停。'
info '  界面: LCD 屏幕 / 寄存器 / 反汇编(断点) / 内存 / 运行控制'
info '  停止: bash scripts/stop_x3_sim.sh'
if [ "$NEED_START" -eq 1 ]; then
  info "  后端 PID 已记录: $PID_FILE"
fi
info ''
