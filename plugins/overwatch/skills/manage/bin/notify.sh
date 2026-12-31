#!/bin/bash
# Record something the manager would have told the owner. For now it only appends a line
# under "## Notify log" in the ledger; a real channel can be added here later.
# The write goes through ledger.py: under $OW_STATE/.ledger.lock, compare-and-swap, atomic replace, so the UI and
# render-ledger.sh never read a truncated ledger. The text is folded to one line.
# It never pokes the manager: a worker reaches the manager with its own message (PR-READY, MERGED, DEPLOYED, WAITING),
# and a relay poke would cost a model session per line.
# Usage: notify.sh "<text>"
set -eu
. "$(dirname "$0")/common.sh"
TEXT="${1:?usage: notify.sh \"<text>\"}"
[ -f "$OW_LEDGER" ] || { echo "no ledger at $OW_LEDGER"; exit 1; }
OW_LEDGER="$OW_LEDGER" OW_STATE="$OW_STATE" python3 -I "$(dirname "$0")/ledger.py" notify "$TEXT"
