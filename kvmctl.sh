#!/bin/bash
# kvmctl: the one switch for the shared keyboard and mouse.
#
#   kvmctl.sh status               settings, launch agent, processes, port owner
#   kvmctl.sh on                   start Deskflow in the configured role
#   kvmctl.sh off                  stop it; this Mac's input controls only this Mac
#   kvmctl.sh role server|client   choose the role (applies on the next "on")
#   kvmctl.sh doctor               health check, exits non-zero on any failure
#   kvmctl.sh rogue                keyboard sharing software running or set up outside this tool
#   kvmctl.sh fingerprint          this machine's certificate fingerprint
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
source "$HERE/lib.sh"

proc_count() { # proc_count server|client
  pgrep -f "[d]eskflow-core $1( |\$)" 2>/dev/null | wc -l | tr -d ' ' || true
}

# PIDs listening on the port, one per line. -b keeps lsof from blocking on a dead network
# mount. lsof only sees your own processes, which is where Deskflow runs.
listener_pids() {
  lsof -b -w -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null | sort -u || true
}
listener_count() { listener_pids | awk 'END {print NR + 0}'; }

# A server that has run out of file descriptors still shows LISTEN, so read its log.
# Connecting to the port to test it could itself use up a descriptor.
server_fd_exhausted() {
  local cutoff
  cutoff="$(date -v-120S '+%Y-%m-%dT%H:%M:%S' 2>/dev/null)" || return 1
  tail -n 400 "$LOG" 2>/dev/null | awk -v cutoff="$cutoff" '
    /Too many open files/ { if (substr($1, 2, 19) >= cutoff) n++ }
    END { exit !(n >= 2) }'
}

# Launch agents other than ours that run keyboard sharing software. Only the program and
# its arguments are read, so a comment or log path mentioning one does not count.
rogue_agents() {
  local plist argv
  for plist in "$HOME/Library/LaunchAgents"/*.plist; do
    [[ -e "$plist" && "$plist" != "$AGENT" ]] || continue
    # Read both keys: a job can have either or both. xml1, because plutil cannot write a
    # lone string such as Program as JSON.
    argv="$(
      plutil -extract ProgramArguments xml1 -o - "$plist" 2>/dev/null || true
      plutil -extract Program xml1 -o - "$plist" 2>/dev/null || true
    )"
    if printf '%s' "$argv" | grep -qiE 'deskflow|synergy|barrier|input-?leap'; then
      printf '%s\n' "$plist"
    fi
  done
}

cmd_rogue() {
  local rc=0 agents legacy cores
  agents="$(rogue_agents)"
  legacy="$(pgrep -xl 'synergys|synergyc|synergy-core|barriers|barrierc|input-leaps|input-leapc' 2>/dev/null || true)"
  cores="$(pgrep -fl "$PROC_RE" 2>/dev/null || true)"
  if [[ -n "$agents" ]]; then
    echo "[FAIL] other launch agents run keyboard sharing software:"
    printf '%s\n' "$agents" | sed 's/^/  /'
    rc=1
  fi
  if [[ -n "$legacy" ]]; then
    echo "[FAIL] other keyboard sharing processes are running:"
    printf '%s\n' "$legacy" | sed 's/^/  /'
    rc=1
  fi
  if [[ -n "$cores" && "$(conf_get BACKEND)" == "off" ]]; then
    echo "[FAIL] BACKEND=off but Deskflow is running:"
    printf '%s\n' "$cores" | sed 's/^/  /'
    rc=1
  fi
  [[ $rc == 0 ]] && echo "[OK] no other keyboard sharing process or launch agent found"
  return $rc
}

cmd_status() {
  load_config
  echo "config:   BACKEND=$BACKEND ROLE=$ROLE SCREEN_NAME=$SCREEN_NAME ($CONF)"
  if launchctl print "$GUI/$LABEL" >/dev/null 2>&1; then echo "agent:    loaded"; else echo "agent:    not loaded"; fi
  printf 'server:   '; pgrep -fl '[d]eskflow-core server( |$)' || echo "none"
  printf 'client:   '; pgrep -fl '[d]eskflow-core client( |$)' || echo "none"
  echo "port $PORT:"
  if [[ "$(listener_count)" == "0" ]]; then echo "  nobody listening"; else echo "  listening, PID $(listener_pids | tr '\n' ' ')"; fi
  echo "log:      $LOG"
}

# True when the running processes are exactly what the configured role requires.
role_is_running() {
  local servers clients listeners server_pid
  servers="$(proc_count server)"
  clients="$(proc_count client)"
  listeners="$(listener_count)"
  if [[ "$ROLE" == "client" ]]; then
    [[ "$clients" == "1" && "$servers" == "0" && "$listeners" == "0" ]]
    return
  fi
  [[ "$servers" == "1" && "$clients" == "0" && "$listeners" == "1" ]] || return 1
  server_pid="$(pgrep -f '[d]eskflow-core server( |$)' || true)"
  [[ "$(listener_pids)" == "$server_pid" ]] && ! server_fd_exhausted
}

cmd_on() {
  load_config
  [[ -f "$AGENT" ]] || die 78 "no launch agent at $AGENT. Run ./install.sh first."
  set_key BACKEND deskflow
  rm -f "$PROBE_CACHE"
  if launchctl print "$GUI/$LABEL" >/dev/null 2>&1; then
    launchctl kickstart -k "$GUI/$LABEL"
  else
    # A job listed in launchd's disabled overrides cannot be bootstrapped until enabled.
    launchctl enable "$GUI/$LABEL"
    launchctl bootstrap "$GUI" "$AGENT"
  fi
  local deadline=$((SECONDS + ${SSAF_START_WAIT_S:-10}))
  while (( SECONDS < deadline )); do
    if role_is_running; then
      echo "[OK] Deskflow is running as $ROLE. Log: $LOG"
      return 0
    fi
    sleep 0.2
  done
  echo "[ERROR] Deskflow did not start as $ROLE in time. Check: tail $LOG" >&2
  [[ "$ROLE" != "client" ]] || echo "        A client waits until $SERVER answers, and keeps retrying." >&2
  return 1
}

# "off" must work even when other settings are wrong, so it does not validate them.
cmd_off() {
  # Stop first and record second, so a config that cannot be written never blocks stopping.
  launchctl bootout "$GUI/$LABEL" 2>/dev/null || true
  stop_deskflow || exit 70
  grep -q '^BACKEND=' "$CONF" 2>/dev/null ||
    die 78 "Deskflow is stopped, but off could not be saved: no BACKEND= line in $CONF"
  set_key BACKEND off
  echo "[OK] off: no Deskflow server or client is running"
}

cmd_role() {
  case "${1:-}" in
    server|client) set_key ROLE "$1"; echo "[OK] run './kvmctl.sh on' to apply" ;;
    *) die 64 "usage: kvmctl.sh role server|client" ;;
  esac
}

cmd_doctor() {
  local rc=0 servers clients listeners
  load_config
  fail() { echo "[FAIL] $*"; rc=1; }
  servers="$(proc_count server)"
  clients="$(proc_count client)"
  listeners="$(listener_count)"
  echo "== doctor: BACKEND=$BACKEND ROLE=$ROLE =="
  echo "   processes: server=$servers client=$clients, listeners on $PORT: $listeners"

  [[ -x "$DESKFLOW_CORE" ]] || fail "$DESKFLOW_CORE is not an executable file"
  if [[ "$BACKEND" == "off" ]]; then
    [[ "$listeners" == "0" ]] || fail "BACKEND=off but something listens on $PORT"
  else
    if [[ ! -f "$AGENT" ]]; then
      fail "no launch agent at $AGENT"
    else
      grep -qF "<string>$HERE/kvm-launch.sh</string>" "$AGENT" ||
        fail "the launch agent runs a different copy of this tool. Run ./install.sh from the copy you want."
      launchctl print "$GUI/$LABEL" >/dev/null 2>&1 || fail "the launch agent is not loaded"
    fi
    [[ -f "$CERT" ]] || fail "no certificate at $CERT"
    if [[ "$ROLE" == "server" ]]; then
      if [[ ! -f "$LAYOUT" ]]; then
        fail "no screen layout at $LAYOUT"
      elif ! awk -v want="$SCREEN_NAME:" '$1 == want {found=1} END {exit !found}' "$LAYOUT"; then
        fail "the screen layout has no screen called $SCREEN_NAME"
      fi
      [[ -s "$TLS_DIR/trusted-clients" ]] || echo "[WARN] $TLS_DIR/trusted-clients is empty, so no client can connect"
      [[ "$servers" == "1" ]] || fail "expected 1 Deskflow server, found $servers"
      [[ "$clients" == "0" ]] || fail "ROLE=server but $clients Deskflow client(s) running"
      [[ "$listeners" == "1" ]] || fail "expected 1 listener on $PORT, found $listeners"
      if [[ "$servers" == "1" && "$clients" == "0" && "$listeners" == "1" ]]; then
        role_is_running || {
          if server_fd_exhausted; then
            fail "the server is out of file descriptors (Too many open files in $LOG)"
          else
            fail "port $PORT is not owned by the Deskflow server process"
          fi
        }
      fi
    else
      [[ -s "$TLS_DIR/trusted-servers" ]] || echo "[WARN] $TLS_DIR/trusted-servers is empty, so the server is not trusted"
      [[ "$clients" == "1" ]] || fail "expected 1 Deskflow client, found $clients"
      [[ "$servers" == "0" ]] || fail "ROLE=client but $servers Deskflow server(s) running"
      [[ "$listeners" == "0" ]] || fail "ROLE=client but something listens on $PORT"
    fi
  fi
  cmd_rogue || rc=1
  [[ $rc == 0 ]] && echo "[OK] healthy"
  return $rc
}

case "${1:-status}" in
  status)      cmd_status ;;
  on)          cmd_on ;;
  off)         cmd_off ;;
  role)        cmd_role "${2:-}" ;;
  doctor)      cmd_doctor ;;
  rogue)       cmd_rogue ;;
  fingerprint) fingerprint ;;
  *) die 64 "usage: kvmctl.sh {status|on|off|role server|client|doctor|rogue|fingerprint}" ;;
esac
