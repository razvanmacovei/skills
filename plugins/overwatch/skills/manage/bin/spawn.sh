#!/bin/bash
# Staff one projects.md row: fill WORKER-PROMPT.md from the row, decisions.md, settings.json and the ledger's Manager
# line, check capacity and the one-worker-per-repo rule, then launch-worker.sh. The manager types one command instead
# of writing a 5 KB prompt by hand.
# Usage: spawn.sh "<row name as in projects.md>" [--name <worker name>] [--model opus|sonnet|fable|claude-*]
#                 [--goal "<override>"] [--force] [--dry-run]
#        spawn.sh --redeploy "<repo>=<sha>[,<repo>=<sha>...]" [--model m] [--dry-run]
#   --force     launch even when capacity.sh says PAUSE, a worker already runs in that repo, or a live worker
#               touches a file the row declares with `#files a.go,b.go`
#   --dry-run   print the prompt and the launch command, launch nothing
#   --redeploy  start the dev redeploy worker ow-redeploy-<HHMM> in the folder OW_DEPLOY_REPO (default: the
#               workspace) from REDEPLOY-PROMPT.md with those pins; refused while another ow-redeploy-* is live; no capacity gate (it builds nothing locally
#               and every Done waits on it)
# The row needs a `#repo <name>` tag (a folder under the workspace) or `#repo .` for the workspace root. The repo
# must be trusted by Claude Code (trust-check.sh); an untrusted one is refused and reported through notify.sh.
# Exit: 0 launched (prints the session id), 1 launch failed, 2 bad arguments or row, 3 refused (capacity, repo busy,
# untrusted folder, shared file, another redeploy live, claude agents unavailable).
set -u
. "$(dirname "$0")/common.sh"
BIN="$(cd "$(dirname "$0")" && pwd)"
SKILL="$(cd "$BIN/.." && pwd)"
ROW="${1:?usage: spawn.sh \"<row name>\" [--name n] [--model m] [--goal g] [--force] [--dry-run] | spawn.sh --redeploy \"repo=sha,...\"}"; shift
PINS=""
if [ "$ROW" = "--redeploy" ]; then PINS="${1:-}"; ROW=""; shift || true; [ -n "$PINS" ] || { echo "usage: spawn.sh --redeploy \"<repo>=<sha>[,...]\""; exit 2; }; fi
NAME=""; MODEL=""; GOAL=""; FORCE=0; DRY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --name) NAME="${2:-}"; shift ;;
    --model) MODEL="${2:-}"; shift ;;
    --goal) GOAL="${2:-}"; shift ;;
    --force) FORCE=1 ;;
    --dry-run) DRY=1 ;;
    *) echo "unknown option: $1"; exit 2 ;;
  esac
  shift
done
AGENTS=$(agents_json) || { echo "claude agents list unavailable; refusing to spawn"; exit 3; }
CAP=$("$BIN/capacity.sh" 2>/dev/null || true)
AFILE=$(mktemp "${TMPDIR:-/tmp}/ow-spawn.XXXXXX"); trap 'rm -f "$AFILE"' EXIT
printf '%s\n' "$AGENTS" > "$AFILE"
PLAN=$(OW_SKILL="$SKILL" OW_STATE="$OW_STATE" OW_WORKSPACE="$OW_WORKSPACE" OW_WORKER_MODEL="$OW_WORKER_MODEL" \
  OW_BIN="$BIN" OW_AGENTS_JSON_FILE="$AFILE" OW_PINS="$PINS" \
  python3 -I - "$ROW" "$NAME" "$MODEL" "$GOAL" "$FORCE" "$AGENTS" "$CAP" <<'PY'
import datetime, json, os, re, subprocess, sys

row_name, name, model, goal_override, force, agents_text, cap = sys.argv[1:8]
state, skill, workspace = os.environ["OW_STATE"], os.environ["OW_SKILL"], os.environ["OW_WORKSPACE"]
force = force == "1"
pins = os.environ.get("OW_PINS", "")


def read(path):
    try:
        return open(path, encoding="utf-8").read()
    except OSError:
        return ""


def die(code, msg):
    print("ERR {} {}".format(code, msg))
    sys.exit(0)


def tool(name, *args):
    try:
        r = subprocess.run([os.path.join(os.environ["OW_BIN"], name)] + list(args), capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as err:
        return 1, str(err)
    return r.returncode, (r.stdout + r.stderr).strip()


def trusted(repo_dir):
    rc, msg = tool("trust-check.sh", repo_dir)
    if rc != 0:
        die(3, msg or "UNTRUSTED {0}: run 'claude' once in {0}".format(repo_dir))


def manager_fields():
    ledger = read(os.path.join(state, "ledger.md"))
    msec = ledger.split("## Manager", 1)[1].split("\n## ", 1)[0] if "## Manager" in ledger else ""
    mm = re.search(r"session: ([A-Za-z0-9._-]+), id ([0-9a-f]{8})(?: \(ListAgents ref ([0-9a-f]+)\))?", msec)
    if not mm:
        die(2, "the ledger Manager section has no 'session: <name>, id <8hex>' line")
    return mm.group(1), mm.group(2), mm.group(3) or "unknown"


agents = json.loads(agents_text) if agents_text.strip() else []
live = [s for s in agents if s.get("status") and (s.get("state") or "") not in ("stopped", "finished", "done", "failed", "killed", "dead")]

if pins:
    # the dev redeploy worker: one at a time, in OW_DEPLOY_REPO, prompt from REDEPLOY-PROMPT.md
    pairs = [p.strip() for p in pins.split(",") if p.strip()]
    bad = [p for p in pairs if not re.fullmatch(r"[A-Za-z0-9._-]+=[0-9a-f]{7,40}", p)
           or not os.path.isdir(os.path.join(workspace, p.split("=", 1)[0]))]
    if not pairs or bad:
        die(2, "bad pins (want <repo folder>=<7-40 hex sha>, comma-separated): " + ", ".join(bad or [pins]))
    other = [s.get("name") for s in live if (s.get("name") or "").startswith("ow-redeploy-")]
    if other:
        die(3, "a redeploy worker is already live: {} (one at a time; send it the new pins instead)".format(", ".join(other)))
    repo_dir = os.path.normpath(os.path.join(workspace, os.environ.get("OW_DEPLOY_REPO") or "."))
    if not os.path.isdir(repo_dir):
        die(2, "repo folder does not exist: " + repo_dir)
    trusted(repo_dir)
    fixed = os.environ.get("OW_NOW")
    at = datetime.datetime.strptime(fixed, "%Y-%m-%d %H:%M") if fixed else datetime.datetime.now()
    name = name or "ow-redeploy-" + at.strftime("%H%M")
    model = model or os.environ.get("OW_WORKER_MODEL", "claude-opus-5-6")
    mname, mid, mref = manager_fields()
    grants = [l.strip() for l in read(os.path.join(state, "decisions.md")).split("\n")
              if re.match(r"^- \d{4}-\d{2}-\d{2} \| ALL \| GRANT redeploy-dev\b", l.strip())]
    tmpl = read(os.path.join(skill, "REDEPLOY-PROMPT.md"))
    body = tmpl.split("----8<----")[1].strip("\n") if tmpl.count("----8<----") >= 2 else ""
    if not body:
        die(2, "REDEPLOY-PROMPT.md has no ----8<---- block")
    fill = {"<NAME>": name, "<OVERWATCH-NAME>": mname, "<OVERWATCH-ID>": mid, "<OVERWATCH-REF>": mref, "<SKILL>": skill,
            "<STATE>": state, "<REPO-DIR>": repo_dir, "<WORKSPACE>": workspace,
            "<PINS>": "\n".join("- {} {}".format(*p.split("=", 1)) for p in pairs),
            "<GRANT-LINES>": "\n".join(grants) or "none: ask the manager before every deploy"}
    for k, v in fill.items():
        body = body.replace(k, v)
    left = re.findall(r"<[A-Z][A-Z-]*>", body)
    if left:
        die(2, "unfilled fields in the prompt: " + ", ".join(sorted(set(left))))
    prompt_path = os.path.join(state, "prompts", name + ".md")
    os.makedirs(os.path.dirname(prompt_path), exist_ok=True)
    with open(prompt_path, "w", encoding="utf-8") as f:
        f.write(body + "\n")
    print("OK {}\t{}\t{}\t{}\t{}".format(name, repo_dir, prompt_path, model, "dev redeploy " + pins))
    sys.exit(0)

projects = read(os.path.join(state, "projects.md"))
active = projects.split("\n## Active", 1)[1].split("\n## ", 1)[0] if "\n## Active" in projects else ""
rows = [l[2:].strip() for l in active.split("\n") if l.startswith("- ")]
hit = next((r for r in rows if r.split(" | ", 1)[0].strip().lower() == row_name.strip().lower()), None)
if not hit:
    die(2, "no Active row named '{}' in projects.md (rows: {})".format(row_name, "; ".join(r.split(" | ", 1)[0] for r in rows)[:300] or "none"))
parts = [p.strip() for p in hit.split(" | ")]
project = parts[0]
goal = goal_override or (parts[1] if len(parts) > 1 else project)
source = parts[2] if len(parts) > 2 else ""
tags = parts[3] if len(parts) > 3 else ""
if "#blocked" in tags:
    die(2, "row is #blocked: " + tags)
m = re.search(r"#repo (\S+)", tags)
if not m:
    die(2, "row has no #repo tag; add `#repo <folder under the workspace>` (or `#repo .`) to the row first")
repo = m.group(1)
repo_dir = workspace if repo == "." else os.path.join(workspace, repo)
if not os.path.isdir(repo_dir):
    die(2, "repo folder does not exist: " + repo_dir)
trusted(repo_dir)
# the model: the row's #model tag (the manager picks it per row, e.g. #model sonnet for a small mechanical row), else
# settings worker_model; the size (#size S|M|L, default M) only sets the review depth the prompt asks for (settings
# review_depth light = one reviewer pass for S)
sz = re.search(r"#size ([SMLsml])\b", tags)
size = sz.group(1).upper() if sz else "M"
try:
    cfg = json.load(open(os.path.join(state, "settings.json")))
except (OSError, ValueError):
    cfg = {}
if not model:
    mm = re.search(r"#model (\S+)", tags)
    model = mm.group(1) if mm else os.environ.get("OW_WORKER_MODEL", "claude-opus-5-6")
light = size == "S" and (cfg.get("review_depth") or "light") == "light"
review = "one reviewer pass (the overwatch:reviewer agent)" if light else "the full /overwatch:review"
slug = re.sub(r"[^a-z0-9]+", "-", project.lower()).strip("-")
if not name:
    name = ("ow-" + slug)[:24].rstrip("-")
if any(s.get("name") == name for s in live):
    base, n = name, 2
    while any(s.get("name") == name for s in live):
        name = (base[:21] + "-" + str(n)).rstrip("-"); n += 1
# one worker per repo (a worker's cwd is the repo or a worktree under it)
busy = [s.get("name") for s in live if s.get("kind") == "background" and (s.get("cwd") or "").startswith(repo_dir.rstrip("/") + "/") or (s.get("cwd") == repo_dir and s.get("kind") == "background")]
if busy and "#shared-ok" not in tags and not force:
    die(3, "a worker already runs in {}: {} (add #shared-ok to the row or --force)".format(repo, ", ".join(busy)))
fm = re.search(r"#files (\S+)", tags)
if fm and not force:
    rc, msg = tool("overlap.sh", "--repo", repo_dir, "--files", fm.group(1))
    if rc == 3 and "OVERLAP" in msg:
        die(3, "a live worker touches a file this row declares: {} (merge order first, or --force)".format("; ".join(msg.split("\n"))))
verdict = re.search(r"verdict=(\S+.*)", cap)
verdict = verdict.group(1).strip() if verdict else "unknown"
if not verdict.startswith("SPAWN_OK") and not force:
    die(3, "capacity.sh says {} (--force to spawn anyway)".format(verdict))
mname, mid, mref = manager_fields()
# grants: decisions.md lines naming the row, plus the ALL GRANT lines for each #grant tag on the row
grants = []
for l in read(os.path.join(state, "decisions.md")).split("\n"):
    m2 = re.match(r"^- (\d{4}-\d{2}-\d{2}) \| ([^|]+) \| (.*)$", l.strip())
    if not m2:
        continue
    projs = [p.strip().lower() for p in m2.group(2).split(",")]
    text = m2.group(3).strip()
    if project.lower() in projs:
        grants.append("- {} | {}".format(m2.group(1), text))
    elif "all" in projs and text.startswith("GRANT "):
        kind = text.split()[1].rstrip(":").lower()
        if re.search(r"#grant " + re.escape(kind) + r"\b", tags):
            grants.append("- {} | {}".format(m2.group(1), text))
if cfg.get("merge_dev_default") and cfg.get("pull_requests", True) and not any("GRANT merge-dev" in g for g in grants):
    grants.append("- GRANT merge-dev: the owner switched on Merge to dev in the settings")
grant_text = "\n".join(grants) if grants else "none: every merge, deploy and ticket transition goes through the manager"
try:
    settings = json.load(open(os.path.join(state, "settings.json")))
except (OSError, ValueError):
    settings = {}
tracker = "true" if settings.get("tracker_cards", False) else "false"
prs = "true" if settings.get("pull_requests", True) else "false"
journal = os.path.join(state, "journals", slug + ".md")
jtext = "resume from it; verify branch, worktree and PR state before continuing" if os.path.isfile(journal) \
    else "none yet, this is the first session on this project"
tmpl = read(os.path.join(skill, "WORKER-PROMPT.md"))
body = tmpl.split("----8<----")[1].strip("\n") if tmpl.count("----8<----") >= 2 else ""
if not body:
    die(2, "WORKER-PROMPT.md has no ----8<---- block")
fill = {"<NAME>": name, "<OVERWATCH-NAME>": mname, "<OVERWATCH-ID>": mid, "<OVERWATCH-REF>": mref, "<SKILL>": skill, "<PROJECT>": project,
        "<GOAL, one or two lines>": goal, "<tickets, PR numbers, URLs>": source or "none",
        "<REPO-NAME>": repo if repo != "." else os.path.basename(workspace), "<REPO-DIR>": repo_dir,
        "<STATE>": state, "<PROJECT-SLUG>": slug,
        '<"resume from it; verify branch, worktree and\nPR state before continuing" | "none yet, this is the first session on this project">': jtext,
        '<GRANT LINES, or "none: every merge, deploy and ticket transition goes through the manager">': grant_text,
        "<true|false>, pull_requests=<true|false>": "{}, pull_requests={}".format(tracker, prs),
        "<SIZE>": size, "<REVIEW>": review}
for k, v in fill.items():
    body = body.replace(k, v)
left = re.findall(r"<[A-Z][A-Z-]*>", body)
if left:
    die(2, "unfilled fields in the prompt: " + ", ".join(sorted(set(left))))
prompt_path = os.path.join(state, "prompts", name + ".md")
if os.path.exists(prompt_path):
    base, n = name, 2
    while os.path.exists(prompt_path):
        name = (base[:21] + "-" + str(n)).rstrip("-"); n += 1
        prompt_path = os.path.join(state, "prompts", name + ".md")
    body = body.replace("named " + base + " in", "named " + name + " in", 1)
with open(prompt_path, "w", encoding="utf-8") as f:
    f.write(body + "\n")
print("OK {}\t{}\t{}\t{}\t{}".format(name, repo_dir, prompt_path, model, project))
PY
)
case "$PLAN" in
  ERR*) CODE=$(echo "$PLAN" | awk '{print $2}'); MSG="${PLAN#ERR * }"; echo "$MSG"
        # an untrusted folder needs the owner (run claude there once): the notify line reaches the UI
        if [ "$DRY" = 0 ] && [[ "$MSG" == UNTRUSTED* ]]; then "$BIN/notify.sh" "spawn refused: $MSG" > /dev/null 2>&1 || true; fi
        exit "$CODE" ;;
  OK*) ;;
  *) echo "spawn.sh: unexpected planner output: $PLAN"; exit 1 ;;
esac
IFS=$'\t' read -r NAME DIR PROMPT MODEL PROJECT <<< "${PLAN#OK }"
if [ "$DRY" = 1 ]; then
  echo "== prompt $PROMPT"; cat "$PROMPT"
  echo "== would run: launch-worker.sh $NAME $DIR $PROMPT $MODEL"
  rm -f "$PROMPT"
  exit 0
fi
unset ANTHROPIC_CONFIG_DIR
OUT=$("$BIN/launch-worker.sh" "$NAME" "$DIR" "$PROMPT" "$MODEL" 2>&1); RC=$?
echo "$OUT"
if [ "$RC" -ne 0 ]; then rm -f "$PROMPT"; echo "spawn failed (rc=$RC); prompt removed"; exit "$RC"; fi
"$BIN/notify.sh" "spawned $NAME on $PROJECT ($MODEL, repo $(basename "$DIR"))" > /dev/null 2>&1 || true
echo "spawned $NAME on '$PROJECT' with $MODEL in $DIR (prompt $PROMPT)"
