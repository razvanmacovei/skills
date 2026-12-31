#!/bin/bash
# render-ledger.sh and ledger-set.sh: the generated Capacity and Live sessions blocks of ledger.md. Migration keeps
# every byte outside the blocks, a re-render on the same inputs writes nothing, manager cells survive by session id
# (also across a rename), refusals leave the file byte-identical, a writer that races the render is not lost.
. "$(dirname "$0")/lib.sh"
S="$OW_STATE"; R="$BIN/render-ledger.sh"; SET="$BIN/ledger-set.sh"; EDIT="$BIN/ledger-edit.sh"; L="$S/ledger.md"
export OW_NOW="2026-10-23 16:00" OW_TEST_PROJECTS_DIR="$T/projects" OW_CAPACITY_TEXT_FILE="$T/capacity.txt"
mkdir -p "$S/prompts" "$S/journals" "$T/projects/-w-repo"
cat > "$OW_CAPACITY_TEXT_FILE" <<'TXT'
host=mac cores=14 mem=36G
load1=2.00 load5=3.00 load15=4.00 free=14G
sessions=3 workers=2 max_workers=10 golangci_lint_running=no
daemon_pid=4242 daemon_rss=310M pty_hosts=3 spares=2 spares_rss=400M spares_max=1
warn=spares 2 > 1 unclaimed bg-spare processes
verdict=SPAWN_OK
TXT
# 2026-10-23 15:00 and 15:30 local, as epoch ms
T1=$(( $(date -j -f '%Y-%m-%d %H:%M:%S' '2026-10-23 15:00:00' +%s) * 1000 ))
T2=$(( $(date -j -f '%Y-%m-%d %H:%M:%S' '2026-10-23 15:30:00' +%s) * 1000 ))
agents() {  # agents <name of the first worker> [status] ; the manager plus two workers
  cat > "$STUB_AGENTS" <<JSON
[{"name": "overwatch", "id": "aaaaaaaa", "sessionId": "aaaaaaaa-1", "kind": "interactive", "status": "idle", "state": null, "startedAt": $T1, "cwd": "/w"},
 {"name": "$1", "id": "11111111", "sessionId": "11111111-1", "kind": "background", "status": "${2:-busy}", "state": "working", "startedAt": $T1, "cwd": "/w/repo"},
 {"name": "w-two", "id": "22222222", "sessionId": "22222222-2", "kind": "background", "status": "idle", "state": "done", "startedAt": $T2, "cwd": "/w/repo"}]
JSON
}
agents w-one
printf '%s\n' '{"type":"assistant","message":{"model":"claude-sonnet-5-6","content":[{"type":"tool_use","id":"t1","name":"Bash","input":{}}]}}' \
  > "$T/projects/-w-repo/11111111-1.jsonl"
touch -t 202610231545 "$T/projects/-w-repo/11111111-1.jsonl"
printf 'Project: second project\nGoal of this session: ship it\nJournal: %s/journals/two.md (none yet)\n' "$S" > "$S/prompts/w-two.md"
printf '# j\nupdated: 2026-10-23 15:50 by w-two\n## Plan\n- [x] a\n- [ ] b\n' > "$S/journals/two.md"
cat > "$L" <<'MD'
# Overwatch ledger

## Manager

- session: overwatch, id aaaaaaaa, interactive

## Capacity

- host: mac cores=14 mem=36G
- thresholds: load5 <= cores, free >= 6G, workers < 10 (settings.json max_workers)
- last reading: 2026-10-23 15:40 workers=2 verdict=SPAWN_OK; pool 2/10 (light)

## Roster

| project | goal | status |
| --- | --- | --- |
| first project | goal one | active |

## Live sessions

| title | name | id | project | model | mode | started | last journal | last check | goal |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Repo - first title | w-one | 11111111 | first project | opus 5.6 | auto, bg | 15:00 | none | 15:50 PR #12 open | goal one |

## Notify log
- 2026-10-23 15:40 something happened
MD
cp "$L" "$T/before.md"
outside() {  # the file without the two generated blocks and the capacity notes
  awk '/<!-- ow:begin/{skip=1} !skip && !/^- note: /{print} /<!-- ow:end/{skip=0}' "$1"
}
old_outside() {  # the hand-written file without the old capacity lines and the old Live sessions table
  awk '/^## /{live=($0=="## Live sessions")} /^- (host|thresholds|last reading):/{next} live && /^\|/{next} {print}' "$1"
}

# --- refusals before migration
OUT=$("$R" 2>&1); RC=$?
eq "no markers: refused" "$RC" "3"; has "no markers: says migrate" "$OUT" "--migrate"
eq "no markers: untouched" "$(cmp -s "$L" "$T/before.md" && echo same)" "same"

# --- migration
OUT=$("$R" --migrate 2>&1); RC=$?
eq "migrate rc" "$RC" "0"
has "migrate: summary new w-two" "$OUT" "new w-two (22222222)"
eq "migrate: bytes outside the blocks kept" "$(outside "$L" | grep -v '^$')" "$(old_outside "$T/before.md" | grep -v '^$')"
has "migrate: pool note kept" "$(cat "$L")" "- note: pool 2/10 (light)"
ROW1=$(grep '^| w-one ' "$L")
eq "row w-one" "$ROW1" "| w-one | 11111111 | Repo - first title | first project | sonnet 5.6 | busy working | 2026-10-23 15:00 | 15:45 | none |  | 15:50 PR #12 open |  |  | goal one |"
ROW2=$(grep '^| w-two ' "$L")
eq "row w-two seeded from its prompt" "$ROW2" "| w-two | 22222222 |  | second project |  | idle done | 2026-10-23 15:30 |  | 15:50 1/2 |  |  |  |  | ship it |"
hasnt "manager not listed" "$(sed -n '/ow:begin live/,/ow:end live/p' "$L")" "| overwatch |"
has "capacity reading" "$(cat "$L")" "- last reading: 2026-10-23 16:00 load1=2.00 load5=3.00 free=14G sessions=3 workers=2 golangci_lint_running=no verdict=SPAWN_OK"
has "daemon line" "$(cat "$L")" "- daemon: pid=4242 rss=310M pty_hosts=3 spares=2 spares_rss=400M spares_max=1"
has "capacity warn line" "$(cat "$L")" "- warning: spares 2 > 1 unclaimed bg-spare processes"
OUT=$("$R" --migrate 2>&1); eq "second migrate refused" "$?" "3"

# --- idempotent
"$R" > /dev/null; cp "$L" "$T/r1.md"; M1=$(stat -f %m "$L")
sleep 1; OUT=$("$R")
has "re-render: no change" "$OUT" "no change"
eq "re-render: byte-identical" "$(cmp -s "$L" "$T/r1.md" && echo same)" "same"
eq "re-render: not rewritten (mtime)" "$(stat -f %m "$L")" "$M1"

# --- ledger-set
OUT=$("$SET" w-one next "merge PR #13"); eq "set by name rc" "$?" "0"; has "set by name" "$OUT" "| merge PR #13 |"
OUT=$("$SET" 22222222 blocked-on "the owner: OK to merge"); eq "set by id rc" "$?" "0"
cp "$L" "$T/s.md"
OUT=$("$SET" w-one now "a | b" 2>&1); eq "pipe refused" "$?" "3"
OUT=$("$SET" w-one state "x" 2>&1); eq "generated column refused" "$?" "3"
OUT=$("$SET" nobody now "x" 2>&1); eq "unknown row refused" "$?" "3"
OUT=$("$SET" w-one now "$(printf 'a\nb')" 2>&1); eq "newline refused" "$?" "3"
eq "refusals: untouched" "$(cmp -s "$L" "$T/s.md" && echo same)" "same"

# --- ledger-edit: one unique text outside the blocks
OUT=$("$EDIT" "| first project | goal one | active |" "| first project | goal one | done |"); eq "edit rc" "$?" "0"
has "edit landed" "$(cat "$L")" "| first project | goal one | done |"
cp "$L" "$T/x.md"
OUT=$("$EDIT" "not in the file" "x" 2>&1); eq "edit absent refused" "$?" "3"; has "edit absent says why" "$OUT" "0 times"
OUT=$("$EDIT" "| --- |" "x" 2>&1); eq "edit ambiguous refused" "$?" "3"
OUT=$("$EDIT" "| w-one | 11111111 |" "| w-one | 99999999 |" 2>&1); eq "edit inside a block refused" "$?" "3"
has "edit inside says use ledger-set" "$OUT" "ledger-set.sh"
OUT=$("$EDIT" "<!-- ow:end capacity -->" "" 2>&1); eq "edit of a marker refused" "$?" "3"
OUT=$("$EDIT" "| first project | goal one | done |" "<!-- ow:end live-sessions -->" 2>&1); eq "planting a marker refused" "$?" "3"
eq "edit refusals: untouched" "$(cmp -s "$L" "$T/x.md" && echo same)" "same"

# --- activity alone is a quiet pass; --events prints the tail of every session worth a look, one agents call
"$R" > /dev/null
touch -t 202610231555 "$T/projects/-w-repo/11111111-1.jsonl"
mkdir -p "$T/home/.claude/projects/-w-repo"; cp "$T/projects/-w-repo/11111111-1.jsonl" "$T/home/.claude/projects/-w-repo/"
: > "$STUB_LOG"
OUT=$(HOME="$T/home" "$R" --events 3)
has "quiet: no session changes" "$OUT" "no session changes"
has "quiet: activity still listed" "$OUT" "active since the last render: w-one 15:55"
has "events header" "$OUT" "== events w-one"
has "events rows" "$OUT" "TOOL_USE  Bash"
hasnt "events: only the sessions that moved" "$OUT" "== events w-two"
eq "events: one claude agents call" "$(grep -c '^argv:agents' "$STUB_LOG")" "1"

# --- rename keeps the manager cells (keyed by id) and is reported; a journal turning stale is reported once
export OW_NOW="2026-10-23 17:30"
agents w-renamed waiting
OUT=$("$R")
has "rename reported" "$OUT" "renamed w-one -> w-renamed (11111111)"
has "state change reported" "$OUT" "state w-renamed (11111111): busy working -> waiting working (tool_use pending)"
has "tool_use pending reported" "$OUT" "waiting on a tool_use (permission prompt?): w-renamed (11111111)"
has "stale journal reported" "$OUT" "journal stale > 90 min: w-two (22222222)"
has "renamed row keeps its cells" "$(grep '^| w-renamed ' "$L")" "| Repo - first title | first project |"
has "renamed row keeps next" "$(grep '^| w-renamed ' "$L")" "| merge PR #13 |"
has "other row keeps blocked-on" "$(grep '^| w-two ' "$L")" "| the owner: OK to merge |"
OUT=$("$R"); hasnt "stale reported once" "$OUT" "journal stale"

# --- a gone session is dropped and reported
cat > "$STUB_AGENTS" <<JSON
[{"name": "overwatch", "id": "aaaaaaaa", "sessionId": "aaaaaaaa-1", "kind": "interactive", "status": "idle", "startedAt": $T1, "cwd": "/w"},
 {"name": "w-two", "id": "22222222", "sessionId": "22222222-2", "kind": "background", "status": "idle", "state": "done", "startedAt": $T2, "cwd": "/w/repo"}]
JSON
OUT=$("$R"); has "gone reported" "$OUT" "gone w-renamed (11111111)"
hasnt "gone row dropped" "$(cat "$L")" "| w-renamed |"

# --- empty claude agents list: refused, untouched
cp "$L" "$T/e.md"; echo '[]' > "$STUB_AGENTS"
OUT=$("$R" 2>&1); eq "empty agents refused" "$?" "3"; has "empty agents says why" "$OUT" "no sessions"
eq "empty agents: untouched" "$(cmp -s "$L" "$T/e.md" && echo same)" "same"

# --- claude agents unavailable (fails, or prints something that is not a JSON list): refused, untouched; never a
# render that marks every worker gone
agents w-one
OUT=$(STUB_AGENTS_FAIL=1 "$R" 2>&1); eq "agents failing refused" "$?" "3"; has "agents failing says why" "$OUT" "claude agents list unavailable"
eq "agents failing: untouched" "$(cmp -s "$L" "$T/e.md" && echo same)" "same"; hasnt "agents failing: no gone line" "$OUT" "gone "
echo 'Error: not logged in' > "$STUB_AGENTS"
OUT=$("$R" 2>&1); eq "agents non-JSON refused" "$?" "3"
eq "agents non-JSON: untouched" "$(cmp -s "$L" "$T/e.md" && echo same)" "same"
OUT=$(OW_AGENTS_JSON_FILE="$T/no-such-snapshot.json" "$R" 2>&1); eq "missing snapshot file refused" "$?" "3"

# --- a hand-edited cell with " | " makes the row too wide: refused, untouched
agents w-one
"$R" > /dev/null
sed -i '' 's/| ship it |/| ship | it |/' "$L"; cp "$L" "$T/p.md"
OUT=$("$R" 2>&1); eq "wide row refused" "$?" "3"; has "wide row says why" "$OUT" "cells for 14 columns"
eq "wide row: untouched" "$(cmp -s "$L" "$T/p.md" && echo same)" "same"
sed -i '' 's/| ship | it |/| ship it |/' "$L"

# --- two managers and a stale Manager id are warned about, the render still runs
cat > "$STUB_AGENTS" <<JSON
[{"name": "overwatch", "id": "bbbbbbbb", "sessionId": "bbbbbbbb-1", "kind": "interactive", "status": "idle", "startedAt": $T1, "cwd": "/w"},
 {"name": "overwatch-2", "id": "cccccccc", "sessionId": "cccccccc-1", "kind": "interactive", "status": "idle", "startedAt": $T1, "cwd": "/w"},
 {"name": "overwatch", "id": "dddddddd", "sessionId": "dddddddd-1", "kind": "interactive", "status": "idle", "state": "stopped", "startedAt": $T1, "cwd": "/w"},
 {"name": "w-two", "id": "22222222", "sessionId": "22222222-2", "kind": "background", "status": "idle", "state": "done", "startedAt": $T2, "cwd": "/w/repo"}]
JSON
OUT=$("$R"); eq "two managers rc" "$?" "0"
has "two managers warned" "$OUT" "WARNING TWO-MANAGERS live interactive sessions named overwatch*: overwatch (bbbbbbbb), overwatch-2 (cccccccc)"
has "stopped one not counted" "$(grep 'TWO-MANAGERS' "$L")" "overwatch-2 (cccccccc)"
hasnt "stopped one not listed" "$(grep 'TWO-MANAGERS' "$L")" "dddddddd"
has "manager not live warned" "$OUT" "MANAGER-NOT-LIVE the Manager section names aaaaaaaa"

# --- a stray manager fork (SendMessage resumed the manager transcript as "overwatch (2)") is no worker row, it is warned
cat > "$STUB_AGENTS" <<JSON
[{"name": "overwatch (2)", "id": "e49d5988", "sessionId": "e49d5988-1", "kind": "background", "status": "waiting", "state": "blocked", "startedAt": $T1, "cwd": "/w"},
 {"name": "w-one", "id": "11111111", "sessionId": "11111111-1", "kind": "background", "status": "busy", "state": "working", "startedAt": $T1, "cwd": "/w/repo"}]
JSON
OUT=$("$R"); eq "stray fork rc" "$?" "0"
has "stray fork warned" "$OUT" "STRAY-FORK overwatch (2) (e49d5988) is a stray fork of the manager"
hasnt "stray fork not a Live sessions row" "$(sed -n '/live-sessions/,/live-sessions/p' "$L")" "e49d5988"
has "the worker row stays" "$(grep '^| w-one ' "$L")" "| w-one | 11111111 |"

# --- a writer without the lock (the manager's Edit tool) lands between the render's read and its replace: the
# compare-and-swap sees it, the render retries, the line is kept
agents w-one
OW_TEST_BEFORE_REPLACE="printf '%s\\n' '- raced line' >> '$L'" "$R" > /dev/null
eq "race rc" "$?" "0"
has "raced notify line kept" "$(cat "$L")" "raced line"
has "render landed after the retry" "$(grep '^| w-one ' "$L")" "| w-one | 11111111 |"

# --- a held lock makes a writer wait; a lock older than 30 s (a crashed writer) is taken over
mkdir "$S/.ledger.lock"
OW_STATE="$S" OW_LEDGER="$L" python3 -I "$BIN/ledger.py" notify "after the lock" > /dev/null &
WP=$!; sleep 1
hasnt "held lock: writer waits" "$(cat "$L")" "after the lock"
rmdir "$S/.ledger.lock"; wait $WP
has "released lock: writer lands" "$(cat "$L")" "after the lock"
mkdir "$S/.ledger.lock"; touch -t 202610231500 "$S/.ledger.lock"
OUT=$("$SET" w-one now "stale lock taken over" 2>&1); eq "stale lock: rc" "$?" "0"
eq "stale lock: released after" "$([ -d "$S/.ledger.lock" ] && echo held || echo free)" "free"

# --- parallel writers: every notify line lands, a reader never sees a short file
for i in $(seq 1 12); do
  OW_STATE="$S" OW_LEDGER="$L" python3 -I "$BIN/ledger.py" notify "parallel $i" > /dev/null &
  "$R" > /dev/null &
done
SHORT=0; for i in $(seq 1 60); do [ "$(wc -l < "$L")" -lt 20 ] && SHORT=1; done
wait
eq "parallel: all 12 notify lines" "$(grep -c '^- 2026-10-23 17:30 parallel ' "$L")" "12"
eq "parallel: never a short read" "$SHORT" "0"
eq "parallel: lock released" "$([ -d "$S/.ledger.lock" ] && echo held || echo free)" "free"

# --- roles.json: the manager (ledger id) and the newest live ow-redeploy-* worker, each with pid and socket; no
# redeploy worker = null; rewritten only when it changes
cat > "$STUB_AGENTS" <<JSON
[{"name": "overwatch", "id": "aaaaaaaa", "sessionId": "aaaaaaaa-1", "kind": "interactive", "status": "idle", "state": null, "startedAt": $T1, "cwd": "/w", "pid": 4242},
 {"name": "ow-redeploy-0900", "sessionId": "33333333-1", "kind": "background", "status": "idle", "state": "stopped", "startedAt": $T1, "cwd": "/w/shop-deploy", "pid": 4343},
 {"name": "ow-redeploy-1012", "sessionId": "44444444-1", "kind": "background", "status": "busy", "state": "working", "startedAt": $T2, "cwd": "/w/shop-deploy", "pid": 4444}]
JSON
OW_SOCK_DIR=/socks "$R" > /dev/null; eq "roles: render rc" "$?" "0"
ROLES=$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); m=d["manager"]; r=d["redeploy"]
print(m["id"], m["pid"], m["socket"], m["name"], m["since"]); print(r["name"], r["socket"], r["id"])' "$S/roles.json")
eq "roles: manager and redeploy" "$ROLES" "aaaaaaaa 4242 /socks/4242.sock overwatch 2026-10-23 15:00
ow-redeploy-1012 /socks/4444.sock 44444444"
M1=$(stat -f %m "$S/roles.json"); sleep 1
OW_SOCK_DIR=/socks "$R" > /dev/null
eq "roles: unchanged inputs, file not rewritten" "$(stat -f %m "$S/roles.json")" "$M1"
agents w-one
"$R" > /dev/null
eq "roles: no redeploy worker = null" "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["redeploy"])' "$S/roles.json")" "None"
done_
