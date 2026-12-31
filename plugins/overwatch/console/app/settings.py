"""settings.json in the state folder: the switches the UI and the manager both honour.

One plain JSON object with a version field. Reading never writes: a missing file gives the defaults, a value
that is out of range or of the wrong type falls back to its default. Saving changes only the keys it was given,
keeps every key it does not know (the manager may add its own) and replaces the file atomically (temp file in the
same directory, then rename). A file that is not valid JSON is never overwritten: saving refuses until someone
fixes or deletes it, so a hand edit is not lost.
"""

import json
import os
import re
import tempfile

import statefiles as sf

NAME = "settings.json"
VERSION = 1
# a Claude model id as the installed claude names it (the list itself comes from its catalog, through the bridge), so a
# new release is selectable without a change here
MODEL_ID = re.compile(r"^claude-[a-z0-9][a-z0-9.-]{0,60}$")
# any whole minute 1 to 100 (a number field); exactly 5 is the prompt-cache TTL (every pass would re-read the whole
# context uncached), so it is refused
MONITOR_REFUSED = (5,)
TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
WINDOW = re.compile(r"^(([01]\d|2[0-3]):[0-5]\d)-(([01]\d|2[0-3]):[0-5]\d)$")
# the token choices offered for --autocompact; 0 = no flag (Claude's own default)
COMPACT_CHOICES = (0, 100000, 150000, 200000, 300000, 500000, 900000)

# key: (default, kind, rule); kind "bool", "int" (rule = (min, max)), "days" (an int like "int" where empty means 0,
# keep forever), "choice" (rule = allowed), "time" (HH:MM), "model" (a full Claude model id), "tokens" (0 or empty =
# unset, else rule = (min, max)), "window" ("" or HH:MM-HH:MM).
# The skill's bin/settings_spec.py mirrors this table (settings-set.sh validates with it): change both together.
SPEC = {
    "pull_requests": (True, "bool", None),
    "merge_dev_default": (False, "bool", None),
    "worker_model": ("claude-opus-5-6", "model", None),
    "manager_model": ("claude-opus-5-6", "model", None),  # bin/start.sh passes it as --model to the manager
    "max_workers": (8, "int", (1, 16)),
    "load5_max": (0, "int", (0, 64)),  # 0 = the number of cores
    "mem_min_gb": (6, "int", (1, 64)),
    "monitor_minutes": (15, "int", (1, 100)),  # safety net: EVENT pokes from workers and the UI drive the pass
    "digest_time": ("08:03", "time", None),
    "attachment_days": (30, "int", (1, 365)),
    "shot_days": (30, "days", (0, 365)),  # screenshots under journals/shots-*/; 0 (or empty) = kept forever
    "transcript_days": (0, "days", (0, 365)),  # bin/sweep.sh: transcripts of workspace sessions no longer live; 0 = never
    # --autocompact <tokens> for the manager (bin/start.sh) and every worker (launch-worker.sh); 0 = no flag, so a file
    # without the keys launches exactly as before
    "manager_compact_tokens": (0, "tokens", (50000, 900000)),
    "worker_compact_tokens": (0, "tokens", (50000, 900000)),  # file only, not in the UI
    "quiet_hours": ("", "window", None),  # pass.sh stops the monitor cron inside the window; "" = off
    "review_depth": ("light", "choice", ("light", "full")),  # light: S rows get one reviewer pass, M/L the full review
}
TRUE, FALSE = ("true", "on", "yes", "1"), ("false", "off", "no", "0", "")


def defaults():
    out = {"version": VERSION}
    out.update({k: v[0] for k, v in SPEC.items()})
    return out


def coerce(key, value):
    """The stored value for a posted or read value; ValueError when it does not fit the key's rule."""
    if key not in SPEC:
        raise ValueError("unknown setting " + key)
    _, kind, rule = SPEC[key]
    if kind == "bool":
        if isinstance(value, bool):
            return value
        s = str(value).strip().lower()
        if s in TRUE or s in FALSE:
            return s in TRUE
    elif kind == "int":
        if isinstance(value, bool):
            raise ValueError(key)
        n = int(str(value).strip())
        if key == "monitor_minutes" and n in MONITOR_REFUSED:
            raise ValueError(key)
        if rule[0] <= n <= rule[1]:
            return n
    elif kind == "text":
        s = " ".join(str(value).split())
        if len(s) <= rule and "\n" not in s:
            return s
    elif kind == "days":
        if isinstance(value, bool):
            raise ValueError(key)
        n = int(str(value).strip() or 0)
        if rule[0] <= n <= rule[1]:
            return n
    elif kind == "choice":
        if value in rule:
            return value
    elif kind == "time":
        s = str(value).strip()
        if TIME.match(s):
            return s
    elif kind == "model":
        s = str(value).strip()
        if MODEL_ID.match(s):
            return s
    elif kind == "tokens":
        if isinstance(value, bool):
            raise ValueError(key)
        n = int(str(value).strip() or 0)
        if n == 0 or rule[0] <= n <= rule[1]:
            return n
    elif kind == "window":
        s = str(value).strip()
        m = WINDOW.match(s)
        if s == "" or m and m.group(1) != m.group(3):
            return s
    raise ValueError(key)


def _raw(path):
    """The file as a dict; {} when missing; StateError when it is not a JSON object."""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        return {}
    try:
        obj = json.loads(text)
    except ValueError:
        raise sf.StateError("settings.json is not valid JSON: fix or delete it, then try again")
    if not isinstance(obj, dict):
        raise sf.StateError("settings.json is not a JSON object: fix or delete it, then try again")
    return obj


def load(state):
    """(settings, error): every known key with a valid value (the default otherwise); error is a sentence or ""."""
    out = defaults()
    try:
        raw = _raw(os.path.join(state, NAME))
    except sf.StateError as err:
        return out, str(err)
    for k in SPEC:
        if k in raw:
            try:
                out[k] = coerce(k, raw[k])
            except (ValueError, TypeError):
                pass
    if isinstance(raw.get("version"), int):
        out["version"] = raw["version"]
    return out, ""


def _write(path, obj):
    fd, tmp = tempfile.mkstemp(prefix="." + NAME + ".", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=2)
            f.write("\n")
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def stamp(state):
    """The file's identity as a page saw it (mtime in ns; "0" when missing): a save that carries an older stamp is
    refused, so a tab opened before the manager's settings-set.sh or another tab cannot put the old values back."""
    try:
        return str(os.stat(os.path.join(state, NAME)).st_mtime_ns)
    except FileNotFoundError:
        return "0"


def save(state, changes, expect=None):
    """Apply {key: value} (strings from a form are fine) and return the settings as load() reads them; expect is the
    stamp() the page was built from (None: no check) and a stale one is a StateError, nothing written."""
    path = os.path.join(state, NAME)
    clean = {}
    for k, v in changes.items():
        try:
            clean[k] = coerce(k, v)
        except (ValueError, TypeError):
            raise sf.StateError("That value does not fit: {}".format(k) if k in SPEC else "Unknown setting: {}".format(k))
    # the mkdir lock beside the file as well: the manager's bin/settings-set.sh takes the same one
    with sf._lock, sf.FileLock(path):
        if expect is not None and expect != stamp(state):
            raise sf.StateError("Settings changed since this page loaded (the manager or another tab): reload the page and set it again")
        raw = _raw(path)
        obj = {"version": raw["version"] if isinstance(raw.get("version"), int) and raw["version"] >= VERSION else VERSION}
        obj.update({k: v for k, v in raw.items() if k != "version"})
        obj.update(clean)
        _write(path, obj)
    return load(state)[0]


def ensure(state):
    """Create the file with the defaults when it is missing, so the manager always has one to read."""
    path = os.path.join(state, NAME)
    with sf._lock:
        if not os.path.exists(path):
            _write(path, defaults())
