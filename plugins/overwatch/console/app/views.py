"""The console as HTML strings: Dashboard, Tasks (one page per task, with its worker's console),
History and Manager.

Parts that change on their own sit in elements marked data-live="<key>"; app.js re-fetches the page every
few seconds and swaps each region by key unless something inside it is being edited.

Everything that comes from a state file or the bridge is escaped here (`e`) or rendered by
mdrender, which escapes first. No inline scripts or style attributes (the CSP forbids them).
Words are few on purpose: names, numbers, a dot plus one word for a state; details live on the
task page or behind a disclosure.
"""

import datetime
import functools
import hashlib
import html
import json
import os
import re
import threading
import time
from urllib.parse import urlencode

import data
import mdrender
import settings

e = html.escape
MODELS = (("claude-opus-5-6", "Opus"), ("claude-sonnet-5-6", "Sonnet"), ("claude-fable-5-2", "Fable"))
# the Settings model dropdowns when the bridge cannot read the installed claude's catalog
FALLBACK_MODELS = ({"id": "claude-opus-5-6", "name": "Opus 5.6", "section": "main"},
                   {"id": "claude-sonnet-5-6", "name": "Sonnet 5.6", "section": "main"},
                   {"id": "claude-haiku-5-5", "name": "Haiku 5.5", "section": "main"},
                   {"id": "claude-fable-5-2", "name": "Fable 5.2", "section": "main"})
SECTIONS = (("active", "Active"), ("parked", "Parked"), ("done", "Done"))
THEMES = (("light", "Light"), ("dark", "Dark"), ("system", "System"))
TAILS = (50, 200, 500, 1000)
NEED_WORD = {"question": "question", "approval": "approve", "blocked": "blocked", "waiting": "waiting"}

ICON = {
    "copy": '<svg viewBox="0 0 20 20" aria-hidden="true"><rect x="7" y="7" width="9" height="9" rx="2"/>'
            '<path d="M13 4.5H6A1.5 1.5 0 0 0 4.5 6v7"/></svg>',
    "light": '<svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="3.2"/><path d="M10 2.5v1.8M10 15.7v1.8'
             'M2.5 10h1.8M15.7 10h1.8M4.7 4.7l1.3 1.3M14 14l1.3 1.3M4.7 15.3 6 14M14 6l1.3-1.3"/></svg>',
    "dark": '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M15.5 12.2A6 6 0 0 1 7.8 4.5a6 6 0 1 0 7.7 7.7z"/></svg>',
    "check": '<svg class="i-check" viewBox="0 0 20 20" aria-hidden="true"><path d="M4.5 10.5 8 14l7.5-8"/></svg>',
    "system": '<svg viewBox="0 0 20 20" aria-hidden="true"><rect x="3" y="4" width="14" height="9.5" rx="1.6"/>'
              '<path d="M7.5 16.5h5M10 13.5v3"/></svg>',
    "more": '<svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="5" cy="10" r="1.3"/><circle cx="10" cy="10" r="1.3"/>'
            '<circle cx="15" cy="10" r="1.3"/></svg>',
    "up": '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 15.5v-11M5.5 9 10 4.5 14.5 9"/></svg>',
    "down": '<svg class="i-down" viewBox="0 0 20 20" aria-hidden="true"><path d="M5.5 8 10 12.5 14.5 8"/></svg>',
    "search": '<svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="8.5" cy="8.5" r="5"/><path d="M12.5 12.5l4 4"/></svg>',
    "info": '<svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="7"/><path d="M10 9v5M10 6.2v.1"/></svg>',
    "digest": '<svg viewBox="0 0 20 20" aria-hidden="true"><rect x="4" y="3.5" width="12" height="13" rx="2"/>'
              '<path d="M7 7.5h6M7 10.5h6M7 13.5h4"/></svg>',
    "file": '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M5.5 2.5h6l4 4v11h-10z"/><path d="M11.5 2.5v4h4"/></svg>',
    "clip": '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M15.5 9.5 10 15a3.5 3.5 0 0 1-5-5l6-6a2.3 2.3 0 0 1 3.3 3.3'
            'l-6 6a1.1 1.1 0 0 1-1.6-1.6L12 6.5"/></svg>',
    "x": '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M5.5 5.5l9 9M14.5 5.5l-9 9"/></svg>',
    "prev": '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M12 4.5 6.5 10l5.5 5.5"/></svg>',
    "next": '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M8 4.5 13.5 10 8 15.5"/></svg>',
    "tasks": '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M8 5.5h8.5M8 10h8.5M8 14.5h8.5"/>'
             '<path class="i-dots" d="M3.8 5.5h.01M3.8 10h.01M3.8 14.5h.01"/></svg>',
    "settings": '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M3.5 6.5h7M15.5 6.5h1M3.5 13.5h1M9.5 13.5h7"/>'
                '<circle cx="13" cy="6.5" r="2.2"/><circle cx="7" cy="13.5" r="2.2"/></svg>',
}


ICON_INFO = ICON["info"]


def ext(url, label, cls=""):
    """An outward link (GitHub, ticket) that opens in a new tab."""
    if not url:
        return '<span class="{}">{}</span>'.format(cls, e(label))
    return '<a class="{}" href="{}" target="_blank" rel="noopener">{}</a>'.format(cls, e(url), e(label))


# ---------------------------------------------------------------- chrome

def dock(active, ctx):
    """The bottom dock, centred: overwatch (the Dashboard, its mark in the pool colour, the watchdog findings next to
    it), Tasks, Settings. The Manager lives at the top of Settings, so its page marks Settings and the manager's
    state rides on the Settings item as a small dot."""
    here = "/settings" if active == "/manager" else active
    cur = lambda h: ' aria-current="page"' if h == here else ""
    mgr, mtitle = "", ""
    if active is not None:
        cls, word = data.manager_state(ctx.get("manager"), bool(ctx.get("bridge_error")))
        mgr = '<span class="dot dot-{} dock-dot" aria-hidden="true" data-manager-dot></span>'.format(cls)
        mtitle = ' title="Manager: {}"'.format(e(word))
    return """<nav class="dock" aria-label="Views"><div class="dock-inner">
<a class="dock-item dock-home" href="/"{home}><span class="brand-mark" aria-hidden="true"></span><span class="dock-word">overwatch</span></a>
<span class="wd-slot" data-wd-slot>{watchdog}</span><span class="dock-sep" aria-hidden="true"></span>
<a class="dock-item" href="/tasks"{tasks}>{ti}<span class="dock-word">Tasks</span></a>
<a class="dock-item" href="/settings"{settings}{mtitle}><span class="dock-icon">{si}{mgr}</span><span class="dock-word">Settings</span></a>
</div></nav>""".format(home=cur("/"), tasks=cur("/tasks"), settings=cur("/settings"), mtitle=mtitle, mgr=mgr,
                       watchdog=watchdog_pill(ctx.get("watchdog")), ti=ICON["tasks"], si=ICON["settings"])


STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


@functools.lru_cache(maxsize=None)
def asset_v(name):
    """The ?v= of a script or stylesheet: a hash of its bytes, read once per process. The files are served with
    max-age=300, so a hand-bumped number that was forgotten left open tabs on the old app.js after a rebuild."""
    try:
        with open(os.path.join(STATIC_DIR, name), "rb") as f:
            return hashlib.sha1(f.read()).hexdigest()[:10]
    except OSError:
        return "0"


def page(title, body, active, ctx=None, notice="", toast="", body_class="", url=""):
    ctx = ctx or {}
    # one icon button showing the current mode; its menu picks Light, Dark or System (static/theme.js)
    current = "".join(ICON[k].replace("<svg ", '<svg class="i-{}" '.format(k), 1) for k, _ in THEMES)
    items = "".join('<button type="button" class="theme-item" role="menuitemradio" aria-checked="{2}" data-theme-set="{0}">'
                    '{3}<span>{1}</span>{4}</button>'.format(k, label, "true" if k == "light" else "false", ICON[k], ICON["check"])
                    for k, label in THEMES)
    theme = """<details class="menu theme-menu"><summary class="theme-btn" aria-label="Theme: Light" aria-haspopup="menu"
 data-theme-summary>{current}</summary><div class="menu-panel theme-panel glass-float" role="menu" aria-label="Theme">{items}</div>
</details>""".format(current=current, items=items)
    down = '<span class="down" title="{}"><span class="dot dot-blocked"></span>bridge down</span>'.format(
        e(ctx.get("bridge_error", ""))) if ctx.get("bridge_error") else ""
    # notifications and the sound alert live on the Settings page only: no chip or icon in the corner
    accent =' data-accent="{}"'.format(e(ctx["accent"])) if ctx.get("accent") else ""
    snap = ' data-snap="{}" data-pool="{}"'.format(e(ctx["snap_id"]), e(ctx.get("pool", ""))) if ctx.get("snap_id") else ""
    snap += ' data-regions="{}"'.format(e(regions_attr(ctx["regions"]))) if ctx.get("regions") else ""
    return """<!doctype html>
<html lang="en" data-theme="light" data-theme-choice="light"{accent}><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<script src="/static/theme.js?v={v_theme}"></script>
<title>{title} · Overwatch</title><link rel="stylesheet" href="/static/style.css?v={v_css}">
<link rel="icon" href="/static/favicon-32.png?v=7" type="image/png" sizes="32x32">
<link rel="icon" href="/static/favicon.svg?v=7" type="image/svg+xml">
<link rel="apple-touch-icon" href="/static/apple-touch-icon.png?v=7"></head>
<body class="{body_class}"{url}{snap}>
<a class="skip" href="#main">Skip to content</a>
<div class="void-hole" data-void-hole aria-hidden="true"><span class="void-ring"></span><span class="void-core"></span></div>
<div class="corner">{down}{theme}</div>
{dock}
<main id="main" class="main">{notice}{body}</main>
{toast}
<script src="/static/app.js?v={v_js}" defer></script>
</body></html>""".format(v_theme=asset_v("theme.js"), v_css=asset_v("style.css"), v_js=asset_v("app.js"), title=e(title), notice=notice, body=body, toast=toast, body_class=body_class,
                         down=down, accent=accent, theme=theme, dock=dock(active, ctx), snap=snap,
                         url=' data-url="{}"'.format(e(url)) if url else "")


def refresh_doc(active, ctx, regions, have):
    """What a live refresh needs instead of the whole page: the body's snapshot, pool and region hashes, the dock (the
    manager's dot and the watchdog pill follow from it) and only the regions whose hash differs from what the page
    already holds (have: {key: hash}). app.js swap() reads it like a full page; a region left out is unchanged."""
    snap = ' data-snap="{}" data-pool="{}"'.format(e(ctx["snap_id"]), e(ctx.get("pool", ""))) if ctx.get("snap_id") else ""
    body = "".join('<div class="live" data-live="{}">{}</div>'.format(k, inner) for k, h, inner in regions if have.get(k) != h)
    return '<!doctype html><html><body{} data-regions="{}" data-app="{}">{}{}</body></html>'.format(
        snap, e(regions_attr(regions)), asset_v("app.js"), dock(active, ctx), body)


# The watchdog's checks in the order the popover lists them: a name for each and one line on what to do about it.
WD_CHECKS = (
    ("lock", "Credentials lock", "Remove ~/.config/anthropic/credentials.lock by hand once no session is starting; "
                                 "the watchdog only looks at it, never removes it."),
    ("journals", "Worker journals", "Ask the manager to check those workers (the rule is a journal write at least hourly); "
                                    "a long build or test run can explain one, a stuck session cannot."),
    ("crons", "Manager crons", "Settings > Manager shows its state: start or restart it there, or ask it to re-arm its "
                               "crons; without them nothing runs a pass while it is idle."),
    ("strays", "Manager forks", "Remove the stray copy in Settings > Manager: a message sent by name could wake it."),
    ("transcripts", "Transcript format", "Claude Code may have changed its transcript format and pages can go empty: "
                                         "look for an update of the overwatch plugin, or open an issue there."),
)


def watchdog_pill(w):
    """The dock chip: amber for a warning, red for an alert, nothing when every check is clear (or unknown). A click
    opens a popover listing each finding: its check, when the bridge last ran it, the finding and what to do."""
    if not isinstance(w, dict) or w.get("ok", True) or not w.get("findings"):
        return ""
    level = "alert" if w.get("level") == "alert" else "warn"
    n = len(w["findings"])
    word = "{} finding{}".format(n, "" if n == 1 else "s")
    checks = w.get("checks") if isinstance(w.get("checks"), dict) else {}
    known = [k for k, _, _ in WD_CHECKS]
    items, clear = [], []
    for key, label, todo in WD_CHECKS + tuple((k, k, "") for k in checks if k not in known):
        c = checks.get(key)
        if not isinstance(c, dict):
            continue
        if c.get("ok", True):
            clear.append(label.lower())
            continue
        lv = "alert" if c.get("level") == "alert" else "warn"
        ran = '<time class="num">{}</time>'.format(e(c["ran"])) if c.get("ran") else ""
        items.append('<li class="wd-item wd-{lv}"><p class="wd-check"><span class="dot dot-{d}" aria-hidden="true"></span>'
                     '<b>{label}</b><span class="wd-ran">ran {ran}</span></p><p class="wd-finding">{finding}</p>{todo}</li>'
                     .format(lv=lv, d="blocked" if lv == "alert" else "waiting", label=e(label), ran=ran,
                             finding=e(c.get("finding") or ""), todo='<p class="wd-todo">{}</p>'.format(e(todo)) if todo else ""))
    if not items:  # an older bridge without per-check details: the findings alone
        items = ['<li class="wd-item wd-{}"><p class="wd-finding">{}</p></li>'.format(level, e(str(f))) for f in w["findings"]]
    foot = '<p class="wd-clear">Clear: {}.</p>'.format(e(", ".join(clear))) if clear else ""
    return '<details class="menu wd-menu" data-wd-menu><summary class="wd-pill wd-{lv}" aria-label="Watchdog: {word}" ' \
           'aria-haspopup="dialog" title="What the watchdog found"><span class="dot dot-{d}" aria-hidden="true"></span>' \
           '{word}</summary><div class="menu-panel wd-panel glass-float" role="dialog" aria-label="Watchdog findings">' \
           '<p class="wd-head">Watchdog<span>read-only checks the bridge runs every few seconds; it heals nothing</span></p>' \
           '<ol class="wd-list">{items}</ol>{foot}</div></details>'.format(
               lv=level, word=word, d="blocked" if level == "alert" else "waiting", items="".join(items), foot=foot)


def notice_box(err, detail=""):
    more = '<details class="more"><summary>Details</summary><p class="mono">{}</p></details>'.format(e(detail)) if detail else ""
    return '<div class="notice glass" role="alert"><p>{}</p>{}</div>'.format(e(data.sentence(err)), more)


def degraded_box(items):
    """One banner for everything this page could not read or reach (facts, watchdog, projects.md): a page with a
    hole in it says so instead of looking healthy."""
    if not items:
        return ""
    return '<div class="notice glass notice-degraded" role="alert"><p>This page is incomplete.</p><ul>{}</ul></div>'.format(
        "".join("<li>{}</li>".format(e(data.sentence(i))) for i in items))


def toast_box(text):
    return '<div class="toast" role="status">{}</div>'.format(e(text)) if text else ""


def hidden(**kw):
    return "".join('<input type="hidden" name="{}" value="{}">'.format(e(k), e(str(v))) for k, v in kw.items())


def dot(status):
    return '<span class="dot dot-{}" aria-hidden="true"></span>'.format(e(status))


def state_badge(state):
    return '<span class="state s-{}">{}{}</span>'.format(state, dot(data.STATE_DOT[state]), data.STATE_WORD[state])


def copy_button(text, label, cls="btn btn-glass btn-sm"):
    return '<button type="button" class="{}" data-copy="{}" title="{}">{}<span>{}</span></button>'.format(
        cls, e(text), e(text), ICON["copy"], e(label))


def empty(title, text=""):
    return '<div class="empty"><p class="empty-title">{}</p>{}</div>'.format(e(title), "<p>{}</p>".format(text) if text else "")


def confirm_reveal(label, question, form_action, fields, button, cls="btn btn-glass btn-sm", danger=True, attrs=""):
    """A two-step inline confirmation: the summary opens a sentence with the real button and Cancel. danger=False for
    an action that destroys nothing (red only where something is lost). attrs: more attributes on the form."""
    return """<details class="reveal confirm"><summary class="{cls}{quiet}">{label}</summary>
<form method="post" action="{action}" class="confirm-box glass-float"{attrs}><p>{question}</p>{fields}
<div class="row-gap"><button type="submit" class="btn {go} btn-sm">{button}</button>
<button type="button" class="btn btn-glass btn-sm" data-close>Cancel</button></div></form></details>""".format(
        cls=cls, quiet=" quiet-danger" if danger else "", label=e(label), action=form_action, question=question,
        fields=fields, button=e(button), go="btn-danger" if danger else "btn-primary", attrs=attrs)


def short_repo(repo):
    return repo or "?"


def pr_state(p):
    """The word GitHub shows on the PR: open, draft (an open PR marked draft), merged or closed."""
    state = p.get("state") or "open"
    return "draft" if state == "open" and p.get("draft") else state


def pr_chip(p, with_repo=True):
    label = "{}#{}".format(short_repo(p["repo"]), p["n"]) if with_repo and p["repo"] else "#{}".format(p["n"])
    state = pr_state(p)
    title = "{} · {}".format(state, p.get("title") or "PR #{}".format(p["n"]))
    inner = '{} <span class="prc-word">{}</span>'.format(e(label), e(state))
    cls = "prc prc-{}".format(state)
    if p["url"]:
        return '<a class="{}" href="{}" target="_blank" rel="noopener" title="{}">{}</a>'.format(cls, e(p["url"]), e(title), inner)
    return '<span class="{}" title="{}">{}</span>'.format(cls, e(title), inner)


def tracker_chip(key):
    return ext(data.tracker_url(key), key, "tracker")


def title_html(task):
    """A task name as the page's title: every card key in it links to the card, the rest is text."""
    parts = data.TRACKER_KEY.split(task or "")
    return "".join('<a class="key" href="{}" target="_blank" rel="noopener">{}</a>'.format(e(data.tracker_url(x)), e(x))
                   if i % 2 else e(x) for i, x in enumerate(parts))


# the way back from a task page
BACK_TASKS = '<a class="back" href="/tasks">{}Back to tasks</a>'.format(ICON["prev"])


def slug(text):
    return data.slug(text)


# {task name: unique slug} of the newest gather() (data.task_slugs); one map for every thread, replaced whole, so a
# POST handler that renders no page still links to the right task
SLUGS = {}


def use_slugs(mapping):
    global SLUGS
    SLUGS = mapping


def task_slug(task):
    return SLUGS.get(task) or slug(task)


def task_href(task):
    return "/task/" + task_slug(task)


def ago(ms):
    return data.age_short(ms) if ms else ""


# ---------------------------------------------------------------- one line per task

def task_line(ctx, task, show_state=True, when=None, outcome=""):
    """[time] dot · name · what it is doing (on the Tasks list, else what came of it: outcome) · PRs and ticket · state
    word."""
    t = ctx["tasks"][task]
    info = ctx["task_info"][task]
    state = info["state"]
    w = info["workers"][0] if info["workers"] else None
    if w:
        sub = ""
    elif state == "starting":
        sub = info.get("start", "")
    elif state == "queued" and info.get("queued"):
        sub = data.queued_line(info["queued"])
    elif state == "waiting" and info["needs"]:
        n = info["needs"][0]
        sub = "approve {}#{}".format(short_repo(n["pr"]["repo"]), n["pr"]["n"]) if n["kind"] == "approval" else NEED_WORD[n["kind"]]
    elif state == "done":
        sub = t["p"]["date"][5:] if t["p"]["date"] and when is None else ""  # the Tasks list shows the time in front
    elif data.is_dormant(t["p"]):
        sub = next(("until " + x["value"].lstrip("@") for x in t["p"]["tags"] if x["key"] == "todo"), "")
    else:
        sub = ""
    # a short state hint only (queued reason, approve, until ...); the outcome text lives on the task page, so a done
    # row reads like the Dashboard's running rows: title, chips, state
    links = pr_chips(info["prs"])  # one "N PRs" chip when several; no card chip, the key sits in the title
    subhtml = worker_sub(w) if w else ('<span class="tl-sub"{}>{}</span>'.format(
        ' title="{}"'.format(e(clip(sub, 600))) if len(sub) > 80 else "", e(clip(sub, 120))) if sub else "")
    return '<li class="tl-row s-{st}"><a class="tl-main" href="{href}">{when}{dot}<span class="tl-name">{name}</span>' \
           '{subhtml}</a><span class="tl-links">{links}</span>{state}</li>'.format(
               st=state, href=e(task_href(task)), dot=dot(data.STATE_DOT[state]), name=e(task), subhtml=subhtml, links=links,
               when='<span class="tl-time num">{}</span>'.format(e(when)) if when is not None else "",
               state='<span class="tl-state">{}</span>'.format(data.STATE_WORD[state]) if show_state else "")


CHIPS_SHOWN = 3  # a row shows this many PR / ticket chips; more fold into "+N", which opens the rest in a popover


def chips(items, shown=CHIPS_SHOWN):
    """A row's chips: all of them while they fit the budget, else the first shown - 1 and a "+N" disclosure holding
    the rest (they wrap inside it), so several PRs on one row stay readable and are never clipped."""
    if len(items) <= shown:
        return " ".join(items)
    rest = items[shown - 1:]
    return " ".join(items[:shown - 1]) + ' <details class="chips-more"><summary class="chip chips-n" aria-label="{n} more ' \
        'links" title="{n} more">+{n}</summary><span class="chips-pop glass-float">{r}</span></details>'.format(
            n=len(rest), r=" ".join(rest))


PR_ORDER = {"open": 0, "draft": 1, "merged": 2, "closed": 3, "unknown": 4}


def pr_chips(prs):
    """A row's PRs: one chip for one PR; several fold into one "N PRs" chip with a dot per PR in its state's colour
    (open first), which opens on hover, focus or click a popover holding every PR as its own link. Nothing on a row with no PR."""
    prs = sorted(prs or [], key=lambda p: (PR_ORDER.get(pr_state(p), 4), -int(p.get("n") or 0)))
    if len(prs) <= 1:
        return " ".join(pr_chip(p) for p in prs)
    dots = "".join('<i class="pr-dot prc-{}" aria-hidden="true"></i>'.format(pr_state(p)) for p in prs)
    states = ", ".join("{} {}".format(sum(1 for p in prs if pr_state(p) == st), st)
                       for st in ("open", "draft", "merged", "closed", "unknown") if any(pr_state(p) == st for p in prs))
    return '<span class="pr-stack" tabindex="0" data-pr-stack><span class="chip chips-n pr-stack-n" title="{t}" aria-label="{n} PRs: {t}">' \
           '<span class="pr-dots">{d}</span>{n} PRs</span><span class="chips-pop glass-float">{r}</span></span>'.format(
               n=len(prs), t=e(states), d=dots, r=" ".join(pr_chip(p) for p in prs))


def worker_sub(w):
    """A running row's worker part: its progress x/y from its journal's Plan (the step it is on in the title), or its
    state word when there is no Plan checklist; the age at the end."""
    p = w.get("progress")
    if p:
        tip = "step {}/{}: {}".format(min(p["done"] + 1, p["total"]), p["total"], p["step"])
        prog = '<span class="tl-prog num" title="{}"><progress max="{}" value="{}"></progress>{}/{}</span>'.format(
            e(clip(tip, 300)), p["total"], p["done"], p["done"], p["total"])
    else:
        word = w.get("status") or "working"  # working, waiting, idle or blocked (data._worker)
        prog = '<span class="tl-prog" title="{}">{}</span>'.format(e(clip(w.get("last") or word, 300)), e(word))
    age = ago(w.get("started"))
    # no worker name here: the task name gets the space; the worker shows on the Tasks page and the
    # task page
    return '<span class="tl-sub tl-run">{}{}</span>'.format(prog, '<span class="tl-age num">{}</span>'.format(e(age)) if age else "")


def orphan_line(w, show_state=True, when=None, sub=None):
    """A running session without a task row: the Dashboard's Running list (no time cell) and the Tasks page (with
    one). The dev redeploy worker passes its own sub line."""
    sub = sub or " · ".join(x for x in ("no task", ago(w.get("started")), w.get("last", "")) if x)
    time = '<span class="tl-time num">{}</span>'.format(e(when or "")) if when is not None else ""
    return '<li class="tl-row s-running"><a class="tl-main" href="/task/{}">{}{}<span class="tl-name">{}</span>' \
           '<span class="tl-sub">{}</span></a><span class="tl-links"></span>{}</li>'.format(
               e(w["name"]), time, dot("working"), e(w["name"]), e(sub),
               '<span class="tl-state">running</span>' if show_state else "")


def deploy_sub(w):
    """The redeploy worker's sub line on the Tasks page: "Deploying dev · job e4a787d · deploy #10536 · 30m" (pins
    from the manager's spawn line, the PR from the worker's journal). The redeploy worker is the
    pool's infrastructure, not a task: it is out of Running, out of the slot count and off the Dashboard; the Tasks
    page is the one place that lists it."""
    d = w.get("deploy") or {}
    bits = ["Deploying dev", d.get("pins") or "", "deploy #" + d["pr"] if d.get("pr") else "", ago(w.get("started"))]
    return " · ".join(b for b in bits if b)


# ---------------------------------------------------------------- dashboard

def pills(ctx):
    s = ctx["stats"]
    cap = ctx.get("capacity")
    items = [
        ("/tasks", "working" if s["running"] else "idle", s["running"], "running"),
        ("/#need-you-h" if s["needs"] else "/tasks?f=waiting", "waiting" if s["needs"] else "idle", s["needs"], "need you"),
        ("/#info-h", "info", s.get("info", 0), "info"),
        ("/tasks?f=starting", "starting", s.get("starting", 0), "starting"),
        ("/tasks?f=queued", "", s["queued"], "queued"),
        ("/tasks?f=done24", "", s["done_24h"], "done, 24 h"),
        ("/tasks?f=prs", "", len(s["open_prs"]), "PRs open"),
    ]
    out = []
    for href, d, n, label in items:
        if label in ("starting", "info") and not n:
            continue  # starting only while the manager is getting a worker going, info only while one is open
        out.append('<a class="pill{}" href="{}">{}<b class="num">{}</b>{}</a>'.format(
            " is-hot" if label == "need you" and n else " is-info" if label == "info" else "", href, dot(d) if d else "", n, e(label)))
    if cap:
        out.append('<span class="pill{}" title="load {} on {} cores, {} free"><b class="num">{}/{}</b>slots</span>'.format(
            "" if cap["ok"] else " is-full", e(cap["load"]), e(cap["cores"]), e(cap["free"]), e(str(s["slots"])), e(cap["max"])))
    return '<nav class="pills" aria-label="Summary">{}</nav>'.format("".join(out))


_regions = threading.local()


def collect_regions():
    """Start recording the live regions this thread renders (server.Handler, once per page request)."""
    _regions.got = []


def collected_regions():
    """[(key, hash, inner html)] of the live regions rendered since collect_regions(), in page order."""
    return list(getattr(_regions, "got", None) or [])


def region_hash(html_):
    return hashlib.sha1(html_.encode()).hexdigest()[:12]


def live(key, html_):
    """A region app.js refreshes in place. Its hash rides on <body data-regions> (page()), so a live refresh can say
    which regions it already has and get only the others (server.refresh_page)."""
    got = getattr(_regions, "got", None)
    if got is not None:
        got.append((key, region_hash(html_), html_))
    return '<div class="live" data-live="{}">{}</div>'.format(key, html_)


def regions_attr(regions):
    return " ".join("{}:{}".format(k, h) for k, h, _ in regions)


def dashboard(ctx):
    """The prompt is the centre; under it one quiet line of numbers (each a link: Done is one click away there), what
    needs you and what runs (or is starting, or queued), each only while there is some. Finished work lives in Tasks.
    Every part but the prompt itself refreshes on its own."""
    parts = []
    if ctx.get("bridge_error"):
        parts.append(notice_box("Bridge not reachable: run ow up in a terminal", ctx["bridge_error"]))
    parts += [ask_section(ctx), live("pills", pills(ctx))]
    parts.append(live("needyou", need_you_block(ctx)))
    parts.append(live("info", info_block(ctx)))
    parts.append(live("digest", digest_card(ctx.get("digest"))))  # one grey line, after Info
    info = ctx["task_info"]
    # a task that waits for the owner stays up here whatever its row section, until they answer (then it is Done again)
    running = [t for t in ctx["tasks"] if info[t]["state"] == "waiting" or info[t]["state"] == "running" and info[t]["workers"]]
    starting = [t for t in ctx["tasks"] if info[t]["state"] == "starting"]
    queued = [t for t in ctx["tasks"] if info[t]["state"] == "queued"]
    ideas = unwritten_ideas(ctx)
    rows = "".join(task_line(ctx, t, show_state=not info[t]["workers"]) for t in running) \
        + "".join(orphan_line(w, False) for w in ctx["orphans"]) \
        + "".join(task_line(ctx, t) for t in starting) + "".join(idea_line(it) for it in ideas) \
        + "".join(task_line(ctx, t) for t in queued)
    # like Needs you, the section is left out while nothing runs; its live region stays (empty) so a refresh brings it back
    parts.append(live("running", section("Running", len(running) + len(ctx["orphans"]) + len(starting) + len(ideas) + len(queued),
                                         '<ul class="tlist quiet">{}</ul>'.format(rows), card="plain") if rows else ""))
    parts.append(digest_dialog())  # outside every region: a refresh never closes or empties it
    return '<div class="dash">{}</div>'.format("".join(parts))


def is_queue_need(n):
    return n["kind"] == "question" and n["ref"].startswith("queue ")


def decision_items(ctx):
    """The Decision queue lines the Need you block pages through (never info lines): every open one, then those
    answered from here whose answer still waits for the manager (the same card, faded, with Withdraw, until the manager
    takes it)."""
    return [n for n in ctx["needs"] if is_queue_need(n) and not data.is_info(n) and (
        n["open"] or n.get("answer") and n["answer"]["pending"] and not n.get("answered_elsewhere"))]


def need_you_items(ctx):
    """Every page of the yellow Need you block: the Decision queue items that ask the owner something (questions, Done?,
    proposals, run, secret), then the PR approvals."""
    out = [("queue", n) for n in decision_items(ctx)]
    out += [("approval", n) for n in ctx["needs"] if n["kind"] == "approval" and n["open"]]
    return out


def info_items(ctx):
    """Every page of the green Info block: the open info lines of the queue, then the answers to the owner's prompt questions
    they have not closed. Nothing here asks for an answer, so none of it is "need you"."""
    out = [("queue", n) for n in ctx["needs"] if data.is_info(n) and n["open"]]
    out += [("idea", it) for it in ctx.get("answered_ideas") or []]
    return out


def dec_id(n):
    """The page's id in the address (?dec=<hash>): the queue key's hash, so the page shown survives a refresh and a
    line that closes meanwhile."""
    return n["queue_time"].rpartition("#")[2]


def page_id(kind, x):
    if kind == "queue":
        return dec_id(x)
    if kind == "approval":
        return "a" + hashlib.sha1(x["ref"].encode()).hexdigest()[:6]
    return "i" + hashlib.sha1(x["line"].encode()).hexdigest()[:6]


# ---------------------------------------------------------------- links inside a Need you item

LINKABLE = re.compile(r"(?P<url>https?://[^\s<>\"']+)|(?P<tracker>\b" + data.KEY + r"\b)"
                      r"|(?P<pr>(?:(?<![\w.-])(?P<word>[A-Za-z][A-Za-z0-9_.-]*) +)?(?P<ref>(?:PR +)?#(?P<n>\d{1,6}))\b)"
                      r"|(?P<sha>\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b)"
                      r"|(?P<fact>\blive on dev\b|\bNOT[- ]PROVED\b|\bPROVED\b)")
_TAG = re.compile(r"(<[^>]+>)")
WORD_TOKEN = re.compile(r"(?<![\w.-])([A-Za-z][A-Za-z0-9_.-]*[A-Za-z0-9])(?![\w-])")
# {(repo, n): {"state", "draft", "title", "url"}} of the newest gather(): the PR chips inside an item take their state
# from it (server.gather asks /prs for the refs the queue names); replaced whole, like SLUGS
PR_STATES = {}


def use_pr_states(mapping):
    global PR_STATES
    PR_STATES = mapping


def known_repo(word):
    """The GitHub repo a word names when it stands right before a PR number: a short name (OW_REPO_ALIASES) or the
    name of a known repository; "" for any other word."""
    w = (word or "").lower().rstrip(".")
    return data.REPO_SHORT.get(w) or data.REPO_ALIASES.get(w) or (w if w in data.REPOS else "")


def has_repo_word(text):
    return any(known_repo(t) for t in WORD_TOKEN.findall(text or ""))


def pr_refs(text, repo=""):
    """[(repo, n)] of the PR refs in a text by linkify's rule (for server.gather's /prs call)."""
    bare_ok = not has_repo_word(text)
    out = []
    for m in LINKABLE.finditer(text or ""):
        if m.group("pr"):
            r = known_repo(m.group("word") or "") or (data.real_repo(repo) if bare_ok else "")
            if r:
                out.append((r, int(m.group("n"))))
    return out


def linkify(html_, repo="", chips=True):
    """Links in an item's already escaped text (mdrender.inline): raw URLs; tickets and PR refs as chips (a PR chip
    coloured by its state when /prs knows it); shas, "live on dev" and PROVED / NOT-PROVED in bold. A PR ref takes its
    repo from the word right before it ("deploy #30001", "job PR #2008", "shop-ui #5"); a bare "#12" takes the
    row's #repo only when the text names no repo at all, else it stays plain: never a guess. Links open in a new tab,
    always /pull/N. Text inside an existing link or code span is left alone."""
    bare_ok = not has_repo_word(html.unescape(_TAG.sub(" ", html_)))
    out, skip = [], 0
    for part in _TAG.split(html_):
        if part.startswith("<"):
            low = part.lower()
            if low.startswith(("<a ", "<a>", "<code")):
                skip += 1
            elif low.startswith(("</a", "</code")):
                skip = max(0, skip - 1)
            out.append(part)
            continue
        out.append(part if skip else LINKABLE.sub(lambda m: _link(m, repo if bare_ok else "", chips), part))
    return "".join(out)


def _ext_a(url, label, cls=""):
    return '<a{} href="{}" target="_blank" rel="noopener">{}</a>'.format(' class="{}"'.format(cls) if cls else "", e(url), label)


_preview = threading.local()  # /preview's own PR states, so its sample never touches the shared PR_STATES


def _pr_chip(repo, n, label):
    known = (getattr(_preview, "states", None) or PR_STATES).get((repo, n))
    if known:
        return pr_chip(dict(known, repo=repo, n=n, url=known.get("url") or data.pr_url(repo, n)))
    return _ext_a(data.pr_url(repo, n), label, "prc prc-unknown")


def _link(m, repo, chips):
    if m.group("url"):
        url = m.group("url").rstrip(".,;:!?)")
        return _ext_a(html.unescape(url), url) + m.group("url")[len(url):]
    if m.group("tracker"):
        key = m.group("tracker")
        return _ext_a(data.tracker_url(key), key, "tracker" if chips else "")
    if m.group("sha") or m.group("fact"):
        return "<strong>{}</strong>".format(m.group(0))
    word = m.group("word") or ""
    named = known_repo(word) if word else ""
    n = int(m.group("n"))
    if named:
        return _pr_chip(named, n, m.group(0)) if chips else _ext_a(data.pr_url(named, n), m.group(0))
    lead = m.group(0)[:m.start("ref") - m.start(0)]
    target = data.real_repo(repo)
    if not target:
        return lead + m.group("ref")
    return lead + (_pr_chip(target, n, m.group("ref")) if chips else _ext_a(data.pr_url(target, n), m.group("ref")))


def item_text(text, repo="", keep_shas=False):
    return linkify(mdrender.inline(text if keep_shas else data.strip_shas(text or "")), repo)


def item_paras(text, repo="", cls="dec-p", keep_shas=False):
    """A manager text as short paragraphs: split on ";" (the manager joins its facts with it), each part rendered with
    its links, chips and bold facts."""
    parts = [p.strip() for p in (text or "").split(";") if p.strip()]
    return "".join('<p class="{}">{}</p>'.format(cls, item_text(p, repo, keep_shas)) for p in parts)


DONE_HEAD = re.compile(r"^Done\?\s*(?:(" + data.KEY + r")\b\s*[:,.-]?\s*)?(.*)$", re.S)


def done_body(n, repo):
    """A Done? line, structured: the evidence as short paragraphs (what was merged and where it is live, what was
    proved, which gates were green), the facts in bold, PRs and the card as chips, then the question on its own last
    line, "Close APP-464?". The ledger line stays as the manager wrote it; this is reading only."""
    m = DONE_HEAD.match(n["text"])
    key, rest = (m.group(1) or "", m.group(2)) if m else ("", n["text"])
    key = key or next(iter(data.tracker_keys(rest)), "")
    body = item_paras(rest, repo, keep_shas=True) + (item_paras(n["details"], repo, "dec-p dec-details", keep_shas=True)
                                                      if n.get("details") else "")
    ask = '<p class="dec-ask">Close {}?</p>'.format(tracker_chip(key) if key else e(n["task"]))
    return '<div class="dec-frame dec-done">{}{}</div>'.format(body, ask)


# ---------------------------------------------------------------- the Need you block

def need_you_block(ctx):
    """Need you (yellow), under the prompt: what waits for the owner's answer, one item per page like a Claude question.
    Previous / next, "n of m" and the arrow keys page through it (app.js; without JavaScript the arrows are links to
    ?dec=<id>). The page shown is ?dec=<id>, else the one holding a refused answer, else the first; left out while
    nothing waits."""
    return paged_block(ctx, "Need you", need_you_items(ctx), "decisions-wash")


def info_block(ctx):
    """Info (green): what the manager wants the owner to know (its info lines, the answers to their prompt questions), each
    with one Close; paged like Need you, never counted as need you."""
    return paged_block(ctx, "Info", info_items(ctx), "info-wash", icon=ICON["info"])


def paged_block(ctx, title, items, wash, icon=""):
    if not items:
        return ""
    ids = [page_id(k, x) for k, x in items]
    kept = next((i for i, (k, x) in enumerate(items) if k == "queue" and x.get("keep")), None)
    cur = ids.index(ctx.get("dec")) if ctx.get("dec") in ids else kept or 0
    m = len(items)

    def nav(rel, i):
        # always a link (app.js turns it on and off as it pages); at either end it points at the page itself
        ic, label = (ICON["prev"], "Previous item") if rel == "prev" else (ICON["next"], "Next item")
        on = 0 <= i < m
        return '<a class="btn btn-glass btn-icon btn-sm dec-nav{}" href="/?{}" data-dec-nav="{}" aria-label="{}" ' \
               'title="{} (arrow key)"{}>{}</a>'.format(
                   "" if on else " is-off", e(urlencode({"dec": ids[i if on else cur]})), rel, label, label,
                   "" if on else ' aria-disabled="true" tabindex="-1"', ic)
    tool = '<div class="dec-pager" role="group" aria-label="{}">{}<span class="dec-pos num" data-dec-pos ' \
           'aria-live="polite">{} of {}</span>{}</div>'.format(e(title), nav("prev", cur - 1), cur + 1, m, nav("next", cur + 1)) \
        if m > 1 else ""
    pages = []
    for i, (kind, x) in enumerate(items):
        body = decision_page(ctx, x) if kind == "queue" else approval_page(ctx, x) if kind == "approval" else idea_page(x)
        sent = kind == "queue" and x.get("answer") and x["answer"]["pending"]
        pages.append('<li class="dec dec-{k}{s}" data-dec="{id}" aria-label="Item {n} of {m}"{h}>{b}</li>'.format(
            k=x.get("item") or kind if kind == "queue" else kind, s=" is-sent" if sent else "", id=e(ids[i]), n=i + 1,
            m=m, h=" hidden" if i != cur else "", b=body))
    return section(title, m, '<ol class="decisions" data-decisions>{}</ol>'.format("".join(pages)), tool=tool,
                   card="plain " + wash, icon=icon)


def digest_opener(d):
    """The attributes that make a link to /digest?d=<date> open the digest over the page (app.js, digest_dialog)
    instead of leaving it; the href stays, so a new tab or a page without JavaScript gets the read-only page."""
    return 'href="/digest?{}" data-digest-open data-digest-date="{}"'.format(e(urlencode({"d": d["date"]})), e(d["date"]))


def digest_card(d):
    """The Daily digest on the Dashboard: ONE grey line, "<date> · Daily digest" with its icon; the line opens the
    digest over the page, its x hides the card (the closed marker; the digest stays on the Tasks page). Nothing else."""
    if not d:
        return ""
    return '<div class="digest-card digest-wash"><a class="digest-open" {o}>{icon}<span class="num">{date}</span>' \
           '<span class="digest-sep" aria-hidden="true">·</span><span>Daily digest</span></a>' \
           '<form method="post" action="/digest/close" class="digest-x-form">{h}<button type="submit" class="icon-btn digest-x" ' \
           'aria-label="Hide the daily digest from the Dashboard" title="Hide (it stays on the Tasks page)" data-close-item>{x}</button>' \
           '</form></div>'.format(o=digest_opener(d), icon=ICON["digest"], date=e(d["label"]),
                                  h=hidden(date=d["date"], back="/"), x=ICON["x"])


def digest_title(d):
    """The digest's heading: "Daily digest" is the title, the date a small muted caption beside it (not the title's
    size or weight)."""
    return '<span class="need-kind k-digest">{}Daily digest</span><span class="digest-date num">{}</span>'.format(
        ICON["digest"], e(d["label"]))


def digest_part(d, text, error=""):
    """What the digest dialog shows (GET /digest?d=<date>&part=1, or rendered in place on /preview): the heading and
    the rendered file, no page around it."""
    if error:
        return notice_box(error)
    return '<header class="digest-head"><h2 class="digest-title" id="digest-pop-h">{}</h2></header>' \
           '<div class="prose">{}</div>'.format(digest_title(d), mdrender.render(text))


def digest_dialog(d=None, text=""):
    """The Daily digest over the page (Dashboard, Tasks, /preview), outside every live region: a digest line fills it
    from /digest?d=<date>&part=1 and opens it as a modal; the x, Escape and a click outside close it and leave the page
    as it was (scroll and focus). d and text: rendered in place, never fetched (/preview stays inert)."""
    static = ' data-digest-static data-digest-date="{}"'.format(e(d["date"])) if d else ""
    return """<dialog class="compose digest-pop glass-float" data-digest-dialog{s} aria-labelledby="digest-pop-h">
<button type="button" class="icon-btn digest-pop-x" data-digest-close aria-label="Close the digest" title="Close">{x}</button>
<div class="digest-pop-body" data-digest-body tabindex="-1">{body}</div></dialog>""".format(
        s=static, x=ICON["x"], body=digest_part(d, text) if d else "")


def digest_view(d, text, error=""):
    """A digest as a read-only page (a direct link, a new tab): "Daily digest" as the title with its date as a small
    caption, the file rendered; the x closes the view only (back to the Dashboard), it never hides the card."""
    if error:
        return '<div class="page narrow"><nav class="crumbs"><a href="/">Dashboard</a></nav>{}</div>'.format(notice_box(error))
    return """<div class="page"><nav class="crumbs"><a href="/">Dashboard</a> · <a href="/tasks?f=digests">Digests</a></nav>
<header class="page-head digest-head"><h1 class="digest-title">{title}</h1>
<a class="icon-btn digest-x" href="/" aria-label="Close the digest" title="Close" data-close-item>{x}</a></header>
<article class="glass card digest-article"><div class="prose">{body}</div></article></div>""".format(
        title=digest_title(d), x=ICON["x"], body=mdrender.render(text))


def digest_row(x):
    """A Daily digest on the Tasks page: its own grey row (icon, "Daily digest", the date), clearly not a task; it
    opens the digest over the list."""
    d = x["digest"]
    return '<li class="tl-row s-digest"><a class="tl-main" {o}><span class="tl-time num">{t}</span>' \
           '<span class="digest-icon" aria-hidden="true">{icon}</span><span class="tl-name">Daily digest</span>' \
           '<span class="tl-sub num">{date}</span></a><span class="tl-links"></span><span class="tl-state">digest</span></li>'.format(
               o=digest_opener(d), t=e(x.get("time") or ""), icon=ICON["digest"], date=e(d["label"]))


KIND_CHIP = {"info": ("k-info", ICON_INFO + "info"), "run": ("k-run", "run this"), "secret": ("k-secret", "credential"),
             "approval": ("k-approval", "approve")}


def kind_chip(n):
    if n.get("done"):
        return '<span class="need-kind k-doneq">{}done?</span>'.format(ICON["check"])
    if n.get("proposal"):
        return '<span class="need-kind k-proposal">{}proposal</span>'.format(ICON["settings"])
    cls, word = KIND_CHIP.get(n.get("item") or "", ("k-question", "decision"))
    return '<span class="need-kind {}">{}</span>'.format(cls, word)


def need_repo(ctx, task):
    t = (ctx.get("tasks") or {}).get(task)
    return data.real_repo(data.task_repo(t["p"])) if t else ""


def need_head(n, extra=""):
    # a Done? item: no kind word (the card's colour says it), the title is the row it closes
    title = n["task"] if n.get("done") else n.get("project") or n["task"]
    task = '<a class="need-task" href="{}">{}</a>'.format(e(task_href(n["task"])), e(title))
    if n.get("item") == "info" and (n.get("project") or n["task"]).upper() == "ALL":
        task = ""  # an info line about nothing in particular: no "ALL" link to nowhere
    ago = data.ago_words(n.get("ago")) if n.get("time") else ""
    ago = '<span class="need-ago">({})</span>'.format(e(ago)) if ago else ""
    blocks = ""
    # the row the question holds up (the line's task: field); not repeated when it is the row in the title already
    #
    if n.get("blocks") and n["blocks"] != title:
        target = '<a href="{}">{}</a>'.format(e(task_href(n["blocks"])), e(n["blocks"])) if n.get("blocks_row") else e(n["blocks"])
        blocks = '<span class="need-blocks">blocks: {}</span>'.format(target)
    return '<p class="need-head">{}{}{}{}{}{}</p>'.format("" if n.get("done") else kind_chip(n), task, need_by(n), ago, blocks, extra)


def close_x(action, fields):
    """An info item's Close: a small x in the card's top-right corner, like a tab's close, not a button under the
    text. A sibling of the head (a form inside a <p> would end the paragraph); it posts the same
    form the old button did; Esc on the item presses it (app.js, data-close-item)."""
    return '<form method="post" action="{}" class="dec-x-form">{}<button type="submit" class="icon-btn dec-x" ' \
           'data-close-item aria-label="Close" title="Close">{}</button></form>'.format(action, fields, ICON["x"])


def decision_page(ctx, n):
    """One Decision queue item: who asked, the question framed with its details (links live), then what answers it.
    A question: its options as buttons, the last one always Other answer (the free text and Send appear only when it
    is chosen; a question without options shows the free text at once). Run: the command in a code box with Copy,
    Ran it / Skip, the output under Other answer. Secret: a form with the named fields (keys and passwords masked),
    posted to /secret/save. Info: one Close. After a send the item shows the answer, disabled, "sent, waiting for the
    manager" and Withdraw."""
    repo = need_repo(ctx, n["task"])
    kind = n.get("item") or ""
    a = n.get("answer")
    pending = a if a and a["pending"] else None
    paras = item_paras(n.get("say") or n["text"], repo, "dec-q")
    details = ""
    if n.get("details"):
        label = '<span class="dec-ev">evidence</span> ' if n.get("proposal") else ""
        details = '<p class="dec-details{}">{}{}</p>'.format(" dec-evidence" if n.get("proposal") else "", label,
                                                            item_text(n["details"], repo))
        if not n.get("proposal"):  # folded behind one word: the question and its options are what the owner reads
            details = '<details class="dec-fold"><summary>details</summary>{}</details>'.format(details)  #
    cmd = ""
    if kind == "run":
        cmd = '<div class="dec-cmd"><pre class="mono"><code>{}</code></pre>{}</div>'.format(
            e(n["command"]), copy_button(n["command"], "Copy"))
    frame = done_body(n, repo) if n.get("done") else '<div class="dec-frame">{}{}{}</div>'.format(paras, details, cmd)
    ident = hidden(task=n["task"], ref=n["ref"], back="/", kind="answer")
    if kind == "info":
        return need_head(n) + close_x("/answers/save", ident + hidden(item="info") + hidden(option="Close")) + frame
    if kind == "secret" and not pending:
        rows = "".join(
            '<label class="sec-field"><span>{f}</span><input name="v_{f}" type="{t}" autocomplete="off" '
            'spellcheck="false" autocorrect="off" autocapitalize="off" required></label>'.format(f=e(f), t="password" if data.MASKED_FIELD.search(f) else "text")
            for f in n["fields"])
        act = '<form method="post" action="/secret/save" class="dec-form sec-form" autocomplete="off">{}{}' \
              '<p class="sec-note">Stored in <span class="mono">secrets/{}.json</span> (only you can read it); the manager ' \
              'gets the path, never the values.</p><button type="submit" class="btn btn-primary btn-sm">Send</button></form>'.format(
                  hidden(task=n["task"], ref=n["ref"], back="/"), rows, e(n["name"]))
        return need_head(n) + frame + act
    options = list(n.get("options") or ())
    if n.get("done") and "Done" not in options:
        options.insert(0, "Done")  # a Done? line is one click away from Done even when the manager gave no options
    if kind == "run" and not options:
        options = ["Ran it", "Skip"]
    rec = n.get("recommend") or ("Done" if n.get("done") else "")
    chosen = pending["text"] if pending else ""
    off = " disabled" if pending else ""
    opts = "".join(
        '<button type="submit" class="btn btn-glass dec-opt{c}{r}" name="option" value="{v}" formnovalidate '
        'aria-pressed="{p}"{t}{off}><span class="dec-n num" aria-hidden="true">{k}</span><span>{v}</span>{rl}</button>'.format(
            c=" is-chosen" if o == chosen else "", r=" is-recommended" if o == rec else "", v=e(o),
            p="true" if o == chosen else "false", k=k, t=' title="The manager recommends this"' if o == rec else "",
            rl='<span class="dec-rec">recommended</span>' if o == rec else "", off=off)
        for k, o in enumerate(options, 1))
    fid = "d" + dec_id(n)
    place = "Paste the output, or say what happened" if kind == "run" else "Your answer"
    custom = """<div class="dec-custom"><label class="sr-only" for="{fid}">{place}</label>
<textarea id="{fid}" name="text" rows="2" autocomplete="off" spellcheck="false" autocorrect="off" autocapitalize="off" placeholder="{place}" required data-submit-enter>{draft}</textarea>
<button type="submit" class="btn btn-primary btn-sm">Send</button></div>""".format(
        fid=fid, place=place, draft=e(n.get("keep") or ""))
    status = ""
    if pending:
        status = '<p class="need-status dec-status"><span>sent <span class="num">{}</span>, waiting for the manager · ' \
                 '“{}”</span><button type="submit" class="btn btn-quiet btn-sm quiet-danger" formaction="/answers/withdraw" ' \
                 'formnovalidate>Withdraw</button></p>'.format(e(pending["time"]), e(clip(pending["text"])))
        other = '<button type="button" class="btn btn-glass dec-opt{}" disabled aria-pressed="{}"><span>Other answer</span>' \
                '</button>'.format(" is-chosen" if chosen not in options else "", "true" if chosen not in options else "false")
        group = '<div class="dec-options is-sent" role="group" aria-label="Options">{}{}</div>'.format(opts, other)
        return need_head(n) + frame + '<form method="post" action="/answers/save" class="dec-form is-sent">{}{}{}</form>'.format(
            ident + hidden(old=pending["line"]), group, status)
    if options:
        other = '<details class="dec-other"{o}><summary class="btn btn-glass dec-opt"><span class="dec-n num" ' \
                'aria-hidden="true">{k}</span><span>Other answer</span></summary>{c}</details>'.format(
                    o=" open" if n.get("keep") else "", k=len(options) + 1, c=custom)
        group = '<div class="dec-options" role="group" aria-label="Options">{}{}</div>'.format(opts, other)
    else:
        group = custom
    return need_head(n) + frame + '<form method="post" action="/answers/save" class="dec-form">{}{}</form>'.format(ident, group)


def approval_page(ctx, n):
    """A PR that waits for the owner's approval (no merge grant), as one Need you page: the PR chip and Approve / Reject."""
    head = '<p class="need-head">{}<a class="need-task" href="{}">{}</a> {}</p>'.format(
        kind_chip({"item": "approval"}), e(task_href(n["task"])), e(n["task"]), pr_chip(n["pr"]))
    title = n["pr"].get("title") or ""
    frame = '<div class="dec-frame"><p class="dec-q">{}</p></div>'.format(e(title)) if title else ""
    return head + frame + answer_form(n, n.get("answer"), "/")


def idea_page(it):
    """The manager's answer to a question the owner typed in the prompt (inbox.md status: answered), an info item until they
    close it (/idea/close appends status: closed to the line)."""
    head = '<p class="need-head">{}<span class="need-by">answer to your question <span class="num">{}</span></span></p>{}'.format(
        kind_chip({"item": "info"}), e(it["time"]), close_x("/idea/close", hidden(old=it["line"], back="/")))
    frame = '<div class="dec-frame"><p class="dec-asked">“{}”</p><p class="dec-q">{}</p></div>'.format(
        linkify(e(it["text"], quote=False)), item_text(it["answer"]) if it["answer"] else '<span class="faint">No text came with the answer.</span>')
    return head + frame


def section(title, count, body, tool="", card="glass card", icon="", count_shown=True):
    """A titled block; card="plain" drops the glass card (the Dashboard's quiet lists); icon: before the title."""
    sid = slug(title)
    return '<section class="sec sec-{id}" aria-labelledby="{id}-h"><div class="sec-head"><h2 id="{id}-h">{i}{t}' \
           '{c}</h2>{tool}</div><div class="{card}">{body}</div></section>'.format(
               id=sid, t=e(title), c='<span class="count num">{}</span>'.format(count) if count_shown else "", tool=tool,
               body=body, card=card, i='<span class="sec-icon" aria-hidden="true">{}</span>'.format(icon) if icon else "")


RELAY_WORD = {"sending": "sending to the manager", "sent": "sent to the manager {}",
              "later": "the manager will see it at its next pass",
              "down": "the manager is not running; the line is saved and taken at its next pass"}


def relay_word(relay, words=None):
    """What happened to the instant push of a line to the manager (server.relay_to_manager)."""
    if not relay:
        return "waiting for the manager"
    return (words or RELAY_WORD)[relay["state"]].format(relay["at"])


def idea_lines(ctx):
    """The ideas under the prompt: only those the manager has not taken yet, each still editable. Once taken an idea
    shows in Running (as its task, or as "starting · preparing" until the row exists) and later in Done, never here,
    not even a task text that never became a row. An answered idea is an info item in Need
    you; a withdrawn one is gone at once."""
    out = []
    keep = ctx.get("keep") or {}
    for it in ctx["inbox_all"]:
        if not it["new"]:
            continue
        kept = keep["text"] if keep.get("key") == "inbox " + it["line"] else None  # a refused change, typed text kept
        out.append("""<li class="idea"><span class="idea-text">{text}</span>{att}{tracker}<span class="idea-state">{state}</span>
<details class="reveal idea-edit"{open_}><summary class="btn-link">edit</summary>
<form method="post" action="/inbox/save" class="mini-form glass-float">{h}<label class="sr-only" for="ib-{id}">Change</label>
<textarea id="ib-{id}" name="text" rows="2" spellcheck="false" autocorrect="off" autocapitalize="off" required>{draft}</textarea><div class="row-gap">
<button type="submit" class="btn btn-primary btn-sm">Save</button>
<button type="submit" class="btn btn-glass btn-sm quiet-danger" formaction="/inbox/withdraw" formnovalidate>Withdraw</button>
<button type="button" class="btn btn-quiet btn-sm" data-close>Cancel</button></div></form></details></li>""".format(
            text=e(it["text"]), draft=e(it["text"] if kept is None else kept), open_="" if kept is None else " open",
            h=hidden(old=it["line"], back="/"), id=abs(hash(it["line"])) % 10 ** 8,
            att=attach_list(it.get("attachments", []), ctx.get("state_host", "")),
            tracker='<span class="idea-tracker">Ticket</span>' if it.get("tracker") else "", state=e(relay_word(it.get("relay")))))
    return '<ul class="ideas">{}</ul>'.format("".join(out)) if out else ""


def unwritten_ideas(ctx):
    """Ideas the manager took today whose task row is not in projects.md yet, for 30 minutes: starting, preparing
    (server.gather resolves the task text to a row first; data.idea_placeholders)."""
    return ctx.get("idea_placeholders", [])


def idea_line(it):
    return '<li class="tl-row s-starting"><span class="tl-main">{dot}<span class="tl-name">{name}</span>' \
           '<span class="tl-sub">preparing · from your idea at {time}</span></span><span class="tl-links"></span>' \
           '<span class="tl-state">starting</span></li>'.format(dot=dot("starting"), name=e(it["task"]), time=e(it["time"]))


def attach_controls(any_file=False):
    """Images for the manager: paste, drop or this button; thumbnails before sending (app.js uploads them on send
    and fills the hidden field with their names). any_file (the Dashboard prompt): any file too, shown as a chip with
    its name; the manager gets its path and reads it itself."""
    accept = "" if any_file else ' accept="image/png,image/jpeg,image/webp"'
    return """<input type="hidden" name="attachments" value="" data-attach-names>
<input type="file"{accept} multiple hidden data-attach-input{any}>
<button type="button" class="icon-btn attach-btn" data-attach-btn aria-label="{label}" title="{label} (or paste, or drop)">{clip}</button>""".format(
        clip=ICON["clip"], accept=accept, any=" data-attach-any" if any_file else "",
        label="Attach files" if any_file else "Attach images")


def attach_tray(err=""):
    """The picked images and the form's own error line (an upload that failed, or err: a refused send shown again)."""
    return '<div class="attach-tray" data-attach-tray hidden></div><p class="attach-err" data-attach-err role="alert"{}>{}</p>'.format(
        "" if err else " hidden", e(data.sentence(err)) if err else "")


def attach_list(paths, state_host):
    """Small thumbnails of the images a sent line carries (host paths in the line, shown through /img). A click opens
    them over the page (IMAGE_POP, app.js), arrows between the line's images; without script the link opens the
    image in a new tab."""
    rels = [r for r in (data.state_rel(p, state_host) for p in paths) if r]
    if not rels:
        return ""
    images = [r for r in rels if sf_is_image_name(r)]
    files = [r for r in rels if not sf_is_image_name(r)]
    out = ['<a href="{u}" target="_blank" rel="noopener" data-img-open aria-label="Open attached image {n} of {k}">'
           '<img src="{u}" alt="attached image" loading="lazy"></a>'.format(u=e("/img?" + urlencode({"f": r})), n=i + 1, k=len(images))
           for i, r in enumerate(images)]
    # a file is only named: the UI never opens it, the manager reads it from its path
    out += ['<span class="attach-file" title="{full}">{icon}<span>{name}</span></span>'.format(
        full=e(r), icon=ICON["file"], name=e(file_label(r))) for r in files]
    return '<span class="attach-sent" data-img-group>{}</span>'.format("".join(out))


def sf_is_image_name(rel):
    """An uploaded image (HHMMSS-<n>.png|jpg|webp); everything else under attachments/ is a sent file."""
    return bool(re.search(r"/\d{6}-\d{1,3}\.(?:png|jpg|webp)$", rel))


def file_label(rel):
    """A sent file's name as it was sent (cleaned), without the folder and the HHMMSS-<n>- upload stamp."""
    return re.sub(r"^\d{6}-\d{1,3}-", "", rel.rsplit("/", 1)[-1])


# The images of a line under the prompt, over the page: Escape, a click outside and the close button close it, the
# arrow buttons and the Left / Right keys step through the line's images (app.js).
IMAGE_POP = """<dialog class="img-pop glass-float" data-img-pop aria-label="Attached image">
<header class="shot-head"><span class="shot-title" data-img-pop-title>Attached image</span><span class="shot-nav" data-img-pop-nav>
<span class="shot-pos num faint" data-img-pop-pos></span>
<button type="button" class="icon-btn" data-img-pop-prev aria-label="Previous image" title="Previous (Left arrow)">{prev}</button>
<button type="button" class="icon-btn" data-img-pop-next aria-label="Next image" title="Next (Right arrow)">{next}</button></span>
<button type="button" class="icon-btn" data-img-pop-close aria-label="Close">{x}</button></header>
<div class="img-pop-stage"><img data-img-pop-img alt="Attached image"></div></dialog>"""


def ask_section(ctx):
    """The centre of the Dashboard: one wide prompt to the manager (ideas land in inbox.md). The prompt is never
    inside a live region, so a refresh cannot touch what is being typed. Just above it, at the rings' centre, the small
    black hole (drawn by page() on every page, at the same place); on send (app.js, form[data-void]) the typed text is pulled into it along a straight line, bent as if
    seen through glass (#ow-pull), while the prompt stays still, a star-like glint flashes once at the core, then the
    form posts. The prompt itself is liquid glass: #ow-lens bends the rings behind its bezel (Chromium only)."""
    return """<section class="ask" aria-label="Ask the manager">
<span class="void-star" data-void-star aria-hidden="true"></span>
{fx}
<form method="post" action="/inbox/save" class="ask-box glass" data-attach data-void>{h}<label class="sr-only" for="idea">What can I help you with?</label>
<div class="ask-main"><textarea id="idea" name="text" rows="1" required spellcheck="false" autocorrect="off" autocapitalize="off" placeholder="What can I help you with?" autofocus data-autogrow data-submit-enter>{kept}</textarea>
{tray}</div>{attach}
<button type="submit" class="btn btn-primary btn-round" aria-label="Send">{up}</button></form>{chips}{log}{pop}</section>""".format(
        chips=live("suggest", suggestion_chips(ctx)),
        kept=e((ctx.get("keep") or {}).get("text", "")) if (ctx.get("keep") or {}).get("key") == "idea" else "",
        fx=FX_DEFS, pop=IMAGE_POP.format(prev=ICON["prev"], next=ICON["next"], x=ICON["x"]), h=hidden(back="/"), up=ICON["up"], log=live("ideas", idea_lines(ctx)), attach=attach_controls(any_file=True), tray=attach_tray())


def suggestion_chips(ctx):
    """The manager's suggestions.md as up to three lines under the prompt, one under the other, plain text (like Open
    WebUI's suggestions); a click puts the text in the prompt (app.js, [data-suggest]) and Enter sends it as usual.
    Nothing while the file is missing or empty."""
    items = ctx.get("suggestions") or []
    if not items:
        return ""
    return '<ul class="suggest" aria-label="Suggestions from the manager">{}</ul>'.format("".join(
        '<li><button type="button" class="suggest-item" data-suggest="{0}">{0}</button></li>'.format(e(t)) for t in items))


# The Dashboard's two SVG filters. #ow-pull bends the sent text as it is pulled into the black hole: smooth noise
# displaces it and a blur softens it, app.js raising both (data-pull-bend, data-pull-blur) as the text nears the hole.
# #ow-lens is the prompt's liquid glass backdrop: a light blur, then the rings behind are displaced by a map of the
# box's rounded bezel (app.js lensMap draws it for the box's size into data-lens-map), then a little more colour.
FX_DEFS = """<svg class="fx-defs" aria-hidden="true" focusable="false"><defs>
<filter id="ow-pull" x="-40%" y="-80%" width="180%" height="260%" color-interpolation-filters="sRGB">
<feTurbulence type="fractalNoise" baseFrequency="0.006 0.022" numOctaves="1" seed="7" result="noise"/>
<feDisplacementMap in="SourceGraphic" in2="noise" scale="0" xChannelSelector="R" yChannelSelector="G" result="bent" data-pull-bend/>
<feGaussianBlur in="bent" stdDeviation="0" data-pull-blur/></filter>
<filter id="ow-lens" x="0" y="0" width="1" height="1" filterUnits="userSpaceOnUse" primitiveUnits="userSpaceOnUse" color-interpolation-filters="sRGB" data-lens>
<feGaussianBlur in="SourceGraphic" stdDeviation="1.5" result="soft"/>
<feImage x="0" y="0" width="1" height="1" preserveAspectRatio="none" result="map" data-lens-map/>
<feDisplacementMap in="soft" in2="map" scale="0" xChannelSelector="R" yChannelSelector="G" result="bent" data-lens-bend/>
<feColorMatrix in="bent" type="saturate" values="1.5"/></filter>
</defs></svg>"""


# shown under the prompt only while tickets are on in Settings; never pre-checked
ANSWER_CLIP = 160


def answer_button(task_back, ref, question, label="Answer"):
    """Opens the task's Write to the manager dialog for one question: the line goes to answers.md with re: <ref> and
    the text starts with "re: <the question's first words>". Without JavaScript the link opens the dialog in place."""
    pre = reply_prefix(question)
    return '<a class="btn btn-primary btn-sm answer-btn" href="{}?{}#compose" data-compose-open data-ref="{}" data-re="{}">' \
           '{}</a>'.format(e(task_back), e(urlencode({"compose": "1", "ref": ref, "re": pre})), e(ref), e(pre), e(label))


def reply_prefix(question, words=8):
    """ "re: <the question's first words>…:" in front of an answer, so the manager sees which question it answers."""
    w = data.strip_shas(question or "").replace("\n", " ").split()
    return "re: {}{}:".format(" ".join(w[:words]), "…" if len(w) > words else "") if w else ""


def clip(text, n=ANSWER_CLIP):
    text = " ".join((text or "").split())
    return text[:n] + ("…" if len(text) > n else "")


def expand_auto(key):
    """Attributes of a clamped text that opens on click, Enter or Space to show all of it; app.js makes it focusable
    (tabindex, aria-expanded) only when the text is really cut, so a short one stays plain. key: what keeps it open
    across the live refresh."""
    return ' data-expand="x{}" data-expand-auto'.format(hashlib.sha1(key.encode()).hexdigest()[:12])


def need_by(n):
    """Who asked and when, after the need's kind: "from ow-x 14:44", "asked by the manager 10:05", "since 14:20"."""
    t = '<span class="num">{}</span>'.format(e(n["time"])) if n.get("time") else ""
    if n["kind"] == "question" and n.get("worker"):
        who = "from " + e(n["worker"])
    elif n["kind"] == "question" and n.get("item") == "info":
        who = "from the manager"  # nobody asked anything
    elif n["kind"] == "question":
        who = "asked by the manager"
    elif n["kind"] == "waiting":
        who = e(n.get("worker") or "the worker") + " since" if t else ""
    else:
        return ""
    return '<span class="need-by">{}</span>'.format(" ".join(x for x in (who, t) if x)) if who or t else ""


def need_item(n, back="/", show_task=True, compose=False):
    """One thing that waits for the owner, with its answer in place. compose=True (the task page): a worker's question
    answers through the task's Write to the manager dialog instead of the inline form."""
    a = n.get("answer")
    by = n.get("answered_by")
    pr = (" " + pr_chip(n["pr"])) if n.get("pr") else ""
    task = '<a class="need-task" href="{}">{}</a>'.format(e(task_href(n["task"])), e(n["task"])) if show_task else ""
    word = "{} {}".format(NEED_WORD[n["kind"]], n["n"]) if n["kind"] == "question" and n.get("n") else NEED_WORD[n["kind"]]
    head = '<p class="need-head"><span class="need-kind k-{k}">{w}</span>{task}{pr}{by}</p>'.format(
        k=n["kind"], w=e(word), task=task, pr=pr, by=need_by(n))
    text = '<p class="need-text"{}>{}</p>'.format(expand_auto("need " + (n.get("key") or n["ref"]) + " " + n["task"]),
                                               mdrender.inline(data.strip_shas(n["text"]))) if n.get("text") else ""
    status = ""
    if by and by.get("source") != "answers":
        status = '<p class="need-status is-taken">{} · “{}”</p>'.format(e(data.answer_words(by)), e(clip(by["text"])))
    elif a and a["pending"] and n.get("worker"):
        status = '<p class="need-status">answer sent <span class="num">{}</span>, waiting for the manager · “{}”</p>'.format(
            e(a["time"]), e(clip(a["text"])))
    elif a and a["pending"]:
        status = '<p class="need-status">sent <span class="num">{}</span> · “{}”</p>'.format(e(a["time"]), e(a["text"]))
    elif a:
        status = '<p class="need-status is-taken">taken · “{}”</p>'.format(e(a["text"]))
    form = ""
    if by and by.get("source") != "answers":
        form = ""
    elif n.get("worker") and n["open"] and compose:
        form = '<p class="need-act">{}</p>'.format(answer_button(back, n["ref"], n.get("text", "")))
    elif n["kind"] == "waiting" and not n.get("worker"):
        form = ""
    elif n["kind"] == "waiting":
        form = answer_form(n, a, back) if n["open"] else ""
    elif not a or a["pending"]:
        form = answer_form(n, a, back)
    return '<li class="need{}">{}{}{}{}</li>'.format("" if n["open"] else " is-done", head, text, status, form)


def answer_form(n, a, back):
    """Write or change an answer or approval; posts to answers.md. A pending line is edited in place."""
    old = hidden(old=a["line"]) if a and a["pending"] else ""
    ident = hidden(task=n["task"], ref=n["ref"], back=back) + old
    fid = "a" + str(abs(hash(n["ref"] + n["task"])) % 10 ** 8)
    withdraw = '<button type="submit" class="btn btn-quiet btn-sm quiet-danger" formaction="/answers/withdraw" ' \
               'formnovalidate>Withdraw</button>' if a and a["pending"] else ""
    if n["kind"] == "approval":
        draft = a["text"].split(":", 1)[1].strip() if a and ":" in a["text"] else ""
        draft = n.get("keep") or draft
        return """<form method="post" action="/answers/save" class="answer-form">{ident}{kind}
<label class="sr-only" for="{fid}">Note</label><input id="{fid}" name="note" autocomplete="off" spellcheck="false" autocorrect="off" autocapitalize="off" placeholder="Note" value="{draft}">
<button type="submit" class="btn btn-primary btn-sm" name="verdict" value="approve">Approve</button>
<button type="submit" class="btn btn-glass btn-sm" name="verdict" value="reject">Reject</button>{withdraw}</form>""".format(
            ident=ident, kind=hidden(kind="approval"), fid=fid, draft=e(draft), withdraw=withdraw)
    draft = n.get("keep") or (a["text"] if a else "")
    return """<form method="post" action="/answers/save" class="answer-form">{ident}{kind}
<label class="sr-only" for="{fid}">Answer</label><textarea id="{fid}" name="text" rows="1" required autocomplete="off" spellcheck="false" autocorrect="off" autocapitalize="off" placeholder="Answer">{draft}</textarea>
<button type="submit" class="btn btn-primary btn-sm">{label}</button>{withdraw}
<button type="submit" class="btn btn-quiet btn-sm" formaction="/decisions/add" title="Record in decisions.md">Decision</button></form>""".format(
        ident=ident + hidden(project=n["task"], queue_time=n.get("queue_time", "")), kind=hidden(kind="answer"),
        fid=fid, draft=e(draft), withdraw=withdraw, label="Update" if a else "Send")


# ---------------------------------------------------------------- tasks

SET_WORD = {"done24": "Done in the last 24 h", "prs": "With an open PR", "digests": "Digests"}  # the pills' sets (server.TASK_SETS)


def tasks_href(f="all", term="", page=1):
    params = {k: v for k, v in (("f", "" if f == "all" else f), ("q", term)) if v}
    if page > 1:
        params["page"] = page
    return "/tasks" + ("?" + urlencode(params) if params else "")


def tasks_view(ctx):
    """Every task and the sessions that never had one, open and finished, one block per day, 100 per page: a search
    box over names, goals, PR numbers and journals, and state tabs."""
    f, term, counts = ctx["filter"], ctx["term"], ctx["counts"]
    tabs = [("all", "All", ctx["total"])] + [(k, data.STATE_WORD[k].capitalize(), counts[k]) for k in data.STATE_ORDER]
    if f in SET_WORD and f != "digests":  # a pill's set (done in 24 h, open PRs) shows as its own tab while it is the filter
        tabs.append((f, SET_WORD[f], counts.get(f, 0)))
    if counts.get("digests"):  # the Daily digests: their own tab, never counted as tasks
        tabs.append(("digests", "Digests", counts["digests"]))
    nav = "".join('<a href="{}"{}>{} <span class="num">{}</span></a>'.format(
        e(tasks_href(k, term)), ' aria-current="true"' if k == f else "", e(label), n) for k, label, n in tabs)
    search = """<form class="hsearch glass tsearch" method="get" action="/tasks" role="search">{icon}{f}
<label class="sr-only" for="hq">Search tasks</label><input id="hq" type="search" name="q" value="{q}" placeholder="Search names, goals, PR numbers, journals" autocomplete="off" data-hotkey="/"></form>""".format(
        icon=ICON["search"], f=hidden(f=f) if f != "all" else "", q=e(term))
    blocks = "".join('<section class="day" aria-label="{0}"><h2 class="day-h">{0}<span class="count num">{1}</span></h2>'
                     '<div class="glass card"><ul class="tlist{3}">{2}</ul></div></section>'.format(
                         e(label), len(items), "".join(task_row(ctx, x) for x in items), "")
                     for label, items in ctx["blocks"])
    if not blocks:
        blocks = '<div class="glass card">{}</div>'.format(empty("No tasks" + (" match" if term else " here")))
    return """<div class="page"><header class="page-head"><h1>Tasks</h1><span class="num faint">{total}</span></header>{search}
{live}{dialog}</div>""".format(total=ctx["total"], search=search, dialog=digest_dialog(), live=live("tasks", '<div class="filter-bar"><nav class="filters" '
                       'aria-label="Filter">{}</nav></div><div class="days">{}</div>{}'.format(
                           nav, blocks, pager(ctx["page"], ctx["pages"], lambda n: tasks_href(f, term, n)))))


def task_row(ctx, x):
    """One line of the Tasks list: a task, a running session without a task, the dev redeploy worker, or a finished one."""
    # a row without a time (a date-only Done row) leaves the time cell empty: its day heading already dates it
    if x["kind"] == "task":
        return task_line(ctx, x["task"], when=x["time"] or "", outcome=x.get("outcome", ""))
    if x["kind"] == "digest":
        return digest_row(x)
    w = x["session"]
    if x["kind"] == "orphan":
        return orphan_line(w, when=x["time"] or "")
    if x["kind"] == "deploy":
        return orphan_line(w, when=x["time"] or "", sub=deploy_sub(w))
    name = w["name"] or w["id"]
    return '<li class="tl-row s-session"><a class="tl-main" href="/task/{}"><span class="tl-time num">{}</span>{}' \
           '<span class="tl-name">{}</span><span class="tl-sub">session, no task</span></a><span class="tl-links"></span>' \
           '<span class="tl-state">done</span></li>'.format(e(name), e(x["time"] or ""), dot("done"), e(name))


def worker_fields(pf, repos):
    """Worker name, repository, model and prompt for Launch / Launch again."""
    model = pf.get("model") or MODELS[0][0]
    opts = "".join('<option value="{}"{}>{}</option>'.format(
        e(r["path"]), " selected" if r["path"] == pf.get("repo") or r["name"] == pf.get("repo") else "", e(r["name"]))
        for r in repos)
    offered = list(MODELS) + ([] if model in dict(MODELS) else [(model, model.replace("claude-", ""))])  # a default from Settings
    models = "".join('<label class="seg"><input type="radio" name="model" value="{}"{}><span>{}</span></label>'.format(
        e(m), " checked" if m == model else "", e(label)) for m, label in offered)
    return """<div class="field-row">
<label class="field"><span class="label">Repository</span><select name="repo" data-fill="REPO">{opts}</select></label>
<fieldset class="field"><legend class="label">Model</legend><div class="segmented">{models}</div></fieldset></div>
<details class="more"{open_}><summary>Worker</summary>
<label class="field"><span class="label">Session name</span><input name="worker" pattern="[a-z0-9-]{{1,24}}" maxlength="24" autocomplete="off"
 spellcheck="false" value="{worker}" data-fill="NAME"></label>
<label class="field"><span class="label">Prompt</span><textarea name="prompt" rows="14" spellcheck="false" data-prompt>{prompt}</textarea></label>
</details>""".format(opts=opts, models=models, worker=e(pf.get("worker", "")), prompt=e(pf.get("prompt", "")),
                     open_=" open" if pf.get("prompt_open") else "")


def launch_form(ctx):
    pf = dict(ctx["launch"], prompt_open=True)
    pf["model"] = pf.get("model") or ctx.get("settings", {}).get("worker_model")
    return """<form method="post" action="/task/launch" class="glass card form launch" data-pending="Starting…">{h}
<div class="sec-head"><h2>Launch</h2><a class="btn btn-quiet btn-sm" href="{back}">Cancel</a></div>{fields}
<div class="form-actions"><button type="submit" class="btn btn-primary">Start worker</button></div></form>""".format(
        h=hidden(task=ctx["task"], section=ctx["section"], row=ctx["row"]), back=e(task_href(ctx["task"])),
        fields=worker_fields(pf, ctx["repos"]))


def console(ctx, prompt_to=None):
    """The worker's console: a dark pane that follows the transcript, with tail, search and a message line. Under the
    log, the lines just sent (app.js keeps them there with their state until the transcript shows them; data-sends
    carries the ones the server holds, so a reload mid-send shows them again) and what the session does now; next to the message line, once, a hint that a session reads messages only between tool calls."""
    w = ctx["selected"]
    name = w["name"]
    n, q = ctx.get("n", 200), ctx.get("q", "")
    tails = "".join('<option value="{0}"{1}>{0}</option>'.format(t, " selected" if t == n else "") for t in TAILS)
    stream_url = "/stream?" + urlencode({"w": name, "n": n})
    st = ctx.get("stream") or {}
    prompt = ""
    if w.get("live"):
        back = prompt_to or "/tasks"
        prompt = """<form method="post" action="/session/send" class="term-prompt" data-pending="Sending…" data-term-send>
{h}<label class="term-caret" for="prompt-input">›</label>
<input id="prompt-input" name="text" required autocomplete="off" spellcheck="false" autocorrect="off" autocapitalize="off" placeholder="Message {name}">
<button type="submit" class="btn btn-term btn-sm">Send</button></form>
<p class="term-hint" data-term-hint hidden>A session reads a message between tool calls, so it shows up once its current step ends.
<button type="button" class="term-hint-x" data-term-hint-x aria-label="Dismiss the hint">{x}</button></p>""".format(
            h=hidden(to=name, back=back), name=e(name), x=ICON["x"])
    return """<section class="term-wrap" aria-label="Console of {name}">
<form class="term-tools" method="get" action="">
<span class="term-name">{dot}{name}</span>
<label class="tool"><span class="sr-only">Tail</span><select name="n" data-tail>{tails}</select></label>
<label class="tool tool-search"><span class="sr-only">Search the console</span><input type="search" name="q" value="{q}" placeholder="Search" autocomplete="off" data-search></label>
<label class="tool"><input type="checkbox" checked data-follow><span>Follow</span></label>
<span class="term-live" data-live-state><span class="pulse" aria-hidden="true"></span><span data-last>{last}</span></span>
<noscript><button type="submit" class="btn btn-term btn-sm">Apply</button></noscript></form>
<div class="term-body"><div class="term" id="term" tabindex="0" role="log" aria-live="off" data-stream="{stream}" data-stream-live="{slive}" data-term-name="{name}">{lines}</div>
<button type="button" class="term-top" data-term-top hidden title="Back to the start" aria-label="Back to the start">{up}</button></div>
<div class="term-echoes" data-echoes data-sends="{sends}" aria-live="polite"></div>
<p class="term-activity" data-activity>{activity}</p>
{prompt}</section>""".format(sends=e(json.dumps([{k: s[k] for k in ("id", "text", "clock", "state", "error")}
                                                  for s in ctx.get("sends") or ()])),
        name=e(name), dot=dot(w["status"]), tails=tails, q=e(q), last=e(st.get("last", "")[11:]), slive="1" if w.get("live") else "0",
        stream=e(stream_url), lines=stream_lines(st), up=ICON["up"], prompt=prompt,
        activity=e(data.activity_line(w.get("status"), st.get("events"), st.get("last", ""))))


GLYPH = {"tool": "⏺", "result": "⎿", "said": "●", "user": "›", "msg": "✉"}
# a cross-session message as the receiving session's transcript holds it: an optional header line, the wrapped
# message, then the standard paragraph about peer messages
CROSS_MSG = re.compile(r"^\s*(?:Another Claude session sent a message:\s*)?<cross-session-message\b([^>]*)>\s*(.*?)\s*"
                       r"</cross-session-message>\s*(.*)$", re.S)
PEER_NOTE = "This came from another Claude session"
SENDER_WORD = {"ow-ui-relay": "UI relay"}  # the bridge's relay carries what was typed in this UI


def cross_session(ev):
    """(sender, message, peer paragraph) of a console event that is a cross-session message, else None: a queued
    message (kind msg, tags already stripped by the bridge) or a prompt turn that still carries the wrapper."""
    text = ev.get("text", "")
    if ev.get("kind") == "user":
        m = CROSS_MSG.match(text)
        if not m:
            return None
        who = re.search(r'from-name="([^"]*)"', m.group(1))
        return (who.group(1) if who else "another session"), m.group(2), m.group(3).strip()
    if ev.get("kind") != "msg":
        return None
    body, _, note = text.partition(PEER_NOTE)
    return ev.get("who", ""), body.strip(), (PEER_NOTE + note).strip() if note else ""


def msg_chip(who, body, note, cut=""):
    """One chip, "from UI relay: INBOX test", the message itself always in sight; the standard peer paragraph waits
    behind a click (its open state survives the console poll by key, app.js)."""
    peer = '<details class="msg-peer" data-peer="p{}"><summary>peer message note</summary><span class="msg-peer-text">{}' \
           '</span></details>'.format(hashlib.sha1(note.encode()).hexdigest()[:8], e(note)) if note else ""
    return '<span class="msg-chip"><span class="msg-from">from {}</span>: {}{}</span>{}'.format(
        e(SENDER_WORD.get(who, who)), e(body), cut, peer)


def stream_lines(stream):
    """The console body: one block per transcript event, oldest first; the start prompt is pinned as the first row."""
    if stream.get("error"):
        return '<div class="tl-err">{}</div>'.format(e(data.sentence(stream["error"])))
    evs = stream.get("events") or []
    if not evs:
        return '<div class="tl-empty">no activity yet</div>'
    out = []
    prev_day = ""
    for ev in evs:
        if ev.get("kind") == "gap":
            out.append('<div class="ln ln-day ln-gap">… earlier activity not loaded</div>')
            continue
        ts = ev.get("ts", "")
        day, clock = ts[:10], ts[11:19]
        if day and day != prev_day and prev_day:
            out.append('<div class="ln ln-day">{}</div>'.format(e(day)))
        prev_day = day or prev_day
        kind = ev.get("kind", "said")
        cut = '<span class="cut">…</span>' if ev.get("cut") else ""
        if kind == "tool":
            body = '<span class="tool-name">{}</span>{}'.format(
                e(ev.get("tool", "")), ' <span class="tool-desc">{}</span>'.format(e(ev["desc"])) if ev.get("desc") else "")
            if ev.get("text"):
                body += '<span class="tool-arg">{}{}</span>'.format(e(ev["text"]), cut)
        elif cross_session(ev):
            kind = "msg"
            body = msg_chip(*cross_session(ev), cut=cut)
        elif kind == "said":
            body = mdrender.with_tables(ev.get("text", "")) + cut  # the manager's status tables as tables
        else:
            body = e(ev.get("text", "")) + cut
        err = " is-error" if ev.get("error") else ""
        err += " ln-start" if ev.get("start") else ""
        out.append('<div class="ln ln-{k}{err}"><span class="ts">{clock}</span><span class="gl" aria-hidden="true">{g}</span>'
                   '<span class="tx">{body}</span></div>'.format(k=kind, err=err, clock=e(clock), g=GLYPH.get(kind, "·"),
                                                                 body=body))
    return "".join(out)


def move_button(ident, target, label, cls="btn btn-glass btn-sm"):
    return '<form method="post" action="/projects/move" class="inline">{}{}<button type="submit" class="{}">{}</button></form>'.format(
        ident, hidden(target=target), cls, e(label))


def task_page(ctx):
    p, sect, info, task = ctx["p"], ctx["section"], ctx["info"], ctx["task"]
    back = task_href(task)
    ident = hidden(section=sect, row=ctx["row"], back=back)
    state = info["state"]
    sel = ctx.get("selected")
    worker = info["workers"][0] if info["workers"] else None
    facts = [state_badge(state)]
    queued = info.get("queued")
    for x in (info.get("start", ""), "after " + queued["after"] if queued and queued["after"] else "", data.task_repo(p),
              worker["name"] if worker else ""):
        if x:
            facts.append(e(x))
    facts += row_chips(p)
    meta = run_meta(ctx.get("facts"), len(ctx.get("sessions", [])))
    facts += meta or ([e(ago(worker["started"]))] if worker and worker.get("started") else [])  # "running for" replaces the age
    if sel and sel.get("removed"):
        facts.append("{} {} · removed by the manager".format(e(sel["name"]), e(sel.get("id", ""))).replace("  ", " "))
    # actions: write to the manager, the worker, then the row
    acts = ['<a class="btn btn-glass btn-sm" href="{}?compose=1#compose" data-compose-open>Write to the manager</a>'.format(
        e(back))]
    if worker:
        acts.append(confirm_reveal("Stop", "Stop <b>{}</b>?".format(e(worker["name"])), "/session/stop",
                                   hidden(id=worker["id"], back=back), "Stop"))
        acts.append(copy_button("claude attach " + worker["name"], "Attach"))
    else:
        acts.append('<a class="btn btn-primary btn-sm" href="{}?launch=1">{}</a>'.format(
            e(back), "Launch again" if ctx.get("sessions") or sel else "Launch"))
    if sect == "active":
        acts.append(move_button(ident, "parked", "Park"))
        acts.append(move_button(ident, "done", "Done"))
    elif sect == "parked":
        acts.append(move_button(ident, "active", "Activate"))
        acts.append(move_button(ident, "done", "Done"))
    else:
        acts.append(move_button(ident, "active", "Reopen"))
    # Delete sits with the other buttons, confirmed in place; the journal opens from the facts and
    # the timeline, not from a menu. The "..." menu only exists when the task has other sessions to pick from.
    acts.append(confirm_reveal("Delete", "Delete <b>{}</b> from projects.md?".format(e(task)), "/projects/delete", ident, "Delete"))
    others = [s for s in ctx.get("sessions", []) if not sel or s != sel["name"]]
    pick = "".join('<a href="{}?{}">{}</a>'.format(e(back), urlencode({"w": s}), e(s)) for s in others)
    menu = """<details class="menu"><summary class="icon-btn" aria-label="More">{more}</summary>
<div class="menu-panel glass-float"><p class="menu-h">Sessions</p><div class="menu-links">{pick}</div></div></details>""".format(
        more=ICON["more"], pick=pick) if pick else ""
    head = """<nav class="crumbs">{back_link}</nav>
<header class="task-head"><div><h1 title="{goal}">{name}</h1><p class="facts">{facts}</p></div>
<div class="actions">{acts}{menu}</div>{marker}</header>""".format(name=title_html(task), goal=e(p["goal"]), facts=" · ".join(facts),
                                                              back_link=BACK_TASKS,
                                                              acts="".join(acts), menu=menu, marker=(
        '<span hidden data-live-worker="{}"></span>'.format(e(worker["name"])) if worker else ""))
    needs = [n for n in ctx.get("needs", [])]
    callout = '<section class="callout glass" aria-label="Need you"><ol class="needs">{}</ol></section>'.format(
        "".join(need_item(n, back=back, show_task=False, compose=True) for n in needs)) if needs else ""
    if ctx.get("launch"):
        work = launch_form(ctx)
    elif sel:
        work = console(ctx, prompt_to=back)
    elif queued:
        work = queued_card(queued)
    elif ctx.get("waiting_start"):
        work = '<div class="glass card waiting-start">{}<p><b>Waiting to start</b> · {}</p><p class="faint">The console ' \
               'appears here once the manager launches the worker.</p></div>'.format(dot("starting"), e(ctx["waiting_start"]))
    else:
        work = '<div class="glass card">{}</div>'.format(empty("No worker yet"))
    # under the console, one column: screenshots, then the questions waiting for the owner, then the timeline (the plan
    # is on it: past steps, the one in progress, the ones to come)
    below = '<div class="task-flow">{}{}{}</div>'.format(
        gallery(ctx), live("questions", questions_panel(ctx)), live("timeline", timeline_panel(ctx)))
    # a Done or Parked task leads with what came of it; a live region, so Reopen takes it away without a reload
    return '<div class="page wide">{}{}{}{}{}{}{}</div>'.format(
        live("head", head), composer(task, back, bool(ctx.get("compose")), ctx.get("compose_ref", "-"), ctx.get("compose_re", ""),
                                  ctx.get("compose_err", "")),
        journal_dialog() if ctx.get("journal") else "", live("callout", callout), live("result", result_card(ctx)), work, below)


def queued_card(q):
    """Where the console will be, for a task the manager cannot staff yet: why, and the row or card it waits for
    (a link to that task with its state word, and its ticket)."""
    waits = []
    for w in q.get("waits", []):
        if w["task"]:
            one = '<a href="{}">{}</a> <span class="faint">{}</span>'.format(
                e(task_href(w["task"])), e(w["task"]), e(data.STATE_WORD.get(w["state"], w["state"])))
        else:
            one = e(w["label"]) if not w["key"] else ""
        waits.append(one + (" " + tracker_chip(w["key"]) if w["key"] else ""))
    after = ", ".join(x.strip() for x in waits if x.strip()) or e(q["after"])
    return '<div class="glass card waiting-start queued-card">{}<p><b>Queued</b>{}</p>{}<p class="faint">The manager ' \
           'launches the worker once it can; the console appears here then.</p></div>'.format(
               dot("idle"), " · after " + after if after else "",
               '<p class="queued-why">{}</p>'.format(e(q["why"])) if q["why"] else "")


RESULT_ITEMS = 4  # journal Done bullets on the Result card; the rest stay in the journal


def result_card(ctx):
    """What came of a Done task, above the console: the outcome (the Done row's note, else the journal's newest Done
    bullet), its PRs, what the journal says was done and where it stands, and its known limits (a Known limits
    section, open questions, the row's flags). Built from what is on disk; a task without a journal still gets the
    row's note. "" for any other task (a parked or running one keeps its console first); the journal itself opens
    from the Timeline heading."""
    sect = ctx.get("section")
    if sect != "done":
        return ""
    p, info = ctx["p"], ctx.get("info") or {}
    pr = ctx.get("progress") or {}
    outcome = data.task_outcome(p, sect, pr) or (p.get("goal", "") if sect == "parked" else "")
    items = pr.get("done_items") or []
    if sect != "done" and items:
        items = items[1:]  # the newest one is already the outcome
    limits = list(pr.get("limits") or []) + list(pr.get("questions") or []) + list(p.get("flags") or [])
    when = p.get("date", "")[:16] if sect == "done" else ""
    word = "Done" if sect == "done" else "Parked"
    rows = []
    if outcome:
        rows.append('<p class="res-outcome"{}>{}</p>'.format(expand_auto("result " + ctx.get("task", "")),
                                                         mdrender.inline(data.strip_shas(outcome))))
    if info.get("prs"):
        rows.append('<p class="res-prs">{}</p>'.format(" ".join(pr_chip(x) for x in info["prs"])))

    def block(title, lines, key):
        if not lines:
            return ""
        return '<div class="res-block"><p class="prog-k">{}</p><ul class="res-list">{}</ul></div>'.format(e(title), "".join(
            '<li{}>{}</li>'.format(expand_auto("res {} {} {}".format(key, i, x[:40])), mdrender.inline(data.strip_shas(x)))
            for i, x in enumerate(lines)))
    rows.append(block("Done", items[:RESULT_ITEMS], "done"))
    rows.append(block("State", (pr.get("state") or [])[:3], "state"))
    rows.append(block("Known limits", limits, "limits"))
    if not any(rows):
        rows.append('<p class="faint">Nothing on disk says what came of it yet.</p>')
    return """<section class="glass card result-card" aria-labelledby="res-h"><div class="sec-head"><h2 id="res-h">Result
<span class="res-when faint num">{word}{when}</span></h2></div>{rows}</section>""".format(
        word=word, when=" " + e(when) if when else "", rows="".join(rows))


def row_chips(p):
    """What the projects.md row adds to the header: its grants and flags. Its source (where the task came from) stays
    in projects.md and out of the header."""
    out = ['<span class="chip chip-grant" title="Grant">{}</span>'.format(e(g)) for g in data.task_grants(p)]
    out += ['<span class="chip chip-flag" title="Flag">{}</span>'.format(mdrender.inline(f)) for f in p["flags"]]
    return out


def journal_dialog():
    """The task's journal over the page: the menu's Journal link opens it (app.js fetches the /journal page and shows
    its article here), outside every live region; Escape, a click outside and the close button close it. Without
    JavaScript the link opens the /journal page, which links back to the task."""
    return """<dialog class="compose journal-pop glass-float" id="journal-pop" data-journal aria-labelledby="journal-h">
<header class="compose-head"><div><h2 id="journal-h" data-journal-title>Journal</h2><span class="num faint" data-journal-time></span></div>
<button type="button" class="icon-btn" data-journal-close aria-label="Close">{x}</button></header>
<div class="journal-pop-body" data-journal-body tabindex="0"><p class="faint">Loading…</p></div>
<p class="compose-foot faint"><a href="" data-journal-page>Open as a page</a></p></dialog>""".format(x=ICON["x"])


def composer(task, back, is_open=False, ref="-", prefill="", err=""):
    """Write to the manager: a small dialog the header button opens (app.js), outside every live region so a refresh
    never touches what is being typed. The line lands in answers.md (kind answer, re: -), images ride along. err: a
    refused send, reopened with its text; the reason shows inside the dialog (the page's notice is behind it)."""
    return """<dialog class="compose glass-float" id="compose" data-compose aria-labelledby="compose-h"{open_}>
<header class="compose-head"><h2 id="compose-h">Write to the manager</h2>
<a class="icon-btn" href="{back}" data-compose-close aria-label="Close">{x}</a></header>
<form method="post" action="/answers/save" class="answer-form write-box" data-attach>{h}<label class="sr-only" for="ta">Instruction</label>
<textarea id="ta" name="text" rows="4" required spellcheck="false" autocorrect="off" autocapitalize="off" placeholder="Instruction for this task (paste or drop images here)" data-autogrow>{pre}</textarea>{attach}
<button type="submit" class="btn btn-primary btn-sm">Send</button>{tray}</form>
<p class="compose-foot faint">Goes to answers.md and to the manager at once.</p></dialog>""".format(
        open_=" open" if is_open else "", back=e(back), x=ICON["x"], h=hidden(kind="answer", task=task, ref=ref or "-", back=back, form="compose"),
        pre=e(prefill + " " if prefill else ""),
        attach=attach_controls(), tray=attach_tray(err))


def questions_panel(ctx):
    """The task's open questions for the owner, numbered as on the timeline: one box with a count, one item each with
    its own Answer button; "" when nothing waits for them. Who answered the others, and when, is on the timeline."""
    qs = ctx.get("questions")
    if qs is None:
        pr = ctx.get("progress") or {}
        qs = [{"n": i + 1, "text": q, "answer": None, "ref": "", "worker": "", "at": None}
              for i, q in enumerate(pr.get("questions") or [])]
    back = task_href(ctx["task"]) if ctx.get("task") else ""
    still = [q for q in qs if not q["answer"]]
    if not still:
        return ""
    return '<section class="prog-questions" role="note" aria-label="Open questions"><p class="prog-k">{}</p>' \
           '<ol class="q-list">{}</ol></section>'.format(e(data.open_count_word(len(still))), "".join(question_item(
               q, '<span class="q-act">{}</span>'.format(answer_button(back, q["ref"], q["text"])) if back and q.get("ref") else "")
               for q in still))


def question_item(q, act="", by=""):
    """One numbered question: its number, its text (inline code wraps inside it), who asked and when, then either its
    Answer button (act) or who answered it (by)."""
    bits = ([e(q["worker"])] if q.get("worker") else []) + (
        ['<span class="num">{}</span>'.format(e(q["at"].strftime("%H:%M")))] if q.get("at") else [])
    meta = '<p class="q-meta">asked by {}{}</p>'.format(" ".join(bits), "" if q.get("msg", True) else " in the journal") \
        if bits else ""
    return '<li class="q-item"><span class="q-n num" aria-label="question {n}">{n}</span><div class="q-body">' \
           '<div class="q-text">{text}</div>{meta}{by}</div>{act}</li>'.format(
               n=q["n"], text=mdrender.inline(q["text"]), meta=meta, by=by, act=act)


CHECK_WORD = {"green": "checks pass", "red": "checks fail", "pending": "checks running", "none": ""}


def ci_word(p):
    """The state of an open PR's checks in a few words ("" when gh reported none)."""
    c = p.get("checks") or {}
    if c.get("state") == "red":
        return "{} of {} checks fail".format(c["failed"], c["total"])
    return CHECK_WORD.get(c.get("state", "none"), "")


TL_ICON = {
    "start": '<path d="M7 5.5v9l7.5-4.5z"/>',
    "plan": '<path d="M5 6h10M5 10h10M5 14h6"/>',
    "journal": '<path d="M5 15l1-3.5 7-7 2.5 2.5-7 7zM12 5.5l2.5 2.5"/>',
    "question": '<path d="M7.5 7.5a2.5 2.5 0 1 1 3.5 2.3c-.7.3-1 .8-1 1.5v.5"/><circle cx="10" cy="14.6" r=".6"/>',
    "msg-in": '<path d="M3.5 6.5h13v8h-13zM3.5 6.5 10 11l6.5-4.5"/>',
    "msg-out": '<path d="M4 10h11M11 6l4 4-4 4"/>',
    "answer": '<path d="M4 5h12v8H8l-4 3z"/>',
    "answered": '<path d="M4 5h12v8H8l-4 3z"/><path d="M7.5 9l1.8 1.8L12.8 7.3"/>',
    "reply": '<path d="M4 5h12v8H8l-4 3z"/><path d="M7.5 9l1.8 1.8L12.8 7.3"/>',
    "decision": '<path d="M5 10.5 8.5 14 15 6"/>',
    "pr-open": '<circle cx="6" cy="5.5" r="1.5"/><circle cx="6" cy="14.5" r="1.5"/><circle cx="14" cy="14.5" r="1.5"/>'
               '<path d="M6 7v6M14 13V8.5a2 2 0 0 0-2-2H9.5"/>',
    "pr-ready": '<path d="M5 10.5 8.5 14 15 6"/>',
    "pr-merged": '<circle cx="6" cy="5.5" r="1.5"/><circle cx="6" cy="14.5" r="1.5"/><circle cx="14" cy="10" r="1.5"/>'
                 '<path d="M6 7v6M6 7c0 2.5 2 3 6.5 3"/>',
    "pr-closed": '<path d="M6 6l8 8M14 6l-8 8"/>',
    "tracker": '<path d="M4 10l6-6 6 6-6 6z"/>',
    "denied": '<circle cx="10" cy="10" r="6"/><path d="M5.8 14.2l8.4-8.4"/>',
    "parked": '<path d="M8 6v8M12 6v8"/>',
    "done": '<path d="M5 10.5 8.5 14 15 6"/>',
    "taken": '<path d="M4 11.5 6 5h8l2 6.5v3.5H4zM4 11.5h3.5l1 1.5h3l1-1.5H16"/>',
    "report": '<path d="M6 16V4.5M6 5h8l-1.5 3L14 11H6"/>',
    "note": '<circle cx="10" cy="10" r="1.6"/>',
}
TL_CLIP = 90


def tl_time(at, now=None):
    now = now or datetime.datetime.now()
    return at.strftime("%H:%M") if at.date() == now.date() else "{} {}".format(at.day, at.strftime("%b %H:%M"))


def ev_more(ev, extras, now=None):
    """The full text of a timeline row, shown when it is opened; "" when the line already shows everything. A plan
    step always opens: its whole text, then what the journal says about it (extras)."""
    parts = []
    if ev["items"]:
        parts.append('<ol class="ev-items">{}</ol>'.format("".join(
            '<li><time class="num">{}</time><span>{}</span></li>'.format(e(tl_time(x["at"], now)), e(x["detail"]))
            for x in ev["items"])))
    elif ev["kind"] in STEP_KINDS and ev["detail"]:
        parts.append('<p class="ev-full">{}</p>'.format(mdrender.inline(ev["detail"])))
    elif ev["detail"]:
        shown = "" if ev.get("pr") or ev.get("key") else data.strip_shas(ev["detail"]).replace("\n", " ")
        if len(shown) > TL_CLIP or shown != ev["detail"].strip():
            parts.append('<p class="ev-full">{}</p>'.format(e(ev["detail"])))
    parts += ['<p class="ev-extra">{}</p>'.format(e(x)) for x in extras]
    return "".join(parts)


def ev_key(ev, seen):
    """The row's data-expand key, the same on every refresh so an open row stays open: a plan step by its text (it
    keeps the key while it moves from upcoming to now to past), any other row by its kind and time."""
    if ev["kind"] in STEP_KINDS:
        key = "step-" + (data.slug(ev["detail"])[:48] or str(ev.get("n", "")))
    else:
        key = "ev-{}-{}".format(ev["kind"], ev["at"].strftime("%Y%m%d%H%M%S"))
    seen[key] = seen.get(key, 0) + 1
    return key + ("-{}".format(seen[key]) if seen[key] > 1 else "")


STEP_KINDS = ("step", "step-now", "step-next")


def ev_row(ev, seen, when, label, extra="", extras=(), tip="", icon="", cls="", now=None, under="", minor=False):
    """One timeline <li>: icon, time, label, the rest of the line, a line under it (under), and the block it opens.
    minor: not a milestone, hidden in a compact timeline until Show all."""
    more = ev_more(ev, extras, now)
    toggle = ""
    if more:
        key = ev_key(ev, seen)
        toggle = ' tabindex="0" aria-expanded="false" aria-controls="{k}-more" data-expand="{k}"'.format(k=e(key))
        more = '<div class="ev-more" id="{}-more" hidden>{}</div>'.format(e(key), more)
    return '<li class="ev k-{k}{cls}"{minor}{tip}{toggle}><span class="ev-icon" aria-hidden="true">{icon}</span>' \
           '<time class="num">{when}</time><span class="ev-label">{label}</span>{extra}{under}{more}</li>'.format(
               k=e(ev["kind"]), cls=cls, minor=" data-minor" if minor else "", tip=' title="{}"'.format(e(tip[:1500])) if tip else "", toggle=toggle,
               icon=icon or '<svg viewBox="0 0 20 20">{}</svg>'.format(TL_ICON.get(ev["kind"], TL_ICON["note"])),
               when=e(when), label=label, extra=extra, under=under, more=more)


def step_icon(n, done=False):
    """A plan step's mark on the rail: a filled disc with a check once ticked, a ring with its number before."""
    return ICON["check"] if done else '<span class="step-n num">{}</span>'.format(n)


def plan_rows(ctx, seen, now=None):
    """The plan's present and future under the story: the step in progress marked now, with the worker and its
    latest console line under it, then the steps still to come, greyed, in plan order. ([now rows], [upcoming rows])."""
    plan = ctx.get("plan") or {}
    info = ctx.get("info") or {}
    w = info["workers"][0] if info.get("workers") else None
    cur, rows, ahead = plan.get("now"), [], []
    if cur:
        ev = data._ev(now or datetime.datetime.now(), "step-now", cur["text"], cur["text"], n=cur["n"])
        if w:
            last = data.last_line((ctx.get("stream") or {}).get("events")) if (ctx.get("selected") or {}).get("name") == w["name"] else ""
            under = '<p class="ev-under">{} <b>{}</b> {}{}</p>'.format(
                dot(w["status"]), e(w["name"]), e(data.STATE_WORD.get(info.get("state"), "running")),
                ' <span class="ev-last">· {}</span>'.format(e(last)) if last else "")
            when, icon = "now", dot(w["status"])
        else:
            word = "parked here" if ctx.get("section") == "parked" else "no worker running"
            under, when, icon = '<p class="ev-under">{}</p>'.format(e(word)), "next", step_icon(cur["n"])
        rows.append(ev_row(ev, seen, when, mdrender.inline(cur["text"]), extras=["step {} of {}, in progress".format(
            cur["n"], plan.get("total", cur["n"]))], tip=cur["text"], icon=icon, cls=" is-now" if w else "", now=now,
            under=under))
    elif w:
        rows.append('<li class="ev k-now"><span class="ev-icon" aria-hidden="true">{}</span><time class="num">now</time>'
                    '<span class="ev-label">{} {}</span></li>'.format(dot(w["status"]), e(w["name"]),
                                                                       e(data.STATE_WORD.get(info.get("state"), "running"))))
    for i, s in enumerate(plan.get("upcoming") or ()):
        ev = data._ev(now or datetime.datetime.now(), "step-next", s["text"], s["text"], n=s["n"])
        ahead.append(ev_row(ev, seen, "next" if i == 0 and not cur else "", mdrender.inline(s["text"]),
                            extras=["step {} of {}, not started".format(s["n"], plan.get("total", s["n"]))],
                            tip=s["text"], icon=step_icon(s["n"]), now=now))
    if plan.get("after"):  # the manager's next for the task, after the plan's own steps: a hollow mark, no number
        ev = data._ev(now or datetime.datetime.now(), "step-next", plan["after"], plan["after"])
        ahead.append(ev_row(ev, seen, "next" if not cur and not ahead else "", mdrender.inline(plan["after"]),
                            extras=["the manager's next step for this task (ledger)"], tip=plan["after"],
                            icon='<span class="step-n num"></span>', cls=" is-ledger-next", now=now))
    return rows, ahead


def timeline_panel(ctx, now=None):
    """The task's story, oldest at the top and newest at the bottom, with the journal's plan on it: one line per
    event with its time, an icon and a few words; repeated small events fold into one line with a count. Ticked plan
    steps sit at the time the journal gives (else in plan order), the step in progress is marked now with the
    worker's latest activity under it, and the steps to come follow it greyed on a dashed rail; a Done task ends at
    done with nothing ahead. A row with more to say than its line (a step, a clipped text, the folded messages, an
    answer or a decisions.md note) opens on click, Enter or Space (app.js) to show it all, each folded message with
    its own time."""
    evs = ctx.get("timeline") or []
    plan = ctx.get("plan") or {}
    rows, seen = [], {}
    # a Done or Parked task shows only its milestones until Show all (the choice is per browser: html[data-tl-all])
    compact = ctx.get("section") in ("done", "parked")
    minor = 0
    for ev in evs:
        hide = compact and not key_event(ev)
        minor += hide
        if ev["kind"] == "step":
            when = "" if ev.get("no_time") else tl_time(ev["at"], now)
            extras = ["not ticked when the task was done" if ev.get("skipped") else
                      "ticked in the journal" + (" by " + ev["by"] if ev.get("by") else ""),
                      "step {} of {}".format(ev["n"], plan.get("total") or ev["n"])]
            if ev.get("no_time"):
                extras.append("the journal gives no time for it: placed in plan order")
            by = '<span class="ev-detail">{}</span>'.format(e(ev["by"])) if ev.get("by") else ""
            rows.append(ev_row(ev, seen, when, mdrender.inline(ev["detail"]), by, extras, ev["detail"],
                               step_icon(ev["n"], not ev.get("skipped")), " is-skipped" if ev.get("skipped") else "", now,
                               minor=hide))
            continue
        when = tl_time(ev["at"], now) if not ev.get("day_only") else "{} {}".format(ev["at"].day, ev["at"].strftime("%b"))
        if ev["count"] > 1:
            when += "-" + tl_time(ev["end"], now)[-5:]
        if ev.get("pr"):
            word = ci_word(ev["pr"]) if ev["pr"].get("state") == "open" and ev["kind"] == "pr-open" else ""
            extra = '<span class="ev-pr">{}{}</span>'.format(pr_chip(ev["pr"]), '<span class="ci ci-{}">{}</span>'.format(
                e(ev["pr"]["checks"]["state"]), e(word)) if word else "")
        elif ev.get("key"):
            extra = tracker_chip(ev["key"])
        elif ev["detail"]:
            d = data.strip_shas(ev["detail"]).replace("\n", " ")
            extra = '<span class="ev-detail">{}</span>'.format(e(d[:TL_CLIP] + ("…" if len(d) > TL_CLIP else "")))
        else:
            extra = ""
        tip = "\n".join("{} {}".format(tl_time(x["at"], now), x["detail"]) for x in ev["items"]) if ev["items"] \
            else ev["detail"]
        extras = []
        if ev.get("note"):
            extras.append("decisions.md: " + ev["note"])
        if ev.get("answered"):
            extras.append(ev["answered"] + ": " + ev["answer"]["text"])
        if ev.get("reporter"):
            extras.append("reported by " + ev["reporter"] + ("; " + ev["replied"] if ev.get("replied") else ""))
        elif ev.get("replied"):
            extras.append(ev["replied"])
        tip += "".join("\n" + x for x in extras)
        label = e(ev["label"]) + (' <span class="ev-count num">×{}</span>'.format(ev["count"]) if ev["count"] > 1 else "")
        if ev["kind"] == "denied" and ev["detail"] and not ev.get("pr"):
            label += ":"
        if ev.get("answered"):
            label += ' <span class="ev-answered">· {}</span>'.format(e(ev["answered"]))
        elif ev["kind"] == "question" and ev.get("n"):
            label += ' <span class="ev-open">· open</span>'
        rows.append(ev_row(ev, seen, when, label, extra, extras, tip, cls=" is-answered" if ev.get("answered") else "",
                           now=now, minor=hide))
    current, ahead = plan_rows(ctx, seen, now)
    rows += current
    body = '<ol class="timeline">{}</ol>'.format("".join(rows)) if rows else ""
    if ahead:  # shown in the compact view too: what is left is the point of looking
        body += '<ol class="timeline is-ahead" aria-label="Steps to come">{}</ol>'.format("".join(ahead))
    toggle = '<button type="button" class="btn-link tl-all" data-tl-all aria-pressed="false" title="This browser keeps the ' \
             'choice"><span class="tl-few">Show all <span class="num">{}</span></span><span class="tl-fewer">Show fewer' \
             '</span></button>'.format(len(rows) + len(ahead)) if compact and minor else ""
    j = ctx.get("journal")
    # the one journal link on the page: it opens the journal in the dialog over the page (app.js, data-journal-open)
    link = '<a class="details-link" href="/journal?{}" data-journal-open>journal</a>'.format(urlencode({"f": j["name"]})) if j else ""
    total = plan.get("total") or 0
    count = '<span class="count num" title="plan steps done">{} of {}</span>'.format(plan.get("done", 0), total) if total else ""
    bar = '<progress class="plan-bar" value="{}" max="{}" aria-label="Plan progress">{} of {}</progress>'.format(
        plan.get("done", 0), total, plan.get("done", 0), total) if total else ""
    return """<section class="glass card timeline-card{compact}" aria-labelledby="tl-h"><div class="sec-head"><h2 id="tl-h">Timeline{count}</h2>
<span class="sec-tools">{toggle}<span class="faint sec-note">oldest first</span>{link}</span></div>{bar}{body}</section>""".format(
        compact=" is-compact" if compact else "", count=count, toggle=toggle, link=link, bar=bar, body=body or empty("Nothing yet"))


# the milestones a Done or Parked task's compact timeline keeps: ticked plan steps, started, its questions, PR ready,
# merged, parked and done; manager notes, decisions, messages and the rest wait behind Show all
KEY_KINDS = ("start", "question", "pr-ready", "pr-merged", "parked", "done")


def key_event(ev):
    if ev["kind"] == "step":
        return not ev.get("skipped")
    if ev["kind"] == "report":
        return ev.get("label") == "reported started"
    return ev["kind"] in KEY_KINDS


def region_word(rect):
    x, y, w, h = (rect + [0, 0, 0, 0])[:4]
    return "point {},{}".format(x, y) if not w and not h else "{}×{} at {},{}".format(w, h, x, y)


def shot_note(c):
    crop = "/img?" + urlencode({"f": c.get("crop", "")})
    return '<li class="shot-note"><img src="{crop}" alt="commented region" loading="lazy"><span class="shot-note-body">' \
           '<span class="num faint">{at}</span> <span class="k">{to}</span> <span class="faint">{region}</span>' \
           '<span class="shot-note-text">{text}</span></span></li>'.format(
               crop=e(crop), at=e(c.get("at", "")[11:] or c.get("at", "")), to=e("to " + c.get("to", "")),
               region=e(region_word(c.get("rect") or [])), text=e(c.get("text", "")))


def gallery(ctx):
    """The task's screenshots as a strip; a click opens the large view (app.js) where a dragged rectangle or a
    clicked point gets a comment. Outside every live region, so a refresh never closes the open view."""
    shots = ctx.get("gallery") or []
    if not shots:
        return ""
    notes = ctx.get("comments") or {}
    items = []
    for rel in shots:
        url = "/img?" + urlencode({"f": rel})
        name = rel.rsplit("/", 1)[-1]
        mine = [c for c in notes.get(rel, []) if c.get("task") == ctx.get("task")]
        badge = '<span class="shot-count num" title="comments">{}</span>'.format(len(mine)) if mine else ""
        items.append('<li class="shot-item"><button type="button" class="shot" data-shot="{rel}" data-shot-url="{url}" '
                     'aria-label="Open {name}"><img src="{url}" alt="" loading="lazy">{badge}</button>'
                     '<span class="shot-name" title="{rel}">{name}</span><ul class="shot-notes" hidden>{notes}</ul></li>'.format(
                         rel=e(rel), url=e(url), name=e(name), badge=badge, notes="".join(shot_note(c) for c in mine)))
    dialog = """<dialog class="shot-dialog glass-float" data-shot-dialog aria-label="Screenshot">
<header class="shot-head"><span class="shot-title" data-shot-title></span><span class="faint shot-hint">Drag a rectangle or click a point, then comment</span>
{nav}<button type="button" class="icon-btn" data-shot-close aria-label="Close">{x}</button></header>
<div class="shot-stage" data-shot-stage><img data-shot-img alt="Screenshot" draggable="false"><div class="shot-rect" data-shot-rect hidden></div></div>
<form class="shot-form" data-shot-form><label class="sr-only" for="shot-text">Comment</label>
<textarea id="shot-text" name="text" rows="1" required spellcheck="false" autocorrect="off" autocapitalize="off" placeholder="Comment on the selected region" data-autogrow></textarea>
<button type="submit" class="btn btn-primary shot-send">Send</button>
<span class="shot-status faint" data-shot-status role="status"></span></form>
<ul class="shot-notes" data-shot-notes></ul></dialog>""".format(x=ICON["x"], nav="""<span class="shot-nav"><span class="shot-pos num faint" data-shot-pos></span>
<button type="button" class="icon-btn" data-shot-prev aria-label="Previous screenshot" title="Previous (Left arrow)">{}</button>
<button type="button" class="icon-btn" data-shot-next aria-label="Next screenshot" title="Next (Right arrow)">{}</button></span>""".format(
        ICON["prev"], ICON["next"]) if len(shots) > 1 else "")
    return """<section class="sec shots-sec" aria-labelledby="shots-h" data-gallery data-task="{task}">
<div class="sec-head"><h2 id="shots-h">Screenshots<span class="count num">{n}</span></h2></div>
<div class="glass card"><ul class="shots">{items}</ul></div>{dialog}</section>""".format(
        task=e(ctx.get("task", "")), n=len(shots), items="".join(items), dialog=dialog)


RUN_TITLES = {
    "tool calls": "Commands, file reads, edits and searches the worker ran",
    "subagents": "Helper agents the worker started (Agent tool calls)",
}


def run_meta(f, sessions=0):
    """The run facts of the session in the console, read from its transcript, as short items for the task's meta
    line: running for / took, model, tool calls, subagents, when it was last active, sessions."""
    if not f:
        return []
    when = lambda t: t.strftime("%H:%M") if t.date() == datetime.date.today() else t.strftime("%-d %b %H:%M")
    out = []
    if f["duration"] and f["live"]:
        out.append("running for " + e(f["duration"]))
    elif f["duration"]:
        out.append('took {} <span class="faint">{}-{}</span>'.format(e(f["duration"]), e(when(f["start"])), e(when(f["end"]))))
    if f["model"]:
        out.append(e(f["model"]))
    for key, label in (("tool_calls", "tool calls"), ("subagents", "subagents")):
        n = f.get(key)
        if n is not None:
            word = label[:-1] if n == 1 else label
            out.append('<span class="fact-tip" title="{}"><span class="num">{}</span> {}</span>'.format(e(RUN_TITLES[label]), n, word))
    if f["live"] and f["last"]:
        secs = (datetime.datetime.now() - f["last"]).total_seconds()
        out.append("active " + ("just now" if secs < 60 else e(data.duration(secs)) + " ago"))
    if sessions > 1:
        out.append('<span class="num">{}</span> sessions'.format(sessions))
    return out


def session_page(ctx):
    """A live or finished session that has no task row."""
    w = ctx["selected"]
    back = "/task/" + w["name"]
    acts = []
    if w.get("live") and w.get("id"):
        acts.append(confirm_reveal("Stop", "Stop <b>{}</b>?".format(e(w["name"])), "/session/stop",
                                   hidden(id=w["id"], back=back), "Stop"))
        acts.append(copy_button("claude attach " + w["name"], "Attach"))
    elif w.get("id"):
        acts.append(confirm_reveal("Remove", "Remove <b>{}</b>?".format(e(w["name"])), "/session/rm",
                                   hidden(id=w["id"], back="/tasks"), "Remove"))
    if w.get("live"):
        acts.append("""<details class="reveal confirm"><summary class="btn btn-glass btn-sm">Add as task</summary>
<form method="post" action="/task/new" class="confirm-box glass-float">{h}<label class="field"><span class="label">Task name</span>
<input name="name" required autocomplete="off" value="{name}"></label>
<div class="row-gap"><button type="submit" class="btn btn-primary btn-sm">Add</button>
<button type="button" class="btn btn-glass btn-sm" data-close>Cancel</button></div></form></details>""".format(
            h=hidden(worker=w["name"], repo=w.get("repo", ""), back=back),
            name=e((w.get("project") or w["name"]).replace("-", " "))))
    facts = [dot(w["status"]) + ("running" if w.get("live") else "finished"), "no task"]
    if w.get("repo"):
        facts.append(e(w["repo"]))
    return """<div class="page wide"><nav class="crumbs">""" + BACK_TASKS + """</nav>
<header class="task-head"><div><h1>{name}</h1><p class="facts">{facts}</p></div><div class="actions">{acts}</div></header>
{console}</div>""".format(name=e(w["name"]), facts=" · ".join(facts), acts="".join(acts), console=console(ctx, prompt_to=back))


# ---------------------------------------------------------------- history

def pager(page, pages, href):
    """Previous, page numbers, next; href(n) keeps the filters and the search."""
    if pages <= 1:
        return ""
    out = ['<a class="pg" href="{}" rel="prev">Previous</a>'.format(e(href(page - 1))) if page > 1
           else '<span class="pg is-off">Previous</span>']
    for n in data.page_numbers(page, pages):
        if n is None:
            out.append('<span class="pg gap">…</span>')
        elif n == page:
            out.append('<span class="pg" aria-current="page">{}</span>'.format(n))
        else:
            out.append('<a class="pg" href="{}">{}</a>'.format(e(href(n)), n))
    out.append('<a class="pg" href="{}" rel="next">Next</a>'.format(e(href(page + 1))) if page < pages
               else '<span class="pg is-off">Next</span>')
    return '<nav class="pager" aria-label="Pages">{}</nav>'.format("".join(out))


def journal_view(name, text, mtime, error="", task=""):
    """A journal as a page (deep links; the task page shows the same article in its dialog). task: the task it belongs
    to, linked first so the page always leads back."""
    crumbs = '<nav class="crumbs">{}<a href="/tasks">Tasks</a></nav>'.format(
        '<a href="{}" data-back-task>← Back to {}</a> · '.format(e(task_href(task)), e(task)) if task else "")
    if error:
        return '<div class="page narrow">{}{}</div>'.format(crumbs, notice_box(error))
    title = name[:-3] if name.endswith(".md") else name
    body = '<div class="prose">{}</div>'.format(mdrender.render(text)) if name.endswith(".md") else \
        '<pre class="prose-pre">{}</pre>'.format(e(text))
    return """<div class="page">{}
<header class="page-head"><h1>{}</h1><span class="num faint">{}</span></header><article class="glass card">{}</article></div>""".format(
        crumbs, e(title), e(mtime), body)


# ---------------------------------------------------------------- manager

MANAGER_START = "ow manager start"  # bin/overwatch-manager of the skill
MANAGER_ATTACH = "ow manager attach"


def manager_view(ctx):
    """State (green working / green idle / orange waiting / grey not running), last activity from the transcript, what
    waits for the manager and its console. Not running: the command that starts it, to copy."""
    m = ctx.get("manager")
    f = ctx.get("facts") or {}
    cls, word = data.manager_state(m, bool(ctx.get("bridge_error")))
    facts = ['<span class="mgr-state">{}{}</span>'.format(dot(cls), e(word))]
    if m and f.get("model"):
        facts.append(e(data.model_label(f["model"])))
    if m and m.get("startedAt"):
        facts.append("up " + e(data.age_short(m["startedAt"])))
    load = ctx.get("context") if m else None
    if load and load[1]:
        facts.append('<span class="meter{}"><progress max="100" value="{:.0f}">{:.0f}%</progress><span class="num">{:.0f}%</span></span>'.format(
            " is-high" if load[2] >= 70 else "", load[2], load[2], load[2]))
    last = data.clock(f.get("last_at", ""))
    if last:
        facts.append('last active <span class="num">{}</span>'.format(e(last)))
    start = "" if m or ctx.get("bridge_error") else ('<p class="mgr-start">Start it in a terminal: <code>{cmd}</code> {btn}</p>'.format(
        cmd=e(MANAGER_START), btn=copy_button(MANAGER_START, "Copy")))
    waiting = []
    for i in ctx["inbox"]:
        waiting.append(('idea', i["time"], i["text"]))
    for a in ctx["answers"]:
        waiting.append((a["kind"], a["time"], "{}: {}".format(a["task"], a["text"])))
    for r in ctx["tracker"]:
        waiting.append(("tracker", r["time"], r["task"]))
    for x in ctx["queue"]:
        waiting.append(("question", x["time"], "{}: {}".format(x["project"], data.strip_shas(x["text"]))))
    wait_html = section("Waiting", len(waiting), '<ul class="log">{}</ul>'.format("".join(
        '<li class="log-row"><span class="num faint">{}</span><span class="k">{}</span><span class="log-text" title="{}"{}>{}</span></li>'.format(
            e(t), e(k), e(txt), expand_auto("log {} {} {}".format(k, t, txt[:60])), e(txt)) for k, t, txt in waiting))) if waiting else ""
    term = console(ctx, prompt_to="/manager") if m and ctx.get("selected") else ""
    return """<div class="page wide"><nav class="crumbs"><a href="/settings">Settings</a></nav>{head}{wait}{term}</div>""".format(
        head=live("head", '<header class="task-head"><div><h1>Manager</h1><p class="facts">{}</p>{}</div></header>'.format(
            " · ".join(facts), start)), wait=live("waiting", wait_html), term=term)



# ---------------------------------------------------------------- settings



MANAGER_WORDS = {"running in tmux": ("working", "Running"), "live session": ("live", "Running outside tmux"),
                 "booting": ("starting", "Booting"), "stopping": ("waiting", "Stopping"),
                 "degraded": ("done", "Not running"), "not running": ("done", "Not running")}


def manager_line(st, model=""):
    """One line of plain English for the manager state (bin/overwatch-manager status --json); model: the model the
    running manager runs (a Claude id or a label), named when known."""
    tmux = e(st.get("tmux_session") or "overwatch-manager")
    who = e("{} {}".format(st.get("name"), st.get("id")))
    on = " on " + e(data.model_label(model)) if model else ""
    state = st.get("state")
    if state == "running in tmux":
        return "{} runs{} in the tmux session {}.".format(who, on, tmux)
    if state == "live session":
        return "{} runs{} outside tmux; wrap it up and stop it in its own terminal.".format(who, on)
    if state == "booting":
        return "A new manager is starting{} in the tmux session {}; it takes over when it rewrites the ledger.".format(on, tmux)
    if state == "stopping":
        since = st.get("stopping_since")
        at = " at " + time.strftime("%H:%M", time.localtime(since)) if since else ""
        return "Wrap-up sent{}; the tmux session closes once its handoff note is written.".format(at)
    if state == "degraded":
        return "The tmux session {} is left without a live manager; Start replaces it.".format(tmux)
    return "No manager session is running."


# A manager action's form says what the block shows the moment it is confirmed (app.js: the state word, the dot,
# the buttons off, the fast refresh), until the live refresh brings the real state; the bridge answers before the
# command has changed anything, so the page the post returns to still reads the old state.
MANAGER_PENDING = {"starting": "Starting…", "stopping": "Stopping…", "restarting": "Restarting…"}


def optimistic(kind):
    return ' data-optimistic="{}" data-pending="{}"'.format(kind, MANAGER_PENDING[kind])


def manager_buttons(st):
    """Only the actions that make sense in this state: Start when nothing runs (a stale tmux session included), Stop
    (wrap up first) and Force stop for a manager in tmux, Force stop while a wrap-up runs; none while booting or when
    the manager runs outside tmux (it is never stopped from here)."""
    tmux = e(st.get("tmux_session") or "overwatch-manager")
    state = st.get("state")
    out = []
    if state in ("not running", "degraded"):
        out.append(confirm_reveal("Start", "Start the manager in the tmux session <b>{}</b>?{}".format(
            tmux, " The stale tmux session is replaced." if state == "degraded" else ""), "/manager/start",
            hidden(back="/settings"), "Start", cls="btn btn-primary btn-sm", danger=False, attrs=optimistic("starting")))
    if state == "running in tmux":
        out.append(confirm_reveal("Stop", "Wrap up and stop the manager? It gets <b>/overwatch:manage wrapup</b>, writes its "
                                  "handoff note, then the tmux session <b>{}</b> closes.".format(tmux), "/manager/stop",
                                  hidden(back="/settings"), "Wrap up and stop", attrs=optimistic("stopping")))
    if state in ("running in tmux", "stopping"):
        out.append(confirm_reveal("Force stop", "Kill the tmux session <b>{}</b> and the manager now, without waiting "
                                  "for a handoff note?".format(tmux), "/manager/stop", hidden(back="/settings", force="1"),
                                  "Force stop", attrs=optimistic("stopping")))
    return "".join(out)


def restart_needs(settings_, running, launch):
    """What the running manager does not have yet: the saved model (against the model it runs, read from its
    transcript) and compaction (against bin/start.sh's manager-launch.json). [] when all match or nothing is known to
    differ."""
    out = []
    saved = settings_.get("manager_model")
    if running and saved and not data.same_model(saved, running):
        out.append("model {} (runs {})".format(data.model_label(saved), data.model_label(running)))
    if launch:
        tokens = settings_.get("manager_compact_tokens") or 0
        if int(launch.get("compact_tokens") or 0) != tokens:
            out.append("compaction {}".format("{}k tokens".format(tokens // 1000) if tokens else "Claude's default"))
    return out


def manager_restart_row(st, settings_, running, launch=None):
    """"Restart manager to apply", shown whenever a saved value (model, compaction) differs from what the
    running manager started with; the button posts /manager/restart (confirmed in place). A manager outside tmux or
    still booting cannot be restarted from here: the row says what to do instead. "" while nothing differs."""
    if not st or st.get("state") not in ("running in tmux", "live session", "booting"):
        return ""
    diff = restart_needs(settings_, running, launch)
    if not diff:
        return ""
    text = "Saved but not running yet: {}.".format(e("; ".join(diff)))
    tmux = e(st.get("tmux_session") or "overwatch-manager")
    state = st.get("state")
    if state == "running in tmux":
        ctl = confirm_reveal("Restart manager to apply", "Restart the manager? It gets <b>/overwatch:manage wrapup</b> and writes "
                             "its handoff note, the tmux session <b>{}</b> closes, then a new manager starts with the saved "
                             "settings.".format(tmux), "/manager/restart", hidden(back="/settings"), "Wrap up and restart",
                             cls="btn btn-primary btn-sm", danger=False, attrs=optimistic("restarting"))
    elif state == "live session":
        ctl = '<span class="muted">wrap it up in its own terminal, then Start here</span>'
    else:
        ctl = '<span class="muted">restart it once it has taken over</span>'
    return set_row("manager_restart", "Restart needed", text, ctl, group=True, extra=" data-model-restart")


# the manager's console and queue (/manager), on the State row with the other manager buttons
CONSOLE_BUTTON = '<a class="btn btn-glass btn-sm" href="/manager">Console</a>'


def manager_session_rows(ctx, models=()):
    """The manager session from bin/overwatch-manager status: its state in one line (naming the model it runs), only
    the buttons that state allows (each one confirmed), a Restart needed row when the saved model is not the one it
    runs, one row per stray manager fork with Remove (these rows are the live region: they follow Start, Stop and a
    model change), then the model the next Start uses (a field of the settings form, outside the live region so a
    refresh never swaps it) and the command that attaches a terminal, copy only."""
    st = ctx.get("manager_status")
    running = ctx.get("manager_running_model") or ""
    forks = []
    restart = ""
    if st:
        cls, word = MANAGER_WORDS.get(st.get("state"), ("idle", st.get("state") or "unknown"))
        help_ = manager_line(st, running)
        state = '<span class="mgr-state" data-manager-state="{}">{}{}</span>{}{}'.format(
            e(st.get("state", "")), dot(cls), e(word), manager_buttons(st), CONSOLE_BUTTON)
        restart = manager_restart_row(st, ctx["settings"], running, ctx.get("manager_launch"))
        for f in st.get("strays") or ():
            what = "{} {} ({}{})".format(f.get("name"), f.get("id"), f.get("kind"), ", " + f["state"] if f.get("state") else "")
            if f.get("kind") == "background":
                ctl = confirm_reveal("Remove", "Stop and remove <b>{}</b>? It is a copy of the manager, not a task.".format(
                    e(what)), "/manager/remove-fork", hidden(back="/settings", id=f.get("id")), "Remove")
            else:
                ctl = '<span class="muted">close it in its own terminal</span>'
            forks.append(set_row("manager_fork_" + e(f.get("id") or ""), "Stray fork", "{}: {}.".format(
                e(what), e(f.get("reason") or "a stray copy of the manager")), ctl, group=True))
    else:
        help_ = e(ctx.get("manager_status_error") or "unknown")
        state = '<span class="mgr-state" data-manager-state="unknown">{}Unknown</span>{}'.format(dot("off"), CONSOLE_BUTTON)
    s = dict(settings.defaults(), **ctx["settings"])
    attach = '<code class="mono cmd-box">{}</code>{}'.format(e(MANAGER_ATTACH), copy_button(MANAGER_ATTACH, "Copy"))
    model = model_select("manager_model", s["manager_model"], models or FALLBACK_MODELS, form="settings-form")
    compact = set_select("manager_compact_tokens", s["manager_compact_tokens"], compact_options(), form="settings-form")
    return [live("manager", set_row("manager_state", "State", help_, state, group=True) + restart + "".join(forks)),
            set_row("manager_model", "Model", "Used from the next start.", model),
            set_row("manager_compact_tokens", "Compaction", "Its context is compacted at this size.", compact),
            set_row("manager_attach", "Attach", "In a terminal on this Mac; Ctrl-b d detaches.", attach, group=True)]


def set_row(key, label, help_, control, group=False, extra=""):
    """One setting: label and one line of help on the left, the control and its saved tick on the right."""
    lab = '<span class="set-label" id="s-{0}-l">{1}</span>' if group else '<label class="set-label" for="s-{0}">{1}</label>'
    return """<div class="set-row" data-set-row="{key}"{extra}><div class="set-text">{lab}<p class="set-help" id="s-{key}-h">{help_}</p></div>
<div class="set-ctl"><span class="set-err" data-set-err role="alert"></span><span class="saved" aria-hidden="true">{tick}</span>{control}</div></div>""".format(
        key=key, lab=lab.format(key, e(label)), help_=help_, control=control, tick=ICON["check"], extra=extra)


def set_switch(key, on, name=True, attrs=""):
    """A real checkbox drawn as a switch; a hidden "false" before it so a form without JavaScript posts the off state."""
    named = '<input type="hidden" name="{0}" value="false">'.format(key) if name else ""
    return '{named}<input type="checkbox" class="switch" role="switch" id="s-{key}"{nm} value="true"{chk} aria-describedby="s-{key}-h"{attrs}>'.format(
        named=named, key=key, nm=' name="{}"'.format(key) if name else "", chk=" checked" if on else "", attrs=attrs)


def set_select(key, value, options, form=""):
    """A select whose arrow is the app's own chevron (the native one is hidden in CSS). form: the id of the form it
    belongs to when it sits outside it (the Manager section)."""
    opts = list(options)
    if value not in [v for v, _ in opts]:
        opts.append((value, str(value)))
    return '<span class="sel"><select id="s-{0}" name="{0}"{3} aria-describedby="s-{0}-h">{1}</select>{2}</span>'.format(key, "".join(
        '<option value="{}"{}>{}</option>'.format(e(str(v)), " selected" if v == value else "", e(t)) for v, t in opts),
        ICON["down"], ' form="{}"'.format(form) if form else "")


def set_text(key, value, placeholder, pattern):
    """A one-line text field; the browser checks the pattern, the server's settings.coerce decides."""
    return '<input type="text" class="set-text-in" id="s-{0}" name="{0}" value="{1}" placeholder="{2}" pattern="{3}" ' \
           'autocomplete="off" spellcheck="false" autocorrect="off" autocapitalize="off" aria-describedby="s-{0}-h">'.format(key, e(value), e(placeholder), e(pattern))


def compact_options():
    return [(n, "{}k tokens".format(n // 1000) if n else "Claude's default") for n in settings.COMPACT_CHOICES]


def model_select(key, value, models, form=""):
    """A model dropdown: the current models by name and version (Opus 5.6) only, never the older ones claude still
    offers; a stored id the list lacks stays selectable. form: the id of the form it belongs to
    when it sits outside it."""
    def opt(m):
        return '<option value="{}"{}>{}</option>'.format(e(m["id"]), " selected" if m["id"] == value else "", e(m["name"]))
    main = [m for m in models if m.get("section") == "main"] or list(models)
    if value not in [m["id"] for m in main]:
        main.append({"id": value, "name": value})
    opts = "".join(opt(m) for m in main)
    return '<span class="sel"><select id="s-{0}" name="{0}"{1} aria-describedby="s-{0}-h">{2}</select>{3}</span>'.format(
        key, ' form="{}"'.format(form) if form else "", opts, ICON["down"])


def set_section(title, rows, note="", sid="", tool=""):
    """A titled card of setting rows; tool: a link at the right end of the heading."""
    sid = sid or slug(title)
    tag = '<span class="set-tag">{}</span>'.format(e(note)) if note else ""
    return '<section class="set-sec" aria-labelledby="set-{0}"><div class="set-head"><h2 class="set-h" id="set-{0}">{1}{2}</h2>{4}</div>' \
           '<div class="glass card set-card">{3}</div></section>'.format(sid, e(title), tag, "".join(rows), tool)


def settings_view(ctx):
    """One column of glass cards; every change saves at once (app.js), a small tick says so. Shared settings live in
    settings.json (the manager reads them); notifications and theme belong to this browser (localStorage). The one live
    region is the Manager block (state line and buttons follow Start and Stop); the settings form stays outside every
    region, so the refresh never swaps a control under the cursor."""
    s = dict(settings.defaults(), **ctx["settings"])  # a key newer than the caller's dict shows its default
    models = ctx.get("models") or list(FALLBACK_MODELS)
    theme = '<div class="segmented" role="radiogroup" aria-labelledby="s-theme-l">{}</div>'.format("".join(
        '<button type="button" class="seg seg-btn" role="radio" aria-checked="false" data-theme-set="{}">{}<span>{}</span></button>'.format(
            k, ICON[k], label) for k, label in THEMES))
    pr_off = "" if s["pull_requests"] else " data-off"
    # one line per setting, only what the user must know
    work = [
        set_row("pull_requests", "Pull requests", "Workers open PRs; off: they only push a branch.",
                set_switch("pull_requests", s["pull_requests"])),
        # while Pull requests is off the row says why it is greyed (the data-off swap is CSS, live with the switch)
        set_row("merge_dev_default", "Merge to dev", '<span class="when-on">The manager merges to dev once CI and review are clean.</span>'
                '<span class="when-off">Needs Pull requests on.</span>',
                set_switch("merge_dev_default", s["merge_dev_default"]), extra=' data-needs="pull_requests"' + pr_off),
    ]
    workers = [
        set_row("worker_model", "Default model", "The manager may pick another per task.", model_select("worker_model", s["worker_model"], models)),
        set_row("max_workers", "Parallel workers", "At most this many at once.",
                set_select("max_workers", s["max_workers"], [(n, str(n)) for n in range(1, 13)])),
        set_row("review_depth", "Review depth", "Light: small tasks get one reviewer instead of the full review.",
                set_select("review_depth", s["review_depth"], [("light", "Light"), ("full", "Full")])),
    ]
    manager = [
        set_row("monitor_minutes", "Check workers every", "Safety-net pass; events from workers and the UI wake the manager at once.",
                '<input type="number" class="set-num" id="s-monitor_minutes" name="monitor_minutes" min="1" max="100" step="1" '
                'value="{}" required aria-describedby="s-monitor_minutes-h"><span class="set-unit">min</span>'.format(e(str(s["monitor_minutes"])))),
        set_row("digest_time", "Daily digest", "Laptop time of the morning pass: digest/YYYY-MM-DD.md, cleanup, settings proposals (needed).",
                '<input type="time" id="s-digest_time" name="digest_time" value="{}" step="60" required aria-describedby="s-digest_time-h">'.format(
                    e(s["digest_time"]))),
        set_row("quiet_hours", "Quiet hours", "No fallback checks in this window, e.g. 22:00-07:00.",
                set_text("quiet_hours", s["quiet_hours"], "22:00-07:00", r"^$|^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$")),
    ]
    notify = [
        set_row("notify", "Notifications", '<span data-bell-note>A banner when something needs you.</span>',
                set_switch("notify", False, name=False, attrs=" data-bell")),
        # on until switched off (ow-sound in localStorage); the tone is the page's own
        set_row("sound", "Sound alert", "A short tone when something needs you.", set_switch("sound", True, name=False, attrs=" data-sound")),
    ]
    look = [set_row("theme", "Theme", "Also the icon in the top right corner.", theme, group=True)]
    keep = [set_row("attachment_days", "Keep images", "Images you send, then deleted.",
                    set_select("attachment_days", s["attachment_days"], [(n, "{} days".format(n)) for n in (7, 14, 30, 60, 90)])),
            set_row("shot_days", "Keep screenshots", "Worker screenshots, then deleted.",
                    set_select("shot_days", s["shot_days"], [(n, "{} days".format(n)) for n in (7, 14, 30, 60, 90)] + [(0, "Forever")])),
            set_row("transcript_days", "Keep transcripts", "Every finished session in the workspace, also your own, then deleted.",
                    set_select("transcript_days", s["transcript_days"], [(n, "{} days".format(n)) for n in (7, 14, 30, 60, 90)] + [(0, "Forever")]))]
    err = notice_box(ctx["settings_error"]) if ctx.get("settings_error") else ""
    # the Manager first (its own forms, so it sits before the settings form, never inside it; its fields name the form);
    # its Console button opens /manager
    return """<div class="page settings"><div class="set-top"><h1>Settings</h1><p class="muted set-sub">Saved as you change them.</p></div>{err}
{m}<form method="post" action="/settings/save" id="settings-form" data-settings><input type="hidden" name="loaded" value="{stamp}">{a}{b}{c}
<noscript><div class="form-actions"><button type="submit" class="btn btn-primary">Save</button></div></noscript></form>
{d}{f}{g}<p class="set-foot muted">Shared settings live in <span class="mono">settings.json</span>; the manager reads them on its next pass. <a href="/preview">Preview item kinds</a>.</p>
<p class="sr-only" role="status" data-settings-status></p></div>""".format(
        err=err, stamp=ctx.get("settings_stamp", ""), a=set_section("Work", work), b=set_section("Workers", workers), c=set_section("Schedule", manager),
        m=set_section("Manager", manager_session_rows(ctx, models), sid="manager-session"),
        d=set_section("Notifications", notify), f=set_section("Appearance", look),
        g=set_section("Storage", keep))


# ---------------------------------------------------------------- /preview: one inert sample of every item kind

PREVIEW_DIGEST = """# Overwatch digest (sample)

## What moved

Two cards closed with live evidence; one PR merged and deployed on dev.

## Dev

Live since 07:14: job 1.4.0, api 2.7.0, ui 3.1.0.
"""


def _inert(html_):
    """No sample posts anything: forms lose method and action, submit buttons become plain buttons."""
    html_ = re.sub(r'<form method="post" action="[^"]*"', '<form data-inert', html_)
    html_ = re.sub(r' formaction="[^"]*"', "", html_)
    return html_.replace('type="submit"', 'type="button"')


def preview_view():
    """GET /preview: from in-code fixtures only (no state read or written), one sample of every kind as the Dashboard
    shows it; every button is inert."""
    base = {"kind": "question", "task": "ui unknown routes render the 404 page APP-464", "project": "ui unknown routes APP-464",
            "time": "15:45", "ago": 12, "blocks": "", "blocks_row": False, "answer": None, "open": True, "recommend": "",
            "done": False, "proposal": False, "item": "", "command": "", "fields": [], "name": "", "details": "",
            "options": [], "keep": ""}

    def item(text, **kw):
        n = dict(base, text=text, say=kw.pop("say", text), **kw)
        n["queue_time"] = data.queue_key(n["time"], n["project"], text)
        n["ref"] = "queue " + n["queue_time"]
        return n
    ctx = {"tasks": {}, "needs": []}
    question = item("Ship the 404 page with the old basket route removed?", options=["Ship it", "Keep the route one more week"],
                    recommend="Ship it", details="ui #2002 is green; APP-464 has the screenshots")
    done = item("Done? APP-464 merged ui #2002 as aaaa1111, live on dev since deploy #30001; PROVED on dev: unknown routes "
                "render the 404 page; gates green: lint, unit, e2e-mock, open follow-up job #2003", done=True,
                options=["Done", "Keep open"])
    sent = dict(question, answer={"pending": True, "time": "15:58", "text": "Ship it", "line": "- sample | status: pending"},
                open=False)
    run = item("run: trust the folder so the worker can start", say="trust the folder so the worker can start", item="run",
               command="cd ~/code/shop-ui && claude")
    secret = item("secret: the dev API key for the probe", say="the dev API key for the probe", item="secret",
                  fields=["user", "password"], name="dev-api")
    info = item("info: PR #12 merged and deployed; see APP-234", say="PR #12 merged and deployed; see APP-234", item="info",
                details="shop-jobs #77 follows")
    p_row = data.parse_row("- job inventory monitor live proof on dev APP-436 | prove it | inbox | #repo shop-jobs #tracker APP-436")
    task = p_row["project"]
    rctx = {"tasks": {task: {"p": p_row}}, "task_info": {task: {"state": "running", "prs": [], "needs": [], "workers": [
        {"name": "ow-job-inventory-moni-2", "started": (time.time() - 5400) * 1000, "status": "working",
         "progress": {"done": 3, "total": 5, "step": "wait for the first hourly tick, re-read, compare"}}]}}}
    digest = {"date": "2026-10-28", "label": "28 Oct 2026"}

    def card(kind, caption, li_kind, body, wash="decisions-wash", sent_=False):
        return '<section class="preview-sample" data-kind="{k}"><h2 class="preview-h">{c}</h2><div class="plain {w}">' \
               '<ol class="decisions"><li class="dec dec-{lk}{s}">{b}</li></ol></div></section>'.format(
                   k=kind, c=e(caption), w=wash, lk=li_kind, s=" is-sent" if sent_ else "", b=body)
    _preview.states = {("shop-ui", 2002): {"state": "merged", "draft": False, "title": "404 page", "url": ""},
                       ("shop-deploy", 30001): {"state": "merged", "draft": False, "title": "deploy", "url": ""},
                       ("shop-jobs", 2003): {"state": "open", "draft": False, "title": "follow-up", "url": ""}}
    try:
        parts = [
            card("question", "Need you · a question with options (recommended marked)", "queue", decision_page(ctx, question)),
            card("done", "Need you · Done?", "queue", decision_page(ctx, done)),
            card("sent", "Need you · sent, waiting for the manager", "queue", decision_page(ctx, sent), sent_=True),
            card("run", "Need you · run a command", "run", decision_page(ctx, run)),
            card("secret", "Need you · a credential", "secret", decision_page(ctx, secret)),
            card("info", "Info", "info", decision_page(ctx, info), wash="info-wash"),
            '<section class="preview-sample" data-kind="digest"><h2 class="preview-h">Daily digest · the Dashboard line</h2>{}</section>'.format(
                digest_card(digest)),
            # opened: the same dialog as on the Dashboard, its sample rendered in place (nothing is fetched)
            '<section class="preview-sample" data-kind="digest-view"><h2 class="preview-h">Daily digest · opened</h2>'
            '<p class="muted">The line above opens it over the page; x or Esc closes it. <a class="digest-open" {}>Open the '
            'sample</a></p>{}</section>'.format(digest_opener(digest), digest_dialog(digest, PREVIEW_DIGEST)),
            '<section class="preview-sample" data-kind="running"><h2 class="preview-h">Running row</h2><div class="plain">'
            '<ul class="tlist quiet">{}</ul></div></section>'.format(task_line(rctx, task, show_state=False)),
        ]
    finally:
        _preview.states = None
    return _inert('<div class="dash preview"><header class="page-head"><h1>Item kinds</h1><span class="faint">samples, '
                  'nothing here is sent</span></header>{}</div>'.format("".join(parts)))
