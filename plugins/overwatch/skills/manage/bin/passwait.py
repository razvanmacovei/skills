#!/usr/bin/env python3
"""Cheap waits for pass.sh (and its --delta check, passdelta.extra_due).

WAIT-READY: a worker that must wait longer than 10 minutes writes, under its journal's "## State",
    WAIT-UNTIL: <check> | THEN: <one line of what the successor must do>
  and ends its turn (WORKER-PROTOCOL.md). For every Active row without a live worker whose journal carries such a
  line, the check runs (20 s at most); when it holds: `WAIT-READY <row>: <THEN>` (every pass until a successor runs).
The checks, and nothing else, because a worker reads tickets and pages that others wrote:
    done-gate <repo> <sha>            the commit is live on the test environment
    pr-checks <repo> <number>         every check of the pull request has ended, green or red
    pr-merged <repo> <number>
    devapi GET </path> [has <text>]   the test environment answers 2xx, with the text in its answer
    file <path in the state folder>   the file is there
    after <YYYY-MM-DD> <HH:MM>
Anything else is never run: `WAIT-UNKNOWN <row>: <line>`, for the manager to judge.
"""

import datetime
import json
import os
import re
import subprocess
import sys

WAIT_LINE = re.compile(r"^\s*[-*]?\s*WAIT-UNTIL:\s*(.+?)\s*\|\s*THEN:\s*(.+?)\s*$", re.M)
PRED_TIMEOUT = 20
BIN = os.path.dirname(os.path.abspath(__file__))


def read(path):
    try:
        return open(path, encoding="utf-8", errors="replace").read()
    except OSError:
        return ""


def section(text, title):
    m = re.search(r"(?mi)^## " + re.escape(title) + r"[^\n]*\n(.*?)(?=^## |\Z)", text, re.S)
    return m.group(1) if m else ""


def slug(project):
    return re.sub(r"[^a-z0-9]+", "-", project.lower()).strip("-")


def workers():
    if BIN not in sys.path:
        sys.path.insert(0, BIN)
    import passdelta
    return passdelta.workers()


def active_rows(state):
    text = read(os.path.join(state, "projects.md"))
    body = text.split("\n## Active", 1)[1].split("\n## ", 1)[0] if "\n## Active" in text else ""
    return [l[2:].split(" | ", 1)[0].strip() for l in body.split("\n") if l.startswith("- ")]


def journal_waits(state, rows=None):
    """[(row, predicate, then)] for Active rows without a live worker whose journal's State has a WAIT-UNTIL line.
    A row's journal: journals/<slug>.md or journals/ow-<slug>.md (cut to 24 like spawn.sh's names)."""
    live = {s.get("name") or "" for s in (workers() if rows is None else rows)}
    out = []
    for row in active_rows(state):
        sl = slug(row)
        ow = ("ow-" + sl)[:24].rstrip("-")
        names = [sl, ow]
        # staffed: a live worker named after the row (spawn.sh: ow-<slug> cut to 24, "-2" for a later run; the UI: the slug)
        if any(l and (l in (sl, ow) or l.startswith(ow[:21]) or l.startswith(sl[:21])) for l in live):
            continue
        for n in names:
            m = WAIT_LINE.search(section(read(os.path.join(state, "journals", n + ".md")), "State"))
            if m:
                out.append((row, m.group(1), m.group(2)))
                break
    return out


REPO = r"(?:\.|\.?[A-Za-z0-9][A-Za-z0-9._-]*)"
CHECKS = (
    ("done-gate", re.compile(r"done-gate(?:\.sh)? ({}) ([0-9a-f]{{7,40}})".format(REPO))),
    ("pr-checks", re.compile(r"pr-checks ({}) (\d+)".format(REPO))),
    ("pr-merged", re.compile(r"pr-merged ({}) (\d+)".format(REPO))),
    ("devapi", re.compile(r"devapi(?:\.sh)? GET (/\S*)(?: has (.+))?")),
    ("file", re.compile(r"file (\S.*)")),
    ("after", re.compile(r"after (\d{4}-\d\d-\d\d \d\d:\d\d)")),
)


def run(state, *args, cwd=None):
    """(exit code, output) of a program, never through a shell."""
    try:
        p = subprocess.run(args, env=dict(os.environ, OW_STATE=state, OW_DEV_API_SECONDS="15"), cwd=cwd or state, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=PRED_TIMEOUT)
        return p.returncode, p.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""


def pull_request(state, repo, number):
    workspace = os.environ.get("OW_WORKSPACE") or os.path.dirname(os.path.dirname(state))
    code, out = run(state, "gh", "pr", "view", number, "--json", "state,statusCheckRollup", cwd=os.path.join(workspace, repo))
    try:
        got = json.loads(out) if code == 0 else {}
    except ValueError:
        got = {}
    return got if isinstance(got, dict) else {}


def ended(check):
    # a check run has a status, a commit status only a state
    return check["status"] == "COMPLETED" if check.get("status") else check.get("state") not in (None, "", "PENDING", "EXPECTED")


def holds(state, text):
    """True or False for a known check, None for anything else."""
    text = text.strip().strip("`").strip()
    if "\0" in text:
        return None
    name, m = next(((n, rx.fullmatch(text)) for n, rx in CHECKS if rx.fullmatch(text)), ("", None))
    if name == "done-gate":
        return run(state, os.path.join(BIN, "done-gate.sh"), m.group(1), m.group(2))[0] == 0
    if name == "pr-merged":
        return pull_request(state, m.group(1), m.group(2)).get("state") == "MERGED"
    if name == "pr-checks":
        checks = pull_request(state, m.group(1), m.group(2)).get("statusCheckRollup") or []
        return bool(checks) and all(ended(c) for c in checks)
    if name == "devapi":
        code, out = run(state, os.path.join(BIN, "devapi.sh"), "GET", m.group(1))
        body, _, status = out.rstrip().rpartition("\nHTTP ")
        return code == 0 and bool(re.fullmatch(r"2\d\d", status)) and (m.group(2) or "") in body
    if name == "file":
        path, root = os.path.realpath(os.path.join(state, m.group(1))), os.path.realpath(state)
        return path.startswith(root + os.sep) and os.path.exists(path)
    if name == "after":
        try:
            return datetime.datetime.now() >= datetime.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M")
        except ValueError:
            return None
    return None


def wait_ready(state, rows=None):
    """A line for every wait whose check holds now, and for every wait that is no known check."""
    out = []
    for row, check, then in journal_waits(state, rows):
        now = holds(state, check)
        if now:
            out.append("WAIT-READY {}: {}".format(row, then))
        elif now is None:
            out.append("WAIT-UNKNOWN {}: {}".format(row, check[:160]))
    return out


def due(state, at, settings):
    """For passdelta: what would make the full pass say something new (a wait that holds)."""
    return wait_ready(state)
