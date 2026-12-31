#!/bin/bash
# Rewrite the generated blocks of ledger.md (Capacity, Live sessions) from claude agents, capacity.sh, the
# transcripts, the prompts and the journals, then print what changed. The one command of a monitor pass.
# Manager cells (title, project, goal, progress, now, next, blocked-on) are kept by session id; set them with
# ledger-set.sh. Lines outside the markers are never touched. Atomic, under $OW_STATE/.ledger.lock.
# Each render also rewrites $OW_STATE/handoff.md and $OW_STATE/roles.json (the manager's and the live redeploy
# worker's pid and socket /tmp/cc-socks/<pid>.sock: workers and the UI bridge send to role:manager through it).
# Usage: render-ledger.sh [--events N]  rewrite the blocks, print new / gone / renamed / state / stale lines;
#                                       --events N also prints the last N events.sh rows of every session that
#                                       is new, changed state, waits on a tool_use or was active since the last
#                                       render (one claude agents call in total)
#        render-ledger.sh --print       print the blocks, write nothing
#        render-ledger.sh --migrate     one time: put the markers around the old hand-written Capacity and table
# Exit: 0 ok, 3 refused (no write: claude agents unavailable or an empty list, missing markers, a cell with " | "),
# 75 lost a race.
# Tests: OW_AGENTS_JSON_FILE, OW_CAPACITY_TEXT_FILE and OW_TEST_PROJECTS_DIR replace claude agents, capacity.sh and
# the transcripts folder.
set -u
. "$(dirname "$0")/common.sh"
BIN="$(cd "$(dirname "$0")" && pwd)"
EVENTS=0
if [ "${1:-}" == "--events" ]; then
  EVENTS="${2:?usage: render-ledger.sh --events N}"; shift 2
  [[ "$EVENTS" =~ ^[0-9]+$ ]] || { echo "usage: render-ledger.sh --events N" >&2; exit 2; }
fi
TMP=$(mktemp -d "${TMPDIR:-/tmp}/ow-render.XXXXXX")
trap 'rm -f "$TMP/agents.json" "$TMP/capacity.txt" "$TMP/changed"; rmdir "$TMP" 2>/dev/null' EXIT

AGENTS="${OW_AGENTS_JSON_FILE:-}"
if [ -z "$AGENTS" ]; then
  AGENTS="$TMP/agents.json"
  if ! agents_json > "$AGENTS"; then
    echo "refused: claude agents list unavailable; ledger left as is" >&2; exit 3
  fi
fi
CAPACITY="${OW_CAPACITY_TEXT_FILE:-}"
if [ -z "$CAPACITY" ]; then
  CAPACITY="$TMP/capacity.txt"
  OW_AGENTS_JSON_FILE="$AGENTS" "$BIN/capacity.sh" > "$CAPACITY" 2>/dev/null
fi

OW_LEDGER="$OW_LEDGER" OW_STATE="$OW_STATE" OW_AGENTS_FILE="$AGENTS" OW_CAPACITY_FILE="$CAPACITY" \
  OW_PROJECTS_DIR="${OW_TEST_PROJECTS_DIR:-$OW_PROJECTS_DIR}" OW_MAX_WORKERS="$OW_MAX_WORKERS" \
  OW_MEM_MIN_GB="$OW_MEM_MIN_GB" OW_LOAD5_MAX="${OW_LOAD5_MAX:-}" OW_CHANGED_FILE="$TMP/changed" \
  python3 -I "$BIN/ledger.py" render "$@"
RC=$?
if [ "$RC" -eq 0 ] && [ "$EVENTS" -gt 0 ] && [ -s "$TMP/changed" ]; then
  while IFS= read -r name; do
    echo "== events $name"
    OW_AGENTS_JSON_FILE="$AGENTS" "$BIN/events.sh" "$name" "$EVENTS" | tail -n "$EVENTS" | cut -c1-200
  done < "$TMP/changed"
fi
exit $RC
