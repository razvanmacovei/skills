#!/bin/bash
# trust-check.sh: a folder is trusted only by its own ~/.claude.json projects entry with hasTrustDialogAccepted true;
# a trusted parent, a false flag, a missing entry or an unreadable file all mean UNTRUSTED (exit 3).
. "$(dirname "$0")/lib.sh"
mkdir -p "$T/home" "$T/ws/good" "$T/ws/bad" "$T/ws/none"
export HOME="$T/home"; unset OW_CLAUDE_JSON
# good is keyed by its physical path (claude records where it ran; TMPDIR sits behind the /var symlink): the logical
# path and a relative one must both find it
GOOD=$(cd "$T/ws/good" && pwd -P)
cat > "$HOME/.claude.json" <<JSON
{"projects": {"$T/ws": {"hasTrustDialogAccepted": true},
              "$GOOD": {"hasTrustDialogAccepted": true},
              "$T/ws/bad": {"hasTrustDialogAccepted": false}}}
JSON
out=$("$BIN/trust-check.sh" "$T/ws/good"); rc=$?
eq "trusted: exit 0" "$rc" 0; eq "trusted: silent" "$out" ""
out=$("$BIN/trust-check.sh" "$T/ws/good/"); eq "trailing slash: same entry" "$?" 0
out=$("$BIN/trust-check.sh" "$T/ws/bad"); rc=$?
eq "false flag: exit 3" "$rc" 3
eq "false flag: message" "$out" "UNTRUSTED $T/ws/bad: run 'claude' once in $T/ws/bad"
out=$("$BIN/trust-check.sh" "$T/ws/none"); rc=$?
eq "no entry (trusted parent does not count): exit 3" "$rc" 3; has "no entry: message" "$out" "UNTRUSTED $T/ws/none"
out=$("$BIN/trust-check.sh" "$T/ws/good" "$T/ws/bad" "$T/ws/none"); rc=$?
eq "several: exit 3" "$rc" 3; eq "several: one line per untrusted" "$(echo "$out" | grep -c '^UNTRUSTED ')" 2
hasnt "several: trusted one not listed" "$out" "UNTRUSTED $T/ws/good"
out=$(cd "$T/ws" && "$BIN/trust-check.sh" good); eq "relative path resolves" "$?" 0
echo 'not json' > "$HOME/.claude.json"
out=$("$BIN/trust-check.sh" "$T/ws/good"); eq "unreadable file: exit 3" "$?" 3
out=$(OW_CLAUDE_JSON="$T/none.json" "$BIN/trust-check.sh" "$T/ws/good"); eq "missing file: exit 3" "$?" 3
out=$("$BIN/trust-check.sh" 2>&1); eq "no args: usage" "$?" 2
done_
