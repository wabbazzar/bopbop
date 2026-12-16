#!/usr/bin/env bash
# claude-note.sh — drop a note into a live (or resumed) Claude, Codex or Hermes session.
#
# Compatibility entry point used by Shipyard and Ice; the implementation is
# `agent-sessions` (see docs/agent-sessions.md), which adds a message id and a
# read receipt to every note.
#
# Usage:
#   claude-note.sh <target> <note text...>
#
# <target> is a tmux session name or a project directory basename under the
# code directory. A live session gets the note typed in (QUEUED if it is
# working, SUBMITTED if idle). With no live session, the project's most recent
# session is resumed in a new detached tmux session (WOKE UP).
#
# Notes are prefixed "[note from <FROM> via <VIA>]". Configure via env:
#   CLAUDE_NOTE_FROM     provenance author  (default: "the owner")
#   CLAUDE_NOTE_VIA      provenance channel (default: "claude-note")
#   BOPBOP_NOTE_HARNESS  auto | claude | codex | hermes, for the resume path
#
# Exit codes:
#   0 delivered · 1 error · 2 ambiguous target · 3 blocked (session at a prompt)
set -euo pipefail
here="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
target="${1:?usage: claude-note.sh <target> <note text...>}"
shift
[[ $# -gt 0 ]] || { echo "usage: claude-note.sh <target> <note text...>" >&2; exit 1; }
exec "$here/agent-sessions" note -- "$target" "$@"
