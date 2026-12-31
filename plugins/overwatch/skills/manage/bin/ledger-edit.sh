#!/bin/bash
# Replace one exact piece of text in ledger.md outside the generated blocks: the manager's own sections (Manager,
# Roster, Crons, Owner locks, Decision queue, digest). No Read of the whole ledger needed, unlike the Edit tool.
# Atomic, under $OW_STATE/.ledger.lock; refuses (nothing written) when the old text is absent, occurs more than
# once, or touches a generated block.
# Usage: ledger-edit.sh "<old text>" "<new text>"   (multi-line text is fine; "" as new deletes the old text)
# Exit: 0 ok, 3 refused, 75 lost a race.
set -u
. "$(dirname "$0")/common.sh"
BIN="$(cd "$(dirname "$0")" && pwd)"
[ $# -eq 2 ] || { echo "usage: ledger-edit.sh \"<old text>\" \"<new text>\"" >&2; exit 2; }
OW_LEDGER="$OW_LEDGER" OW_STATE="$OW_STATE" python3 -I "$BIN/ledger.py" edit "$1" "$2"
