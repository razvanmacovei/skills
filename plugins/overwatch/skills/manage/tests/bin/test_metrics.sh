#!/bin/bash
# metrics.sh: one JSON line per retired worker from notify.log (spawn, retire, PR-READY, merged, parked), the
# projects.md row (section, #size) and the transcript's usage records (each message id counted once); --print appends
# nothing; missing facts are null, never an error.
. "$(dirname "$0")/lib.sh"
S="$OW_STATE"; export OW_NOW="2026-10-28 12:00" OW_METRICS_PROJECTS_DIR="$T/projects"
mkdir -p "$T/projects/-w-repo"
cat > "$S/notify.log" <<'LOG'
- 2026-10-28 09:00 spawned ow-old on fix the thing APP-9 (sonnet, repo shop-jobs)
- 2026-10-28 09:43 spawned ow-fix-thing on fix the thing APP-9 (sonnet, repo shop-jobs)
- 2026-10-28 10:10 10:11 APP-9 job #1450 PR-READY (one line); merge go on green
- 2026-10-28 10:40 10:41 APP-9 job #1450 merged to dev abc1234
- 2026-10-28 11:00 retired worker ow-fix-thing (e4590152); journal fix-the-thing-app-9.md
- 2026-10-28 09:50 spawned ow-park on ui row APP-8 (claude-opus-5-6, repo shop-ui)
- 2026-10-28 10:30 10:30 APP-8 PARKED: waits for a design call
LOG
printf '# P\n\n## Active\n\n- fix the thing APP-9 | g | s | #repo shop-jobs #size S\n- ui row APP-8 | g | s | #repo shop-ui\n\n## Done\n' > "$S/projects.md"
cat > "$T/projects/-w-repo/e4590152-0000-0000.jsonl" <<'JL'
{"type":"user","message":{"content":"hi"}}
{"type":"assistant","message":{"id":"m1","usage":{"input_tokens":10,"output_tokens":5,"cache_read_input_tokens":100,"cache_creation_input_tokens":20}}}
{"type":"assistant","message":{"id":"m1","usage":{"input_tokens":10,"output_tokens":5,"cache_read_input_tokens":100,"cache_creation_input_tokens":20}}}
{"type":"assistant","message":{"id":"m2","usage":{"input_tokens":1,"output_tokens":2,"cache_read_input_tokens":3,"cache_creation_input_tokens":4}}}
not json "usage"
JL
field() { python3 -c 'import json,sys; d=json.loads(sys.argv[1]); print(" ".join(str(d[k]) for k in sys.argv[2:]))' "$@"; }
out=$("$BIN/metrics.sh" ow-fix-thing e4590152 --print); rc=$?
eq "print rc" "$rc" 0
[ -e "$S/metrics.jsonl" ] && bad "--print appends nothing" || ok
eq "facts" "$(field "$out" project model repo size spawned_at retired_at minutes)" "fix the thing APP-9 sonnet shop-jobs S 2026-10-28 09:43 2026-10-28 11:00 77"
eq "pr and merge" "$(field "$out" pr_ready_at merged_at outcome)" "2026-10-28 10:10 2026-10-28 10:40 done"
eq "tokens, message ids once" "$(field "$out" tokens_in tokens_out tokens_cached tokens_cache_write transcript)" "11 7 103 24 True"
out=$("$BIN/metrics.sh" ow-fix-thing e4590152); eq "append rc" "$?" 0
eq "one line appended" "$(wc -l < "$S/metrics.jsonl" | tr -d ' ')" 1
has "appended line" "$(cat "$S/metrics.jsonl")" '"name": "ow-fix-thing"'
out=$("$BIN/metrics.sh" ow-park deadbeef --print)
eq "parked, retired now, no transcript" "$(field "$out" outcome retired_at minutes transcript tokens_in size)" "parked 2026-10-28 12:00 130 False 0 None"
out=$("$BIN/metrics.sh" ow-never --print)
eq "unknown worker: nulls" "$(field "$out" project spawned_at minutes outcome)" "None None None retired-no-pr"
"$BIN/metrics.sh" "Bad Name" > /dev/null 2>&1; eq "bad name: usage" "$?" 2
done_
