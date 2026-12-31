#!/bin/bash
# sweep.sh: the dry run changes nothing; --apply moves old Done rows, old Answers of Done projects and old closed
# inbox/answers lines into $OW_STATE/archive/ (grants, ALL lines, Standing rules, open and recent lines stay), deletes
# screenshots older than shot_days and moves proof tooling out of shots-*; a second --apply finds nothing.
. "$(dirname "$0")/lib.sh"
S="$OW_STATE"
export OW_TODAY=2026-10-28 OW_SWEEP_NO_GIT=1 OW_SWEEP_PROJECTS_DIR="$T/projects"
mkdir -p "$T/projects" "$S/journals/shots-ui/.playwright-cli"
echo '{"shot_days": 7, "transcript_days": 0}' > "$S/settings.json"
cat > "$S/projects.md" <<'MD'
# Projects

## Active

- live row APP-1 | goal | src | #repo r #tracker APP-1

## Done (move rows here, newest first)
- 2026-10-27 recent done APP-3 | DONE: fresh
- 2026-10-01 09:00 old done APP-2 | DONE: merged
  continuation of the old row
- 2026-10-02 parked then done | done 2026-10-26 | finished late
MD
cat > "$S/decisions.md" <<'MD'
# Decisions

## Standing rules (2026-10-01)
- 2026-10-01 | ALL | never print secrets

## Answers
- 2026-10-01 | ALL | GRANT merge-dev: merge on green
- 2026-10-01 | APP-2 | old answer of a Done card
- 2026-10-01 | old done APP-2 | DECISION GRANT bridge-models: kept
- 2026-10-01 | live row APP-1 | still open
- 2026-10-01 | APP-1, APP-2 | one open, one done
- 2026-10-26 | APP-2 | recent answer
MD
cat > "$S/inbox.md" <<'MD'
# Inbox

## Lines
- 2026-10-01 10:00 | old idea | status: new | status: taken 10:01, task: x
- 2026-10-01 10:02 | old open idea | status: new
- 2026-10-27 10:00 | new idea | status: new | status: answered 10:01, ok
MD
cat > "$S/answers.md" <<'MD'
# Answers

## Lines
- 2026-10-01 11:00 | answer | t | yes | re: - | status: pending | status: taken 11:01
- 2026-10-01 11:05 | answer | t | still | re: - | status: pending
MD
touch "$S/journals/shots-ui/old.png" "$S/journals/shots-ui/new.png" "$S/journals/shots-ui/shoot.js" "$S/journals/shots-ui/.playwright-cli/log.txt"
touch -t 202610010000 "$S/journals/shots-ui/old.png"
for f in projects decisions inbox answers; do cp "$S/$f.md" "$T/$f.before"; done

out=$("$BIN/sweep.sh" 2>&1); rc=$?
eq "dry run exit" "$rc" 0
has "dry: projects" "$out" "would archive 1 line(s) of projects.md -> archive/projects-done.md"
has "dry: decisions" "$out" "would archive 1 line(s) of decisions.md -> archive/decisions-answers.md"
has "dry: inbox" "$out" "would archive 1 line(s) of inbox.md -> archive/inbox.md"
has "dry: answers" "$out" "would archive 1 line(s) of answers.md -> archive/answers.md"
has "dry: old screenshot" "$out" "would delete $S/journals/shots-ui/old.png (screenshot"
has "dry: tooling" "$out" "would move $S/journals/shots-ui/shoot.js -> $S/journals/archive/tooling/shots-ui/shoot.js"
has "dry: playwright dir" "$out" "would move $S/journals/shots-ui/.playwright-cli -> $S/journals/archive/tooling/shots-ui/.playwright-cli"
has "dry: summary format kept" "$out" "mode=dry-run, transcript_days=0, prompt_days=30"
for f in projects decisions inbox answers; do eq "dry: $f.md untouched" "$(cmp -s "$S/$f.md" "$T/$f.before" && echo same)" same; done
[ -e "$S/archive" ] && bad "dry: no archive dir" || ok
[ -f "$S/journals/shots-ui/old.png" ] && ok || bad "dry: screenshot kept"

mkdir -p "$S/secrets" && chmod 700 "$S/secrets" && echo '{"token": "x"}' > "$S/secrets/old-key.json" && chmod 600 "$S/secrets/old-key.json"
touch -t 202501010000 "$S/secrets/old-key.json"
out=$("$BIN/sweep.sh" --apply 2>&1); rc=$?
eq "apply exit" "$rc" 0
eq "apply: secrets/ never touched" "$(cat "$S/secrets/old-key.json")" '{"token": "x"}'
hasnt "apply: secrets/ never named" "$out" "secrets"
P=$(cat "$S/projects.md"); A=$(cat "$S/archive/projects-done.md")
hasnt "apply: old Done row gone" "$P" "old done APP-2"; hasnt "apply: its continuation gone" "$P" "continuation of the old row"
has "apply: old row archived" "$A" "- 2026-10-01 09:00 old done APP-2 | DONE: merged"$'\n'"  continuation of the old row"
has "apply: archive has a Done header" "$A" "## Done"
has "apply: recent Done row stays" "$P" "recent done APP-3"
has "apply: done date field wins over the leading date" "$P" "parked then done"
has "apply: Active row stays" "$P" "- live row APP-1"
D=$(cat "$S/decisions.md"); DA=$(cat "$S/archive/decisions-answers.md")
has "apply: old answer of a Done card archived" "$DA" "- 2026-10-01 | APP-2 | old answer of a Done card"
hasnt "apply: and gone" "$D" "old answer of a Done card"
has "apply: ALL GRANT stays" "$D" "GRANT merge-dev: merge on green"
has "apply: project GRANT stays" "$D" "DECISION GRANT bridge-models: kept"
has "apply: standing rules stay" "$D" "never print secrets"
has "apply: open project answer stays" "$D" "still open"
has "apply: mixed open/done stays" "$D" "one open, one done"
has "apply: recent answer stays" "$D" "recent answer"
I=$(cat "$S/inbox.md"); has "apply: inbox archive" "$(cat "$S/archive/inbox.md")" "old idea | status: new | status: taken 10:01"
hasnt "apply: closed old inbox line gone" "$I" "| old idea |"; has "apply: open inbox stays" "$I" "old open idea"; has "apply: recent closed stays" "$I" "new idea"
AN=$(cat "$S/answers.md"); has "apply: answers archive" "$(cat "$S/archive/answers.md")" "| yes | re: - | status: pending | status: taken 11:01"
has "apply: pending answer stays" "$AN" "| still |"
[ -f "$S/journals/shots-ui/old.png" ] && bad "apply: old screenshot deleted" || ok
[ -f "$S/journals/shots-ui/new.png" ] && ok || bad "apply: new screenshot kept"
[ -f "$S/journals/archive/tooling/shots-ui/shoot.js" ] && ok || bad "apply: tooling moved"
[ -f "$S/journals/archive/tooling/shots-ui/.playwright-cli/log.txt" ] && ok || bad "apply: playwright dir moved"
[ -e "$S/journals/shots-ui/.playwright-cli" ] && bad "apply: playwright dir left the shots folder" || ok
has "apply: summary" "$out" "mode=apply"

out=$("$BIN/sweep.sh" --apply 2>&1)
hasnt "second apply: nothing to archive" "$out" "archived"
eq "second apply: archive not duplicated" "$(grep -c 'old done APP-2' "$S/archive/projects-done.md")" 1
# archive-done.sh still sees the archived Done row (it owns its journal)
out=$("$BIN/archive-done.sh" 2>&1); has "archive-done reads archived rows" "$out" "old done app-2"

# metrics.jsonl and passes.log: lines of an earlier month move to archive/<name>-YYYY-MM.<ext>, this month stays
printf '{"name": "a", "retired_at": "2026-09-30 10:00"}\n{"name": "b", "retired_at": "2026-10-02 10:00"}\n' > "$S/metrics.jsonl"
printf '2026-09-30 23:00 quiet workers=0 open=0\n2026-10-27 10:00 busy workers=3 open=1\n' > "$S/passes.log"
out=$("$BIN/sweep.sh" 2>&1)
has "dry: monthly metrics" "$out" "would archive 1 line(s) of metrics.jsonl -> archive/ (earlier months)"
eq "dry: metrics untouched" "$(wc -l < "$S/metrics.jsonl" | tr -d ' ')" 2
out=$("$BIN/sweep.sh" --apply 2>&1)
eq "apply: this month stays" "$(cat "$S/metrics.jsonl")" '{"name": "b", "retired_at": "2026-10-02 10:00"}'
eq "apply: earlier month archived" "$(cat "$S/archive/metrics-2026-09.jsonl")" '{"name": "a", "retired_at": "2026-09-30 10:00"}'
eq "apply: passes this month stay" "$(cat "$S/passes.log")" "2026-10-27 10:00 busy workers=3 open=1"
eq "apply: passes archived" "$(cat "$S/archive/passes-2026-09.log")" "2026-09-30 23:00 quiet workers=0 open=0"
# transcripts: only old ones of sessions that ran in the workspace; the owner's other sessions stay
mkdir -p "$T/projects/p" "$T/ws"
echo '{"cwd": "'"$T/ws/repo"'"}' > "$T/projects/p/in.jsonl"; echo '{"cwd": "'"$T/ws-other"'"}' > "$T/projects/p/out.jsonl"
touch -t 202609010000 "$T/projects/p/in.jsonl" "$T/projects/p/out.jsonl"
out=$(OW_WORKSPACE="$T/ws" "$BIN/sweep.sh" --transcript-days 30 2>&1)
has "transcripts: old one of the workspace" "$out" "would delete $T/projects/p/in.jsonl"
hasnt "transcripts: another folder's stays" "$out" "out.jsonl"
done_
