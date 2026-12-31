#!/bin/bash
# Files two live workers both touch. Each live background worker whose cwd is a worktree under
# <repo>/.claude/worktrees/<name> contributes the files of `git diff --name-only <base>...HEAD` (base origin/dev,
# else origin/main, else origin/master) plus its uncommitted tracked changes, and the `#files a.go,b.go` it declared on its projects.md
# Active row (row -> worker through the ledger Live sessions table). Read-only git, no fetch.
# Usage: overlap.sh                               print `OVERLAP <repo>/<file>: <workerA>, <workerB>` per shared file
#        overlap.sh --repo <dir> --files a,b      spawn-time check of a row's declared files against the live
#                                                 workers in that repo: `OVERLAP <repo>/<file>: <worker>` per hit
# Exit: 0 (pool mode always; --files mode when nothing is shared), 3 --files mode found a shared file, or the claude
# agents list is unavailable, 2 usage.
set -u
. "$(dirname "$0")/common.sh"
CREPO=""; CFILES=""
while [ $# -gt 0 ]; do
  case "$1" in
    --repo) CREPO="${2:-}"; shift ;;
    --files) CFILES="${2:-}"; shift ;;
    *) echo "usage: overlap.sh [--repo <dir> --files a,b]" >&2; exit 2 ;;
  esac
  shift
done
if [ -n "$CREPO$CFILES" ] && { [ -z "$CREPO" ] || [ -z "$CFILES" ]; }; then
  echo "usage: overlap.sh [--repo <dir> --files a,b]" >&2; exit 2
fi
AGENTS=$(agents_json) || { echo "claude agents list unavailable; overlap not checked"; exit 3; }
TMP=$(mktemp "${TMPDIR:-/tmp}/ow-overlap.XXXXXX"); trap 'rm -f "$TMP"' EXIT
printf '%s\n' "$AGENTS" > "$TMP"
OW_STATE="$OW_STATE" OW_AGENTS_FILE="$TMP" OW_CHECK_REPO="$CREPO" OW_CHECK_FILES="$CFILES" python3 -I - <<'PY'
import json, os, re, subprocess, sys

state = os.environ["OW_STATE"]
ENDED = ("stopped", "finished", "done", "failed", "killed", "dead")
agents = json.load(open(os.environ["OW_AGENTS_FILE"]))
live = [s for s in agents if isinstance(s, dict) and s.get("status") and (s.get("state") or "") not in ENDED
        and s.get("kind") == "background"]


def read(name):
    try:
        return open(os.path.join(state, name), encoding="utf-8").read()
    except OSError:
        return ""


def git(wt, *args):
    try:
        r = subprocess.run(["git", "-C", wt] + list(args), capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


touched = {}  # (repo dir, file) -> set of worker names


def add(repo, f, who):
    touched.setdefault((repo.rstrip("/"), f), set()).add(who)


wt_of = {}
for s in live:
    cwd = s.get("cwd") or ""
    if "/.claude/worktrees/" not in cwd:
        continue
    repo, rest = cwd.split("/.claude/worktrees/", 1)
    wt = os.path.join(repo, ".claude", "worktrees", rest.split("/", 1)[0])
    wt_of[s.get("name") or ""] = repo
    base = next((b for b in ("origin/dev", "origin/main", "origin/master") if git(wt, "rev-parse", "--verify", "-q", b) is not None), None)
    files = set()
    if base:
        files |= set((git(wt, "diff", "--name-only", base + "...HEAD") or "").split())
    files |= set((git(wt, "diff", "--name-only", "HEAD") or "").split())
    for f in files:
        add(repo, f, s.get("name") or "?")

# declared #files of Active rows whose worker is live (ledger Live sessions: project column -> name column)
ledger = read("ledger.md")
live_names = {s.get("name") for s in live}
row_worker = {}
header = None
for l in ledger.split("\n## Live sessions", 1)[1].split("\n## ", 1)[0].split("\n") if "\n## Live sessions" in ledger else []:
    if not l.startswith("|"):
        continue
    c = [x.strip() for x in l.strip().strip("|").split("|")]
    if header is None:
        header = c
        continue
    if all(set(x) <= set("-: ") for x in c):
        continue
    row = dict(zip(header, c))
    if row.get("name") in live_names and row.get("project"):
        row_worker[row["project"].lower()] = row["name"]
projects = read("projects.md")
active = projects.split("\n## Active", 1)[1].split("\n## ", 1)[0] if "\n## Active" in projects else ""
for l in active.split("\n"):
    if not l.startswith("- "):
        continue
    parts = [p.strip() for p in l[2:].split(" | ")]
    who = row_worker.get(parts[0].lower())
    fm = re.search(r"#files (\S+)", l)
    if who and fm and who in wt_of:
        for f in fm.group(1).split(","):
            if f:
                add(wt_of[who], f, who)

crepo, cfiles = os.environ["OW_CHECK_REPO"].rstrip("/"), os.environ["OW_CHECK_FILES"]
if crepo:
    hits = 0
    for f in [x for x in cfiles.split(",") if x]:
        who = touched.get((crepo, f))
        if who:
            hits += 1
            print("OVERLAP {}/{}: {}".format(os.path.basename(crepo), f, ", ".join(sorted(who))))
    sys.exit(3 if hits else 0)
for (repo, f), who in sorted(touched.items()):
    if len(who) > 1:
        print("OVERLAP {}/{}: {}".format(os.path.basename(repo), f, ", ".join(sorted(who))))
PY
