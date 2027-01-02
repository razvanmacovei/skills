#!/bin/bash
# Is a merge live on dev? The manager runs it before it posts a `Done?` queue line: a card goes Done only when the
# running build contains the merge. The deployed sha comes from the newest notify.log line that names the repo after
# LIVE: `LIVE <repo> <sha> ...` (what the redeploy worker writes), also `deploy #N LIVE (jobs 1a2b3c4)` and
# `LIVE: ui 5d6e7f8`; short names come from OW_REPO_ALIASES. A newer line that says NOT LIVE, or says LIVE in any
# other form, is no proof. Then, in the repo's main checkout,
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
LIVE=$(OW_REPO="$REPO" OW_WORKSPACE="$OW_WORKSPACE" python3 -I - "$OW_STATE/notify.log" <<'PY'
import os, re, sys

ALIAS = dict(p.split("=", 1) for p in os.environ.get("OW_REPO_ALIASES", "").replace(" ", "").split(",") if "=" in p)
repo = os.environ["OW_REPO"]
try:
    lines = open(sys.argv[1], encoding="utf-8", errors="replace").read().split("\n")
except OSError:
    lines = []
NAME, SHA = r"([a-z][a-z0-9-]*)", r"([0-9a-f]{7,40})\b"
NEG = re.compile(r"\b(?:not(?:\s+yet)?|no\s+longer|never|isn['’]?t)[\s-]+live\b(?:\s+yet)?", re.I)
POS = re.compile(r"(?:- )?[\d: -]*(?:deploy #\d+ )?LIVE\b")
real = lambda name: ALIAS.get(name, name)
pairs = lambda text: [(real(n), sha) for n, sha in re.findall(NAME + " " + SHA, text)]
known = lambda name: real(name) == repo or name in ALIAS or os.path.isdir(os.path.join(os.environ["OW_WORKSPACE"], name))


def says(line):
    """The live commit of the repo, "no", or None when the line is not about it. What is unclear counts as no."""
    denied, first = set(), None
    for m in NEG.finditer(line):
        first = m.start() if first is None else first
        after = re.split(r"\blive\b", line[m.end():], flags=re.I)[0]
        who = {name for name, _ in pairs(after)}
        near = re.search(NAME + r"(?: [0-9a-f]{7,40})?[\s:,]+(?:(?:is|was|still) +)*$", line[:m.start()])
        if near and known(near.group(1)):
            who.add(real(near.group(1)))
        near = re.match(r"[\s:,]*" + NAME, after)
        if near and known(near.group(1)):
            who.add(real(near.group(1)))
        denied |= who or {real(n) for n in re.findall(NAME, line)}
    if repo in denied:
        return "no"
    m = POS.match(line)
    for name, sha in pairs(line[m.end():first]) if m else []:
        if name == repo:
            return sha
    return "no" if re.search(r"\bLIVE\b", line) and repo in dict(pairs(line)) else None


for line in reversed(lines):
    sha = says(line)
    if sha:
        print(sha, line.strip()[:200], sep="\t")
        break
PY
)
if [ -z "$LIVE" ]; then echo "NOT-LIVE $REPO $SHA: no LIVE line for $REPO in notify.log"; exit 3; fi
LSHA="${LIVE%%$'\t'*}"; LLINE="${LIVE#*$'\t'}"
if [ "$LSHA" = no ]; then echo "NOT-LIVE $REPO $SHA: the newest line does not say that it is live ($LLINE)"; exit 3; fi
[ "${OW_DONE_GATE_NO_FETCH:-}" = 1 ] || git -C "$DIR" fetch --quiet origin 2>/dev/null || echo "warning: git fetch failed in $DIR; using the local objects"
for s in "$SHA" "$LSHA"; do
  git -C "$DIR" cat-file -e "$s^{commit}" 2>/dev/null || { echo "NOT-LIVE $REPO $SHA: commit $s not found in $DIR"; exit 3; }
done
if git -C "$DIR" merge-base --is-ancestor "$SHA" "$LSHA"; then
  echo "LIVE-OK $REPO $SHA is in the live $LSHA ($LLINE)"; exit 0
fi
echo "NOT-LIVE $REPO $SHA: not an ancestor of the live $LSHA ($LLINE)"; exit 3
