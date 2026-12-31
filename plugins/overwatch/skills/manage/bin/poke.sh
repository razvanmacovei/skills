#!/bin/bash
# Poke the manager for a UI write: one line "EVENT <kind> <text>" (kinds: answer, inbox, secret; never notify: a worker
# reaches the manager with its own message) to the live manager, through the overwatch bridge's /send to role:manager
# (the session roles.json names). Each poke is one relay session (the bridge runs a short `claude -p`), so pokes
# coalesce to one per minute: while $OW_STATE/.poke.lock (a plain file, left in place) is younger than 60 s another is
# skipped; the manager's pass reads every file anyway. Kind notify is refused (exit 2): a worker uses its own message. Best effort: never blocks or fails the write that caused it (run it in the background); a
# failure or a skip is one line on stderr, exit 0.
# Usage: poke.sh <kind> <text>      Env: OW_POKE_CMD (tests: called with the line instead of the bridge), OW_BRIDGE_PORT,
#                                        OW_NO_POKE=1 (no poke)
set -u
. "$(dirname "$0")/common.sh"
KIND="${1:?usage: poke.sh <kind> <text>}"; TEXT="${2:-}"
case "$KIND" in answer|inbox|secret) ;; *) echo "poke.sh: kind must be answer, inbox or secret (got $KIND)" >&2; exit 2 ;; esac
[ "${OW_NO_POKE:-}" = 1 ] && exit 0
LINE="EVENT $KIND $(printf '%s' "$TEXT" | tr '\n\r' '  ' | cut -c1-300)"
LOCK="$OW_STATE/.poke.lock"
if [ -f "$LOCK" ] && [ $(( $(date +%s) - $(stat -f %m "$LOCK" 2>/dev/null || stat -c %Y "$LOCK" 2>/dev/null || echo 0) )) -lt 60 ]; then
  echo "poke.sh: a poke was sent less than 60 s ago, skipped ($LINE)" >&2; exit 0
fi
date '+%Y-%m-%d %H:%M:%S' > "$LOCK" 2>/dev/null || true
if [ -n "${OW_POKE_CMD:-}" ]; then
  "$OW_POKE_CMD" "$LINE" || echo "poke.sh: no poke ($LINE)" >&2
  exit 0
fi
BODY=$(python3 -I -c 'import json, sys; print(json.dumps({"to": "role:manager", "text": sys.argv[1]}))' "$LINE")
bridge_curl -s -m 240 -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' \
  --data "$BODY" "http://127.0.0.1:${OW_BRIDGE_PORT:-7317}/send" 2>/dev/null | grep -q '^200$' \
  || echo "poke.sh: no poke ($LINE)" >&2
exit 0
