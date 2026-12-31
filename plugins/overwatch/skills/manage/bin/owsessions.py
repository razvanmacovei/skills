#!/usr/bin/env python3
"""Which session is the manager, and which sessions are stray copies of it. One implementation for the
bridge of the console (imported), bin/overwatch-manager, bin/sessions.sh and ledger.py (render-ledger.sh).

Live: a claude agents row with a status and a state that is not an ended one (a stopped background session keeps
its name and its row; claude agents --all lists it without a status).
Manager: the live session whose id is in the ledger's Manager line; fallback, the newest live INTERACTIVE session
with the ledger's manager name (default overwatch), for the minutes between a new manager's start and its first
pass (it rewrites the Manager line then).
Stray manager fork, never the manager and never a worker:
  - a row that carries the manager name but is not live (stopped) or is a background session;
  - a row named "<manager name> (N)": SendMessage to a name that matches no live session resumes that
    transcript as a background copy and the harness names it so (LESSONS: a send by name);
  - a session whose ~/.claude/jobs/<id>/state.json respawnFlags carry --fork-session with --resume of a transcript
    named in the ledger's Manager section (the current or a previous manager).

CLI: owsessions.py classify <ledger.md> [<jobs dir>] < claude-agents.json  -> one JSON object:
     {"manager": row|null, "by": "ledger"|"name"|"", "ledger_name", "ledger_id", "strays": [...], "duplicates": [...]}
     Exit 3 and no output when stdin is not a JSON list (the session list was unavailable).
"""

import json
import os
import re
import sys

ENDED = ("stopped", "finished", "done", "failed", "killed", "dead")
DEFAULT_NAME = "overwatch"
MANAGER_LINE = re.compile(r"session:\s*([A-Za-z0-9._-]+)(?:,\s*id\s+([0-9a-f]{8}))?")
HEX8 = re.compile(r"\b[0-9a-f]{8}\b")


def is_live(row):
    return isinstance(row, dict) and bool(row.get("status")) and (row.get("state") or "") not in ENDED


def short(row):
    return (row.get("sessionId") or row.get("id") or "")[:8]


def manager_section(text):
    return text.split("## Manager", 1)[1].split("\n## ", 1)[0] if "## Manager" in (text or "") else ""


def ledger_manager(text):
    """(name, 8-hex id, every 8-hex id in the Manager section) from the ledger text."""
    sec = manager_section(text)
    m = MANAGER_LINE.search(sec)
    name, sid = (m.group(1), m.group(2) or "") if m else ("", "")
    return name, sid, set(HEX8.findall(sec))


def job_flags(jobs_dir):
    """{sessionId: respawnFlags list} from <jobs dir>/<id>/state.json; unreadable files are skipped."""
    out = {}
    try:
        names = os.listdir(jobs_dir)
    except OSError:
        return out
    for n in names:
        try:
            with open(os.path.join(jobs_dir, n, "state.json"), encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(d, dict) and d.get("sessionId") and isinstance(d.get("respawnFlags"), list):
            out[d["sessionId"]] = [str(x) for x in d["respawnFlags"]]
    return out


def forked_from(flags):
    """The transcript a --fork-session --resume run copies (the --resume value), or "" when it is no fork."""
    if "--fork-session" not in flags:
        return ""
    for i, f in enumerate(flags):
        if f == "--resume" and i + 1 < len(flags):
            return flags[i + 1]
        if f.startswith("--resume="):
            return f.split("=", 1)[1]
    return ""


def find_manager(rows, lname, lid):
    """(row, "ledger"|"name") or (None, "")."""
    live = [s for s in rows if is_live(s)]
    if lid:
        for s in live:
            if (s.get("sessionId") or "").startswith(lid) or s.get("id") == lid:
                return s, "ledger"
    named = [s for s in live if s.get("name") == (lname or DEFAULT_NAME) and s.get("kind") == "interactive"]
    if named:
        return max(named, key=lambda s: int(s.get("startedAt") or 0)), "name"
    return None, ""


def stray_reason(row, mname, manager_ids, flags):
    name = row.get("name") or ""
    if name == mname and not is_live(row):
        return "a stopped session that still carries the manager name"
    if name == mname and row.get("kind") == "background":
        return "a background session named like the manager"
    if re.fullmatch(re.escape(mname) + r" \(\d+\)", name):
        return "a copy of the manager (SendMessage resumed its transcript)"
    src = forked_from(flags or [])
    if src and any(i in src for i in manager_ids):
        return "a fork of the manager transcript ({})".format(os.path.basename(src)[:8])
    return ""


def classify(rows, ledger_text, flags_by_session=None):
    lname, lid, ids = ledger_manager(ledger_text)
    mname = lname or DEFAULT_NAME
    rows = [s for s in rows if isinstance(s, dict)]
    manager, by = find_manager(rows, lname, lid)
    flags_by_session = flags_by_session or {}
    strays, duplicates = [], []
    for s in rows:
        if s is manager:
            continue
        why = stray_reason(s, mname, ids, flags_by_session.get(s.get("sessionId") or ""))
        if why:
            strays.append(dict(s, stray_reason=why))
        elif is_live(s) and s.get("kind") == "interactive" and s.get("name") == mname:
            duplicates.append(s)
    return {"manager": manager, "by": by, "ledger_name": lname, "ledger_id": lid, "manager_name": mname,
            "strays": strays, "duplicates": duplicates}


def annotate(rows, ledger_text, flags_by_session=None):
    """The same rows, each copied with "role": "manager" | "stray" | "" and stray_reason on strays."""
    c = classify(rows, ledger_text, flags_by_session)
    strays = {s.get("sessionId"): s["stray_reason"] for s in c["strays"]}
    msid = (c["manager"] or {}).get("sessionId")
    out = []
    for s in rows:
        if not isinstance(s, dict):
            continue
        d = dict(s, role="")
        if msid and s.get("sessionId") == msid:
            d["role"] = "manager"
        elif s.get("sessionId") in strays:
            d["role"], d["stray_reason"] = "stray", strays[s.get("sessionId")]
        out.append(d)
    return out


def main(argv):
    if len(argv) < 2 or argv[0] != "classify":
        sys.stderr.write("usage: owsessions.py classify <ledger.md> [<jobs dir>] < claude-agents.json\n")
        return 2
    try:
        text = open(argv[1], encoding="utf-8").read()
    except OSError:
        text = ""
    try:
        rows = json.load(sys.stdin)
    except ValueError:
        rows = None
    if not isinstance(rows, list):
        # an unavailable session list is not an empty pool: no manager verdict from it
        sys.stderr.write("owsessions.py: stdin is not a claude agents JSON list\n")
        return 3
    flags = job_flags(argv[2]) if len(argv) > 2 else {}
    print(json.dumps(classify(rows, text, flags)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
