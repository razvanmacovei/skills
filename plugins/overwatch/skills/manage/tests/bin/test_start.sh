#!/bin/bash
# start.sh: the manager launch line; manager_compact_tokens (or OW_MANAGER_COMPACT_TOKENS) adds --autocompact <tokens>,
# a settings.json without the key launches exactly as before. claude is lib.sh's stub (it records argv and exits).
. "$(dirname "$0")/lib.sh"
argv() { "$BIN/start.sh" > /dev/null 2>&1; sed -n 's/^argv://p' "$STUB_LOG" | tr '\n' ' '; : > "$STUB_LOG"; }
eq "no setting: the old line" "$(argv)" '-n overwatch --model claude-opus-5-6 --permission-mode auto --settings {"preferredNotifChannel":"notifications_disabled"} /overwatch:manage '
echo '{"manager_compact_tokens": 200000, "manager_model": "claude-fable-5-2"}' > "$OW_STATE/settings.json"
eq "setting: autocompact before the command" "$(argv)" '-n overwatch --model claude-fable-5-2 --permission-mode auto --settings {"preferredNotifChannel":"notifications_disabled"} --autocompact 200000 /overwatch:manage '
eq "env wins" "$(OW_MANAGER_COMPACT_TOKENS=90000 argv)" '-n overwatch --model claude-fable-5-2 --permission-mode auto --settings {"preferredNotifChannel":"notifications_disabled"} --autocompact 90000 /overwatch:manage '
echo '{"manager_compact_tokens": 0}' > "$OW_STATE/settings.json"
eq "0: no flag" "$(argv)" '-n overwatch --model claude-opus-5-6 --permission-mode auto --settings {"preferredNotifChannel":"notifications_disabled"} /overwatch:manage '
echo '{"manager_compact_tokens": 150000}' > "$OW_STATE/settings.json"
eq "compaction only" "$(argv)" '-n overwatch --model claude-opus-5-6 --permission-mode auto --settings {"preferredNotifChannel":"notifications_disabled"} --autocompact 150000 /overwatch:manage '
eq "launch record" "$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d["model"], d["compact_tokens"], sorted(d))' "$OW_STATE/manager-launch.json")" "claude-opus-5-6 150000 ['at', 'compact_tokens', 'model']"
echo '{}' > "$OW_STATE/settings.json"
eq "starts in the workspace" "$("$BIN/start.sh" >/dev/null 2>&1; sed -n 's/^cwd://p' "$STUB_LOG")" "$T"
done_
