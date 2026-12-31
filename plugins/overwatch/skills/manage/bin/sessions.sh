#!/bin/bash
# One line per live Claude session on this Mac: name, id, kind, status, state, age, cwd, and MANAGER or
# STRAY-FORK (<why>) after the cwd (bin/owsessions.py: the ledger's manager and stray copies of it).
# Read-only.
# Usage: sessions.sh [--json]   (--json: the same rows, oldest first, as a JSON array with age_min and role added)
# Exit 1 with nothing on stdout when the claude agents list is unavailable (never "no live sessions").
set -u
. "$(dirname "$0")/common.sh"
AGENTS=$(agents_json) || { echo "claude agents list unavailable" >&2; exit 1; }
printf '%s\n' "$AGENTS" | python3 -I -c '
import json, os, sys, time
sys.path.insert(0, sys.argv[1])
import owsessions
now = time.time() * 1000
try:
    text = open(sys.argv[2], encoding="utf-8").read()
except OSError:
    text = ""
rows = owsessions.annotate(json.load(sys.stdin), text, owsessions.job_flags(sys.argv[3]))
rows = sorted(rows, key=lambda r: int(r.get("startedAt") or 0))
age = lambda s: int((now - int(s.get("startedAt") or now)) / 60000)
if sys.argv[4:] == ["--json"]:
    print(json.dumps([dict(s, age_min=age(s)) for s in rows]))
    sys.exit(0)
if not rows:
    print("no live sessions")
for s in rows:
    tag = {"manager": " MANAGER", "stray": " STRAY-FORK ({})".format(s.get("stray_reason", ""))}.get(s["role"], "")
    print("{name:<24} {sid:<8} {kind:<11} {status:<5} {state:<5} age={age}m cwd={cwd}{tag}".format(
        name=s.get("name", "?"), sid=s.get("sessionId", "?")[:8], kind=s.get("kind", "?"),
        status=s.get("status", "?"), state=s.get("state", "") or "-", age=age(s), cwd=s.get("cwd", "?"), tag=tag))
' "$(dirname "$0")" "$OW_LEDGER" "${OW_JOBS_DIR:-$HOME/.claude/jobs}" "$@"
