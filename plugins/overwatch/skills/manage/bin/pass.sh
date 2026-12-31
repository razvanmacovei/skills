#!/bin/bash
# The whole monitor pass in one command. Prints ONLY what needs the manager's action:
#   - the render summary (render-ledger.sh --events N: new / gone / state / stale / pending tool_use, warnings)
#   - the protocol lines still waiting: inbox.md `status: new`, answers.md `status: pending` (a queue answer is
#     matched to its Decision queue line by #hash), tracker-requests.md `status: requested`
#   - the open Decision queue lines with the #hash an answer will carry
#   - RE-ARM lines when settings.json (monitor_minutes, digest_time) differ from the ledger Crons table; with
#     settings quiet_hours set, RE-ARM-OFF inside the window while the monitor cron is armed and RE-ARM-ON after it
#     while it is not (without quiet_hours the RE-ARM lines are as before)
#   - one line per pass appended to $OW_STATE/passes.log (time, quiet|busy, workers, open questions) for propose.sh
#   - an AUTO-STAFF hint when the pool is empty, capacity allows it and settings auto_staff is on
#   - OPEN-QUESTION <HH:MM> age <N>m: a Decision queue line older than 30 min with no answer yet (a nudge: say it in
#     the status table, do not re-ask)
#   - UNTRUSTED <dir>: an Active row's repo Claude Code does not trust (trust-check.sh; a spawn there would fail)
#   - OVERLAP <repo>/<file>: <workers>: two live workers touch one file (overlap.sh)
#   - CARD-CHECK <KEY>: a #tracker tag first seen on an Active row this pass: re-read the ticket once (SKILL, Done);
#     the keys already seen live in $OW_STATE/.card-check.json (the first run only records them)
#   OPEN-QUESTION, UNTRUSTED and OVERLAP print once per manager (OPEN-QUESTION again every further hour of age), so a
#   standing condition does not refill the context every pass; $OW_STATE/.pass-seen.json remembers what was printed
#   and forgets a line once its condition is gone (it prints again if it comes back).
#   - RE-ARM 30 when the pool goes quiet (no busy worker, nothing open) and RE-ARM <monitor_minutes> when it gets busy
#     again, once per change (.pass-seen.json "cadence"); quiet_hours keeps its own RE-ARM-OFF / RE-ARM-ON
# When nothing of that exists it prints the single word `quiet`: the manager ends its turn with no text.
# --delta (the manager's cron and its EVENT messages): first a cheap check against .pass-last.json (bin/passdelta.py:
#   the protocol files' sizes, settings.json, the live workers and their status, and every time-based nudge); when
#   nothing changed and nothing is due it prints exactly `QUIET HH:MM` (and logs "quiet" to passes.log) and exits 0
#   without the render; otherwise the full pass runs as without the flag.
# Usage: pass.sh [--delta] [--events N]   (N default 4)
# Exit: 0; the render's refusal (exit 3) is reported in the output and the pass goes on with the files.
set -u
. "$(dirname "$0")/common.sh"
BIN="$(cd "$(dirname "$0")" && pwd)"
EVENTS=4; DELTA=0
while [ $# -gt 0 ]; do
  case "$1" in
    --events) EVENTS="${2:-4}"; shift ;;
    --delta) DELTA=1 ;;
  esac
  shift
done
# one claude agents call for the render and overlap.sh; a failed call leaves the render to report it as before
AFILE=$(mktemp "${TMPDIR:-/tmp}/ow-pass.XXXXXX"); trap 'rm -f "$AFILE"' EXIT
if [ -z "${OW_AGENTS_JSON_FILE:-}" ] && agents_json > "$AFILE"; then export OW_AGENTS_JSON_FILE="$AFILE"; fi
if [ "$DELTA" = 1 ] && OW_STATE="$OW_STATE" python3 -I "$BIN/passdelta.py" check; then exit 0; fi
RENDER=$("$BIN/render-ledger.sh" --events "$EVENTS" 2>&1); RRC=$?
OW_BIN="$BIN" OW_STATE="$OW_STATE" OW_WORKSPACE="$OW_WORKSPACE" OW_LEDGER="$OW_LEDGER" OW_RENDER_RC="$RRC" OW_MAX_WORKERS="$OW_MAX_WORKERS" \
  python3 -I - "$RENDER" <<'PY'
import datetime, hashlib, json, os, re, subprocess, sys

state, render, rrc = os.environ["OW_STATE"], sys.argv[1], int(os.environ["OW_RENDER_RC"])
out = []


def read(name):
    try:
        return open(os.path.join(state, name), encoding="utf-8").read()
    except OSError:
        return ""


def section(text, title):
    return text.split("\n## " + title, 1)[1].split("\n## ", 1)[0] if "\n## " + title in text else ""


ledger = read("ledger.md")
try:
    settings = json.load(open(os.path.join(state, "settings.json")))
except (OSError, ValueError):
    settings = {}

# 1. render
quiet_render = rrc == 0 and render.startswith("no session changes") and "WARNING" not in render and "stale" not in render \
    and "waiting on a tool_use" not in render and "roster:" not in render
if rrc != 0:
    out.append("RENDER REFUSED (exit {}): {}".format(rrc, render.strip()[:400]))
elif not quiet_render:
    out.append("== render")
    out.append(render.rstrip())

# 2. protocol files
def pending(name, status):
    return [l.rstrip() for l in read(name).split("\n") if l.startswith("- ") and l.rstrip().endswith("status: " + status)]


queue = [l.strip() for l in section(ledger, "Decision queue").split("\n") if re.match(r"^- \d{2}:\d{2} \| ", l.strip())]
def qtext(rest):
    # the question without its optional trailing " | options: A; B" / " | details: ..." / " | task: <row>" /
    # " | recommend: <option>" / " | command: <one line>" (run items) / " | fields: a,b" / " | name: <slug>" (secret
    # items) segments (each once, any order); the hash covers project and this text only, the same peel as the UI
    # (console/app/data.py QUEUE_FIELD)
    parts, seen = rest.split(" | "), set()
    while len(parts) > 1:
        m = re.match(r"^(options|details|task|recommend|command|fields|name):", parts[-1].strip())
        if not m or m.group(1) in seen:
            break
        seen.add(m.group(1))
        parts.pop()
    return " | ".join(parts).strip()


def qhash(line):
    m = re.match(r"^- (\d{2}:\d{2}) \| ([^|]+?) \| (.*)$", line)
    return hashlib.sha1("{}|{}".format(m.group(2).strip(), qtext(m.group(3).strip())).encode()).hexdigest()[:6] if m else ""


hashes = {qhash(l): l for l in queue}
for name, status, word in (("inbox.md", "new", "INBOX"), ("answers.md", "pending", "ANSWER"), ("tracker-requests.md", "requested", "TRACKER-REQUEST")):
    lines = pending(name, status)
    if name == "tracker-requests.md" and not settings.get("tracker_cards", False):
        lines = []  # tracker_cards off: the UI writes none; an old request stays untouched (SKILL)
    if lines:
        out.append("== {} ({} line(s), act on the line as it stands in the file)".format(name, len(lines)))
        for l in lines:
            out.append(l)
            m = re.search(r"re: queue (\d{2}:\d{2}) #([0-9a-f]{6})", l)
            if m:
                out.append("   -> queue line: " + (hashes.get(m.group(2)) or "NOT FOUND (reworded or already closed?)"))
if queue:
    out.append("== decision queue (open; close a line only on an answer carrying its #hash)")
    for l in queue:
        out.append("{}  #{}".format(l, qhash(l)))

# 3. crons vs settings
crons = section(ledger, "Crons")
want_m = int(settings.get("monitor_minutes") or 15)
want_d = str(settings.get("digest_time") or "08:03")
armed_m = [int(x) for x in re.findall(r"every (\d+) min", crons)]
armed_d = re.findall(r"digest (\d{2}:\d{2})", crons)
if want_m == 5:
    want_m = 4  # exactly 5 is the prompt-cache TTL; the UI no longer offers it, an old file may still hold it
# quiet_hours ("22:00-07:00", empty = off): inside the window the monitor cron is stopped (events still wake the
# manager, the digest stays); after it, re-armed. Without the setting the lines below are exactly as before.
fixed = os.environ.get("OW_NOW")
at = datetime.datetime.strptime(fixed, "%Y-%m-%d %H:%M") if fixed else datetime.datetime.now()
qh = re.fullmatch(r"(\d{2}):(\d{2})-(\d{2}):(\d{2})", str(settings.get("quiet_hours") or "").strip())
in_quiet = None
if qh:
    t, a, b = at.hour * 60 + at.minute, int(qh.group(1)) * 60 + int(qh.group(2)), int(qh.group(3)) * 60 + int(qh.group(4))
    in_quiet = (a <= t < b) if a < b else (t >= a or t < b)
qtext_hours = qh.group(0) if qh else ""
# cadence: a quiet pool (no busy worker, nothing open for the owner or the manager) is checked every 30 min, a busy one
# every monitor_minutes; the change prints once (.pass-seen.json "cadence"); events wake the manager either way
sys.path.insert(0, os.environ["OW_BIN"])
import passdelta  # noqa: E402
busy_workers = [s for s in passdelta.workers() if s.get("status") == "busy"]
answered_q = set(re.findall(r"re: queue \d{2}:\d{2} #([0-9a-f]{6})", read("answers.md")))
open_now = bool(pending("inbox.md", "new") or pending("answers.md", "pending")
                or (settings.get("tracker_cards") and pending("tracker-requests.md", "requested"))
                or any(qhash(l) not in answered_q and not re.match(r"^- \d{2}:\d{2} \| [^|]*\| info: ", l) for l in queue))
pool_quiet = not busy_workers and not open_now
cadence = 30 if pool_quiet else want_m
cadence_line = ""
if not in_quiet:
    try:
        cseen = json.load(open(os.path.join(state, ".pass-seen.json")))
    except (OSError, ValueError):
        cseen = {}
    mid_now = re.search(r"session: [A-Za-z0-9._-]+, id ([0-9a-f]{8})", section(ledger, "Manager"))
    if cseen.get("manager") != (mid_now.group(1) if mid_now else "") or cseen.get("cadence") != cadence:
        cadence_line = ("RE-ARM 30 (pool quiet: no busy worker, nothing open): CronDelete the monitor job, CronCreate it every 30 min "
                        "off-minute, update the Crons table" if pool_quiet else
                        "RE-ARM {} (pool busy again): CronDelete the monitor job, CronCreate it every {} min off-minute, update the "
                        "Crons table".format(want_m, want_m))
    want_m = cadence
if cadence_line:
    out.append(cadence_line)
if in_quiet and armed_m:
    out.append("RE-ARM-OFF monitor fallback: quiet_hours {}: CronDelete the monitor job, CronCreate a one-shot at {} to re-arm, mark the Crons row paused (remove its 'every N min')".format(qtext_hours, qtext_hours[6:]))
elif in_quiet:
    pass  # stopped for the night, as it should be
elif in_quiet is False and not armed_m:
    out.append("RE-ARM-ON monitor fallback: quiet_hours {} are over: arm it at {} min, off-minute, and update the Crons table".format(qtext_hours, want_m))
elif cadence_line:
    pass  # the cadence line above says it
elif armed_m and want_m not in armed_m:
    out.append("RE-ARM monitor fallback: wants {} min ({}), Crons table says {} min (CronDelete the old job, CronCreate off-minute, update the Crons table)".format(
        want_m, "the pool is quiet" if want_m == 30 and pool_quiet and not in_quiet else "settings monitor_minutes", armed_m))
elif not armed_m:
    out.append("RE-ARM monitor fallback: no 'every N min' row in the Crons table (arm it at {} min)".format(want_m))
if armed_d and want_d not in armed_d:
    out.append("RE-ARM digest: settings {}, Crons table says {}".format(want_d, armed_d))
elif not armed_d:
    out.append("RE-ARM digest: no 'digest HH:MM' row in the Crons table (arm it at {})".format(want_d))

# 4. pool and auto-staff
projects = read("projects.md")
active = [l for l in section(projects, "Active").split("\n") if l.startswith("- ")]
open_rows = [l for l in active if "#blocked" not in l and "#todo" not in l]
live = section(ledger, "Live sessions")
workers = len([l for l in live.split("\n") if l.startswith("| ") and not l.startswith("| name") and not l.startswith("| ---")])
verdict = re.search(r"verdict=(\S+)", section(ledger, "Capacity"))
verdict = verdict.group(1) if verdict else "?"
auto = bool(settings.get("auto_staff", False))
auto_rows = [l for l in active if "#auto" in l]
if open_rows and workers < len(open_rows) and verdict == "SPAWN_OK":
    out.append("STAFF: {} open Active row(s), {} worker(s) live, capacity SPAWN_OK: spawn the next unstaffed row (ow spawn \"<row>\")".format(len(open_rows), workers))
if auto and not open_rows and workers == 0 and verdict == "SPAWN_OK" and len(auto_rows) < 2:
    out.append("AUTO-STAFF: pool empty and settings auto_staff is on: pick up to {} ticket(s) you can carry to a PR alone (SKILL, Auto-staff), add them as Active rows tagged #auto, then spawn".format(2 - len(auto_rows)))

# 5. open questions, trust, overlaps, new cards (additive lines; each is a nudge, never a block)
answered = set(re.findall(r"re: queue \d{2}:\d{2} #([0-9a-f]{6})", read("answers.md")))
nudges = []  # (key, value, line): printed when the key is new or its value changed
for l in queue:
    h = qhash(l)
    hm = re.match(r"^- (\d{2}):(\d{2}) ", l)
    age = (at.hour * 60 + at.minute - int(hm.group(1)) * 60 - int(hm.group(2))) % 1440
    info = re.match(r"^- \d{2}:\d{2} \| [^|]*\| info: ", l)  # an info line needs no answer, so it is never nudged
    if h not in answered and age > 30 and not info:
        nudges.append(("open:" + h, (age - 31) // 60, "OPEN-QUESTION {}:{} age {}m #{}".format(hm.group(1), hm.group(2), age, h)))
workspace = os.environ["OW_WORKSPACE"]
rows = [l for l in active if "#blocked" not in l]
dirs = sorted({workspace if m.group(1) == "." else os.path.join(workspace, m.group(1))
               for m in (re.search(r"#repo (\S+)", l) for l in rows) if m})
dirs = [d for d in dirs if os.path.isdir(d)]
def run(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=120).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""
if dirs:
    nudges += [("line:" + l, 0, l) for l in run([os.path.join(os.environ["OW_BIN"], "trust-check.sh")] + dirs).split("\n")
               if l.startswith("UNTRUSTED ")]
nudges += [("line:" + l, 0, l) for l in run([os.path.join(os.environ["OW_BIN"], "overlap.sh")]).split("\n")
           if l.startswith("OVERLAP ")]
# journal questions: a bullet a worker writes under "## Open questions for the owner" in an Active
# row's journal reaches the UI (the task page shows it as an open question for them) but never the manager unless the
# worker also sent QUESTION; each new bullet prints once as JOURNAL-QUESTION so the manager triages it (a queue line,
# or move it out of that section when it is a note)
def jslug(t):
    return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")
for l in active:
    jpath = os.path.join(state, "journals", jslug(l[2:].split(" | ", 1)[0].strip()) + ".md")
    if not os.path.isfile(jpath):
        continue
    sec = re.search(r"^## Open questions for the owner[^\n]*\n(.*?)(?=^## |\Z)", open(jpath).read(), re.M | re.S)
    for b in (re.findall(r"^- (.+)$", sec.group(1), re.M) if sec else []):
        b = " ".join(b.split())
        if re.match(r"^(none|nothing|n/a|-)\b", b, re.I):
            continue
        nudges.append(("jq:" + hashlib.sha1(b.encode()).hexdigest()[:6], 0,
                       "JOURNAL-QUESTION {}: {}".format(os.path.basename(jpath), b[:200])))
# cheap waits (bin/passwait.py): a held wait prints every pass until its successor runs
import passwait  # noqa: E402
out += passwait.wait_ready(state)
mid = re.search(r"session: [A-Za-z0-9._-]+, id ([0-9a-f]{8})", section(ledger, "Manager"))
mid = mid.group(1) if mid else ""
pseen_path = os.path.join(state, ".pass-seen.json")
try:
    pseen = json.load(open(pseen_path))
except (OSError, ValueError):
    pseen = {}
if pseen.get("manager") != mid:
    pseen = {}  # a new manager has seen nothing yet
printed = pseen.get("printed", {})
out += [line for key, value, line in nudges if printed.get(key) != value]
new_printed = {key: value for key, value, _ in nudges}
new_cadence = cadence if not in_quiet else pseen.get("cadence")
if new_printed != printed or pseen.get("manager") != mid or pseen.get("cadence") != new_cadence:
    try:
        with open(pseen_path + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"manager": mid, "printed": new_printed, "cadence": new_cadence}, f, indent=0, sort_keys=True)
        os.replace(pseen_path + ".tmp", pseen_path)
    except OSError:
        pass
seen_path = os.path.join(state, ".card-check.json")
try:
    seen = json.load(open(seen_path))
except (OSError, ValueError):
    seen = None
keys = {}
for l in active:
    for k in re.findall(r"#tracker ([A-Z][A-Z0-9]+-\d+)", l):
        keys.setdefault(k, l[2:].split(" | ", 1)[0].strip())
new = [k for k in keys if seen is not None and k not in seen]
for k in new:
    out.append("CARD-CHECK {} ({}): re-read the ticket once: premise, duplicates, no names of people".format(k, keys[k]))
if seen is None or new:
    seen = dict(seen or {}, **{k: at.strftime("%Y-%m-%d") for k in keys if k not in (seen or {})})
    try:
        with open(seen_path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(seen, f, indent=0, sort_keys=True)
        os.replace(seen_path + ".tmp", seen_path)
    except OSError:
        pass

# passes.log: one line per pass for propose.sh (night cadence); append-only, sweep.sh archives old months
sys.path.insert(0, os.environ["OW_BIN"])
try:
    import statefile
    plog = os.path.join(state, "passes.log")
    with statefile.FileLock(plog, 5):
        with open(plog, "a", encoding="utf-8") as f:
            f.write("{} {} workers={} open={}\n".format(at.strftime("%Y-%m-%d %H:%M"), "busy" if out else "quiet", workers,
                                                     sum(1 for l in queue if qhash(l) not in answered)))
except Exception:
    pass  # a missed log line never costs the pass

passdelta.record(state, at, settings)  # what the next --delta compares against
if not out:
    print("quiet")
else:
    print("\n".join(out))
PY
