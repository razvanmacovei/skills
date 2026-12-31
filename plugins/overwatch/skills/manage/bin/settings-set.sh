#!/bin/bash
# Change one settings.json key from the manager side (an applied Proposal, or the owner's instruction): the value is
# validated by settings_spec.py (the UI's SPEC rules), the file is rewritten atomically under the lock beside it
# ($OW_STATE/.settings.json.lock, the UI's save takes the same one) with a change check before the replace, unknown
# keys are kept, and one line goes to decisions.md:
#   - YYYY-MM-DD | ALL | settings: <key> <old> -> <new> (proposal applied, owner HH:MM)
# Usage: settings-set.sh <key> <value> [--proposal] [--at HH:MM]
#   --proposal  only the knobs a Proposal may turn (settings_spec.PROPOSAL_KEYS); grants, merge policy, tracker_cards,
#               pull_requests and anything else are refused
#   --at HH:MM  when the owner answered (default now)
# Exit: 0 written (or "no change"), 2 usage, 3 refused (unknown key, value out of range, key not allowed, settings.json
# not valid JSON, lock held), 75 the file kept changing.
set -u
. "$(dirname "$0")/common.sh"
BIN="$(cd "$(dirname "$0")" && pwd)"
KEY="${1:-}"; VALUE="${2-}"
[ -n "$KEY" ] && [ $# -ge 2 ] || { echo "usage: settings-set.sh <key> <value> [--proposal] [--at HH:MM]" >&2; exit 2; }
shift 2
PROPOSAL=0; AT=""
while [ $# -gt 0 ]; do
  case "$1" in
    --proposal) PROPOSAL=1 ;;
    --at) AT="${2:-}"; shift ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done
OW_BIN="$BIN" OW_STATE="$OW_STATE" OW_KEY="$KEY" OW_VALUE="$VALUE" OW_PROPOSAL="$PROPOSAL" OW_AT="$AT" python3 -I - <<'PY'
import datetime, json, os, sys

sys.path.insert(0, os.environ["OW_BIN"])
import settings_spec as spec  # noqa: E402
import statefile  # noqa: E402

state, key, value = os.environ["OW_STATE"], os.environ["OW_KEY"], os.environ["OW_VALUE"]
proposal, at = os.environ["OW_PROPOSAL"] == "1", os.environ["OW_AT"] or datetime.datetime.now().strftime("%H:%M")


def refuse(msg):
    print("refused: " + msg)
    sys.exit(3)


if key not in spec.SPEC:
    refuse("unknown setting {} (known: {})".format(key, ", ".join(spec.SPEC)))
if proposal and key not in spec.PROPOSAL_KEYS:
    refuse("{} is not a key a Proposal may change (allowed: {})".format(key, ", ".join(spec.PROPOSAL_KEYS)))
if not spec.TIME.match(at):
    refuse("--at wants HH:MM")
try:
    new = spec.coerce(key, value)
except (ValueError, TypeError):
    refuse("{} does not fit {} ({} rule {})".format(value, key, spec.SPEC[key][1], spec.SPEC[key][2]))
path = os.path.join(state, "settings.json")
if not os.path.exists(path):
    with open(path, "w", encoding="utf-8") as f:
        f.write("{\n  \"version\": 1\n}\n")
box = {}


def change(text):
    try:
        obj = json.loads(text) if text.strip() else {}
    except ValueError:
        raise statefile.Refused("settings.json is not valid JSON; fix it first (nothing written)")
    if not isinstance(obj, dict):
        raise statefile.Refused("settings.json is not a JSON object (nothing written)")
    box["old"] = obj.get(key, spec.SPEC[key][0])
    if key in obj and obj[key] == new:
        return text, None
    obj[key] = new
    return json.dumps(obj, indent=2) + "\n", None


try:
    _, written = statefile.update(path, change)
except statefile.Refused as err:
    refuse(str(err))
except statefile.RaceLost as err:
    print("race: {}".format(err))
    sys.exit(75)
if not written:
    print("no change: {} is already {}".format(key, json.dumps(new)))
    sys.exit(0)
show = lambda v: json.dumps(v) if not isinstance(v, str) or v == "" else v
line = "- {} | ALL | settings: {} {} -> {} ({}owner {})".format(
    datetime.date.today().isoformat(), key, show(box["old"]), show(new), "proposal applied, " if proposal else "", at)
dpath = os.path.join(state, "decisions.md")
if os.path.exists(dpath):
    def add(text):
        lines = text.split("\n")
        while lines and lines[-1].strip() == "":
            lines.pop()
        return "\n".join(lines + [line, ""]), None
    try:
        statefile.update(dpath, add)
    except (statefile.Refused, statefile.RaceLost) as err:
        print("warning: settings written but decisions.md not: {}".format(err))
print("set {} = {}".format(key, json.dumps(new)))
print(line)
PY
