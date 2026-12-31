#!/bin/bash
# Shared settings for the overwatch helper scripts. Source it, do not run it.
# This machine: ~/.config/overwatch/config holds KEY=value lines (`ow init` writes it). It is read, never run, and a
# variable that is already set wins. See reference/settings.md.
OW_CONFIG="${OW_CONFIG:-$HOME/.config/overwatch/config}"
if [ -r "$OW_CONFIG" ]; then
  while IFS='=' read -r _k _v || [ -n "$_k" ]; do
    [[ "$_k" =~ ^OW_[A-Z0-9_]+$ ]] || continue
    _v="${_v%\"}"; _v="${_v#\"}"; _v="${_v/#\~/$HOME}"
    [ -n "${!_k:-}" ] || export "$_k=$_v"
  done < "$OW_CONFIG"
fi
OW_WORKSPACE="${OW_WORKSPACE:-$HOME/code}"
OW_STATE="${OW_STATE:-$OW_WORKSPACE/.claude/overwatch}"
OW_LEDGER="$OW_STATE/ledger.md"
# Defaults come from $OW_STATE/settings.json (written by the overwatch UI Settings page); an explicit
# env var still wins; a missing or unreadable file means the built-in defaults below.
_ow_setting() {
  python3 -I -c 'import json,sys
try:
    v=json.load(open(sys.argv[1])).get(sys.argv[2])
except Exception:
    v=None
print("" if v in (None, 0, "") else v)' "$OW_STATE/settings.json" "$1" 2>/dev/null
}
OW_WORKER_MODEL="${OW_WORKER_MODEL:-$(_ow_setting worker_model)}"; OW_WORKER_MODEL="${OW_WORKER_MODEL:-claude-opus-5-6}"
OW_MANAGER_MODEL="${OW_MANAGER_MODEL:-$(_ow_setting manager_model)}"; OW_MANAGER_MODEL="${OW_MANAGER_MODEL:-claude-opus-5-6}"
OW_MAX_WORKERS="${OW_MAX_WORKERS:-$(_ow_setting max_workers)}"; OW_MAX_WORKERS="${OW_MAX_WORKERS:-8}"
OW_MEM_MIN_GB="${OW_MEM_MIN_GB:-$(_ow_setting mem_min_gb)}"; OW_MEM_MIN_GB="${OW_MEM_MIN_GB:-6}"
# --autocompact <tokens> for the manager (start.sh) and the workers (launch-worker.sh); a missing key, 0 or "" means
# no flag at all (Claude's own default), so a settings.json from before these keys behaves as it always did
OW_MANAGER_COMPACT_TOKENS="${OW_MANAGER_COMPACT_TOKENS:-$(_ow_setting manager_compact_tokens)}"
OW_WORKER_COMPACT_TOKENS="${OW_WORKER_COMPACT_TOKENS:-$(_ow_setting worker_compact_tokens)}"
[[ "$OW_MANAGER_COMPACT_TOKENS" =~ ^[1-9][0-9]*$ ]] || OW_MANAGER_COMPACT_TOKENS=""
[[ "$OW_WORKER_COMPACT_TOKENS" =~ ^[1-9][0-9]*$ ]] || OW_WORKER_COMPACT_TOKENS=""
_ow_l5="$(_ow_setting load5_max)"; [ -z "${OW_LOAD5_MAX:-}" ] && [ -n "$_ow_l5" ] && OW_LOAD5_MAX="$_ow_l5"; export OW_LOAD5_MAX 2>/dev/null || true
OW_PROJECTS_DIR="$HOME/.claude/projects"

# bridge_curl <curl arguments>: a call to the bridge with its token, which stays out of the process list
bridge_curl() { printf 'X-OW-Bridge: %s\n' "$(cat "$OW_STATE/.bridge-token" 2>/dev/null)" | curl -H @- "$@"; }

# agents_json: prints the `claude agents --json` list (a genuinely empty pool prints []) and returns 0; returns 1 and
# prints nothing when the list is unavailable (claude failed, printed nothing, or printed something that is not a JSON
# list). Callers must tell the two apart: capture it (A=$(agents_json) || ...), never read it through a pipe.
# ANTHROPIC_CONFIG_DIR points at an empty dir for this one call only: a short-lived `claude agents` can exit while
# holding ~/.config/anthropic/credentials.lock and orphan it for 60 s, which stalls every session (and the worker
# launched right after). The output is identical and that call never touches the lock. Never export it: launches
# need the real profile. Not CLAUDE_CONFIG_DIR, which moves ~/.claude and the session list with it.
# OW_AGENTS_JSON_FILE: a file that already holds that output (render-ledger.sh reads claude agents once and hands
# the file to capacity.sh; tests use it as a fixture); a missing or unreadable file is a failure too.
agents_json() {
  local out
  if [ -n "${OW_AGENTS_JSON_FILE:-}" ]; then
    out="$(cat "$OW_AGENTS_JSON_FILE" 2>/dev/null)" || return 1
  else
    mkdir -p "$OW_STATE/anthropic-empty" 2>/dev/null
    out="$(ANTHROPIC_CONFIG_DIR="$OW_STATE/anthropic-empty" claude agents --json 2>/dev/null)" || return 1
  fi
  printf '%s' "$out" | python3 -I -c 'import json, sys
try:
    ok = isinstance(json.load(sys.stdin), list)
except ValueError:
    ok = False
sys.exit(0 if ok else 1)' 2>/dev/null || return 1
  printf '%s\n' "$out"
}
