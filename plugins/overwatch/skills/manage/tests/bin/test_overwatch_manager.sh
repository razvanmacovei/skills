#!/bin/bash
# overwatch-manager: every subcommand against a stub tmux and the stub claude (lib.sh), plus one smoke run against
# real tmux on throwaway sessions ow-manager-test and ow-lifecycle-test (a sleep; killed at the end). Never touches
# overwatch-manager and never runs bin/start.sh (OW_MANAGER_START_CMD points start at a sleep).
. "$(dirname "$0")/lib.sh"
M="$BIN/overwatch-manager"
export OW_MANAGER_UP_WAIT=0 OW_MANAGER_KEY_PAUSE=0 OW_MANAGER_GONE_WAIT=0 OW_MANAGER_NO_BRIDGE=1 OW_MANAGER_WRAPUP_WAIT=2
export OW_JOBS_DIR="$T/jobs"
unset OW_MANAGER_TMUX OW_TMUX OW_AGENTS_JSON_FILE TMUX OW_MANAGER_START_CMD OW_MANAGER_BOOT_MAX
TLOG="$T/tmux.log"; TS="$T/tmux-sessions"; mkdir -p "$TS"; : > "$TLOG"
export TLOG TS
cat > "$T/stub/tmux" <<'STUB'
#!/bin/bash
# Sessions are files under $TS. Every call: argv joined by | on one line in $TLOG; new-session also logs the env.
echo "$(IFS='|'; echo "$*")" >> "$TLOG"
target() { while [ $# -gt 0 ]; do [ "$1" = -t ] && { n="${2#=}"; echo "${n%%:*}"; return; }; shift; done; }
case "$1" in
  has-session)  [ -f "$TS/$(target "$@")" ] ;;
  new-session)  shift; while [ $# -gt 1 ]; do [ "$1" = -s ] && s="$2"; shift; done
                echo "new-acd:${ANTHROPIC_CONFIG_DIR:-unset}" >> "$TLOG"
                [ -n "${STUB_NEW_DIES:-}" ] || touch "$TS/$s" ;;
  kill-session) rm -f "$TS/$(target "$@")" ;;
  list-panes)   [ -f "$TS/$(target "$@")" ] && echo "0 ${STUB_PANE_PID:-1}" ;;
  send-keys)    [ -f "$TS/$(target "$@")" ] || exit 1
                # STUB_HANDOFF: the manager answers /overwatch:manage wrapup by writing a Handoff section
                [ -n "${STUB_HANDOFF:-}" ] && [ "${@: -1}" = Enter ] && printf '\n## Handoff\n\n- written %s\n' "$RANDOM" >> "$OW_STATE/ledger.md"
                exit 0 ;;
  display-message) [ -f "$TS/$(target "$@")" ] && echo "${STUB_CREATED:-$(date +%s)}" ;;
  attach|switch-client) echo "stub $1 $(target "$@")" ;;
esac
STUB
chmod +x "$T/stub/tmux"

cat > "$OW_STATE/ledger.md" <<'MD'
# Ledger
## Manager

- session: overwatch, id abcd1234 (ListAgents ref 7fbfae), interactive
- previous manager: overwatch 99999999 (died)
## Roster
MD
NOW=$(( $(date +%s) * 1000 ))
agents() { echo "$1" > "$STUB_AGENTS"; }
LIVE='[{"name": "overwatch", "sessionId": "abcd1234-0000", "kind": "interactive", "status": "busy", "pid": PID, "startedAt": 1}]'
live_with_pid() { agents "${LIVE/PID/$1}"; }
run() { OUT=$("$M" "$@" 2>&1); RC=$?; }
reset() { rm -f "$TS"/*; : > "$TLOG"; agents '[]'; }

# a process whose command line says claude (the manager pane) and one that does not; fake_claude makes one more that a
# stop may TERM (FC)
bash -c 'exec -a claude sleep 600' & CL_PID=$!
sleep 600 & SL_PID=$!
PIDS="$CL_PID $SL_PID"
trap 'kill $PIDS 2>/dev/null' EXIT
fake_claude() { bash -c 'exec -a claude sleep 600' & FC=$!; PIDS="$PIDS $FC"; sleep 0.2; }
OLD=$(( $(date +%s) - 2000 ))   # a tmux session created longer ago than the boot window

# ---- parse
run help;           eq "help rc" "$RC" "0"; has "help usage" "$OUT" "usage: ow manager <command>"
for c in start stop restart status attach wrapup logs help; do has "help lists $c" "$OUT" "  $c"; done
run;                eq "no argument rc" "$RC" "2"; has "no argument prints usage" "$OUT" "usage:"
run bogus;          eq "unknown rc" "$RC" "2"; has "unknown msg" "$OUT" "unknown command: bogus"
run stop --forse;   eq "stop bad option rc" "$RC" "2"
run restart -f;     eq "restart bad option rc" "$RC" "2"
run status --yaml;  eq "status bad option rc" "$RC" "2"
run logs abc;       eq "logs bad N rc" "$RC" "2"
eq "nothing ran tmux new/kill on bad input" "$(grep -c 'new-session\|kill-session' "$TLOG")" "0"

# ---- status
reset
run status; eq "not running rc" "$RC" "1"; has "not running" "$OUT" "manager: not running"
has "ledger id shown" "$OUT" "ledger: overwatch abcd1234"; has "attach line" "$OUT" "attach: ow manager attach"
has "claude agents runs lockless" "$(cat "$STUB_LOG")" "acd:$OW_STATE/anthropic-empty"
run status --json; eq "json not running rc" "$RC" "1"
eq "json state" "$(echo "$OUT" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["state"], d["running"], d["exit"], d["ledger_id"])')" "not running False 1 abcd1234"
agents '[{"name": "overwatch-old", "sessionId": "99999999-0000", "kind": "interactive", "status": "busy", "pid": 5}]'
run status; eq "previous manager id is not the manager" "$RC" "1"
agents '[{"name": "overwatch", "sessionId": "abcd1234-0000", "kind": "background", "status": "idle", "state": "stopped", "pid": 5}]'
run status; eq "stopped row is not live" "$RC" "1"
agents '[{"name": "overwatch", "sessionId": "abcd1234-0000", "kind": "interactive", "pid": 5}]'
run status; eq "row without status is not live" "$RC" "1"
live_with_pid 5
run status; eq "live outside tmux rc" "$RC" "0"; has "live session" "$OUT" "manager: live session"
has "session line" "$OUT" "session: overwatch abcd1234 interactive status=busy state=-"; has "tmux no" "$OUT" "tmux: overwatch-manager no"
agents '[{"name": "worker", "sessionId": "abcd1234-0000", "kind": "interactive", "status": "idle", "pid": 5}]'
run status; eq "ledger id wins over name" "$RC" "0"; has "found by id" "$OUT" "session: worker abcd1234"
agents '[{"name": "overwatch", "sessionId": "eeee5555-0000", "kind": "interactive", "status": "idle", "pid": 5, "startedAt": 1},
         {"name": "overwatch", "sessionId": "ffff6666-0000", "kind": "interactive", "status": "idle", "pid": 6, "startedAt": 2}]'
run status; eq "name fallback rc" "$RC" "0"; has "newest by name" "$OUT" "session: overwatch ffff6666"
has "ledger mismatch said" "$OUT" "ledger: overwatch abcd1234 (differs"
reset; touch "$TS/overwatch-manager"
run status; eq "tmux without manager = degraded" "$RC" "2"; has "degraded word" "$OUT" "manager: degraded"; has "degraded note" "$OUT" "ow manager attach"
live_with_pid 4242
STUB_PANE_PID=4242 run status; eq "in tmux rc" "$RC" "0"; has "running in tmux" "$OUT" "manager: running in tmux"
STUB_PANE_PID=4242 run status --json
eq "json in tmux" "$(echo "$OUT" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["state"], d["tmux"], d["in_tmux"], d["id"], d["attach"])')" "running in tmux True True abcd1234 ow manager attach"
STUB_PANE_PID=1 run status; eq "tmux plus manager elsewhere rc" "$RC" "0"; has "outside the tmux session" "$OUT" "(outside the tmux session)"
OW_AGENTS_JSON_FILE="$T/fixture.json"; echo '[]' > "$OW_AGENTS_JSON_FILE"; : > "$STUB_LOG"
OW_AGENTS_JSON_FILE="$OW_AGENTS_JSON_FILE" run status; eq "snapshot file used (no manager in it)" "$RC" "2"
eq "snapshot file: claude not called" "$(cat "$STUB_LOG")" ""

# ---- claude agents unavailable: whether a manager is live is unknown, never "not running"; start and restart refuse
# (a second manager must not be launched on a failed list), nothing reaches tmux new-session
reset
STUB_AGENTS_FAIL=1 run status; eq "agents failing status rc" "$RC" "2"; has "agents failing status word" "$OUT" "manager: unknown"
hasnt "agents failing is not 'not running'" "$OUT" "not running"
STUB_AGENTS_FAIL=1 run status --json
eq "agents failing json" "$(echo "$OUT" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["state"], d["exit"], d["agents_ok"])')" "unknown 2 False"
run status --json
eq "healthy json agents_ok" "$(echo "$OUT" | python3 -c 'import json,sys; print(json.load(sys.stdin)["agents_ok"])')" "True"
STUB_AGENTS_FAIL=1 run start; eq "agents failing start refused" "$RC" "3"; has "agents failing start says why" "$OUT" "claude agents list unavailable"
OW_AGENTS_JSON_FILE="$T/no-such-snapshot.json" run start; eq "missing snapshot start refused" "$RC" "3"
STUB_AGENTS_FAIL=1 run restart --force; eq "agents failing restart refused" "$RC" "3"
eq "agents failing: no tmux new-session" "$(grep -c 'new-session' "$TLOG")" "0"

# ---- status: booting, stopping, strays
reset; touch "$TS/overwatch-manager"
agents '[{"name": "overwatch", "sessionId": "eeee5555-0000", "kind": "interactive", "status": "idle", "pid": 4242, "startedAt": 9}]'
STUB_PANE_PID=4242 run status; eq "listed in tmux before the ledger names it = booting" "$RC" "2"; has "booting word" "$OUT" "manager: booting"
STUB_PANE_PID=4242 STUB_CREATED=$OLD run status; eq "past the boot window it is running" "$RC" "0"; has "running word" "$OUT" "manager: running in tmux"
agents '[]'
STUB_PANE_PID=$CL_PID run status; eq "claude in a young tmux, not listed yet = booting" "$RC" "2"; has "booting unlisted" "$OUT" "manager: booting"
STUB_PANE_PID=$CL_PID run status --json
eq "json booting" "$(echo "$OUT" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["state"], d["tmux_age"] is not None, d["strays"])')" "booting True []"
STUB_PANE_PID=$CL_PID STUB_CREATED=$OLD run status; eq "claude at a prompt past the window = degraded" "$RC" "2"; has "degraded old" "$OUT" "manager: degraded"
STUB_PANE_PID=$SL_PID run status; has "a stale shell is degraded at once" "$OUT" "manager: degraded"
echo "$(date +%s) wrapup" > "$OW_STATE/manager-stopping"
STUB_PANE_PID=$CL_PID run status; eq "stopping rc" "$RC" "2"; has "stopping word" "$OUT" "manager: stopping"
echo "$(( $(date +%s) - 9999 )) wrapup" > "$OW_STATE/manager-stopping"
STUB_PANE_PID=$CL_PID run status; has "a stale stop mark is ignored" "$OUT" "manager: booting"
rm -f "$OW_STATE/manager-stopping"; rm -f "$TS"/*
echo "$(date +%s) wrapup" > "$OW_STATE/manager-stopping"
run status; has "a stop mark with nothing left is not stopping" "$OUT" "manager: not running"
rm -f "$OW_STATE/manager-stopping"
mkdir -p "$OW_JOBS_DIR/f"
echo '{"sessionId": "e49d5988-0000", "respawnFlags": ["--fork-session", "--resume", "/p/99999999-x.jsonl"]}' > "$OW_JOBS_DIR/f/state.json"
agents '[{"name": "copy", "sessionId": "e49d5988-0000", "kind": "background", "status": "waiting", "state": "blocked", "pid": 9},
         {"name": "overwatch (2)", "sessionId": "12345678-0000", "kind": "background", "status": "idle", "pid": 9}]'
run status --json
eq "json strays (fork of the previous manager id, named copy)" "$(echo "$OUT" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["state"], [(s["id"], s["live"]) for s in d["strays"]])')" "not running [('e49d5988', True), ('12345678', True)]"
run status; has "stray line" "$OUT" "stray: copy e49d5988 background blocked: a fork of the manager transcript (99999999)"
rm -rf "$OW_JOBS_DIR/f"

# ---- start
reset
export ANTHROPIC_CONFIG_DIR="$T/should-not-leak"
run start; eq "start rc" "$RC" "0"; has "start msg" "$OUT" "manager started in tmux session overwatch-manager"
has "start prints attach" "$OUT" "attach with: ow manager attach"; has "start says booting" "$OUT" "booting until it rewrites the ledger"
NEW=$(grep '^new-session' "$TLOG")
# The manager runs under an interactive zsh so the ~/.zshrc exports (GitHub MCP bearer, gh token) reach it.
eq "new-session argv" "$NEW" "new-session|-d|-s|overwatch-manager|-c|$OW_WORKSPACE|-e|PATH=$PATH|zsh -ic 'exec $BIN/start.sh'"
eq "start keeps the real profile" "$(grep '^new-acd:' "$TLOG")" "new-acd:unset"
unset ANTHROPIC_CONFIG_DIR
: > "$TLOG"
STUB_PANE_PID=$CL_PID run start; eq "second start while booting rc" "$RC" "3"; has "booting refusal" "$OUT" "a manager boots in tmux session overwatch-manager"
eq "booting: no kill, no new-session" "$(grep -c '^new-session\|^kill-session' "$TLOG")" "0"
reset; live_with_pid 5
run start; eq "live manager start rc" "$RC" "3"; has "live manager start msg" "$OUT" "manager already live: overwatch abcd1234"
eq "live manager: no new-session" "$(grep -c '^new-session' "$TLOG")" "0"
reset; agents '[{"name": "overwatch", "sessionId": "eeee5555-0000", "kind": "interactive", "status": "idle", "pid": 5}]'
run start; eq "boot gap (listed by name) start rc" "$RC" "3"
reset; touch "$TS/overwatch-manager"
STUB_PANE_PID=$CL_PID STUB_CREATED=$OLD run start; eq "claude at a prompt past the window: replaced rc" "$RC" "0"
has "replaced msg" "$OUT" "has no live manager (stale shell, claude at a prompt or ended); replacing it"
eq "replaced: kill then new" "$(grep -o '^kill-session\|^new-session' "$TLOG" | tr '\n' ' ')" "kill-session new-session "
reset; touch "$TS/overwatch-manager"
agents '[{"name": "someone-else", "sessionId": "77778888-0000", "kind": "interactive", "status": "idle", "pid": 4343}]'
STUB_PANE_PID=4343 STUB_CREATED=$OLD run start; eq "a live non-manager session in the pane is never killed" "$RC" "3"
has "live pane refusal" "$OUT" "runs the live session someone-else 77778888, which is not the manager"
eq "live pane: no kill, no new-session" "$(grep -c '^new-session\|^kill-session' "$TLOG")" "0"
reset; touch "$TS/overwatch-manager"
STUB_PANE_PID=$SL_PID run start; eq "stale shell in a young tmux: replaced rc" "$RC" "0"
eq "stale shell: kill then new" "$(grep -o '^kill-session\|^new-session' "$TLOG" | tr '\n' ' ')" "kill-session new-session "
reset; touch "$TS/overwatch-manager"; echo "$(date +%s) wrapup" > "$OW_STATE/manager-stopping"
STUB_PANE_PID=$SL_PID run start; eq "stopping: start refused rc" "$RC" "3"; has "stopping refusal" "$OUT" "is stopping"
rm -f "$OW_STATE/manager-stopping"
reset
OW_MANAGER_START_CMD="sleep 7" run start; eq "start command seam rc" "$RC" "0"
eq "start command seam argv" "$(grep '^new-session' "$TLOG" | awk -F'|' '{print $NF}')" "zsh -ic 'exec sleep 7'"
reset
STUB_NEW_DIES=1 run start; eq "start.sh died rc" "$RC" "1"; has "start.sh died msg" "$OUT" "ended right away"

# ---- stop
reset
run stop; eq "stop nothing rc" "$RC" "0"; has "stop nothing msg" "$OUT" "nothing to stop"
live_with_pid 5
run stop; eq "stop outside tmux rc" "$RC" "3"; has "stop outside tmux msg" "$OUT" "runs outside the tmux session overwatch-manager; not stopping it"
touch "$TS/overwatch-manager"
STUB_PANE_PID=$SL_PID run stop --force; eq "force never stops a manager outside tmux" "$RC" "3"
eq "outside tmux: no kill" "$(grep -c '^kill-session' "$TLOG")" "0"
# wrapup path: Handoff written -> tmux killed, the manager claude TERMed if it outlives the session
reset; touch "$TS/overwatch-manager"; fake_claude; live_with_pid "$FC"
printf '\n## Handoff\n\n- an old one\n' >> "$OW_STATE/ledger.md"
STUB_HANDOFF=1 STUB_PANE_PID=$FC run stop; eq "wrapup stop rc" "$RC" "0"; has "wrapup stop msg" "$OUT" "wrapped up and stopped"
eq "wrapup stop order" "$(grep -o '^send-keys\|^kill-session' "$TLOG" | tr '\n' ' ')" "send-keys send-keys kill-session "
eq "wrapup keys" "$(grep '^send-keys' "$TLOG" | head -1)" "send-keys|-t|=overwatch-manager:|-l|/overwatch:manage wrapup"
sleep 0.3; kill -0 "$FC" 2>/dev/null && bad "the manager claude outlived the stop" || ok
has "TERM said" "$OUT" "outlived the tmux session; sent TERM"
[ -e "$OW_STATE/manager-stopping" ] && bad "stop mark left behind" || ok
# no new Handoff (the old one is unchanged) within the wait: nothing killed, exit 4
reset; touch "$TS/overwatch-manager"; live_with_pid "$CL_PID"
STUB_PANE_PID=$CL_PID run stop; eq "wrapup timeout rc" "$RC" "4"; has "wrapup timeout msg" "$OUT" "the manager keeps running. Force stop"
eq "wrapup timeout: no kill" "$(grep -c '^kill-session' "$TLOG")" "0"
[ -e "$OW_STATE/manager-stopping" ] && bad "stop mark left after the timeout" || ok
kill -0 "$CL_PID" 2>/dev/null && ok || bad "timeout killed the manager"
reset; touch "$TS/overwatch-manager"
STUB_PANE_PID=$SL_PID run stop; eq "stop after claude ended rc" "$RC" "0"; has "stop ended msg" "$OUT" "(claude had ended)"
reset; touch "$TS/overwatch-manager"; fake_claude; live_with_pid "$FC"
STUB_PANE_PID=$FC run stop --force; eq "stop --force rc" "$RC" "0"; has "stop --force msg" "$OUT" "killed tmux session overwatch-manager (--force)"
eq "stop --force kill argv" "$(grep '^kill-session' "$TLOG")" "kill-session|-t|=overwatch-manager"
eq "stop --force sends no keys" "$(grep -c '^send-keys' "$TLOG")" "0"
sleep 0.3; kill -0 "$FC" 2>/dev/null && bad "force left the manager claude running" || ok
reset; touch "$TS/overwatch-manager"
STUB_PANE_PID=$CL_PID run stop --force; eq "force without a live manager rc" "$RC" "0"
kill -0 "$CL_PID" 2>/dev/null && ok || bad "force TERMed a pane process that is not the listed manager"

# ---- restart
reset; touch "$TS/overwatch-manager"; live_with_pid "$CL_PID"
STUB_PANE_PID=$CL_PID run restart; eq "restart without a Handoff rc" "$RC" "1"; has "restart aborted" "$OUT" "restart aborted"
eq "restart without a Handoff: no new-session" "$(grep -c '^new-session' "$TLOG")" "0"
reset; touch "$TS/overwatch-manager"; fake_claude; live_with_pid "$FC"
STUB_PANE_PID=$FC run restart --force; eq "restart old still listed rc" "$RC" "1"; has "restart still listed" "$OUT" "still listed by claude agents"
eq "restart old still listed: no new-session" "$(grep -c '^new-session' "$TLOG")" "0"
reset; touch "$TS/overwatch-manager"
STUB_PANE_PID=$CL_PID run restart --force; eq "restart --force rc" "$RC" "0"
eq "restart order" "$(grep -o '^kill-session\|^new-session' "$TLOG" | tr '\n' ' ')" "kill-session new-session "

# ---- wrapup
reset
run wrapup; eq "wrapup nothing rc" "$RC" "1"; has "wrapup nothing msg" "$OUT" "nothing to wrap up"
live_with_pid 5
run wrapup; eq "wrapup outside tmux rc" "$RC" "1"; has "wrapup outside tmux msg" "$OUT" "type /overwatch:manage wrapup in its terminal"
reset; touch "$TS/overwatch-manager"
STUB_PANE_PID=$SL_PID run wrapup; eq "wrapup without claude rc" "$RC" "1"
STUB_PANE_PID=$CL_PID run wrapup; eq "wrapup rc" "$RC" "0"; has "wrapup msg" "$OUT" "wait for the note"
eq "wrapup keys, text then Enter" "$(grep '^send-keys' "$TLOG")" "send-keys|-t|=overwatch-manager:|-l|/overwatch:manage wrapup
send-keys|-t|=overwatch-manager:|Enter"

# ---- attach
reset
run attach; eq "attach without session rc" "$RC" "1"; has "attach prints the command" "$OUT" "tmux attach -t overwatch-manager"
touch "$TS/overwatch-manager"
run attach; eq "attach rc" "$RC" "0"; eq "attach execs tmux attach" "$OUT" "stub attach overwatch-manager"
TMUX=/tmp/x run attach; eq "attach inside tmux switches" "$OUT" "stub switch-client overwatch-manager"

# ---- logs (events.sh on the ledger id: no transcript by that fake id exists)
reset
run logs 5; eq "logs no transcript rc" "$RC" "1"; eq "logs passes the ledger id" "$OUT" "no transcript found for abcd1234"
live_with_pid 5; agents '[{"name": "overwatch", "sessionId": "eeee5555-0000", "kind": "interactive", "status": "idle", "pid": 5}]'
run logs; has "logs passes the live id" "$OUT" "eeee5555"

# ---- through a symlink, as on PATH
reset; ln -s "$M" "$T/overwatch-manager"
OUT=$("$T/overwatch-manager" status 2>&1); RC=$?
eq "symlink status rc" "$RC" "1"; has "symlink finds common.sh and the ledger" "$OUT" "ledger: overwatch abcd1234"

# ---- smoke against real tmux: throwaway session ow-manager-test only
# ---- start.sh passes the manager's model (settings.json manager_model; OW_MANAGER_MODEL wins) to the stub claude
eq "start.sh resolves the stub claude" "$(command -v claude)" "$T/stub/claude"
argv_of_start() { : > "$STUB_LOG"; bash "$BIN/start.sh" >/dev/null 2>&1; grep '^argv:' "$STUB_LOG" | tr '\n' ' '; }
rm -f "$OW_STATE/settings.json"
eq "start.sh default model" "$(argv_of_start)" "argv:-n argv:overwatch argv:--model argv:claude-opus-5-6 argv:--permission-mode argv:auto argv:--settings argv:{\"preferredNotifChannel\":\"notifications_disabled\"} argv:/overwatch:manage "
echo '{"version": 1, "manager_model": "claude-fable-5-2", "worker_model": "claude-sonnet-5-6"}' > "$OW_STATE/settings.json"
has "start.sh model from settings.json" "$(argv_of_start)" "argv:--model argv:claude-fable-5-2 "
has "start.sh env wins" "$(OW_MANAGER_MODEL=claude-opus-5-6 argv_of_start)" "argv:--model argv:claude-opus-5-6 "
echo '{not json' > "$OW_STATE/settings.json"
has "start.sh unreadable settings: default" "$(argv_of_start)" "argv:--model argv:claude-opus-5-6 "
has "start.sh runs in the workspace" "$(cat "$STUB_LOG")" "cwd:$T"
rm -f "$OW_STATE/settings.json"

REAL_TMUX=$(PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin command -v tmux)
if [ -n "$REAL_TMUX" ] && ! "$REAL_TMUX" has-session -t "=ow-manager-test" 2>/dev/null; then
  S=ow-manager-test
  # created the way cmd_start does it, from a non-TTY capture like the bridge's subprocess.run
  python3 -c 'import subprocess, sys
p = subprocess.run(sys.argv[1:], capture_output=True, text=True, timeout=15)
sys.exit(p.returncode)' "$REAL_TMUX" new-session -d -s "$S" -c "$T" -e "PATH=$PATH" "exec -a claude sleep 120"
  eq "real tmux new-session returns without a TTY" "$?" "0"
  agents '[]'
  OUT=$(OW_TMUX="$REAL_TMUX" OW_MANAGER_TMUX="$S" "$M" status 2>&1); RC=$?
  eq "real tmux degraded rc" "$RC" "2"; has "real tmux session seen" "$OUT" "tmux: $S yes"
  OUT=$(OW_TMUX="$REAL_TMUX" OW_MANAGER_TMUX="$S" "$M" stop 2>&1); RC=$?
  eq "real tmux: no Handoff within the wait, claude keeps running" "$RC" "4"
  OUT=$(OW_TMUX="$REAL_TMUX" OW_MANAGER_TMUX="$S" "$M" stop --force 2>&1); RC=$?
  eq "real tmux stop --force rc" "$RC" "0"
  "$REAL_TMUX" has-session -t "=$S" 2>/dev/null && { bad "real tmux session still there"; "$REAL_TMUX" kill-session -t "=$S"; } || ok
fi
# start and stop against real tmux on ow-lifecycle-test, the start command a claude-named sleep (never start.sh)
if [ -n "$REAL_TMUX" ] && ! "$REAL_TMUX" has-session -t "=ow-lifecycle-test" 2>/dev/null; then
  S=ow-lifecycle-test; agents '[]'
  R() { OUT=$(OW_TMUX="$REAL_TMUX" OW_MANAGER_TMUX="$S" OW_MANAGER_START_CMD="exec -a claude sleep 120" "$M" "$@" 2>&1); RC=$?; }
  R start; eq "real start rc" "$RC" "0"; has "real start msg" "$OUT" "manager started in tmux session $S (exec -a claude sleep 120"
  R status; eq "real: claude in a fresh tmux = booting" "$RC" "2"; has "real booting" "$OUT" "manager: booting"
  R start; eq "real: a second start while booting is refused" "$RC" "3"
  OUT=$(OW_TMUX="$REAL_TMUX" OW_MANAGER_TMUX="$S" OW_MANAGER_BOOT_MAX=0 OW_MANAGER_START_CMD="exec -a claude sleep 120" "$M" start 2>&1); RC=$?
  eq "real: past the boot window an unlisted claude is replaced" "$RC" "0"; has "real replaced" "$OUT" "replacing it"
  R stop --force; eq "real force stop rc" "$RC" "0"
  "$REAL_TMUX" has-session -t "=$S" 2>/dev/null && { bad "real ow-lifecycle-test still there"; "$REAL_TMUX" kill-session -t "=$S"; } || ok
fi
done_
