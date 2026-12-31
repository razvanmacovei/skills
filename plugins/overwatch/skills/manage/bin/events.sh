#!/bin/bash
# Tail of a session transcript: last N tool uses, truncated results and text, plus the
# last-activity time. Read-only.
# Usage: events.sh <session-name|session-id-prefix> [N=12]
set -u
. "$(dirname "$0")/common.sh"
KEY="${1:?usage: events.sh <name|id-prefix> [N]}"
N="${2:-12}"

# The agents list unavailable: warn and fall back to the transcript lookup by id prefix below.
AGENTS=$(agents_json) || { echo "claude agents list unavailable; looking up transcripts by id prefix only" >&2; AGENTS='[]'; }
MATCH=$(printf '%s\n' "$AGENTS" | python3 -I -c '
import json, sys
key = sys.argv[1]
for s in json.load(sys.stdin):
    if s.get("name") == key or s.get("sessionId", "").startswith(key):
        print(s["sessionId"], s.get("cwd", ""))
        break' "$KEY")
if [ -z "$MATCH" ]; then
  # Not live any more: fall back to any transcript whose id starts with the key.
  FILE=$(ls -t "$OW_PROJECTS_DIR"/*/"$KEY"*.jsonl 2>/dev/null | head -1)
else
  read -r SID CWD <<< "$MATCH"
  # the transcript folder is the cwd with every non-alphanumeric character turned into "-" (so the dot in a user name
  # too), the same rule ledger.py uses; a miss falls back to the glob below
  SLUG=$(echo "$CWD" | sed 's#[^A-Za-z0-9]#-#g')
  FILE="$OW_PROJECTS_DIR/$SLUG/$SID.jsonl"
  [ -f "$FILE" ] || FILE=$(ls -t "$OW_PROJECTS_DIR"/*/"$SID".jsonl 2>/dev/null | head -1)
fi
if [ -z "${FILE:-}" ] || [ ! -f "$FILE" ]; then
  echo "no transcript found for $KEY"; exit 1
fi

echo "transcript=$FILE"
echo "last_activity=$(date -r "$FILE" '+%Y-%m-%d %H:%M:%S')"
python3 -I - "$FILE" "$N" <<'PY'
import json, os, sys
path, n = sys.argv[1], int(sys.argv[2])
out = []
def clip(s, k=220):
    s = s.replace("\n", " ")
    return s if len(s) <= k else s[:k] + "..."
# Only the tail is read (transcripts reach 70 MB; the manager asks for the last few rows every pass): 1 MB, then
# 4x more until there are enough rows or the whole file is in.
size = os.path.getsize(path)
span = min(size, 1 << 20)
while True:
    with open(path, "rb") as fh:
        fh.seek(size - span)
        raw = fh.read(span)
    lines = raw.decode("utf-8", "replace").split("\n")
    if span < size:
        lines = lines[1:]
    break_out = span >= size
    out = []
    for line in lines:
        try:
            d = json.loads(line)
        except ValueError:
            continue
        kind = d.get("type", "?")
        c = d.get("message", {}).get("content")
        if isinstance(c, str):
            if kind == "user" and not c.startswith("<"):
                out.append("USER      " + clip(c))
            continue
        if not isinstance(c, list):
            continue
        for b in c:
            t = b.get("type")
            if t == "tool_use":
                out.append("TOOL_USE  {} {}".format(b.get("name"), clip(json.dumps(b.get("input", {})), 160)))
            elif t == "tool_result":
                s = b.get("content")
                s = s if isinstance(s, str) else json.dumps(s)
                out.append("RESULT    " + clip(s))
            elif t == "text" and kind == "assistant":
                out.append("ASSISTANT " + clip(b.get("text", "")))
    if len(out) >= n or break_out:
        break
    span = min(size, span * 4)
for row in out[-n:]:
    print(row)
PY
