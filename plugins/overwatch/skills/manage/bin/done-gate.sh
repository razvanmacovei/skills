#!/bin/bash
# Is a merge live on dev? The manager runs it before it posts a `Done?` queue line: a card goes Done only when the
# running build contains the merge. The deployed sha comes from the newest notify.log line that names the repo after
# LIVE: `LIVE <repo> <sha> ...` (what the redeploy worker writes), also `deploy #N LIVE (jobs 1a2b3c4)` and
# `LIVE: ui 5d6e7f8`; short names come from OW_REPO_ALIASES. Nothing else may stand on
# the line. A newer line that begins with LIVE, NOT LIVE or `<repo> is not live` and names the repo in any other form is
# a no, and is printed as the reason: one clean line repairs it. Then, in the repo's main checkout,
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
# No word is interpreted. A line that begins with a state and names the repo decides: it is proof when the whole line has
# a documented form, and a no otherwise. Lines that do not begin with a state are talk.
NAMES = [repo] + [short for short, name in ALIAS.items() if name == repo]
OURS = r"(?<![\w.-])(?:" + "|".join(map(re.escape, NAMES)) + r")(?!\w|[.-]\w)"
SHA = r"[0-9a-f]{7,40}"
PAIRS = r"([\w.-]+ " + SHA + r"(?:, [\w.-]+ " + SHA + ")*)"
START = r"(?:- )?(?:\d{4}-\d\d-\d\d )?(?:\d\d:\d\d )*(?:deploy #\d+ )?"
NOT = r"(?:not|no\s+longer|never|isn['’]?t)(?:\s+\w+)?[\s-]+live\b"
STATE = re.compile(START + r"(?:LIVE\b|Live:|(?i:" + NOT + ")|" + OURS + "(?: " + SHA + r")?[:,]?\s+(?:(?:is|was|still)\s+)*(?i:" + NOT + "))")
PROOF = re.compile(START + r"LIVE(?::? " + PAIRS + r"(?: deploy #\d+)?(?: \(rollback\))?\.?| \(" + PAIRS + r"\)\.?)")


def says(line):
    """The live commit of the repo, "no", or None when the line is not about it."""
    m = PROOF.fullmatch(line)
    if m:
        found = [p.split() for p in (m.group(1) or m.group(2)).split(", ")]
        ours = {sha for name, sha in found if name in NAMES}
        return None if not ours else ours.pop() if len(ours) == 1 else "no"
    # without the number of the deploy: "deploy" may be the short name of a repository
    return "no" if STATE.match(line) and re.search(OURS, re.sub(r"\bdeploy #\d+", "", line)) else None


for line in reversed(lines):
    sha = says(line.strip())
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
