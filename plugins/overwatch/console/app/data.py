"""Turn the overwatch state files and the bridge's session list into what the pages show.

Pure functions over strings and dicts, no I/O, so they are easy to test. The ledger is
rewritten by the manager every few minutes; `claude agents --json` is the truth about which
sessions are alive, and the ledger only annotates them (title, project, last check).
"""

import datetime
import hashlib
import os
import re

TIME_PREFIX = re.compile(r"^(\d{1,2}:\d{2})\s+")
NOTIFY_LINE = re.compile(r"^- (\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}) (.+)$")
DECISION_LINE = re.compile(r"^- (\d{4}-\d{2}-\d{2}) \| ([^|]*) \| (.+)$")
# the stamp that closes a decisions.md line: "(owner HH:MM[, ...])" or "(manager HH:MM, <why>)"; the author and the
# time must be adjacent, so an older unstamped "(manager call inside the owner's 13:59 ask, ...)" carries no time
DECISION_TIME = re.compile(r"\((owner|manager) (\d{1,2}:\d{2})\b[^()]*\)\.?\s*$")
QUEUE_LINE = re.compile(r"^- (\d{1,2}:\d{2}) \| ([^|]*) \| (.+)$")
# the optional trailing fields of a Decision queue line: "| options: A; B; C", "| details: ...", "| task: <row it
# blocks>" and "| recommend: <option>", any order; the skill's pass.sh peels the same four before it hashes
QUEUE_FIELD = re.compile(r"^(options|details|task|recommend|command|fields|name):\s*(.*)$")
DONE_Q = re.compile(r"^Done\?\s")  # a Done confirmation the manager asks for: "Done? APP-1 <evidence>"
PROPOSAL_Q = re.compile(r"^Proposal:\s")  # a self-configuration proposal from the skill's propose.sh
# the manager's item kinds, named by the text's first word (inside the hashed text, like Done? and Proposal:):
# info (nothing to decide, Close only), run (a command the owner runs), secret (a credential they type in a form)
KIND_Q = re.compile(r"^(info|run|secret):\s*(.*)$", re.S)
SECRET_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
SECRET_FIELD = re.compile(r"^[a-z0-9_]{1,32}$")
SECRET_MAX_FIELDS = 8
MASKED_FIELD = re.compile(r"pass|key|token|secret|pin", re.I)  # a secret field typed as a password (masked)
PR_REF = re.compile(r"\bPR #(\d+)")
REPO_IN_CWD = re.compile(re.escape((os.environ.get("OW_WORKSPACE") or "/work").rstrip("/")) + r"/([^/]+)")
DONE_DATE = re.compile(r"^(\d{4}-\d{2}-\d{2})(?: (\d{2}:\d{2}))? ")
ANSWER_MARK = "answer to the {} queue item"
GITHUB_ORG = os.environ.get("OW_GITHUB_ORG") or "example"  # this and the other OW_ names: ~/.config/overwatch/config


# ---------------------------------------------------------------- ledger

def sections(text):
    """{title: body} for every "## " section; the preamble is under ''."""
    out, title, buf = {}, "", []
    for line in text.split("\n"):
        if line.startswith("## "):
            out[title] = "\n".join(buf)
            title, buf = line[3:].strip(), []
        else:
            buf.append(line)
    out[title] = "\n".join(buf)
    return out


def table(body):
    """Rows of the first GFM pipe table in body, as dicts keyed by the header cells."""
    lines = [l.strip() for l in body.split("\n")]
    start = next((i for i, l in enumerate(lines) if l.startswith("|")), None)
    if start is None:
        return []
    header = _cells(lines[start])
    rows = []
    for line in lines[start + 1:]:
        if not line.startswith("|"):
            break
        cells = _cells(line)
        if all(set(c) <= set("-: ") for c in cells):
            continue
        cells += [""] * (len(header) - len(cells))
        rows.append(dict(zip(header, cells)))
    return rows


def _cells(line):
    return [c.strip() for c in line.strip().strip("|").split(" | ")]


def merge_tables(body, archive):
    """body with the data rows of archive's first pipe table appended to body's first table (the archived Roster
    rows read as if they were still in the ledger; a row already present by its first cell is not repeated)."""
    lines = body.split("\n")
    start = next((i for i, l in enumerate(lines) if l.strip().startswith("|")), None)
    if start is None:
        return body + "\n" + archive
    end = start
    while end + 1 < len(lines) and lines[end + 1].strip().startswith("|"):
        end += 1
    have = {_cells(l)[0] for l in lines[start + 2:end + 1]}
    extra = []
    alines = [l for l in archive.split("\n") if l.strip().startswith("|")]
    for l in alines[2:]:
        c = _cells(l)
        if c and c[0] not in have and not all(set(x) <= set("-: ") for x in c):
            extra.append(l.strip())
            have.add(c[0])
    return "\n".join(lines[:end + 1] + extra + lines[end + 1:])


def manager_name(ledger_sections):
    return manager_ref(ledger_sections)[0]


def manager_ref(ledger_sections):
    """(name, id) of the manager from the ledger's Manager section: "session: overwatch, id e420e1b0 ...".

    Only the session bullet's own id counts; the same section names a ListAgents ref and the previous manager's id."""
    body = ledger_sections.get("Manager", "")
    m = re.search(r"session: ([A-Za-z0-9._-]+)(?:, id ([0-9a-f]{8}))?", body)
    return (m.group(1), m.group(2) or "") if m else ("", "")


STOPPED = ("stopped", "finished", "done", "failed", "killed")


def find_manager(live, ref):
    """The live session that is the manager, or None. The bridge marks it (role manager, from the skill's
    owsessions.py); rows without roles: by the ledger's session id first, then the newest live INTERACTIVE session
    with its name. Never a stopped session or a stray manager fork (a background "overwatch" or "overwatch (2)": a
    copy SendMessage made of the transcript). Without a ledger reference there is no manager."""
    name, sid = ref
    alive = [s for s in live if s.get("status") and (s.get("state") or "") not in STOPPED and s.get("role") != "stray"]
    marked = [s for s in alive if s.get("role") == "manager"]
    if marked:
        return marked[0]
    if sid:  # the ledger id wins, whatever the kind (as in owsessions.py)
        for s in alive:
            if s.get("sessionId", "").startswith(sid) or s.get("id") == sid:
                return s
    if name:
        named = [s for s in alive if s.get("name") == name and s.get("kind") == "interactive" and not is_stray(s, name)]
        if named:
            return max(named, key=lambda s: int(s.get("startedAt") or 0))
    return None


def is_stray(s, manager_name=""):
    """A stray manager fork: marked so by the bridge, or (rows without roles) a background session named like the
    manager or "<manager name> (N)". Never a task, never the manager."""
    if s.get("role") == "stray":
        return True
    mname = manager_name or "overwatch"
    name = s.get("name") or ""
    return (name == mname and s.get("kind") == "background") or bool(re.fullmatch(re.escape(mname) + r" \(\d+\)", name))


MANAGER_STATE = {"busy": ("working", "working"), "waiting": ("waiting", "waiting"), "idle": ("live", "idle")}


def manager_state(m, bridge_down=False):
    """(dot class, word) for the manager: green working, green idle, orange waiting, grey not running.

    With the bridge down the session list is unknown: a hollow ring and "unknown", never "not running"."""
    if bridge_down:
        return "off", "unknown"
    if not m:
        return "done", "not running"
    return MANAGER_STATE.get(m.get("status") or "", MANAGER_STATE["idle"])


def clock(stamp, now=None):
    """'HH:MM' from a 'YYYY-MM-DD HH:MM:SS' local stamp; '22 Oct HH:MM' when it is not today."""
    try:
        t = datetime.datetime.strptime((stamp or "")[:16], "%Y-%m-%d %H:%M")
    except ValueError:
        return ""
    now = now or datetime.datetime.now()
    return t.strftime("%H:%M") if t.date() == now.date() else "{} {}".format(t.day, t.strftime("%b %H:%M"))


def queue_key(time, project, text):
    """The answer key of one Decision queue line: its HH:MM plus a short hash of project and text ("17:56 #3fa9c1"),
    so two lines with the same minute are two items and an answer (re: queue <key>) closes exactly one of them."""
    return "{} #{}".format(time, hashlib.sha1("{}|{}".format(project, text).encode()).hexdigest()[:6])


def _queue_peel(rest):
    """(text, {field: value}) of what follows the project on a Decision queue line: the trailing QUEUE_FIELD segments
    are peeled off (each once, any order); everything before them is the text, the only part the key hashes."""
    parts, found = rest.split(" | "), {}
    while len(parts) > 1:
        m = QUEUE_FIELD.match(parts[-1].strip())
        if not m or m.group(1) in found:
            break
        found[m.group(1)] = m.group(2).strip()
        parts.pop()
    return " | ".join(parts).strip(), found


def queue_fields(rest):
    """(text, options, details) of what follows the project on a Decision queue line. Trailing " | options: A; B",
    " | details: ...", " | task: ..." and " | recommend: ..." segments are peeled off (each once, any order);
    everything before them is the text, the only part the key hashes, so adding options to an open line keeps its
    key. pass.sh peels the same way."""
    text, found = _queue_peel(rest)
    options = []
    for o in split_options(found.get("options", "")):
        if o and o not in options:
            options.append(o)
    return text, options, found.get("details", "")


def split_options(value):
    """The options field split on ";" outside parentheses and brackets, so "A (x; y); B" is two options, not three
    (the manager writes asides inside the option text)."""
    out, cur, depth = [], [], 0
    for ch in value or "":
        if ch in "([{":
            depth += 1
        elif ch in ")]}" and depth:
            depth -= 1
        if ch == ";" and not depth:
            out.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur).strip())
    return [o for o in out if o]


OPTION_LABEL = re.compile(r"^([A-Za-z]|\d{1,2})[.):]?\s+\S")


def match_recommend(rec, options):
    """The option a recommend: field names: its exact text, or (case apart) its leading label, "A" for
    "A declare the device ..." (the manager writes the letter alone), or the start of the option; "" when none."""
    rec = (rec or "").strip()
    if not rec:
        return ""
    if rec in options:
        return rec
    low = rec.lower()
    for o in options:
        if o.lower() == low:
            return o
    for o in options:
        m = OPTION_LABEL.match(o)
        if m and m.group(1).lower() == low:
            return o
    hits = [o for o in options if o.lower().startswith(low + " ")]
    return hits[0] if len(hits) == 1 else ""


def decision_queue(body):
    """The Decision queue lines; "alone" = no other line has the same HH:MM (only then does an old answer that names
    just the time, re: queue HH:MM, still count for it)."""
    out = []
    for line in body.split("\n"):
        m = QUEUE_LINE.match(line.strip())
        if m:
            t, project = m.group(1), m.group(2).strip()
            text, options, details = queue_fields(m.group(3).strip())
            found = _queue_peel(m.group(3).strip())[1]
            rec = found.get("recommend", "")
            km = KIND_Q.match(text)
            kind = km.group(1) if km else ""
            fields = [f for f in dict.fromkeys(x.strip().lower() for x in found.get("fields", "").split(","))
                      if SECRET_FIELD.match(f)][:SECRET_MAX_FIELDS]
            name = found.get("name", "").strip().lower()
            if kind == "secret" and not (fields and SECRET_NAME.match(name)):
                kind = ""  # a secret line without usable fields or name is shown as a plain question
            if kind == "run" and not found.get("command"):
                kind = ""
            out.append({"time": t, "project": project, "text": text, "options": options, "details": details,
                        "key": queue_key(t, project, text), "task": found.get("task", ""),
                        # a recommendation names one of the options (its text, its label or its start); else ignored
                        "recommend": match_recommend(rec, options), "done": bool(DONE_Q.match(text)),
                        "proposal": bool(PROPOSAL_Q.match(text)), "item": kind,
                        "say": km.group(2).strip() if kind else text, "command": found.get("command", ""),
                        "fields": fields if kind == "secret" else [], "name": name if kind == "secret" else ""})
    for item in out:
        item["alone"] = sum(1 for x in out if x["time"] == item["time"]) == 1
    return out


SUGGESTION_LINE = re.compile(r"^- +(\S.*)$")
SUGGESTIONS_MAX = 3


def suggestions(text):
    """The prompt chips: the first SUGGESTIONS_MAX "- <prompt text>" lines of the manager's suggestions.md (dupes
    dropped, each at most 200 characters); a missing or empty file gives none."""
    out = []
    for line in (text or "").split("\n"):
        m = SUGGESTION_LINE.match(line.strip())
        t = " ".join(m.group(1).split())[:200] if m else ""
        if t and t not in out:
            out.append(t)
        if len(out) == SUGGESTIONS_MAX:
            break
    return out


FUTURE_SLACK = 10  # minutes: a stamp this much ahead of now is "just now" (the manager rounds up, clocks drift)


def minutes_since(hhmm, now=None):
    """Whole minutes from a queue line's HH:MM (laptop time) to now (the container runs in the laptop's zone, TZ in
    compose.yaml); a stamp more than FUTURE_SLACK minutes ahead is yesterday's, a stamp slightly ahead is 0 (before,
    15:45 read at 15:44 said "23 h 59 min ago"). None when unreadable."""
    try:
        h, m = (int(x) for x in hhmm.split(":"))
    except (ValueError, AttributeError):
        return None
    now = now or datetime.datetime.now()
    d = (now.hour * 60 + now.minute - h * 60 - m) % 1440
    return 0 if d > 1440 - FUTURE_SLACK else d


def ago_words(minutes):
    """ "just now", "12 min ago", "2 h 5 min ago"."""
    if minutes is None:
        return ""
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return "{} min ago".format(minutes)
    return "{} h{} ago".format(minutes // 60, " {} min".format(minutes % 60) if minutes % 60 else "")


def queue_answer(all_answers, item):
    """The newest answers.md line for a queue item: by its key, or by the bare time when no other line shares it."""
    return latest_answer(all_answers, "queue " + item["key"]) or (
        latest_answer(all_answers, "queue " + item["time"]) if item.get("alone", True) else None)


def capital(text):
    return text[:1].upper() + text[1:]


def capacity_reason(reason):
    """capacity.sh's PAUSE reason ("workers 8 >= 8", "load5 15.2 > 14") as words."""
    if reason.startswith("workers"):
        return "every slot is in use"
    if reason.startswith("load"):
        return "the laptop is busy"
    if reason.startswith("free"):
        return "memory is low"
    if "golangci" in reason:
        return "a lint run holds the machine"
    return reason


def capacity(text, settings=None):
    """key=value pairs from capacity.sh, plus a sentence a person can read. With settings, the verdict is worked out
    again against the thresholds in Settings (max workers, load5, free memory), since the bridge only knows its env."""
    kv = dict(re.findall(r"(\w+)=(\S+)", text))
    verdict = text.split("verdict=", 1)[1].strip() if "verdict=" in text else ""
    out = {
        "workers": kv.get("workers", "?"), "max": kv.get("max_workers", "?"), "load": kv.get("load5", "?"),
        "cores": kv.get("cores", "?"), "free": kv.get("free", "?"),
        "ok": verdict.startswith("SPAWN_OK"),
        "reason": capacity_reason(verdict.split("(", 1)[1].rstrip(")")) if "(" in verdict else "",
    }
    if not settings:
        return out
    try:
        workers, load, cores = int(out["workers"]), float(out["load"]), int(out["cores"])
        free = int(str(out["free"]).rstrip("G"))
    except ValueError:
        return out
    top = settings["max_workers"]
    load_max = settings["load5_max"] or cores
    why = []
    if load > load_max:
        why.append("load5 {} > {}".format(out["load"], load_max))
    if free < settings["mem_min_gb"]:
        why.append("free {}G < {}G".format(free, settings["mem_min_gb"]))
    if workers >= top:
        why.append("workers {} >= {}".format(workers, top))
    out.update(max=str(top), ok=not why, reason=capacity_reason("; ".join(why)) if why else "")
    return out


# ---------------------------------------------------------------- workers

def repo_of(cwd):
    m = REPO_IN_CWD.search(cwd or "")
    return m.group(1) if m else ""


def pr_links(text, repo):
    out = []
    for n in dict.fromkeys(PR_REF.findall(text or "")):
        out.append({"n": n, "url": "https://github.com/{}/{}/pull/{}".format(GITHUB_ORG, repo, n) if repo else ""})
    return out


def split_check(cell):
    """('20:25', 'PR #2004 head ...') from a ledger "last check" cell."""
    m = TIME_PREFIX.match(cell or "")
    return (m.group(1), cell[m.end():].strip()) if m else ("", (cell or "").strip())


def workers(live, everything, ledger_sections, ignore=("ow-ui-relay",)):
    """Background sessions joined with the ledger. Returns (manager, live workers, finished)."""
    rows = {r.get("name", ""): r for r in table(ledger_sections.get("Live sessions", ""))}
    roster = {r.get("project", ""): r for r in table(ledger_sections.get("Roster", ""))}
    ref = manager_ref(ledger_sections)
    manager = find_manager(live, ref)
    live_ids = {s.get("sessionId") for s in live}
    out, finished = [], []
    for s in sorted(live, key=lambda r: int(r.get("startedAt") or 0)):
        name = s.get("name", "")
        if s.get("kind") != "background" or s is manager or is_stray(s, ref[0]):
            continue  # a stray manager fork is no task: Settings offers to remove it
        if name in ignore:
            continue
        out.append(_worker(s, rows.get(name), roster))
    for s in sorted(everything, key=lambda r: int(r.get("startedAt") or 0), reverse=True):
        if (s.get("kind") == "background" and s.get("sessionId") not in live_ids and s.get("name") not in ignore
                and not is_stray(s, ref[0])):
            finished.append({"name": s.get("name", ""), "id": s.get("id") or s.get("sessionId", "")[:8],
                             "state": s.get("state", "") or "finished", "started": s.get("startedAt")})
    return manager, out, finished


def _worker(s, row, roster):
    row = row or {}
    cwd = s.get("cwd", "")
    title = row.get("title", "")
    repo = repo_of(cwd)
    if " - " in title:
        repo_from_title, title = title.split(" - ", 1)
        repo = repo or repo_from_title.strip()
    project = row.get("project", "")
    # generated ledger (bin/render-ledger.sh): the manager's "now" cell, else the worker's last activity time;
    # an older hand-written ledger: "last check"
    when, check = split_check(row.get("now") or row.get("last check", ""))
    when = when or row.get("active", "")
    status = {"busy": "working", "waiting": "waiting", "idle": "idle"}.get(s.get("status", ""), "working")
    roster_status = roster.get(project, {}).get("status", "")
    if roster_status.startswith("blocked") or row.get("blocked-on", "").strip() not in ("", "-"):
        status = "blocked"
    return {
        "name": s.get("name", ""), "id": s.get("id") or s.get("sessionId", "")[:8],
        "session_id": s.get("sessionId", ""), "title": capital(title.strip() or project or s.get("name", "")),
        "project": project, "repo": repo, "cwd": cwd, "started": s.get("startedAt"),
        "status": status, "check": check, "check_time": when, "goal": row.get("goal", ""),
        "model": row.get("model", ""), "prs": pr_links(check, repo), "known": bool(row),
    }


# ---------------------------------------------------------------- projects

def parse_row(row):
    """A projects.md row split into what the page shows."""
    fields = [f.strip() for f in row[2:].split(" | ")]
    fields += [""] * (4 - len(fields))
    project, goal, source, rest = fields[0], fields[1], fields[2], " | ".join(fields[3:])
    date = ""
    m = DONE_DATE.match(project)
    if m:
        date, project = m.group(0).strip(), project[m.end():]
    notes = re.findall(r"\(([^()]*)\)", rest)
    tags_text = re.sub(r"\s*\([^()]*\)", "", rest).strip()
    tags = []
    for part in re.split(r"\s+(?=#)", tags_text):
        part = part.strip()
        if not part:
            continue
        word, _, value = part.lstrip("#").partition(" ")
        tags.append({"key": word, "value": value.strip(), "raw": part})
    flags = [n[5:].strip() for n in notes if n.startswith("flag:")]
    done = [n[5:].strip() for n in notes if n.startswith("done:")]
    other = [n for n in notes if not n.startswith(("flag:", "done:"))]
    return {"project": project, "goal": goal, "source": source, "date": date, "tags": tags,
            "flags": flags, "done": done, "notes": other,
            "blocked": next((t["value"] or "blocked" for t in tags if t["key"] == "blocked"), "")}


# ---------------------------------------------------------------- history

def notify_entries(body):
    out = []
    for line in body.split("\n"):
        m = NOTIFY_LINE.match(line.strip())
        if m:
            out.append({"date": m.group(1), "time": m.group(2), "kind": "note", "text": m.group(3).strip()})
    return out


def decision_entries(text, section=None):
    """Dated entries from decisions.md in file order; only one "## " section when section is given.

    Answers usually end with a parenthetical such as "(owner 20:30)"; that time places them
    on the timeline."""
    out = []
    body = sections(text).get(section, "") if section else text
    for line in body.split("\n"):
        m = DECISION_LINE.match(line.strip())
        if m:
            said = DECISION_TIME.search(m.group(3))
            when = said.group(2).zfill(5) if said else ""
            out.append({"date": m.group(1), "time": when, "kind": "decision", "project": m.group(2).strip(),
                        "text": m.group(3).strip(), "by": said.group(1) if said else ""})
    return out


def answered(item, decisions):
    """A decisions.md line answers the queue item by its key, or by the bare time when no other line shares it."""
    marks = [ANSWER_MARK.format(item.get("key") or item["time"]) + ")"]
    if item.get("key") and item.get("alone", True):
        marks.append(ANSWER_MARK.format(item["time"]) + ")")
    return any(d["project"] == item["project"] and any(m in d["text"] for m in marks) for d in decisions)


def stamp_decision(text, now, queue_time=""):
    """the owner's decision as decisions.md writes them: "<text> (owner HH:MM[, answer to the T queue item])"."""
    text = " ".join(text.split())
    if not text:
        return text
    note = "owner " + now
    if queue_time:
        note += ", " + ANSWER_MARK.format(queue_time)
    return "{} ({})".format(text, note)


# ---------------------------------------------------------------- formatting

def age(ms, now=None):
    if not ms:
        return ""
    now = now if now is not None else datetime.datetime.now().timestamp() * 1000
    mins = max(0, int((now - ms) / 60000))
    if mins < 1:
        return "just now"
    if mins < 60:
        return "{} min".format(mins)
    if mins < 48 * 60:
        return "{} h {} min".format(mins // 60, mins % 60) if mins % 60 else "{} h".format(mins // 60)
    return "{} days".format(mins // 1440)


def day_label(date, today=None, plain=False):
    today = today or datetime.date.today()
    d = datetime.date.fromisoformat(date)
    if plain:
        return d.strftime("%A %-d %B")
    if d == today:
        return "Today"
    if d == today - datetime.timedelta(days=1):
        return "Yesterday"
    return d.strftime("%-d %b %Y")


def events(text):
    """events.sh output -> (last activity, [{kind, tool, text}] newest first)."""
    last, out = "", []
    for line in text.split("\n"):
        if line.startswith("last_activity="):
            last = line.split("=", 1)[1].strip()
            continue
        if line.startswith("transcript=") or not line.strip():
            continue
        kind, _, rest = line.partition(" ")
        rest = rest.strip()
        if kind == "TOOL_USE":
            tool, _, args = rest.partition(" ")
            out.append({"kind": "tool", "tool": tool, "text": tool_summary(args.strip())})
        elif kind == "RESULT":
            out.append({"kind": "result", "tool": "", "text": rest})
        elif kind == "ASSISTANT":
            out.append({"kind": "said", "tool": "", "text": rest})
        elif kind == "USER":
            out.append({"kind": "user", "tool": "", "text": rest})
        elif out:
            out[-1]["text"] += " " + line.strip()
        else:
            out.append({"kind": "note", "tool": "", "text": line.strip()})
    out.reverse()
    return last, out


TOOL_FIELDS = ("description", "file_path", "command", "pattern", "query", "url", "message", "prompt", "to")


def tool_summary(args):
    """The one field of a (possibly clipped) tool-input JSON a person wants to read."""
    for field in TOOL_FIELDS:
        m = re.search(r'"{}":\s*"((?:[^"\\]|\\.)*)'.format(field), args)
        if m and m.group(1).strip():
            value = m.group(1).replace('\\"', '"').replace("\\n", " ").replace("\\\\", "\\")
            return value + ("" if args.rstrip().endswith("}") else "...")
    return args


def sentence(msg):
    """An error message as a sentence: capital first letter, final full stop."""
    msg = " ".join(str(msg).split())
    if not msg:
        return "Something went wrong."
    msg = msg[0].upper() + msg[1:]
    return msg if msg[-1] in ".!?" else msg + "."


# ---------------------------------------------------------------- links: PRs and tickets

# where a ticket opens: OW_TRACKER_URL plus the key, else a search in the organisation
TRACKER_BROWSE = os.environ.get("OW_TRACKER_URL") or "https://github.com/search?type=issues&q=org%3A{}+".format(GITHUB_ORG)
# which words are tickets: OW_TRACKER_PREFIXES="SHOP,OPS", else CAPITALS-number that is no well known standard
_PREFIXES = [p.strip() for p in (os.environ.get("OW_TRACKER_PREFIXES") or "").split(",") if p.strip()]
KEY = r"(?:{})-\d{{1,6}}".format("|".join(re.escape(p) for p in _PREFIXES) or
                                r"(?!(?:UTF|SHA|ISO|RFC|HTTP|TLS|CVE|AES|RSA|WCAG|IP)-)[A-Z][A-Z0-9]{1,9}")
TRACKER_KEY = re.compile(r"\b(" + KEY + r")\b")
# OW_REPO_ALIASES="ui=shop-ui,api=shop-api,web-ui=shop-ui": the short names the manager writes for a repository. A name
# with a hyphen is one everywhere, a single word ("ui") only right before a PR number (_mention_re)
_ALIASES = dict(p.split("=", 1) for p in (os.environ.get("OW_REPO_ALIASES") or "").lower().replace(" ", "").split(",") if "=" in p)
REPO_ALIASES = {k: v for k, v in _ALIASES.items() if "-" in k}
REPO_SHORT = {k: v for k, v in _ALIASES.items() if "-" not in k}
# the repositories a PR number may follow in prose: OW_REPOS, the aliases and the folders the bridge finds (use_repos)
REPOS = {r.strip().lower() for r in (os.environ.get("OW_REPOS") or "").split(",") if r.strip()} | set(_ALIASES.values())


def use_repos(names):
    REPOS.update(n.lower() for n in names)


PAREN = re.compile(r"\([^()]*\)")


def tracker_keys(text):
    return list(dict.fromkeys(TRACKER_KEY.findall(text or "")))


def tracker_url(key):
    return TRACKER_BROWSE + key


def repo_name(name):
    """The GitHub repo a short or differently cased name means (OW_REPO_ALIASES), in any case; any other name is
    returned as it is."""
    low = (name or "").strip().lower()
    if low in REPOS:
        return low
    return REPO_SHORT.get(low) or REPO_ALIASES.get(low) or name


REPO_WORD = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


def real_repo(name):
    """repo_name(name) when it can be a GitHub repo, else "": a row's "#repo ." (the workspace root) or any other
    path-like value names no repo, so a PR under it gets no link rather than github.com/example/./pull/N."""
    name = (name or "").strip()
    return repo_name(name) if REPO_WORD.match(name) and not set(name) <= {"."} else ""


PR_REF_LINE = re.compile(r"^(.+?) PR #(\d+)$")


def pr_ref(ref):
    """An approval's ref ("<repo> PR #<n>") with the full repo name: "JOB PR #2001" is "shop-jobs PR #2001"."""
    m = PR_REF_LINE.match(ref or "")
    return "{} PR #{}".format(repo_name(m.group(1)), m.group(2)) if m else ref


def pr_url(repo, n):
    repo = real_repo(repo)
    return "https://github.com/{}/{}/pull/{}".format(GITHUB_ORG, repo, n) if repo else ""


def _mention_re(repos):
    names = sorted(set(repos) | set(REPO_ALIASES), key=len, reverse=True)
    alt = "|".join(re.escape(n) for n in names) or "(?!)"
    short = "|".join(re.escape(n) for n in sorted(REPO_SHORT)) or "(?!)"
    return re.compile(r"github\.com/{}/(?P<urepo>[\w.-]+)/pull/(?P<un>\d+)|(?<![\w./-])(?P<repo>(?i:{})(?![\w-])|"
                      r"(?i:{})(?=\s*#\d|\s+PRs? #))|"
                      r"\bPRs? #(?P<n1>\d{{2,6}})\b|(?<![\w&/-])#(?P<n2>\d{{3,6}})\b".format(GITHUB_ORG, alt, short))


def _clause_state(clause):
    low = clause.lower()
    if re.search(r"\bmerged\b|\bin dev\b|\bmerge commit\b", low):
        return "merged"
    if re.search(r"\bclosed\b|\babandoned\b", low):
        return "closed"
    return "open"


def pr_mentions(text, repos, default_repo="", task="", source="", date="", time="", strict=False):
    """Every PR reference in text: [{repo, n, explicit, state_hint, task, source, date, time}].

    A number takes the closest repo name before it on the same line (a comma list carries the
    last repo forward inside one clause), else default_repo (the task's #repo or the journal's repo). state_hint
    comes from the words around it (merged / closed / open) and only matters when gh is not
    reachable."""
    rx = _mention_re(repos)
    default_repo = real_repo(default_repo)  # a mention qualified by its own repo word wins over it below
    out = []
    for line in (text or "").split("\n"):
        flat = PAREN.sub(lambda m: m.group(0) if "#" in m.group(0) else "", line)
        for clause in re.split(r";\s+|\.\s+", flat):
            repo, explicit = default_repo, False
            hint = _clause_state(clause)
            for m in rx.finditer(clause):
                if m.group("urepo"):
                    repo, explicit = repo_name(m.group("urepo")), True
                    out.append({"repo": repo, "n": int(m.group("un")), "explicit": True, "state_hint": hint, "task": task,
                                "source": source, "date": date, "time": time})
                    continue
                if m.group("repo"):
                    repo, explicit = repo_name(m.group("repo")), True
                    continue
                if strict and not m.group("n1"):
                    continue  # a bare "#2005" is usually a dependency or a neighbour, not this task's PR
                n = m.group("n1") or m.group("n2")
                out.append({"repo": repo, "n": int(n), "explicit": explicit, "state_hint": hint, "task": task,
                            "source": source, "date": date, "time": time})
    return out


def first_repo(text, repos):
    rx = _mention_re(repos)
    for m in rx.finditer(text or ""):
        if m.group("urepo"):
            return repo_name(m.group("urepo"))
        if m.group("repo"):
            return repo_name(m.group("repo"))
    return ""


def pr_registry(mentions):
    """Mentions folded into one entry per (repo, number).

    A number seen only without a repo, or only under a guessed repo, takes the repo it is
    named with explicitly elsewhere; what stays unknown is kept (repo "") so nothing is
    dropped."""
    explicit = {}
    for m in mentions:
        if m["explicit"] and m["repo"]:
            explicit.setdefault(m["n"], set()).add(repo_name(m["repo"]))
    reg = {}
    for m in mentions:
        repo = real_repo(m["repo"])
        if not m["explicit"] and m["n"] in explicit and repo not in explicit[m["n"]]:
            known = explicit[m["n"]]
            if len(known) == 1:
                repo = next(iter(known))
        key = (repo, m["n"])
        e = reg.setdefault(key, {"repo": repo, "n": m["n"], "url": pr_url(repo, m["n"]), "tasks": [], "sources": [],
                                 "hint": "open", "first": "", "explicit": False})
        if m["task"] and m["task"] not in e["tasks"]:
            e["tasks"].append(m["task"])
        if m["source"] and m["source"] not in e["sources"]:
            e["sources"].append(m["source"])
        e["explicit"] = e["explicit"] or m["explicit"] or bool(repo)
        rank = {"open": 0, "closed": 1, "merged": 2}
        if rank[m["state_hint"]] > rank[e["hint"]]:
            e["hint"] = m["state_hint"]
        stamp = (m["date"] + " " + m["time"]).strip()
        if stamp and (not e["first"] or stamp < e["first"]):
            e["first"] = stamp
    return list(reg.values())


def utc_to_local(iso):
    """gh's UTC "2026-10-22T19:08:35Z" as local "2026-10-22 22:08"."""
    if not iso:
        return ""
    try:
        t = datetime.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone()
    except ValueError:
        return ""
    return t.strftime("%Y-%m-%d %H:%M")


def apply_gh(entries, gh):
    """Overlay gh pr view results ({"repo:n": {...}}) on registry entries; gh's state wins."""
    for e in entries:
        info = gh.get("{}:{}".format(e["repo"], e["n"])) if e["repo"] else None
        e["title"], e["merged_at"], e["merge_commit"], e["checked"] = "", "", "", False
        e["created_at"], e["checks"] = "", None
        if info and not info.get("error"):
            e["checked"] = True
            e["state"] = {"OPEN": "open", "MERGED": "merged", "CLOSED": "closed"}.get(info.get("state", ""), e["hint"])
            e["draft"] = info.get("draft", False)
            e["title"] = info.get("title", "")
            e["url"] = info.get("url") or e["url"]
            e["merged_at"] = utc_to_local(info.get("merged_at", ""))
            e["closed_at"] = utc_to_local(info.get("closed_at", ""))
            e["created_at"] = utc_to_local(info.get("created_at", ""))
            e["checks"] = info.get("checks") or None
            e["merge_commit"] = info.get("merge_commit", "")
            e["base"] = info.get("base", "")
        else:
            e["state"] = e["hint"]
            e["error"] = (info or {}).get("error", "") if e["repo"] else "repo unknown"
    # A guess that gh could not find, when the number is also known under a real repo, was a wrong guess.
    real = {e["n"] for e in entries if e["checked"]}
    return [e for e in entries if e["checked"] or e["n"] not in real]


def pr_sort_key(e):
    order = {"open": 0, "merged": 1, "closed": 2}
    when = e.get("merged_at") or e.get("closed_at") or e.get("first") or ""
    return (order.get(e["state"], 3), "" if e["state"] == "open" else "~" + when, -e["n"])


# ---------------------------------------------------------------- answers.md and tracker-requests.md

# the first status is the UI's "pending"; a line the manager wrote itself (an answer typed in its console) may start at
# "taken": it still answers its item, so the item closes without waiting for the manager to drop the queue line
ANSWER_LINE = re.compile(r"^- (\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}) \| (answer|approval|comment) \| ([^|]*) \| (.*?) \| re: ([^|]*?) "
                         r"(?:\| attachments: ([^|]*?) )?\| status: ([^|]*?)((?: \| status: [^|]*)*)\s*$")
TRACKER_REQ_LINE = re.compile(r"^- (\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}) \| ([^|]*?) \| status: requested((?: \| status: [^|]*)*)\s*$")
LATER_STATUS = re.compile(r"\| status: ([^|]*)")


def answers(text):
    """answers.md lines: [{date, time, kind, task, text, re, pending, taken, line}] in file order."""
    out = []
    for line in (text or "").split("\n"):
        m = ANSWER_LINE.match(line)
        if not m:
            continue
        statuses = [m.group(8).strip()] + [s.strip() for s in LATER_STATUS.findall(m.group(9) or "")]
        out.append({"date": m.group(1), "time": m.group(2), "kind": m.group(3), "task": m.group(4).strip(),
                    "text": m.group(5).strip(), "re": pr_ref(m.group(6).strip()), "pending": statuses == ["pending"],
                    "status": statuses[-1], "attachments": split_paths(m.group(7)), "line": line})
    return out


def tracker_requests(text):
    out = []
    for line in (text or "").split("\n"):
        m = TRACKER_REQ_LINE.match(line)
        if not m:
            continue
        later = [s.strip() for s in LATER_STATUS.findall(m.group(4) or "")]
        last = later[-1] if later else "requested"
        key = tracker_keys(last)
        out.append({"date": m.group(1), "time": m.group(2), "task": m.group(3).strip(), "status": last,
                    "done": last.startswith("done"), "key": key[0] if key else "", "line": line})
    return out


def split_paths(value):
    """The attachments field ("a, b") as a list of paths."""
    return [p.strip() for p in (value or "").split(",") if p.strip()]


def state_rel(path, state_host):
    """A host path written into a line, relative to the state folder again ("" when it lies elsewhere)."""
    root = (state_host or "").rstrip("/") + "/"
    return path[len(root):] if state_host and path.startswith(root) else ""


def latest_answer(all_answers, ref):
    """The newest answers.md line for a reference (queue item, PR or blocked task)."""
    hits = [a for a in all_answers if a["re"] == ref]
    return hits[-1] if hits else None


# ---------------------------------------------------------------- tasks

def row_tracker(p):
    """The row's own card: only the keys of its #tracker tag (a key merely mentioned in the goal or source is another
    card, so a task line never shows it as a chip)."""
    return list(dict.fromkeys(t["value"].split()[0] for t in p["tags"] if t["key"] == "tracker" and t["value"]))


def task_tracker(p):
    """Ticket keys on a task row: the #tracker tag first, then any key in the source or goal."""
    tagged = [t["value"].split()[0] for t in p["tags"] if t["key"] == "tracker" and t["value"]]
    return list(dict.fromkeys(tagged + tracker_keys(p["source"]) + tracker_keys(p["goal"])))


def task_repo(p):
    return next((t["value"].split()[0] for t in p["tags"] if t["key"] == "repo" and t["value"]), "")


def task_grants(p):
    return [t["value"] for t in p["tags"] if t["key"] == "grant"]


def is_dormant(p, today=None):
    today = (today or datetime.date.today()).isoformat()
    for t in p["tags"]:
        if t["key"] == "todo":
            m = re.search(r"@(\d{4}-\d{2}-\d{2})", t["value"])
            if m and m.group(1) > today:
                return True
    return False


def done_within(p, hours, now=None):
    """True when a Done row's date prefix ("2026-10-22 22:17" or "2026-10-22") is within the last hours."""
    if not p["date"]:
        return False
    now = now or datetime.datetime.now()
    try:
        stamp = datetime.datetime.strptime(p["date"], "%Y-%m-%d %H:%M")
    except ValueError:
        try:
            stamp = datetime.datetime.strptime(p["date"], "%Y-%m-%d") + datetime.timedelta(hours=23, minutes=59)
        except ValueError:
            return False
    return now - datetime.timedelta(hours=hours) <= stamp <= now + datetime.timedelta(minutes=5)


def age_short(ms, now=None):
    """Compact age for the mono worker list: 4m, 2h05, 3d."""
    if not ms:
        return "-"
    now = now if now is not None else datetime.datetime.now().timestamp() * 1000
    mins = max(0, int((now - ms) / 60000))
    if mins < 60:
        return "{}m".format(mins)
    if mins < 48 * 60:
        return "{}h{:02d}".format(mins // 60, mins % 60)
    return "{}d".format(mins // 1440)


# ---------------------------------------------------------------- inbox.md (ideas for the manager)

INBOX_LINE = re.compile(r"^- (\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}) \| (.*?)(?: \| attachments: ([^|]*?))?( \| tracker: yes)? "
                        r"\| status: new((?: \| status: [^|]*)*)\s*$")
INBOX_TAKEN = re.compile(r"taken (\d{1,2}:\d{2})(?:,\s*task:\s*(.+))?$")
INBOX_ANSWERED = re.compile(r"answered (\d{1,2}:\d{2})(?:,\s*(.*))?$")
IDEA_START_KEEP = datetime.timedelta(minutes=30)   # a taken idea with no task row: "starting" this long, then Done
IDEA_ANSWER_KEEP = datetime.timedelta(hours=24)   # an answered idea is a Need you info item until closed, this long at most


def inbox(text):
    """inbox.md lines: [{date, time, text, new, status, taken_time, task, answered_time, answer, attachments, tracker,
    line}] in file order. The manager's statuses: taken HH:MM, task: <row>; declined HH:MM, <why>; answered HH:MM,
    <text> (a question answered without a task)."""
    out = []
    for line in (text or "").split("\n"):
        m = INBOX_LINE.match(line)
        if not m:
            continue
        later = [s.strip() for s in LATER_STATUS.findall(m.group(6) or "")]
        closed = [x for x in later if x.startswith("closed")]  # the UI's Close on an answered idea (info item)
        later_m = [x for x in later if not x.startswith("closed")]
        last = later_m[-1] if later_m else "new"
        t = INBOX_TAKEN.match(last)
        a = INBOX_ANSWERED.match(last)
        out.append({"date": m.group(1), "time": m.group(2), "text": m.group(3).strip(), "new": not later,
                    "status": last, "taken_time": t.group(1) if t else "", "task": (t.group(2) or "").strip() if t else "",
                    "answered_time": a.group(1) if a else "", "answer": (a.group(2) or "").strip() if a else "",
                    "attachments": split_paths(m.group(4)), "tracker": bool(m.group(5)), "closed": bool(closed), "line": line})
    return out


def idea_task(text, names):
    """The projects.md row an idea's "task: <text>" names: the exact row name, else the longest row name the text
    starts with followed by " (" or ":" ("overwatch ui (item 6: ...)" is the row "overwatch ui"), else ""."""
    if not text:
        return ""
    if text in names:
        return text
    hits = [n for n in names if n and (text.startswith(n + " (") or text.startswith(n + ":"))]
    return max(hits, key=len) if hits else ""


def _idea_at(it, hhmm):
    """The datetime of a status HH:MM written on an idea's line: its day, or the next one when the time is earlier."""
    try:
        at = datetime.datetime.strptime("{} {}".format(it["date"], hhmm), "%Y-%m-%d %H:%M")
        made = datetime.datetime.strptime("{} {}".format(it["date"], it["time"]), "%Y-%m-%d %H:%M")
    except ValueError:
        return None
    return at + datetime.timedelta(days=1) if at < made else at


def idea_placeholders(ideas, tasks, today, now):
    """Ideas taken today whose task is no row: (starting placeholders younger than IDEA_START_KEEP, older ones that
    count as handled). One per task text."""
    seen, starting, handled = set(), [], []
    for it in ideas:
        t = it["task"]
        if not t or it["new"] or it["date"] != today or t in tasks or t in seen:
            continue
        seen.add(t)
        at = _idea_at(it, it["taken_time"])
        (starting if at is None or now - at < IDEA_START_KEEP else handled).append(it)
    return starting, handled


def answered_ideas(ideas, now):
    """Ideas the manager answered without a task in the last IDEA_ANSWER_KEEP that the owner has not closed yet, oldest
    first (each is an info item in Need you)."""
    out = []
    for it in ideas:
        at = _idea_at(it, it["answered_time"]) if it.get("answered_time") else None
        if at is not None and not it.get("closed") and now - at < IDEA_ANSWER_KEEP:
            out.append(it)
    return out


def slug(text, limit=60):
    return "".join(c if c.isalnum() else "-" for c in (text or "").lower()).strip("-")[:limit]


REDEPLOY_PREFIX = "ow-redeploy-"
DEPLOY_REPO_WORD = {v: k for k, v in REPO_SHORT.items()}


def is_redeploy(name):
    """The pool's dev redeploy worker (bin/spawn.sh --redeploy names it ow-redeploy-HHMM): infrastructure, not a task
    of the owner's, so it takes no slot and shows as a deploy strip, never as a Running row."""
    return (name or "").startswith(REDEPLOY_PREFIX)


def deploy_facts(name, notify_text, journal_text):
    """What a live redeploy worker is doing, from the manager's spawn line ("spawned <name> on dev redeploy
    shop-jobs=<sha>,...") and the worker's journal (the first "PR #<n>"): {"pins": "job e4a787d, api e4ca96a",
    "pr": "10536"}, each "" when unknown."""
    pins = ""
    m = re.search(r"spawned " + re.escape(name or "") + r" on dev redeploy (\S+)", notify_text or "")
    if m:
        parts = []
        for pin in m.group(1).split(","):
            repo, _, sha = pin.partition("=")
            parts.append("{} {}".format(DEPLOY_REPO_WORD.get(repo, repo), sha[:7]).strip())
        pins = ", ".join(p for p in parts if p)
    pr = re.search(r"\bPR #(\d+)", journal_text or "")
    return {"pins": pins, "pr": pr.group(1) if pr else ""}


def journal_slug(task):
    """The journal file stem a worker gets for its task, the spawn script's convention (bin/spawn.sh): runs of
    non-alphanumerics become one dash, nothing is cut. Unlike slug(), long task names keep their whole name, so the
    journal of a task with a 60-character-plus name still matches it."""
    return re.sub(r"[^a-z0-9]+", "-", (task or "").lower()).strip("-")


def task_slugs(names):
    """{task name: its /task/ slug}, unique: the 60-character slug when no other task shares it; when several do
    (names that differ only after 60 characters), each takes its slug from the whole name, and only names whose whole
    slugs are still equal get -2, -3 in row order. The shared 60-character slug of old links then belongs to nobody:
    server.task_page redirects it to the first task that had it, as the old lookup picked."""
    names = list(names)
    base = {}
    for n in names:
        base.setdefault(slug(n), []).append(n)
    out, used = {}, set()
    for n in names:
        s = slug(n) if len(base[slug(n)]) == 1 else slug(n, None)
        cand, i = s, 1
        while cand in used or (cand != slug(n) and cand in base):
            i += 1
            cand = "{}-{}".format(s, i)
        used.add(cand)
        out[n] = cand
    return out


# ---------------------------------------------------------------- session facts (read passively from transcripts)

SESSION_ID_NEAR_NAME = re.compile(r"\b([a-z0-9][a-z0-9-]{2,40}) \(([0-9a-f]{8})\)")


def session_ids(text):
    """{worker name: short id} from ledger lines such as "worker api-svc-ops-gates-2 (e4cc9f56) spawned"."""
    return {m.group(1): m.group(2) for m in SESSION_ID_NEAR_NAME.finditer(text or "")}


CONTEXT_WINDOW = 1000000  # every current Claude model; per-model exceptions go in WINDOWS
WINDOWS = {}


def context_load(facts):
    """(tokens, window, percent) of the last turn: input + cache read + cache write against the model's window."""
    last = (facts or {}).get("last") or {}
    used = sum(last.get(k, 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
    window = WINDOWS.get((facts or {}).get("model", ""), CONTEXT_WINDOW)
    return used, window, 100.0 * used / window


# ---------------------------------------------------------------- v4: a task and its worker are one thing

STATE_ORDER = ("waiting", "running", "starting", "queued", "parked", "done")
STATE_WORD = {"waiting": "needs you", "running": "running", "starting": "starting", "queued": "queued", "parked": "parked",
              "done": "done"}
STATE_DOT = {"waiting": "waiting", "running": "working", "starting": "starting", "queued": "idle", "parked": "idle",
             "done": "done"}
HEX_SHA = re.compile(r"\s*\(?\b(?:head |sha |dev |as |at )?(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b\)?")


def task_state(section, p, has_worker, open_needs, starting=""):
    """One word for a projects.md row: waiting (for the owner), done, parked, running (live worker), starting (the
    manager took it and is getting its worker going: starting is the reason) or queued (no start under way, or the
    manager's "(queued: ...)" note, which leaves starting empty). An open need wins over the
    row's section and its worker: a Done or Parked row that still waits for the owner is waiting until it is answered.
    open_needs: only what the manager puts to the owner (reaches_owner); a #blocked row is the manager's to chase and
    shows on its task page, so it does not make the task waiting."""
    if open_needs:
        return "waiting"
    if section == "done":
        return "done"
    if section == "parked":
        return "parked"
    if has_worker:
        return "running"
    return "starting" if starting else "queued"


QUEUED_AFTER = re.compile(r"after\s+([^,]+?)\s*(?:,\s*(.*))?$", re.I | re.S)


def queued_note(p):
    """The manager's note on an Active row it cannot staff yet (its repo is busy or the row depends on another):
    "(queued: after <KEY or row>, <why>)" -> {"after": "<KEY or row>", "why": "<why>"}; None without one. The note
    makes the task queued however it was taken, never starting."""
    for n in p.get("notes", []):
        if n[:7].lower() != "queued:":
            continue
        body = " ".join(n[7:].split())
        m = QUEUED_AFTER.match(body)
        if m:
            return {"after": m.group(1), "why": m.group(2) or ""}
        return {"after": "", "why": body}
    return None


def queued_waits(after, tasks):
    """What a queued task waits for, from the note's "after" text: [{"label", "task", "key"}], one per ticket in it
    (the task is the row whose own card that is: its #tracker tag, else its first key), else the row it names. tasks:
    {task name: parsed row}; "task" is "" when no row matches."""
    keys = tracker_keys(after)
    if keys:
        own = {}
        for t, p in tasks.items():
            mine = task_tracker(p)
            if mine:
                own.setdefault(mine[0], t)
        return [{"label": k, "task": own.get(k, ""), "key": k} for k in keys]
    name = after.strip().strip("'\"`")
    if not name:
        return []
    low = name.lower()
    task = next((t for t in tasks if t.lower() == low), "")
    return [{"label": name, "task": task, "key": ""}]


def queued_line(q):
    """One line for a queued task: "after <what> · <why>"."""
    if not q:
        return ""
    return " · ".join(x for x in ("after " + q["after"] if q["after"] else "", q["why"]) if x)


ROSTER_TIME = re.compile(r"\b(\d{1,2}):(\d{2})\)?\s*$")


def start_reason(roster_status, from_idea=False, now=None):
    """Why an Active task without a live worker is not running yet, from its ledger Roster status; "" = queued.

    The manager writes "prompt written ... spawn next" while it prepares the worker and "active (worker <id>, HH:MM)"
    once it launched it. from_idea: the task is what an inbox idea became today (the manager may not have written
    its Roster row yet)."""
    s = " ".join((roster_status or "").lower().split())
    if s.startswith(("done", "parked", "idle", "interrupted", "blocked-external")):
        return ""
    if "capacity" in s:
        return "waiting for capacity"
    if s.startswith("blocked-on-owner") or "waiting for you" in s or "waiting for owner" in s:
        return "waiting for you"
    if "prompt" in s or "spawn" in s or "preparing" in s:
        return "preparing"
    if s.startswith("active"):
        # launched by the manager but no live session yet; after half an hour that is not "starting" any more
        m = ROSTER_TIME.search(s)
        if m:
            now = now or datetime.datetime.now()
            at = now.replace(hour=int(m.group(1)) % 24, minute=int(m.group(2)), second=0, microsecond=0)
            if at > now + datetime.timedelta(minutes=5):
                at -= datetime.timedelta(days=1)
            if now - at > datetime.timedelta(minutes=30):
                return ""
        return "launching"
    if not s and from_idea:
        return "preparing"
    return ""


ROW_WORKER = re.compile(r"\bworker ([a-z0-9][a-z0-9-]{0,23})\b")


def row_workers(p):
    """Session names a projects.md row names in its notes ("(... worker overwatch-ui-v5)")."""
    return [m.group(1) for n in p.get("notes", []) for m in ROW_WORKER.finditer(n)]


ROW_WORKER_ID = re.compile(r"\bworker ([a-z0-9][a-z0-9-]{0,63})[ ,]+\(?([0-9a-f]{8})\b")
RETIRED = re.compile(r"\bretired worker ([a-z0-9][a-z0-9-]{0,63}) \(([0-9a-f]{8})\)(?:; journal (\S+?\.md))?")


def past_workers(p, notify_text, journals=()):
    """[(name, id)] of a task's sessions that may be gone from claude agents (stopped and removed by the manager),
    newest first: the row's "(worker <name> <id>, ...)" notes, then the Notify log's "retired worker <name> (<id>);
    journal <file>" lines whose journal is one of the task's (journals). The bridge reads their transcripts from disk
    by name, so a Done task keeps its console, timeline and facts."""
    out = []
    for n in p.get("notes", []):
        out += [(m.group(1), m.group(2)) for m in ROW_WORKER_ID.finditer(n)]
    out += [(name, "") for name in row_workers(p)]
    retired = [m for m in RETIRED.finditer(notify_text or "") if m.group(3) and m.group(3).split("/")[-1] in journals]
    out += [(m.group(1), m.group(2)) for m in reversed(retired)]
    seen, uniq = {}, []
    for name, sid in out:
        if name not in seen:
            seen[name] = len(uniq)
            uniq.append([name, sid])
        elif sid and not uniq[seen[name]][1]:
            uniq[seen[name]][1] = sid
    return [tuple(x) for x in uniq]


def worker_name(task):
    """The session name a task's worker gets: the task slug, at most 24 characters, [a-z0-9-]."""
    name = re.sub(r"-+", "-", slug(task))[:24].strip("-")
    return name or "task"


def worker_task(name, task_names):
    """The task a session named after it belongs to (name, or name-2, name-3 for a later run)."""
    base = re.sub(r"-\d+$", "", name or "")
    for t in task_names:
        if worker_name(t) in (name, base):
            return t
    return ""


def next_free_name(base, taken):
    """base, base-2, base-3 ... (24 characters at most) not in taken."""
    if base not in taken:
        return base
    for i in range(2, 100):
        suffix = "-{}".format(i)
        cand = base[:24 - len(suffix)].rstrip("-") + suffix
        if cand not in taken:
            return cand
    return base


def last_line(events):
    """The newest console event as one short line (results are skipped: they are noise at a glance)."""
    for ev in reversed(events or []):
        kind = ev.get("kind")
        text = ""
        if kind == "said" or kind == "user":
            text = ev.get("text", "")
        elif kind == "tool":
            text = ev.get("desc") or "{} {}".format(ev.get("tool", ""), ev.get("text", ""))
        elif kind == "msg":
            text = "message from {}".format(ev.get("who", ""))
        text = " ".join(text.replace("*", "").replace("`", "").split())
        if text:
            return text[:160]
    return ""


def activity_line(status, events, last):
    """What a session does now, one line under its console. Working: the newest tool call and a short preview of its
    argument; waiting or idle: since when (the transcript's last activity, HH:MM); a stopped session: nothing."""
    since = (last or "")[11:16]
    if status == "working":
        for ev in reversed(events or []):
            if ev.get("kind") == "tool":
                arg = " ".join((ev.get("desc") or ev.get("text") or "").split())
                arg = arg if len(arg) <= 70 else arg[:69].rstrip() + "…"
                return "busy: {}{}".format(ev.get("tool", ""), " · " + arg if arg else "")
        return "busy"
    if status in ("waiting", "idle"):
        return "{} since {}".format(status, since) if since else status
    return ""


SESSION_STATUS = {"busy": "working", "waiting": "waiting", "idle": "idle"}


def strip_shas(text):
    """Text without commit sha fragments ("as e4f2f24e", "(head e40f5df3)"): noise for a person."""
    return " ".join(HEX_SHA.sub("", text or "").split())


def journal_pr_lines(text):
    """The lines of a task journal that may name its PRs: the State section and PR-READY / MERGED lines."""
    out, in_state = [], False
    for line in (text or "").split("\n"):
        if line.startswith("## "):
            in_state = line[3:].strip().lower() == "state"
            continue
        if in_state or "PR-READY" in line or "MERGED" in line:
            out.append(line)
    return "\n".join(out)


LIVE_JUDGEMENT = ("last check", "progress", "now", "next", "blocked-on")


def task_pr_mentions(ledger_sections, rows, journals, repos, match):
    """PR mentions that belong to a task, from the task sources only.

    rows: {task: (projects.md row, repo)}; journals: [(task, text)]; match: ledger project name -> task.
    The ledger digest, the notify log and decisions.md are never read for PR numbers: their prose names
    PRs that are not overwatch work."""
    out = []
    for row in table(ledger_sections.get("Live sessions", "")):
        title = row.get("title", "")
        t = match(row.get("project", "")) or worker_task(row.get("name", ""), list(rows))
        # the title's "<repo> - ..." names the repo when it is one ("JOB - ..."), not when it is a product ("Overwatch UI - ...")
        repo = repo_name(title.split(" - ", 1)[0].strip()) if " - " in title else ""
        if repo not in repos and repo not in REPOS:
            repo = rows.get(t, ("", ""))[1] if t else ""
        # the manager's cells: "last check" (hand-written ledger) or progress / now / next / blocked-on (generated)
        said = " ".join(row.get(c, "") for c in LIVE_JUDGEMENT if row.get(c))
        out += pr_mentions(said, repos, repo, t, "ledger live table", strict=True)
    for row in table(ledger_sections.get("Roster", "")):
        t = match(row.get("project", ""))
        out += pr_mentions(row.get("status", ""), repos, rows.get(t, ("", ""))[1] if t else "", t, "ledger roster",
                           strict=True)
    for t, (row, repo) in rows.items():
        # only the row's "(done: ...)" note: the goal and source name the PRs a task waits for
        done = " ".join(n for n in re.findall(r"\(done:[^()]*\)", row))
        out += pr_mentions(done, repos, repo, t, "projects.md", strict=True)
    for t, text in journals:
        lines = journal_pr_lines(text)
        out += pr_mentions(lines, repos, rows.get(t, ("", ""))[1] or first_repo(text, repos), t, "journal", strict=True)
    return [m for m in out if m["task"]]


# ---------------------------------------------------------------- v5: History in day blocks, task facts

DONE_FIELD = re.compile(r"\bdone (\d{4}-\d{2}-\d{2})(?: (\d{2}:\d{2}))?")
JOURNAL_UPDATED = re.compile(r"^updated: (\d{4}-\d{2}-\d{2})(?: (\d{2}:\d{2}))?", re.M)


def done_stamp(p, row, journal_text="", journal_mtime=None):
    """When a Done row finished, "YYYY-MM-DD HH:MM" (or just the date): the row's leading date, else a
    "done YYYY-MM-DD HH:MM" field in the row, else the task journal's "updated:" line, else the journal file's
    mtime (a timestamp). "" only when none of them exists."""
    if p.get("date"):
        return p["date"]
    for rx, text in ((DONE_FIELD, row), (JOURNAL_UPDATED, journal_text)):
        m = rx.search(text or "")
        if m:
            return (m.group(1) + " " + (m.group(2) or "")).strip()
    if journal_mtime:
        return datetime.datetime.fromtimestamp(journal_mtime).strftime("%Y-%m-%d %H:%M")
    return ""


def history_sort(entries):
    """Newest first by date and time; entries without a date go last."""
    return sorted(entries, key=lambda x: (bool(x["date"]), x["date"], x.get("time", "")), reverse=True)


def day_blocks(entries, today=None):
    """[(label, entries)] for consecutive entries of one day: Today, Yesterday, then "23 Oct 2026"; Undated last."""
    out = []
    for x in entries:
        label = day_label(x["date"], today) if x["date"] else "Undated"
        if out and out[-1][0] == label:
            out[-1][1].append(x)
        else:
            out.append((label, [x]))
    return out


def paginate(items, page, per=100):
    """(the items on page, the page actually shown, number of pages); page is clamped into range."""
    pages = max(1, -(-len(items) // per))
    page = min(max(1, page), pages)
    return items[(page - 1) * per:page * per], page, pages


def page_numbers(page, pages, around=2):
    """Page numbers to link, with None where a run is skipped: 1 … 4 5 [6] 7 8 … 20."""
    keep = {1, pages} | set(range(page - around, page + around + 1))
    out, prev = [], 0
    for n in range(1, pages + 1):
        if n in keep:
            if prev and n - prev > 1:
                out.append(None)
            out.append(n)
            prev = n
    return out


def parse_local(stamp):
    """"2026-10-23 09:10:05" (the bridge's local times) as a datetime, or None."""
    try:
        return datetime.datetime.strptime(stamp[:19], "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return None


def duration(seconds):
    """4 min, 2 h 05 min, 3 d 4 h."""
    mins = max(0, int(seconds // 60))
    if mins < 1:
        return "under a minute"
    if mins < 60:
        return "{} min".format(mins)
    if mins < 48 * 60:
        return "{} h {:02d} min".format(mins // 60, mins % 60)
    return "{} d {} h".format(mins // 1440, mins % 1440 // 60)


def model_label(model):
    """claude-opus-5-6 -> Opus 5.6."""
    m = re.match(r"claude-([a-z]+)-(\d+)-(\d+)", model or "")
    return "{} {}.{}".format(m.group(1).capitalize(), m.group(2), m.group(3)) if m else (model or "")


def same_model(a, b):
    """Whether two models are the same one, each a Claude id or a label (claude-fable-5-2 and "Fable 5.2" are)."""
    return model_label(a).strip().lower() == model_label(b).strip().lower()


def ledger_manager_model(ledger_sections, sid=""):
    """The model the ledger's Manager session bullet names ("- session: overwatch, id e47caef1 ..., model Fable 5.2,
    ..."), as written ("Fable 5.2"); "" when it names none, or when sid is given and the bullet is another session's
    (a booting manager has not rewritten it yet)."""
    for line in ledger_sections.get("Manager", "").split("\n"):
        if line.strip().startswith("- session:"):
            m = re.search(r"\bid ([0-9a-f]{8})", line)
            if sid and (not m or m.group(1) != sid[:8]):
                return ""
            m = re.search(r"\bmodel ((?:claude-[a-z0-9.-]+)|(?:[A-Z][a-z]+ \d+(?:\.\d+)?))", line)
            return m.group(1) if m else ""
    return ""


# ---------------------------------------------------------------- the console's first row: the start prompt

START_CLIP = (2000, 30)  # the bridge clips a prompt row to 2000 characters and 30 lines; the pinned copy matches it


def clip_like_bridge(text, limit=START_CLIP[0], max_lines=START_CLIP[1]):
    """(text, cut) clipped the way the bridge clips a prompt row (lines first, then characters)."""
    text, cut = text or "", False
    lines = text.split("\n")
    if len(lines) > max_lines:
        text, cut = "\n".join(lines[:max_lines]), True
    if len(text) > limit:
        text, cut = text[:limit], True
    return text.rstrip(), cut


def pin_start(events, first_prompt, first_ts=""):
    """The console events with the session's start prompt as the first row, whatever the tail cut off.

    The stream's own copy of it (the first prompt row with the same text or time) is dropped so it shows once; when
    the tail did not reach back to it, a divider marks the activity in between that is not loaded."""
    text, cut = clip_like_bridge(first_prompt)
    if not text:
        return events
    i = next((k for k, ev in enumerate(events) if ev.get("kind") == "user"
              and (ev.get("text") == text or first_ts and ev.get("ts") == first_ts)), None)
    if i is None:
        pinned = {"ts": first_ts, "kind": "user", "text": text, "cut": cut, "start": True}
        return [pinned, {"kind": "gap"}] + list(events)
    pinned = dict(events[i], start=True)  # the bridge's own copy, as clipped and masked there
    return [pinned] + events[:i] + events[i + 1:]


# ---------------------------------------------------------------- v6: the screenshots a task produced

IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")
SHOTS_REF = re.compile(r"(?<![\w-])(shots-[A-Za-z0-9_-]+)/((?:[A-Za-z0-9_-][A-Za-z0-9._-]*/)*)"
                       r"([A-Za-z0-9_-][A-Za-z0-9._-]*\.(?:png|jpe?g|webp)\b)?")
ATTACH_REF = re.compile(r"(?<![\w-])attachments/(\d{4}-\d{2}-\d{2}/\d{6}-\d{1,3}\.(?:png|jpg|webp))\b")
GALLERY_MAX = 60


def gallery(texts, list_images):
    """The images a task's journals point at, as paths relative to the state folder, in the order they are named.

    texts: the task's journal texts. list_images(rel folder) -> image file names in it. A named folder under a
    shots folder (journals/shots-overwatch-ui/v5/) gives all its images, and so does an image named inside such a
    folder; a named shots folder itself (journals/shots-ops-setup-phases/) gives the images directly in it; an image
    named directly in a shots folder or under attachments/ gives only itself, when it exists."""
    out = []
    for text in texts:
        for m in re.finditer(SHOTS_REF.pattern + "|" + ATTACH_REF.pattern, text or ""):
            if m.group(4):
                rel = "attachments/" + m.group(4)
                folder, name = rel.rsplit("/", 1)
                found = [name] if name in list_images(folder) else []
            else:
                folder = "journals/" + m.group(1) + ("/" + m.group(2).rstrip("/") if m.group(2) else "")
                found = list_images(folder)
                if m.group(3) and m.group(2):  # a file in a task's own subfolder: the named one first, then the rest
                    found = ([m.group(3)] if m.group(3) in found else []) + [n for n in found if n != m.group(3)]
                elif m.group(3):  # a file directly in a shared shots folder: only that one
                    found = [m.group(3)] if m.group(3) in found else []
            for name in found:
                rel = folder + "/" + name
                if rel not in out:
                    out.append(rel)
    return out[:GALLERY_MAX]


# ---------------------------------------------------------------- v6: notifications and the tab icon

def pool_state(ctx):
    """The tab icon's colour: needs (red: something waits for the owner), running (green) or idle (grey)."""
    if ctx["stats"]["needs"] or ctx["counts"].get("waiting"):
        return "needs"
    if ctx["stats"]["running"]:
        return "running"
    return "idle"


def notify_snapshot(ctx):
    """What the notifications compare between two polls: the open needs that reach the owner, the task states (for a
    notification's link) and the pool colour. Small and JSON-serialisable."""
    return {"tasks": {t: i["state"] for t, i in ctx["task_info"].items()},
            "needs": {n.get("key") or n["ref"]: {"task": n["task"], "kind": n["kind"], "text": (n.get("text") or "")[:140]}
                      for n in ctx["needs"] if n["open"] and reaches_owner(n)},
            "pool": pool_state(ctx)}


NEED_TITLE = {"question": "Question", "approval": "Approve"}


def transitions(old, new):
    """The notifications for what changed from old to new: only a new need that reaches the owner (a Decision queue line
    or a merge approval), once each. A worker's PR-READY, DONE or PARKED report, a task moving to Done, a merged PR
    and the manager stopping never notify or chime: the pages show them on their next live refresh. No old snapshot (the page just loaded, or the server forgot it) means no notifications: what
    was already there when the page loaded is never announced."""
    if not old:
        return []
    task_url = lambda t: "/task/" + slug(t) if t in new["tasks"] else "/"
    out = []
    for ref, n in new["needs"].items():
        if ref not in old["needs"]:
            what = NEED_TITLE.get(n["kind"], "Need you")
            out.append({"key": "need:" + ref, "title": "Need you: " + n["task"],
                        "body": (what + (": " + n["text"] if n["text"] else ""))[:160], "url": task_url(n["task"])})
    return out


def _at(date, hhmm, now):
    """A "HH:MM" the state files write without a date, as the latest such time not after now (plus five minutes)."""
    try:
        h, m = (int(x) for x in hhmm.split(":"))
        base = datetime.datetime.strptime(date, "%Y-%m-%d") if date else now
        at = base.replace(hour=h, minute=m, second=0, microsecond=0)
    except (ValueError, AttributeError):
        return None
    if not date and at > now + datetime.timedelta(minutes=5):
        at -= datetime.timedelta(days=1)
    return at


def _stamp(text):
    """(datetime, has_minutes) from "YYYY-MM-DD HH:MM" or "YYYY-MM-DD"; (None, False) otherwise."""
    for fmt, n in (("%Y-%m-%d %H:%M", 16), ("%Y-%m-%d", 10)):
        try:
            return datetime.datetime.strptime((text or "")[:n], fmt), n == 16
        except ValueError:
            continue
    return None, False


# ---------------------------------------------------------------- task page: the journal as progress

CHECK_ITEM = re.compile(r"^[-*]\s+\[([ xX])\]\s+(.*)$")
BULLET = re.compile(r"^[-*]\s+(.*)$")
NOTHING = re.compile(r"^(none|nothing(?: pending| left| to do)?|n/?a)\b\s*[.:;,)!-]?", re.I)
PROGRESS_SECTIONS = ("plan", "state", "done", "next", "open questions")
STATE_SHOWN = 5
LIMIT_SECTIONS = ("known limit", "limits", "known issue")  # a journal section the Result card shows as known limits


def _bullets(body):
    """Top-level bullets of a section, wrapped lines joined; nested bullets stay with their parent."""
    out = []
    for line in (body or "").split("\n"):
        if not line.strip():
            continue
        if line[:1] in "-*" and BULLET.match(line):
            out.append(line)
        elif out and line[:1] in " \t":
            out[-1] += "\n" + line
    return out


def _flat(item):
    """One bullet as one line of text: marker gone, nested lines folded in."""
    first, _, rest = item.partition("\n")
    text = BULLET.match(first).group(1)
    for line in rest.split("\n"):
        line = line.strip()
        if line:
            text += " " + (BULLET.match(line).group(1) if BULLET.match(line) else line)
    return text.strip()


def _named(sections_, prefix):
    """The body of the first section whose heading starts with prefix (case-insensitive)."""
    for title, body in sections_.items():
        if title and title.lower().startswith(prefix):
            return body
    return None


STEP_TIME = re.compile(r"(?<![\d:])([01]?\d|2[0-3]):([0-5]\d)(?![\d:])")


def step_time(text):
    """The "HH:MM" a plan step names ("Cutover 16:08", "write the plan (PLAN-READY 15:34)"): the last one, as the
    step's end; "" when it names none."""
    found = STEP_TIME.findall(text or "")
    return "{:0>2}:{}".format(*found[-1]) if found else ""


def plan_zones(progress, section="active"):
    """The journal's plan split for the timeline, each step keeping its plan number n: past (the ticked steps; on a
    Done task every step, an unticked one marked skipped), now (the first unticked step of an unfinished task) and
    upcoming (the unticked steps after it, in plan order). A Done task has no now and nothing upcoming."""
    steps = [dict(s, n=i + 1) for i, s in enumerate((progress or {}).get("steps") or [])]
    if section == "done":
        return {"past": [dict(s, skipped=not s["done"]) for s in steps], "now": None, "upcoming": [],
                "done": len(steps), "total": len(steps)}
    cur = next((s for s in steps if not s["done"]), None)
    return {"past": [s for s in steps if s["done"]], "now": cur,
            "upcoming": [s for s in steps if not s["done"] and s is not cur],
            "done": sum(1 for s in steps if s["done"]), "total": len(steps)}


def next_after_plan(text, zones):
    """The ledger's "next" for a task as one more step to come, "" when it is empty or already one of the plan's open
    steps (the same words, or one contained in the other, ignoring case, spacing and a leading HH:MM)."""
    norm = lambda s: " ".join(TIME_PREFIX.sub("", " ".join((s or "").split())).lower().split()).strip(" .;")
    nxt = norm(text)
    if not nxt or NOTHING.match(nxt):
        return ""
    for s in ([zones["now"]] if zones.get("now") else []) + list(zones.get("upcoming") or ()):
        t = norm(s["text"])
        if t and (nxt in t or t in nxt):
            return ""
    return " ".join(text.split())


def task_outcome(p, section, progress=None):
    """One line that says what came of a task: a Done row's (done: ...) note, else its goal column (the manager
    rewrites it into the outcome when it moves the row to Done); for any other row the journal's newest Done bullet
    (workers write Done newest first). "" when nothing says it."""
    if section == "done":
        return "; ".join(p.get("done") or []) or p.get("goal", "")
    items = (progress or {}).get("done_items") or []
    return TIME_PREFIX.sub("", items[0]) if items else ""


def journal_progress(text):
    """A worker journal as the task's progress: the "## Plan" checklist (or, without one, Done as checked steps and
    Next as open ones), Next, the open questions for the owner, a few State lines, and whether other sections exist
    (they stay behind the journal link)."""
    secs = sections(text or "")
    plan = _named(secs, "plan")
    steps, derived = [], plan is None
    if plan is not None:
        for item in _bullets(plan):
            m = CHECK_ITEM.match(item.split("\n", 1)[0])
            if m:
                item = m.group(2).strip()
                steps.append({"done": m.group(1) != " ", "text": item, "time": step_time(item)})
        derived = not steps
    nexts = [x for x in (_flat(i) for i in _bullets(_named(secs, "next"))) if not NOTHING.match(x)]
    if derived:
        done = [(TIME_PREFIX.match(x), TIME_PREFIX.sub("", x)) for x in (_flat(i) for i in _bullets(_named(secs, "done")))]
        steps = [{"done": True, "text": x, "time": t.group(1) if t else ""}  # Done is newest first, "HH:MM what"
                 for t, x in reversed(done) if x and not NOTHING.match(x)]
        steps += [{"done": False, "text": x, "time": ""} for x in nexts]
    questions = [x for x in (_flat(i) for i in _bullets(_named(secs, "open questions"))) if not NOTHING.match(x)]
    state = [_flat(i) for i in _bullets(_named(secs, "state"))]
    done_items = [x for x in (_flat(i) for i in _bullets(_named(secs, "done"))) if x and not NOTHING.match(x)]
    limits = [x for x in (_flat(i) for i in _bullets(next((b for t, b in secs.items() if t and t.lower().startswith(
        LIMIT_SECTIONS)), None))) if x and not NOTHING.match(x)]
    others = [t for t in secs if t and not any(t.lower().startswith(p) for p in PROGRESS_SECTIONS)]
    m = JOURNAL_UPDATED.search(text or "")
    return {"steps": steps, "derived": derived, "done": sum(1 for s in steps if s["done"]), "total": len(steps),
            "next": nexts, "questions": questions, "state": state[:STATE_SHOWN], "state_more": len(state) > STATE_SHOWN,
            "done_items": done_items, "limits": limits,
            "details": bool(others) or _named(secs, "done") is not None,
            "updated": " ".join(x for x in m.groups() if x) if m else ""}


def plan_progress(text):
    """A running worker's progress for its Dashboard row: {"done", "total", "step"} counted from the "- [x]" and
    "- [ ]" items of its journal's "## Plan" (step: the first open item, else the last one); None when the journal
    has no Plan checklist (the row then shows the worker's state word)."""
    p = journal_progress(text or "")
    if p["derived"] or not p["total"]:
        return None
    step = next((x["text"] for x in p["steps"] if not x["done"]), p["steps"][-1]["text"])
    return {"done": p["done"], "total": p["total"], "step": " ".join(strip_shas(step).split())}


# ---------------------------------------------------------------- who answered a worker's question

DECISION_TO = re.compile(r"^\s*DECISION\s+([^:\n]+?)\s*:\s*(.*)$", re.S)
QWORD = re.compile(r"[a-z0-9][a-z0-9.-]*[a-z0-9]|[0-9]+")
QSTOP = frozenset("that this with from have what when which would there their then them they into only also make "
                  "does should could recommendation question".split())
QMATCH = 0.4  # share of the shorter question's words the two texts must have in common to be the same question
WHO_WORD = {"manager": "the manager", "owner": "the owner"}


def worker_questions(facts):
    """The QUESTION messages the task's workers sent: [{worker, at, text}], oldest first ({worker name: facts})."""
    out = []
    for name, f in (facts or {}).items():
        for m in (f or {}).get("msgs_out") or []:
            w = WORKER_WORD.match(m.get("text", ""))
            at = parse_local(m.get("ts", ""))
            if w and w.group(1) == "QUESTION" and at:
                out.append({"worker": name, "at": at, "text": m["text"].strip()})
    return sorted(out, key=lambda q: q["at"])


def manager_decisions(facts):
    """The manager's own answers to workers: its outgoing messages that start with "DECISION <task or worker>:"."""
    out = []
    for m in (facts or {}).get("msgs_out") or []:
        d = DECISION_TO.match(m.get("text", ""))
        at = parse_local(m.get("ts", ""))
        if d and at:
            out.append({"name": d.group(1).strip(), "to": m.get("to", ""), "at": at, "text": d.group(2).strip()})
    return sorted(out, key=lambda d: d["at"])


def question_answer(q, task, workers_, manager_msgs=(), answers_=(), decisions=(), now=None):
    """The answer to one worker question ({worker, at}), or None while it is open. Sources in this order, each the
    first one at or after the question's minute: (a) the manager's "DECISION <task or worker>:" message, (b) an
    answers.md answer for the task (re: worker <name> or re: -), (c) a decisions.md line for the task stamped
    "(manager HH:MM ...)" or "(owner HH:MM ...)"; an unstamped line only from the day after the question on.
    Returns {by, source, at, text, exact, pending, line}."""
    now = now or datetime.datetime.now()
    floor = q["at"].replace(second=0, microsecond=0)
    names = {slug(task)} | {slug(w) for w in workers_ or ()}
    for d in manager_msgs or ():
        if d["at"] >= floor and (slug(d["name"]) in names or d.get("to") in (workers_ or ())):
            return {"by": "manager", "source": "message", "at": d["at"], "text": d["text"], "exact": True}
    refs = ("-", "worker " + q.get("worker", ""))
    for a in answers_ or ():
        if a.get("task") == task and a.get("kind") == "answer" and a.get("re") in refs:
            at = _at(a.get("date", ""), a.get("time", ""), now)
            if at and at >= floor:
                return {"by": "owner", "source": "answers", "at": at, "text": a.get("text", ""), "exact": False,
                        "pending": a.get("pending", False), "line": a.get("line", "")}
    for d in decisions or ():
        if task not in [x.strip() for x in d.get("project", "").split(",")]:
            continue
        st = DECISION_TIME.search(d.get("text", ""))
        day, _ = _stamp(d.get("date", ""))
        if not day:
            continue
        if st:
            at = _at(d["date"], st.group(2), now)
            if at and at >= floor:
                return {"by": st.group(1), "source": "decision", "at": at, "text": d["text"], "exact": False}
        elif day.date() > floor.date():
            return {"by": "", "source": "decision", "at": day, "text": d["text"], "exact": False, "day_only": True}
    return None


def answer_words(ans):
    """ "answered by the manager 14:12" (the time as a clock, the day too when it is not today)."""
    if not ans:
        return ""
    who = WHO_WORD.get(ans.get("by"), "")
    when = ans["at"].strftime("%H:%M") if not ans.get("day_only") else "{} {}".format(ans["at"].day, ans["at"].strftime("%b"))
    if ans.get("source") == "answers" and ans.get("pending"):
        return "answer sent {}, waiting for the manager".format(when)
    return "{} {}".format("answered by " + who if who else "decision recorded", when)


def _qwords(text):
    return {w for w in QWORD.findall((text or "").lower()) if (len(w) >= 4 or w.isdigit() and len(w) >= 2) and w not in QSTOP}


def same_question(a, b):
    """Whether a journal's open question and a QUESTION message are the same question (worded differently)."""
    wa, wb = _qwords(a), _qwords(b)
    if not wa or not wb:
        return False
    return len(wa & wb) >= QMATCH * min(len(wa), len(wb))


def split_questions(questions, asked, journal_at=None, fallback=None):
    """The journal's "Open questions for the owner" as [{text, answer}]: answer is the answer of the QUESTION message it
    matches (asked: [{text, answer}]), else fallback(journal_at) (an answer for the task at or after the journal's
    last write), else None (still open)."""
    out = []
    for text in questions or ():
        hit = next((a for a in asked or () if same_question(text, a["text"])), None)
        ans = hit["answer"] if hit else (fallback(journal_at) if fallback and journal_at else None)
        out.append({"text": text, "answer": ans})
    return out


# ---------------------------------------------------------------- one numbered list of a task's questions

DENIED_TAIL = re.compile(r"\s+(?:was|were) denied by the classifier\b.*$", re.S)
SAME_MSG = datetime.timedelta(minutes=2)


def without_word(text, word):
    """A worker message without its "WORD <name>:" lead ("QUESTION x: Make it 880?" -> "Make it 880?")."""
    return re.sub(r"^\s*{}\s+[^:\n]*:\s*".format(word), "", text or "").strip()


def denied_what(text):
    """What the classifier denied, from a "DENIED <name>: <action> was denied by the classifier; ..." line."""
    t = without_word(text, "DENIED")
    return DENIED_TAIL.sub("", t).strip() or t


def worker_denials(facts):
    """The DENIED messages the task's workers sent: [{worker, at, text}], oldest first."""
    out = []
    for name, f in (facts or {}).items():
        for m in (f or {}).get("msgs_out") or []:
            w = WORKER_WORD.match(m.get("text", ""))
            at = parse_local(m.get("ts", ""))
            if w and w.group(1) == "DENIED" and at:
                out.append({"worker": name, "at": at, "text": m["text"].strip()})
    return sorted(out, key=lambda d: d["at"])


def _same_msg(a, b):
    """The manager's message as its own transcript and as the worker's transcript record it."""
    return abs(a["at"] - b["at"]) <= SAME_MSG and " ".join(a["text"].split())[:60] == " ".join(b["text"].split())[:60]


def denial_replies(task, facts, manager_msgs=(), manager="overwatch"):
    """{(worker, denied at): the manager's DECISION that replies to that DENIED}: the first one to the worker within
    ONCE_WINDOW after it, read from the manager's transcript or the worker's, unless the worker asked a QUESTION in
    between (then the DECISION answers that question)."""
    out = {}
    asks = worker_questions(facts)
    for d in worker_denials(facts):
        w = d["worker"]
        names = {slug(task), slug(w)}
        cands = [m for m in manager_msgs or () if slug(m["name"]) in names or m.get("to") == w]
        for m in ((facts or {}).get(w) or {}).get("msgs_in") or []:
            x = DECISION_TO.match(m.get("text", ""))
            at = parse_local(m.get("ts", ""))
            if x and at and m.get("who") == manager:
                cands.append({"name": x.group(1).strip(), "to": w, "at": at, "text": x.group(2).strip()})
        nxt = min((q["at"] for q in asks if q["worker"] == w and q["at"] > d["at"]), default=None)
        hit = min((c for c in cands if d["at"] <= c["at"] <= d["at"] + ONCE_WINDOW and (nxt is None or c["at"] < nxt)),
                  key=lambda c: c["at"], default=None)
        if hit:
            out[(w, d["at"])] = hit
    return out


def answer_pool(task, facts, manager_msgs=(), manager="overwatch"):
    """The manager's DECISIONs that can answer a question: all of them but the replies to a denial."""
    replies = list(denial_replies(task, facts, manager_msgs, manager).values())
    return [m for m in manager_msgs or () if not any(_same_msg(m, r) for r in replies)]


def task_questions(task, facts, manager_msgs=(), answers_=(), decisions=(), journal=(), journal_at=None,
                   journal_worker="", now=None, manager="overwatch"):
    """Every question of a task, numbered once for all views: the workers' QUESTION messages by time are 1..k (a new
    one never renumbers the older ones), the journal's open questions that are none of them follow as k+1...
    [{n, worker, at, text, answer, journal (in the journal), msg (a QUESTION message)}]; answer as question_answer
    (None while open)."""
    now = now or datetime.datetime.now()
    wnames = [n for n, f in (facts or {}).items() if f]
    pool = answer_pool(task, facts, manager_msgs, manager)
    out = []
    for q in worker_questions(facts):
        out.append({"n": len(out) + 1, "worker": q["worker"], "at": q["at"], "text": without_word(q["text"], "QUESTION"),
                    "answer": question_answer(q, task, wnames, pool, answers_, decisions, now), "journal": False,
                    "msg": True})
    asked = list(out)
    for text in journal or ():
        hit = next((a for a in asked if same_question(text, a["text"])), None)
        if hit:
            hit["journal"] = True
            continue
        worker = journal_worker or (wnames[0] if wnames else "")
        ans = question_answer({"worker": worker, "at": journal_at}, task, [worker], pool, answers_, decisions, now) \
            if journal_at else None
        out.append({"n": len(out) + 1, "worker": worker, "at": journal_at, "text": text, "answer": ans, "journal": True,
                    "msg": False})
    return out


def numbers_word(ns):
    """ "question 2", "questions 1 and 2", "questions 1, 2 and 3"."""
    ns = sorted(set(ns))
    if len(ns) == 1:
        return "question {}".format(ns[0])
    return "questions {} and {}".format(", ".join(str(n) for n in ns[:-1]), ns[-1])


def open_count_word(n):
    """ "1 open question for you", "2 open questions for you"."""
    return "{} open question{} for you".format(n, "" if n == 1 else "s")


# ---------------------------------------------------------------- task page: the timeline

WORKER_WORD = re.compile(r"^\s*(STARTED|PR-READY|MERGED|TESTING-DONE|TESTING|REQUEST-DEPLOY|DEPLOYED|QUESTION|PARKED|DONE|DENIED)\b")
OUT_KIND = {"STARTED": ("report", "reported started"), "PR-READY": ("pr-ready", "PR ready"), "MERGED": ("pr-merged", "merged"),
            "TESTING": ("report", "testing window"), "TESTING-DONE": ("report", "testing done"),
            "REQUEST-DEPLOY": ("report", "asked for a deploy"), "DEPLOYED": ("report", "deployed"),
            "QUESTION": ("question", "needs a decision"), "PARKED": ("parked", "parked"), "DONE": ("done", "done"),
            "DENIED": ("denied", "denied by the classifier")}
ONCE_KINDS = ("start", "done", "parked", "denied", "question", "pr-ready", "pr-merged")  # two sources, one event
ONCE_WINDOW = datetime.timedelta(minutes=20)
DISTINCT_KINDS = ("question", "denied")  # two of these the worker sent itself are two events, however close
RUN_KINDS = ("journal", "msg-in", "msg-out", "note", "answer", "report")  # consecutive ones fold into one line
TIMELINE_MAX = 80
ANSWER_WORD = {"answer": "answer", "approval": "approval", "comment": "comment"}


def answer_label(a):
    """An answers.md line that answers no worker question: what it is, what it answers and that the owner wrote it."""
    word = ANSWER_WORD.get(a.get("kind"), "note")
    ref = a.get("re") or "-"
    if ref.startswith("queue "):
        return "{} to the queue question of {} · by the owner".format(word, ref[6:])
    if ref.startswith("worker "):
        return "{} to {} · by the owner".format(word, ref[7:])
    if " PR #" in ref:
        return "{} of {} · by the owner".format(word, ref)
    return "{} · by the owner".format(word)


def reaches_owner(n):
    """A need the manager puts to the owner: a Decision queue line or a PR approval. A worker's question, a blocked row
    and a waiting worker go to the manager first: the task page lists them, the Dashboard does not."""
    return n["kind"] == "approval" or n["kind"] == "question" and n["ref"].startswith("queue ") and n.get("item") != "info"


def is_info(n):
    """A queue info line: the owner only needs to know it (one Close). Never "need you": its own green Info block and pill,
    no task state, no notification."""
    return n["kind"] == "question" and n["ref"].startswith("queue ") and n.get("item") == "info"


def need_label(n):
    """The timeline words of an open need: its number and who asked."""
    if n.get("kind") == "waiting":
        return "{} waiting for you".format(n.get("worker") or "the worker")
    if n.get("n") and n.get("worker"):
        return "question {} from {}".format(n["n"], n["worker"])
    return "question from the decision queue · by the manager"


def _ev(at, kind, label, detail="", **kw):
    """One timeline event; exact=True for times read from the transcript or gh (they win over a log line's minute)."""
    return dict({"at": at, "kind": kind, "label": label, "detail": (detail or "").strip(), "count": 1, "items": [],
                 "exact": False}, **kw)


NOTIFY_DONE = re.compile(r"\bDONE\b(?:\s+([\w.-]+):)?|\bdone and removed\b")
DONE_SUBJECT_STOP = re.compile(r".*[.;,:]\s")


def done_names(text, about):
    """Whether a DONE in a Notify log clause is this task's: the words just before it (back to the previous
    punctuation: "ow-cred-lock-fix DONE", "overwatch-ui-task-page sent DONE") or the name in "DONE <name>:" pass
    about(). "GO relayed to x ..., edits after y DONE" is y's DONE, not x's."""
    for m in NOTIFY_DONE.finditer(text):
        before = DONE_SUBJECT_STOP.sub("", text[:m.start()])
        if about(before) or (m.group(1) and about(m.group(1))):
            return True
    return False


def _notify_kind(text, pr_nums, gh_merged, about=None):
    """(kind, label) for a Notify log line about the task, or None to skip it (a merge gh already dates). about: the
    task's name test; a DONE counts as the task's done only when the DONE is about it (done_names), otherwise the
    line is classified by the rest of its words (usually a manager note)."""
    if re.search(r"\bDENIED\b", text):
        return "denied", "denied by the classifier"
    if re.search(r"\bPARKED\b|\bparked\b", text):
        return "parked", "parked"
    if NOTIFY_DONE.search(text) and (about is None or done_names(text, about)):
        return "done", "done"
    if re.search(r"\b(launched|spawned)\b", text):
        return "start", "launched"
    if re.search(r"\bmerged\b", text, re.I):
        nums = [int(n) for n in re.findall(r"#(\d+)", text) if int(n) in pr_nums]
        if nums and all(n in gh_merged for n in nums):
            return None
        if nums:
            return "pr-merged", "merged"
    if tracker_keys(text) and re.search(r"\b(moved|transition\w*|closed|In Progress|Done)\b", text):
        return "tracker", "Ticket " + ("closed" if re.search(r"\bclosed\b|\bDone\b", text) else "moved")
    if re.search(r"\binbox \d{1,2}:\d{2}\b.*\btaken\b", text):
        return "taken", "taken by the manager"
    return "note", "manager note"


def task_timeline(task, words, prs, facts, notify_body, answers_=(), decisions=(), needs=(), tracker=None, done_date="",
                  manager="overwatch", journals=(), now=None, manager_msgs=(), questions=None, plan=(), plan_at=None,
                  plan_by=""):
    """The task's story, oldest first: started, plan written, decisions it needed, messages from the manager, PRs
    opened / merged / closed, ticket, denials, parked, done. Built from what the page already reads: the worker
    transcripts' facts (messages in and out, journal writes), Notify log lines that name the task, a worker or one
    of its PRs, answers.md and decisions.md, open needs, the ticket request and gh's PR times. An event two sources
    report (DONE sent by the worker and logged by the manager) shows once; runs of the same small event fold into
    one line with a count. Every question carries its number (task_questions, shared with Progress and Needs you)
    and its author, and says who answered it and when; the answer is its own line naming the question; a denial
    says what was denied, and the manager's reply to it names the denial. questions: task_questions(...).
    plan: the journal's past steps (plan_zones), each a "step" event at the time it names, dated by the journal's
    last write (plan_at), else at that write in plan order (no_time: the journal gives none); plan_by wrote them."""
    now = now or datetime.datetime.now()
    evs = []
    if questions is None:
        questions = task_questions(task, facts, manager_msgs, answers_, decisions, now=now, manager=manager)
    asked = {(q["worker"], q["at"]): q for q in questions if q["msg"]}
    replies = denial_replies(task, facts, manager_msgs, manager)
    told = []  # the manager's answers, one line each however many questions they close
    for q in questions:
        a = q["answer"]
        if a and a["source"] == "message":
            t = next((t for t in told if t["at"] == a["at"]), None)
            if t:
                t["qs"].append(q["n"])
            else:
                told.append(_ev(a["at"], "answered", "", a["text"], exact=True, qs=[q["n"]], by="the manager"))
    for t in told:
        t["label"] = "answer to {} · by the manager".format(numbers_word(t["qs"]))
    evs += told
    for (w, at), r in replies.items():
        evs.append(_ev(r["at"], "reply", "reply to the denial of {} · by the manager".format(at.strftime("%H:%M")),
                       r["text"], exact=True, by="the manager", denied_at=at))
    # the worker's copy of these lines is not a second row
    said = [{"at": e["at"], "text": e["detail"]} for e in evs if e["kind"] in ("answered", "reply")]
    used_lines = {}
    for q in questions:
        a = q["answer"]
        if a and a["source"] == "answers":
            used_lines.setdefault(a["line"], []).append(q["n"])
    decided = {}
    for q in questions:
        a = q["answer"]
        if a and a["source"] == "decision":
            decided.setdefault(a["text"], []).append(q["n"])
    for q in questions:
        if not q["msg"] and q["at"]:
            evs.append(_ev(q["at"], "question", "question {} from {} (journal)".format(q["n"], q["worker"]), q["text"],
                           exact=True, n=q["n"], by=q["worker"], answer=q["answer"], answered=answer_words(q["answer"])))
    for name, f in (facts or {}).items():
        if not f:
            continue
        start = parse_local(f.get("first", ""))
        if start:
            evs.append(_ev(start, "start", "started " + name, exact=True))
        writes = [w for w in f.get("journal_writes") or [] if not journals or w.get("file") in journals]
        for i, w in enumerate(writes):
            at = parse_local(w.get("ts", ""))
            if at:
                evs.append(_ev(at, "plan" if i == 0 else "journal", "plan written" if i == 0 else "journal updated", exact=True))
        for m in f.get("msgs_in") or []:
            at = parse_local(m.get("ts", ""))
            who = m.get("who", "")
            if not at:
                continue
            x = DECISION_TO.match(m.get("text", ""))
            if x and who == manager and any(_same_msg({"at": at, "text": x.group(2).strip()}, t) for t in said):
                continue
            label = "message from the manager" if who == manager else "message from you" if who == "ow-ui-relay" \
                else "message from " + who
            evs.append(_ev(at, "msg-in", label, m.get("text", ""), exact=True))
        for m in f.get("msgs_out") or []:
            at = parse_local(m.get("ts", ""))
            if not at:
                continue
            w = WORKER_WORD.match(m.get("text", ""))
            kind, label = OUT_KIND[w.group(1)] if w else ("msg-out", "message to the manager")
            if kind == "question" and (name, at) in asked:
                q = asked[(name, at)]
                evs.append(_ev(at, kind, "question {} from {}".format(q["n"], name), q["text"], exact=True, n=q["n"],
                               by=name, answer=q["answer"], answered=answer_words(q["answer"])))
            elif w and w.group(1) == "DENIED":
                r = replies.get((name, at))
                evs.append(_ev(at, kind, "denied by the classifier", denied_what(m["text"]), exact=True, by="the classifier",
                               reporter=name, replied="the manager replied {}".format(r["at"].strftime("%H:%M")) if r else ""))
            else:
                evs.append(_ev(at, kind, label, m.get("text", ""), exact=True))
    steps, bound = [], plan_at or now
    for s in reversed(plan or ()):  # an untimed step sits no later than the next timed one: plan order holds
        at = _at("", s["time"], plan_at or now) if s.get("time") else None
        bound = min(bound, at) if at else bound
        steps.append(_ev(at or bound, "step", s["text"], s["text"], n=s["n"], no_time=not at,
                         skipped=bool(s.get("skipped")), by=plan_by))
    evs += reversed(steps)
    gh_merged = set()
    for p in prs or []:
        ref = {"repo": p.get("repo", ""), "n": p["n"]}
        for key, kind, label in (("created_at", "pr-open", "PR opened"), ("merged_at", "pr-merged", "PR merged"),
                                 ("closed_at", "pr-closed", "PR closed")):
            at, minutes = _stamp(p.get(key, ""))
            if not at or (kind == "pr-closed" and p.get("state") != "closed"):
                continue
            evs.append(_ev(at, kind, label, p.get("title", ""), pr=p, ref=ref, exact=minutes))
            if kind == "pr-merged":
                gh_merged.add(p["n"])
    pr_nums = {p["n"] for p in prs or []}
    names = [re.compile(r"(?<![\w-]){}(?![\w-])".format(re.escape(w))) for w in dict.fromkeys(words) if w]
    about = lambda t: any(r.search(t) for r in names) or any(re.search(r"#{}\b".format(n), t) for n in pr_nums)
    for e in notify_entries(notify_body or ""):
        txt = e["text"]
        if not about(txt):
            continue
        # a line often reports several tasks ("x DONE; y launched"): classify only the clauses about this one
        part = "; ".join(c for c in re.split(r";\s+", txt) if about(c)) or txt
        k = _notify_kind(part, pr_nums, gh_merged, about)
        at = _at(e["date"], e["time"], now)
        if k and at:
            evs.append(_ev(at, k[0], k[1], strip_shas(part)))
    for a in answers_ or ():
        if a.get("task") == task:
            at = _at(a.get("date", ""), a.get("time", ""), now)
            if at and a.get("line") in used_lines:
                evs.append(_ev(at, "answer", "answer to {} · by the owner{}".format(
                    numbers_word(used_lines[a["line"]]), ", waiting for the manager" if a.get("pending") else ""),
                    a.get("text", ""), by="owner"))
            elif at:
                evs.append(_ev(at, "answer", answer_label(a), a.get("text", ""), by="owner"))
    for d in decisions or ():
        if task in [x.strip() for x in d.get("project", "").split(",")]:
            m = DECISION_TIME.search(d.get("text", ""))
            at = _at(d.get("date", ""), m.group(2) if m else "23:59", now) if d.get("date") else None
            if not at:
                continue
            # the manager's message already said it: the decisions.md line is its record, folded into that line
            twin = next((t for t in told if (abs(t["at"] - at) <= ONCE_WINDOW if m else t["at"].date() == at.date())), None)
            if twin:
                twin["note"] = d.get("text", "")
                continue
            label = "decided by " + WHO_WORD[m.group(1)] if m else "decision recorded"
            if d.get("text", "") in decided:
                label = "answer to {} · {}".format(numbers_word(decided[d["text"]]), label)
            evs.append(_ev(at, "decision", label, d.get("text", ""), day_only=not m, by=WHO_WORD[m.group(1)] if m else ""))
    for n in needs or ():
        if n.get("open") and n.get("time") and n.get("kind") in ("question", "waiting"):
            at = _at("", n["time"], now)
            if at:
                evs.append(_ev(at, "question", need_label(n), n.get("text", ""), n=n.get("n"),
                               by=n.get("worker") or "the manager"))
    if tracker:
        at = _at(tracker.get("date", ""), tracker.get("time", ""), now)
        if at:
            evs.append(_ev(at, "tracker", "Ticket requested"))
        if tracker.get("key"):
            m = re.search(r"(\d{1,2}:\d{2})", tracker.get("status", ""))
            at2 = _at(tracker.get("date", ""), m.group(1), now) if m else at
            if at2:
                evs.append(_ev(at2, "tracker", "Ticket created", tracker["key"], key=tracker["key"]))
    at, minutes = _stamp(done_date)
    if at:
        evs.append(_ev(at if minutes else at.replace(hour=23, minute=59), "done", "done", day_only=not minutes))
    evs.sort(key=lambda x: x["at"])
    kept = []
    for ev in evs:
        if ev["kind"] in ONCE_KINDS:
            twin = next((k for k in kept if k["kind"] == ev["kind"] and (
                abs(ev["at"] - k["at"]) <= ONCE_WINDOW or ev.get("day_only") and ev["at"].date() == k["at"].date())
                and not (ev["kind"] in DISTINCT_KINDS and k["exact"] and ev["exact"])
                and not (ev.get("n") and k.get("n") and ev["n"] != k["n"])), None)
            if twin:
                if ev["exact"] and not twin["exact"]:  # the transcript's or gh's time and words beat a log line's
                    keep = {"pr": ev.get("pr") or twin.get("pr"), "detail": ev["detail"] or twin["detail"]}
                    twin.update(dict(ev, day_only=False, **keep))
                if ev.get("answer") and not twin.get("answer"):
                    twin.update(label=ev["label"], answer=ev["answer"], answered=ev["answered"])
                if not twin["detail"] and ev["detail"]:
                    twin["detail"] = ev["detail"]
                continue
        kept.append(ev)
    kept.sort(key=lambda x: x["at"])
    out = []
    for ev in kept:
        last = out[-1] if out else None
        if last and ev["kind"] in RUN_KINDS and last["kind"] == ev["kind"] and last["label"] == ev["label"]:
            if not last["items"]:
                last["items"].append({"at": last["at"], "detail": last["detail"]})
            last["items"].append({"at": ev["at"], "detail": ev["detail"]})
            last["count"] += 1
            last["end"] = ev["at"]
            continue
        out.append(ev)
    return out[-TIMELINE_MAX:]


# ---------------------------------------------------------------- Tasks: one list with History (dates, search)

SOURCE_DATE = re.compile(r"\b(\d{4}-\d{2}-\d{2})(?: (\d{2}:\d{2}))?")


def task_when(p, section, started_ms=None, journal_text="", journal_mtime=None, idea_stamp=""):
    """"YYYY-MM-DD HH:MM" the Tasks list files a task under: the done date for a finished task, when its worker
    started for a running one, else when its journal was last written, else the date in its source or the idea it
    came from. "" only when none of these exist."""
    if section == "done" and p.get("date"):
        return p["date"][:16]
    if started_ms:
        return datetime.datetime.fromtimestamp(started_ms / 1000).strftime("%Y-%m-%d %H:%M")
    m = JOURNAL_UPDATED.search(journal_text or "")
    if m:
        return " ".join(x for x in m.groups() if x)
    if journal_mtime:
        return datetime.datetime.fromtimestamp(journal_mtime).strftime("%Y-%m-%d %H:%M")
    m = SOURCE_DATE.search(p.get("source", ""))
    if m:
        return " ".join(x for x in m.groups() if x)
    return idea_stamp or ""


def task_matches(term, task, row, prs, journal_texts=()):
    """The Tasks search: the task name, its row (goal, source, notes), its PR numbers (#2006 or 2006) and its journals."""
    low = (term or "").strip().lower()
    if not low:
        return True
    num = low.lstrip("#")
    if num.isdigit() and any(str(x["n"]) == num for x in prs):
        return True
    return any(low in (x or "").lower() for x in (task, row) + tuple(journal_texts))
