#!/bin/bash
# Retention sweep for what the pool leaves behind. Dry run by default (prints what it would do); --apply does it.
#   - prompts/<name>.md older than 30 days whose session is not live        -> deleted
#   - transcripts ~/.claude/projects/*/<id>.jsonl (+ the <id>/ tool-results folder) older than settings
#     transcript_days (default 0 = never; it includes sessions the pool did not start) whose session ran in the workspace, is not live and is not the manager
#                                                                          -> deleted
#   - stale git worktrees of every repo under the workspace: a linked worktree whose branch no longer exists on
#     origin and in which no live session works                            -> `git worktree remove` (never --force:
#     a dirty worktree is reported and kept) then `git worktree prune`
#   - screenshots: files under journals/shots-*/ older than settings shot_days (default 30; 0 = never)  -> deleted
#     (the overwatch UI prunes by the same setting); proof tooling there (.playwright-cli/, *.js, *.py, *.sh)
#     -> moved to journals/archive/tooling/<shots dir>/
#   - state files, so the manager never reads megabytes (locked edits, the UI's lock beside each file; the moved
#     lines are appended to $OW_STATE/archive/<file>):
#       projects.md Done rows done more than 7 days ago                 -> archive/projects-done.md
#       decisions.md `## Answers` lines older than 14 days whose project is Done (only Done rows name it); Standing
#       rules, ALL lines and any GRANT line never move                 -> archive/decisions-answers.md
#       inbox.md / answers.md lines with a final status (taken, declined, answered, done, withdrawn) older than
#       7 days                                                          -> archive/inbox.md, archive/answers.md
#       metrics.jsonl / passes.log lines of an earlier month             -> archive/metrics-YYYY-MM.jsonl,
#                                                                          archive/passes-YYYY-MM.log
#   - never touched, whatever its age: $OW_STATE/secrets/ (credentials the owner typed in the UI, mode 0600; the manager
#     passes their PATH to a worker and deletes a file only when the owner says so); no glob here reaches that folder
# Usage: sweep.sh [--apply] [--transcript-days N] [--prompt-days N]
# Env: OW_TODAY (tests), OW_SWEEP_PROJECTS_DIR (transcripts folder, tests), OW_SWEEP_NO_GIT=1 (skip worktrees).
set -u
. "$(dirname "$0")/common.sh"
APPLY=0; TDAYS=""; PDAYS=30
while [ $# -gt 0 ]; do
  case "$1" in
    --apply) APPLY=1 ;;
    --transcript-days) TDAYS="${2:-}"; shift ;;
    --prompt-days) PDAYS="${2:-}"; shift ;;
    *) echo "unknown option: $1"; exit 2 ;;
  esac
  shift
done
AGENTS=$(agents_json) || { echo "claude agents list unavailable; nothing swept (a live session could not be told apart)"; exit 3; }
OW_BIN="$(cd "$(dirname "$0")" && pwd)" OW_STATE="$OW_STATE" OW_WORKSPACE="$OW_WORKSPACE" OW_LEDGER="$OW_LEDGER" OW_PROJECTS_DIR="${OW_SWEEP_PROJECTS_DIR:-$OW_PROJECTS_DIR}" \
  python3 -I - "$APPLY" "$TDAYS" "$PDAYS" "$AGENTS" <<'PY'
import datetime, glob, json, os, re, shutil, subprocess, sys, time

apply, tdays, pdays, agents_text = sys.argv[1] == "1", sys.argv[2], int(sys.argv[3]), sys.argv[4]
state, workspace, projects_dir = os.environ["OW_STATE"], os.environ["OW_WORKSPACE"], os.environ["OW_PROJECTS_DIR"]
today = os.environ.get("OW_TODAY")
now = time.mktime(datetime.date.fromisoformat(today).timetuple()) + 86399 if today else time.time()
try:
    settings = json.load(open(os.path.join(state, "settings.json")))
except (OSError, ValueError):
    settings = {}
tdays = int(tdays) if tdays else int(settings.get("transcript_days", 0) or 0)
agents = json.loads(agents_text) if agents_text.strip() else []
live_ids = {s.get("sessionId", "") for s in agents if s.get("status")}
live_names = {s.get("name", "") for s in agents if s.get("status")}
try:
    ledger = open(os.environ["OW_LEDGER"], encoding="utf-8").read()
except OSError:
    ledger = ""
manager_ids = set(re.findall(r"\b[0-9a-f]{8}\b", ledger.split("## Manager", 1)[1].split("\n## ", 1)[0])) if "## Manager" in ledger else set()
acts, kept = [], []


def age_days(path):
    return (now - os.path.getmtime(path)) / 86400


# prompts
for p in sorted(glob.glob(os.path.join(state, "prompts", "*.md"))):
    name = os.path.basename(p)[:-3]
    if name in live_names:
        continue
    if age_days(p) >= pdays:
        acts.append(("rm", p, "prompt {:.0f} d old".format(age_days(p))))

def in_workspace(path):
    """Did the session of this transcript run in the workspace? The other sessions of the owner are not the pool's."""
    with open(path, encoding="utf-8", errors="replace") as f:
        m = re.search(r'"cwd":\s*"([^"]+)"', f.read(262144))
    return bool(m) and (m.group(1) + "/").startswith((workspace.rstrip("/") + "/", os.path.realpath(workspace) + "/"))


# transcripts
if tdays > 0:
    for p in sorted(glob.glob(os.path.join(projects_dir, "*", "*.jsonl"))):
        sid = os.path.basename(p)[:-6]
        if sid in live_ids or sid[:8] in manager_ids:
            continue
        if age_days(p) >= tdays and in_workspace(p):
            acts.append(("rm", p, "transcript {:.0f} d old".format(age_days(p))))
            side = p[:-6]
            if os.path.isdir(side):
                acts.append(("rmdir", side, "its tool-results folder"))
else:
    kept.append("transcripts: kept (transcript_days 0)")

# screenshots: proof tooling moves out of shots-*, files older than shot_days go
sdays = int(settings.get("shot_days", 30) or 0)
TOOLING = (".js", ".py", ".sh")
gone = set()
for d in sorted(glob.glob(os.path.join(state, "journals", "shots-*"))):
    dest = os.path.join(state, "journals", "archive", "tooling", os.path.basename(d))
    pw = os.path.join(d, ".playwright-cli")
    if os.path.isdir(pw):
        acts.append(("mv", pw, os.path.join(dest, ".playwright-cli")))
    for p in sorted(glob.glob(os.path.join(d, "**", "*"), recursive=True)):
        if not os.path.isfile(p) or "/.playwright-cli/" in p:
            continue
        if p.endswith(TOOLING):
            acts.append(("mv", p, os.path.join(dest, os.path.relpath(p, d))))
        elif sdays > 0 and age_days(p) >= sdays:
            acts.append(("rm", p, "screenshot {:.0f} d old (shot_days {})".format(age_days(p), sdays)))
            gone.add(p)
shots = [p for d in glob.glob(os.path.join(state, "journals", "shots-*")) for p in glob.glob(os.path.join(d, "**", "*.*"), recursive=True)
         if p.lower().endswith((".png", ".jpg", ".jpeg", ".webp")) and p not in gone]
if shots:
    kept.append("screenshots: {} files, {:.0f} MB under journals/shots-* (the UI deletes them after shot_days)".format(
        len(shots), sum(os.path.getsize(p) for p in shots) / 1e6))

# stale worktrees
if os.environ.get("OW_SWEEP_NO_GIT") != "1":
    for repo in sorted(glob.glob(os.path.join(workspace, "*"))):
        if not os.path.isdir(os.path.join(repo, ".git")):
            continue
        try:
            wt = subprocess.run(["git", "-C", repo, "worktree", "list", "--porcelain"], capture_output=True, text=True, timeout=30).stdout
            heads = subprocess.run(["git", "-C", repo, "ls-remote", "--heads", "origin"], capture_output=True, text=True, timeout=60).stdout
        except (OSError, subprocess.TimeoutExpired):
            kept.append("worktrees: {} skipped (git unavailable or slow)".format(os.path.basename(repo)))
            continue
        remote = set(re.findall(r"refs/heads/(\S+)", heads))
        if not remote:
            kept.append("worktrees: {} skipped (ls-remote returned nothing)".format(os.path.basename(repo)))
            continue
        path, branch = "", ""
        for line in wt.split("\n") + [""]:
            if line.startswith("worktree "):
                path, branch = line[9:], ""
            elif line.startswith("branch refs/heads/"):
                branch = line[18:]
            elif line == "":
                if path and branch and os.path.realpath(path) != os.path.realpath(repo) and branch not in remote \
                        and not any((os.path.realpath(s.get("cwd") or "/") + "/").startswith(os.path.realpath(path) + "/") for s in agents if s.get("status")):
                    acts.append(("worktree", path, "{}: branch {} is gone on origin".format(os.path.basename(repo), branch)))
                path, branch = "", ""

for kind, path, why in acts:
    if kind == "mv":
        if os.path.exists(why):
            print("kept {} (target exists: {})".format(path, why)); continue
        if not apply:
            print("would move {} -> {}".format(path, why)); continue
        try:
            os.makedirs(os.path.dirname(why), exist_ok=True)
            shutil.move(path, why)
            print("moved {} -> {}".format(path, why))
        except OSError as err:
            print("kept {} ({})".format(path, err))
        continue
    if not apply:
        print("would {} {} ({})".format("remove worktree" if kind == "worktree" else "delete", path, why))
        continue
    try:
        if kind == "rm":
            os.remove(path)
        elif kind == "rmdir":
            shutil.rmtree(path)
        elif kind == "worktree":
            repo = path.split("/.claude/worktrees/")[0] if "/.claude/worktrees/" in path else None
            if not repo:
                print("kept {} (not under <repo>/.claude/worktrees)".format(path)); continue
            r = subprocess.run(["git", "-C", repo, "worktree", "remove", path], capture_output=True, text=True, timeout=60)
            if r.returncode != 0:
                print("kept {} ({})".format(path, (r.stderr or r.stdout).strip()[:160])); continue
            subprocess.run(["git", "-C", repo, "worktree", "prune"], capture_output=True, timeout=60)
        print("{} {} ({})".format("removed worktree" if kind == "worktree" else "deleted", path, why))
    except OSError as err:
        print("kept {} ({})".format(path, err))
# state files: old lines move to $OW_STATE/archive/<file>, under the lock the UI shares (statefile.py)
sys.path.insert(0, os.environ["OW_BIN"])
import statefile  # noqa: E402

day = datetime.date.fromtimestamp(now)
DATE_RE = re.compile(r"^- (\d{4}-\d{2}-\d{2})\b")


def read_state(name):
    try:
        return open(os.path.join(state, name), encoding="utf-8").read()
    except OSError:
        return ""


def blocks(text):
    """[(section title, [lines])]: a "- " line plus its indented continuation lines; other lines are single blocks."""
    out, sec = [], ""
    for line in text.split("\n"):
        if line.startswith("## "):
            sec = line[3:].strip()
        if line.startswith("  ") and line.strip() and out and out[-1][1][0].startswith("- "):
            out[-1][1].append(line)
        else:
            out.append((sec, [line]))
    return out


def older(line, days):
    m = DATE_RE.match(line)
    try:
        return bool(m) and (day - datetime.date.fromisoformat(m.group(1))).days > days
    except ValueError:
        return False


def row_name(row):
    name = row[2:].split(" | ", 1)[0].strip()
    name = re.sub(r"^\d{4}-\d{2}-\d{2}( \d{2}:\d{2})?\s*(-\s+)?", "", name)
    return re.sub(r"^\([^)]*\)\s*", "", name).strip().lower()


projects_text = read_state("projects.md")
open_rows, done_rows = [], []
for sec, b in blocks(projects_text):
    if b[0].startswith("- "):
        (done_rows if sec.lower().startswith("done") else open_rows).append(" ".join(b))
done_names = {row_name(r) for r in done_rows}
open_text = " ".join(open_rows).lower()


def project_done(field):
    projs = [p.strip().lower() for p in field.split(",") if p.strip()]
    if not projs or "all" in projs:
        return False
    for p in projs:
        # exact Done row name, or a card key a Done row carries; anything an open row still names stays
        key = re.fullmatch(r"[a-z][a-z0-9]+-\d+", p)
        named_done = p in done_names or bool(key and any(re.search(r"\b" + re.escape(p) + r"\b", r.lower()) for r in done_rows))
        if not named_done or p in open_text:
            return False
    return True


def final_status(line):
    st = re.findall(r"\| status: (\w+)", line)
    return bool(st) and st[-1] not in ("new", "pending")


def pick_projects(sec, b):
    if not sec.lower().startswith("done") or not b[0].startswith("- "):
        return False
    m = re.search(r"\bdone:? (\d{4}-\d{2}-\d{2})", b[0])
    return older(b[0], 7) if not m else older("- " + m.group(1), 7)


def pick_decisions(sec, b):
    if sec != "Answers" or not older(b[0], 14) or "GRANT" in " ".join(b):
        return False
    m = re.match(r"^- \d{4}-\d{2}-\d{2} \| ([^|]+) \|", b[0])
    return bool(m) and project_done(m.group(1))


def pick_final(sec, b):
    return b[0].startswith("- ") and older(b[0], 7) and final_status(" ".join(b))


ARCHIVES = (("projects.md", "projects-done.md", pick_projects, "Done rows done more than 7 days ago", "## Done"),
            ("decisions.md", "decisions-answers.md", pick_decisions, "Answers older than 14 days of Done projects", "## Answers"),
            ("inbox.md", "inbox.md", pick_final, "closed lines older than 7 days", "## Lines"),
            ("answers.md", "answers.md", pick_final, "closed lines older than 7 days", "## Lines"))
for name, dest, pick, why, head in ARCHIVES:
    path = os.path.join(state, name)
    if not os.path.isfile(path):
        continue
    n = sum(1 for sec, b in blocks(read_state(name)) if pick(sec, b))
    if not n:
        continue
    acts.append(("archive", path, why))
    if not apply:
        print("would archive {} line(s) of {} -> archive/{} ({})".format(n, name, dest, why))
        continue
    moved = []

    def change(text):
        keep, out = [], []
        for sec, b in blocks(text):
            if pick(sec, b):
                out.extend(b)
            else:
                keep.extend(b)
        moved[:] = out
        return "\n".join(keep), len(out)

    try:
        _, written = statefile.update(path, change)
    except (statefile.Refused, statefile.RaceLost) as err:
        print("kept {} ({})".format(path, err)); continue
    if written and moved:
        apath = os.path.join(state, "archive", dest)
        os.makedirs(os.path.dirname(apath), exist_ok=True)
        new_file = not os.path.exists(apath)
        with open(apath, "a", encoding="utf-8") as f:
            if new_file:
                f.write("# Archived from {} by sweep.sh --apply\n\n{}\n".format(name, head))
            f.write("\n".join(moved) + "\n")
        print("archived {} line(s) of {} -> archive/{} ({})".format(len(moved), name, dest, why))

# metrics.jsonl and passes.log: monthly, every line of an earlier month to archive/<name>-YYYY-MM.<ext>
month = day.strftime("%Y-%m")
MONTHLY = (("metrics.jsonl", re.compile(r'"retired_at": "(\d{4}-\d{2})')), ("passes.log", re.compile(r"^(\d{4}-\d{2})-")))
for name, when in MONTHLY:
    path = os.path.join(state, name)
    if not os.path.isfile(path):
        continue
    old = [l for l in read_state(name).split("\n") if when.search(l) and when.search(l).group(1) < month]
    if not old:
        continue
    acts.append(("archive", path, "earlier months"))
    if not apply:
        print("would archive {} line(s) of {} -> archive/ (earlier months)".format(len(old), name))
        continue
    moved = []

    def split_month(text):
        keep, out = [], []
        for l in text.split("\n"):
            m = when.search(l)
            (out if m and m.group(1) < month else keep).append(l)
        moved[:] = out
        return "\n".join(keep), None

    try:
        _, written = statefile.update(path, split_month)
    except (statefile.Refused, statefile.RaceLost) as err:
        print("kept {} ({})".format(path, err)); continue
    stem, ext = os.path.splitext(name)
    by_month = {}
    for l in moved:
        by_month.setdefault(when.search(l).group(1), []).append(l)
    for m, ls in sorted(by_month.items()):
        apath = os.path.join(state, "archive", "{}-{}{}".format(stem, m, ext))
        os.makedirs(os.path.dirname(apath), exist_ok=True)
        with open(apath, "a", encoding="utf-8") as f:
            f.write("\n".join(ls) + "\n")
    print("archived {} line(s) of {} -> archive/{}-YYYY-MM{} (earlier months)".format(len(moved), name, stem, ext))

for k in kept:
    print(k)
print("sweep: {} action(s), mode={}, transcript_days={}, prompt_days={}".format(len(acts), "apply" if apply else "dry-run", tdays, pdays))
PY
