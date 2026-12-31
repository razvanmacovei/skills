#!/bin/bash
# settings-set.sh: refusals (unknown key, out of range, 5 for monitor_minutes, bad window, a key a Proposal may not
# change, corrupt file, held lock) write nothing; the happy path keeps unknown keys, writes atomically and appends the
# decisions.md line; an unchanged value writes nothing.
. "$(dirname "$0")/lib.sh"
S="$OW_STATE"; SET="$BIN/settings-set.sh"
printf '{\n  "version": 1,\n  "tracker_cards": true,\n  "manager_only_key": "keep me",\n  "monitor_minutes": 4\n}\n' > "$S/settings.json"
printf '# Decisions\n\n## Answers\n- 2026-10-21 | ALL | GRANT merge-dev: x\n' > "$S/decisions.md"
cp "$S/settings.json" "$T/before.json"; cp "$S/decisions.md" "$T/before.md"
same() { cmp -s "$S/settings.json" "$T/before.json" && cmp -s "$S/decisions.md" "$T/before.md" && echo same; }
for args in "nope 1" "max_workers 99" "monitor_minutes 5" "quiet_hours 22:00" "quiet_hours 07:00-07:00" "size_models S=sonnet" \
            "review_depth medium" "worker_compact_tokens 1000" "worker_model gpt-4"; do
  out=$("$SET" $args 2>&1); rc=$?
  eq "refused: $args" "$rc" 3
done
for k in "pull_requests false" "merge_dev_default true" "manager_model claude-fable-5-2"; do
  out=$("$SET" $k --proposal 2>&1); rc=$?
  eq "proposal may not change: $k" "$rc" 3
done
has "proposal refusal names the allowed keys" "$out" "allowed: worker_model, monitor_minutes"
eq "refusals wrote nothing" "$(same)" same
"$SET" 2>/dev/null; eq "usage" "$?" 2

out=$("$SET" quiet_hours 22:00-07:00 --proposal --at 08:10); rc=$?
eq "happy rc" "$rc" 0
J=$(cat "$S/settings.json")
eq "value written, unknown key kept" "$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d["quiet_hours"], d["manager_only_key"], d["tracker_cards"], d["monitor_minutes"])' "$S/settings.json")" "22:00-07:00 keep me True 4"
has "decisions line" "$(tail -1 "$S/decisions.md")" "| ALL | settings: quiet_hours \"\" -> 22:00-07:00 (proposal applied, owner 08:10)"
out=$("$SET" worker_compact_tokens 150000 --at 08:11); has "plain set: no proposal words" "$(tail -1 "$S/decisions.md")" "settings: worker_compact_tokens 0 -> 150000 (owner 08:11)"
out=$("$SET" monitor_minutes 100 --at 08:13); has "monitor_minutes up to 100" "$out" 'set monitor_minutes = 100'
n=$(wc -l < "$S/decisions.md")
out=$("$SET" quiet_hours 22:00-07:00 --proposal); has "unchanged: no change" "$out" "no change"
eq "unchanged: no decisions line" "$(wc -l < "$S/decisions.md")" "$n"
mkdir "$S/.settings.json.lock"
out=$(OW_STATE_LOCK_WAIT=0.3 "$SET" max_workers 6 2>&1); eq "held lock: refused" "$?" 3
rmdir "$S/.settings.json.lock"
echo 'not json' > "$S/settings.json"
out=$("$SET" max_workers 6 2>&1); eq "corrupt file: refused" "$?" 3; eq "corrupt file kept" "$(cat "$S/settings.json")" "not json"
done_
