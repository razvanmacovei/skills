#!/usr/bin/env python3
"""overwatch-ui: a local console over the overwatch state folder and the host bridge.

Views: Dashboard (the prompt to the manager, what needs you, running tasks, done in 24 h), Tasks
(projects.md rows; a task's worker is its execution, so each task page carries the worker's
console, every action on it and what its transcript says about it), History (finished tasks and
sessions, by day, 100 per page) and Manager. New tasks come only from the Dashboard prompt
(inbox.md, the manager turns an idea into a row). Files are read and edited
directly through the bind mount; everything that needs the claude CLI, gh or an overwatch bin
script goes to the host bridge (bridge/ow_bridge.py). Python standard library only; pages are
rendered on the server, forms post and redirect back.
"""

import collections
import datetime
import hashlib
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, parse_qsl, quote, unquote, urlencode, urlparse

import data
import settings as cfg
import statefiles as sf
import views

STATE = os.environ.get("OW_STATE", "/state")
STATE_HOST = os.environ.get("OW_STATE_HOST", STATE)
BRIDGE = os.environ.get("OW_BRIDGE_URL", "http://host.docker.internal:7317").rstrip("/")
BIND = os.environ.get("OW_BIND", "127.0.0.1")  # the image sets 0.0.0.0; compose publishes it on 127.0.0.1 only
PORT = int(os.environ.get("OW_UI_PORT", "7316"))
ACCENT = os.environ.get("OW_ACCENT", "").strip()  # "" = graphite, "green" = the muted green variant
STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
ICON_PATHS = {"/favicon.ico": "favicon-32.png", "/apple-touch-icon.png": "apple-touch-icon.png"}
LOCAL_HOSTS = ("127.0.0.1", "localhost", "overwatch.localhost")  # overwatch.localhost: a local proxy on port 80, when you have one


def origin_ports(hostname):
    """The ports a posting page may come from: this server's own port, or 80 for the overwatch.localhost proxy."""
    return (80,) if hostname == "overwatch.localhost" else (PORT,)
MAX_FORM = 256 * 1024
TASKS_PAGE = 100
STREAM_DEFAULT = 200
# The live regions poll every few seconds: the session list and the load figures are cached briefly.
CACHE_TTL = {"/agents": 3, "/agents?all=1": 3, "/capacity": 20, "/watchdog": 10, "/models": 60}

POOL = ThreadPoolExecutor(max_workers=8)


_bridge_cache = {}
_bridge_cache_lock = threading.Lock()
_repos_cache = {"at": 0.0, "repos": []}
_repos_lock = threading.Lock()


class BridgeDown(Exception):
    pass


class UserError(Exception):
    def __init__(self, message, code=""):
        super().__init__(message)
        self.code = code  # the bridge's machine-readable refusal (not_live, refused, ambiguous) or ""


# ---------------------------------------------------------------- bridge client and files

def bridge(path, body=None, timeout=60):
    req = urllib.request.Request(BRIDGE + path)
    req.add_header("X-OW-Bridge", read_state(".bridge-token").strip())
    if body is not None:
        req.data = json.dumps(body).encode()
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as err:
        try:
            got = json.loads(err.read())
            msg, code = got.get("error", str(err)), str(got.get("code") or "")
        except (ValueError, AttributeError):
            msg, code = str(err), ""
        raise UserError(msg, code)
    except (urllib.error.URLError, OSError) as err:
        raise BridgeDown("{} ({})".format(BRIDGE, getattr(err, "reason", err)))


def bridge_cached(path, timeout=60):
    """A GET the live regions repeat every few seconds (CACHE_TTL), answered from a short cache."""
    with _bridge_cache_lock:
        hit = _bridge_cache.get(path)
        if hit and time.time() - hit[0] < CACHE_TTL[path]:
            return hit[1]
    r = bridge(path, timeout=timeout)
    with _bridge_cache_lock:
        _bridge_cache[path] = (time.time(), r)
    return r


def repos():
    """Launchable repo folders from the bridge, cached for five minutes."""
    with _repos_lock:
        if time.time() - _repos_cache["at"] < 300 and _repos_cache["repos"]:
            return _repos_cache["repos"]
    r = bridge("/repos", timeout=15)["repos"]
    with _repos_lock:
        _repos_cache.update(at=time.time(), repos=r)
    return r


def state_path(name):
    return os.path.join(STATE, name)


def read_state(name, default=""):
    try:
        with open(state_path(name), encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return default


def one(q, key, default=""):
    return q.get(key, [default])[0]


def with_query(url, **params):
    path, _, frag = url.partition("#")
    sep = "&" if "?" in path else "?"
    return path + sep + urlencode(params) + ("#" + frag if frag else "")


def safe_back(value, default):
    if value and value.startswith("/") and not value.startswith("//") and "\\" not in value:
        return value
    return default


def referer_back(referer):
    """The page a form was posted from, as a local path with its query (the Referer of a same-origin POST); "" for
    anything else. A form without a back field returns there instead of the Dashboard. The note of the previous
    action (ok=, err=, still in the address without JavaScript) is dropped so it is not shown again, and so is the typed
    text of a refused post (keep=, keepk=)."""
    u = urlparse(referer or "")
    if u.scheme != "http" or u.hostname not in LOCAL_HOSTS:
        return ""
    query = urlencode([(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if k not in ("ok", "err", "keep", "keepk")])
    return safe_back(u.path + ("?" + query if query else ""), "")


def moved_back(back, old_row, new_row):
    """Where a move returns: the same page, except that a task page follows the task when the move renamed it (a
    Done row carries its date in the name column, so leaving or entering Done can change the slug)."""
    old, new = (data.slug(data.parse_row(r)["project"]) for r in (old_row, new_row))
    path, sep, query = back.partition("?")
    if old != new and path == "/task/" + old:
        return "/task/" + new + sep + query
    return back


def safe_list(kind):
    try:
        return sf.list_dir(STATE, kind)
    except (OSError, sf.StateError):
        return []


def tail_n(q):
    n = one(q, "n", str(STREAM_DEFAULT))
    return int(n) if n.isdigit() and 1 <= int(n) <= 2000 else STREAM_DEFAULT


# ---------------------------------------------------------------- the model every view reads

def match_task(name, task_names):
    """The projects.md task a ledger project name refers to (the ledger sometimes extends the name)."""
    if not name:
        return ""
    if name in task_names:
        return name
    low = name.lower()
    best = ""
    for t in task_names:
        tl = t.lower()
        if (low.startswith(tl) or tl.startswith(low)) and len(t) > len(best):
            best = t
    return best


def gather(q=None, lines=False):
    """Read every state file and ask the bridge for sessions, capacity and PR states, in parallel.

    A task is a projects.md row and its worker is the task's execution: each live background
    session is attached to the row it works on. lines=True also reads the newest console line of
    every running worker (Dashboard and Tasks only: one transcript read per worker)."""
    q = q or {}
    now = datetime.datetime.fromtimestamp(_clock())
    today = now.date().isoformat()
    ctx = {"today": today, "q_global": "", "state_host": STATE_HOST, "settings": cfg.load(STATE)[0]}
    f_live = POOL.submit(bridge_cached, "/agents")
    f_all = POOL.submit(bridge_cached, "/agents?all=1")
    f_cap = POOL.submit(bridge_cached, "/capacity")
    f_repos = POOL.submit(repos)
    f_wd = POOL.submit(bridge_cached, "/watchdog", 15)

    ledger_text = read_state("ledger.md")
    ledger = data.sections(ledger_text)
    ctx["degraded"] = []  # what the page could not read or reach (rendered as one banner, never a silent blank)
    # the full notify history lives in notify.log (the ledger keeps the last lines); done Roster rows live in
    # ledger-archive/roster-done.md (render-ledger.sh moves them there): the page reads both as if they were in place
    notify_log = read_state("notify.log")
    if notify_log.strip():
        ledger["Notify log"] = ledger.get("Notify log", "") + "\n" + notify_log
    roster_archive = read_state("ledger-archive/roster-done.md")
    if roster_archive.strip():
        ledger["Roster"] = data.merge_tables(ledger.get("Roster", ""), roster_archive)
    decisions_text = read_state("decisions.md")
    ctx["ledger"], ctx["decisions_text"] = ledger, decisions_text
    ctx["decisions"] = data.decision_entries(decisions_text, "Answers")
    ctx["answers"] = data.answers(read_state("answers.md"))
    ctx["tracker_requests"] = data.tracker_requests(read_state("tracker-requests.md"))
    ctx["inbox_all"] = data.inbox(read_state("inbox.md"))
    ctx["suggestions"] = data.suggestions(read_state("suggestions.md"))
    ctx["digest"] = today_digest(today)
    for it in ctx["inbox_all"]:
        it["relay"] = relay_state(it["line"])
    ctx["manager_name"] = data.manager_name(ledger)
    wd_error = ""
    try:
        ctx["watchdog"] = f_wd.result()
    except (BridgeDown, UserError) as err:
        ctx["watchdog"] = None  # bridge down is its own header state; anything else is a degraded page
        wd_error = str(err)

    plines = read_state("projects.md").split("\n")
    try:
        psec = sf.parse_projects(plines)
        ctx["projects_error"] = ""
    except sf.StateError as err:
        psec = {k: {"heading": "", "rows": []} for k, _ in views.SECTIONS}
        ctx["projects_error"] = str(err)
        ctx["degraded"].append("projects.md could not be read: {} (every task is missing from this page until it is fixed)".format(err))
    ctx["sections"] = psec
    tasks = {}
    for key, _ in views.SECTIONS:
        for row in psec[key]["rows"]:
            p = data.parse_row(row)
            tasks.setdefault(p["project"], {"p": p, "section": key, "row": row})
    ctx["tasks"] = tasks
    names = list(tasks)
    ctx["slugs"] = data.task_slugs(names)
    views.use_slugs(ctx["slugs"])
    # an idea's "task: <text>" lands on its row (exact name, or "<row> (..." / "<row>: ..."); no row: a starting
    # placeholder in Running for 30 minutes, then nowhere on the Dashboard; answered ideas are info items
    for it in ctx["inbox_all"]:
        it["task"] = data.idea_task(it["task"], names) or it["task"]
    ctx["idea_placeholders"] = data.idea_placeholders(ctx["inbox_all"], tasks, today, now)[0]
    ctx["answered_ideas"] = data.answered_ideas(ctx["inbox_all"], now)

    # sessions
    try:
        live, everything = f_live.result()["sessions"], f_all.result()["sessions"]
        manager, workers, finished = data.workers(live, everything, ledger)
        ctx["bridge_error"] = ""
    except (BridgeDown, UserError) as err:
        live, everything, manager, workers, finished = [], [], None, [], []
        ctx["bridge_error"] = str(err)
    if wd_error and not ctx["bridge_error"]:
        ctx["degraded"].append("watchdog unavailable: {} (its findings are not shown)".format(wd_error))
    ctx["live"], ctx["everything"], ctx["manager"] = live, everything, manager
    try:
        ctx["capacity"] = data.capacity(f_cap.result().get("text", ""), ctx["settings"])
    except (BridgeDown, UserError):
        ctx["capacity"] = None
    try:
        ctx["repos"] = f_repos.result()
        repo_names = [r["name"] for r in ctx["repos"] if not r["name"].startswith("(")]
        data.use_repos(repo_names)
    except (BridgeDown, UserError):
        repo_names, ctx["repos"] = sorted(data.REPOS), []

    # worker -> task: the ledger's project column when it is exactly a task, else the row that names the worker in a
    # note, else the ledger's project column as an extended task name, else a session named after the task (UI-started
    # workers). The note goes before the prefix match: "overwatch UI, withdraw ..." must not land on a done
    # "overwatch ui" row while the active row names the worker.
    info = {t: {"section": v["section"], "workers": [], "prs": [], "tracker_request": None} for t, v in tasks.items()}
    journals = {f["name"]: f for f in safe_list("journals") if f["name"].endswith(".md")}
    roster = data.table(ledger.get("Roster", ""))
    journal_task = {}
    for r in roster:
        for j in data.split_paths(r.get("journal", "")):  # a cell may list several: "journals/a.md, journals/plan-a.md"
            if j.startswith("journals/"):
                journal_task[j[len("journals/"):]] = match_task(r.get("project", ""), names)
    # a worker's journal is journals/<task slug>.md (bin/spawn.sh's convention, the whole name, runs of punctuation as
    # one dash): it belongs to its task even when the manager leaves the Roster empty, and after the worker's session
    # is gone. The page slug (60 characters, one dash per character) is kept for journals named by older spawns.
    slug_task = {data.slug(t): t for t in names}
    slug_task.update({data.journal_slug(t): t for t in names})
    for name in journals:
        if slug_task.get(name[:-3]):
            journal_task.setdefault(name, slug_task[name[:-3]])
    noted ={n: t for t, v in tasks.items() for n in data.row_workers(v["p"])}
    orphans = []
    for w in workers:
        w["project"] = (w["project"] if w["project"] in info else "") or noted.get(w["name"]) \
            or match_task(w["project"], names) or data.worker_task(w["name"], names) or w["project"]
        w["live"] = True
        jn = w["name"] + ".md"
        if w["project"] in info:
            info[w["project"]]["workers"].append(w)
            w["tracker"] = data.task_tracker(tasks[w["project"]]["p"])
            if jn in journals:
                journal_task.setdefault(jn, w["project"])
        else:
            orphans.append(w)
        w["journal"] = jn if jn in journals else next((j for j, t in journal_task.items() if t == w["project"] and j in journals), "")
    for name in journals:
        if name not in journal_task:
            t = data.worker_task(name[:-3], names)
            if t:
                journal_task[name] = t
    for f in finished:
        jn = f["name"] + ".md"
        f["project"] = journal_task.get(jn, "") or data.worker_task(f["name"], names)
        f["journal"] = jn if jn in journals else ""

    # PR registry: only PRs that belong to a task (ledger live table and roster, projects.md rows, task journals)
    rows = {t: (v["row"], data.task_repo(v["p"])) for t, v in tasks.items()}
    jtexts = [(t, read_state("journals/" + j)) for j, t in journal_task.items() if t and j in journals]
    mentions = data.task_pr_mentions(ledger, rows, jtexts, repo_names, lambda n: match_task(n, names))
    reg = data.pr_registry(mentions)
    refs = ["{}:{}".format(e["repo"], e["n"]) for e in reg if e["repo"]]
    # the PRs the Decision queue names, so their chips in Need you / Info show the state (views.linkify's repo rule)
    queue_refs = []
    for item in data.decision_queue(ledger.get("Decision queue", "")):
        t = match_task(item["task"], names) or match_task(item["project"], names)
        row_repo = data.task_repo(tasks[t]["p"]) if t in tasks else ""
        for r, n in views.pr_refs(item["text"] + "; " + item["details"], row_repo):
            ref = "{}:{}".format(r, n)
            if ref not in refs and ref not in queue_refs:
                queue_refs.append(ref)
    refs += queue_refs[:30]
    gh = {}
    ctx["gh_ok"] = True
    if refs and not ctx["bridge_error"]:
        try:
            gh = bridge("/prs?refs=" + ",".join(refs), timeout=45)["prs"]
            ctx["gh_ok"] = any(not v.get("error") for v in gh.values())
        except (BridgeDown, UserError):
            ctx["gh_ok"] = False
    states = {}
    for ref, got in gh.items():
        r, _, num = ref.rpartition(":")
        if isinstance(got, dict) and not got.get("error") and num.isdigit():
            states[(r, int(num))] = {"state": {"OPEN": "open", "MERGED": "merged", "CLOSED": "closed"}.get(got.get("state", ""), "open"),
                                     "draft": got.get("draft", False), "title": got.get("title", ""), "url": got.get("url", "")}
    views.use_pr_states(states)
    reg = [p for p in sorted(data.apply_gh(reg, gh), key=data.pr_sort_key) if p["tasks"]]
    ctx["prs"] = reg
    for p in reg:
        for t in p["tasks"]:
            if t in info:
                info[t]["prs"].append(p)
    for t in info:
        info[t]["prs"].sort(key=lambda p: p["n"])
    for w in workers:
        w["prs"] = info.get(w["project"], {}).get("prs", [])
    for r in ctx["tracker_requests"]:
        if r["task"] in info:
            info[r["task"]]["tracker_request"] = r
    # the dev redeploy worker is infrastructure: its own strip under the pills, never a Running row, no slot
    deploys = [w for w in orphans if data.is_redeploy(w["name"])]
    orphans = [w for w in orphans if not data.is_redeploy(w["name"])]
    notify_text = ctx["ledger"].get("Notify log", "") + "\n" + read_state("notify.log")
    for w in deploys:
        w["deploy"] = data.deploy_facts(w["name"], notify_text, read_state("journals/" + w["name"] + ".md"))
    ctx["workers"], ctx["finished"], ctx["task_info"], ctx["orphans"], ctx["deploys"] = workers, finished, info, orphans, deploys
    ctx["journal_task"], ctx["journals"] = journal_task, journals

    # each running worker's progress: the x/y of its journal's "## Plan" checklist and the step it is on
    for w in workers:
        w["progress"] = data.plan_progress(read_state("journals/" + w["journal"])) if w.get("journal") else None

    # the newest console line of each running worker, read in parallel
    if lines and workers and not ctx["bridge_error"]:
        futs = {w["name"]: POOL.submit(bridge, "/stream?" + urlencode({"key": w["name"], "n": 12}), None, 15) for w in workers}
        for w in workers:
            try:
                w["last"] = data.last_line(futs[w["name"]].result().get("events", []))
            except (BridgeDown, UserError):
                w["last"] = ""

    # the workers' questions and the manager's answers to them, read from the transcripts in one bridge call
    ctx["qfacts"], ctx["manager_msgs"], ctx["question_task"] = {}, [], {}
    if not ctx["bridge_error"]:
        sessions = question_sessions(ctx, ledger_text)
        mkey = manager_key(ctx)
        keys = list(dict.fromkeys([k for _, k in sessions.values()] + ([mkey] if mkey else [])))[:60]
        got = load_facts_many(keys, ctx) if keys else {}
        ctx["qfacts"] = {n: got[k] for n, (_, k) in sessions.items() if got.get(k)}
        ctx["question_task"] = {n: t for n, (t, _) in sessions.items()}
        ctx["manager_msgs"] = data.manager_decisions(got.get(mkey))
        ctx["facts_cache"] = got

    # what waits for the owner, then one state word per task
    ctx["needs"] = needs(ctx)
    ctx["keep"] = kept(q)
    for n in ctx["needs"]:
        if ctx["keep"].get("key") == "answer {}|{}".format(n["task"], n["ref"]):
            n["keep"] = ctx["keep"]["text"]
    # a task needs the owner only for what the manager puts to them; worker questions, blocked rows and waiting workers
    # show on the task page and leave its state word alone
    open_by_task = {}
    for n in ctx["needs"]:
        if n["open"] and data.reaches_owner(n):
            open_by_task.setdefault(n["task"], []).append(n)
    # taken but not running yet: what the ledger Roster says the manager is doing about it
    roster_status = {}
    for r in roster:
        t = match_task(r.get("project", ""), names)
        if t:
            roster_status.setdefault(t, r.get("status", ""))
    from_idea = {it["task"] for it in ctx["inbox_all"] if it["task"] and it["date"] == today}
    for t, v in tasks.items():
        start, queued = "", None
        if v["section"] == "active" and not info[t]["workers"] and not data.is_dormant(v["p"]):
            # the manager's "(queued: after ..., why)" note: it cannot staff the row yet, so it is not starting
            queued = data.queued_note(v["p"])
            if not queued:
                start = data.start_reason(roster_status.get(t, ""), match_task(t, list(from_idea)) == t, now)
        info[t]["start"] = start
        info[t]["state"] = data.task_state(v["section"], v["p"], bool(info[t]["workers"]), open_by_task.get(t), start)
        info[t]["queued"] = queued if info[t]["state"] == "queued" else None
        info[t]["needs"] = open_by_task.get(t, [])
    # what each queued task waits for, with that row's own state word
    rows_p = {t: v["p"] for t, v in tasks.items()}
    for t in tasks:
        q = info[t]["queued"]
        if q:
            q["waits"] = [dict(w, state=info[w["task"]]["state"] if w["task"] else "")
                          for w in data.queued_waits(q["after"], rows_p) if w["task"] != t]
    counts = {s: 0 for s in data.STATE_ORDER}
    for t in info:
        counts[info[t]["state"]] += 1
    counts["running"] += len(orphans)
    ctx["counts"] = counts
    # a Done row without a leading date gets one from a "done ..." field or its journal, so it is never undated
    task_journal = {}
    for j, t in journal_task.items():
        if t and j in journals:
            task_journal.setdefault(t, j)
    for t, v in tasks.items():
        if v["section"] == "done" and not v["p"]["date"]:
            j = task_journal.get(t, "")
            v["p"]["date"] = data.done_stamp(v["p"], v["row"], read_state("journals/" + j) if j else "",
                                             journals[j]["mtime_ts"] if j else None)
    # a Done row that still waits for the owner is not done yet: it counts and shows as needs you until answered
    ctx["done_recent"] = [t for t in names if tasks[t]["section"] == "done" and info[t]["state"] == "done"
                          and data.done_within(tasks[t]["p"], 24, now)]
    pool = [w for w in workers if not data.is_redeploy(w["name"])]  # the redeploy worker takes no slot
    ctx["stats"] = {
        # need you: the open queue questions (not info) and approvals; info: the open info lines and the answered
        # ideas not closed yet (the green Info block, never counted as need you)
        "running": len(pool), "needs": sum(1 for n in ctx["needs"] if n["open"] and data.reaches_owner(n)),
        "info": sum(1 for n in ctx["needs"] if n["open"] and data.is_info(n)) + len(ctx["answered_ideas"]),
        "queued": counts["queued"],
        "starting": counts["starting"],
        "done_24h": len(ctx["done_recent"]),
        "open_prs": [p for p in reg if p["state"] == "open"], "slots": len(pool),
    }
    return ctx


def manager_key(ctx):
    """The bridge key of the manager's transcript: the live manager's session id, never its name (a stopped session
    can carry the name); not running = the ledger's id."""
    m = ctx.get("manager")
    name, sid = data.manager_ref(ctx["ledger"])
    return (m.get("sessionId", "")[:8] or m.get("id") or m.get("name", "")) if m else (sid or name)


def question_sessions(ctx, ledger_text=""):
    """{session name: (task, bridge key)} whose questions can still wait for the owner: every live worker, and the
    finished or removed sessions of tasks that are not done (removed ones only when the ledger names their id, so a
    missing transcript never makes the bridge scan for it)."""
    open_task = lambda t: t in ctx["tasks"] and ctx["tasks"][t]["section"] != "done"
    out = {}
    for w in ctx["workers"]:
        out[w["name"]] = (w["project"] or w["name"], w["name"])
    for f in ctx["finished"]:
        if open_task(f.get("project")) and f["name"] not in out and (f.get("id") or f["name"]):
            out[f["name"]] = (f["project"], f.get("id") or f["name"])
    ids = data.session_ids(ledger_text)
    for j, t in ctx["journal_task"].items():
        name = j[:-3]
        if open_task(t) and name not in out and ids.get(name):
            out[name] = (t, ids[name])
    return out


def worker_question_needs(ctx, now=None):
    """Every QUESTION a worker sent, with its answer (manager DECISION, answers.md, decisions.md); open while none."""
    out = []
    by_task = {}
    for n, t in ctx.get("question_task", {}).items():
        by_task.setdefault(t, []).append(n)
    qfacts = ctx.get("qfacts") or {}
    for task, names in by_task.items():
        facts = {n: qfacts.get(n) for n in names}
        # numbered like the task page: the task's QUESTION messages by time (data.task_questions)
        for q in data.task_questions(task, facts, ctx.get("manager_msgs"), ctx["answers"], ctx["decisions"], now=now,
                                     manager=ctx.get("manager_name") or "overwatch"):
            ans = q["answer"]
            a = next((x for x in ctx["answers"] if ans and x["line"] == ans.get("line")), None)
            out.append((q["at"], {"kind": "question", "task": task, "time": q["at"].strftime("%H:%M"), "text": q["text"],
                        "n": q["n"], "ref": "worker " + q["worker"], "worker": q["worker"], "key": "question {} {}".format(
                            q["worker"], q["at"].strftime("%Y-%m-%d %H:%M:%S")), "answer": a, "answered_by": ans,
                        "open": not ans}))
    return [n for _, n in sorted(out, key=lambda p: p[0])]  # oldest first across tasks, as before


def needs(ctx):
    """What waits for the owner or the manager: queue questions, worker questions nobody answered yet, merge approvals
    (none while the manager merges under Merge to dev or the row's merge-dev grant), blocked tasks, waiting workers.
    The task page lists them all; the Dashboard only what reaches the owner (data.reaches_owner)."""
    names = list(ctx["tasks"])
    out = []
    for item in data.decision_queue(ctx["ledger"].get("Decision queue", "")):
        ref = "queue " + item["key"]
        # the row the line blocks (task: field) wins over the project column when it names a row
        blocks = match_task(item["task"], names) if item["task"] else ""
        task = blocks or match_task(item["project"], names) or item["project"]
        a = data.queue_answer(ctx["answers"], item)
        elsewhere = data.answered(item, ctx["decisions"])
        out.append({"kind": "question", "task": task, "time": item["time"], "queue_time": item["key"], "text": item["text"],
                    "options": item["options"], "details": item["details"], "project": item["project"],
                    "blocks": blocks or item["task"], "blocks_row": bool(blocks), "recommend": item["recommend"],
                    "done": item["done"], "proposal": item["proposal"], "item": item["item"], "say": item["say"],
                    "command": item["command"], "fields": item["fields"], "name": item["name"],
                    "ago": data.minutes_since(item["time"], datetime.datetime.fromtimestamp(_clock())),
                    "ref": ref, "answer": a, "answered_elsewhere": elsewhere, "open": not a and not elsewhere})
    out += worker_question_needs(ctx)
    merge_all = (ctx.get("settings") or {}).get("merge_dev_default")
    for p in ctx["prs"]:
        if p["state"] != "open" or p.get("draft") or not p["tasks"] or not p["repo"]:
            continue
        task = p["tasks"][0]
        t = ctx["tasks"].get(task)
        if merge_all or t and "merge-dev" in data.task_grants(t["p"]):
            continue  # the manager merges this one itself: Settings > Merge to dev, or the row's grant
        ref = "{} PR #{}".format(p["repo"], p["n"])
        a = data.latest_answer(ctx["answers"], ref)
        out.append({"kind": "approval", "task": task, "time": "", "text": "", "ref": ref, "pr": p, "answer": a,
                    "open": not a})
    for t, v in ctx["tasks"].items():
        if v["section"] == "active" and v["p"]["blocked"]:
            ref = "blocked " + t
            a = data.latest_answer(ctx["answers"], ref)
            out.append({"kind": "blocked", "task": t, "time": "", "text": v["p"]["blocked"], "ref": ref, "answer": a,
                        "open": not a})
    for w in ctx["workers"]:
        if w["status"] in ("waiting", "blocked"):
            task = w["project"] or w["name"]
            at = data._at("", w["check_time"], datetime.datetime.now()) if w.get("check_time") else None
            ans = data.question_answer({"worker": w["name"], "at": at}, task, [w["name"]], ctx.get("manager_msgs"),
                                       ctx["answers"], ctx["decisions"]) if at else None
            a = next((x for x in ctx["answers"] if ans and x["line"] == ans.get("line")), None)
            out.append({"kind": "waiting", "task": task, "time": w["check_time"],
                        "text": data.strip_shas(w["check"]), "ref": "worker " + w["name"], "worker": w["name"],
                        "answer": a, "answered_by": ans, "open": not ans})
    out.sort(key=lambda n: not n["open"])
    return out


# ---------------------------------------------------------------- notifications: snapshots by content hash

SNAPS = collections.OrderedDict()
SNAPS_MAX = 256
_snaps_lock = threading.Lock()


def remember(snap):
    """Keep a notification snapshot and return its id (a hash of its content, so equal states share one entry)."""
    sid = hashlib.sha1(json.dumps(snap, sort_keys=True).encode()).hexdigest()[:16]
    with _snaps_lock:
        SNAPS[sid] = snap
        SNAPS.move_to_end(sid)
        while len(SNAPS) > SNAPS_MAX:
            SNAPS.popitem(last=False)
    return sid


def notify_state(q):
    """GET /notify.json?since=<id>: the events between the snapshot the page holds and now, the new id, the pool
    colour. An unknown id (first poll, server restarted) gives a new baseline and no events."""
    ctx = gather()
    snap = data.notify_snapshot(ctx)
    with _snaps_lock:
        old = SNAPS.get(one(q, "since"))
    # app: the app.js version this server serves; a hidden tab still on an older one reloads itself (app.js)
    return {"id": remember(snap), "events": data.transitions(old, snap), "pool": snap["pool"], "app": views.asset_v("app.js")}


_page_snap = threading.local()
# the page request this thread serves: refresh (app.js's 10 s live refresh, X-Requested-With: refresh), have (the
# region hashes the page holds, X-OW-Have "key:hash ..."), etag (set by chrome() for the handler)
_req = threading.local()


def is_refresh():
    return bool(getattr(_req, "refresh", False))


def parse_have(header):
    out = {}
    for part in (header or "").split():
        k, _, h = part.partition(":")
        if k and h:
            out[k] = h
    return out


def chrome(title, body, active, ctx, q, url="", body_class=""):
    err, ok = one(q, "err"), one(q, "ok")
    ctx["accent"] = ACCENT
    if "task_info" in ctx:  # a gathered page carries its notification baseline and the pool colour
        snap = data.notify_snapshot(ctx)
        ctx["snap_id"], ctx["pool"] = remember(snap), snap["pool"]
        _page_snap.id = ctx["snap_id"]
    ctx["regions"] = views.collected_regions()
    if is_refresh() and ctx["regions"]:
        # the live refresh gets only what it lacks: an ETag over the whole live state (304 when it matches), else the
        # dock and the regions whose hash differs from the page's (views.refresh_doc)
        dock_html = views.dock(active, ctx)
        _req.etag = '"{}"'.format(hashlib.sha1("|".join([ctx.get("snap_id", ""), ctx.get("pool", ""), dock_html,
                                                         views.regions_attr(ctx["regions"])]).encode()).hexdigest()[:20])
        return views.refresh_doc(active, ctx, ctx["regions"], getattr(_req, "have", {}))
    notice = views.degraded_box(ctx.get("degraded")) + (views.notice_box(err) if err else "")
    return views.page(title, body, active, ctx, notice=notice, toast=views.toast_box(ok), url=url, body_class=body_class)


class Redirect(Exception):
    def __init__(self, location):
        super().__init__(location)
        self.location = location


def redirect_to(location):
    raise Redirect(location)


# ---------------------------------------------------------------- pages

def dashboard_page(q):
    if one(q, "w"):
        return redirect_to("/workers?" + urlencode({"w": one(q, "w")}))
    ctx = gather(q, lines=True)
    ctx["dec"] = one(q, "dec")  # the Decisions page shown (its queue hash); app.js keeps it in the address
    return chrome("Dashboard", views.dashboard(ctx), "/", ctx, q, body_class="is-dash")


def workers_redirect(q):
    """The Workers view is gone: a worker is its task's execution, so its console lives on the task page."""
    if one(q, "new") == "1":
        return redirect_to("/")
    key = one(q, "w")
    if not key:
        return redirect_to("/tasks")
    ctx = gather(q)
    w = next((x for x in ctx["workers"] if key in (x["name"], x["id"])), None)
    if w and w["project"] in ctx["tasks"]:
        return redirect_to(views.task_href(w["project"]))
    f = next((x for x in ctx["finished"] if key in (x["name"], x["id"])), None)
    if f and f.get("project") in ctx["tasks"]:
        return redirect_to(views.task_href(f["project"]) + "?" + urlencode({"w": f["name"]}))
    return redirect_to("/task/" + quote(key))


def find_session(key, ctx):
    """(session row, live?) for a name, short id or session id."""
    for row in ctx["live"] + ctx["everything"]:
        if key in (row.get("name"), row.get("id")) or (len(key) >= 8 and row.get("sessionId", "").startswith(key)):
            return row, row in ctx["live"]
    return None, False


def selected_worker(key, ctx):
    """The worker dict the console shows: a live worker, the manager or a finished session."""
    for w in ctx["workers"]:
        if key in (w["name"], w["id"]):
            return w
    s, is_live = find_session(key, ctx)
    if s is None:
        return None
    name = s.get("name") or s.get("id") or s.get("sessionId", "")[:8]
    fin = next((f for f in ctx["finished"] if f["name"] == name or f["id"] == s.get("id")), {})
    status = {"busy": "working", "waiting": "waiting", "idle": "idle"}.get(s.get("status", ""), "idle") if is_live else "done"
    return {"name": name, "id": s.get("id") or s.get("sessionId", "")[:8], "project": "manager"
            if s.get("kind") != "background" else fin.get("project", ""), "status": status, "started": s.get("startedAt"),
            "repo": data.repo_of(s.get("cwd", "")), "kind": s.get("kind", "background"), "live": is_live,
            "finished": not is_live, "prs": [], "tracker": [], "journal": fin.get("journal", ""), "check": "", "model": ""}


def load_stream(w, n):
    key = w["name"] if w.get("live") else (w.get("id") or w["name"])
    try:
        r = bridge("/stream?" + urlencode({"key": key, "n": n}), timeout=30)
    except (BridgeDown, UserError) as err:
        return {"error": "Could not read the transcript: {}".format(err), "events": []}
    f = load_facts(key) or {}
    return {"events": data.pin_start(r.get("events", []), f.get("first_prompt", ""), f.get("first", "")),
            "last": r.get("last_activity", "")}


def stream_fragment(q):
    """The console body for app.js, its last activity and the session's activity line (data.activity_line)."""
    key = one(q, "w")
    if not key:
        return "", "", ""
    try:
        live = bridge("/agents", timeout=15)["sessions"]
    except (BridgeDown, UserError):
        live = []
    s = next((s for s in live if s.get("name") == key), None)
    st = load_stream({"name": key, "live": s is not None}, tail_n(q))
    status = data.SESSION_STATUS.get(s.get("status", ""), "idle") if s else "done"
    return views.stream_lines(st), st.get("last", ""), data.activity_line(status, st.get("events"), st.get("last", ""))


def fill_template(text, manager_name):
    if manager_name:
        text = text.replace("<OVERWATCH-NAME>", manager_name)
    return text.replace("<STATE>", STATE_HOST)


def template_text(ctx, row="", name=""):
    path = "/template" + ("?" + urlencode({"row": row, "name": name}) if row else "")
    try:
        return fill_template(bridge(path).get("text", ""), ctx["manager_name"])
    except (BridgeDown, UserError):
        return ""


def taken_names(ctx):
    """Session names a new worker may not take: live sessions and existing prompts/<name>.md files."""
    names = {s.get("name") for s in ctx["live"] if s.get("name")}
    names |= {f["name"][:-3] for f in safe_list("prompts") if f["name"].endswith(".md")}
    return names


TASK_SETS = ("done24", "prs", "digests")  # the Tasks filters behind the Dashboard pills "done, 24 h" and "PRs open"


def tasks_page(q):
    """Every task, open and finished, with the sessions that never had a task, newest first in day blocks (Today,
    Yesterday, dated days), TASKS_PAGE per page; filtered by state, searched over names, goals, PR numbers and
    journal text."""
    ctx = gather(q, lines=True)
    if ctx["projects_error"]:
        return chrome("Tasks", views.notice_box("projects.md is not in the expected shape", ctx["projects_error"]), "/tasks", ctx, q)
    f = one(q, "f", "all")
    f = f if f in ("all",) + data.STATE_ORDER + TASK_SETS else "all"
    term = one(q, "q").strip()
    page = one(q, "page", "1")
    page = int(page) if page.isdigit() else 1
    task_journals = {}
    for j, t in ctx["journal_task"].items():
        if t and j in ctx["journals"]:
            task_journals.setdefault(t, []).append(j)
    ideas = {}
    for it in ctx["inbox_all"]:
        if it["task"]:
            ideas.setdefault(it["task"], it["date"] + " " + it["time"])
    entries = []
    for t, v in ctx["tasks"].items():
        info = ctx["task_info"][t]
        texts = [read_state("journals/" + j) for j in task_journals.get(t, [])] if term else []
        if not data.task_matches(term, t, v["row"], info["prs"], texts):
            continue
        js = task_journals.get(t, [])
        jtext = read_state("journals/" + js[0]) if js else ""
        when = data.task_when(v["p"], v["section"], info["workers"][0].get("started") if info["workers"] else None,
                              jtext, ctx["journals"][js[0]]["mtime_ts"] if js else None, ideas.get(t, ""))
        # one line on what came of it: the Done row's note, else the journal's newest Done bullet, else the goal
        outcome = data.task_outcome(v["p"], v["section"], data.journal_progress(jtext) if jtext and v["section"] != "done"
                                    else None) or v["p"]["goal"]
        entries.append({"kind": "task", "task": t, "state": info["state"], "date": when[:10], "time": when[11:16],
                        "outcome": outcome})
    # the dev redeploy worker is listed here and nowhere else (it is not a task and takes no slot)
    for kind, lst in (("orphan", ctx["orphans"]), ("deploy", ctx["deploys"])):
        for w in lst:
            if data.task_matches(term, w["name"], "", []):
                ts = datetime.datetime.fromtimestamp(w["started"] / 1000) if w.get("started") else None
                entries.append({"kind": kind, "session": w, "state": "running", "date": ts.strftime("%Y-%m-%d") if ts else "",
                                "time": ts.strftime("%H:%M") if ts else ""})
    for s_ in ctx["finished"]:
        if not s_.get("project") and data.task_matches(term, s_["name"], "", []):
            ts = datetime.datetime.fromtimestamp(s_["started"] / 1000) if s_.get("started") else None
            entries.append({"kind": "session", "session": s_, "state": "done", "date": ts.strftime("%Y-%m-%d") if ts else "",
                            "time": ts.strftime("%H:%M") if ts else ""})
    counts = {k: 0 for k in data.STATE_ORDER}
    for x in entries:
        counts[x["state"]] += 1
    # the Dashboard pills' sets: exactly what each pill counts (done in the last 24 h, tasks with an open PR)
    in_set = {"done24": lambda x: x["kind"] == "task" and x["task"] in ctx["done_recent"],
              "prs": lambda x: x["kind"] == "task" and any(p["state"] == "open" for p in ctx["task_info"][x["task"]]["prs"])}
    for k, fn in in_set.items():
        counts[k] = sum(1 for x in entries if fn(x))
    # every Daily digest, closed or not, as its own grey row: listed under All and the Digests filter, never counted as a
    # task
    digests = [{"kind": "digest", "state": "", "date": d["date"], "time": d["time"], "digest": d}
               for d in all_digests() if not term or term.lower() in ("daily digest " + d["date"]).lower()]
    counts["digests"] = len(digests)
    shown = [x for x in entries if f == "all" or (in_set[f](x) if f in in_set else x["state"] == f)]
    shown += digests if f in ("all", "digests") else []
    rows, page, pages = data.paginate(data.history_sort(shown), page, TASKS_PAGE)
    blocks = data.day_blocks(rows, datetime.date.today())
    tctx = dict(ctx, filter=f, term=term, counts=counts, total=len(entries), blocks=blocks, page=page, pages=pages)
    return chrome("Tasks", views.tasks_view(tctx), "/tasks", ctx, q)


def history_redirect(q):
    """History is part of Tasks now: finished work is the Done filter."""
    params = {"f": "done"}
    if one(q, "q"):
        params["q"] = one(q, "q")
    if one(q, "j"):
        return redirect_to("/journal?" + urlencode({"f": one(q, "j")}))
    return redirect_to("/tasks?" + urlencode(params))


def session_page(q, key, ctx):
    """A session that belongs to no task row: its console, and a way to give it a row."""
    sel = selected_worker(key, ctx)
    if sel is None:
        return chrome("Task", views.empty("No task called {}".format(key.replace("-", " ")),
                                          '<a href="/tasks">All tasks</a>'), "/tasks", ctx, q)
    ctx.update(selected=sel, stream=load_stream(sel, tail_n(q)), n=tail_n(q), q=one(q, "q"))
    return chrome(sel["name"], views.session_page(ctx), "/tasks", ctx, q)


def task_page(q, slug, prefill=None, name=None):
    ctx = gather(q)
    task = name if name in ctx["tasks"] else next((t for t, s in ctx["slugs"].items() if s == slug), None)
    if task is None:
        # an old link: the 60-character slug several tasks used to share opens the first of them, as it always did
        old = next((t for t in ctx["tasks"] if data.slug(t) == slug), None)
        if old is not None:
            return redirect_to(views.task_href(old) + ("?" + urlencode(q, doseq=True) if q else ""))
        return session_page(q, slug, ctx)
    t = ctx["tasks"][task]
    info = ctx["task_info"][task]
    ctx.update(p=t["p"], section=t["section"], row=t["row"], info=info, n=tail_n(q), q=one(q, "q"), task=task)
    ctx["compose"] = one(q, "compose") == "1"
    ctx["needs"] = [n for n in ctx["needs"] if n["task"] == task and n["open"] or n["task"] == task and n.get("answer")]
    # the session to watch: ?w=, else its live worker, else the finished session or journal of the task
    key = one(q, "w")
    cand = [w["name"] for w in info["workers"]]
    if not key and cand:
        key = cand[0]
    # not launched yet: say so calmly instead of asking the bridge for a transcript that does not exist
    waiting = not key and not cand and info["state"] in ("starting", "queued")
    if waiting:
        ctx["waiting_start"] = info.get("start") or info["state"]
    if not key and not waiting:
        key = next((f["name"] for f in ctx["finished"] if f.get("project") == task), "")
    # sessions the manager stopped and removed: named on the row and in the Notify log's "retired worker" lines
    own_journals = [j for j, tt in ctx["journal_task"].items() if tt == task]
    gone = dict(data.past_workers(t["p"], ctx["ledger"].get("Notify log", ""), own_journals))
    if not key:
        key = next(iter(gone), "")  # reopened and waiting for its successor: the history stays on the page
    if not key and not waiting:
        key = next((j[:-3] for j in own_journals), "")
    sel = selected_worker(key, ctx) if key else None
    if sel is None and key:
        # removed session: the transcript is still on disk and the bridge finds it by name
        sel = {"name": key, "id": gone.get(key, ""), "project": task, "status": "done", "started": None,
               "repo": data.task_repo(t["p"]), "kind": "background", "live": False, "finished": True, "removed": key in gone,
               "prs": [], "tracker": [], "check": "", "model": "",
               "journal": key + ".md" if key + ".md" in ctx["journals"] else next((j for j in own_journals if j in ctx["journals"]), "")}
    if sel:
        ctx["selected"] = sel
        ctx["sends"] = sends_for(sel["name"])
        # the console is outside every live region: a live refresh reads the stream only for a live worker, whose
        # latest line sits under the timeline's now step
        ctx["stream"] = load_stream(sel, ctx["n"]) if sel.get("live") or not is_refresh() else {"events": [], "last": ""}
        ctx["facts"] = session_details(sel, ctx)
    ctx["sessions"] = list(dict.fromkeys(cand + [f["name"] for f in ctx["finished"] if f.get("project") == task] + list(gone)))
    # launch again: the same form as New task, without the row
    if one(q, "launch") == "1" or prefill is not None:
        pf = dict(prefill or {})
        base = data.worker_name(task)
        pf.setdefault("worker", data.next_free_name(base, taken_names(ctx)))
        pf.setdefault("repo", next((r["path"] for r in ctx["repos"] if r["name"] == data.task_repo(t["p"])), ""))
        model = next((x["value"] for x in t["p"]["tags"] if x["key"] == "model"), "")
        pf.setdefault("model", {"sonnet": "claude-sonnet-5-6", "fable": "claude-fable-5-2"}.get(model, ctx["settings"]["worker_model"]))
        if "prompt" not in pf:
            pf["prompt"] = previous_prompt(sel["name"] if sel else "", pf["worker"]) or template_text(
                ctx, task if t["section"] == "active" else "", pf["worker"])
        ctx["launch"] = pf
    task_journals = [j for j, tt in ctx["journal_task"].items() if tt == task and j in ctx["journals"]]
    texts = [read_state("journals/" + j) for j in task_journals]
    ctx["gallery"] = data.gallery(texts, list_images)
    ctx["comments"] = comments_by_image() if ctx["gallery"] else {}
    jname = (sel or {}).get("journal") or next((j for j, tt in ctx["journal_task"].items() if tt == task and j in ctx["journals"]), "")
    if jname:
        try:
            ctx["journal"] = {"name": jname, "text": sf.read_browse(STATE, "journals", jname),
                              "mtime": ctx["journals"][jname]["mtime"]}
        except (OSError, sf.StateError, KeyError):
            pass
    ctx["progress"] = data.journal_progress(ctx["journal"]["text"]) if ctx.get("journal") else None
    ctx["plan"] = data.plan_zones(ctx["progress"], t["section"])
    if t["section"] != "done":
        # after the plan's open steps, the manager's "next" for the task's worker (ledger Live sessions), once
        live_row = next((r for r in data.table(ctx["ledger"].get("Live sessions", ""))
                         if r.get("name") in ctx["sessions"] or match_task(r.get("project", ""), list(ctx["tasks"])) == task), {})
        ctx["plan"]["after"] = data.next_after_plan(live_row.get("next", ""), ctx["plan"])
    ctx["timeline"] = task_timeline(ctx, task, info, sel, task_journals)
    if ctx["compose"] and WORKER_REF.match(one(q, "ref")):  # ?compose=1&ref=worker x&re=...: the Answer link, no JS
        ctx["compose_ref"], ctx["compose_re"] = one(q, "ref"), " ".join(one(q, "re").split())[:200]
    kind, _, key = ctx["keep"].get("key", "").partition(" ")
    if kind == "compose" and key.rpartition("|")[0] == task:  # a refused send from the dialog: open again, text kept
        ctx["compose"], ctx["compose_ref"], ctx["compose_re"] = True, key.rpartition("|")[2] or "-", ctx["keep"]["text"]
        ctx["compose_err"] = one(q, "err")
    return chrome(task, views.task_page(ctx), "/tasks", ctx, q,
                  url=views.task_href(task) + "?launch=1" if prefill is not None else "")


WORKER_REF = re.compile(r"^worker [a-z0-9][a-z0-9-]{0,63}$")


def task_timeline(ctx, task, info, sel, task_journals):
    """The task page's timeline: one /facts call for every session of the task, then data.task_timeline."""
    names = list(dict.fromkeys(ctx.get("sessions", []) + ([sel["name"]] if sel else [])))
    finished = {f["name"]: f for f in ctx["finished"]}
    keys = {}
    for n in names:
        w = next((x for x in info["workers"] if x["name"] == n), None) or finished.get(n) or (sel if sel and sel["name"] == n else {"name": n})
        keys[n] = facts_key(dict(w, live=bool(w.get("live"))), ctx)
    cached = ctx.get("facts_cache") or {}
    missing = [k for k in dict.fromkeys(keys.values()) if k not in cached]
    facts = dict(cached, **(load_facts_many(missing, ctx) if missing and not ctx["bridge_error"] else {}))
    p = ctx["p"]
    by_name = {n: facts.get(k) for n, k in keys.items()}
    # one numbered list for the timeline and Progress: the QUESTION messages, then the journal's other open questions
    pr = ctx.get("progress") or {}
    jat = data.parse_local(pr["updated"] + ":00") if len(pr.get("updated", "")) == 16 else None
    ctx["questions"] = data.task_questions(
        task, by_name, ctx.get("manager_msgs"), ctx["answers"], ctx["decisions"], pr.get("questions") or (), jat,
        (sel or {}).get("name") or (ctx["journal"]["name"][:-3] if ctx.get("journal") else ""),
        manager=ctx.get("manager_name") or "overwatch")
    for q in ctx["questions"]:
        q["ref"] = "worker " + q["worker"] if q["worker"] else ""
    j = ctx.get("journal") or {}
    plan_at = jat or data._stamp(j.get("mtime", ""))[0]  # the journal's "updated:" stamp, else its file time
    return data.task_timeline(
        task, [task] + names, info.get("prs", []), by_name,
        ctx["ledger"].get("Notify log", ""), ctx["answers"], ctx["decisions"], ctx["needs"], info.get("tracker_request"),
        p["date"] if ctx["section"] == "done" else "", ctx.get("manager_name") or "overwatch", set(task_journals),
        manager_msgs=ctx.get("manager_msgs", ()), questions=ctx["questions"], plan=(ctx.get("plan") or {}).get("past", ()),
        plan_at=plan_at, plan_by=(sel or {}).get("name") or j.get("name", "")[:-3])


def load_facts_many(keys, ctx=None):
    """{key: facts} for several sessions in one bridge call; a session whose transcript cannot be read is left out.
    A failed call is recorded in ctx["degraded"] (the page says so): questions and answers read from transcripts are
    missing until it works again, which must never look like "nothing needs you"."""
    try:
        got = bridge("/facts?" + urlencode({"keys": ",".join(keys[:60])}), timeout=30)["facts"]
    except (BridgeDown, UserError, KeyError) as err:
        if ctx is not None:
            ctx.setdefault("degraded", []).append(
                "session facts unavailable: {} (worker questions, answers and timelines are incomplete)".format(err or "no facts"))
        return {}
    return {k: v for k, v in got.items() if v and not v.get("error")}


def facts_key(w, ctx):
    """The bridge key of a session's transcript: a live name, a finished session's id, else the ledger's id for it."""
    if w.get("live"):
        return w["name"]
    if w.get("id"):
        return w["id"]
    return data.session_ids(read_state("ledger.md")).get(w["name"], w["name"])


def load_facts(key):
    """What the transcript says about a session (bridge /facts, read only); None when it cannot be read."""
    try:
        f = bridge("/facts?" + urlencode({"keys": key}), timeout=30)["facts"].get(key)
    except (BridgeDown, UserError, KeyError):
        return None
    return f if f and not f.get("error") else None


def session_details(w, ctx, now=None):
    """The task page's details block: duration, model, turns, tool calls, subagents, last activity.

    Read passively: the bridge reads the transcript. No session is asked anything. The start prompt is not here: it is
    the console's pinned first row."""
    f = load_facts(facts_key(w, ctx)) or {}
    now = now or datetime.datetime.now()
    start = datetime.datetime.fromtimestamp(w["started"] / 1000) if w.get("started") else data.parse_local(f.get("first", ""))
    last = data.parse_local(f.get("last_at", ""))
    end = now if w.get("live") else last
    if not f and not start:
        return None
    return {"live": bool(w.get("live")), "start": start, "end": end,
            "duration": data.duration((end - start).total_seconds()) if start and end else "",
            "model": data.model_label(f.get("model", "")), "turns": f.get("turns"),
            "messages": f.get("messages"), "tool_calls": f.get("tool_calls"), "subagents": f.get("subagents"),
            "last": last, "mode": f.get("permission_mode", "")}


def previous_prompt(old_name, new_name):
    """The prompt of the task's last worker with the name swapped, so a relaunch starts from what worked."""
    if not old_name:
        return ""
    try:
        text = sf.read_browse(STATE, "prompts", old_name + ".md")
    except (OSError, sf.StateError):
        return ""
    return re.sub(r"\b{}\b".format(re.escape(old_name)), new_name, text)


def manager_page(q):
    ctx = gather(q)
    m = ctx["manager"]
    # by session id, never by name: a stopped session can carry the manager's name; not running = the ledger's id
    key = manager_key(ctx)
    mf = (ctx.get("facts_cache") or {}).get(key) or (load_facts(key) if key else None) or {}
    ctx["n"], ctx["q"] = tail_n(q), one(q, "q")
    mctx = {"manager": m, "manager_name": ctx["manager_name"], "facts": mf,
            "context": data.context_load(mf) if mf.get("last") else None,
            "queue": data.decision_queue(ctx["ledger"].get("Decision queue", "")),
            "inbox": [i for i in ctx["inbox_all"] if i["new"]], "answers": [a for a in ctx["answers"] if a["pending"]],
            "tracker": [r for r in ctx["tracker_requests"] if not r["done"]], "n": ctx["n"], "q": ctx["q"],
            "bridge_error": ctx["bridge_error"]}
    if m:
        sel = selected_worker(key, ctx)
        if sel:
            sel["project"] = ""
            mctx["selected"] = sel
            mctx["sends"] = sends_for(sel["name"])
            # the console polls itself (/stream); a live refresh of this page never shows the stream
            mctx["stream"] = {"events": [], "last": ""} if is_refresh() else load_stream(sel, ctx["n"])
    return chrome("Manager", views.manager_view(mctx), "/manager", ctx, q)


DIGEST_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def digest_closed_path(date):
    return state_path("digest/.closed-" + date)


def digest_info(date):
    """{date, label, summary} of digest/<date>.md, None when there is no such file. summary: its first prose line."""
    if not DIGEST_DATE.match(date or ""):
        return None
    text = read_state("digest/{}.md".format(date), None)
    if text is None:
        return None
    summary = next((l.strip() for l in text.split("\n") if l.strip() and not l.lstrip().startswith(("#", "|", "-", "*", ">"))), "")
    d = datetime.date.fromisoformat(date)
    return {"date": date, "label": "{} {} {}".format(d.day, d.strftime("%b"), d.year), "summary": summary}


def all_digests():
    """[{date, label, time}] of every digest/<date>.md, newest first (time: the file's, for the Tasks list)."""
    out = []
    for f in safe_list("digest"):
        if f["name"].endswith(".md") and DIGEST_DATE.match(f["name"][:-3]):
            d = datetime.date.fromisoformat(f["name"][:-3])
            out.append({"date": f["name"][:-3], "label": "{} {} {}".format(d.day, d.strftime("%b"), d.year),
                        "time": f["mtime"][11:16] if f["mtime"][:10] == f["name"][:10] else ""})
    return sorted(out, key=lambda d: d["date"], reverse=True)


def today_digest(today):
    """Today's digest for the grey Daily digest card, until the owner closes it (digest/.closed-<date>, a marker the UI
    keeps; the manager never reads it)."""
    if os.path.exists(digest_closed_path(today)):
        return None
    return digest_info(today)


def preview_page(q):
    """GET /preview: one inert sample of every item kind, from in-code fixtures; reads and writes no state."""
    return views.page("Item kinds", views.preview_view(), None, {"accent": ACCENT})


def digest_page(q):
    """GET /digest?d=YYYY-MM-DD: the digest as a read-only page, labelled Daily digest with its date, and Close;
    &part=1: only the heading and the rendered file, what the digest dialog shows (no page, no gather)."""
    d = digest_info(one(q, "d"))
    text = read_state("digest/{}.md".format(d["date"])) if d else ""
    error = "" if d else "There is no daily digest for {}".format(one(q, "d") or "that day")
    if one(q, "part") == "1":
        return views.digest_part(d, text, error)
    return chrome("Daily digest", views.digest_view(d, text, error), "/", gather(q), q)


def act_digest_close(f):
    """Close the Daily digest card: a marker file beside it, so it stays closed in every browser."""
    date = one(f, "date")
    if not DIGEST_DATE.match(date):
        raise UserError("no such digest")
    with open(digest_closed_path(date), "w") as fh:
        fh.write(datetime.datetime.now().strftime("%Y-%m-%d %H:%M") + "\n")
    return with_query(safe_back(one(f, "back"), "/"), ok="Digest closed")


def journal_page(q):
    name = one(q, "f")
    folder, _, base = name.rpartition("/")
    folder = folder or "journals"
    if folder == "digest" and base.endswith(".md") and DIGEST_DATE.match(base[:-3]):
        return redirect_to("/digest?" + urlencode({"d": base[:-3]}))  # a digest is always labelled as one
    ctx = gather(q)
    task = ctx["journal_task"].get(base, "") if folder == "journals" else ""
    task = task if task in ctx["tasks"] else ""
    try:
        if folder not in ("journals", "digest"):
            raise sf.StateError("bad folder")
        text = sf.read_browse(STATE, folder, base)
        mtime = datetime.datetime.fromtimestamp(os.stat(os.path.join(STATE, folder, base)).st_mtime)
        body = views.journal_view(base, text, mtime.strftime("%Y-%m-%d %H:%M"), task=task)
    except (OSError, sf.StateError):
        body = views.journal_view(base, "", "", error="There is no journal called {}".format(base), task=task)
    return chrome(base or "Journal", body, "/tasks", ctx, q)


# ---------------------------------------------------------------- actions (POST)

def launch(name, repo, prompt, model, task):
    """Start a worker for a task through the bridge, then leave a line in the ledger's notify log so the
    manager sees who staffed the row (it must not start a second worker for it)."""
    bridge("/launch", {"name": name, "repo": repo, "prompt": prompt, "model": model}, timeout=150)
    try:
        bridge("/notify", {"text": "UI started worker {} on task {}".format(name, task)})
    except (BridgeDown, UserError):
        pass


def act_task_new(f):
    """Add as task: one Active row in projects.md for a live session that has none; the row names the session in a
    note so the session maps to it. New work starts from the Dashboard prompt instead (inbox.md)."""
    name = " ".join(one(f, "name").split())
    if not name:
        raise UserError("the task needs a name")
    path = state_path("projects.md")
    lines = read_state("projects.md").split("\n")
    existing = {data.slug(data.parse_row(r)["project"]) for k, _ in views.SECTIONS for r in sf.parse_projects(lines)[k]["rows"]}
    if data.slug(name) in existing:
        raise UserError("a task called {} already exists".format(name))
    worker = one(f, "worker").strip()
    if worker and not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,23}", worker):
        raise UserError("a session name is lowercase letters, digits and dashes, 24 at most")
    tags = sf.build_tags(repo=one(f, "repo").strip())
    if worker:
        tags = (tags + " (worker {}, added from the UI {})".format(worker, datetime.datetime.now().strftime("%H:%M"))).strip()
    row = sf.build_row(name, one(f, "goal") or name, one(f, "source"), tags)
    sf.projects_add(path, "active", row)
    return with_query("/task/" + data.slug(name), ok="Task added")


def act_task_launch(f):
    """Launch again: a new worker for an existing task (moved back to Active when it was parked or done)."""
    section, row, task = one(f, "section"), one(f, "row"), one(f, "task")
    launch(one(f, "worker").strip(), one(f, "repo"), one(f, "prompt"), one(f, "model") or views.MODELS[0][0], task)
    back = views.task_href(task)
    if section in ("parked", "done"):
        try:
            back = moved_back(back, row, sf.projects_move(state_path("projects.md"), section, row, "active"))
        except sf.StateError as err:
            # the worker runs; say that the row stayed where it was instead of pretending it moved
            return with_query(back, err="Started {}, but the row stayed under {}: {}".format(one(f, "worker").strip(), section, err))
    return with_query(back, ok="Started " + one(f, "worker").strip())


def act_stop(f):
    r = bridge("/stop", {"id": one(f, "id")})
    return with_query(safe_back(one(f, "back"), "/tasks"), ok="Stopped {}".format(r.get("name")))


def act_rm(f):
    r = bridge("/rm", {"id": one(f, "id")})
    return with_query(safe_back(one(f, "back"), "/tasks"), ok="Removed {}".format(r.get("name")))


# What was typed on a task page or the manager console, with its state (sending, delivered, failed), kept here so a
# reload while the relay runs (about 13 s) shows the line again: the page embeds the sends of its session
# (views.console, data-sends), the console's poll carries their states (X-Sends) and app.js marks a line read once the
# transcript shows it. The request thread keeps running when the page that posted it goes away, so a send the server
# took is finished and recorded either way. Memory only: a container restart forgets them.
SENDS = collections.OrderedDict()  # id -> {"id", "to", "text", "at" (epoch), "clock" (HH:MM:SS), "state", "error"}
SENDS_MAX = 200
SENDS_KEEP = 30 * 60  # seconds a send is shown again after a reload
SEND_ID = re.compile(r"^[A-Za-z0-9_-]{6,40}$")
_sends_lock = threading.Lock()


def send_tracked(to, text, sid=""):
    """bridge /send with the send recorded first and its outcome after; sid: the page's id for it (app.js), else one is
    made. Errors are recorded as failed and raised as before."""
    sid = sid if SEND_ID.match(sid or "") else hashlib.sha1("{}|{}|{}".format(to, text, time.time()).encode()).hexdigest()[:16]
    now = time.time()
    with _sends_lock:
        SENDS[sid] = {"id": sid, "to": to, "text": text, "at": now, "clock": time.strftime("%H:%M:%S", time.localtime(now)),
                      "state": "sending", "error": ""}
        SENDS.move_to_end(sid)
        while len(SENDS) > SENDS_MAX:
            SENDS.popitem(last=False)
    try:
        r = bridge("/send", {"to": to, "text": text}, timeout=200)
    except (UserError, BridgeDown) as err:
        _send_mark(sid, "failed", str(err) or "the send failed")
        raise
    _send_mark(sid, "delivered")
    return r


def _send_mark(sid, state, error=""):
    with _sends_lock:
        if sid in SENDS:
            SENDS[sid].update(state=state, error=error)


def sends_for(to, now=None):
    """The sends to this session in the last SENDS_KEEP, oldest first (copies)."""
    now = time.time() if now is None else now
    with _sends_lock:
        return [dict(s) for s in SENDS.values() if s["to"] == to and now - s["at"] < SENDS_KEEP]


def act_send(f):
    r = send_tracked(one(f, "to"), one(f, "text"))
    back = safe_back(one(f, "back"), "/tasks")
    return with_query(back, ok="Delivered to {}".format(r.get("to")))


def act_send_json(f):
    """The console's message line from app.js: the same send, answered with JSON so the page shows the line at once
    and only marks it delivered when the bridge returns (the relay takes about 13 s); recorded under the page's id
    (sid) so a reload meanwhile shows it again."""
    text = one(f, "text").strip()
    if not text:
        raise UserError("the message is empty")
    r = send_tracked(one(f, "to"), text, one(f, "sid"))
    return {"ok": True, "to": r.get("to") or one(f, "to")}


def act_projects_move(f):
    target, row, section = one(f, "target"), one(f, "row"), one(f, "section")
    moved = sf.projects_move(state_path("projects.md"), section, row, target)
    back = moved_back(safe_back(one(f, "back"), "/tasks"), row, moved)
    if target == "active" and section in ("done", "parked"):
        # Reopen / Activate: the manager staffs a successor that resumes from the task's journal (its own spawn path);
        # a note for it goes through Write to the manager
        name = data.parse_row(row)["project"]
        relay_to_manager(moved or row, relay_text("REOPEN", "{} (moved back to Active from the UI; staff a successor that "
                                                            "resumes from journals/{}.md)".format(name, data.journal_slug(name))))
        return with_query(back, ok="Active, telling the manager")
    return with_query(back, ok={"active": "Active", "parked": "Parked", "done": "Done"}.get(target, "Moved"))


def act_projects_flag(f):
    sf.projects_flag(state_path("projects.md"), one(f, "section"), one(f, "row"), one(f, "note"))
    return with_query(safe_back(one(f, "back"), "/tasks"), ok="Flag added")


def act_projects_delete(f):
    row = one(f, "row")
    sf.projects_delete(state_path("projects.md"), one(f, "section"), row)
    back = safe_back(one(f, "back"), "/tasks")
    name = data.parse_row(row)["project"]
    if back.partition("?")[0] in ("/task/" + data.slug(name), views.task_href(name)):
        back = "/tasks"  # the task's own page is gone with it
    return with_query(back, ok="Task deleted")


def act_decision(f):
    text = data.stamp_decision(one(f, "text"), datetime.datetime.now().strftime("%H:%M"), one(f, "queue_time"))
    sf.decisions_append(state_path("decisions.md"), one(f, "project"), text)
    return with_query(safe_back(one(f, "back"), "/tasks"), ok="Decision recorded")


def form_attachments(f):
    """Host paths of the images a new message carries (names under attachments/, checked again here)."""
    return sf.check_attachments(STATE, one(f, "attachments").split(","), STATE_HOST)


# ---------------------------------------------------------------- tell the manager at once (the file stays the truth)

RELAYS = collections.OrderedDict()  # appended line -> {"state": sending|sent|later|down, "at": HH:MM}
RELAYS_MAX = 200
_relays_lock = threading.Lock()
_clock = time.time  # tests replace it


def _relay_mark(line, state):
    with _relays_lock:
        RELAYS[line] = {"state": state, "at": datetime.datetime.now().strftime("%H:%M")}
        RELAYS.move_to_end(line)
        while len(RELAYS) > RELAYS_MAX:
            RELAYS.popitem(last=False)


def relay_state(line):
    with _relays_lock:
        return dict(RELAYS[line]) if line in RELAYS else None


def manager_target():
    """The live manager's 8-hex session id, resolved as the Manager page does (the bridge's manager role, else the
    ledger id, then the newest live interactive session with the name; never a stopped session or a stray fork); ""
    when it is not running or the bridge is down. The bridge resolves it again and sends to that session's socket."""
    try:
        live = bridge_cached("/agents")["sessions"]
    except (BridgeDown, UserError, KeyError):
        return ""
    m = data.find_manager(live, data.manager_ref(data.sections(read_state("ledger.md"))))
    return (m.get("id") or m.get("sessionId", "")[:8]) if m else ""


def relay_to_manager(line, text):
    """Push one appended line to the manager through the bridge relay, in a thread: the page never waits, and a failed
    send never undoes the write (the manager still reads the file on its next pass). One retry at most."""
    _relay_mark(line, "sending")

    def run():
        target = manager_target()
        if not target:
            _relay_mark(line, "down")
            return
        # role:manager: the bridge resolves the socket through the skill's roles.json (falling back to its own manager
        # lookup); a bridge older than role addressing refuses the address with a plain 400, then the id is used
        to, tries = "role:manager", 0
        while tries < 2:
            try:
                bridge("/send", {"to": to, "text": text}, timeout=200)
                _relay_mark(line, "sent")
                return
            except UserError as err:
                if err.code == "not_live":
                    _relay_mark(line, "down")  # the bridge found no live manager: final, never retried
                    return
                if err.code == "unknown":
                    break  # the relay ran and may have delivered: a retry could deliver twice
                if to != target and not err.code:
                    to = target
                    continue
            except BridgeDown:
                pass
            tries += 1
        _relay_mark(line, "later")

    t = threading.Thread(target=run, name="relay-to-manager", daemon=True)
    t.start()
    return t


def relay_text(word, line_text):
    """ "EVENT inbox 14:20: <idea>" and the like (EVENT answer / EVENT secret; WITHDRAWN, EDITED, TRACKER-REQUEST, REOPEN):
    one line, at most 300 characters of the text. An EVENT line is the manager's pass trigger."""
    return "{} {}: {}".format(word, datetime.datetime.now().strftime("%H:%M"), " ".join(line_text.split())[:300])


def relay_edited(new_line, new_text, old_text):
    """ "EDITED 14:22: <new text> (<old text, first 60 characters>)": the manager matches the old line by its start."""
    relay_to_manager(new_line, relay_text("EDITED", new_text) + " ({})".format(" ".join(old_text.split())[:60]))


def answer_fields(line):
    """(task, text) of an answers.md line: "- date | kind | task | text | re: ref | ... | status: pending"."""
    parts = line.split(" | ")
    return (parts[2], parts[3]) if len(parts) > 3 else ("ALL", line)


def idea_text(line):
    """The idea of an inbox.md line: "- date | idea | ... | status: new"."""
    parts = line.split(" | ")
    return parts[1] if len(parts) > 1 else line


def act_answer_save(f):
    kind = one(f, "kind", "answer")
    if kind == "approval":
        verdict = one(f, "verdict")
        if verdict not in ("approve", "reject"):
            raise UserError("choose Approve or Reject")
        note = " ".join(one(f, "note").split())
        text = verdict + (": " + note if note else "")
    else:
        text = one(f, "option") or one(f, "text")  # a Decisions page: the option button pressed, else the typed answer
    path = state_path("answers.md")
    back = safe_back(one(f, "back"), "/")
    old = one(f, "old")
    if old:
        new = sf.answers_edit(path, old, kind, one(f, "task"), text, one(f, "ref"))
        if new == old:
            return with_query(back, ok="Nothing changed")
        task, new_text = answer_fields(new)
        relay_edited(new, "{}: {}".format(task, new_text), answer_fields(old)[1])
        return with_query(back, ok="Answer changed, telling the manager")
    if kind == "comment":
        raise UserError("comments are sent from the screenshot view")
    line = sf.answers_add(path, kind, one(f, "task"), text, one(f, "ref"), form_attachments(f))
    if one(f, "item") == "info":
        return with_query(back, ok="Closed")  # an info item needs nothing: the manager drops its line at its next pass
    relay_to_manager(line, relay_text("EVENT answer", "{}: {}".format(one(f, "task") or "ALL", text)))
    return with_query(back, ok="Sent")


def act_answer_withdraw(f):
    old = one(f, "old")
    sf.answers_withdraw(state_path("answers.md"), old)
    relay_to_manager(old, relay_text("WITHDRAWN", "{}: {}".format(*answer_fields(old))))
    return with_query(safe_back(one(f, "back"), "/"), ok="Withdrawn, telling the manager")


def act_idea_close(f):
    """Close the info item of an answered idea (Need you): the UI appends ` | status: closed HH:MM` to its line."""
    sf.inbox_close(state_path("inbox.md"), one(f, "old"))
    return with_query(safe_back(one(f, "back"), "/"), ok="Closed")


def open_queue_item(ref):
    """The Decision queue line an answer reference (queue HH:MM #hash) names, as data.decision_queue reads it."""
    for item in data.decision_queue(data.sections(read_state("ledger.md")).get("Decision queue", "")):
        if "queue " + item["key"] == ref:
            return item
    return None


def act_secret_save(f):
    """A secret item's form: the values go to STATE/secrets/<name>.json (0600, folder 0700), never anywhere else; the
    answers.md line and the push to the manager carry the path only. Name and fields come from the queue line itself,
    never from the form. A refused save never echoes a value (this route is not in KEEP_PATHS)."""
    item = open_queue_item(one(f, "ref"))
    if not item or item["item"] != "secret":
        raise UserError("that secret request is no longer in the queue; reload the page")
    values = {}
    for k in item["fields"]:
        v = one(f, "v_" + k)
        if not v.strip():
            raise UserError("fill in every field ({})".format(", ".join(item["fields"])))
        if len(v) > 8000 or "\n" in v or "\r" in v:
            raise UserError("the {} field must be one line of at most 8000 characters".format(k))
        values[k] = v
    try:
        rel = sf.secret_save(STATE, item["name"], values)
    except sf.StateError:
        raise
    except OSError as err:
        raise UserError("could not write the secret's file ({})".format(type(err).__name__))
    host = sf.host_path(STATE_HOST, rel)
    task = one(f, "task") or item["project"]
    line = sf.answers_add(state_path("answers.md"), "answer", task, "stored in " + host, one(f, "ref"))
    relay_to_manager(line, relay_text("EVENT secret", "{}: stored in {}".format(task, host)))
    return with_query(safe_back(one(f, "back"), "/"), ok="Stored in secrets/{}.json; the manager gets the path only".format(item["name"]))


def act_inbox_save(f):
    path = state_path("inbox.md")
    back = safe_back(one(f, "back"), "/")
    old = one(f, "old")
    if old:
        new = sf.inbox_edit(path, old, one(f, "text"))
        if new == old:
            return with_query(back, ok="Nothing changed")
        relay_edited(new, idea_text(new), idea_text(old))
        return with_query(back, ok="Changed, telling the manager")
    line = sf.inbox_add(path, one(f, "text"), form_attachments(f))
    relay_to_manager(line, relay_text("EVENT inbox", one(f, "text")) + " (appended to inbox.md)")
    return with_query(back, ok="Sent to the manager")


def settings_page(q):
    ctx = gather(q)
    ctx["settings"], ctx["settings_error"] = cfg.load(STATE)
    ctx["settings_stamp"] = cfg.stamp(STATE)
    ctx["manager_status"], ctx["manager_status_error"] = manager_status()
    ctx["manager_running_model"] = running_manager_model(ctx["manager_status"], ctx["ledger"])
    ctx["manager_launch"] = manager_launch(ctx["manager_status"])
    ctx["models"] = models()
    return chrome("Settings", views.settings_view(ctx), "/settings", ctx, q)


def models():
    """The Claude Code models for the model dropdowns: the bridge reads the installed claude's catalog (/models); the
    four current ones when the bridge is down or older than that route."""
    try:
        r = bridge_cached("/models")
        if r.get("models"):
            return r["models"]
    except (BridgeDown, UserError):
        pass
    return list(views.FALLBACK_MODELS)


def manager_status():
    """(status dict from bin/overwatch-manager status through the bridge, "") or (None, why it is unknown)."""
    try:
        return bridge("/manager/status", timeout=30), ""
    except BridgeDown as err:
        return None, "Can't reach the bridge on your Mac; run ow up in a terminal ({})".format(err)
    except UserError as err:
        return None, str(err)


# the states in which a manager session runs with a model of its own (a stopping one is on its way out)
RUNNING_MANAGER = ("running in tmux", "live session", "booting")


def running_manager_model(st, ledger):
    """The model the live manager runs, "" when none runs or it is unknown: its transcript first (bridge /facts, the
    model of its last reply; read only), else the ledger's Manager line when that line is this session's own."""
    if not st or st.get("state") not in RUNNING_MANAGER or not st.get("id"):
        return ""
    model = (load_facts(st["id"]) or {}).get("model") or ""
    return model if cfg.MODEL_ID.match(model) else data.ledger_manager_model(ledger, st["id"])


def manager_launch(st):
    """What the running manager was started with: bin/start.sh writes manager-launch.json ({model, compact_tokens,
    at}) right before it starts claude. None when no manager runs or the file is missing or unreadable."""
    if not st or st.get("state") not in RUNNING_MANAGER:
        return None
    try:
        obj = json.loads(read_state("manager-launch.json") or "null")
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


def act_manager_start(f):
    """Start the manager in tmux (overwatch-manager start on the Mac); the command refuses a live or booting manager."""
    r = bridge("/manager/start", {}, timeout=90)
    out = (r.get("output") or "").split("\n")[0]
    return with_query(safe_back(one(f, "back"), "/settings"), ok=out or "Manager started")


def act_manager_stop(f):
    """Stop the manager in tmux: wrap up first (the bridge runs overwatch-manager stop in the background), or force=1
    (overwatch-manager stop --force, now). Both are confirmed in the page first."""
    force = one(f, "force") == "1"
    r = bridge("/manager/stop", {"force": force}, timeout=90)
    out = (r.get("output") or "").split("\n")[0]
    return with_query(safe_back(one(f, "back"), "/settings"), ok=out or ("Manager stopped" if force else "Wrap-up sent"))


def act_manager_restart(f):
    """Restart the manager in tmux so it picks up the saved model: the bridge runs overwatch-manager restart in the
    background (wrap up, wait for it to leave the session list, start). Confirmed in the page first."""
    r = bridge("/manager/restart", {}, timeout=90)
    out = (r.get("output") or "").split("\n")[0]
    return with_query(safe_back(one(f, "back"), "/settings"), ok=out or "Restarting the manager")


def act_manager_remove_fork(f):
    """claude stop + claude rm of one stray manager fork (the bridge checks it is one)."""
    r = bridge("/manager/remove-fork", {"id": one(f, "id")}, timeout=90)
    return with_query(safe_back(one(f, "back"), "/settings"), ok="Removed the stray fork {} {}".format(r.get("name"), r.get("id")))


def settings_changes(f):
    """The posted settings: the last value of each known key (a checkbox posts a hidden "false" first)."""
    return {k: v[-1] for k, v in f.items() if k in cfg.SPEC}


def act_settings_save(f):
    """The form without JavaScript: every field at once; the page's stamp guards against a stale tab."""
    cfg.save(STATE, settings_changes(f), expect=one(f, "loaded") or None)
    return with_query("/settings", ok="Saved")


def act_settings_json(f):
    """One field from app.js, saved the moment it changes."""
    changes = settings_changes(f)
    if not changes:
        raise UserError("Nothing to save")
    saved = cfg.save(STATE, changes, expect=one(f, "loaded") or None)
    return {"ok": True, "settings": saved, "stamp": cfg.stamp(STATE)}


def act_inbox_withdraw(f):
    """Remove a new idea and tell the manager at once, so it can stop the work it may have started on it."""
    old = one(f, "old")
    sf.inbox_withdraw(state_path("inbox.md"), old)  # gone from the page at once: no note waits for the manager
    relay_to_manager(old, relay_text("WITHDRAWN", idea_text(old)))
    return with_query(safe_back(one(f, "back"), "/"), ok="Withdrawn, telling the manager")


# ---------------------------------------------------------------- images: screenshots, uploads, region comments

def image_file(rel):
    """(absolute path, content type) of an image the UI may show, or None.

    Only files under journals/shots-*/ and attachments/ (resolved with realpath, so no symlink or .. leaves them), no
    dot-names, and only PNG, JPEG or WebP by their magic bytes: an SVG or HTML file is never served."""
    rel = (rel or "").strip()
    if not rel or rel.startswith("/") or "\\" in rel or any(part.startswith(".") for part in rel.split("/")):
        return None
    real = os.path.realpath(os.path.join(STATE, rel))
    attach = os.path.realpath(os.path.join(STATE, sf.ATTACH_DIR)) + os.sep
    journals = os.path.realpath(os.path.join(STATE, "journals")) + os.sep
    if real.startswith(journals):
        if not real[len(journals):].split(os.sep, 1)[0].startswith("shots-") or os.sep not in real[len(journals):]:
            return None
    elif not real.startswith(attach):
        return None
    try:
        with open(real, "rb") as f:
            kind = sf.image_kind(f.read(16))
    except OSError:
        return None
    return (real, sf.IMAGE_TYPES[kind]) if kind else None


def list_images(rel_dir):
    """Image file names directly inside a folder under the state folder (by extension; the route checks the bytes)."""
    try:
        names = os.listdir(os.path.join(STATE, rel_dir))
    except OSError:
        return []
    return sorted(n for n in names if not n.startswith(".") and n.lower().endswith(data.IMAGE_EXT)
                  and os.path.isfile(os.path.join(STATE, rel_dir, n)))


def comments_by_image():
    """{image rel path: [comment records]} from the sidecar .json files next to the crops under attachments/."""
    root = os.path.join(STATE, sf.ATTACH_DIR)
    out = {}
    try:
        days = sorted(d for d in os.listdir(root) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d))
    except OSError:
        return out
    for d in days:
        try:
            names = sorted(n for n in os.listdir(os.path.join(root, d)) if n.endswith(".json"))
        except OSError:
            continue
        for n in names:
            try:
                with open(os.path.join(root, d, n), encoding="utf-8") as f:
                    rec = json.load(f)
            except (OSError, ValueError):
                continue
            if isinstance(rec, dict) and rec.get("image"):
                out.setdefault(rec["image"], []).append(rec)
    return out


def parse_ints(value, count):
    parts = [x.strip() for x in (value or "").split(",")]
    if len(parts) != count or not all(x.isdigit() and len(x) <= 6 for x in parts):
        raise UserError("bad region")
    return [int(x) for x in parts]


def comment_message(c, state_host=None):
    """What the worker reads: the comment, the image (host path, size), the region in its pixels and the crop."""
    state_host = state_host or STATE_HOST
    x, y, w, h = c["rect"]
    region = "point x={}, y={}".format(x, y) if not w and not h else "x={}, y={}, width={}, height={}".format(x, y, w, h)
    return ("the owner commented on a screenshot of this task: {text}\n"
            "Image: {image} ({iw}x{ih} px)\n"
            "Region: {region} (pixels of that image)\n"
            "Crop of the region: {crop}").format(text=c["text"], image=sf.host_path(state_host, c["image"]),
                                                  iw=c["size"][0], ih=c["size"][1], region=region,
                                                  crop=sf.host_path(state_host, c["crop"]))


def comment_line_text(c, state_host=None):
    """The answers.md text of a comment for a task without a live worker (one line, no '|')."""
    state_host = state_host or STATE_HOST
    x, y, w, h = c["rect"]
    region = "point {},{}".format(x, y) if not w and not h else "region x={} y={} w={} h={}".format(x, y, w, h)
    return "{} [screenshot comment: {} of {} ({}x{} px)]".format(c["text"], region, sf.host_path(state_host, c["image"]),
                                                                  c["size"][0], c["size"][1])


def act_comment(f):
    """A comment on a screenshot region: the crop is already uploaded (/attach). Delivered to the task's live worker
    through the bridge (the console's message path), else as an answers.md comment line for the manager. A sidecar
    .json next to the crop keeps the full image, the region and where it went; the gallery shows it under the image."""
    task, image, text = one(f, "task"), one(f, "image").strip(), " ".join(one(f, "text").split())
    if not text:
        raise UserError("the comment is empty")
    if len(text) > 2000:
        raise UserError("the comment is longer than 2000 characters")
    if image_file(image) is None:
        raise UserError("that screenshot is not available")
    crop = one(f, "crop").strip()
    sf.check_attachments(STATE, [crop], STATE_HOST)  # one existing uploaded image, by name pattern and magic bytes
    rect = parse_ints(one(f, "rect"), 4)
    size = parse_ints(one(f, "size"), 2)
    ctx = gather()
    if task not in ctx["tasks"]:
        raise UserError("no task called {}".format(task))
    c = {"task": task, "image": image, "rect": rect, "size": size, "text": text, "crop": sf.ATTACH_DIR + "/" + crop,
         "at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")}
    workers = ctx["task_info"][task]["workers"]
    if workers:
        bridge("/send", {"to": workers[0]["name"], "text": comment_message(c)}, timeout=200)
        c["to"] = "worker " + workers[0]["name"]
    else:
        sf.answers_add(state_path("answers.md"), "comment", task, comment_line_text(c), "-",
                       [sf.host_path(STATE_HOST, c["crop"]), sf.host_path(STATE_HOST, image)])
        c["to"] = "manager"
    side = os.path.join(STATE, os.path.splitext(c["crop"])[0] + ".json")
    tmp = side + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(c, fh, indent=1)
    os.replace(tmp, side)
    return {"ok": True, "to": c["to"], "at": c["at"][11:], "text": text}


GET_ROUTES = {"/": dashboard_page, "/tasks": tasks_page, "/history": history_redirect, "/manager": manager_page,
              "/journal": journal_page, "/digest": digest_page, "/preview": preview_page, "/workers": workers_redirect, "/settings": settings_page}
# Old addresses keep working and land on the page that replaced them.
REDIRECTS = {"/projects": "/tasks", "/board": "/", "/sessions": "/tasks", "/session": "/tasks", "/decisions": "/tasks?f=done",
             "/notify": "/tasks?f=done", "/files": "/tasks?f=done", "/file": "/tasks?f=done", "/tasks/new": "/", "/search": "/tasks?f=done"}
POST_ROUTES = {"/task/new": act_task_new, "/task/launch": act_task_launch, "/session/stop": act_stop,
               "/session/rm": act_rm, "/session/send": act_send,
               "/projects/move": act_projects_move, "/projects/flag": act_projects_flag,
               "/projects/delete": act_projects_delete, "/decisions/add": act_decision,
               "/answers/save": act_answer_save, "/answers/withdraw": act_answer_withdraw,
               "/idea/close": act_idea_close, "/secret/save": act_secret_save, "/digest/close": act_digest_close,
               "/inbox/save": act_inbox_save, "/inbox/withdraw": act_inbox_withdraw,
               "/settings/save": act_settings_save,
               "/manager/start": act_manager_start, "/manager/stop": act_manager_stop,
               "/manager/restart": act_manager_restart, "/manager/remove-fork": act_manager_remove_fork}


def refill_launch(q, form):
    flat = {k: v[0] for k, v in form.items()}
    return task_page(q, data.slug(flat.get("task", "")), prefill=flat, name=flat.get("task", ""))


REFILL = {"/task/launch": refill_launch}
# A refused answer, decision or idea (the state file is locked by the manager, changed meanwhile, or the line was
# taken) goes back with what was typed (keep=) and the form it belongs to (keepk=); that form shows it again.
KEEP_PATHS = ("/answers/save", "/decisions/add", "/inbox/save")


def keep_key(path, f):
    """Which form a post came from: "idea" (the Dashboard prompt), "inbox <line>" (an idea's edit form),
    "answer <task>|<ref>" (an inline answer or decision) or "compose <task>|<ref>" (the task's write dialog)."""
    if path == "/inbox/save":
        return "inbox " + one(f, "old") if one(f, "old") else "idea"
    return "{} {}|{}".format("compose" if one(f, "form") == "compose" else "answer", one(f, "task"), one(f, "ref"))


def kept_text(path, f):
    typed = one(f, "text") or one(f, "note")
    if path not in KEEP_PATHS or not typed.strip():
        return {}
    return {"keep": typed, "keepk": keep_key(path, f)}


def kept(q):
    """{"key", "text"} of a refused post's typed text (see KEEP_PATHS), {} without one."""
    key, text = one(q, "keepk"), one(q, "keep")
    return {"key": key, "text": text} if key and text else {}
# Posted by app.js with fetch; answered with JSON instead of a redirect.
JSON_POST = {"/comment": act_comment, "/settings.json": act_settings_json, "/session/send.json": act_send_json}


class Handler(BaseHTTPRequestHandler):
    server_version = "overwatch-ui/5"

    def log_message(self, fmt, *args):
        sys.stderr.write("{} {}\n".format(time.strftime("%H:%M:%S"), fmt % args))

    def send(self, status, body, ctype="text/html; charset=utf-8", extra=None, cache="no-store"):
        payload = body.encode() if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; "
                                                    "img-src 'self' data:; form-action 'self'; frame-ancestors 'none'")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(payload)

    def redirect(self, location):
        self.send(303, "", extra={"Location": location})

    def host_ok(self):
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
        return host in LOCAL_HOSTS

    def origin_ok(self):
        """The page that posts must come from THIS server: a local hostname AND its port (7316, or 80 through the
        overwatch.localhost proxy). A page on another local port (a dev server, Storybook) is another origin."""
        src = self.headers.get("Origin") or self.headers.get("Referer") or ""
        u = urlparse(src)
        if u.scheme != "http" or u.hostname not in LOCAL_HOSTS:
            return False
        port = u.port or 80
        return port in origin_ports(u.hostname)

    def refresh_events(self):
        """A live refresh (X-OW-Since: the page's snapshot id) gets its notifications in the same response."""
        since = self.headers.get("X-OW-Since", "")
        if not since or not getattr(_page_snap, "id", ""):
            return None
        with _snaps_lock:
            old, new = SNAPS.get(since), SNAPS.get(_page_snap.id)
        return {"X-OW-Events": json.dumps(data.transitions(old, new) if new else [], ensure_ascii=True)}

    def do_GET(self):
        if not self.host_ok():
            return self.send(403, "forbidden host", "text/plain")
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path.startswith("/static/"):
            return self.static(u.path[len("/static/"):])
        if u.path in ICON_PATHS:  # browsers and iOS ask these root paths even without a link
            return self.static(ICON_PATHS[u.path])
        if u.path in REDIRECTS:
            return self.redirect(REDIRECTS[u.path])
        if u.path == "/img":
            hit = image_file(one(q, "f"))
            if hit is None:
                return self.send(404, "not found", "text/plain")
            with open(hit[0], "rb") as f:
                return self.send(200, f.read(), hit[1], cache="private, max-age=300")
        try:
            if u.path == "/notify.json":
                return self.send(200, json.dumps(notify_state(q)), "application/json; charset=utf-8")
            if u.path in ("/stream", "/workers/stream"):
                body, last, activity = stream_fragment(q)
                # headers are latin-1: the activity line and the sends' states travel percent-encoded (decodeURIComponent
                # in app.js)
                sends = [{"id": s["id"], "state": s["state"], "error": s["error"]} for s in sends_for(one(q, "w"))]
                return self.send(200, body, extra={"X-Last-Activity": last, "X-Activity": quote(activity, safe=" :"),
                                                   "X-Sends": quote(json.dumps(sends), safe="")})
            if u.path.startswith("/task/"):
                return self.page(lambda: task_page(q, unquote(u.path[len("/task/"):]).strip("/")))
            fn = GET_ROUTES.get(u.path)
            if fn is None:
                return self.send(404, views.page("Not found", views.empty(
                    "This page does not exist", 'Go back to the <a href="/">Dashboard</a>.'), ""))
            self.page(lambda: fn(q))
        except Redirect as r:
            self.redirect(r.location)
        except Exception as err:  # say what broke in a sentence, keep the detail behind a disclosure
            self.send(500, views.page("Something broke", views.notice_box(
                "Something broke while building this page. Reload to try again",
                "{}: {}".format(type(err).__name__, err)), ""))

    def page(self, build):
        """A page, or for app.js's live refresh only what changed: 304 when the ETag it sends still matches, else the
        regions it lacks, with the notifications since its snapshot in X-OW-Events."""
        _page_snap.id = ""
        _req.refresh = self.headers.get("X-Requested-With") == "refresh"
        _req.have = parse_have(self.headers.get("X-OW-Have", "")) if _req.refresh else {}
        _req.etag = ""
        views.collect_regions()
        try:
            body = build()
        finally:
            _req.refresh = False
        extra = self.refresh_events() or {}
        if _req.etag:
            extra["ETag"] = _req.etag
            if self.headers.get("If-None-Match") == _req.etag:
                return self.send(304, b"", extra=extra)
        self.send(200, body, extra=extra or None)

    def do_POST(self):
        if not self.host_ok() or not self.origin_ok():
            return self.send(403, "forbidden: cross-origin or unexpected host", "text/plain")
        u = urlparse(self.path)
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return self.send(400, "bad length", "text/plain")
        if length < 0:
            return self.send(400, "bad length", "text/plain")
        if u.path == "/attach":
            return self.attach(length)
        fn = POST_ROUTES.get(u.path) or JSON_POST.get(u.path)
        if fn is None:
            return self.send(404, views.page("Not found", views.notice_box("There is no action called {}".format(u.path)), ""))
        if length > MAX_FORM:
            return self.send(413, "form too large", "text/plain")
        form = parse_qs(self.rfile.read(length).decode("utf-8", "replace"), keep_blank_values=True)
        if u.path in JSON_POST:
            return self.json_action(fn, form)
        if not one(form, "back"):  # every page returns to itself, also from a form that names no back
            back = referer_back(self.headers.get("Referer"))
            if back:
                form["back"] = [back]
        try:
            self.redirect(fn(form))
        except BridgeDown as err:
            self.fail(u.path, form, "Can't reach the bridge on your Mac; run ow up in a terminal ({})".format(err))
        except (UserError, sf.StateError) as err:
            self.fail(u.path, form, str(err))
        except Exception as err:  # never an empty response: the page the action came from says what broke
            sys.stderr.write("overwatch-ui: {} failed: {}: {}\n".format(u.path, type(err).__name__, err))
            self.fail(u.path, form, "Something broke: {}: {}".format(type(err).__name__, err))

    def json_reply(self, status, obj):
        self.send(status, json.dumps(obj), "application/json; charset=utf-8")

    def attach(self, length):
        """One image or file as the raw request body (fetch from app.js only: the header forces a same-origin
        request). A file comes with its own name in X-OW-File-Name (percent-encoded); an image needs none."""
        if self.headers.get("X-OW-Upload") != "1":
            return self.json_reply(400, {"error": "uploads come from the page"})
        file_name = self.headers.get("X-OW-File-Name")
        cap = sf.MAX_FILE if file_name is not None else sf.MAX_IMAGE
        if length > cap:
            return self.json_reply(413, {"error": "a file may be 25 MB at most" if file_name is not None else "an image may be 10 MB at most"})
        try:
            name = sf.save_attachment(STATE, self.rfile.read(length), file_name=unquote(file_name) if file_name is not None else None)
        except sf.StateError as err:
            return self.json_reply(400, {"error": str(err)})
        rel = sf.ATTACH_DIR + "/" + name
        self.json_reply(200, {"name": name, "path": sf.host_path(STATE_HOST, rel), "url": "/img?" + urlencode({"f": rel})})

    def json_action(self, fn, form):
        try:
            self.json_reply(200, fn(form))
        except BridgeDown as err:
            self.json_reply(502, {"error": "Can't reach the bridge on your Mac ({})".format(err)})
        except (UserError, sf.StateError) as err:
            self.json_reply(400, {"error": str(err)})
        except Exception as err:  # never an empty response
            sys.stderr.write("overwatch-ui: json action failed: {}: {}\n".format(type(err).__name__, err))
            self.json_reply(500, {"error": "Something broke: {}: {}".format(type(err).__name__, err)})

    def fail(self, path, form, message):
        # A refused launch or add shows its form again with everything that was typed.
        if path in REFILL:
            try:
                return self.send(200, REFILL[path]({"err": [message]}, form))
            except Redirect as r:
                return self.redirect(with_query(r.location, err=message))
        back = safe_back(one(form, "back"), "/")
        self.redirect(with_query(back, err=message, **kept_text(path, form)))

    def static(self, name):
        types = {".css": "text/css; charset=utf-8", ".js": "application/javascript; charset=utf-8",
                 ".svg": "image/svg+xml", ".png": "image/png"}
        ext = os.path.splitext(name)[1]
        path = os.path.join(STATIC, os.path.basename(name))
        if ext not in types or not os.path.isfile(path):
            return self.send(404, "not found", "text/plain")
        with open(path, "rb") as f:
            self.send(200, f.read(), types[ext], cache="max-age=300")


# ---------------------------------------------------------------- retention: images sent with messages, screenshots

ATTACH_KEEP_DAYS = 30  # the default; Settings (attachment_days) decides
PRUNE_EVERY = 24 * 3600
PRUNE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".json")  # images and the comment sidecars next to crops
SHOT_EXT = (".png", ".jpg", ".jpeg", ".webp")  # screenshots only: the scripts and notes next to them stay
UPLOADED = re.compile(r"^\d{6}-\d{1,3}-[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")  # a sent file: HHMMSS-<n>-<name>


def sweep_file(entry, root, dry_run=False, keep_md=False):
    """Delete one file of a retention sweep (True when it went, or would go with dry_run): a regular file only, never
    through a symlink, never outside root (checked with realpath); keep_md: never a journal (.md)."""
    if not entry.is_file(follow_symlinks=False) or keep_md and entry.name.lower().endswith(".md"):
        return False
    if not os.path.realpath(entry.path).startswith(root + os.sep):
        return False
    if dry_run:
        return True
    try:
        os.remove(entry.path)
        return True
    except OSError:
        return False


def prune_attachments(state=None, days=None, now=None, dry_run=False):
    """Delete the images, the sent files and the comment sidecars (.json) under attachments/YYYY-MM-DD/ whose day (the folder name,
    else the folder's mtime) is more than `days` old, then the date folders left empty. Only regular files with one
    of those extensions or a sent file's upload name, never through a symlink (a linked folder or file is skipped), never outside attachments/
    (checked with realpath). Returns the count; dry_run counts and deletes nothing."""
    state = state or STATE
    days = days or cfg.load(state)[0]["attachment_days"]
    root = os.path.realpath(os.path.join(state, "attachments"))
    if not os.path.isdir(root):
        return 0
    now = now or datetime.datetime.now()
    cutoff = now - datetime.timedelta(days=days)
    gone = 0
    with os.scandir(root) as days_:
        folders = [d for d in days_ if d.is_dir(follow_symlinks=False)]
    for d in folders:
        try:
            day = datetime.datetime.strptime(d.name, "%Y-%m-%d") + datetime.timedelta(days=1)  # the end of that day
        except ValueError:
            day = datetime.datetime.fromtimestamp(d.stat(follow_symlinks=False).st_mtime)
        if day >= cutoff:
            continue
        with os.scandir(d.path) as files:
            for f in files:
                if f.name.lower().endswith(PRUNE_EXT) or UPLOADED.match(f.name):
                    gone += sweep_file(f, root, dry_run)
        if not dry_run:
            try:
                os.rmdir(d.path)  # only when nothing else is left in it
            except OSError:
                pass
    return gone


def prune_shots(state=None, days=None, now=None, dry_run=False):
    """Delete the screenshots (.png, .jpg, .jpeg, .webp) under journals/shots-*/ whose file time is more than `days`
    old, then the sub folders that leaves empty (never a shots-* folder itself). The same rules as the attachments:
    regular files only, never through a symlink (a linked folder or file is skipped), confined to journals/ by realpath;
    journals (*.md) and every other file stay. days 0 = keep forever. Returns the count; dry_run deletes nothing."""
    state = state or STATE
    days = cfg.load(state)[0]["shot_days"] if days is None else days
    if not days:
        return 0
    root = os.path.realpath(os.path.join(state, "journals"))
    if not os.path.isdir(root):
        return 0
    cutoff = ((now or datetime.datetime.now()) - datetime.timedelta(days=days)).timestamp()
    gone = 0
    with os.scandir(root) as top:
        shots = [d.path for d in top if d.name.startswith("shots-") and d.is_dir(follow_symlinks=False)]
    for base in shots:
        for folder, subs, _ in os.walk(base, topdown=False):  # never follows a linked folder
            with os.scandir(folder) as files:
                for f in files:
                    if f.name.lower().endswith(SHOT_EXT) and f.is_file(follow_symlinks=False) \
                            and f.stat(follow_symlinks=False).st_mtime < cutoff:
                        gone += sweep_file(f, root, dry_run, keep_md=True)
            if folder != base and not dry_run:
                try:
                    os.rmdir(folder)  # only when nothing else is left in it
                except OSError:
                    pass
    return gone


def prune_loop():
    """At startup, then every 24 h: the attachment and screenshot sweeps with the days Settings holds at that moment."""
    while True:
        s = cfg.load(STATE)[0]
        for what, fn, days in (("attachment", prune_attachments, s["attachment_days"]), ("screenshot", prune_shots, s["shot_days"])):
            try:
                n = fn(days=days)
                sys.stderr.write("overwatch-ui: pruned {} {} file(s) older than {}\n".format(
                    n, what, "{} days".format(days) if days else "forever (kept)"))
            except OSError as err:
                sys.stderr.write("overwatch-ui: {} pruning failed: {}\n".format(what, err))
        time.sleep(PRUNE_EVERY)


def main():
    if not os.path.isfile(state_path("projects.md")):
        sys.exit("overwatch-ui: no projects.md under {} (is the state folder mounted?)".format(STATE))
    try:
        cfg.ensure(STATE)
    except OSError as err:
        sys.stderr.write("overwatch-ui: could not create settings.json: {}\n".format(err))
    threading.Thread(target=prune_loop, name="prune-attachments", daemon=True).start()
    srv = ThreadingHTTPServer((BIND, PORT), Handler)
    sys.stderr.write("overwatch-ui on http://{}:{} (state {}, bridge {})\n".format(BIND, PORT, STATE, BRIDGE))
    srv.serve_forever()


if __name__ == "__main__":
    main()
