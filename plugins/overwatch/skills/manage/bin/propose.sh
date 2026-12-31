#!/bin/bash
# Self-configuration proposals (the rules are in propose.py): zero or more lines, each ready for the ledger's
# Decision queue, carrying its evidence and one concrete change:
#   - HH:MM | overwatch | Proposal: <text> | options: Apply; Skip | details: <evidence>
# The manager runs it in the digest pass and pastes the lines with ledger-edit.sh. On Apply: settings-set.sh
# <key> <value> --proposal (a standing rule or a note goes to decisions.md with state-append.sh); on Skip: one
# decisions.md line "Proposal skipped: <text>", so it is not proposed again. Read-only.
# Usage: propose.sh   (Env: OW_NOW for tests)
set -u
. "$(dirname "$0")/common.sh"
OW_STATE="$OW_STATE" python3 -I "$(dirname "$0")/propose.py"
