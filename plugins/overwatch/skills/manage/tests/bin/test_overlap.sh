#!/bin/bash
# overlap.sh: files touched by two live background workers (committed since origin/dev, or uncommitted) are printed
# once per file; a stopped or interactive session does not count; --repo/--files checks a row's declared files
# (exit 3 on a hit); a #files tag on a staffed Active row counts as touched.
. "$(dirname "$0")/lib.sh"
R="$T/repo"; O="$T/origin.git"
g() { git -c user.email=t@t -c user.name=t "$@"; }
g init -q --bare "$O"; g clone -q "$O" "$R" 2>/dev/null
printf 'a\n' > "$R/shared.go"; printf 'b\n' > "$R/other.go"; printf 'c\n' > "$R/third.go"
g -C "$R" add . && g -C "$R" commit -q -m base && g -C "$R" push -q origin HEAD:dev 2>/dev/null && g -C "$R" fetch -q origin
mkdir -p "$R/.claude/worktrees"
g -C "$R" worktree add -q -b wa "$R/.claude/worktrees/wa" origin/dev 2>/dev/null
g -C "$R" worktree add -q -b wb "$R/.claude/worktrees/wb" origin/dev 2>/dev/null
g -C "$R" worktree add -q -b wc "$R/.claude/worktrees/wc" origin/dev 2>/dev/null
echo x >> "$R/.claude/worktrees/wa/shared.go"; g -C "$R/.claude/worktrees/wa" commit -q -am a
echo y >> "$R/.claude/worktrees/wb/shared.go"                       # uncommitted counts too
echo z >> "$R/.claude/worktrees/wb/other.go"; g -C "$R/.claude/worktrees/wb" commit -q -m b -- other.go
echo w >> "$R/.claude/worktrees/wc/other.go"; g -C "$R/.claude/worktrees/wc" commit -q -am c
cat > "$STUB_AGENTS" <<JSON
[{"name": "overwatch", "sessionId": "aaaaaaaa-1", "kind": "interactive", "status": "idle", "cwd": "$T"},
 {"name": "ow-a", "sessionId": "11111111-1", "kind": "background", "status": "busy", "state": "working", "cwd": "$R/.claude/worktrees/wa"},
 {"name": "ow-b", "sessionId": "22222222-1", "kind": "background", "status": "busy", "state": "working", "cwd": "$R/.claude/worktrees/wb/sub"},
 {"name": "ow-c", "sessionId": "33333333-1", "kind": "background", "status": "idle", "state": "stopped", "cwd": "$R/.claude/worktrees/wc"}]
JSON
mkdir -p "$R/.claude/worktrees/wb/sub"
out=$("$BIN/overlap.sh"); rc=$?
eq "pool: exit 0" "$rc" 0
eq "pool: the shared file, once" "$out" "OVERLAP repo/shared.go: ow-a, ow-b"
hasnt "pool: a stopped worker does not count" "$out" "other.go"
out=$("$BIN/overlap.sh" --repo "$R" --files shared.go,new.go); rc=$?
eq "check: hit exit 3" "$rc" 3; eq "check: names the workers" "$out" "OVERLAP repo/shared.go: ow-a, ow-b"
out=$("$BIN/overlap.sh" --repo "$R" --files new.go,third.go); rc=$?
eq "check: no hit exit 0" "$rc" 0; eq "check: silent" "$out" ""
# declared #files on a staffed Active row (ledger Live sessions maps the row to its worker)
printf '# P\n\n## Active\n\n- row a | g | s | #repo repo #files third.go\n\n## Done\n' > "$OW_STATE/projects.md"
printf '# L\n\n## Live sessions\n\n| name | id | project |\n| --- | --- | --- |\n| ow-a | 11111111 | row a |\n\n## Crons\n' > "$OW_STATE/ledger.md"
out=$("$BIN/overlap.sh" --repo "$R" --files third.go); eq "check: declared file counts" "$?" 3
has "check: declared file names the worker" "$out" "OVERLAP repo/third.go: ow-a"
out=$("$BIN/overlap.sh" --repo "$R" 2>&1); eq "check without files: usage" "$?" 2
out=$(STUB_AGENTS_FAIL=1 "$BIN/overlap.sh"); eq "agents unavailable: exit 3" "$?" 3
done_
