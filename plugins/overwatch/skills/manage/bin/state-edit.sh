#!/bin/bash
# Replace one exact piece of text in a state file the overwatch UI also writes (inbox.md, answers.md, projects.md,
# decisions.md, tracker-requests.md): use it instead of the Edit tool for those files, so a line the owner saves in the UI
# meanwhile is not lost. Under the lock beside the file ($OW_STATE/.<file>.lock, the UI takes the same one), with a
# change check before the atomic replace; refuses (nothing written) when the old text is absent or occurs more than
# once, or when the lock stays held. ledger.md is refused: use ledger-edit.sh.
# Usage: state-edit.sh <file> "<old text>" "<new text>"   (<file>: inbox.md or a path in $OW_STATE; multi-line text is
# fine; "" as new deletes the old text)
# Exit: 0 ok, 3 refused, 75 lost a race.
set -u
. "$(dirname "$0")/common.sh"
BIN="$(cd "$(dirname "$0")" && pwd)"
[ $# -eq 3 ] || { echo "usage: state-edit.sh <file> \"<old text>\" \"<new text>\"" >&2; exit 2; }
OW_STATE="$OW_STATE" python3 -I "$BIN/statefile.py" edit "$1" "$2" "$3"
