#!/bin/bash
# launch-worker.sh: refusals (bad name, missing dir, missing prompt, bad model, duplicate live name, claude agents
# unavailable), the exact argument order it hands to `claude --bg` (stub claude records argv, cwd and the lockless
# env), the optional 4th arg [model], and a prompt with backticks and $(...) reaching claude as literal text.
. "$(dirname "$0")/lib.sh"
L="$BIN/launch-worker.sh"
mkdir -p "$T/repo"
printf 'Line one of the prompt.\nSecond line with "quotes" and $HOME kept literal.\n' > "$T/p.md"
printf 'run `touch %s/ran-tick` and $(touch %s/ran-subst) literally\n' "$T" "$T" > "$T/tick.md"
run() { OUT=$("$L" "$@" 2>&1); RC=$?; }

run Bad_Name "$T/repo" "$T/p.md";                    eq "uppercase name rc" "$RC" "2"; has "uppercase name msg" "$OUT" "bad name: Bad_Name"
N25=$(printf "a%.0s" {1..25})
run "$N25" "$T/repo" "$T/p.md"; eq "25-char name rc" "$RC" "2"; has "25-char name msg" "$OUT" "bad name"
run "ow;x" "$T/repo" "$T/p.md";                      eq "shell char name rc" "$RC" "2"
run ow-x "$T/nope" "$T/p.md";                        eq "missing dir rc" "$RC" "2"; has "missing dir msg" "$OUT" "no such dir: $T/nope"
run ow-x "$T/repo" "$T/nope.md";                     eq "missing prompt rc" "$RC" "2"; has "missing prompt msg" "$OUT" "no such prompt file"
run ow-x "$T/repo" "$T/p.md" gpt-4;                 eq "bad model rc" "$RC" "2"; has "bad model msg" "$OUT" "bad model: gpt-4"
run ow-x "$T/repo" "$T/p.md" 'claude-x;id';          eq "shell char model rc" "$RC" "2"
echo '[{"name": "ow-x", "kind": "background", "pid": 7}]' > "$STUB_AGENTS"
run ow-x "$T/repo" "$T/p.md";                        eq "duplicate rc" "$RC" "2"; has "duplicate msg" "$OUT" "already named ow-x"
hasnt "no launch after a refusal" "$(cat "$STUB_LOG")" "argv:--bg"
# claude agents unavailable (fails, non-JSON, missing snapshot file): refused with exit 3, never launched blind
echo '[]' > "$STUB_AGENTS"; : > "$STUB_LOG"
STUB_AGENTS_FAIL=1 run ow-x "$T/repo" "$T/p.md";     eq "agents failing rc" "$RC" "3"; has "agents failing msg" "$OUT" "claude agents list unavailable"
echo 'Error: not logged in' > "$STUB_AGENTS"
run ow-x "$T/repo" "$T/p.md";                        eq "agents non-JSON rc" "$RC" "3"
OW_AGENTS_JSON_FILE="$T/no-such.json" run ow-x "$T/repo" "$T/p.md"; eq "missing snapshot rc" "$RC" "3"
hasnt "no launch when the list is unavailable" "$(cat "$STUB_LOG")" "argv:--bg"

echo '[]' > "$STUB_AGENTS"; : > "$STUB_LOG"
run ow-x "$T/repo" "$T/p.md"
eq "launch rc" "$RC" "0"
eq "prints the session id" "$OUT" "abc12345"
BG=$(sed -n '/^argv:--bg$/,$p' "$STUB_LOG")
eq "argv count" "$(tr -cd '\0' < "$STUB_LOG.bgargv" | wc -c | tr -d ' ')" "10"
eq "argv order" "$(tr '\0' '\n' < "$STUB_LOG.bgargv")" "--bg
--model
claude-opus-5-6
--permission-mode
auto
--add-dir
$OW_STATE/journals
-n
ow-x
Line one of the prompt.
Second line with \"quotes\" and \$HOME kept literal."
eq "starts in the repo dir" "$(echo "$BG" | sed -n 's/^cwd://p')" "$T/repo"
eq "launch keeps the real profile" "$(echo "$BG" | sed -n 's/^acd://p')" "unset"
eq "OW_WORKER_MODEL wins" "$(OW_WORKER_MODEL=claude-sonnet-5-6 "$L" ow-y "$T/repo" "$T/p.md" >/dev/null; grep -A1 '^argv:--model$' "$STUB_LOG" | tail -1)" "argv:claude-sonnet-5-6"
# 4th arg [model]: this launch only, over OW_WORKER_MODEL; an alias works; an empty 4th arg is the default
model_of() { tr '\0' '\n' < "$STUB_LOG.bgargv" | sed -n 3p; }
OW_WORKER_MODEL=claude-sonnet-5-6 run ow-m "$T/repo" "$T/p.md" claude-fable-5-2; eq "4th arg rc" "$RC" "0"
eq "4th arg wins over OW_WORKER_MODEL" "$(model_of)" "claude-fable-5-2"
run ow-m "$T/repo" "$T/p.md" sonnet;                 eq "alias model" "$(model_of)" "sonnet"
run ow-m "$T/repo" "$T/p.md" "";                     eq "empty 4th arg = default" "$(model_of)" "claude-opus-5-6"
run ow-m "$T/repo" "$T/p.md";                        eq "next launch without it = default" "$(model_of)" "claude-opus-5-6"
eq "argv count with a 4th arg" "$(run ow-m "$T/repo" "$T/p.md" opus; tr -cd '\0' < "$STUB_LOG.bgargv" | wc -c | tr -d ' ')" "10"
# a prompt with backticks and $(...) is one quoted argument: claude gets it verbatim and the shell runs nothing
run ow-t "$T/repo" "$T/tick.md";                     eq "backticks launched rc" "$RC" "0"
eq "backticks reach claude verbatim" "$(tr '\0' '\n' < "$STUB_LOG.bgargv" | tail -1)" "$(cat "$T/tick.md")"
eq "backticks: nothing executed" "$(ls "$T" | grep -c '^ran-')" "0"

N24=$(printf "b%.0s" {1..24})
run "$N24" "$T/repo" "$T/p.md"; eq "24-char name accepted" "$RC" "0"
STUB_BG_OUT="error: something broke" run ow-z "$T/repo" "$T/p.md"
eq "no banner rc" "$RC" "1"; has "no banner msg" "$OUT" "launch failed (claude --bg rc=0):"
# a failing claude --bg (non-zero exit) still prints its output and exits 1, never claude's own code (set -e trap)
cat > "$T/stub/claude-fail" <<'FSTUB'
#!/bin/bash
printf 'argv:%s\n' "$@" >> "$STUB_LOG"
case "$1" in agents) cat "$STUB_AGENTS" ;; --bg) echo "bg refused: no credentials" >&2; exit 7 ;; esac
FSTUB
chmod +x "$T/stub/claude-fail"; cp "$T/stub/claude" "$T/stub/claude.ok"; cp "$T/stub/claude-fail" "$T/stub/claude"
run ow-f "$T/repo" "$T/p.md"; eq "claude --bg failing rc" "$RC" "1"; has "claude --bg failing msg" "$OUT" "launch failed (claude --bg rc=7)"; has "claude --bg failing output kept" "$OUT" "bg refused: no credentials"
cp "$T/stub/claude.ok" "$T/stub/claude"
# the lockless profile dir never reaches the worker, even when the caller exported it
ANTHROPIC_CONFIG_DIR="$T/empty" run ow-g "$T/repo" "$T/p.md"; eq "launch with leaked env rc" "$RC" "0"
eq "worker gets the real profile" "$(grep '^acd:' "$STUB_LOG" | tail -1)" "acd:unset"
# A relative prompt path resolves against the caller's cwd, not the repo dir the launch cd's into.
mkdir -p "$T/caller"; printf 'Relative prompt body.\n' > "$T/caller/rel.md"; : > "$STUB_LOG"
OUT=$(cd "$T/caller" && "$L" ow-rel "$T/repo" rel.md 2>&1); RC=$?
eq "relative prompt rc" "$RC" "0"
eq "relative prompt reaches claude" "$(tr '\0' '\n' < "$STUB_LOG.bgargv" | tail -1)" "Relative prompt body."
: > "$T/empty.md"; printf '  \n\t\n' > "$T/blank.md"; : > "$STUB_LOG"
run ow-e "$T/repo" "$T/empty.md";                    eq "empty prompt rc" "$RC" "2"; has "empty prompt msg" "$OUT" "prompt file is empty"
run ow-e "$T/repo" "$T/blank.md";                    eq "blank prompt rc" "$RC" "2"; has "blank prompt msg" "$OUT" "prompt file is empty"
hasnt "no launch for an empty prompt" "$(cat "$STUB_LOG")" "argv:--bg"

# --autocompact <tokens> from settings worker_compact_tokens (or OW_WORKER_COMPACT_TOKENS); no key, 0 or "" = no flag
: > "$STUB_LOG"
run ow-c "$T/repo" "$T/p.md"; hasnt "no setting: no autocompact flag" "$(tr '\0' '\n' < "$STUB_LOG.bgargv")" "--autocompact"
echo '{"worker_compact_tokens": 150000}' > "$OW_STATE/settings.json"
run ow-c "$T/repo" "$T/p.md"; eq "setting: rc" "$RC" "0"
eq "setting: flag before --add-dir" "$(tr '\0' '\n' < "$STUB_LOG.bgargv" | sed -n 6,9p)" "--autocompact
150000
--add-dir
$OW_STATE/journals"
OW_WORKER_COMPACT_TOKENS=300000 run ow-c "$T/repo" "$T/p.md"; has "env wins" "$(tr '\0' '\n' < "$STUB_LOG.bgargv")" $'--autocompact\n300000'
echo '{"worker_compact_tokens": 0}' > "$OW_STATE/settings.json"
run ow-c "$T/repo" "$T/p.md"; hasnt "0 = no flag" "$(tr '\0' '\n' < "$STUB_LOG.bgargv")" "--autocompact"
echo '{"worker_compact_tokens": "lots"}' > "$OW_STATE/settings.json"
run ow-c "$T/repo" "$T/p.md"; hasnt "junk = no flag" "$(tr '\0' '\n' < "$STUB_LOG.bgargv")" "--autocompact"
rm -f "$OW_STATE/settings.json"
done_
