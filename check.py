#!/usr/bin/env python3
"""The checks of this repository: links, names, sizes and private things. Reads, changes nothing. Exit 1 on a finding."""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.join(ROOT, "plugins", "overwatch")
ONLY_IN_PLUGIN = {"manage", "setup"}
SHORT_LISTS = ("ui", "ux", "landing", "backend", "platform")
found = []


def say(path, what):
    found.append("{}: {}".format(os.path.relpath(path, ROOT), what))


def text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def files():
    for folder, dirs, names in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in (".git", "node_modules", "__pycache__", ".venv") and not os.path.islink(os.path.join(folder, d))]
        for name in names:
            path = os.path.join(folder, name)
            if name != ".git" and not os.path.islink(path):  # in a worktree .git is a file
                yield path


def skill(folder):
    path = os.path.join(folder, "SKILL.md")
    if not os.path.isfile(path):
        return say(folder, "no SKILL.md")
    body, name = text(path), os.path.basename(folder)
    head = re.match(r"---\n(.*?)\n---\n", body, re.S)
    if not head:
        return say(path, "no frontmatter")
    keys = dict(re.findall(r"^([a-z-]+):\s*(.*)$", head.group(1), re.M))
    if keys.get("name") != name:
        say(path, "name is {}, the folder is {}".format(keys.get("name"), name))
    about = keys.get("description", "")
    if not 60 <= len(about) <= 250:
        say(path, "description of {} characters, wanted 60 to 250".format(len(about)))
    # a full list of skills shows only the beginning of each; the ones that are only typed need no trigger
    if keys.get("disable-model-invocation") != "true" and not about.lstrip("\"'").startswith("Use "):
        say(path, "the description has to begin with when to use it")
    if ": " in about and about[0] not in "\"'":
        say(path, "a description with a colon needs quotes")
    if len(body.split()) > 2600:
        say(path, "{} words: move a part into a file beside it".format(len(body.split())))
    if name in SHORT_LISTS:
        rules = re.search(r"^## Short list\s*\n(.*?)(?=^## )", body, re.M | re.S)
        count = len(re.findall(r"^- ", rules.group(1), re.M)) if rules else 0
        if not 5 <= count <= 10:
            say(path, "the short list has {} lines, wanted 5 to 10".format(count))
    return None


skills = sorted(os.listdir(os.path.join(ROOT, "skills")))
skills = [s for s in skills if not s.startswith(".")]
linked = [s for s in os.listdir(os.path.join(PLUGIN, "skills")) if not s.startswith(".")]
readme = text(os.path.join(ROOT, "README.md"))
for s in skills:
    skill(os.path.join(ROOT, "skills", s))
    if os.path.realpath(os.path.join(PLUGIN, "skills", s)) != os.path.join(os.path.realpath(ROOT), "skills", s):
        say(os.path.join(PLUGIN, "skills", s), "is not a link to skills/" + s)
    if "(skills/{}/SKILL.md)".format(s) not in readme:
        say(os.path.join(ROOT, "README.md"), "no row for the skill " + s)
for s in sorted(set(linked) - set(skills)):
    if s in ONLY_IN_PLUGIN:
        skill(os.path.join(PLUGIN, "skills", s))
    else:
        say(os.path.join(PLUGIN, "skills", s), "belongs to no skill")

if os.path.exists(os.path.join(ROOT, "originals")):
    say(os.path.join(ROOT, "originals"), "the work of others does not belong into this repository")
# private words, one per line, live outside the repository
words = [w.strip() for w in text(os.path.expanduser("~/.config/claude-setup-private-words")).splitlines() if w.strip()] \
    if os.path.exists(os.path.expanduser("~/.config/claude-setup-private-words")) else []

market = json.loads(text(os.path.join(ROOT, ".claude-plugin", "marketplace.json")))
if "overwatch@" + market["name"] not in readme:
    say(os.path.join(ROOT, "README.md"), "installs from another marketplace than " + market["name"])

OTHER = re.compile(r"(?<![\w@-])razvanmacovei/(?!skills\b)[\w.-]+")
SECRET = re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{36}|github_pat_\w{40,}|sk-ant-[\w-]{30,}|A[KS]IA[0-9A-Z]{16}|[sr]k_live_(?=[A-Za-z]*\d)[A-Za-z0-9]{16,}|whsec_(?=[A-Za-z+/]*\d)[A-Za-z0-9+/]{24,}|sb_secret_(?=[A-Za-z_-]*\d)[\w-]{20,}|sbp_[a-f0-9]{40}|xox[abprs]-[\w-]{20,})\b|-----BEGIN [A-Z ]*PRIVATE KEY")
HOME = re.compile(r"/(?:Users|home)/(?!you\b|me\b|name\b)[A-Za-z][\w.-]+/")
MAIL = re.compile(r"\b[\w.+-]+@(?!example\.|users\.noreply)[\w-]+\.(?:com|org|net|io|dev|ro)\b")
for path in files():
    if re.search(r"\.(png|jpe?g|mp4|flac|woff2?|ttf|otf|ico|npz|wav)$", path):
        if os.path.getsize(path) > 10_000_000:
            say(path, "larger than 10 MB")
        continue
    try:
        body = text(path)
    except UnicodeDecodeError:
        continue
    legal = re.search(r"(LICENSE|OFL|COPYING)", os.path.basename(path), re.I)
    for rx, what in ((SECRET, "looks like a secret"), (HOME, "a home folder"), (MAIL, "a mail address")):
        hit = rx.search(body)
        if hit and not legal and not (what == "a mail address" and "/tests/" in path):
            say(path, "{}: {}".format(what, hit.group(0)[:40]))
    other = OTHER.search(body)
    if other:
        say(path, "names another repository than razvanmacovei/skills: " + other.group(0))
    for word in words:
        if re.search(r"\b" + re.escape(word) + r"\b", body, re.I):
            say(path, "a private word")
    if path.endswith(".md"):
        for to in re.findall(r"\]\(([^)\s]+)\)", re.sub(r"```.*?```", "", body, flags=re.S)):
            inside = os.path.relpath(path, os.path.join(ROOT, "skills")).split(os.sep)
            home = os.path.join(ROOT, "skills", inside[0])
            target = os.path.normpath(os.path.join(os.path.dirname(path), to.split("#")[0]))
            if not re.match(r"[a-z]+:|#", to) and inside[0] != ".." and not (target + os.sep).startswith(home + os.sep):
                say(path, "a skill has to work alone, this link leaves its folder: " + to)
            if not re.match(r"[a-z]+:|#", to) and not os.path.exists(os.path.join(os.path.dirname(path), to.split("#")[0])):
                say(path, "a link that leads nowhere: " + to)

version = json.loads(text(os.path.join(PLUGIN, ".claude-plugin", "plugin.json")))["version"]
newest = re.search(r"^## (\S+) \(\d{4}-\d\d-\d\d\)$", text(os.path.join(ROOT, "CHANGELOG.md")), re.M)
if not newest or newest.group(1) != version:
    say(os.path.join(ROOT, "CHANGELOG.md"), "the newest entry is {}, the plugin is {}".format(newest.group(1) if newest else "missing", version))

if not words:
    print("check: no list of private words on this machine, so none were looked for")
print("\n".join(found) if found else "check: {} skills, nothing found".format(len(skills)))
sys.exit(bool(found))
