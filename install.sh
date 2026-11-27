#!/usr/bin/env sh
# FlowQueue Installer for Google Antigravity (macOS / Linux)
# Safely stages the plugin bundle into ~/.gemini/config/plugins/flow-queue
# without mutating Antigravity's internal config.json.

set -eu

SRC_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
PLUGIN_NAME="flow-queue"
CONFIG_ROOT="${ANTIGRAVITY_CONFIG_DIR:-$HOME/.gemini/config}"
DEST_DIR="$CONFIG_ROOT/plugins/$PLUGIN_NAME"

echo "==> Installing FlowQueue ($PLUGIN_NAME) to: $DEST_DIR"

mkdir -p "$CONFIG_ROOT/plugins"
TMP_STAGE="$CONFIG_ROOT/plugins/.${PLUGIN_NAME}.staging.$$"
rm -rf "$TMP_STAGE"
mkdir -p "$TMP_STAGE"

cp "$SRC_DIR/plugin.json" "$TMP_STAGE/"
cp "$SRC_DIR/hooks.json" "$TMP_STAGE/"
cp "$SRC_DIR/mcp_config.json" "$TMP_STAGE/"
cp "$SRC_DIR/README.md" "$TMP_STAGE/"
[ -f "$SRC_DIR/README.en.md" ] && cp "$SRC_DIR/README.en.md" "$TMP_STAGE/"
[ -f "$SRC_DIR/LICENSE" ] && cp "$SRC_DIR/LICENSE" "$TMP_STAGE/"

cp -R "$SRC_DIR/assets" "$TMP_STAGE/assets"
cp -R "$SRC_DIR/scripts" "$TMP_STAGE/scripts"
cp -R "$SRC_DIR/sidecars" "$TMP_STAGE/sidecars"
cp -R "$SRC_DIR/skills" "$TMP_STAGE/skills"

# Clean any Python bytecode caches inside staged copy
find "$TMP_STAGE" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
find "$TMP_STAGE" -name "*.pyc" -delete 2>/dev/null || true
find "$TMP_STAGE" -name ".DS_Store" -delete 2>/dev/null || true

chmod +x "$TMP_STAGE/scripts/"*.py "$TMP_STAGE/sidecars/panel/run.mjs"

rm -rf "$DEST_DIR"
mv "$TMP_STAGE" "$DEST_DIR"

VERSION="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$SRC_DIR/plugin.json" 2>/dev/null || echo "latest")"

echo "✓ FlowQueue v${VERSION} installed successfully!"
echo "  Plugin path : $DEST_DIR"
echo "  Next step   : Restart Antigravity (or reload window) to activate the Aux Pane UI, Stop Hook, and MCP tools."
