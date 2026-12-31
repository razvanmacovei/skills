#!/bin/bash
# Retention for journals/ and prompts/: the files of projects.md rows under Done for at least N days (default 7)
# move to journals/archive/<done date>/ and prompts/archive/<done date>/, names kept. Dry run by default: it prints
# what it would do; --apply moves. Rows under Active or Parked are never touched, and neither is a file that any
# such row or any roster row not marked done still names.
# Done rows also come from archive/projects-done.md (sweep.sh --apply moves old ones there).
# Row -> files: the journal column of every Roster table in ledger.md and ledger-archive/*.md (a Done row matches a
# roster project by name, or one part of a "a + b" project); prompt = prompts/<journal file name>. Done date: the
# row's "done YYYY-MM-DD" field, else its leading date; a row without either is skipped. Age = whole days between
# that date and today (OW_TODAY=YYYY-MM-DD overrides today, for tests).
# Usage: archive-done.sh [N | --days N] [--apply]
set -eu
. "$(dirname "$0")/common.sh"
DAYS=7
APPLY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --apply) APPLY=1 ;;
    --days) DAYS="${2:-}"; shift ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    *) DAYS="$1" ;;
  esac
  shift
done
[[ "$DAYS" =~ ^[0-9]+$ ]] || { echo "bad days: $DAYS (use a whole number)"; exit 2; }
[ -f "$OW_STATE/projects.md" ] || { echo "no projects.md in $OW_STATE"; exit 1; }

python3 -I - "$OW_STATE" "$DAYS" "$APPLY" "${OW_TODAY:-}" <<'PY'
import datetime, glob, os, re, sys

state, days, apply, today = sys.argv[1], int(sys.argv[2]), sys.argv[3] == "1", sys.argv[4]
today = datetime.date.fromisoformat(today) if today else datetime.date.today()
DATE = r"(\d{4}-\d{2}-\d{2})"
JREF = re.compile(r"journals/([A-Za-z0-9._-]+\.md)")


def rows_by_section(text):
    """{"active"|"parked"|"done": [row text]}; indented lines continue the row above."""
    out, sec = {"active": [], "parked": [], "done": []}, None
    for line in text.split("\n"):
        if line.startswith("## "):
            h = line[3:].strip().lower()
            sec = next((k for k in out if h.startswith(k)), None)
        elif sec and line.startswith("- "):
            out[sec].append(line[2:].strip())
        elif sec and line.startswith("  ") and line.strip() and out[sec]:
            out[sec][-1] += " " + line.strip()
    return out


def row_name(row):
    name = row.split(" | ", 1)[0].strip()
    name = re.sub(r"^" + DATE + r"( \d{2}:\d{2})?\s*", "", name)
    name = re.sub(r"^\([^)]*\)\s*", "", name)
    return name.strip().lower()


def done_date(row):
    m = re.search(r"\bdone:? " + DATE, row) or re.match(DATE, row)
    try:
        return datetime.date.fromisoformat(m.group(1)) if m else None
    except ValueError:
        return None


def roster(paths):
    """[(project, status, [journal file names])] from every table whose header has project and journal columns."""
    out = []
    for p in paths:
        try:
            lines = open(p, encoding="utf-8", errors="replace").read().split("\n")
        except OSError:
            continue
        cols = None
        for line in lines:
            if not line.startswith("|"):
                cols = None
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if cols is None:
                low = [c.lower() for c in cells]
                cols = low if "project" in low and "journal" in low else None
                continue
            if set("".join(cells)) <= set("-: "):
                continue
            r = dict(zip(cols, cells))
            js = [m.group(1) for m in JREF.finditer(r.get("journal", ""))]
            out.append((r.get("project", "").lower(), r.get("status", "").lower(), js))
    return out


secs = rows_by_section(open(os.path.join(state, "projects.md"), encoding="utf-8", errors="replace").read())
# Done rows sweep.sh --apply moved out of projects.md still own their journals
try:
    secs["done"] += rows_by_section(open(os.path.join(state, "archive", "projects-done.md"), encoding="utf-8", errors="replace").read())["done"]
except OSError:
    pass
# Newest source first: ledger.md, then ledger-archive/ newest to oldest. A project's status is the newest one seen
# (an archived roster still says "active" for a task ledger.md has since marked done); journal names are the union.
ros = roster([os.path.join(state, "ledger.md")]
             + sorted(glob.glob(os.path.join(state, "ledger-archive", "*.md")), reverse=True))
status_of = {}
for proj, status, _ in ros:
    status_of.setdefault(proj, status)


def matches(name, project):
    return name == project or name in [p.strip() for p in project.split(" + ")]


# Files that stay: named by an Active or Parked row (text or roster), or by a roster row not marked done.
keep = set()
for sec in ("active", "parked"):
    for row in secs[sec]:
        keep.update(m.group(1) for m in JREF.finditer(row))
        keep.update(j for proj, _, js in ros if matches(row_name(row), proj) for j in js)
keep.update(j for proj, _, js in ros if not status_of[proj].startswith("done") for j in js)

plan, notes = {}, []  # journal file name -> latest done date of an eligible row
for row in secs["done"]:
    name, when = row_name(row), done_date(row)
    if not when:
        notes.append("skip row '{}': no done date".format(name))
        continue
    age = (today - when).days
    if age < days:
        notes.append("skip row '{}': done {} ({} d < {} d)".format(name, when, age, days))
        continue
    js = sorted({j for proj, _, jl in ros if matches(name, proj) for j in jl})
    if not js:
        notes.append("skip row '{}': no journal in any Roster table".format(name))
        continue
    for j in js:
        if j in keep:
            notes.append("skip journals/{} (row '{}'): still named by an open row".format(j, name))
        else:
            plan[j] = max(plan.get(j, when), when)

# A journal shared with a Done row that is not old enough yet waits for it.
for row in secs["done"]:
    when = done_date(row)
    if when and (today - when).days < days:
        for proj, _, jl in ros:
            if matches(row_name(row), proj):
                for j in jl:
                    if plan.pop(j, None):
                        notes.append("skip journals/{}: also named by row '{}', done {}".format(j, row_name(row), when))

moves = []
for j, when in sorted(plan.items()):
    pair = []  # a journal and its prompt move together or not at all
    for kind in ("journals", "prompts"):
        src = os.path.join(state, kind, j)
        dst_dir = os.path.join(state, kind, "archive", when.isoformat())
        if os.path.isfile(src):
            pair.append((src, dst_dir, "{}/{} -> {}/archive/{}/{}".format(kind, j, kind, when.isoformat(), j)))
    if not any(p[0].startswith(os.path.join(state, "journals", "")) for p in pair):
        if not glob.glob(os.path.join(state, "journals", "archive", "*", j)):
            notes.append("skip journals/{}: no such file".format(j))
        continue
    clash = [rel for src, dst_dir, rel in pair if os.path.exists(os.path.join(dst_dir, j))]
    if clash:
        notes.extend("skip {}: target exists".format(rel) for rel in clash)
        continue
    moves.extend(pair)

for n in notes:
    print(n)
for src, dst_dir, rel in moves:
    if apply:
        os.makedirs(dst_dir, exist_ok=True)
        os.rename(src, os.path.join(dst_dir, os.path.basename(src)))
        print("moved " + rel)
    else:
        print("would move " + rel)
print("days={} today={} done_rows={} files={} mode={}".format(
    days, today, len(secs["done"]), len(moves), "apply" if apply else "dry-run"))
PY
