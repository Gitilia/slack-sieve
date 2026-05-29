#!/usr/bin/env bash
# Start the Slack export review UI.
# Usage:
#   ./tools/slack-mattermost-import/run.sh
#   SLACK_EXPORT_PATH='/path/to/export' ./tools/slack-mattermost-import/run.sh

set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

export SLACK_EXPORT_PATH="${SLACK_EXPORT_PATH:-$HOME/Downloads/Levkin Slack export enriched}"
PORT="${SLACK_IMPORT_PORT:-8765}"

exec python3 server.py --export "$SLACK_EXPORT_PATH" --port "$PORT"
