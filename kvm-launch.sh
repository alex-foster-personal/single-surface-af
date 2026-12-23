#!/bin/bash
# kvm-launch.sh: what the launch agent runs, instead of running deskflow-core directly.
# It starts Deskflow only in the role kvm.conf selects. When kvm.conf says off it starts
# nothing, so launchd's KeepAlive cannot bring back something you switched off.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
source "$HERE/lib.sh"

# Exit without starting anything. The sleep paces launchd's restarts.
stand_down() {
  echo "[OK] kvm-launch: $1, standing down" >&2
  sleep "${SSAF_STANDDOWN_SLEEP:-$2}"
  exit 0
}

[[ -f "$CONF" ]] || die 78 "kvm-launch: missing $CONF"
[[ "$(conf_get BACKEND)" != "off" ]] || stand_down "BACKEND=off" 5
load_config

[[ -x "$DESKFLOW_CORE" ]] || die 69 "kvm-launch: $DESKFLOW_CORE is not an executable file"
[[ -f "$CERT" ]] || die 78 "kvm-launch: no certificate at $CERT. Run ./install.sh first."

if [[ "$ROLE" == "server" ]]; then
  [[ -f "$LAYOUT" ]] || die 78 "kvm-launch: ROLE=server but there is no screen layout at $LAYOUT"
  write_settings
  echo "[OK] kvm-launch: starting Deskflow server" >&2
  exec "$DESKFLOW_CORE" server -s "$SETTINGS"
fi

# Client: a client takes a system-wide keyboard event tap as soon as it starts and keeps it
# while retrying, so do not start one until the server answers. The answer is cached for a
# minute, because a connection that never completes a TLS handshake can leave a socket open
# on the server.
host="${SERVER%:*}"
port="${SERVER##*:}"
now="$(date +%s)"
at=""; target=""; answer=""
read -r at target answer 2>/dev/null < "$PROBE_CACHE" || true
if ! { [[ "$at" =~ ^[0-9]+$ ]] && [[ "$target" == "$SERVER" ]] && (( now - at < 60 )); }; then
  if nc -z -G 2 "$host" "$port" >/dev/null 2>&1; then answer=yes; else answer=no; fi
  mkdir -p "$(dirname "$PROBE_CACHE")"
  printf '%s %s %s\n' "$now" "$SERVER" "$answer" > "$PROBE_CACHE"
fi
[[ "$answer" == "yes" ]] || stand_down "ROLE=client but $SERVER is not answering" 25

write_settings
echo "[OK] kvm-launch: starting Deskflow client of $SERVER" >&2
exec "$DESKFLOW_CORE" client -s "$SETTINGS" --new-instance
