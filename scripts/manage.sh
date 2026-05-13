#!/usr/bin/env bash
# ============================================================
# scripts/manage.sh
# Service lifecycle manager for YoloPestTrap
#
# Usage:
#   ./scripts/manage.sh {start|stop|restart|status} {detection|server|all}
#
# Examples:
#   ./scripts/manage.sh start all
#   ./scripts/manage.sh restart detection
#   ./scripts/manage.sh status
# ============================================================

set -euo pipefail

# ── Configuration ────────────────────────────────────────────
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# Auto-detect local venv
if [ -f "$PROJECT_DIR/venv/bin/python3" ]; then
    PYTHON_BIN="$PROJECT_DIR/venv/bin/python3"
else
    PYTHON_BIN="python3"
fi

LOG_DIR="$PROJECT_DIR/logs"

DETECTION_SCRIPT="$PROJECT_DIR/detection/detection_main.py"
WEBSERVER_MODULE="server.main"

DET_PID_FILE="/tmp/pest_trap_detection.pid"
WEB_PID_FILE="/tmp/pest_trap_server.pid"

DET_LOG="$LOG_DIR/detection.log"
WEB_LOG="$LOG_DIR/server.log"

# ── Colours ──────────────────────────────────────────────────
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'
CYAN='\033[0;36m'; BOLD='\033[1m'; NC='\033[0m'

info()    { echo -e "${CYAN}[INFO]${NC}  $*"; }
ok()      { echo -e "${GREEN}[OK]${NC}    $*"; }
warn()    { echo -e "${YELLOW}[WARN]${NC}  $*"; }
err()     { echo -e "${RED}[ERR]${NC}   $*"; }

# ── PID helpers ───────────────────────────────────────────────
is_running() {
  local pid_file="$1"
  [[ -f "$pid_file" ]] && kill -0 "$(cat "$pid_file")" 2>/dev/null
}

write_pid() { echo "$1" > "$2"; }

stop_service() {
  local name="$1" pid_file="$2"
  if is_running "$pid_file"; then
    local pid; pid=$(cat "$pid_file")
    info "Stopping $name (PID $pid)…"
    kill "$pid" 2>/dev/null || true
    # Wait up to 5 s for process to exit
    local i=0
    while kill -0 "$pid" 2>/dev/null && (( i < 10 )); do
      sleep 0.5; (( i++ )) || true
    done
    kill -0 "$pid" 2>/dev/null && kill -9 "$pid" 2>/dev/null || true
    rm -f "$pid_file"
    ok "$name stopped."
  else
    warn "$name is not running (no PID file or stale PID)."
    rm -f "$pid_file"
  fi
}

# ── Start functions ───────────────────────────────────────────
start_detection() {
  if is_running "$DET_PID_FILE"; then
    warn "Detection engine already running (PID $(cat "$DET_PID_FILE"))."
    return
  fi
  mkdir -p "$LOG_DIR"
  # Overwrite log for fresh start
  echo "--- NEW START $(date) ---" > "$DET_LOG"
  echo "Using Python: $PYTHON_BIN" >> "$DET_LOG"
  
  info "Starting detection engine..."
  nohup "$PYTHON_BIN" -u "$DETECTION_SCRIPT" >> "$DET_LOG" 2>&1 &
  write_pid $! "$DET_PID_FILE"
  sleep 1
  if is_running "$DET_PID_FILE"; then
    ok "Detection engine started (PID $(cat "$DET_PID_FILE"))."
  else
    err "Detection engine failed to start. Check $DET_LOG"
  fi
}

start_server() {
  if is_running "$WEB_PID_FILE"; then
    warn "Web server already running (PID $(cat "$WEB_PID_FILE"))."
    return
  fi
  mkdir -p "$LOG_DIR"
  
  # Pre-flight check: Verify FastAPI is present in the venv
  if ! "$PYTHON_BIN" -c "import fastapi" >/dev/null 2>&1; then
    err "FastAPI not found in $PYTHON_BIN! venv might be corrupt."
    return 1
  fi

  # Overwrite log for fresh start
  echo "--- NEW START $(date) ---" > "$WEB_LOG"
  echo "Using Python: $PYTHON_BIN" >> "$WEB_LOG"

  info "Starting web server..."
  nohup "$PYTHON_BIN" -u -m "$WEBSERVER_MODULE" >> "$WEB_LOG" 2>&1 &
  write_pid $! "$WEB_PID_FILE"
  sleep 1
  if is_running "$WEB_PID_FILE"; then
    ok "Web server started (PID $(cat "$WEB_PID_FILE"))."
  else
    err "Web server failed to start. Check $WEB_LOG"
  fi
}

# ── Status ────────────────────────────────────────────────────
print_status() {
  echo ""
  echo -e "${BOLD}═══ YoloPestTrap Service Status ═══${NC}"
  if is_running "$DET_PID_FILE"; then
    local pid; pid=$(cat "$DET_PID_FILE")
    echo -e "  Detection Engine : ${GREEN}RUNNING${NC} (PID $pid)"
    ps -p "$pid" -o pid,pcpu,pmem,etime --no-headers 2>/dev/null | \
      awk '{printf "  └─ CPU: %s%%  MEM: %s%%  Uptime: %s\n", $2, $3, $4}' || true
  else
    echo -e "  Detection Engine : ${RED}STOPPED${NC}"
  fi

  if is_running "$WEB_PID_FILE"; then
    local pid; pid=$(cat "$WEB_PID_FILE")
    echo -e "  Web Server       : ${GREEN}RUNNING${NC} (PID $pid)"
    ps -p "$pid" -o pid,pcpu,pmem,etime --no-headers 2>/dev/null | \
      awk '{printf "  └─ CPU: %s%%  MEM: %s%%  Uptime: %s\n", $2, $3, $4}' || true
  else
    echo -e "  Web Server       : ${RED}STOPPED${NC}"
  fi
  echo ""
}

# ── Dispatch ──────────────────────────────────────────────────
CMD="${1:-status}"
TARGET="${2:-all}"

cd "$PROJECT_DIR"

case "$CMD" in
  start)
    case "$TARGET" in
      detection) start_detection ;;
      server)    start_server ;;
      all)       start_detection; start_server ;;
      *) err "Unknown target: $TARGET. Use detection|server|all"; exit 1 ;;
    esac ;;

  stop)
    case "$TARGET" in
      detection) stop_service "Detection engine" "$DET_PID_FILE" ;;
      server)    stop_service "Web server" "$WEB_PID_FILE" ;;
      all)
        stop_service "Detection engine" "$DET_PID_FILE"
        stop_service "Web server" "$WEB_PID_FILE" ;;
      *) err "Unknown target: $TARGET"; exit 1 ;;
    esac ;;

  restart)
    case "$TARGET" in
      detection)
        stop_service "Detection engine" "$DET_PID_FILE"
        sleep 1; start_detection ;;
      server)
        stop_service "Web server" "$WEB_PID_FILE"
        sleep 1; start_server ;;
      all)
        stop_service "Detection engine" "$DET_PID_FILE"
        stop_service "Web server" "$WEB_PID_FILE"
        sleep 1
        start_detection; start_server ;;
      *) err "Unknown target: $TARGET"; exit 1 ;;
    esac ;;

  status) print_status ;;

  *)
    echo "Usage: $0 {start|stop|restart|status} {detection|server|all}"
    exit 1 ;;
esac
