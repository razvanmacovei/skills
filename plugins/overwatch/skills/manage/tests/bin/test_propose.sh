#!/bin/bash
# propose.py rules as pure functions (fixture data), then propose.sh end to end: the queue-line format, and a proposal
# already queued or recorded in decisions.md is never printed again.
. "$(dirname "$0")/lib.sh"
S="$OW_STATE"
py() { python3 -I -c "import sys; sys.path.insert(0, '$BIN'); import propose, datetime
$1"; }
# (a) model by size
ROWS='[dict(size="S", model="sonnet", outcome="done", project="s%d" % i) for i in range(5)] + [dict(size="S", model="claude-opus-5-6", outcome="parked" if i < 2 else "done", project="o%d" % i) for i in range(5)]'
eq "a: sonnet as good -> the standing rule, never a setting" "$(py "print(propose.model_by_size($ROWS, {}))")" \
  "[('standing rule \"#model sonnet for S rows\"', 'rework (parked or reopened): sonnet S rows 0/5 (0%), opus 2/5 (40%)')]"
eq "a: sonnet worse (a reopen counts) -> the reverse rule" "$(py "print(propose.model_by_size($ROWS, {}, frozenset(['s0','s1','s2']))[0][0])")" 'standing rule "no #model sonnet for S rows: they run on worker_model"'
eq "a: under 5 rows -> nothing" "$(py "print(propose.model_by_size(($ROWS)[:4] + ($ROWS)[5:], {}))")" "[]"
# (b) night cadence
NOW='datetime.datetime(2026, 10, 28, 8, 0)'
P='[(datetime.datetime(2026, 10, 27, 22, 0) + datetime.timedelta(minutes=18 * i), i % 10 != 0) for i in range(30)]'
eq "b: 90% quiet nights -> quiet_hours" "$(py "print(propose.night_cadence($P, {}, $NOW))")" "[('set quiet_hours to 22:00-07:00', '90% of 30 passes between 22:00 and 07:00 in the last 3 days were quiet')]"
eq "b: already set -> nothing" "$(py "print(propose.night_cadence($P, {'quiet_hours': '23:00-06:00'}, $NOW))")" "[]"
eq "b: busy nights -> nothing" "$(py "print(propose.night_cadence([(t, i % 2 == 0) for i, (t, q) in enumerate($P)], {}, $NOW))")" "[]"
eq "b: day passes do not count" "$(py "print(propose.night_cadence([(datetime.datetime(2026, 10, 27, 12, 0), True)] * 30, {}, $NOW))")" "[]"
# (c) repeated answers
A='[("2026-10-26 10:00", "merge on green, dev only"), ("2026-10-27 11:00", "Merge on green; dev only."), ("2026-10-28 09:00", "merge on green dev only"), ("2026-10-28 09:05", "yes"), ("2026-10-28 09:06", "yes"), ("2026-10-28 09:07", "yes")]'
eq "c: 3 times -> standing rule; short answers ignored" "$(py "print(propose.repeated_answers($A, ''))")" \
  "[('standing rule \"merge on green dev only\"', 'given 3 times to queue questions: 2026-10-26 10:00, 2026-10-27 11:00, 2026-10-28 09:00')]"
eq "c: already a rule -> nothing" "$(py "print(propose.repeated_answers($A, '- 2026-10-21 | ALL | Merge on green, dev only'))")" "[]"
# (d) cost outliers
C='[dict(name="w%d" % i, project="row %d" % i, tokens_in=100) for i in range(9)] + [dict(name="big", project="huge row", tokens_in=1000)]'
eq "d: > 3x median -> split note" "$(py "print(propose.cost_outliers($C))")" "[('split rows like huge row', 'big used 1,000 tokens, 10.0x the median 100 of the last 10 rows')]"
eq "d: under 5 rows -> nothing" "$(py "print(propose.cost_outliers(($C)[-3:]))")" "[]"

# end to end: queue lines, then no repeat once queued or decided
python3 -c 'import json
rows = [dict(name="w%d" % i, project="row %d" % i, tokens_in=100, retired_at="2026-10-28 09:00") for i in range(9)] + [dict(name="big", project="huge row", tokens_in=1000)]
print("\n".join(json.dumps(r) for r in rows))' > "$S/metrics.jsonl"
printf '# L\n\n## Decision queue\n\n## Crons\n' > "$S/ledger.md"
out=$(OW_NOW="2026-10-28 08:03" "$BIN/propose.sh"); rc=$?
eq "propose rc" "$rc" 0
eq "queue line" "$out" "- 08:03 | overwatch | Proposal: split rows like huge row | options: Apply; Skip | details: big used 1,000 tokens, 10.0x the median 100 of the last 10 rows"
printf '# L\n\n## Decision queue\n\n%s\n\n## Crons\n' "$out" > "$S/ledger.md"
eq "queued -> not again" "$(OW_NOW="2026-10-28 08:05" "$BIN/propose.sh")" ""
printf '# L\n\n## Decision queue\n\n## Crons\n' > "$S/ledger.md"
printf -- '- 2026-10-28 | overwatch | Proposal skipped: split rows like huge row (owner 08:10)\n' > "$S/decisions.md"
eq "skipped -> not again" "$(OW_NOW="2026-10-28 08:15" "$BIN/propose.sh")" ""
done_
