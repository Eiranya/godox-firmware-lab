#!/usr/bin/env bash
# ============================================================
#  X3-C 固件调试模拟机 · macOS 一键停止
#  ------------------------------------------------------------
#  行为对齐 devices/x3c/emu/stop_x3_sim.ps1：
#    只停止「能确认是本项目 web_server.py」的进程，绝不用裸 kill / pkill -f python，
#    以免误杀其他 Python 服务。来源有两处：
#      1) 端口 18765 的 LISTEN 者；
#      2) $TMPDIR/x3sim.pid 里记录的 PID。
#
#  进程身份确认（按顺序）：
#    a) `ps -o command=` 输出包含 web_server.py（与 .ps1 的 CommandLine 判断等价）；
#    b) ps 不可用时（受限沙箱可能返回 EPERM）退化为双重确认：
#       该 PID 确实在监听 18765，且 /api/health 自报 service=X3C-Sim。
#    两者都不成立 -> 跳过并提示，绝不杀。
#
#  用法：
#      bash scripts/stop_x3_sim.sh
# ============================================================
set -uo pipefail

PORT="${PORT:-18765}"
URL="http://127.0.0.1:$PORT/"
PID_FILE="${TMPDIR:-/tmp}/x3sim.pid"
KILLED=()

cmdline_of() {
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

listening_pid() {
  lsof -nP -iTCP:"$1" -sTCP:LISTEN -t 2>/dev/null | head -n 1
}

is_our_server_fallback() {
  local pid="$1"
  [ "$pid" = "$(listening_pid "$PORT")" ] || return 1
  curl -fsS --max-time 3 --noproxy '*' "${URL}api/health" 2>/dev/null \
    | grep -q '"service": *"X3C-Sim"'
}

stop_pid() {
  local pid="$1"
  case " ${KILLED[*]:-} " in
    *" $pid "*) return 0 ;;
  esac

  if is_our_server "$pid"; then
    :  # 命令行确认，放行
  elif is_our_server_fallback "$pid"; then
    # fallback 是无条件生效的双确认（不限 ps 不可用），文案要按实际原因区分
    if ps_available; then
      printf '[信息] PID %s 的 cmdline 未匹配 web_server.py，但「监听 %s + /api/health(service=X3C-Sim)」双确认命中，继续停止\n' "$pid" "$PORT"
    else
      printf '[信息] ps 不可用，改由「监听 %s + /api/health(service=X3C-Sim)」双确认通过，停止 PID %s\n' "$PORT" "$pid"
    fi
  else
    local cmd
    cmd="$(cmdline_of "$pid")"
    if [ -z "$cmd" ]; then
      printf '[跳过] PID %s 无法读取命令行（ps 不可用或进程已退出），不动它。\n' "$pid"
    else
      printf '[跳过] PID %s 的命令行不含 web_server.py（%s），不动它。\n' "$pid" "$cmd"
    fi
    return 0
  fi

  kill -TERM "$pid" 2>/dev/null || true
  local i=0
  while [ "$i" -lt 20 ]; do
    if ! kill -0 "$pid" 2>/dev/null; then
      break
    fi
    sleep 0.2
    i=$((i + 1))
  done
  if kill -0 "$pid" 2>/dev/null; then
    if is_our_server "$pid" || is_our_server_fallback "$pid"; then
      kill -KILL "$pid" 2>/dev/null || true
    fi
  fi
  KILLED+=("$pid")
}

# ------------------------------------------------------------
# 1) 端口监听者
# ------------------------------------------------------------
PORT_PID="$(listening_pid "$PORT")"
if [ -n "$PORT_PID" ]; then
  stop_pid "$PORT_PID"
fi

# ------------------------------------------------------------
# 2) 记录过的 PID
# ------------------------------------------------------------
if [ -f "$PID_FILE" ]; then
  PID2="$(head -n 1 "$PID_FILE" | tr -d '[:space:]')"
  if printf '%s' "$PID2" | grep -Eq '^[0-9]+$'; then
    stop_pid "$PID2"
  fi
  rm -f "$PID_FILE"
fi

# ------------------------------------------------------------
# 3) 结果
# ------------------------------------------------------------
if [ "${#KILLED[@]}" -gt 0 ]; then
  printf '[已停止] X3-C 模拟机后端 PID: %s\n' "$(printf '%s, ' "${KILLED[@]}" | sed 's/, $//')"
else
  printf '[提示] 没有找到正在运行的 X3-C 模拟机后端 (端口 %s)\n' "$PORT"
fi
printf '       浏览器页面可以直接关闭。\n'
