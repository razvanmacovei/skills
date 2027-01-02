#!/usr/bin/env python3
"""The hooks of the overwatch plugin: overwatch_hook.py session|agent|edit|bash, the hook input on stdin.

session  the working rules (rules/session.md) and the owner's own additions (~/.config/overwatch/session.md)
agent    the house rules for every agent (rules/agent.md)
edit     the "Short list" of the skill that fits the file, once per session or agent and kind of file
bash     stops a rewritten or deleted remote branch, a token typed into a command, and decode-and-run

A hook that cannot do its work stays silent and exits 0: it must never stop the owner. Settings are read from
~/.config/overwatch/config: OW_SESSION_RULES=0 and OW_FILE_RULES=0 switch the texts off,
OW_PROTECTED_BRANCHES=main,master refuses direct pushes, OW_MAIN_OK=repo-a,repo-b excepts repositories.
"""
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.environ.get("OW_CONFIG") or os.path.expanduser("~/.config/overwatch/config")


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return ""


def setting(key):
    if key in os.environ:
        return os.environ[key]
    m = re.search(r"^{}=(.*)$".format(re.escape(key)), read(CONFIG), re.M)
    return m.group(1).strip().strip('"') if m else ""


def answer(event, **fields):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, **fields}}))


def names(key):
    return [x.strip() for x in setting(key).split(",") if x.strip()]


# ---------------------------------------------------------------- texts

def session(_):
    if setting("OW_SESSION_RULES") == "0":
        return
    own = read(os.path.join(os.path.dirname(CONFIG), "session.md")).strip()
    text = read(os.path.join(ROOT, "rules", "session.md")).strip()
    answer("SessionStart", additionalContext=text + ("\n\n## What the owner adds\n\n" + own if own else ""))


def agent(_):
    if setting("OW_SESSION_RULES") == "0":
        return
    answer("SubagentStart", additionalContext=read(os.path.join(ROOT, "rules", "agent.md")).strip())


# the first kind that fits wins: (skill, what the file is, path pattern)
KINDS = (
    ("platform", "a file that builds, deploys or runs something",
     r"(^|/)(Dockerfile[^/]*|[^/]*\.dockerfile|compose[^/]*\.ya?ml|docker-compose[^/]*\.ya?ml|Chart\.yaml|values[^/]*\.ya?ml|kustomization\.ya?ml|Jenkinsfile|\.gitlab-ci\.yml)$"
     r"|\.(tf|tfvars|hcl)$|(^|/)\.github/workflows/[^/]+\.ya?ml$|(^|/)(charts?|helm|k8s|kubernetes|manifests|ansible|terraform|deploy|deployments|infra|flux|argocd)/.*\.(ya?ml|tpl|json|sh)$"),
    ("landing", "a public page", r"(^|/)(marketing|landing|landing-?pages?|website|public-site|www)/.*\.(tsx|jsx|vue|svelte|astro|html|css|scss|mdx?)$|\.astro$"),
    ("ui", "a screen", r"\.(tsx|jsx|vue|svelte|css|scss|sass|less|html)$"),
    ("backend", "backend code", r"\.(go|py|rs|java|kt|rb|php|cs|ex|exs|scala|sql|proto)$|(^|/)(server|api|backend|services?)/.*\.(ts|js|mts|mjs)$"),
)


def kind_of(path):
    path = path.replace(os.sep, "/")
    return next(((skill, what) for skill, what, rx in KINDS if re.search(rx, path, re.I)), None)


def short_list(skill):
    m = re.search(r"^## Short list\s*\n(.*?)(?=^## |\Z)", read(os.path.join(ROOT, "skills", skill, "SKILL.md")), re.M | re.S)
    return m.group(1).strip() if m else ""


def first_time(d, kind):
    """True once per session (or agent) and kind; without a place to remember it, false rather than every time."""
    base = os.environ.get("CLAUDE_PLUGIN_DATA") or os.path.join(tempfile.gettempdir(), "overwatch-{}".format(os.getuid()))
    who = re.sub(r"\W", "", str(d.get("session_id") or "") + str(d.get("agent_id") or ""))
    if not who:
        return False
    try:
        os.makedirs(os.path.join(base, "seen"), mode=0o700, exist_ok=True)
        os.close(os.open(os.path.join(base, "seen", who + "-" + kind), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        return True
    except OSError:
        return False


def edit(d):
    if setting("OW_FILE_RULES") == "0":
        return
    i = d.get("tool_input") or {}
    hit = kind_of(str(i.get("file_path") or i.get("notebook_path") or ""))
    if not hit:
        return
    # a screen has two sides: how it behaves and how it looks
    lists = [(s, short_list(s)) for s in (("ux", "ui") if hit[0] == "ui" else (hit[0],))]
    text = "\n\n".join("From overwatch:{}:\n{}".format(s, t) for s, t in lists if t)
    if text and first_time(d, hit[0]):
        answer("PreToolUse", additionalContext="You are editing {}. The rules no linter finds follow; load the skill they come from for the rest. "
               "The rules of the repository win where they differ.\n\n{}".format(hit[1], text))


# ---------------------------------------------------------------- commands

TOKEN = re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|glpat-[A-Za-z0-9_-]{18,}|sk-(?:ant-|proj-)?[A-Za-z0-9_-]{32,}"
                   r"|xox[abprs]-[A-Za-z0-9-]{20,}|A[KS]IA[0-9A-Z]{16}|[sr]k_live_(?=[A-Za-z]*\d)[A-Za-z0-9]{16,}|whsec_(?=[A-Za-z+/]*\d)[A-Za-z0-9+/]{24,}|sb_secret_(?=[A-Za-z_-]*\d)[A-Za-z0-9_-]{20,}|sbp_[a-f0-9]{40}|npm_[A-Za-z0-9]{36}|dop_v1_[a-f0-9]{64}|hf_[A-Za-z0-9]{30,})\b")
SHELL = r"(?:sudo\s+(?:-\S+\s+)*)?(?:\S*/)?(?:env\s+)?(?:ba|z|da|k)?sh\b"
DECODE = r"base64\s+(?:-\S+\s+)*(?:-d|-D|--decode)\b"
# an interpreter runs what comes in when it gets no program of its own; with -c, -m, -e or a file the text is only data,
# unless that program hands it on
INTERPRETER = (r"(?:\S*/)?(?:python[\d.]*(?:\s+(?:-[XW]\s+\S+|-(?![A-Za-z]*[cm])[A-Za-z]+))*"
               r"|(?:perl|ruby|node)(?:\s+(?:--[\w-]+(?:=\S+)?|-(?![A-Za-z]*[eEp])[A-Za-z]+))*)"
               r"\s*(?:$|[;&|)\n<>]|[\"'`](?=\s*(?:$|[;&|)\n]))|\d>|-(?:\s|$)|/dev/stdin)"
               r"|(?:\S*/)?(?:python[\d.]*|perl|ruby|node)\s(?:'[^']*'|\"[^\"]*\"|[^|;&\n'\"])*?"
               r"(?:'[^']*|\"[^\"]*)(?:\b(?:exec(?:[lv]\w*|Sync|File\w*)?|eval|system|[Pp]open|spawn\w*|subprocess|child_process|runpy|importlib|pty|vm)\b"
               r"|__import__|(?<!re\.)\bcompile\b)"
               r"|(?:\S*/)?(?:perl|ruby)\s(?:'[^']*'|\"[^\"]*\"|[^|;&\n'\"])*?(?:'[^']*(?:`|%x|\bqx\b)|\"[^\"]*(?:\\`|%x|\bqx\b))")
DECODE_RUN = re.compile(r"{0}[^;&\n]*\|\s*(?:{1}|{2})|\beval\b[^;\n]*{0}|(?:ba|z)?sh\s+(?:-\S+\s+)*<\(\s*[^)]*{0}".format(DECODE, SHELL, INTERPRETER))
BREAK = ("&&", "||", ";", "|", "&", "\n", "(", ")", "{", "}", "|&", ";;")
VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--super-prefix", "--config-env"}


WRAPPERS = ("sudo", "env", "command", "exec", "time", "nice", "nohup", "heavy", "timeout", "gtimeout", "caffeinate", "xargs", "if", "elif", "while", "until", "then", "do", "else", "!")


HEREDOC = re.compile(r"<<(-?)[ \t]*(?:'([^'\n]*)'|\"([^\"\n]*)\"|(\\?)([^\s;&|<>()'\"]+))")
RUNS_INPUT = re.compile(r"(?:^|[\s;&|(/])(?:(?:ba|z|da|k)?sh|ssh)(?=\s|$)")
SUBSTITUTION = re.compile(r"\\.|\$\(([^()]*)\)|`([^`]*)`", re.S)
QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"")


def feeds_shell(line, rest):
    """Is the heredoc of this line read by a shell: now, or from the file it writes, which the rest runs?"""
    if RUNS_INPUT.search(re.sub(r">+\s*\S+", "", QUOTED.sub("", line))):
        return True
    named = re.findall(r">+[|&]?\s*([^\s;&|<>()]+)", line) + [w for part in re.findall(r"\btee\s([^;&|<>()\n]*)", line) for w in part.split()]
    files = {os.path.basename(w.strip("\"'")) for w in named if not w.startswith("-")}
    return any(f and re.search(r"(?:(?:^|[\s;&|(/])(?:(?:ba|z|da|k)?sh|source|\.)[ \t]+(?:-\S+[ \t]+)*(?:<[ \t]*)?|(?:^|[\n;&|])[ \t]*)[\"']?(?:[^\s;&|\"']*/)?"
                                 + re.escape(f) + r"(?=[\s\"';&|)]|$)", rest) for f in files)


def plain(text):
    """The shell text without comments and without the bodies of heredocs, which are data. What a shell reads from a
    heredoc stays, and so do the commands inside $( ) and ` ` of a heredoc that is expanded."""
    out, waiting, stack, i, line = [], [], ["("], 0, 0
    glued = -1  # here a word goes on, although a space stands before. A # behind a bracket never counts as a comment:
    #             it may belong to a word, and reading a comment too much is the safe side
    inner, starts = [], []  # what a $( ) between double quotes runs, once more as lines of their own
    while i < len(text):
        c, quoted = text[i], stack[-1] == '"'
        if c == "\\":
            if text[i + 1:i + 2] != "\n" or i == glued or (i and text[i - 1] not in " \t\n;&|"):
                glued = i + 2
            out.append(text[i:i + 2]); i += 2
        elif c == "\n":
            out.append(c); i += 1
            runs = waiting and feeds_shell("".join(out[line:]), text[i:])
            for dash, word, expands in waiting:
                body = []
                while i < len(text):
                    end = text.find("\n", i)
                    row, i = (text[i:], len(text)) if end < 0 else (text[i:end], end + 1)
                    if (row.lstrip("\t") if dash else row) == word:
                        break
                    body.append(row)
                body = "\n".join(body)
                if runs:
                    out.append(plain(body) + "\n")
                elif expands:
                    out.extend("; " + (a or b) + "\n" for a, b in SUBSTITUTION.findall(body) if a or b)
            waiting, line = [], len(out)
        elif quoted and c == '"':
            stack.pop(); out.append(c); i += 1
        elif text.startswith("$((", i) or (not quoted and text.startswith("((", i)):
            end = text.find("))", i)
            end = len(text) if end < 0 else end + 2
            out.append(text[i:end]); i = end
        elif text.startswith("$(", i):
            out.append("$("); i += 2
            starts.append(len(out) if quoted else None)
            stack.append("$(")
        elif quoted:
            out.append(c); i += 1
        elif c == '"':
            stack.append(c); out.append(c); i += 1
        elif c == "'":
            end = i + 1
            if out and out[-1] == "$":  # $'...' knows \\'
                while end < len(text) and text[end] != "'":
                    end += 2 if text[end] == "\\" else 1
                out[-1] = ""
                out.append(shlex.quote(text[i + 1:end]))
            else:
                end = text.find("'", end)
                end = len(text) if end < 0 else end
                out.append(text[i:end + 1])
            i = end + 1
        elif c == "(":
            stack.append(c); out.append(c); i += 1
        elif c == ")":
            if len(stack) > 1 and stack.pop() == "$(":
                start = starts.pop()
                if start is not None:
                    inner.append("".join(out[start:]))
            out.append(c); i += 1
        elif c == "#" and i != glued and (i == 0 or text[i - 1] in " \t\n;&|"):
            end = text.find("\n", i)
            i = len(text) if end < 0 else end
        elif text.startswith("<<<", i):
            out.append("<<<"); i += 3
        elif c == "<" and HEREDOC.match(text, i):
            m = HEREDOC.match(text, i)
            word = next(w for w in (m.group(2), m.group(3), m.group(5)) if w is not None)
            waiting.append((m.group(1), word, m.group(5) is not None and not m.group(4)))
            i = m.end()
        else:
            out.append(c); i += 1
    return "\n".join(["".join(out)] + inner)


def commands(text, depth=0):
    text = plain(text)
    try:
        return simple(text, depth)
    except ValueError:  # a quote stays open: judge the lines one by one
        out = []
        for row in text.replace("\\\n", " ").split("\n"):
            try:
                out += simple(row, depth)
            except ValueError:
                pass
        return out


def no_redirects(words):
    out, skip = [], False
    for w in words:
        if skip:
            skip = False
        elif set(w) <= set("<>&") and set(w) & set("<>"):
            if out and out[-1].isdigit():
                out.pop()
            skip = True
        else:
            out.append(w)
    return out


def simple(text, depth):
    """The simple commands of a shell line as word lists. Quoted text stays one word, so a commit message that talks
    about a push is not one."""
    lex = shlex.shlex(text.replace("\\\n", " "), posix=True, punctuation_chars="();<>|&\n")
    lex.whitespace_split, lex.commenters, lex.whitespace = True, "", " \t\r"
    out, now = [], []
    for w in lex:
        if w in BREAK or set(w) <= set("();|&\n"):
            out.append(now); now = []
        else:
            now.append(w)
    out = [c for c in map(no_redirects, out + [now]) if c]
    # bash -c "...": the text behind it is a line of its own
    for c in list(out):
        shell = next((i for i, w in enumerate(c) if re.fullmatch(r"(ba|z|da|k)?sh", os.path.basename(w))), None)
        if shell is not None and depth < 3:
            flag = next((i for i in range(shell + 1, len(c) - 1) if re.fullmatch(r"-[a-z]*c", c[i])), None)
            if flag is not None:
                out += commands(c[flag + 1], depth + 1)
    return out


def git_push(words):
    """The arguments of a git push, with the folder it runs in ("" = the current one), or None."""
    while words:
        first = os.path.basename(words[0])
        if first in WRAPPERS:
            words = words[1:]
            # their own options, and the number that timeout and nice take
            while words and re.match(r"^(-\S*|\{\}|\d+(\.\d+)?[smhd]?)$", words[0]):
                words = words[1:]
        elif re.match(r"^\w+=", words[0]):
            words = words[1:]
        else:
            break
    if not words or os.path.basename(words[0]) != "git":
        return None
    i, where = 1, ""
    while i < len(words) and words[i].startswith("-"):
        if words[i] == "-C" and i + 1 < len(words):
            where = os.path.join(where, words[i + 1])
        i += 2 if words[i] in VALUE_OPTIONS else 1
    return (words[i + 1:], where) if i < len(words) and words[i] == "push" else None


def branch(cwd):
    try:
        return subprocess.run(["git", "-C", cwd or ".", "branch", "--show-current"], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def repo(cwd):
    try:
        top = subprocess.run(["git", "-C", cwd or ".", "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""
    return os.path.basename(os.path.dirname(top)) if top else ""


def push_problem(args, cwd):
    flags = [a for a in args if a.startswith("-")]
    specs = [a for a in args if not a.startswith("-")][1:]
    short = "".join(f[1:] for f in flags if re.match(r"^-[a-zA-Z]+$", f))
    if any(f.split("=")[0] in ("--force", "--force-with-lease", "--force-if-includes", "--mirror") for f in flags) or "f" in short or any(s.startswith("+") for s in specs):
        return "a pushed branch is not rewritten, others build on it. Merge the base into the branch and push normally, or start a new branch."
    if any(f in ("--delete", "--prune") for f in flags) or "d" in short or any(s.startswith(":") for s in specs):
        return "deleting a branch on the remote is the owner's."
    kept = names("OW_PROTECTED_BRANCHES")
    if kept and repo(cwd) not in names("OW_MAIN_OK"):
        to = [re.sub(r"^refs/heads/", "", s.split(":")[-1]) for s in specs if s != "tag"]
        if "--tags" in flags and not to:
            return ""
        to = [branch(cwd) if t in ("HEAD", "@") else t for t in to] or [branch(cwd)]
        hit = next((t for t in to if t in kept), "")
        if hit:
            return "{} takes changes only through a pull request here. Push a branch of your own. (OW_PROTECTED_BRANCHES and OW_MAIN_OK in {})".format(hit, CONFIG)
    return ""


def bash(d):
    text = str((d.get("tool_input") or {}).get("command") or "")
    why = ""
    if TOKEN.search(text):
        why = "a token stands in this command, where the process list, the history and the transcript keep it. Read it from its file into a variable, or let the tool log in. Tell the owner: it has to be replaced."
    elif "base64" in text and DECODE_RUN.search(plain(text)):
        why = "decoding a text and running it hides what runs. Write the script to a file, read it, then run it."
    elif "push" in text:
        cwd = str(d.get("cwd") or ".")
        for words in commands(text):
            if words[0] == "cd" and len(words) > 1:
                cwd = os.path.join(cwd, os.path.expanduser(words[1]))
            got = git_push(words)
            why = got and push_problem(got[0], os.path.join(cwd, os.path.expanduser(got[1])) if got[1] else cwd)
            if why:
                break
    if why:
        answer("PreToolUse", permissionDecision="deny", permissionDecisionReason="overwatch: " + why + " Do not look for another way to do the same; the owner can run it with ! in front.")


if __name__ == "__main__":
    try:
        {"session": session, "agent": agent, "edit": edit, "bash": bash}[sys.argv[1]](json.load(sys.stdin))
    except Exception as err:  # a broken hook must not stop the work
        sys.stderr.write("overwatch hook: {}\n".format(err))
    sys.exit(0)
