#!/bin/bash
# uninstall.sh: unload the launch agent, stop Deskflow and delete the files this tool
# generated. Your kvm.conf, screen layout, certificate and trust files are kept.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
source "$HERE/lib.sh"

if grep -q '^BACKEND=' "$CONF" 2>/dev/null; then set_key BACKEND off; fi
launchctl bootout "$GUI/$LABEL" 2>/dev/null || true
stop_deskflow || exit 70
rm -f "$AGENT" "$SETTINGS" "$PROBE_CACHE"
echo "[OK] uninstalled. Deskflow itself is still installed."
echo "Kept: $CONFIG_DIR and $LOG. Delete them yourself if you no longer want them."
