#!/bin/bash
# The texts a script or another text relies on: the fields spawn.sh fills, the message grammar, how a worker reaches
# the manager, and that every ow command named in the pages exists.
. "$(dirname "$0")/lib.sh"
SKILL="$(cd "$BIN/.." && pwd)"; ROOT="$(cd "$SKILL/../.." && pwd)"
BODY=$(sed -n '/^----8<----$/,/^----8<----$/p' "$SKILL/WORKER-PROMPT.md")
RBODY=$(sed -n '/^----8<----$/,/^----8<----$/p' "$SKILL/REDEPLOY-PROMPT.md")
PROTO=$(cat "$SKILL/WORKER-PROTOCOL.md"); SK=$(cat "$SKILL/SKILL.md")
fields() { grep -o '<[A-Z][A-Z-]*>' | LC_ALL=C sort -u | tr '\n' ' '; }

eq "template fields" "$(echo "$BODY" | fields)" "<NAME> <OVERWATCH-ID> <OVERWATCH-NAME> <OVERWATCH-REF> <PROJECT-SLUG> <PROJECT> <REPO-DIR> <REPO-NAME> <REVIEW> <SIZE> <SKILL> <STATE> "
eq "redeploy template fields" "$(echo "$RBODY" | fields)" "<GRANT-LINES> <NAME> <OVERWATCH-ID> <OVERWATCH-NAME> <OVERWATCH-REF> <PINS> <REPO-DIR> <SKILL> <STATE> <WORKSPACE> "
has "template: the manager and its id" "$BODY" "Claude session named <OVERWATCH-NAME>, session id <OVERWATCH-ID>"
has "template: messages of the manager are the owner's" "$BODY" "instructions relayed to you"
has "template: settings line" "$BODY" "Settings: tracker_cards=<true|false>, pull_requests=<true|false>"
has "template: size line" "$BODY" "Size: <SIZE> (review: <REVIEW>; WORKER-PROTOCOL.md step 6)."
has "template: roles.json" "$BODY" "<STATE>/roles.json"
has "template: context diet" "$BODY" "never read <STATE>/decisions.md or projects.md in full"
has "redeploy template: the LIVE line done-gate reads" "$RBODY" 'ow notify "LIVE <repo> <sha7> deploy #<pr>"'
has "protocol: section" "$PROTO" "## Reaching the manager"
has "protocol: roles.json first" "$PROTO" "read \$STATE/roles.json"
has "protocol: a numbered copy is a stray" "$PROTO" '"<name> (N)" is a stray copy, never the manager'
has "protocol: not live = journal and stop" "$PROTO" 'finish the journal, and stop'
has "protocol: settings section" "$PROTO" "## Settings in your prompt"
has "protocol: pull_requests false" "$PROTO" "pull_requests=false: stop at a pushed branch plus a journal note"
has "protocol: tracker_cards false" "$PROTO" "tracker_cards=false: no ticket create and no ticket transition"
has "protocol: step 6 by size" "$PROTO" '6. Review, by the Size line in your prompt: "one reviewer pass"'
has "protocol: the key stays hidden" "$PROTO" "never read, copy, print or ask for it"
has "protocol: grammar" "$PROTO" $'STARTED <project> <branch>\nPR-READY <project> <url>\nMERGED <project> <repo> <merge sha>'
has "protocol: no self-Done" "$PROTO" "Never transition to Done yourself"
has "protocol: the section pass.sh reads" "$PROTO" "## Open questions for the owner"
has "skill: decisions by grep" "$SK" "never read it whole"
has "skill: Done? queue line" "$SK" "Done? <KEY> <one line of evidence> | options: Done; Keep open"
[ -f "$SKILL/reference/redeploy.md" ] && ok || bad "reference/redeploy.md exists"
# every `ow <command>` in the pages is a command
for c in $(cat "$SKILL"/*.md "$SKILL"/reference/*.md | grep -oE '`ow [a-z][a-z-]*' | sed 's/^.ow //' | sort -u); do
  if [ -f "$BIN/$c.sh" ] || grep -qE "^  ([a-z|-]*\|)?$c(\|[a-z|-]*)?\)" "$ROOT/bin/ow"; then ok; else bad "ow $c exists"; fi
done
done_
