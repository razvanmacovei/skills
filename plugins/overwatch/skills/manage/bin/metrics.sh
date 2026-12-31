#!/bin/bash
# One fact line per retired worker, appended to $OW_STATE/metrics.jsonl (propose.sh reads it). Nothing new for the
# manager to do: retire.sh calls it after the journal check. Everything comes from files that already exist:
#   notify.log   spawned_at + model ("spawned <name> on <row> (<model>, repo <dir>)"), retired_at ("retired worker
#                <name>", else now), pr_ready_at / merged_at (the first later line naming the row or its card key with
#                PR-READY / merged), parked (the same with PARKED)
#   projects.md  the row's section (Done / Parked) and its #size tag
#   transcript   ~/.claude/projects/*/<session id>*.jsonl: only the usage fields of assistant records, each message id
#                counted once (input, output, cache read, cache write)
# outcome: done (row under Done, or merged) | parked | retired-with-pr | retired-no-pr
# Usage: metrics.sh <worker name> [<session id or 8-hex prefix>] [--print]   (--print: print the line, append nothing)
# Env: OW_NOW (YYYY-MM-DD HH:MM, tests), OW_METRICS_PROJECTS_DIR (transcripts folder, tests).
# Exit: 0 (also when facts are missing: absent fields are null), 2 usage.
set -u
. "$(dirname "$0")/common.sh"
BIN="$(cd "$(dirname "$0")" && pwd)"
NAME="${1:-}"; SID="${2:-}"; PRINT=0
[ "${3:-}" = "--print" ] || [ "$SID" = "--print" ] && PRINT=1
[ "$SID" = "--print" ] && SID=""
[[ "$NAME" =~ ^[a-z0-9-]{1,40}$ ]] || { echo "usage: metrics.sh <worker name> [<session id>] [--print]" >&2; exit 2; }
OW_BIN="$BIN" OW_STATE="$OW_STATE" OW_NAME="$NAME" OW_SID="$SID" OW_PRINT="$PRINT" \
  OW_TRANSCRIPTS="${OW_METRICS_PROJECTS_DIR:-$OW_PROJECTS_DIR}" python3 -I - <<'PY'
import datetime, glob, json, os, re, sys

state, name, sid = os.environ["OW_STATE"], os.environ["OW_NAME"], os.environ["OW_SID"]
fixed = os.environ.get("OW_NOW")
now = datetime.datetime.strptime(fixed, "%Y-%m-%d %H:%M") if fixed else datetime.datetime.now()
STAMP = re.compile(r"^- (\d{4}-\d{2}-\d{2} \d{2}:\d{2}) (.*)$")


def read(p):
    try:
        return open(p, encoding="utf-8", errors="replace").read()
    except OSError:
        return ""


log = [(m.group(1), m.group(2)) for m in (STAMP.match(l) for l in read(os.path.join(state, "notify.log")).split("\n")) if m]
spawn = [(t, x) for t, x in log if x.startswith("spawned {} on ".format(name))]
spawned_at, project, model, repo = None, "", "", ""
if spawn:
    spawned_at, text = spawn[-1]
    m = re.match(r"spawned \S+ on (.+) \(([^,()]+), repo ([^)]+)\)$", text)
    if m:
        project, model, repo = m.group(1).strip(), m.group(2).strip(), m.group(3).strip()
retired = [t for t, x in log if x.startswith("retired worker {} ".format(name)) and (not spawned_at or t >= spawned_at)]
retired_at = retired[-1] if retired else now.strftime("%Y-%m-%d %H:%M")
key = re.search(r"\b[A-Z][A-Z0-9]+-\d+\b", project)
names = [n for n in (project.lower(), key.group(0).lower() if key else "") if n]


def first(word):
    for t, x in log:
        if spawned_at and t < spawned_at:
            continue
        low = x.lower()
        if word.lower() in low and any(n in low for n in names):
            return t
    return None


pr_ready_at, merged_at, parked_at = first("PR-READY"), first("merged"), first("PARKED")
# the row: its section and #size
section, size = "", None
for line in read(os.path.join(state, "projects.md")).split("\n"):
    if line.startswith("## "):
        section = line[3:].strip().lower()
    elif line.startswith("- ") and project and project.lower() in line.lower():
        sz = re.search(r"#size ([SMLsml])\b", line)
        size = sz.group(1).upper() if sz else size
        row_section = section
        break
else:
    row_section = ""
# tokens from the transcript's usage records, one count per message id
tokens = {"tokens_in": 0, "tokens_out": 0, "tokens_cached": 0, "tokens_cache_write": 0}
found = sorted(glob.glob(os.path.join(os.environ["OW_TRANSCRIPTS"], "*", sid + "*.jsonl"))) if re.fullmatch(r"[0-9a-f-]{8,36}", sid) else []
seen = set()
for path in found[:1]:
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if '"usage"' not in line:
                continue
            try:
                msg = json.loads(line).get("message") or {}
            except ValueError:
                continue
            u = msg.get("usage") if isinstance(msg, dict) else None
            if not isinstance(u, dict) or msg.get("id") in seen:
                continue
            seen.add(msg.get("id"))
            tokens["tokens_in"] += int(u.get("input_tokens") or 0)
            tokens["tokens_out"] += int(u.get("output_tokens") or 0)
            tokens["tokens_cached"] += int(u.get("cache_read_input_tokens") or 0)
            tokens["tokens_cache_write"] += int(u.get("cache_creation_input_tokens") or 0)
if row_section.startswith("done") or merged_at:
    outcome = "done"
elif row_section.startswith("parked") or parked_at:
    outcome = "parked"
else:
    outcome = "retired-with-pr" if pr_ready_at else "retired-no-pr"
minutes = None
if spawned_at:
    minutes = int((datetime.datetime.strptime(retired_at, "%Y-%m-%d %H:%M")
                   - datetime.datetime.strptime(spawned_at, "%Y-%m-%d %H:%M")).total_seconds() // 60)
rec = dict({"name": name, "session": sid or None, "project": project or None, "repo": repo or None,
            "model": model or None, "size": size, "spawned_at": spawned_at, "retired_at": retired_at,
            "minutes": minutes, "pr_ready_at": pr_ready_at, "merged_at": merged_at, "outcome": outcome,
            "transcript": bool(found)}, **tokens)
line = json.dumps(rec, sort_keys=True)
if os.environ["OW_PRINT"] == "1":
    print(line)
    sys.exit(0)
sys.path.insert(0, os.environ["OW_BIN"])
import statefile  # noqa: E402  the lock sweep.sh takes when it archives old months
path = os.path.join(state, "metrics.jsonl")
with statefile.FileLock(path, 10):
    with open(path, "a", encoding="utf-8") as f:
        f.write(line + "\n")
print("metrics: " + line)
PY
