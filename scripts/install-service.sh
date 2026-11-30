#!/bin/zsh
# Installs Rubi as a macOS LaunchAgent: starts at login, restarts if it stops.
set -euo pipefail
ROOT="${0:A:h:h}"
PLIST="$HOME/Library/LaunchAgents/com.rubi.server.plist"
mkdir -p "$ROOT/data" "$HOME/Library/LaunchAgents"
sed "s|__ROOT__|$ROOT|g" "$ROOT/scripts/com.rubi.server.plist.in" > "$PLIST"
launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "Rubi is running on http://127.0.0.1:8000 (log: $ROOT/data/server.log)"
