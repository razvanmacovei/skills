#!/bin/bash
# retire.sh leaves a durable row in ledger-archive/roster-done.md before it removes a worker: the Live sessions row's project, title, model and
# started, the id, when it was retired and the journal; the file's header is created once; a worker with no Live
# sessions row still gets a row named after it. The stub claude records stop and rm; nothing real is touched.
. "$(dirname "$0")/lib.sh"
R="$BIN/retire.sh"
A="$T/state/ledger-archive/roster-done.md"
mkdir -p "$T/state/journals" "$T/state/prompts"
cat > "$T/state/ledger.md" <<'LEDGER'
# Ledger
## Manager
- session: overwatch, id e420e1b0

## Live sessions

| name | id | title | project | model | state | started | active | journal | progress | now | next | blocked-on | goal |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ow-job-key | bbbb2222 | JOB - export skips empty orders | job export skips empty orders APP-194 | opus 5.6 | idle | 2026-10-26 10:35 | 11:27 | 11:26 11/11 |  | 11:26 DONE | none |  | g |

## Notify log
LEDGER
echo "Journal: $T/state/journals/job-export-skips-empty-orders-app-194.md  (none yet)" > "$T/state/prompts/ow-job-key.md"
echo "# journal" > "$T/state/journals/job-export-skips-empty-orders-app-194.md"
echo "# journal" > "$T/state/journals/ow-plain.md"
cat > "$STUB_AGENTS" <<'JSON'
[{"name": "ow-job-key", "sessionId": "bbbb2222-0000-0000-0000-000000000000", "kind": "background", "state": "ended", "startedAt": 1},
 {"name": "ow-plain", "sessionId": "abcd1234-0000-0000-0000-000000000000", "kind": "background", "state": "ended", "startedAt": 1}]
JSON

OUT=$("$R" ow-job-key 2>&1); RC=$?
eq "retire rc" "$RC" "0"
has "retire msg" "$OUT" "retired ow-job-key bbbb2222"
has "claude rm ran" "$(cat "$STUB_LOG")" "argv:rm"
eq "header once" "$(grep -c '^| project | goal | priority | source | status | grants | model | journal |$' "$A")" "1"
ROW=$(grep '^| job export skips empty orders' "$A")
has "row: project and title" "$ROW" "| job export skips empty orders APP-194 | JOB - export skips empty orders | 0 |"
has "row: worker, id, started" "$ROW" "| worker ow-job-key (bbbb2222), started 2026-10-26 10:35 |"
has "row: retired when" "$ROW" "| retired $(date +%Y-%m-%d) "
has "row: removed by the manager" "$ROW" "(worker removed by the manager) |"
has "row: model and journal" "$ROW" "| opus 5.6 | journals/job-export-skips-empty-orders-app-194.md |"
eq "row: 8 cells" "$(printf '%s' "$ROW" | tr -cd '|' | wc -c | tr -d ' ')" "9"
has "notify line still written" "$(cat "$T/state/ledger.md")" "retired worker ow-job-key (bbbb2222); journal job-export-skips-empty-orders-app-194.md"

# no Live sessions row: the row is named after the worker, its own journal; the header is not written twice
OUT=$("$R" ow-plain 2>&1); RC=$?
eq "plain retire rc" "$RC" "0"
eq "header still once" "$(grep -c '^| project | goal |' "$A")" "1"
has "plain row" "$(grep '^| ow-plain' "$A")" "| ow-plain |  | 0 | worker ow-plain (abcd1234) | retired "
has "plain journal" "$(grep '^| ow-plain' "$A")" "| journals/ow-plain.md |"

# a refusal (no journal) writes no row
cat > "$STUB_AGENTS" <<'JSON'
[{"name": "ow-nojournal", "sessionId": "ffff0000-0000-0000-0000-000000000000", "kind": "background", "state": "ended", "startedAt": 1}]
JSON
OUT=$("$R" ow-nojournal 2>&1); RC=$?
eq "no journal rc" "$RC" "3"
hasnt "no row for a refused retire" "$(cat "$A")" "ow-nojournal"

# a forced retire without a journal says so (ledger row and notify line), never a journal name that is not there
OUT=$("$R" ow-nojournal --force 2>&1); RC=$?
eq "forced, no journal: rc" "$RC" "0"
has "forced, no journal: stdout" "$OUT" "NO JOURNAL (forced retire"
has "forced, no journal: notify" "$(cat "$T/state/ledger.md")" "retired worker ow-nojournal (ffff0000); NO JOURNAL (forced retire; the worker wrote none)"
has "forced, no journal: ledger row" "$(grep '^| ow-nojournal' "$A")" "| none (forced retire) |"
hasnt "forced, no journal: no fake file name" "$(grep '^| ow-nojournal' "$A")" "journals/ow-nojournal.md"

# metrics.sh ran after the retire: one fact line for the worker in metrics.jsonl
has "metrics line appended" "$(cat "$T/state/metrics.jsonl" 2>/dev/null)" '"name": "ow-job-key"'
done_
