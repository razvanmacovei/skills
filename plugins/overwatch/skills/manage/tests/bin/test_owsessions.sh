#!/bin/bash
# owsessions.py: liveness, the manager (ledger id first, then the newest live interactive by name) and stray manager
# forks, through its CLI on agents snapshots, as the bridge, overwatch-manager, sessions.sh and ledger.py use it.
. "$(dirname "$0")/lib.sh"
PY="$BIN/owsessions.py"
L="$OW_STATE/ledger.md"
cat > "$L" <<'MD'
# Ledger
## Manager

- session: overwatch, id abcd1234 (ListAgents ref 7fbfae), interactive
- previous manager: overwatch e4db96a0 (died)
## Roster
MD
J="$T/jobs"; mkdir -p "$J/fork" "$J/worker"
cat > "$J/fork/state.json" <<'JSON'
{"sessionId": "e49d5988-0000", "respawnFlags": ["--fork-session", "--resume", "/p/e4db96a0-4c20.jsonl", "--name", "copy"]}
JSON
cat > "$J/worker/state.json" <<'JSON'
{"sessionId": "77777777-0000", "respawnFlags": ["--fork-session", "--resume", "/p/99999999-0000.jsonl"]}
JSON
# classify <agents json> <python expression on d>
q() { echo "$1" | python3 "$PY" classify "$L" "$J" | python3 -c "import json,sys; d=json.load(sys.stdin); print($2)"; }
MGR='{"name": "overwatch", "sessionId": "abcd1234-0000", "kind": "interactive", "status": "idle", "startedAt": 5}'

# ---- liveness and the manager
eq "live manager by ledger id" "$(q "[$MGR]" 'd["manager"]["sessionId"][:8], d["by"]')" "abcd1234 ledger"
eq "ledger id wins over the name" \
  "$(q '[{"name": "renamed", "sessionId": "abcd1234-0000", "kind": "interactive", "status": "busy"}]' 'd["manager"]["name"]')" "renamed"
eq "dead manager, nothing live" "$(q '[]' 'd["manager"], d["ledger_id"], d["strays"]')" "None abcd1234 []"
eq "row without a status is not live" \
  "$(q '[{"name": "overwatch", "sessionId": "abcd1234-0000", "kind": "interactive"}]' 'd["manager"]')" "None"
eq "a dead-pid row the bridge marked dead is not live" \
  "$(q '[{"name": "overwatch", "sessionId": "abcd1234-0000", "kind": "interactive", "status": "idle", "state": "dead"}]' 'd["manager"]')" "None"
eq "boot gap: new interactive found by name" \
  "$(q '[{"name": "overwatch", "sessionId": "eeee5555-0000", "kind": "interactive", "status": "idle", "startedAt": 1},
        {"name": "overwatch", "sessionId": "ffff6666-0000", "kind": "interactive", "status": "idle", "startedAt": 2}]' \
     'd["manager"]["sessionId"][:8], d["by"], [s["sessionId"][:8] for s in d["duplicates"]]')" "ffff6666 name ['eeee5555']"
eq "a background session named overwatch is never the manager" \
  "$(q '[{"name": "overwatch", "sessionId": "eeee5555-0000", "kind": "background", "status": "idle"}]' 'd["manager"], len(d["strays"])')" "None 1"

# ---- strays
STRAYS='[{"name": "overwatch", "sessionId": "e47809b0-0000", "kind": "background", "state": "stopped"},
 {"name": "overwatch (2)", "sessionId": "e49d5988-0000", "kind": "background", "status": "waiting", "state": "blocked"},
 {"name": "copy", "sessionId": "e49d5988-0000", "kind": "background", "status": "idle"},
 {"name": "ow-worker", "sessionId": "77777777-0000", "kind": "background", "status": "busy"},
 {"name": "ow-plain", "sessionId": "88888888-0000", "kind": "background", "status": "busy"}]'
eq "stray ids" "$(q "[$MGR, ${STRAYS#[}" '" ".join(s["sessionId"][:8] + ":" + s["name"] for s in d["strays"])')" \
  "e47809b0:overwatch e49d5988:overwatch (2) e49d5988:copy"
eq "manager kept with strays around" "$(q "[$MGR, ${STRAYS#[}" 'd["manager"]["sessionId"][:8]')" "abcd1234"
has "stopped reason" "$(q "$STRAYS" 'd["strays"][0]["stray_reason"]')" "stopped session that still carries the manager name"
has "copy reason" "$(q "$STRAYS" 'd["strays"][1]["stray_reason"]')" "copy of the manager"
has "fork of a previous manager transcript" "$(q "$STRAYS" 'd["strays"][2]["stray_reason"]')" "fork of the manager transcript (e4db96a0)"
eq "a fork of an unrelated transcript is a worker" "$(q "$STRAYS" '"77777777" in str(d["strays"])')" "False"
eq "name (N) of another session is not a stray" \
  "$(q '[{"name": "ow-x (2)", "sessionId": "12121212-0000", "kind": "background", "status": "idle"}]' 'd["strays"]')" "[]"

# ---- ledger without a Manager section: the default name, no id
: > "$OW_STATE/empty.md"
eq "no ledger: newest interactive overwatch" \
  "$(echo "[$MGR]" | python3 "$PY" classify "$OW_STATE/empty.md" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["by"], d["manager_name"])')" "name overwatch"

# ---- annotate (the bridge's /agents roles)
eq "annotate roles" "$(cd "$BIN" && python3 -c '
import json, sys, owsessions
rows = json.loads(sys.argv[1]); text = open(sys.argv[2]).read()
print(" ".join(r["role"] or "-" for r in owsessions.annotate(rows, text, owsessions.job_flags(sys.argv[3]))))' \
  "[$MGR, ${STRAYS#[}" "$L" "$J")" "manager stray stray stray - -"

# ---- usage
python3 "$PY" 2>/dev/null; eq "usage rc" "$?" "2"
# ---- an unavailable session list (empty or non-JSON stdin) is no verdict, never "no manager live"
OUT=$(printf '' | python3 "$PY" classify "$L" "$J" 2>/dev/null); eq "empty stdin rc" "$?" "3"; eq "empty stdin: no output" "$OUT" ""
OUT=$(echo 'Error: x' | python3 "$PY" classify "$L" "$J" 2>/dev/null); eq "non-JSON stdin rc" "$?" "3"
OUT=$(echo '{"a": 1}' | python3 "$PY" classify "$L" "$J" 2>/dev/null); eq "non-list stdin rc" "$?" "3"
done_
