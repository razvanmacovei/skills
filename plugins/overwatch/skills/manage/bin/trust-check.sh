#!/bin/bash
# Is a folder trusted by Claude Code? `claude --bg` refuses an untrusted folder ("Workspace not trusted") after the
# manager already spent a spawn on it, so spawn.sh and pass.sh ask first. Trust is the exact path's entry in
# ~/.claude.json: projects[<abs dir>].hasTrustDialogAccepted; a trusted parent does not count. Read-only.
# Usage: trust-check.sh <dir> [<dir>...]
# Prints one `UNTRUSTED <dir>: run 'claude' once in <dir>` line per untrusted folder (nothing for trusted ones).
# Exit: 0 every folder trusted, 3 at least one is not (or ~/.claude.json is unreadable), 2 usage.
# Env: OW_CLAUDE_JSON (default $HOME/.claude.json; tests).
set -u
[ $# -ge 1 ] || { echo "usage: trust-check.sh <dir> [<dir>...]" >&2; exit 2; }
OW_CLAUDE_JSON="${OW_CLAUDE_JSON:-$HOME/.claude.json}" python3 -I - "$@" <<'PY'
import json, os, sys

try:
    projects = json.load(open(os.environ["OW_CLAUDE_JSON"], encoding="utf-8")).get("projects") or {}
except (OSError, ValueError, AttributeError):
    projects = {}
rc = 0
for d in sys.argv[1:]:
    path = os.path.abspath(os.path.expanduser(d)).rstrip("/") or "/"
    # the key is the path claude was started in; /var vs /private/var style symlinks may differ, so try both
    entries = [projects.get(p) for p in {path, os.path.realpath(path)}]
    if not any(isinstance(e, dict) and e.get("hasTrustDialogAccepted") is True for e in entries):
        print("UNTRUSTED {0}: run 'claude' once in {0}".format(path))
        rc = 3
sys.exit(rc)
PY
