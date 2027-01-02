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
PAIR = r"[a-z][a-z0-9-]* [0-9a-f]{7,40}\b"
# the documented forms; what stands between LIVE and the commit is not guessed at
LIVE = re.compile(r"(?:- )?[\d: -]*(?:deploy #\d+ )?LIVE(?: |: | \()(" + PAIR + "(?:, " + PAIR + ")*)")
DENIED = re.compile(r"\b(?:(?:not|no longer|never|isn['’]?t)(?:\s+\w+)?[\s-]+live|fail\w*|down|unhealthy|crash\w*)\b", re.I)
real = lambda name: ALIAS.get(name, name)
pairs = lambda text: {real(p.split()[0]): p.split()[1] for p in re.findall(r"(?<![\w-])" + PAIR, text)}
words = lambda text: re.findall(r"(?<![\w-])[a-z][a-z0-9-]*(?![\w-])", text)


def other(word):
    """Is this another repository, so that the denial beside it is not about ours?"""
    return real(word) != repo and (word in ALIAS or os.path.isdir(os.path.join(os.environ["OW_WORKSPACE"], word)))


def says(line):
    """The live commit of the repo, "no", or None when the line is not about it. What is unclear counts as no."""
    line = re.sub(r"\bdeploy #\d+(?!\d| LIVE)", "", line)
    m = LIVE.match(line)
    live = pairs(m.group(1)) if m else {}
    if repo in live:
        rest = line[m.end():]
        for d in DENIED.finditer(rest):
            before = re.search(r"([a-z][a-z0-9-]*)(?: [0-9a-f]{7,40})?[\s:,]+(?:(?:is|was|still) +)*$", rest[:d.start()])
            after = re.match(r"[\s:,]*([a-z][a-z0-9-]*)", rest[d.end():])
            if not (before and other(before.group(1)) or after and other(after.group(1))):
                return "no"
        return live[repo]
    if not (re.search(r"\b(?:LIVE|Live)\b", line) or DENIED.search(line) and re.search(r"\blive\b", line, re.I)):
        return None
    # a short name such as "ui" is also a plain word: in a report about another repository it needs a commit beside it
    named = set(pairs(line)) | set(words(line) if m else map(real, words(line)))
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
