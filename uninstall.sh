#!/usr/bin/env sh
# FlowQueue Uninstaller for Google Antigravity

set -eu

PLUGIN_NAME="flow-queue"
CONFIG_ROOT="${ANTIGRAVITY_CONFIG_DIR:-$HOME/.gemini/config}"
DEST_DIR="$CONFIG_ROOT/plugins/$PLUGIN_NAME"

if [ -d "$DEST_DIR" ]; then
  rm -rf "$DEST_DIR"
  echo "✓ Removed plugin directory: $DEST_DIR"
else
  echo "ℹ FlowQueue is not currently installed at $DEST_DIR"
fi

if [ "${1:-}" = "--purge-data" ]; then
  DATA_DIR="${ANTIGRAVITY_APP_DATA_DIR:-$HOME/.gemini/antigravity}/flow_queue"
  rm -rf "$DATA_DIR"
  echo "✓ Purged queue state data: $DATA_DIR"
fi
