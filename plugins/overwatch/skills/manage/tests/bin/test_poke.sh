#!/bin/bash
# poke.sh: UI kinds only (answer, inbox, secret; notify is refused: notify.sh never pokes, a worker messages the manager
# itself); one line "EVENT <kind> <text>" through a stub sender (no live socket); a poke in flight (.poke.lock younger
# than 60 s) makes the next one skip; a failing sender never fails; notify.sh writes its line and pokes nobody.
. "$(dirname "$0")/lib.sh"
S="$OW_STATE"
cat > "$T/stub/poke-sink" <<'STUB'
#!/bin/bash
printf '%s\n' "$1" >> "$POKE_LOG"
STUB
chmod +x "$T/stub/poke-sink"
export POKE_LOG="$T/pokes.log" OW_POKE_CMD="$T/stub/poke-sink"
unset OW_NO_POKE
"$BIN/poke.sh" answer "side task: yes
two lines"; rc=$?
eq "answer poke exit" "$rc" 0
eq "one line" "$(cat "$POKE_LOG")" "EVENT answer side task: yes two lines"
[ -e "$S/.poke.lock" ] && ok || bad "lock left in place after the poke"
"$BIN/poke.sh" answer "second within 60 s" 2>/dev/null
eq "two pokes within 60 s send once" "$(wc -l < "$POKE_LOG" | tr -d ' ')" 1
"$BIN/poke.sh" notify "x" 2>/dev/null; eq "notify refused" "$?" 2
"$BIN/poke.sh" bogus "x" 2>/dev/null; eq "unknown kind refused" "$?" 2
date '+%F %T' > "$S/.poke.lock"
out=$("$BIN/poke.sh" inbox "status on X" 2>&1); rc=$?
eq "in flight: exit 0" "$rc" 0; has "in flight: skipped" "$out" "a poke was sent less than 60 s ago, skipped (EVENT inbox status on X)"
eq "in flight: nothing sent" "$(wc -l < "$POKE_LOG" | tr -d ' ')" 1
touch -t 202001010000 "$S/.poke.lock"
"$BIN/poke.sh" inbox "status on Y" 2>/dev/null
eq "a stale lock (> 60 s) does not block" "$(tail -1 "$POKE_LOG")" "EVENT inbox status on Y"
printf '#!/bin/bash\nexit 1\n' > "$T/stub/poke-fail"; chmod +x "$T/stub/poke-fail"
touch -t 202001010000 "$S/.poke.lock"
out=$(OW_POKE_CMD="$T/stub/poke-fail" "$BIN/poke.sh" secret "stored in /x/secrets/k.json" 2>&1); rc=$?
eq "failure exit 0" "$rc" 0; has "failure on stderr" "$out" "poke.sh: no poke (EVENT secret stored in /x/secrets/k.json)"
printf '# Ledger\n\n## Notify log\n' > "$S/ledger.md"; : > "$POKE_LOG"
"$BIN/notify.sh" "PR-READY job #12" >/dev/null; rc=$?
eq "notify exit" "$rc" 0; has "notify line written" "$(cat "$S/ledger.md")" "PR-READY job #12"
sleep 0.3; eq "notify.sh pokes nobody" "$(cat "$POKE_LOG")" ""
! grep -v '^#' "$BIN/notify.sh" | grep -q 'poke.sh' && ok || bad "notify.sh calls no poke.sh"
done_
