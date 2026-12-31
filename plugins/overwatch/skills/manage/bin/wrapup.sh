#!/bin/bash
# The manager's last act before it stops: leave one note for the next manager in $OW_STATE/handoff.md (the facts
# there are rewritten by render-ledger.sh on every pass; only this note is the manager's) and write the marker
# $OW_STATE/manager-wrapped, which tells `overwatch-manager stop` the wrap-up is complete. Run it AFTER CronDelete and
# after telling the workers; it also runs one last render so the handoff facts are fresh.
# Usage: wrapup.sh "<note: what the next manager must do first, open items, in a few lines>"
# Exit: 0 ok, 2 usage.
set -u
. "$(dirname "$0")/common.sh"
BIN="$(cd "$(dirname "$0")" && pwd)"
NOTE="${1:?usage: wrapup.sh \"<note for the next manager>\"}"
"$BIN/render-ledger.sh" > /dev/null 2>&1 || true
OW_BIN="$BIN" OW_STATE="$OW_STATE" OW_LEDGER="$OW_LEDGER" python3 -I -c '
import datetime, os, sys
sys.path.insert(0, os.environ["OW_BIN"])
import ledger
state = os.environ["OW_STATE"]
note = " ".join(sys.argv[1].split("\r")).strip()
text, _ = ledger.read(os.environ["OW_LEDGER"])
ledger.write_handoff(text, state, datetime.datetime.now(), note=note)
with open(os.path.join(state, "manager-wrapped"), "w") as f:
    f.write(str(int(datetime.datetime.now().timestamp())) + "\n")
print("handoff.md note written; manager-wrapped marker set")
' "$NOTE"
