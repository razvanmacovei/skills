#!/bin/bash
# spawn.sh: a dry run fills the worker prompt; an untrusted repo is refused (3) and, outside a dry run, reported
# through notify.sh; a row whose #files a live worker touches is refused unless --force; --redeploy builds the
# ow-redeploy-<HHMM> prompt from REDEPLOY-PROMPT.md with the pins and refuses while another redeploy is live.
. "$(dirname "$0")/lib.sh"
S="$OW_STATE"
cat > "$T/stub/sysctl" <<'STUB'
#!/bin/bash
case "$2" in hw.ncpu) echo 14 ;; hw.memsize) echo $(( 36 * 1024 * 1024 * 1024 )) ;; vm.loadavg) echo "{ 1.00 2.00 3.00 }" ;; esac
STUB
printf '#!/bin/bash\necho "Mach Virtual Memory Statistics: (page size of 16384 bytes)"\necho "Pages free: 655360."\n' > "$T/stub/vm_stat"
printf '#!/bin/bash\n:\n' > "$T/stub/ps"
chmod +x "$T/stub/"*
mkdir -p "$T/home" "$T/repo" "$T/untrusted" "$T/shop-deploy" "$S/prompts" "$S/journals"
export HOME="$T/home"; unset OW_CLAUDE_JSON
printf '{"projects": {"%s": {"hasTrustDialogAccepted": true}, "%s": {"hasTrustDialogAccepted": true}}}\n' "$T/repo" "$T/shop-deploy" > "$HOME/.claude.json"
cat > "$S/projects.md" <<'MD'
# Projects

## Active

- good row | ship it | APP-1 | #repo repo #shared-ok
- bad row | ship it | APP-2 | #repo untrusted
- files row | ship it | APP-3 | #repo repo #shared-ok #files shared.go
MD
cat > "$S/ledger.md" <<'MD'
# Ledger

## Manager

- session: overwatch, id aaaaaaaa (ListAgents ref 1234ab), interactive

## Notify log
MD
cat > "$S/decisions.md" <<'MD'
# Decisions

## Answers
- 2026-10-21 | ALL | GRANT redeploy-dev: one deploy slot
- 2026-10-21 | ALL | GRANT merge-dev: merge on green
MD
echo '[{"name": "overwatch", "sessionId": "aaaaaaaa-1", "kind": "interactive", "status": "idle", "cwd": "'"$T"'"}]' > "$STUB_AGENTS"

out=$("$BIN/spawn.sh" "good row" --dry-run 2>&1); rc=$?
eq "dry run: exit 0" "$rc" 0
has "dry run: prompt names the worker" "$out" "You are one worker session named ow-good-row"
has "dry run: launch line" "$out" "== would run: launch-worker.sh ow-good-row $T/repo"
[ -z "$(ls "$S/prompts")" ] && ok || bad "dry run: prompt file removed"

out=$("$BIN/spawn.sh" "bad row" --dry-run 2>&1); rc=$?
eq "untrusted: exit 3" "$rc" 3; has "untrusted: message" "$out" "UNTRUSTED $T/untrusted: run 'claude' once in $T/untrusted"
hasnt "untrusted dry run: no notify" "$(cat "$S/ledger.md")" "spawn refused"
out=$("$BIN/spawn.sh" "bad row" 2>&1); rc=$?
eq "untrusted launch: exit 3" "$rc" 3
has "untrusted launch: notify line for the UI" "$(cat "$S/notify.log")" "spawn refused: UNTRUSTED $T/untrusted"
[ -f "$STUB_LOG.bgargv" ] && bad "untrusted: nothing launched" || ok

# a live worker touching shared.go in a worktree of repo
g() { git -c user.email=t@t -c user.name=t "$@"; }
g init -q "$T/repo"; echo a > "$T/repo/shared.go"; g -C "$T/repo" add . && g -C "$T/repo" commit -q -m base
mkdir -p "$T/repo/.claude/worktrees"; g -C "$T/repo" worktree add -q -b wa "$T/repo/.claude/worktrees/wa" 2>/dev/null
echo b >> "$T/repo/.claude/worktrees/wa/shared.go"
cat > "$STUB_AGENTS" <<JSON
[{"name": "overwatch", "sessionId": "aaaaaaaa-1", "kind": "interactive", "status": "idle", "cwd": "$T"},
 {"name": "ow-other", "sessionId": "bbbbbbbb-1", "kind": "background", "status": "busy", "state": "working", "cwd": "$T/repo/.claude/worktrees/wa"}]
JSON
out=$("$BIN/spawn.sh" "files row" --dry-run 2>&1); rc=$?
eq "shared file: exit 3" "$rc" 3; has "shared file: names it" "$out" "OVERLAP repo/shared.go: ow-other"
out=$("$BIN/spawn.sh" "files row" --dry-run --force 2>&1); eq "shared file --force: exit 0" "$?" 0

# --redeploy
echo '[{"name": "overwatch", "sessionId": "aaaaaaaa-1", "kind": "interactive", "status": "idle", "cwd": "'"$T"'"}]' > "$STUB_AGENTS"
out=$(OW_NOW="2026-10-28 10:12" "$BIN/spawn.sh" --redeploy "repo=e40d80db2,shop-deploy=e4f7c449f" --dry-run 2>&1); rc=$?
eq "redeploy: exit 0" "$rc" 0
has "redeploy: name" "$out" "You are the redeploy worker named ow-redeploy-1012"
has "redeploy: pins" "$out" $'- repo e40d80db2\n- shop-deploy e4f7c449f'
has "redeploy: grant line" "$out" "- 2026-10-21 | ALL | GRANT redeploy-dev: one deploy slot"
hasnt "redeploy: only the redeploy grant" "$out" "GRANT merge-dev"
has "redeploy: manager id" "$out" "session id aaaaaaaa, ListAgents ref"
has "redeploy: LIVE line contract" "$out" 'ow notify "LIVE <repo> <sha7> deploy #<pr>"'
has "redeploy: runs in the deploy repo" "$out" "== would run: launch-worker.sh ow-redeploy-1012 $T/shop-deploy"
hasnt "redeploy: no unfilled field" "$out" "unfilled"
out=$("$BIN/spawn.sh" --redeploy "repo=xyz" --dry-run 2>&1); eq "redeploy: bad sha exit 2" "$?" 2
out=$("$BIN/spawn.sh" --redeploy "nope=abcdef1" --dry-run 2>&1); eq "redeploy: unknown repo exit 2" "$?" 2
out=$("$BIN/spawn.sh" --redeploy 2>&1); eq "redeploy: no pins exit 2" "$?" 2
cat > "$STUB_AGENTS" <<JSON
[{"name": "overwatch", "sessionId": "aaaaaaaa-1", "kind": "interactive", "status": "idle", "cwd": "$T"},
 {"name": "ow-redeploy-0930", "sessionId": "cccccccc-1", "kind": "background", "status": "busy", "state": "working", "cwd": "$T/shop-deploy"}]
JSON
out=$("$BIN/spawn.sh" --redeploy "repo=e40d80db2" --dry-run 2>&1); rc=$?
eq "redeploy: another live exit 3" "$rc" 3; has "redeploy: names it" "$out" "ow-redeploy-0930"

# the model: the row's #model tag (the manager decides per row), else settings worker_model; #size no longer picks a
# model (S is not sonnet by itself), it only sets the review depth: S gets one reviewer, review_depth full = full for S
echo '[{"name": "overwatch", "sessionId": "aaaaaaaa-1", "kind": "interactive", "status": "idle", "cwd": "'"$T"'"}]' > "$STUB_AGENTS"
cat > "$S/projects.md" <<'MD'
# Projects

## Active

- small row | fix it | APP-4 | #repo repo #shared-ok #size S
- medium row | build it | APP-5 | #repo repo #shared-ok
- pinned row | fix it | APP-6 | #repo repo #shared-ok #size S #model sonnet
MD
launch_of() { "$BIN/spawn.sh" "$1" --dry-run 2>&1; }
out=$(launch_of "small row")
has "S without #model: worker_model, not sonnet" "$out" "== would run: launch-worker.sh ow-small-row $T/repo $S/prompts/ow-small-row.md claude-opus-5-6"
has "S: size line, one reviewer" "$out" "Size: S (review: one reviewer pass (the overwatch:reviewer agent); WORKER-PROTOCOL.md step 6)."
out=$(launch_of "medium row")
has "M default: worker_model" "$out" "ow-medium-row.md claude-opus-5-6"
has "M: full review" "$out" "Size: M (review: the full /overwatch:review;"
has "#model sonnet on the row wins" "$(launch_of "pinned row")" "ow-pinned-row.md sonnet"
echo '{"worker_model": "claude-sonnet-5-6", "size_models": "S=claude-haiku-5-5", "review_depth": "full"}' > "$S/settings.json"
has "worker_model from settings" "$(launch_of "small row")" "ow-small-row.md claude-sonnet-5-6"
hasnt "size_models is ignored" "$(launch_of "small row")" "claude-haiku-5-5"
has "review_depth full: S gets the full review" "$(launch_of "small row")" "Size: S (review: the full /overwatch:review;"
hasnt "no merge grant by default" "$(launch_of "small row")" "GRANT merge-dev"
echo '{"merge_dev_default": true}' > "$S/settings.json"
has "Merge to dev on: every row has the grant" "$(launch_of "small row")" "GRANT merge-dev"
rm -f "$S/settings.json"
done_
