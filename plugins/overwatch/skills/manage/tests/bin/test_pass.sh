#!/bin/bash
# pass.sh: the open Decision queue lines with the #hash an answer carries, and a queue answer matched to its line by
# that hash. A line may end with " | options: A; B" and " | details: ..." segments; the hash covers only
# "<project>|<text>" without them, so adding options to an open line keeps its hash. The literal hashes below are
# also asserted by overwatch-ui tests/test_decisions_block.py (the UI must compute the same key).
. "$(dirname "$0")/lib.sh"
S="$OW_STATE"
printf '# Ledger\n\n## Decision queue\n\nOne line per open item.\n- 16:50 | p | Merge now? | options: yes; no | details: CI green\n- 16:51 | q | Old style question\n- 16:52 | r | a | b | details: x\n\n## Crons\n' > "$S/ledger.md"
printf '# Answers\n\n- 2026-10-26 16:55 | answer | p | yes | re: queue 16:50 #3c4c65 | status: pending\n' > "$S/answers.md"
out=$("$BIN/pass.sh" 2>&1); rc=$?
eq "pass exit" "$rc" 0
has "options line hashes project|text only" "$out" "- 16:50 | p | Merge now? | options: yes; no | details: CI green  #3c4c65"
has "old 3-field line keeps its hash" "$out" "- 16:51 | q | Old style question  #$(printf 'q|Old style question' | shasum | cut -c1-6)"
has "a | inside the text stays text" "$out" "- 16:52 | r | a | b | details: x  #$(printf 'r|a | b' | shasum | cut -c1-6)"
has "answer matched by hash" "$out" "   -> queue line: - 16:50 | p | Merge now? | options: yes; no | details: CI green"
hasnt "no unmatched answer" "$out" "NOT FOUND"

# the same question without options carries the same hash: options added to an open line never orphan an answer
printf '# Ledger\n\n## Decision queue\n\n- 16:50 | p | Merge now?\n\n## Crons\n' > "$S/ledger.md"
out=$("$BIN/pass.sh" 2>&1)
has "plain line same hash" "$out" "- 16:50 | p | Merge now?  #3c4c65"
has "answer still matched" "$out" "   -> queue line: - 16:50 | p | Merge now?"

# task: and recommend: are peeled like options/details (the UI's QUEUE_FIELD): adding them keeps the hash
printf '# Ledger\n\n## Decision queue\n\n- 16:50 | p | Merge now? | options: yes; no | task: row p | recommend: yes\n\n## Crons\n' > "$S/ledger.md"
out=$(OW_NOW="2026-10-26 17:00" "$BIN/pass.sh" 2>&1)
has "task/recommend keep the hash" "$out" "- 16:50 | p | Merge now? | options: yes; no | task: row p | recommend: yes  #3c4c65"
hasnt "answered line is no open question" "$out" "OPEN-QUESTION"

# command: (run items), fields: and name: (secret items) are peeled too; an info: line is never nudged
printf '# Ledger\n\n## Decision queue\n\n- 16:10 | p | run: trust the folder | command: cd ~/x && claude | options: Ran it; Skip\n- 16:11 | p | secret: the dev API key | fields: user,password | name: dev-api\n- 16:12 | p | info: PR 12 merged\n\n## Crons\n' > "$S/ledger.md"
out=$(OW_NOW="2026-10-26 17:00" "$BIN/pass.sh" 2>&1)
has "run line hashes its text only" "$out" "| options: Ran it; Skip  #$(printf 'p|run: trust the folder' | shasum | cut -c1-6)"
has "secret line hashes its text only" "$out" "| name: dev-api  #$(printf 'p|secret: the dev API key' | shasum | cut -c1-6)"
hasnt "info line not nudged" "$out" "OPEN-QUESTION 16:12"
has "run line nudged like a question" "$out" "OPEN-QUESTION 16:10"

# OPEN-QUESTION: an unanswered queue line older than 30 min (across midnight too); answered or young lines are not
printf '# Ledger\n\n## Decision queue\n\n- 16:50 | p | Merge now?\n- 16:20 | q | Old one\n- 23:50 | r | Yesterday\n\n## Crons\n' > "$S/ledger.md"
out=$(OW_NOW="2026-10-26 17:10" "$BIN/pass.sh" 2>&1)
has "open question: old unanswered" "$out" "OPEN-QUESTION 16:20 age 50m #$(printf 'q|Old one' | shasum | cut -c1-6)"
has "open question: across midnight" "$out" "OPEN-QUESTION 23:50 age 1040m"
hasnt "answered line not nudged" "$out" "OPEN-QUESTION 16:50"
out=$(OW_NOW="2026-10-26 16:45" "$BIN/pass.sh" 2>&1)
hasnt "young line not nudged" "$out" "OPEN-QUESTION 16:20"

# UNTRUSTED for an Active row's repo (not for #blocked rows); CARD-CHECK once per new #tracker key, the first run only
# records the keys already there
mkdir -p "$T/home" "$T/r1" "$T/r2" "$T/r3"; export HOME="$T/home"; unset OW_CLAUDE_JSON
printf '{"projects": {"%s": {"hasTrustDialogAccepted": true}}}\n' "$T/r1" > "$HOME/.claude.json"
rm -f "$S/.card-check.json"  # the passes above recorded an empty baseline
printf '# P\n\n## Active\n\n- one | g | s | #repo r1 #tracker APP-1\n- two | g | s | #repo r2 #tracker APP-2\n- three | g | s | #repo r3 #blocked waits\n\n## Done\n' > "$S/projects.md"
out=$("$BIN/pass.sh" 2>&1)
has "untrusted repo listed" "$out" "UNTRUSTED $T/r2: run 'claude' once in $T/r2"
hasnt "trusted repo silent" "$out" "UNTRUSTED $T/r1"
hasnt "blocked row not checked" "$out" "UNTRUSTED $T/r3"
hasnt "first run records cards silently" "$out" "CARD-CHECK"
[ -f "$S/.card-check.json" ] && ok || bad "card-check file written"
printf '# P\n\n## Active\n\n- one | g | s | #repo r1 #tracker APP-1\n- new row | g | s | #repo r1 #tracker APP-9\n\n## Done\n' > "$S/projects.md"
out=$("$BIN/pass.sh" 2>&1)
has "new card key checked once" "$out" "CARD-CHECK APP-9 (new row): re-read the ticket once"
hasnt "known card key not checked" "$out" "CARD-CHECK APP-1"
out=$("$BIN/pass.sh" 2>&1)
hasnt "second pass: no repeat" "$out" "CARD-CHECK"

# nudges print once per manager: the same pass again is silent, an hour older re-nudges, a new manager sees them again
rm -f "$S/.pass-seen.json"
printf '# P\n\n## Active\n\n- two | g | s | #repo r2\n\n## Done\n' > "$S/projects.md"
printf '# Ledger\n\n## Manager\n\n- session: overwatch, id aaaaaaaa\n\n## Decision queue\n\n- 16:20 | q | Old one\n\n## Crons\n' > "$S/ledger.md"
out=$(OW_NOW="2026-10-26 17:10" "$BIN/pass.sh" 2>&1)
has "nudge: first pass prints" "$out" "OPEN-QUESTION 16:20 age 50m"; has "nudge: untrusted first" "$out" "UNTRUSTED $T/r2"
out=$(OW_NOW="2026-10-26 17:12" "$BIN/pass.sh" 2>&1)
hasnt "nudge: same pass silent" "$out" "OPEN-QUESTION"; hasnt "nudge: untrusted silent" "$out" "UNTRUSTED"
out=$(OW_NOW="2026-10-26 18:11" "$BIN/pass.sh" 2>&1)
has "nudge: an hour older prints again" "$out" "OPEN-QUESTION 16:20 age 111m"; hasnt "nudge: untrusted still silent" "$out" "UNTRUSTED"
sed -i '' 's/id aaaaaaaa/id bbbbbbbb/' "$S/ledger.md"
out=$(OW_NOW="2026-10-26 18:12" "$BIN/pass.sh" 2>&1)
has "nudge: new manager sees the question" "$out" "OPEN-QUESTION 16:20"; has "nudge: new manager sees untrusted" "$out" "UNTRUSTED $T/r2"

# quiet_hours: RE-ARM-OFF inside the window while the monitor row is armed, nothing once it is paused, RE-ARM-ON after
# the window while it is not armed; without the setting the old RE-ARM line; every pass appends one passes.log line
printf '# P\n\n## Active\n\n## Done\n' > "$S/projects.md"
ARMED='# Ledger\n\n## Decision queue\n\n## Crons\n\n| job | when |\n| --- | --- |\n| monitor | every 4 min |\n| digest | digest 08:03 |\n'
PAUSED='# Ledger\n\n## Decision queue\n\n## Crons\n\n| job | when |\n| --- | --- |\n| monitor | paused (quiet hours) |\n| digest | digest 08:03 |\n'
echo '{"monitor_minutes": 4, "quiet_hours": "22:00-07:00"}' > "$S/settings.json"
printf "$ARMED" > "$S/ledger.md"; rm -f "$S/passes.log"
out=$(OW_NOW="2026-10-28 23:30" "$BIN/pass.sh" 2>&1)
has "quiet: RE-ARM-OFF" "$out" "RE-ARM-OFF monitor fallback: quiet_hours 22:00-07:00: CronDelete the monitor job, CronCreate a one-shot at 07:00"
printf "$PAUSED" > "$S/ledger.md"
out=$(OW_NOW="2026-10-29 03:00" "$BIN/pass.sh" 2>&1)
hasnt "quiet + paused: no RE-ARM" "$out" "RE-ARM"
out=$(OW_NOW="2026-10-29 07:00" "$BIN/pass.sh" 2>&1)
has "after the window: RE-ARM-ON" "$out" "RE-ARM-ON monitor fallback: quiet_hours 22:00-07:00 are over: arm it at 4 min"
printf "$ARMED" > "$S/ledger.md"
out=$(OW_NOW="2026-10-29 12:00" "$BIN/pass.sh" 2>&1)
hasnt "day + armed: quiet about crons" "$out" "RE-ARM"
echo '{"monitor_minutes": 4}' > "$S/settings.json"; printf "$PAUSED" > "$S/ledger.md"
out=$(OW_NOW="2026-10-29 03:00" "$BIN/pass.sh" 2>&1)
has "no quiet_hours: the old line" "$out" "RE-ARM monitor fallback: no 'every N min' row in the Crons table (arm it at 4 min)"
hasnt "no quiet_hours: no OFF/ON" "$out" "RE-ARM-O"
eq "passes.log: one line per pass" "$(wc -l < "$S/passes.log" | tr -d ' ')" 5
eq "passes.log: first line" "$(head -1 "$S/passes.log")" "2026-10-28 23:30 busy workers=0 open=0"
# busy: the stub claude lists no sessions, so the render refuses and that is a line for the manager
eq "passes.log: the day pass" "$(sed -n 4p "$S/passes.log")" "2026-10-29 12:00 busy workers=0 open=0"

# --delta: QUIET when nothing changed since the last full pass and nothing time-based is due; any file change, a live
# worker's status or an OPEN-QUESTION coming due runs the full pass
D="$T/delta"; mkdir -p "$D"
export OW_STATE="$D"
printf '# Ledger\n\n## Manager\n- session: overwatch, id e420e1b0\n\n## Decision queue\n\n## Crons\n\n| job | when |\n| --- | --- |\n| monitor | every 15 min |\n| digest | digest 08:03 |\n' > "$D/ledger.md"
printf '# P\n\n## Active\n\n## Done\n' > "$D/projects.md"
echo '{"monitor_minutes": 15}' > "$D/settings.json"
echo '[]' > "$STUB_AGENTS"
OW_NOW="2026-10-30 10:00" "$BIN/pass.sh" >/dev/null 2>&1
[ -f "$D/.pass-last.json" ] && ok || bad "full pass records .pass-last.json"
out=$(OW_NOW="2026-10-30 10:04" "$BIN/pass.sh" --delta 2>&1)
eq "delta: nothing changed -> one line" "$out" "QUIET 10:04"
has "delta: logged quiet" "$(tail -1 "$D/passes.log")" "2026-10-30 10:04 quiet workers=0 open=0 delta"
printf '# Inbox\n\n## Lines\n- 2026-10-30 10:05 | status on X | status: new\n' > "$D/inbox.md"
out=$(OW_NOW="2026-10-30 10:06" "$BIN/pass.sh" --delta 2>&1)
has "delta: a new inbox line runs the full pass" "$out" "== inbox.md (1 line(s)"
hasnt "delta: no QUIET then" "$out" "QUIET"
out=$(OW_NOW="2026-10-30 10:08" "$BIN/pass.sh" --delta 2>&1)
eq "delta: unchanged again -> QUIET" "$out" "QUIET 10:08"
echo '[{"name": "ow-a", "id": "aaaaaaaa", "sessionId": "aaaaaaaa-1", "kind": "background", "status": "busy", "cwd": "/x"}]' > "$STUB_AGENTS"
out=$(OW_NOW="2026-10-30 10:10" "$BIN/pass.sh" --delta 2>&1)
hasnt "delta: a worker started -> full pass" "$out" "QUIET"
echo '[]' > "$STUB_AGENTS"; rm -f "$D/inbox.md"
printf '# Ledger\n\n## Manager\n- session: overwatch, id e420e1b0\n\n## Decision queue\n\n- 10:00 | p | Ship it?\n\n## Crons\n\n| job | when |\n| --- | --- |\n| monitor | every 15 min |\n| digest | digest 08:03 |\n' > "$D/ledger.md"
OW_NOW="2026-10-30 10:20" "$BIN/pass.sh" >/dev/null 2>&1
out=$(OW_NOW="2026-10-30 10:25" "$BIN/pass.sh" --delta 2>&1)
eq "delta: a young question is not due" "$out" "QUIET 10:25"
out=$(OW_NOW="2026-10-30 10:35" "$BIN/pass.sh" --delta 2>&1)
has "delta: an OPEN-QUESTION coming due runs the full pass" "$out" "OPEN-QUESTION 10:00 age 35m"

# cadence: RE-ARM 30 when the pool goes quiet, RE-ARM <monitor_minutes> when it is busy again, once per change
C="$T/cadence"; mkdir -p "$C"; export OW_STATE="$C"
printf '# Ledger\n\n## Manager\n- session: overwatch, id e420e1b0\n\n## Decision queue\n\n## Crons\n\n| job | when |\n| --- | --- |\n| monitor | every 15 min |\n| digest | digest 08:03 |\n' > "$C/ledger.md"
printf '# P\n\n## Active\n\n## Done\n' > "$C/projects.md"
echo '{"monitor_minutes": 15}' > "$C/settings.json"
echo '[]' > "$STUB_AGENTS"
out=$(OW_NOW="2026-10-30 11:00" "$BIN/pass.sh" 2>&1)
has "cadence: quiet pool -> RE-ARM 30" "$out" "RE-ARM 30 (pool quiet"
out=$(OW_NOW="2026-10-30 11:15" "$BIN/pass.sh" 2>&1)
hasnt "cadence: printed once" "$out" "RE-ARM 30"
echo '[{"name": "ow-a", "id": "aaaaaaaa", "sessionId": "aaaaaaaa-1", "kind": "background", "status": "busy", "cwd": "/x"}]' > "$STUB_AGENTS"
out=$(OW_NOW="2026-10-30 11:30" "$BIN/pass.sh" 2>&1)
has "cadence: busy again -> RE-ARM 15" "$out" "RE-ARM 15 (pool busy again)"
out=$(OW_NOW="2026-10-30 11:45" "$BIN/pass.sh" 2>&1)
hasnt "cadence: busy printed once" "$out" "RE-ARM 15 (pool"
echo '[]' > "$STUB_AGENTS"
out=$(OW_NOW="2026-10-30 12:00" "$BIN/pass.sh" 2>&1)
has "cadence: quiet again -> RE-ARM 30" "$out" "RE-ARM 30 (pool quiet"
echo '{}' > "$C/settings.json"
grep -q 'int(settings.get("monitor_minutes") or 15)' "$BIN/pass.sh" && ok || bad "monitor default 15"

# WAIT-READY: an Active row without a live worker whose journal State carries WAIT-UNTIL: the check runs each pass
# (a fixed list, never a shell); when it holds the pass prints WAIT-READY with the THEN line, and --delta is not QUIET then
W="$T/wait"; mkdir -p "$W/journals" "$W/prompts"; export OW_STATE="$W"
printf '# Ledger\n\n## Manager\n- session: overwatch, id e420e1b0\n\n## Decision queue\n\n## Crons\n\n| job | when |\n| --- | --- |\n| monitor | every 30 min |\n| digest | digest 08:03 |\n' > "$W/ledger.md"
printf '# P\n\n## Active\n\n- probe row APP-9 | prove the tick | inbox | #size S\n\n## Done\n' > "$W/projects.md"
printf '# probe row APP-9\n\n## State\n- WAIT-UNTIL: file ready.flag | THEN: re-read the hourly tick and compare\n' > "$W/journals/probe-row-app-9.md"
echo '{}' > "$W/settings.json"; echo '[]' > "$STUB_AGENTS"
out=$(OW_NOW="2026-10-30 13:00" "$BIN/pass.sh" 2>&1)
hasnt "wait: predicate exit 1 -> nothing" "$out" "WAIT-READY"
out=$(OW_NOW="2026-10-30 13:05" "$BIN/pass.sh" --delta 2>&1)
eq "wait: still waiting -> QUIET" "$out" "QUIET 13:05"
touch "$W/ready.flag"
out=$(OW_NOW="2026-10-30 13:10" "$BIN/pass.sh" --delta 2>&1)
has "wait: predicate exit 0 -> WAIT-READY (also from --delta)" "$out" "WAIT-READY probe row APP-9: re-read the hourly tick and compare"
echo '[{"name": "ow-probe-row-app-9", "id": "cccccccc", "sessionId": "cccccccc-1", "kind": "background", "status": "busy", "cwd": "/x"}]' > "$STUB_AGENTS"
out=$(OW_NOW="2026-10-30 13:15" "$BIN/pass.sh" 2>&1)
hasnt "wait: a live successor -> not evaluated" "$out" "WAIT-READY"
echo '[]' > "$STUB_AGENTS"
printf '# probe row APP-9\n\n## State\n- WAIT-UNTIL: touch "$OW_STATE/ran" | THEN: go\n' > "$W/journals/probe-row-app-9.md"
out=$(OW_NOW="2026-10-30 13:20" "$BIN/pass.sh" 2>&1)
has "wait: another command is shown" "$out" 'WAIT-UNKNOWN probe row APP-9: touch "$OW_STATE/ran"'
hasnt "wait: and not called ready" "$out" "WAIT-READY"
[ ! -e "$W/ran" ] && ok || bad "wait: a journal line ran as a command"
# every check on its own, with stand-ins for gh and the helpers
WB="$T/waitbin"; mkdir -p "$WB" "$T/ws/shop-api"; cp "$BIN/passwait.py" "$WB/"
printf '#!/bin/bash\n[ "$1 $2" = "shop-api abcdef1" ]\n' > "$WB/done-gate.sh"
printf '#!/bin/bash\nprintf "{\\"v\\": \\"$2\\"}\\nHTTP ${STUB_HTTP:-200}\\n"\n' > "$WB/devapi.sh"
printf '#!/bin/bash\necho "$STUB_PR"\n' > "$WB/gh"; chmod +x "$WB"/*
holds() { PATH="$WB:$PATH" OW_WORKSPACE="$T/ws" python3 -I -c 'import sys; sys.path.insert(0, sys.argv[1]); import passwait; print(passwait.holds(sys.argv[2], sys.argv[3]))' "$WB" "$W" "$1"; }
export STUB_PR='{"state":"OPEN","statusCheckRollup":[{"status":"COMPLETED"},{"state":"PENDING"}]}'
eq "check: gate live" "$(holds 'done-gate shop-api abcdef1')" True
eq "check: gate not live" "$(holds 'done-gate shop-api abcdef2')" False
eq "check: one still runs" "$(holds 'pr-checks shop-api 7')" False
eq "check: not merged" "$(holds 'pr-merged shop-api 7')" False
STUB_PR='{"state":"MERGED","statusCheckRollup":[{"status":"COMPLETED"},{"state":"FAILURE"}]}'
eq "check: all ended, one red" "$(holds 'pr-checks shop-api 7')" True
eq "check: merged" "$(holds 'pr-merged shop-api 7')" True
eq "check: the workspace itself" "$(holds 'pr-merged . 7')" True
mkdir -p "$T/ws/.github"; eq "check: a folder with a dot" "$(holds 'pr-merged .github 7')" True
eq "unknown: the folder above" "$(holds 'pr-merged .. 7')" None
eq "unknown: a zero byte" "$(python3 -I -c 'import sys; sys.path.insert(0, sys.argv[1]); import passwait; print(passwait.holds(sys.argv[2], "file a\0b"))' "$WB" "$W")" None
STUB_PR='nonsense'; eq "check: gh gives nonsense" "$(holds 'pr-checks shop-api 7')" False
eq "check: devapi has the text" "$(holds 'devapi GET /v1/x has /v1/x')" True
eq "check: devapi lacks the text" "$(holds 'devapi GET /v1/x has other')" False
eq "check: devapi 404" "$(STUB_HTTP=404 holds 'devapi GET /v1/x')" False
eq "check: past" "$(holds 'after 2020-01-01 10:00')" True
eq "check: future" "$(holds 'after 2999-01-01 10:00')" False
for c in 'devapi POST /v1/x' 'done-gate shop-api abcdef1; touch x' 'pr-merged ../x 7' 'pr-merged shop-api 7 --web' 'after soon' 'true'; do eq "unknown: $c" "$(holds "$c")" None; done
eq "file outside the state folder" "$(holds 'file ../../../../../../etc/hosts')" False

echo '[]' > "$STUB_AGENTS"
export OW_STATE="$S"

# JOURNAL-QUESTION: a bullet under "## Open questions for the owner" in an Active row's journal prints once (the owner 10-29)
printf '# Ledger\n\n## Decision queue\n\n## Crons\n' > "$S/ledger.md"
printf '# Projects\n\n## Active\n\n- job db retirement APP-9 | goal | src | #repo shop-jobs\n\n## Done\n' > "$S/projects.md"
mkdir -p "$S/journals"
printf '# j\n## Plan\n- [x] a\n## Open questions for the owner\n- none yet\n- api-svc doc drift: two comments say "deletes a file and its row" (one-line follow-up)\n## Pitfalls hit\n- x\n' > "$S/journals/job-db-retirement-app-9.md"
out=$(OW_NOW="2026-10-30 14:00" "$BIN/pass.sh" 2>&1)
has "journal question printed" "$out" 'JOURNAL-QUESTION job-db-retirement-app-9.md: api-svc doc drift: two comments say "deletes a file and its row" (one-line follow-up)'
hasnt "a none bullet is not a question" "$out" "JOURNAL-QUESTION job-db-retirement-app-9.md: none"
out=$(OW_NOW="2026-10-30 14:04" "$BIN/pass.sh" 2>&1)
hasnt "printed once per bullet" "$out" "JOURNAL-QUESTION"

done_
