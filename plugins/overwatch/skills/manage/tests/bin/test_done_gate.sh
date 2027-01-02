#!/bin/bash
# done-gate.sh: a merge is live when it is an ancestor of the sha in the newest notify.log LIVE line for that repo
# (new `LIVE <repo> <sha>` form and the older `LIVE (job <sha>)` / `LIVE: ui <sha>` forms with short names).
. "$(dirname "$0")/lib.sh"
export OW_DONE_GATE_NO_FETCH=1
R="$T/shop-jobs"; mkdir -p "$R"
g() { git -C "$R" -c user.email=t@t -c user.name=t "$@"; }
g init -q; g commit -q --allow-empty -m one; A=$(g rev-parse HEAD)
g commit -q --allow-empty -m two; B=$(g rev-parse HEAD)
g commit -q --allow-empty -m three; C=$(g rev-parse HEAD)
: > "$OW_STATE/notify.log"
out=$("$BIN/done-gate.sh" shop-jobs "${B:0:9}"); rc=$?
eq "no LIVE line: exit 3" "$rc" 3; has "no LIVE line: reason" "$out" "no LIVE line for shop-jobs"
echo "- 2026-10-28 08:45 08:45 deploy #10483 LIVE (job ${A:0:7})." >> "$OW_STATE/notify.log"
out=$("$BIN/done-gate.sh" shop-jobs "${B:0:9}"); rc=$?
eq "older live (legacy form): exit 3" "$rc" 3; has "not ancestor reason" "$out" "not an ancestor of the live ${A:0:7}"
out=$("$BIN/done-gate.sh" shop-jobs "${A:0:7}"); rc=$?
eq "same sha live: exit 0" "$rc" 0; has "ok line" "$out" "LIVE-OK shop-jobs ${A:0:7}"
echo "- 2026-10-28 11:00 LIVE shop-jobs ${C:0:7} deploy #10490" >> "$OW_STATE/notify.log"
echo "- 2026-10-28 11:01 LIVE shop-ui abcdef1 deploy #10490" >> "$OW_STATE/notify.log"
out=$("$BIN/done-gate.sh" shop-jobs "$B"); rc=$?
eq "newer live line (new form) contains the merge: exit 0" "$rc" 0; has "uses newest" "$out" "is in the live ${C:0:7}"
echo "- 2026-10-28 11:05 deploy #10491 LIVE: job ${A:0:7} (rollback)" >> "$OW_STATE/notify.log"
out=$("$BIN/done-gate.sh" shop-jobs "$B"); eq "newest line wins (rollback): exit 3" "$?" 3
for no in "deploy #7 LIVE (job ${C:0:7}). NOT LIVE: health check failed" "deploy #7 LIVE (job ${C:0:7}). note" "NOT LIVE shop-jobs- see the log" "NOT LIVE shop-jobs: still on ${A:0:7}" \
  "LIVE shop-jobs unknown: still on ${A:0:7}" \
  "LIVE shop-jobs at ${A:0:7} (rollback)" \
  "NOT LIVE shop-jobs, shop-ui abcdef1" \
  "NOT LIVE job: still on ${A:0:7}" \
  "NOT LIVE: shop-jobs still runs ${A:0:7}" \
  "deploy #7 NOT LIVE (job still on ${A:0:7})" \
  "LIVE ${C:0:7} shop-jobs" \
  "LIVE shop-jobs is ${C:0:7}" \
  "LIVE shop-jobs ${C:0:7} deploy #7, rolled back" \
  "LIVE shop-jobs ${C:0:7} deploy #7, but answers 503" \
  "LIVE shop-jobs ${C:0:7}?" \
  "LIVE shop-jobs ${C:0:7} deploy #7 on 1 of 3 replicas" \
  "LIVE shop-jobs ${C:0:7}, job ${A:0:7}" \
  "LIVE shop-ui abcdef1, NOT LIVE job" \
  "LIVE shop-ui abcdef1, shop-jobs still on ${A:0:7}" \
  "LIVE shop-ui abcdef1, shop-jobs unknown" \
  "LIVE shop-ui abcdef1, the job is not live" \
  "LIVE (ui abcdef1). The job is not live" \
  "LIVE shop-jobs unknown, see the log" "LIVE shop-jobs: ${C:0:7} (rollback)" "LIVE shop-jobs unknown: the service answers 503" "shop-jobs is not currently live" "LIVE  shop-jobs  ${C:0:7}" \
  "Live: shop-jobs ${C:0:7}" "LIVE check failed for shop-jobs ${C:0:7}" "LIVE? shop-jobs ${C:0:7}" "LIVE shop-jobs ${C:0:7} failed its health check" "no longer LIVE shop-jobs ${C:0:7}" "shop-jobs ${C:0:7} NOT LIVE: health check failed" "shop-jobs is not live" "LIVE shop-jobs ${C:0:7} deploy #2. NOT LIVE: health check failed" \
  "LIVE shop-ui abcdef1, NOT LIVE shop-jobs ${C:0:7}" "LIVE shop-jobs ${C:0:7}: health check failed, shop-api ok" "LIVE shop-jobs ${C:0:7} deploy failed" "LIVE shop-jobs ${C:0:7}: not live, shop-api ok" "deploy #7 NOT  LIVE (job ${C:0:7})" "NOT-LIVE shop-jobs ${C:0:7}: not an ancestor" "NOT LIVE shop-jobs ${C:0:7} failed its health check" "not yet LIVE shop-jobs ${C:0:7}"; do
  echo "- 2026-10-28 11:09 LIVE shop-jobs ${C:0:7} deploy #1" >> "$OW_STATE/notify.log"
  echo "- 2026-10-28 11:10 $no" >> "$OW_STATE/notify.log"
  out=$("$BIN/done-gate.sh" shop-jobs "$A"); rc=$?
  eq "'$no' is no proof: exit 3" "$rc" 3; has "says why" "$out" "does not say that it is live"
done
echo "- 2026-10-28 11:20 LIVE shop-jobs ${C:0:7} deploy #10492" >> "$OW_STATE/notify.log"
out=$("$BIN/done-gate.sh" shop-jobs "$B"); eq "live again after a failure: exit 0" "$?" 0
for quiet in "PR-READY shop-jobs: adds live search" "spawned ow-live-search on Live search (claude, repo shop-jobs)" "spawned ow-x on LIVE search (claude, repo shop-jobs)" \
  "PR-READY shop-jobs #13: the live map no longer crashes" "merged shop-jobs #12 Fix failed live updates" "shop-jobs: sessions no longer live forever" \
  "LIVE shop-ui abcdef1 deploy #12" "LIVE shop-ui abcdef1, shop-api abcdef2 deploy #12 (rollback)" "NOT LIVE shop-ui abcdef1: it answers 503" "shop-ui is not live, the job waits" \
  "NOT LIVE other-shop-jobs abcdef1" "NOT LIVE shop-jobs.old abcdef1" "shop-jobs: 2 tests failed on the branch"; do
  echo "- 2026-10-28 11:21 $quiet" >> "$OW_STATE/notify.log"
  out=$("$BIN/done-gate.sh" shop-jobs "$B"); eq "'$quiet' says nothing about it: exit 0" "$?" 0
done
echo "- 2026-10-28 11:25 LIVE shop-jobs ${B:0:7} deploy #2, shop-ui is not live yet" >> "$OW_STATE/notify.log"
out=$("$BIN/done-gate.sh" shop-jobs "$B"); eq "a LIVE line that speaks of trouble is no proof: exit 3" "$?" 3
echo "- 2026-10-28 11:26 LIVE shop-jobs ${C:0:7} deploy #503" >> "$OW_STATE/notify.log"
out=$("$BIN/done-gate.sh" shop-jobs "$B"); eq "the number of a deploy is no trouble: exit 0" "$?" 0
echo "- 2026-10-28 11:30 LIVE shop-jobs ${A:0:7} deploy #2 (rollback), NOT LIVE shop-api 1234567" >> "$OW_STATE/notify.log"
out=$("$BIN/done-gate.sh" shop-jobs "$B"); eq "a rollback in a mixed line wins: exit 3" "$?" 3
for name in My_App next.js 2048 .github _site web- deadbeef; do
  git clone -q "$R" "$T/$name"
  echo "- 2026-10-28 11:40 LIVE $name ${C:0:7} deploy #1" >> "$OW_STATE/notify.log"
  out=$("$BIN/done-gate.sh" "$name" "$B"); eq "$name live: exit 0" "$?" 0
  echo "- 2026-10-28 11:41 NOT LIVE $name" >> "$OW_STATE/notify.log"
  out=$("$BIN/done-gate.sh" "$name" "$B"); eq "$name not live: exit 3" "$?" 3
done
echo "- 2026-10-28 11:50 LIVE shop-jobs ${C:0:7} deploy #10494" >> "$OW_STATE/notify.log"
out=$("$BIN/done-gate.sh" shop-jobs 1234567); rc=$?
eq "unknown merge sha: exit 3" "$rc" 3; has "unknown sha reason" "$out" "commit 1234567 not found"
git clone -q "$R" "$T/shop-deploy"
echo "- 2026-10-28 11:55 LIVE shop-deploy ${C:0:7} deploy #10495" >> "$OW_STATE/notify.log"
echo "- 2026-10-28 11:56 LIVE shop-ui abcdef1 deploy #10496" >> "$OW_STATE/notify.log"
echo "- 2026-10-28 11:57 deploy #10497 NOT LIVE (ui abcdef1)" >> "$OW_STATE/notify.log"
out=$("$BIN/done-gate.sh" shop-deploy "$B"); eq "the word deploy in a line about another one: exit 0" "$?" 0
for no in "NOT LIVE shop-deploy #12" "LIVE shop-deploy #12" "NOT LIVE deploy #12" "deploy #12 NOT LIVE: shop-deploy" "shop-deploy is not live"; do
  echo "- 2026-10-28 11:58 LIVE shop-deploy ${C:0:7} deploy #10498" >> "$OW_STATE/notify.log"
  echo "- 2026-10-28 11:59 $no" >> "$OW_STATE/notify.log"
  out=$("$BIN/done-gate.sh" shop-deploy "$B"); eq "'$no' is no proof: exit 3" "$?" 3
done
out=$("$BIN/done-gate.sh" shop-api "$B"); eq "no checkout: exit 3" "$?" 3
out=$("$BIN/done-gate.sh" shop-jobs nothex 2>&1); eq "bad sha: usage" "$?" 2
done_
