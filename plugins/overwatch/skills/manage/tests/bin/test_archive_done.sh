#!/bin/bash
# archive-done.sh: dry run by default, --apply moves journal + prompt of Done rows at least N days old into dated
# archive dirs (names kept); Active and Parked rows, and files any open row still names, are never touched.
. "$(dirname "$0")/lib.sh"
S="$OW_STATE"; A="$BIN/archive-done.sh"
export OW_TODAY=2026-10-23
mkdir -p "$S/journals" "$S/prompts" "$S/ledger-archive"
cat > "$S/projects.md" <<'MD'
# Projects

Row format: `- <project> | <goal> | <source> | <tags>`

## Active

- live task | still running | src | #repo r
- shared active | uses a journal an old Done row also names | src

## Parked by the owner

- parked task | waiting | src | see journals/parked-ref.md

## Done (move rows here, newest first)
- 2026-10-22 10:00 recent task | done yesterday | done 2026-10-22 10:00 | #repo r
- old task | finished long ago | done 2026-10-10 09:00 | #repo r
- 2026-10-09 12:00 old stamped task | no done field, leading date counts
- 2026-10-08 08:00 old shared with active | journal also used by an Active row
- 2026-10-07 07:00 old shared with recent | journal also used by the recent Done row
- old parked ref | parked row names this journal | done 2026-10-05
- no date task | no stamp at all
- 2026-10-01 01:00 old without roster | no Roster row
- 2026-10-02 02:00 old collides | target already exists
MD
cat > "$S/ledger.md" <<'MD'
# Ledger
## Roster

| project | goal | priority | source | status | grants | model | journal |
| --- | --- | --- | --- | --- | --- | --- | --- |
| live task | g | 1 | s | active (w-live 1234abcd since 15:00) | none | opus | journals/w-live.md |
| shared active | g | 1 | s | active | none | opus | journals/w-shared.md |
| recent task | g | 1 | s | done 10:00 | none | opus | journals/w-recent.md |
| parked task | g | 1 | s | parked | none | opus | journals/w-parked.md |
| old stamped task | g | 1 | s | done | none | opus | journals/w-stamped.md |
| old shared with active | g | 1 | s | done | none | opus | journals/w-shared.md |
| old shared with recent + recent task | g | 1 | s | done | none | opus | journals/w-recent.md |
| old parked ref | g | 1 | s | done | none | opus | journals/parked-ref.md |
| no date task | g | 1 | s | done | none | opus | journals/w-nodate.md |
| old collides | g | 1 | s | done | none | opus | journals/w-collide.md |
MD
cat > "$S/ledger-archive/2026-10-11-aaaa.md" <<'MD'
## Roster
| project | goal | priority | source | status | grants | model | journal |
| --- | --- | --- | --- | --- | --- | --- | --- |
| old task | g | 1 | s | done | none | opus | journals/w-old.md, journals/plan-w-old.md |
MD
# An older roll of the ledger still lists a task as active that ledger.md has since marked done: the newest wins.
cat > "$S/ledger-archive/2026-10-12-bbbb.md" <<'MD'
## Roster
| project | goal | priority | source | status | grants | model | journal |
| --- | --- | --- | --- | --- | --- | --- | --- |
| old stamped task | g | 1 | s | active (w-stamped 5678abcd since 09:00) | none | opus | journals/w-stamped.md |
MD
for n in w-live w-shared w-recent w-parked w-stamped parked-ref w-nodate w-collide w-old plan-w-old; do
  echo "journal $n" > "$S/journals/$n.md"; echo "prompt $n" > "$S/prompts/$n.md"
done
rm "$S/prompts/plan-w-old.md"                       # a plan journal has no prompt of its own
mkdir -p "$S/journals/archive/2026-10-02"; echo "older copy" > "$S/journals/archive/2026-10-02/w-collide.md"
snapshot() { (cd "$S" && find journals prompts -type f | sort | xargs shasum); }
BEFORE=$(snapshot)

OUT=$("$A"); RC=$?
eq "default dry run rc" "$RC" "0"
has "dry run lists old task" "$OUT" "would move journals/w-old.md -> journals/archive/2026-10-10/w-old.md"
has "dry run lists its prompt" "$OUT" "would move prompts/w-old.md -> prompts/archive/2026-10-10/w-old.md"
has "plan journal of the same row" "$OUT" "would move journals/plan-w-old.md -> journals/archive/2026-10-10/plan-w-old.md"
has "leading date when no done field" "$OUT" "would move journals/w-stamped.md -> journals/archive/2026-10-09/w-stamped.md"
has "recent row skipped" "$OUT" "skip row 'recent task': done 2026-10-22 (1 d < 7 d)"
has "no date skipped" "$OUT" "skip row 'no date task': no done date"
has "no roster skipped" "$OUT" "skip row 'old without roster': no journal in any Roster table"
has "shared with active kept" "$OUT" "skip journals/w-shared.md (row 'old shared with active'): still named by an open row"
has "named by a parked row kept" "$OUT" "skip journals/parked-ref.md (row 'old parked ref'): still named by an open row"
has "shared with a recent done row waits" "$OUT" "skip journals/w-recent.md: also named by row 'recent task', done 2026-10-22"
has "target exists" "$OUT" "skip journals/w-collide.md -> journals/archive/2026-10-02/w-collide.md: target exists"
has "summary" "$OUT" "days=7 today=2026-10-23 done_rows=9 files=5 mode=dry-run"
hasnt "a clashing journal keeps its prompt too" "$OUT" "would move prompts/w-collide.md"
hasnt "active journal never listed" "$OUT" "w-live"
hasnt "parked journal never listed" "$OUT" "w-parked"
eq "dry run moved nothing" "$(snapshot)" "$BEFORE"

eq "N as a plain argument" "$("$A" 14 | tail -1)" "days=14 today=2026-10-23 done_rows=9 files=2 mode=dry-run"
OUT=$("$A" --days x); eq "bad days rc" "$?" "2"; has "bad days msg" "$OUT" "bad days: x"

OUT=$("$A" --apply)
has "apply reports moves" "$OUT" "moved journals/w-old.md -> journals/archive/2026-10-10/w-old.md"
eq "journal moved, name kept" "$(cat "$S/journals/archive/2026-10-10/w-old.md")" "journal w-old"
eq "prompt moved, name kept" "$(cat "$S/prompts/archive/2026-10-10/w-old.md")" "prompt w-old"
[ ! -e "$S/journals/w-old.md" ] && [ ! -e "$S/prompts/w-old.md" ] && ok || bad "sources gone after apply"
for n in w-live w-shared w-recent w-parked parked-ref w-nodate w-collide; do
  [ -f "$S/journals/$n.md" ] && [ -f "$S/prompts/$n.md" ] && ok || bad "kept in place: $n"
done
eq "existing archive copy untouched" "$(cat "$S/journals/archive/2026-10-02/w-collide.md")" "older copy"
eq "second apply has nothing left" "$("$A" --apply | tail -1)" "days=7 today=2026-10-23 done_rows=9 files=0 mode=apply"
done_
