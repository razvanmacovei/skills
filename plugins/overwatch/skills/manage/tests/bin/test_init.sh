#!/bin/bash
# init.sh writes a config and a state folder a pass can run on, and never overwrites; bin/ow finds the scripts.
. "$(dirname "$0")/lib.sh"
ROOT="$(cd "$BIN/../../.." && pwd)"
mkdir -p "$T/home" "$T/code dir"; export HOME="$T/home"
unset OW_WORKSPACE OW_STATE OW_REPO_ALIASES OW_DEPLOY_REPO; export OW_CONFIG="$T/home/.config/overwatch/config"
W="$(cd "$T/code dir" && pwd)"
out=$("$ROOT/bin/ow" init "$W" 2>&1); eq "init: exit 0" "$?" 0; has "init: ledger" "$out" "wrote $W/.claude/overwatch/ledger.md"
git -C "$W" init -q; echo '{"k":"v"}' > "$W/.claude/overwatch/secrets/a.json"
eq "git sees nothing of the state folder" "$(git -C "$W" status --porcelain)" ""
has "config names the workspace" "$(cat "$OW_CONFIG")" "OW_WORKSPACE=$W"
has "paths reads the config" "$("$ROOT/bin/ow" paths)" "state      $W/.claude/overwatch"
has "generated blocks are there" "$(cat "$W/.claude/overwatch/ledger.md")" "<!-- ow:begin live-sessions"
echo '- 2026-01-01 | ALL | keep me' >> "$W/.claude/overwatch/decisions.md"
out=$("$ROOT/bin/ow" init "$W" 2>&1); eq "second init: exit 0" "$?" 0; has "second init keeps" "$out" "kept $W/.claude/overwatch/ledger.md"
has "decisions kept" "$(cat "$W/.claude/overwatch/decisions.md")" "keep me"
cat > "$T/stub/ps" <<'S'
#!/bin/bash
exit 0
S
chmod +x "$T/stub/ps"
echo '[{"name":"overwatch","id":"aaaaaaaa","sessionId":"aaaaaaaa-1","kind":"interactive","status":"idle","startedAt":1,"cwd":"/w"}]' > "$STUB_AGENTS"
out=$("$ROOT/bin/ow" pass 2>&1); eq "a pass runs on the new state" "$?" 0; hasnt "and refuses nothing" "$out" "refused"
printf 'OW_GITHUB_ORG="my org"\nOW_BAD KEY=x\nPATH=/nowhere\nOW_REPO_ALIASES=ui=shop-ui,api=shop-api' >> "$OW_CONFIG"
got=$(bash -c '. "$0/common.sh"; echo "$OW_GITHUB_ORG|$OW_REPO_ALIASES|$PATH"' "$BIN")
has "config: quotes, a value with =, no newline at the end" "$got" "my org|ui=shop-ui,api=shop-api|"
hasnt "config: only OW_ names" "$got" "/nowhere"
eq "environment wins" "$(OW_GITHUB_ORG=mine bash -c '. "$0/common.sh"; echo "$OW_GITHUB_ORG"' "$BIN")" "mine"
mkdir -p "$T/other"; before=$(cat "$OW_CONFIG")
"$ROOT/bin/ow" init "$T/other" >/dev/null 2>&1; eq "init for another folder: exit 3" "$?" 3
eq "and the config stays" "$(cat "$OW_CONFIG")" "$before"
printf '# Projects\n\n## Active\n- first | g | s | #repo a\n\n## Done\n- old | g | s | #repo a\n' > "$W/.claude/overwatch/projects.md"
"$ROOT/bin/ow" state-append projects.md "- second | g | s | #repo b" >/dev/null 2>&1
has "a new row goes to the end of Active" "$(tr '\n' '~' < "$W/.claude/overwatch/projects.md")" "#repo a~- second | g | s | #repo b~~## Done"
out=$("$ROOT/bin/ow" nonsense 2>&1); eq "unknown command: exit 2" "$?" 2
done_
