#!/usr/bin/env python3
"""Locked edits of the state files the overwatch UI also writes (inbox.md, answers.md, projects.md, decisions.md,
tracker-requests.md, ...). Called by state-edit.sh and state-append.sh (run it through them, they set the environment).

  statefile.py edit <file> <old> <new>   replace one exact, unique piece of text ("" as new deletes it)
  statefile.py append <file> <line>      append one line: trailing blank lines dropped, the line, one final newline

<file> is a name in $OW_STATE (inbox.md) or a path inside it; it must exist. ledger.md is refused: it has generated
blocks and its own tools (ledger-edit.sh, ledger-set.sh, notify.sh).

The protocol is ledger.py's (its Lock, read and replace_if_unchanged are reused here), with the lock beside the file:
<dir>/.<file name>.lock (inbox.md -> $OW_STATE/.inbox.md.lock). The console (console/app/statefiles.py,
update()) takes the same lock through its bind mount and does the same (mtime, size, inode) check before its atomic
replace, so neither side loses the other's write; keep the two in step. A lock older than 30 s is a crashed writer's
and is taken over.

Environment: OW_STATE, OW_STATE_LOCK_WAIT (seconds to wait for the lock, default 10), OW_TEST_BEFORE_REPLACE (tests
only: a shell command run once between the read and the replace, see ledger.py).
Exit: 0 ok, 2 usage, 3 refused (nothing written), 75 the file kept changing (nothing written).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # run with python3 -I: the script dir is not on the path
import ledger  # noqa: E402  the one lock and compare-and-swap implementation

Refused, RaceLost = ledger.Refused, ledger.RaceLost
ATTEMPTS = 3


def lock_path(path):
    return os.path.join(os.path.dirname(path), "." + os.path.basename(path) + ".lock")


class FileLock(ledger.Lock):
    """ledger.Lock (mkdir, stale reclaim after 30 s, Refused after the wait) on the lock beside one file."""

    def __init__(self, path, wait):
        super().__init__(os.path.dirname(path), wait=wait)
        self.path = lock_path(path)

    def __enter__(self):
        try:
            return super().__enter__()
        except Refused:
            raise Refused("lock {} held for more than {:g} s (the overwatch UI or another script is writing the "
                          "file); nothing written".format(self.path, self.wait))


def resolve(state, name):
    if not state:
        raise Refused("OW_STATE is not set")
    root = os.path.realpath(state)
    path = os.path.realpath(name if os.path.isabs(name) else os.path.join(state, name))
    if os.path.dirname(path) != root and not path.startswith(root + os.sep):
        raise Refused("{} is not inside the state folder {}".format(name, state))
    if os.path.basename(path) == "ledger.md":
        raise Refused("ledger.md has its own tools: ledger-edit.sh, ledger-set.sh, notify.sh")
    if os.path.basename(path).startswith("."):
        raise Refused("{} is a hidden file".format(name))
    if not os.path.isfile(path):
        raise Refused("{} does not exist".format(path))
    return path


def update(path, change):
    """ledger.update with the lock beside the file: read, change(text) -> (new text, result), write under the lock
    with the compare-and-swap; redone on the new text when the file changed. Returns (result, written)."""
    wait = float(os.environ.get("OW_STATE_LOCK_WAIT") or 10)
    for _ in range(ATTEMPTS):
        with FileLock(path, wait):
            text, sig = ledger.read(path)
            new, result = change(text)
            if new == text:
                return result, False
            if ledger.replace_if_unchanged(path, new, sig):
                return result, True
    raise RaceLost("{} kept changing during {} attempts; nothing written".format(path, ATTEMPTS))


def cmd_edit(args):
    if len(args) != 3 or not args[1]:
        raise Refused('usage: state-edit.sh <file> "<old text>" "<new text>"')
    path, old, new = resolve(os.environ.get("OW_STATE", ""), args[0]), args[1], args[2]

    def change(text):
        n = text.count(old)
        if n != 1:
            raise Refused("the old text occurs {} times in {} (it must occur exactly once); nothing written".format(
                n, os.path.basename(path)))
        return text.replace(old, new, 1), None

    _, written = update(path, change)
    print("edited" if written else "no change")
    return 0


def cmd_append(args):
    if len(args) != 2 or not args[1].strip():
        raise Refused('usage: state-append.sh <file> "<line>"')
    path, line = resolve(os.environ.get("OW_STATE", ""), args[0]), args[1]
    if "\n" in line or "\r" in line:
        raise Refused("the line must be one line")

    def change(text):
        lines = text.split("\n")
        # projects.md ends with Done: a new task belongs at the end of Active, or nobody staffs it
        if os.path.basename(path) == "projects.md":
            start = next((i for i, x in enumerate(lines) if x.strip() == "## Active"), None)
            if start is None:
                raise Refused("projects.md has no section ## Active")
            end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
            while end > start + 1 and lines[end - 1].strip() == "":
                end -= 1
            head, tail = lines[:end], lines[end:]
            return "\n".join(head + ([""] if end == start + 1 else []) + [line] + (tail or [""])), line
        while lines and lines[-1].strip() == "":
            lines.pop()
        return "\n".join(lines + [line, ""]), line

    update(path, change)
    print(line)
    return 0


def main(argv):
    cmds = {"edit": cmd_edit, "append": cmd_append}
    if not argv or argv[0] not in cmds:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    try:
        return cmds[argv[0]](argv[1:])
    except Refused as err:
        print("refused: {}".format(err), file=sys.stderr)
        return ledger.EX_REFUSED
    except RaceLost as err:
        print("race: {}".format(err), file=sys.stderr)
        return ledger.EX_RACE


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
