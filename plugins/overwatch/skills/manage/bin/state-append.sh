#!/bin/bash
# Append one line to a state file the overwatch UI also writes (inbox.md, answers.md, projects.md, decisions.md,
# tracker-requests.md): use it instead of `>>`, so the UI's own read-modify-replace cannot drop the line. Same lock and
# change check as state-edit.sh; the file keeps the UI's shape (trailing blank lines dropped, the line, one final
# newline). In projects.md the line goes to the end of ## Active. The file must exist; ledger.md is refused (use notify.sh or ledger-edit.sh).
# Usage: state-append.sh <file> "<line>"   (one line, no newline in it)
# Exit: 0 ok (prints the line), 3 refused, 75 lost a race.
set -u
. "$(dirname "$0")/common.sh"
BIN="$(cd "$(dirname "$0")" && pwd)"
[ $# -eq 2 ] || { echo "usage: state-append.sh <file> \"<line>\"" >&2; exit 2; }
OW_STATE="$OW_STATE" python3 -I "$BIN/statefile.py" append "$1" "$2"
