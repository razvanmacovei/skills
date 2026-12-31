#!/usr/bin/env python3
"""pass.sh --delta: is a full monitor pass worth running? Shared with the full pass, which records what it saw.

A pass is QUIET when, against $OW_STATE/.pass-last.json (written at the end of every full pass):
  - notify.log, answers.md, inbox.md, tracker-requests.md and projects.md have the same sizes, settings.json the same
    mtime, and the live background sessions are the same set with the same status (id:status);
  - and nothing time-based is due: an OPEN-QUESTION crossing its 30 min / next hour mark (the same keys and values as
    the full pass's .pass-seen.json), a new #tracker key on an Active row (CARD-CHECK, .card-check.json), a live worker
    whose journal has not moved for 90 min that was not stalled last time, the quiet_hours window starting or ending,
    and the hooks extra_due() lists (WAIT-READY; see pass.sh).
Then `check` prints exactly `QUIET HH:MM`, appends "quiet" to passes.log and exits 0; otherwise it prints nothing and
exits 1 (pass.sh then runs the full pass).
Usage: passdelta.py check    (env: OW_STATE, OW_AGENTS_JSON_FILE, OW_NOW for tests)
"""

import datetime
import hashlib
import json
import os
import re
import sys

FILES = ("notify.log", "answers.md", "inbox.md", "tracker-requests.md", "projects.md")
STALL_MIN = 90


def now():
    fixed = os.environ.get("OW_NOW")
    return datetime.datetime.strptime(fixed, "%Y-%m-%d %H:%M") if fixed else datetime.datetime.now()


def read(state, name):
    try:
        return open(os.path.join(state, name), encoding="utf-8").read()
    except OSError:
        return ""


def section(text, title):
    return text.split("\n## " + title, 1)[1].split("\n## ", 1)[0] if "\n## " + title in text else ""


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, obj):
    try:
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=0, sort_keys=True)
        os.replace(path + ".tmp", path)
    except OSError:
        pass


def agents():
    """The live sessions (pass.sh's one `claude agents --json`), [] when unavailable."""
    path = os.environ.get("OW_AGENTS_JSON_FILE", "")
    rows = load_json(path, []) if path else []
    return rows if isinstance(rows, list) else []


def workers(rows=None):
    return [s for s in (agents() if rows is None else rows) if s.get("kind") == "background"]


def signature(state, rows=None):
    files = {}
    for name in FILES:
        try:
            files[name] = os.path.getsize(os.path.join(state, name))
        except OSError:
            files[name] = -1
    try:
        files["settings.json"] = int(os.stat(os.path.join(state, "settings.json")).st_mtime)
    except OSError:
        files["settings.json"] = -1
    live = sorted("{}:{}".format((s.get("id") or s.get("sessionId", ""))[:8], s.get("status") or "") for s in workers(rows))
    return {"files": files, "live": live}


def qtext(rest):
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


def open_question_keys(state, at):
    """{"open:<hash>": value} exactly as the full pass computes its OPEN-QUESTION nudges."""
    ledger = read(state, "ledger.md")
    queue = [l.strip() for l in section(ledger, "Decision queue").split("\n") if re.match(r"^- \d{2}:\d{2} \| ", l.strip())]
    answered = set(re.findall(r"re: queue \d{2}:\d{2} #([0-9a-f]{6})", read(state, "answers.md")))
    out = {}
    for l in queue:
        h = qhash(l)
        hm = re.match(r"^- (\d{2}):(\d{2}) ", l)
        age = (at.hour * 60 + at.minute - int(hm.group(1)) * 60 - int(hm.group(2))) % 1440
        info = re.match(r"^- \d{2}:\d{2} \| [^|]*\| info: ", l)
        if h not in answered and age > 30 and not info:
            out["open:" + h] = (age - 31) // 60
    return out


def stalled(state, at, rows=None):
    """Live workers whose own journal (journals/<name>.md) has not been written for STALL_MIN minutes."""
    out = []
    for s in workers(rows):
        name = s.get("name") or ""
        try:
            mtime = datetime.datetime.fromtimestamp(os.path.getmtime(os.path.join(state, "journals", name + ".md")))
        except OSError:
            continue
        if (at - mtime).total_seconds() > STALL_MIN * 60:
            out.append(name)
    return sorted(out)


def in_quiet_hours(settings, at):
    qh = re.fullmatch(r"(\d{2}):(\d{2})-(\d{2}):(\d{2})", str(settings.get("quiet_hours") or "").strip())
    if not qh:
        return None
    t, a, b = at.hour * 60 + at.minute, int(qh.group(1)) * 60 + int(qh.group(2)), int(qh.group(3)) * 60 + int(qh.group(4))
    return (a <= t < b) if a < b else (t >= a or t < b)


def new_card_keys(state):
    seen = load_json(os.path.join(state, ".card-check.json"), None)
    if seen is None:
        return []
    active = [l for l in section(read(state, "projects.md"), "Active").split("\n") if l.startswith("- ")]
    return [k for l in active for k in re.findall(r"#tracker ([A-Z][A-Z0-9]+-\d+)", l) if k not in seen]


def extra_due(state, at, settings):
    """The time-based checks of the full pass that no file change announces (filled in by pass.sh's helpers): a list
    of short reasons; empty = nothing due."""
    due = []
    bin_dir = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, bin_dir)
    try:
        import passwait  # WAIT-READY (cheap waits)
        due += passwait.due(state, at, settings)
    except ImportError:
        pass
    return due


def snapshot(state, at, settings, rows=None):
    return {"sig": signature(state, rows), "stalled": stalled(state, at, rows), "quiet_hours": in_quiet_hours(settings, at)}


def record(state, at, settings, rows=None):
    """Called at the end of every full pass: what the next --delta compares against."""
    save_json(os.path.join(state, ".pass-last.json"), dict(snapshot(state, at, settings, rows), at=at.strftime("%Y-%m-%d %H:%M")))


def quiet(state, at):
    """True when a full pass would find nothing new (see the module doc)."""
    last = load_json(os.path.join(state, ".pass-last.json"), None)
    if not last:
        return False
    settings = load_json(os.path.join(state, "settings.json"), {})
    snap = snapshot(state, at, settings)
    if snap["sig"] != last.get("sig") or snap["quiet_hours"] != last.get("quiet_hours"):
        return False
    if set(snap["stalled"]) - set(last.get("stalled") or []):
        return False
    printed = (load_json(os.path.join(state, ".pass-seen.json"), {}) or {}).get("printed", {})
    if any(printed.get(k) != v for k, v in open_question_keys(state, at).items()):
        return False
    if new_card_keys(state) or extra_due(state, at, settings):
        return False
    return True


def log_quiet(state, at):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        import statefile
        plog = os.path.join(state, "passes.log")
        queue = [l.strip() for l in section(read(state, "ledger.md"), "Decision queue").split("\n") if re.match(r"^- \d{2}:\d{2} \| ", l.strip())]
        answered = set(re.findall(r"re: queue \d{2}:\d{2} #([0-9a-f]{6})", read(state, "answers.md")))
        with statefile.FileLock(plog, 5):
            with open(plog, "a", encoding="utf-8") as f:
                f.write("{} quiet workers={} open={} delta\n".format(at.strftime("%Y-%m-%d %H:%M"), len(workers()),
                                                                     sum(1 for l in queue if qhash(l) not in answered)))
    except Exception:
        pass


def main():
    if sys.argv[1:] != ["check"]:
        print("usage: passdelta.py check", file=sys.stderr)
        return 2
    state, at = os.environ["OW_STATE"], now()
    if quiet(state, at):
        log_quiet(state, at)
        print("QUIET " + at.strftime("%H:%M"))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
