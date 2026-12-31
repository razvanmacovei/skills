"""Read and edit the overwatch state files without disturbing their format.

The manager session reads and rewrites these files too, so every edit is line based: the
file is split on "\n", only the touched lines change, and the result is written back
atomically (temp file in the same directory, then rename). A row is addressed by its section
and its exact current text; if the manager changed it in between, the edit is refused.

Every write (appends too) goes through update(): the same protocol as the skill's bin/ledger.py and
bin/statefile.py (state-edit.sh, state-append.sh), which the manager uses for these files. Keep the three in step:
- a mkdir lock beside the file, <dir>/.<file name>.lock (inbox.md -> .inbox.md.lock), shared with the manager across
  the bind mount (mkdir is atomic there); a lock older than LOCK_STALE seconds is a crashed writer's and is taken over;
- the file's (mtime_ns, size, inode) is read with the text and compared again right before os.replace; a change in
  between (a writer that skipped the lock, or a shell >>) means the edit is redone on the new text, up to ATTEMPTS
  times;
- a lock held longer than LOCK_WAIT seconds, or a file that keeps changing, raises StateBusy and writes nothing.
The UI waits a shorter LOCK_WAIT than ledger.py (10 s): a page post should not hang.
SETTLE: in the container the state folder is a Docker Desktop bind mount (virtiofs), where a write made on the Mac
becomes visible to a stat or read in the container only 5 to 16 ms later. So the UI waits SETTLE
seconds after taking the lock (the manager's write, made just before it released the lock, is then visible) and again
before the final (mtime, size, inode) check (a write that skipped the lock is then seen). The Dockerfile sets
OW_STATE_SETTLE=0.1; run on the Mac (tests, a preview) it is 0, the Mac sees its own writes at once.
"""

import datetime
import json
import os
import re
import tempfile
import threading
import time

PROJECT_SECTIONS = (
    ("active", "## Active"),
    ("parked", "## Parked"),
    ("done", "## Done"),
)
GRANTS = ("merge-dev", "redeploy-dev", "staging")
MODEL_TAGS = ("sonnet", "fable")
DATE_PREFIX = re.compile(r"^\d{4}-\d{2}-\d{2}(?: \d{2}:\d{2})? ")  # a Done row: the date, and the time when the manager wrote it

_lock = threading.Lock()  # settings.json only (the manager never writes it); the state files use update()

LOCK_WAIT, LOCK_STALE, ATTEMPTS = 3.0, 30.0, 3
SETTLE = float(os.environ.get("OW_STATE_SETTLE") or 0)  # 0.1 in the container (Dockerfile); see the module docstring
TEST_BEFORE_REPLACE = None  # tests only: called once with the path between the read and the replace


class StateError(Exception):
    pass


class StateBusy(StateError):
    """Nothing was written because another writer holds the file or keeps changing it; retrying later is fine."""


def today():
    return datetime.date.today().strftime("%Y-%m-%d")


def read_lines(path):
    with open(path, encoding="utf-8") as f:
        return f.read().split("\n")


def lock_path(path):
    return os.path.join(os.path.dirname(path), "." + os.path.basename(path) + ".lock")


class FileLock:
    """The mkdir lock beside a state file; StateBusy after LOCK_WAIT seconds."""

    def __init__(self, path):
        self.path, self.name = lock_path(path), os.path.basename(path)

    def __enter__(self):
        deadline = time.time() + LOCK_WAIT
        while True:
            try:
                os.mkdir(self.path)
                return self
            except FileExistsError:
                try:
                    if time.time() - os.stat(self.path).st_mtime > LOCK_STALE:
                        os.rmdir(self.path)
                        continue
                except FileNotFoundError:
                    continue
                if time.time() > deadline:
                    raise StateBusy("{} is being written by the manager right now (its lock has been held for more "
                                    "than {:.0f} s); nothing was saved, your text is still here, try again in a "
                                    "moment".format(self.name, LOCK_WAIT))
                time.sleep(0.05)

    def __exit__(self, *exc):
        try:
            os.rmdir(self.path)
        except FileNotFoundError:
            pass


def signature(path):
    """(mtime_ns, size, inode) of the file, None when it does not exist."""
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return None
    return st.st_mtime_ns, st.st_size, st.st_ino


def _replace_if_unchanged(path, lines, sig):
    """Write lines to path atomically unless the file changed since sig; False when it changed."""
    global TEST_BEFORE_REPLACE
    hook, TEST_BEFORE_REPLACE = TEST_BEFORE_REPLACE, None
    if hook:
        hook(path)
    try:
        mode = os.stat(path).st_mode & 0o777
    except FileNotFoundError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(prefix="." + os.path.basename(path) + ".", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        os.chmod(tmp, mode)
        time.sleep(SETTLE)
        if signature(path) != sig:
            os.remove(tmp)
            return False
        os.replace(tmp, path)
        return True
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def update(path, change, header=None):
    """Under the file's lock: read its lines (or header.split("\\n") when it is missing and a header is given), let
    change(lines) edit the list in place and return a result, write it back if the file did not change meanwhile.
    Redone on the fresh text when it did; StateBusy after ATTEMPTS changed reads. Returns change's result."""
    for _ in range(ATTEMPTS):
        with FileLock(path):
            time.sleep(SETTLE)
            sig = signature(path)
            if sig is None and header is None:
                raise StateError("{} does not exist".format(os.path.basename(path)))
            lines = read_lines(path) if sig is not None else header.split("\n")
            before = list(lines)
            result = change(lines)
            if lines == before and sig is not None:
                return result
            if _replace_if_unchanged(path, lines, sig):
                return result
    raise StateBusy("{} kept changing while saving (the manager is editing it); nothing was saved, your text is "
                    "still here, try again".format(os.path.basename(path)))


def section_bounds(lines, heading_prefix):
    """(heading index, end index) of the first "## " section whose heading starts with the prefix."""
    for i, line in enumerate(lines):
        if line.startswith(heading_prefix) and line.startswith("## "):
            j = i + 1
            while j < len(lines) and not lines[j].startswith("## "):
                j += 1
            return i, j
    raise StateError("section {!r} not found".format(heading_prefix))


def single_line(value, field, allow_pipe=True):
    value = " ".join(str(value).split())
    if not allow_pipe and "|" in value:
        raise StateError("{} must not contain '|' (it separates the row fields)".format(field))
    return value


# ---------------------------------------------------------------- projects.md

def parse_projects(lines):
    """{section key: {heading, rows}} for the Active, Parked and Done sections."""
    out = {}
    for key, prefix in PROJECT_SECTIONS:
        h, e = section_bounds(lines, prefix)
        out[key] = {"heading": lines[h], "rows": [l for l in lines[h + 1:e] if l.startswith("- ")]}
    return out


def build_tags(repo="", grants=(), model="", blocked="", todo="", extra=""):
    tags = []
    repo = single_line(repo, "repo", allow_pipe=False)
    if repo:
        if " " in repo:
            raise StateError("repo must be a single word")
        tags.append("#repo " + repo)
    for g in grants:
        if g not in GRANTS:
            raise StateError("unknown grant " + g)
        tags.append("#grant " + g)
    if model:
        if model not in MODEL_TAGS:
            raise StateError("model tag must be one of " + ", ".join(MODEL_TAGS))
        tags.append("#model " + model)
    blocked = single_line(blocked, "blocked reason", allow_pipe=False)
    if blocked:
        tags.append("#blocked " + blocked)
    todo = single_line(todo, "todo date", allow_pipe=False)
    if todo:
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", todo):
            raise StateError("todo date must be YYYY-MM-DD")
        tags.append("#todo @" + todo)
    extra = single_line(extra, "extra tags", allow_pipe=False)
    if extra:
        tags.append(extra)
    return " ".join(tags)


def build_row(project, goal, source, tags):
    project = single_line(project, "project", allow_pipe=False)
    goal = single_line(goal, "goal", allow_pipe=False)
    source = single_line(source, "source", allow_pipe=False)
    if not project or not goal:
        raise StateError("project and goal are required")
    return "- {} | {} | {} | {}".format(project, goal, source, tags).rstrip()


def _insert_row(lines, prefix, row, at_top=False):
    h, e = section_bounds(lines, prefix)
    rows = [i for i in range(h + 1, e) if lines[i].startswith("- ")]
    if rows:
        lines.insert(rows[0] if at_top else rows[-1] + 1, row)
        return
    # Empty section: put the row after any prose, with one blank line on each side.
    last = h
    for i in range(h + 1, e):
        if lines[i].strip():
            last = i
    lines[last + 1:last + 1] = ["", row]
    after = last + 3
    if after < len(lines) and lines[after].strip():
        lines.insert(after, "")


def _remove_row(lines, prefix, row):
    h, e = section_bounds(lines, prefix)
    for i in range(h + 1, e):
        if lines[i] == row:
            del lines[i]
            # An emptied section keeps exactly one blank line between its heading and the next.
            rows_left = any(lines[k].startswith("- ") for k in range(h + 1, e - 1))
            if not rows_left:
                k = h + 1
                while k < len(lines) and lines[k].strip() == "" and k + 1 < len(lines) and lines[k + 1].strip() == "":
                    del lines[k]
            return
    raise StateError("that row is no longer in the section (the file changed since the page loaded); reload and retry")


def _prefix(section):
    for key, prefix in PROJECT_SECTIONS:
        if key == section:
            return prefix
    raise StateError("unknown section " + str(section))


def _dated(row):
    body = row[2:]
    return row if DATE_PREFIX.match(body) else "- {} {}".format(today(), body)


def _undated(row):
    body = row[2:]
    return "- " + DATE_PREFIX.sub("", body, count=1) if DATE_PREFIX.match(body) else row


def projects_add(path, section, row):
    def change(lines):
        if section == "done":
            _insert_row(lines, _prefix(section), _dated(row), at_top=True)
        else:
            _insert_row(lines, _prefix(section), row)
    update(path, change)


def projects_move(path, section, row, target):
    """Move a row between sections; returns the row as written (dated into Done, undated out of it)."""
    if section == target:
        raise StateError("the row is already in that section")

    def change(lines):
        _remove_row(lines, _prefix(section), row)
        if target == "done":
            moved = _dated(row)
            _insert_row(lines, _prefix(target), moved, at_top=True)
        else:
            moved = _undated(row) if section == "done" else row
            _insert_row(lines, _prefix(target), moved)
        return moved
    return update(path, change)


def projects_flag(path, section, row, note):
    note = single_line(note, "flag note")
    if not note:
        raise StateError("flag note is empty")

    def change(lines):
        h, e = section_bounds(lines, _prefix(section))
        for i in range(h + 1, e):
            if lines[i] == row:
                lines[i] = "{} (flag: {})".format(row, note)
                return
        raise StateError("that row is no longer in the section (the file changed since the page loaded); reload and retry")
    update(path, change)


def projects_delete(path, section, row):
    update(path, lambda lines: _remove_row(lines, _prefix(section), row))


# ---------------------------------------------------------------- decisions.md

def decisions_append(path, project, text):
    project = single_line(project, "project", allow_pipe=False) or "ALL"
    text = single_line(text, "decision")
    if not text:
        raise StateError("decision text is empty")
    entry = "- {} | {} | {}".format(today(), project, text)

    def change(lines):
        try:
            h, e = section_bounds(lines, "## Answers")
        except StateError:
            while lines and lines[-1].strip() == "":
                lines.pop()
            lines += ["", "## Answers", entry, ""]
        else:
            last = h
            for i in range(h + 1, e):
                if lines[i].strip():
                    last = i
            lines.insert(last + 1, entry)
    update(path, change)
    return entry


# ---------------------------------------------------------------- browsing

BROWSE_DIRS = ("journals", "prompts", "digest", "ledger-archive")


def list_dir(state, kind):
    if kind not in BROWSE_DIRS:
        raise StateError("unknown folder")
    d = os.path.join(state, kind)
    out = []
    for name in os.listdir(d):
        p = os.path.join(d, name)
        if name.startswith(".") or not os.path.isfile(p):
            continue
        st = os.stat(p)
        out.append({"name": name, "size": st.st_size, "mtime_ts": st.st_mtime,
                    "mtime": datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")})
    return sorted(out, key=lambda r: r["mtime_ts"], reverse=True)


def read_browse(state, kind, name):
    if kind not in BROWSE_DIRS or "/" in name or "\\" in name or name.startswith("."):
        raise StateError("bad file name")
    p = os.path.join(state, kind, name)
    if not os.path.isfile(p):
        raise StateError("no such file")
    with open(p, encoding="utf-8", errors="replace") as f:
        return f.read()


def ledger_sections(text):
    """[(title, body)] split on "## " headings; the preamble has title ''."""
    out, title, buf = [], "", []
    for line in text.split("\n"):
        if line.startswith("## "):
            out.append((title, "\n".join(buf)))
            title, buf = line[3:].strip(), []
        else:
            buf.append(line)
    out.append((title, "\n".join(buf)))
    return out


# ---------------------------------------------------------------- answers.md and tracker-requests.md

ANSWERS_HEADER = """# Answers (the owner writes them in the overwatch UI; the manager reads them on every pass)

One line per answer or approval, appended at the end:
`- YYYY-MM-DD HH:MM | <kind> | <task> | <text> | re: <ref> | status: pending`
or, with images: `- YYYY-MM-DD HH:MM | <kind> | <task> | <text> | re: <ref> | attachments: <path>, <path> | status: pending`
- kind: `answer` (a reply to a question), `approval` (text starts with `approve:` or `reject:`) or `comment` (a
  comment on a screenshot region for a task without a live worker; the text names the image and the region)
- task: the task name as in projects.md (or ALL)
- ref: what it answers: `queue HH:MM #<hash>` (one Decision queue item; the hash is the first 6 hex of sha1 of
  `<project>|<text>` of that line, without its trailing `options:` / `details:` fields), `<repo> PR #<n>`,
  `blocked <task>`, `worker <name>` or `-`
- attachments (optional): absolute paths of images under the attachments folder; read them with the Read tool
- While a line ends with `status: pending` the owner may still change or withdraw it in the UI.
- The manager takes a line by appending ` | status: taken HH:MM` (never rewrites the rest); the UI then locks it.

## Lines
"""


KINDS = ("answer", "approval", "comment")


def now_stamp():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def field(value, name):
    """One answers.md field: single line, '|' replaced so the line keeps its shape."""
    value = " ".join(str(value).split()).replace("|", "/")
    return value


def _append_line(path, header, line):
    """Append one line (creating the file from its header when it is missing); the same shape as state-append.sh:
    trailing blank lines dropped, the line, one final newline."""
    def change(lines):
        while lines and lines[-1].strip() == "":
            lines.pop()
        lines += [line, ""]
    update(path, change, header=header)


def answer_line(kind, task, text, ref, stamp=None, attachments=()):
    if kind not in KINDS:
        raise StateError("kind must be answer, approval or comment")
    text, task, ref = field(text, "text"), field(task, "task") or "ALL", field(ref, "ref") or "-"
    if not text:
        raise StateError("the answer is empty")
    if len(text) > 2000:
        raise StateError("the answer is longer than 2000 characters")
    return "- {} | {} | {} | {} | re: {}{} | status: pending".format(stamp or now_stamp(), kind, task, text, ref,
                                                                    attachments_part(attachments))


def answers_add(path, kind, task, text, ref, attachments=()):
    line = answer_line(kind, task, text, ref, attachments=attachments)
    _append_line(path, ANSWERS_HEADER, line)
    return line


def _pending_index(lines, old):
    for i, line in enumerate(lines):
        if line == old:
            if not line.rstrip().endswith("status: pending"):
                break
            return i
    raise StateError("that answer was taken by the manager or changed since the page loaded; reload to see it")


def answers_edit(path, old, kind, task, text, ref):
    """Replace a pending line (addressed by its exact text); keeps its original date and time."""
    stamp = old[2:18] if re.match(r"^- \d{4}-\d{2}-\d{2} \d{2}:\d{2} ", old or "") else None
    new = answer_line(kind, task, text, ref, stamp, attachments_in(old))

    def change(lines):
        lines[_pending_index(lines, old)] = new
    update(path, change)
    return new


def answers_withdraw(path, old):
    def change(lines):
        del lines[_pending_index(lines, old)]
    update(path, change)


INBOX_HEADER = """# Inbox (ideas the owner types in the overwatch UI; the manager turns each into a task)

One line per idea, appended at the end:
`- YYYY-MM-DD HH:MM | <idea text> | status: new`
or with the optional fields, always in this order before the status:
`- YYYY-MM-DD HH:MM | <idea text> | attachments: <path>, <path> | status: new`
- attachments (optional): absolute paths of images under the attachments folder; read them with the Read tool
- While a line ends with `status: new` the owner may still change or withdraw it in the UI.
- The manager closes an idea with one of three statuses, appended:
  ` | status: taken HH:MM, task: <task name>`: the exact projects.md row it became (or "<row> (<note>)"); a task
  text that names no row shows as starting for 30 minutes, then as handled in Done;
  ` | status: declined HH:MM, <why>`: it will not become a task;
  ` | status: answered HH:MM, <text>`: a question answered without a task; an info item until the owner
  closes it, 24 hours at most.

## Lines
"""


def inbox_line(text, stamp=None, attachments=()):
    text = field(text, "idea")
    if not text:
        raise StateError("the idea is empty")
    if len(text) > 4000:
        raise StateError("the idea is longer than 4000 characters")
    return "- {} | {}{} | status: new".format(stamp or now_stamp(), text, attachments_part(attachments))


def inbox_add(path, text, attachments=()):
    line = inbox_line(text, attachments=attachments)
    _append_line(path, INBOX_HEADER, line)
    return line


def _new_index(lines, old, marker, what):
    for i, line in enumerate(lines):
        if line == old and line.rstrip().endswith(marker):
            return i
    raise StateError("that {} was taken by the manager or changed since the page loaded; reload to see it".format(what))


def inbox_edit(path, old, text):
    stamp = old[2:18] if re.match(r"^- \d{4}-\d{2}-\d{2} \d{2}:\d{2} ", old or "") else None
    new = inbox_line(text, stamp, attachments_in(old))

    def change(lines):
        lines[_new_index(lines, old, "status: new", "idea")] = new
    update(path, change)
    return new


def inbox_withdraw(path, old):
    def change(lines):
        del lines[_new_index(lines, old, "status: new", "idea")]
    update(path, change)


def inbox_close(path, old):
    """The owner closed the info item of an answered idea: append ` | status: closed HH:MM` to that exact line (only to a
    line the manager answered; the manager never reads it again: pass.sh lists `status: new` lines only)."""
    def change(lines):
        for i, line in enumerate(lines):
            if line == old and "| status: answered " in line and "| status: closed" not in line:
                lines[i] = line.rstrip() + " | status: closed " + datetime.datetime.now().strftime("%H:%M")
                return
        raise StateError("that answer changed since the page loaded or is closed already; reload to see it")
    update(path, change)


SECRETS_DIR = "secrets"


def secret_save(state, name, values):
    """Write {field: value} to <state>/secrets/<name>.json, folder 0700 and file 0600 (created with that mode, then
    chmod again, so a umask or an existing file cannot widen it); atomic replace. Returns the path relative to the
    state folder. The values are never logged, echoed or read back by the UI."""
    if not re.match(r"^[a-z0-9][a-z0-9-]{0,39}$", name or ""):
        raise StateError("the secret's name is not a slug")
    folder = os.path.join(state, SECRETS_DIR)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    os.chmod(folder, 0o700)
    if os.path.islink(folder) or os.path.realpath(folder) != os.path.join(os.path.realpath(state), SECRETS_DIR):
        raise StateError("the secrets folder is not a plain folder in the state folder")
    target = os.path.join(folder, name + ".json")
    if os.path.islink(target):
        raise StateError("the secret's file is a symlink")
    fd, tmp = tempfile.mkstemp(prefix="." + name + ".", dir=folder)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(values, f, indent=1)
            f.write("\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, target)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    os.chmod(target, 0o600)
    return SECRETS_DIR + "/" + name + ".json"


# ---------------------------------------------------------------- attachments (images and files for the manager)

MAX_ATTACHMENTS = 6
MAX_IMAGE = 10 * 1024 * 1024
MAX_FILE = 25 * 1024 * 1024  # any other file: stored as is, the manager reads it by path
ATTACH_DIR = "attachments"
ATTACH_NAME = re.compile(r"^\d{4}-\d{2}-\d{2}/\d{6}-\d{1,3}\.(?:png|jpg|webp)$")
# a file keeps a cleaned copy of its own name after the upload stamp: HHMMSS-<n>-<name>
FILE_NAME = re.compile(r"^\d{4}-\d{2}-\d{2}/\d{6}-\d{1,3}-[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
ATTACH_FIELD = re.compile(r" \| attachments: ([^|]*?) \| (?:tracker: yes \| )?status: ")
MAGIC = (("png", lambda b: b.startswith(b"\x89PNG\r\n\x1a\n")), ("jpg", lambda b: b.startswith(b"\xff\xd8\xff")),
         ("webp", lambda b: len(b) >= 12 and b[:4] == b"RIFF" and b[8:12] == b"WEBP"))
IMAGE_TYPES = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}


def image_kind(head):
    """png, jpg or webp from the first bytes of a file, "" for anything else (SVG, GIF, HTML, a renamed file)."""
    for kind, test in MAGIC:
        if test(head):
            return kind
    return ""


def attachments_part(paths):
    """The optional line field, " | attachments: a, b", or "" without images."""
    paths = [p for p in paths if p]
    if not paths:
        return ""
    for p in paths:
        if "|" in p or "," in p or not p.strip():
            raise StateError("bad attachment path")
    return " | attachments: " + ", ".join(paths)


def attachments_in(line):
    """The attachment paths of an inbox.md or answers.md line (the field sits before the first status, and before
    the tracker field when the line has one)."""
    m = ATTACH_FIELD.search(line or "")
    return [p.strip() for p in m.group(1).split(",") if p.strip()] if m else []


def safe_file_name(name):
    """A sent file's own name, cleaned for the attachments folder and the inbox line: letters, digits, dot, dash and
    underscore only (anything else becomes a dash), no leading dot, dash or underscore, at most 80 characters; "file" if nothing
    is left."""
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    clean = re.sub(r"[^A-Za-z0-9._-]+", "-", base)
    clean = re.sub(r"-{2,}", "-", clean).lstrip("._-")[:80].rstrip(".-")
    return clean or "file"


def save_attachment(state, body, now=None, file_name=None):
    """Store an upload under attachments/YYYY-MM-DD/. An image (png, jpeg or webp by its magic bytes) is
    HHMMSS-<n>.<ext>; any other file, when the page sent its name (file_name), is HHMMSS-<n>-<cleaned name>, stored as
    is: the UI never reads it, the manager gets its path. Returns the path relative to attachments/. Refuses empty and
    oversized bodies (10 MB for an image, 25 MB for a file) and a non-image without a name."""
    if not body:
        raise StateError("the upload is empty")
    kind = image_kind(body[:16])
    if kind and len(body) > MAX_IMAGE:
        raise StateError("an image may be 10 MB at most")
    if not kind:
        if file_name is None:
            raise StateError("only PNG, JPEG and WebP images are accepted")
        if len(body) > MAX_FILE:
            raise StateError("a file may be 25 MB at most")
    now = now or datetime.datetime.now()
    day = now.strftime("%Y-%m-%d")
    d = os.path.join(state, ATTACH_DIR, day)
    os.makedirs(d, exist_ok=True)
    for n in range(1, 1000):
        if kind:
            name = "{}-{}.{}".format(now.strftime("%H%M%S"), n, kind)
        else:
            name = "{}-{}-{}".format(now.strftime("%H%M%S"), n, safe_file_name(file_name))
        try:
            with open(os.path.join(d, name), "xb") as f:
                f.write(body)
        except FileExistsError:
            continue
        return day + "/" + name
    raise StateError("too many uploads in one second")


def check_attachments(state, names, state_host):
    """Host paths for the attachment names a form posted (relative to attachments/), after checking each one:
    at most MAX_ATTACHMENTS, the upload name pattern, an existing image (by its bytes) or an existing regular file
    (never a link). Never trusts the client's list."""
    names = [n.strip() for n in names if n.strip()]
    if len(names) > MAX_ATTACHMENTS:
        raise StateError("at most {} attachments per message".format(MAX_ATTACHMENTS))
    out = []
    for n in names:
        p = os.path.join(state, ATTACH_DIR, n)
        if ATTACH_NAME.match(n):
            try:
                with open(p, "rb") as f:
                    ok = image_kind(f.read(16))
            except OSError:
                ok = ""
        elif FILE_NAME.match(n):
            ok = os.path.isfile(p) and not os.path.islink(p)
        else:
            raise StateError("bad attachment name")
        if not ok:
            raise StateError("an attachment is missing; attach it again")
        out.append(host_path(state_host, ATTACH_DIR + "/" + n))
    return list(dict.fromkeys(out))


def host_path(state_host, rel):
    """The path the manager reads with its Read tool: under the host state folder, never /state."""
    return state_host.rstrip("/") + "/" + rel
