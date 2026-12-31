#!/bin/bash
# Start one background worker session. Prints the session id on success.
# Usage: launch-worker.sh <name> <repo-dir> <prompt-file> [model]
#   name        [a-z0-9-], at most 24 chars, unique among live sessions
#   repo-dir    the directory the worker starts in (a repo's main checkout; the worker
#               creates its own worktree from there per the repo rules)
#   prompt-file the full worker prompt; handed to claude as ONE quoted argument and never re-parsed by a
#               shell, so backticks and $ in it stay literal text
#   model       optional, this launch only (wins over OW_WORKER_MODEL / settings worker_model): an alias
#               opus | sonnet | fable or a claude-* model id, e.g. claude-sonnet-5-6 for a #model sonnet row
# Exit: 0 launched, 1 claude --bg failed, 2 bad arguments or a live session already has the name, 3 refused
# because the claude agents list is unavailable (the duplicate-name check cannot run; retry later).
set -eu
. "$(dirname "$0")/common.sh"
NAME="${1:?usage: launch-worker.sh <name> <repo-dir> <prompt-file> [model]}"
DIR="${2:?repo-dir}"
PROMPT_FILE="${3:?prompt-file}"
MODEL="${4:-$OW_WORKER_MODEL}"

[[ "$NAME" =~ ^[a-z0-9-]{1,24}$ ]] || { echo "bad name: $NAME (use [a-z0-9-], <= 24 chars)"; exit 2; }
if [ -n "${4:-}" ] && ! [[ "$4" =~ ^(opus|sonnet|fable|claude-[a-z0-9.-]+)$ ]]; then
  echo "bad model: $4 (use opus, sonnet, fable or a claude-* model id)"; exit 2
fi
[ -d "$DIR" ] || { echo "no such dir: $DIR"; exit 2; }
[ -f "$PROMPT_FILE" ] || { echo "no such prompt file: $PROMPT_FILE"; exit 2; }
# Absolute before the cd into the repo dir below: a relative path would resolve there and hand claude an empty prompt.
PROMPT_FILE="$(cd "$(dirname "$PROMPT_FILE")" && pwd)/$(basename "$PROMPT_FILE")"
grep -q '[^[:space:]]' "$PROMPT_FILE" || { echo "prompt file is empty: $PROMPT_FILE"; exit 2; }
AGENTS=$(agents_json) || { echo "claude agents list unavailable; refusing to launch $NAME (cannot check for a live duplicate name)"; exit 3; }
if printf '%s\n' "$AGENTS" | python3 -I -c '
import json, sys
sys.exit(0 if any(s.get("name") == sys.argv[1] for s in json.load(sys.stdin)) else 1)' "$NAME"; then
  echo "a live session is already named $NAME"; exit 2
fi

# The worker needs the real profile: the lockless ANTHROPIC_CONFIG_DIR (agents_json, common.sh) must never reach it,
# even when a caller's environment carries it (LESSONS: the credentials lock). It may write the state folder's journals/ only.
unset ANTHROPIC_CONFIG_DIR
# Not under set -e: a failed `claude --bg` must still print its output and exit 1 (an assignment from a failing
# command substitution would end the script with claude's own exit code, which collides with 2 and 3 above).
set +e
# worker_compact_tokens (OW_WORKER_COMPACT_TOKENS wins): --autocompact <tokens>; no flag at all when unset
AC=()
[ -n "$OW_WORKER_COMPACT_TOKENS" ] && AC=(--autocompact "$OW_WORKER_COMPACT_TOKENS")
OUT=$(cd "$DIR" && claude --bg \
  --model "$MODEL" \
  --permission-mode auto \
  ${AC[@]+"${AC[@]}"} \
  --add-dir "$OW_STATE/journals" \
  -n "$NAME" \
  "$(cat "$PROMPT_FILE")" 2>&1)
LRC=$?
set -e
SID=$(echo "$OUT" | sed -n 's/^backgrounded · \([a-z0-9]*\) .*/\1/p' | head -1)
if [ "$LRC" -ne 0 ] || [ -z "$SID" ]; then
  echo "launch failed (claude --bg rc=$LRC):"; echo "$OUT"; exit 1
fi
echo "$SID"
