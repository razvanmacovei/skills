#!/bin/bash
# First set-up of a machine: ~/.config/overwatch/config and an empty state folder. Never overwrites a file that exists.
# Usage: init.sh <folder that holds your repositories>
set -eu
W="${1:?usage: ow init <folder that holds your repositories>}"
W="$(cd "$W" 2>/dev/null && pwd)" || { echo "no such folder: $1"; exit 2; }
CFG="${OW_CONFIG:-$HOME/.config/overwatch/config}"
HAS="$(sed -n 's/^OW_WORKSPACE=//p' "$CFG" 2> /dev/null | tail -1 | tr -d '"')"; HAS="${HAS/#\~/$HOME}"
if [ -n "$HAS" ] && [ "$(cd "$HAS" 2> /dev/null && pwd)" != "$W" ]; then
  echo "$CFG already names the workspace $HAS. Nothing was written. To move the pool, change OW_WORKSPACE there, then run ow init $W again"; exit 3
fi
if [ -e "$CFG" ]; then echo "kept $CFG"; else
  mkdir -p "$(dirname "$CFG")"
  cat > "$CFG" <<EOF
# Read by overwatch, never run. Every key: skills/manage/reference/settings.md (\`ow paths\` shows the folder).
OW_WORKSPACE=$W
#OW_GITHUB_ORG=your-account
#OW_REPO_ALIASES=ui=shop-ui,api=shop-api
#OW_TRACKER_URL=https://tracker.example.com/browse/
#OW_TRACKER_PREFIXES=SHOP,OPS
#OW_PROTECTED_BRANCHES=main,master
EOF
  echo "wrote $CFG"
fi
OW_CONFIG="$CFG" OW_WORKSPACE="$W"
export OW_CONFIG OW_WORKSPACE
. "$(dirname "$0")/common.sh"
umask 077
mkdir -p "$OW_STATE/journals" "$OW_STATE/prompts" "$OW_STATE/digest" "$OW_STATE/ledger-archive" "$OW_STATE/secrets" "$OW_STATE/attachments"
new() { if [ -e "$OW_STATE/$1" ]; then cat > /dev/null; echo "kept $OW_STATE/$1"; else cat > "$OW_STATE/$1"; echo "wrote $OW_STATE/$1"; fi; }
# answers, prompts and credentials: never part of a commit, also when the workspace is a repository
[ -e "$OW_STATE/.gitignore" ] || echo '*' > "$OW_STATE/.gitignore"
new projects.md <<'EOF'
# Projects

One row per task, the order is the priority: `- <name> | <goal> | <source> | <tags>`. Tags: `#repo <folder>` (needed to
start a worker, `.` is the workspace), `#size S|M|L`, `#model sonnet`, `#blocked`, `#grant merge-dev`, `#files a.go,b.go`.

## Active

## Parked

## Done
EOF
new decisions.md <<'EOF'
# Decisions

The owner's answers and standing rules, one line each, only added to: `- YYYY-MM-DD | <project or ALL> | <text>`.
A standing right is a line `- YYYY-MM-DD | ALL | GRANT merge-dev: <terms>`; rows carry it with `#grant merge-dev`.

## Answers
EOF
new suggestions.md <<'EOF'
- status
- what needs me
EOF
new redeploy.md <<'EOF'
# How the test environment is deployed

Fill this in before you grant redeploy-dev. The redeploy worker follows it word for word.

- Where the versions stand (repository, file) and who deploys them (pipeline, job):
- How the image of a commit is named, and where it is listed:
- How the pull request is merged:
- How each service says which commit it runs (address, field):
- The pause between two deploys, and what may be run again once when it fails:
EOF
if [ -e "$OW_LEDGER" ]; then echo "kept $OW_LEDGER"; else
  cat > "$OW_LEDGER" <<'EOF'
# Overwatch ledger

## Manager

- session: none yet, the manager writes this line at its start

## Capacity

@capacity@

## Roster

| project | goal | priority | source | status | grants | model | journal |
| --- | --- | --- | --- | --- | --- | --- | --- |

## Live sessions

@live@

## Crons

| job | schedule | what |
| --- | --- | --- |

## Owner locks

| lock | holder | since | until |
| --- | --- | --- | --- |

## Decision queue

## Notify log

## Digest
EOF
  # the two generated blocks start empty; the first pass fills them
  python3 -I - "$(cd "$(dirname "$0")" && pwd)" "$OW_LEDGER" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import ledger
text = open(sys.argv[2], encoding="utf-8").read()
for block, mark in (("capacity", "@capacity@"), ("live-sessions", "@live@")):
    text = text.replace(mark, ledger.begin(block) + "\n" + ledger.end(block))
open(sys.argv[2], "w", encoding="utf-8").write(text)
PY
  echo "wrote $OW_LEDGER"
fi
echo "Next: fill the empty keys in $CFG, then \`ow up\`. In every repository folder start claude once and accept the trust prompt."
