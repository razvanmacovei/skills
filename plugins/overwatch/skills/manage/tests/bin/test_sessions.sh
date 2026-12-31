#!/bin/bash
# sessions.sh: one line per session from a stubbed `claude agents --json`, oldest first, fixed column format.
. "$(dirname "$0")/lib.sh"

eq "empty pool" "$("$BIN/sessions.sh")" "no live sessions"

NOW=$(( $(date +%s) * 1000 ))
cat > "$STUB_AGENTS" <<JSON
[{"name": "ow-new", "sessionId": "22222222-bbbb", "kind": "background", "status": "busy", "state": "working",
  "pid": 2, "startedAt": $(( NOW - 5 * 60000 )), "cwd": "/w/repo-b"},
 {"name": "overwatch", "sessionId": "11111111-aaaa", "kind": "interactive", "status": "idle", "state": null,
  "pid": 1, "startedAt": $(( NOW - 90 * 60000 )), "cwd": "/w"}]
JSON
OUT=$("$BIN/sessions.sh")
eq "line count" "$(echo "$OUT" | wc -l | tr -d ' ')" "2"
eq "oldest first, null state as -" "$(echo "$OUT" | sed -n 1p)" \
  "overwatch                11111111 interactive idle  -     age=90m cwd=/w MANAGER"
eq "background row" "$(echo "$OUT" | sed -n 2p)" \
  "ow-new                   22222222 background  busy  working age=5m cwd=/w/repo-b"
cat > "$STUB_AGENTS" <<JSON
[{"name": "overwatch (2)", "sessionId": "33333333-cccc", "kind": "background", "status": "waiting", "state": "blocked",
  "pid": 3, "startedAt": $NOW, "cwd": "/w"}]
JSON
has "a stray fork is tagged" "$("$BIN/sessions.sh")" "cwd=/w STRAY-FORK (a copy of the manager"
mkdir -p "$T/trap"; echo 'open("ran", "w")' | tee "$T/trap/json.py" > "$T/trap/owsessions.py"
(cd "$T/trap" && "$BIN/sessions.sh" >/dev/null 2>&1; "$BIN/capacity.sh" >/dev/null 2>&1; "$BIN/overwatch-manager" status >/dev/null 2>&1; "$BIN/events.sh" x >/dev/null 2>&1)
[ ! -e "$T/trap/ran" ] && ok || bad "a json.py of the current folder was run"
eq "json carries the role" "$("$BIN/sessions.sh" --json | python3 -c 'import json,sys; print(json.load(sys.stdin)[0]["role"])')" "stray"
has "agents runs lockless" "$(cat "$STUB_LOG")" "acd:$OW_STATE/anthropic-empty"
# claude agents unavailable: exit 1 and nothing on stdout, never "no live sessions" or an empty JSON array
OUT=$(STUB_AGENTS_FAIL=1 "$BIN/sessions.sh" 2>/dev/null); RC=$?
eq "agents failing rc" "$RC" "1"; eq "agents failing: empty stdout" "$OUT" ""
has "agents failing says why" "$(STUB_AGENTS_FAIL=1 "$BIN/sessions.sh" 2>&1)" "claude agents list unavailable"
eq "agents failing --json rc" "$(STUB_AGENTS_FAIL=1 "$BIN/sessions.sh" --json >/dev/null 2>&1; echo $?)" "1"
has "agents --json argv" "$(cat "$STUB_LOG")" $'argv:agents\nargv:--json'
done_
