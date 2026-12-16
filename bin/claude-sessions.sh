#!/usr/bin/env bash
# claude-sessions.sh — discover live Claude Code, Codex and Hermes sessions.
#
# Compatibility entry point used by Shipyard and Ice; the implementation is
# `agent-sessions` (see docs/agent-sessions.md).
#
# Usage:
#   claude-sessions.sh              # list all sessions (tmux + non-tmux)
#   claude-sessions.sh peek <name>  # tail the pane of a tmux session (last 30 lines)
#
# List output: one line per session, tab-separated:
#   NAME  STATE  PROJECT  DETAIL
#   STATE: busy | idle | prompt | unknown | untmuxed
#     prompt   = waiting at a question, menu or permission dialog
#     unknown  = no state report and an unrecognised screen
#     untmuxed = visible but not injectable
set -euo pipefail
here="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
if [[ "${1:-list}" == "peek" ]]; then
    exec "$here/agent-sessions" peek "${2:?usage: claude-sessions.sh peek <tmux-session>}"
fi
exec "$here/agent-sessions" list --legacy
