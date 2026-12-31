#!/bin/bash
# doctor.sh: says FIX for what stops the pool, note for what only weakens it, and changes nothing.
. "$(dirname "$0")/lib.sh"
export HOME="$T/home"; mkdir -p "$HOME/.claude" "$T/ws/shop-api"
unset OW_STATE OW_WORKSPACE OW_CLAUDE_JSON OW_GITHUB_ORG; export OW_CONFIG="$T/config" OW_UI_PORT=1 OW_BRIDGE_PORT=1
for tool in tmux zsh gh curl lsof; do printf '#!/bin/bash\nexit 1\n' > "$T/stub/$tool"; done
printf '#!/bin/bash\necho Darwin\n' > "$T/stub/uname"; chmod +x "$T/stub/"*

out=$("$BIN/doctor.sh"); eq "no pool: exit 0" "$?" 0
has "no pool: one note" "$out" "note  the pool is not set up"; hasnt "no pool: no FIX" "$out" "FIX"
has "no pool: last line" "$out" "doctor: ready, without the pool"
eq "nothing was written" "$(ls "$T/home")" ""

echo "OW_WORKSPACE=$T/gone" > "$OW_CONFIG"
out=$("$BIN/doctor.sh"); eq "a wrong workspace: exit 1" "$?" 1
has "the workspace is named" "$out" "FIX   the workspace $T/gone does not exist"
rm "$OW_CONFIG"

"$BIN/init.sh" "$T/ws" > /dev/null
WS="$(cd "$T/ws" && pwd)"
out=$("$BIN/doctor.sh"); eq "set up, not trusted: exit 1" "$?" 1
has "untrusted workspace" "$out" "FIX   not trusted: $WS."
has "gh logged out is only a note" "$out" "note  gh is not logged in"
echo "{\"projects\": {\"$WS\": {\"hasTrustDialogAccepted\": true}, \"$WS/shop-api\": {\"hasTrustDialogAccepted\": true}}}" > "$HOME/.claude.json"
echo '{"permissions": {"defaultMode": "auto"}}' > "$HOME/.claude/settings.json"
out=$("$BIN/doctor.sh"); eq "ready: exit 0" "$?" 0
has "ready: last line" "$out" "doctor: ready"; has "auto mode seen" "$out" "ok    auto mode is the default"
hasnt "ready: no FIX" "$out" "FIX"

P="$WS/.claude/overwatch/projects.md"
python3 -I - "$P" <<'PY'
import sys
t = open(sys.argv[1]).read()
open(sys.argv[1], "w").write(t.replace("## Active\n", "## Active\n\n- a | b | c | #repo shop-api #size S\n- d | e | f | #repo shop-gone\n"))
PY
out=$("$BIN/doctor.sh"); eq "a row without its folder: exit 1" "$?" 1
has "the trusted repository" "$out" "ok    trusted: $WS/shop-api"
has "the missing one" "$out" "an active row names $WS/shop-gone"

printf '#!/bin/bash\nexit 0\n' > "$T/stub/lsof"
has "a taken port" "$("$BIN/doctor.sh")" "FIX   port 1 of the bridge is taken by another program: set OW_BRIDGE_PORT"
printf '#!/bin/bash\necho Linux\n' > "$T/stub/uname"
has "another system" "$("$BIN/doctor.sh")" "FIX   the pool runs on macOS only"
done_
