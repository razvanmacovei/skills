#!/bin/bash
# state-edit.sh and state-append.sh: locked edits of the state files the overwatch UI also writes. The lock sits beside
# the file ($OW_STATE/.<file>.lock, the UI takes the same one); a write that lands between the read and the replace is
# redone on top, never lost; a held lock refuses (exit 3) and leaves the file byte-identical; a stale lock is taken
# over; ledger.md, missing files and paths outside the state folder are refused.
. "$(dirname "$0")/lib.sh"
S="$OW_STATE"; EDIT="$BIN/state-edit.sh"; APPEND="$BIN/state-append.sh"; I="$S/inbox.md"
reset() {
  printf '# Inbox\n\n## Lines\n- 2026-10-25 03:00 | first idea | status: new\n\n\n' > "$I"
}

# append: the UI's shape (trailing blank lines dropped, the line, one final newline), prints the line, frees the lock
reset
out=$("$APPEND" inbox.md "- 2026-10-25 03:05 | second idea | status: new"); rc=$?
eq "append exit" "$rc" 0
eq "append prints the line" "$out" "- 2026-10-25 03:05 | second idea | status: new"
eq "append shape" "$(cat "$I"; printf x)" "$(printf '# Inbox\n\n## Lines\n- 2026-10-25 03:00 | first idea | status: new\n- 2026-10-25 03:05 | second idea | status: new\nx')"
[ ! -e "$S/.inbox.md.lock" ] && ok || bad "append leaves no lock dir"
"$APPEND" "$I" "- by absolute path | status: new" > /dev/null; eq "append by absolute path" "$(tail -1 "$I")" "- by absolute path | status: new"

# edit: one exact, unique piece of text; multi-line is fine; "" deletes
reset
out=$("$EDIT" inbox.md "first idea | status: new" "first idea | status: taken 03:06, task: t"); rc=$?
eq "edit exit" "$rc" 0; eq "edit prints" "$out" "edited"
has "edit wrote" "$(cat "$I")" "- 2026-10-25 03:00 | first idea | status: taken 03:06, task: t"
"$EDIT" inbox.md "$(printf '## Lines\n- 2026')" "$(printf '## Lines\n\n- 2026')" > /dev/null
has "multi-line edit" "$(cat "$I")" "$(printf '## Lines\n\n- 2026')"
"$EDIT" inbox.md "# Inbox" "" > /dev/null; hasnt "empty new deletes" "$(cat "$I")" "# Inbox"

# refusals: nothing written, exit 3, a reason on stderr
reset; before=$(cat "$I")
err=$("$EDIT" inbox.md "not there" "x" 2>&1 >/dev/null); rc=$?
eq "absent old exit" "$rc" 3; has "absent old reason" "$err" "occurs 0 times"
printf '%s\n- 2026-10-25 03:00 | first idea | status: new\n' "$before" > "$I"; twice=$(cat "$I")
err=$("$EDIT" inbox.md "first idea" "x" 2>&1 >/dev/null); rc=$?
eq "twice exit" "$rc" 3; has "twice reason" "$err" "occurs 2 times"; eq "twice untouched" "$(cat "$I")" "$twice"
reset
err=$("$APPEND" inbox.md "$(printf 'two\nlines')" 2>&1 >/dev/null); rc=$?
eq "multi-line append exit" "$rc" 3; eq "multi-line append untouched" "$(cat "$I")" "$before"
printf '# Ledger\n' > "$S/ledger.md"
err=$("$APPEND" ledger.md "- x" 2>&1 >/dev/null); rc=$?
eq "ledger.md exit" "$rc" 3; has "ledger.md reason" "$err" "ledger-edit.sh"; eq "ledger.md untouched" "$(cat "$S/ledger.md")" "# Ledger"
err=$("$APPEND" missing.md "- x" 2>&1 >/dev/null); rc=$?
eq "missing file exit" "$rc" 3; [ ! -e "$S/missing.md" ] && ok || bad "missing file must not be created"
printf 'outside\n' > "$T/outside.md"
err=$("$APPEND" "$T/outside.md" "- x" 2>&1 >/dev/null); rc=$?
eq "outside exit" "$rc" 3; has "outside reason" "$err" "not inside the state folder"; eq "outside untouched" "$(cat "$T/outside.md")" "outside"
err=$("$APPEND" ../outside.md "- x" 2>&1 >/dev/null); rc=$?
eq "dot-dot exit" "$rc" 3
"$APPEND" 2>/dev/null; eq "usage exit" "$?" 2

# a write between the read and the replace (the UI, or a shell >>) is redone on top, never lost
reset
OW_TEST_BEFORE_REPLACE="printf '%s\n' '- 2026-10-25 03:07 | saved in the UI meanwhile | status: new' >> '$I'" \
  "$APPEND" inbox.md "- 2026-10-25 03:08 | the manager's line | status: new" > /dev/null; rc=$?
eq "race append exit" "$rc" 0
has "race append keeps the other write" "$(cat "$I")" "saved in the UI meanwhile"
eq "race append line is last" "$(tail -1 "$I")" "- 2026-10-25 03:08 | the manager's line | status: new"
reset
OW_TEST_BEFORE_REPLACE="printf '%s\n' '- 2026-10-25 03:09 | saved in the UI meanwhile | status: new' >> '$I'" \
  "$EDIT" inbox.md "first idea | status: new" "first idea | status: taken 03:09, task: t" > /dev/null; rc=$?
eq "race edit exit" "$rc" 0
has "race edit keeps the other write" "$(cat "$I")" "saved in the UI meanwhile"
has "race edit applied" "$(cat "$I")" "first idea | status: taken 03:09, task: t"

# a held lock (the UI is writing) refuses after OW_STATE_LOCK_WAIT, leaves the file and the lock alone
reset; before=$(cat "$I"); mkdir "$S/.inbox.md.lock"
start=$(date +%s)
err=$(OW_STATE_LOCK_WAIT=0.3 "$APPEND" inbox.md "- while locked" 2>&1 >/dev/null); rc=$?
eq "held lock exit" "$rc" 3; has "held lock names the lock" "$err" ".inbox.md.lock"
eq "held lock untouched" "$(cat "$I")" "$before"
[ -d "$S/.inbox.md.lock" ] && ok || bad "never removes a lock it did not take"
[ $(( $(date +%s) - start )) -le 3 ] && ok || bad "held lock waited too long"
err=$(OW_STATE_LOCK_WAIT=0.3 "$EDIT" inbox.md "first idea" "x" 2>&1 >/dev/null); rc=$?
eq "held lock edit exit" "$rc" 3; eq "held lock edit untouched" "$(cat "$I")" "$before"
# the lock of another file does not block this one
printf '# Answers\n' > "$S/answers.md"
OW_STATE_LOCK_WAIT=0.3 "$APPEND" answers.md "- answers is free" > /dev/null; eq "other file not blocked" "$?" 0

# a lock older than 30 s is a crashed writer's: taken over
# backdated by epoch, never by wall-clock text (touch -t is ambiguous in the hour a DST change repeats)
python3 -I -c 'import os, sys, time; t = time.time() - 120; os.utime(sys.argv[1], (t, t))' "$S/.inbox.md.lock"
OW_STATE_LOCK_WAIT=0.3 "$APPEND" inbox.md "- after the crash" > /dev/null; rc=$?
eq "stale lock exit" "$rc" 0; eq "stale lock wrote" "$(tail -1 "$I")" "- after the crash"
[ ! -e "$S/.inbox.md.lock" ] && ok || bad "stale lock released after the write"

# scratch dir left in place (no rm -rf in this suite); lib.sh's done_ would remove it
echo "$(basename "$0"): $PASS passed, $FAIL failed (scratch $T)"
[ "$FAIL" -eq 0 ]
