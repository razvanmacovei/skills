#!/bin/bash
# Is a merge live on dev? The manager runs it before it posts a `Done?` queue line: a card goes Done only when the
# running build contains the merge. The deployed sha comes from the newest notify.log line that names the repo after
# LIVE: `LIVE <repo> <sha> ...` (what the redeploy worker writes), also `deploy #N LIVE (jobs 1a2b3c4)` and
# `LIVE: ui 5d6e7f8`; short names come from OW_REPO_ALIASES. Then, in the repo's main checkout,
# read-only git: fetch, and `git merge-base --is-ancestor <merge-sha> <live-sha>`.
# Usage: done-gate.sh <repo> <merge-sha>        (<repo>: folder under the workspace, e.g. shop-jobs)
# Exit: 0 live (prints `LIVE-OK ...`), 3 not live yet or unknown (prints `NOT-LIVE ...` with the reason), 2 usage.
# Env: OW_DONE_GATE_NO_FETCH=1 (tests, or offline).
set -u
. "$(dirname "$0")/common.sh"
REPO="${1:-}"; SHA="${2:-}"
if [ -z "$REPO" ] || ! [[ "$SHA" =~ ^[0-9a-f]{7,40}$ ]]; then
  echo "usage: done-gate.sh <repo> <merge-sha (7-40 hex)>" >&2; exit 2
fi
DIR="$OW_WORKSPACE/$REPO"
[ -d "$DIR/.git" ] || [ -f "$DIR/.git" ] || { echo "NOT-LIVE $REPO $SHA: no git checkout at $DIR"; exit 3; }
LIVE=$(OW_REPO="$REPO" python3 -I - "$OW_STATE/notify.log" <<'PY'
import os, re, sys

ALIAS = dict(p.split("=", 1) for p in os.environ.get("OW_REPO_ALIASES", "").replace(" ", "").split(",") if "=" in p)
repo = os.environ["OW_REPO"]
try:
    lines = open(sys.argv[1], encoding="utf-8", errors="replace").read().split("\n")
except OSError:
    lines = []
for line in reversed(lines):
    no = re.search(r"\bnot[ -](?:yet )?live\b:?(.*)$", line, re.I)
    m = no or re.search(r"\bLIVE\b:?(.*)$", line)
    if not m:
        continue
    for name, sha in re.findall(r"([a-z][a-z0-9-]*) ([0-9a-f]{7,40})\b", m.group(1)):
        if ALIAS.get(name, name) == repo:
            print("no" if no else sha, line.strip()[:200], sep="\t")
            sys.exit(0)
PY
)
if [ -z "$LIVE" ]; then echo "NOT-LIVE $REPO $SHA: no LIVE line for $REPO in notify.log"; exit 3; fi
LSHA="${LIVE%%$'\t'*}"; LLINE="${LIVE#*$'\t'}"
if [ "$LSHA" = no ]; then echo "NOT-LIVE $REPO $SHA: the newest line says so ($LLINE)"; exit 3; fi
[ "${OW_DONE_GATE_NO_FETCH:-}" = 1 ] || git -C "$DIR" fetch --quiet origin 2>/dev/null || echo "warning: git fetch failed in $DIR; using the local objects"
for s in "$SHA" "$LSHA"; do
  git -C "$DIR" cat-file -e "$s^{commit}" 2>/dev/null || { echo "NOT-LIVE $REPO $SHA: commit $s not found in $DIR"; exit 3; }
done
if git -C "$DIR" merge-base --is-ancestor "$SHA" "$LSHA"; then
  echo "LIVE-OK $REPO $SHA is in the live $LSHA ($LLINE)"; exit 0
fi
echo "NOT-LIVE $REPO $SHA: not an ancestor of the live $LSHA ($LLINE)"; exit 3
