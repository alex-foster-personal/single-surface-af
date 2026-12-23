#!/bin/bash
# install.sh: create this Mac's certificate and write the launch agent. It does not load
# or start anything; "./kvmctl.sh on" does that. Safe to run again.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
source "$HERE/lib.sh"

[[ "$(uname)" == "Darwin" ]] || die 69 "this installer is for macOS"
load_config
[[ -x "$DESKFLOW_CORE" ]] || die 69 "$DESKFLOW_CORE not found. Install Deskflow or fix DESKFLOW_CORE in $CONF."
[[ "$ROLE" != "server" || -f "$LAYOUT" ]] ||
  die 78 "no screen layout at $LAYOUT. Copy examples/deskflow-server.conf.example there and edit it."

ensure_certificate
write_agent_plist "$HERE"
echo "[OK] wrote $AGENT"
echo "This Mac's fingerprint: $(fingerprint)"
echo "Next: trust the other machines (see README.md), then ./kvmctl.sh on"
