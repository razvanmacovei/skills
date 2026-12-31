#!/usr/bin/env python3
"""The settings.json rules, mirrored from console/app/settings.py SPEC (keep the two in step: the console's
tests/test_settings_addenda.py compares them). Used by settings-set.sh to validate a value before it writes the file.

kind: bool | int (rule = (min, max)) | days (int, empty = 0) | choice (rule = allowed) | time (HH:MM) |
      model (a claude-* id) | tokens (0 or empty = unset, else rule = (min, max)) | window ("" or HH:MM-HH:MM)
"""

import re

MODEL_ID = re.compile(r"^claude-[a-z0-9][a-z0-9.-]{0,60}$")
MODEL_ALIAS = ("opus", "sonnet", "fable")
TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
WINDOW = re.compile(r"^(([01]\d|2[0-3]):[0-5]\d)-(([01]\d|2[0-3]):[0-5]\d)$")
MONITOR_REFUSED = (5,)

SPEC = {
    "pull_requests": (True, "bool", None),
    "merge_dev_default": (False, "bool", None),
    "worker_model": ("claude-opus-5-6", "model", None),
    "manager_model": ("claude-opus-5-6", "model", None),
    "max_workers": (8, "int", (1, 16)),
    "load5_max": (0, "int", (0, 64)),
    "mem_min_gb": (6, "int", (1, 64)),
    "monitor_minutes": (15, "int", (1, 100)),
    "digest_time": ("08:03", "time", None),
    "attachment_days": (30, "int", (1, 365)),
    "shot_days": (30, "days", (0, 365)),
    "transcript_days": (0, "days", (0, 365)),
    "manager_compact_tokens": (0, "tokens", (50000, 900000)),
    "worker_compact_tokens": (0, "tokens", (50000, 900000)),
    "quiet_hours": ("", "window", None),
    "review_depth": ("light", "choice", ("light", "full")),
}

# what a Proposal may change (settings-set.sh --proposal); never grants, merge policy, ticket, PRs or anything prod
PROPOSAL_KEYS = ("worker_model", "monitor_minutes", "quiet_hours", "max_workers",
                 "manager_compact_tokens", "worker_compact_tokens", "review_depth")
TRUE, FALSE = ("true", "on", "yes", "1"), ("false", "off", "no", "0", "")


def coerce(key, value):
    """The stored value for a given value; ValueError when it does not fit the key's rule (as the UI's coerce)."""
    if key not in SPEC:
        raise ValueError("unknown setting " + key)
    _, kind, rule = SPEC[key]
    s = str(value).strip()
    if kind == "bool":
        if isinstance(value, bool):
            return value
        if s.lower() in TRUE or s.lower() in FALSE:
            return s.lower() in TRUE
    elif kind in ("int", "days", "tokens"):
        if isinstance(value, bool):
            raise ValueError(key)
        n = int(s or 0) if kind in ("days", "tokens") else int(s)
        if key == "monitor_minutes" and n in MONITOR_REFUSED:
            raise ValueError(key)
        if kind == "tokens" and n == 0 or rule[0] <= n <= rule[1]:
            return n
    elif kind == "choice":
        if s in rule:
            return s
    elif kind == "time":
        if TIME.match(s):
            return s
    elif kind == "model":
        if MODEL_ID.match(s):
            return s
    elif kind == "window":
        m = WINDOW.match(s)
        if s == "" or m and m.group(1) != m.group(3):
            return s
    raise ValueError(key)
