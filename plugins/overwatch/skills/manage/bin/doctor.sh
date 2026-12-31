#!/bin/bash
# Is overwatch set up on this machine? Reads, changes nothing. One line per point:
#   ok    fine
#   FIX   the pool does not work before this is done; the line says what to do
#   note  works without it, but something is weaker
# Without a config the pool is not in use: then only what the rules, workflows and skills need is checked.
# Usage: ow doctor          Exit: 0 nothing to fix, 1 at least one FIX line
set -u
BIN="$(cd "$(dirname "$0")" && pwd)"
. "$BIN/common.sh"
FIXES=0
ok()   { echo "ok    $1"; }
fix()  { echo "FIX   $1"; FIXES=$((FIXES + 1)); }
note() { echo "note  $1"; }
have() { command -v "$1" > /dev/null 2>&1; }

# what every part needs
if have python3 && python3 -I -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2> /dev/null; then ok "python3"
else fix "python3, version 3.9 or newer, is missing: without it no rule arrives"; fi
for tool in claude git; do have "$tool" && ok "$tool" || fix "$tool is missing"; done
have playwright-cli && ok "playwright-cli" || note "playwright-cli is missing: screens are judged with whatever browser tool is there (npm install -g @playwright/cli)"
if [ ! -r "$OW_CONFIG" ]; then
  note "the pool is not set up. Rules, workflows and skills work without it. Wanted? ow init <folder with your repositories>"
  if [ "$FIXES" -eq 0 ]; then echo "doctor: ready, without the pool"; exit 0; else echo "doctor: $FIXES to fix"; exit 1; fi
fi

# the pool
if [ "$(uname -s)" = Darwin ]; then ok "macOS"; else fix "the pool runs on macOS only"; fi
for tool in tmux zsh; do have "$tool" && ok "$tool" || fix "$tool is missing: install it, then run ow doctor again"; done
if ! have gh; then note "gh is missing: no pull requests from workers, no states in the console"
elif gh auth status > /dev/null 2>&1; then ok "gh, logged in"
else note "gh is not logged in: the owner runs gh auth login"; fi
[ -x "$HOME/.local/bin/ow" ] && ok "ow in every terminal" || note "ow works only inside Claude Code: ow link puts it into every terminal"

# the settings of this machine
ok "config: $OW_CONFIG"
if [ -d "$OW_WORKSPACE" ]; then ok "workspace: $OW_WORKSPACE"; else fix "the workspace $OW_WORKSPACE does not exist: correct OW_WORKSPACE in $OW_CONFIG"; fi
[ -f "$OW_LEDGER" ] && ok "state folder: $OW_STATE" || fix "no state folder at $OW_STATE: ow init $OW_WORKSPACE"
[ -n "${OW_GITHUB_ORG:-}" ] || note "OW_GITHUB_ORG is not set: links to pull requests lead nowhere"

# Claude Code: trust and permissions
FOLDERS=("$OW_WORKSPACE")
if [ -f "$OW_STATE/projects.md" ]; then
  while IFS= read -r repo; do
    [ "$repo" = . ] || FOLDERS+=("$OW_WORKSPACE/$repo")
  done < <(sed -n '/^## Active/,/^## Parked/p' "$OW_STATE/projects.md" | grep -o '#repo [^ |]*' | cut -d' ' -f2 | sort -u)
fi
for folder in "${FOLDERS[@]}"; do
  if [ ! -d "$folder" ]; then [ "$folder" = "$OW_WORKSPACE" ] || fix "an active row names $folder, which does not exist"
  elif "$BIN/trust-check.sh" "$folder" > /dev/null; then ok "trusted: $folder"
  else fix "not trusted: $folder. The owner starts claude there once and accepts"; fi
done
MODE="$(python3 -I -c 'import json, os
print((json.load(open(os.path.expanduser("~/.claude/settings.json"))).get("permissions") or {}).get("defaultMode") or "")' 2> /dev/null)"
[ "$MODE" = auto ] && ok "auto mode is the default" || note "auto mode is not the default in ~/.claude/settings.json: the pool asks for it itself, your own sessions do not"

# what runs
port() { # name, port, address that proves it is ours
  if curl -fsS -m 3 "$3" > /dev/null 2>&1; then ok "$1: up on port $2"
  elif have lsof && lsof -nP -iTCP:"$2" -sTCP:LISTEN > /dev/null 2>&1; then fix "port $2 of the $1 is taken by another program: set $4 in $OW_CONFIG"
  else note "$1: not running, ow up starts it"; fi
}
UI_PORT="${OW_UI_PORT:-7316}"; BRIDGE_PORT="${OW_BRIDGE_PORT:-7317}"
port bridge "$BRIDGE_PORT" "http://127.0.0.1:$BRIDGE_PORT/health" OW_BRIDGE_PORT
port console "$UI_PORT" "http://127.0.0.1:$UI_PORT/static/style.css" OW_UI_PORT

if [ "$FIXES" -eq 0 ]; then echo "doctor: ready"; else echo "doctor: $FIXES to fix"; exit 1; fi
