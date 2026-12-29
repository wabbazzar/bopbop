#!/usr/bin/env bash
# No flags scans the working files listed in the current (possibly temporary) index.
# --staged checks the index itself. --pre-push consumes Git's ref updates on stdin.
set -eu
cd "$(dirname "${BASH_SOURCE[0]}")/.."
exec python3 -I -B scripts/leak_check.py "$@"
