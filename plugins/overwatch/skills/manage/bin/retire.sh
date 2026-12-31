#!/bin/bash
# Stop and remove one background worker the safe way: lockless `claude stop` when it is still live, a check that its
# journal exists (the successor's only memory), then lockless `claude rm`. Refuses without --force when the journal is
# missing or empty, or when the session is the manager.
# Usage: retire.sh <name | 8-hex id> [--force]
# Afterwards metrics.sh appends the worker's facts (time, PR, tokens, outcome) to $OW_STATE/metrics.jsonl.
# Exit: 0 removed, 1 claude failed, 2 bad arguments or no such session, 3 refused (no journal, manager, agents
# unavailable).
set -u
. "$(dirname "$0")/common.sh"
BIN="$(cd "$(dirname "$0")" && pwd)"
KEY="${1:?usage: retire.sh <name|id> [--force]}"
FORCE=0; [ "${2:-}" = "--force" ] && FORCE=1
AGENTS=$(ANTHROPIC_CONFIG_DIR="$OW_STATE/anthropic-empty" claude agents --json --all 2>/dev/null) || AGENTS=""
[ -n "$AGENTS" ] || { echo "claude agents list unavailable; refusing"; exit 3; }
# The agents JSON travels in an env var: a heredoc script already owns python's stdin, so a pipe into it is never read.
ROW=$(OW_AGENTS_JSON="$AGENTS" python3 -I - "$KEY" "$OW_LEDGER" "$BIN" <<'PY'
import json, os, sys
key, ledger_path, bin_dir = sys.argv[1:4]
sys.path.insert(0, bin_dir)
import owsessions
try:
    rows = json.loads(os.environ.get("OW_AGENTS_JSON", ""))
except ValueError:
    sys.exit(3)
try:
    text = open(ledger_path, encoding="utf-8").read()
except OSError:
    text = ""
rows = owsessions.annotate(rows, text)
hits = [s for s in rows if s.get("name") == key or (s.get("sessionId") or "").startswith(key)]
hits.sort(key=lambda s: (not owsessions.is_live(s), -int(s.get("startedAt") or 0)))
if not hits:
    print("NONE"); sys.exit(0)
s = hits[0]
print("\t".join([s.get("name") or "", owsessions.short(s), s.get("kind") or "", "live" if owsessions.is_live(s) else "ended",
                 s.get("role") or ""]))
PY
)
[ "$ROW" != "NONE" ] || { echo "no session named or starting with $KEY"; exit 2; }
IFS=$'\t' read -r NAME ID KIND LIVE ROLE <<< "$ROW"
if [ "$ROLE" = manager ]; then echo "$NAME $ID is the manager; not retiring it"; exit 3; fi
if [ "$KIND" != background ] && [ "$FORCE" != 1 ]; then echo "$NAME $ID is $KIND, not a background worker (--force to remove anyway)"; exit 3; fi
JOURNAL=$(sed -n 's/^Journal: \([^ ]*\.md\).*/\1/p' "$OW_STATE/prompts/$NAME.md" 2>/dev/null | head -1)
[ -n "$JOURNAL" ] || JOURNAL="$OW_STATE/journals/$NAME.md"
if [ ! -s "$JOURNAL" ] && [ "$FORCE" != 1 ]; then
  echo "no journal at $JOURNAL for $NAME $ID; ask the worker to write it first, or --force"; exit 3
fi
# never report a journal that is not there: a forced retire without one says so in the ledger and the notify line
if [ -s "$JOURNAL" ]; then JNOTE="journal $(basename "$JOURNAL")"; else JNOTE="NO JOURNAL (forced retire; the worker wrote none)"; fi
# A durable row before the session leaves claude agents (the generated Live sessions block drops it on the next render):
# ledger-archive/roster-done.md, Roster-shaped, which the UI merges into the Roster, so a Done task page keeps its worker.
OW_STATE="$OW_STATE" python3 -I - "$OW_LEDGER" "$NAME" "$ID" "$JOURNAL" <<'PY' || echo "warning: no roster-done row for $NAME $ID"
import datetime, os, sys
ledger_path, name, sid, journal = sys.argv[1:5]
try:
    lines = open(ledger_path, encoding="utf-8").read().split("\n")
except OSError:
    lines = []
cells = lambda l: [c.strip() for c in l.strip().strip("|").split("|")]
row, header, in_live = {}, None, False
for l in lines:
    if l.startswith("## "):
        in_live = l[3:].strip() == "Live sessions"
        header = None
        continue
    if not in_live or not l.strip().startswith("|"):
        continue
    if header is None:
        header = cells(l)
        continue
    c = dict(zip(header, cells(l)))
    if c.get("name") == name or (c.get("id") and sid.startswith(c["id"][:8])):
        row = c
        break
clean = lambda s: " ".join((s or "").replace("|", "/").split())
ended = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
started = clean(row.get("started", ""))
out = [clean(row.get("project", "")) or name, clean(row.get("title", "")), "0",
       "worker {} ({}){}".format(name, sid, ", started " + started if started else ""),
       "retired {} (worker removed by the manager)".format(ended), "", clean(row.get("model", "")),
       "journals/" + os.path.basename(journal) if os.path.exists(journal) else "none (forced retire)"]
path = os.path.join(os.environ["OW_STATE"], "ledger-archive", "roster-done.md")
os.makedirs(os.path.dirname(path), exist_ok=True)
new = not os.path.exists(path)
with open(path, "a", encoding="utf-8") as f:
    if new:
        f.write("# Roster archive (done and withdrawn rows, moved here by render-ledger.sh; newest last)\n\n"
                "| project | goal | priority | source | status | grants | model | journal |\n"
                "| --- | --- | --- | --- | --- | --- | --- | --- |\n")
    f.write("| " + " | ".join(out) + " |\n")
PY
if [ "$LIVE" = live ]; then
  ANTHROPIC_CONFIG_DIR="$OW_STATE/anthropic-empty" claude stop "$ID" > /dev/null 2>&1 || { echo "claude stop $ID failed"; exit 1; }
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    sleep 1
    A=$(ANTHROPIC_CONFIG_DIR="$OW_STATE/anthropic-empty" claude agents --json 2>/dev/null) || continue
    printf '%s\n' "$A" | python3 -I -c 'import json,sys; rows=json.load(sys.stdin); sys.exit(0 if not any((s.get("sessionId") or "").startswith(sys.argv[1]) and s.get("status") for s in rows) else 1)' "$ID" && break
  done
fi
ANTHROPIC_CONFIG_DIR="$OW_STATE/anthropic-empty" claude rm "$ID" > /dev/null 2>&1 || { echo "claude rm $ID failed"; exit 1; }
"$BIN/notify.sh" "retired worker $NAME ($ID); $JNOTE" > /dev/null 2>&1 || true
# one fact line for propose.sh (metrics.jsonl); never a reason to fail the retire
"$BIN/metrics.sh" "$NAME" "$ID" > /dev/null 2>&1 || true
echo "retired $NAME $ID ($JNOTE)"
