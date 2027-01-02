#!/bin/bash
# Is a merge live on dev? The manager runs it before it posts a `Done?` queue line: a card goes Done only when the
# running build contains the merge. The deployed sha comes from the newest notify.log line that names the repo after
# LIVE: `LIVE <repo> <sha> ...` (what the redeploy worker writes), also `deploy #N LIVE (jobs 1a2b3c4)` and
# `LIVE: ui 5d6e7f8`; short names come from OW_REPO_ALIASES. A newer line that begins with NOT LIVE, with `<repo> is not
# live`, or with LIVE in any other form is no proof, and neither is a LIVE line that speaks of a failure. One line per
# repository keeps that clear. Then, in the repo's main checkout,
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
# Only a line that begins with a state counts, after its date and "deploy #N". Everything else is talk.
NAME, SHA = r"(?<![\w.-])[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9_])?", r"[0-9a-f]{7,40}\b"
PAIR = NAME + " " + SHA
START = r"(?:- )?(?:\d{4}-\d\d-\d\d )?(?:\d\d:\d\d )*(?:deploy #\d+ )?"
NOT = r"(?:not|no\s+longer|never|isn['’]?t)(?:\s+\w+)?[\s-]+live\b"
LIVE = re.compile(START + r"LIVE(?: |: | \()(" + PAIR + "(?:, " + PAIR + ")*)")
UNCLEAR = re.compile(START + r"(?:LIVE\b|Live:)")
DENIED = re.compile(START + "(?:" + NOT + "|(" + NAME + ")(?: " + SHA + r")?[:,]?\s+(?:(?:is|was|still)\s+)*" + NOT + ")", re.I)
TROUBLE = re.compile(r"\b(?:" + NOT + r"|(?<!\b0 )(?<!\bno )fail\w*|down|unhealthy|crash\w*)\b", re.I)
real = lambda name: ALIAS.get(name, name)
pairs = lambda text: {real(p.split()[0]): p.split()[1] for p in re.findall(PAIR, text)}


def says(line):
    """The live commit of the repo, "no", or None when the line is not about it. What is unclear counts as no."""
    m = LIVE.match(line)
    if m:
        live, rest = pairs(m.group(1)), line[m.end():]
        if repo in live:
            return "no" if TROUBLE.search(rest) else live[repo]
        return "no" if repo in pairs(rest) or TROUBLE.search(rest) and repo in re.findall(NAME, rest) else None
    m = DENIED.match(line)
    if not m and not UNCLEAR.match(line):
        return None
    if m and m.group(1):
        return "no" if real(m.group(1)) == repo else None
    named = pairs(line) or {real(n) for n in re.findall(NAME, re.sub(r"\bdeploy #\d+", "", line))}
    return "no" if repo in named else None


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
