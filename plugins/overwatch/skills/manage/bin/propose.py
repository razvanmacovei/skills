#!/usr/bin/env python3
"""Self-configuration proposals from what the pool already records (metrics.jsonl, passes.log, answers.md,
decisions.md, notify.log). Each rule is a pure function returning [(text, details)]; main() turns them into Decision
queue lines. Run it through propose.sh. Nothing here changes a setting: only the owner's Apply does (settings-set.sh).

Rules:
  model_by_size    S rows on sonnet rework (parked or reopened) no more often than opus over >= 5 rows each: propose
                   the standing rule "#model sonnet for S rows"; the reverse rule when sonnet reworks more often (the
                   manager picks the model per row with #model)
  night_cadence    > 80% of the passes between 22:00 and 07:00 in the last 3 days were quiet (>= 20 passes): propose
                   quiet_hours 22:00-07:00
  repeated_answers the same answer (normalised, 3+ words) given to 3 or more queue questions: propose a standing rule
  cost_outliers    a row whose tokens exceed 3x the median of the last 20 rows (>= 5 with tokens): note "split rows
                   like X"
"""

import datetime
import json
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # python3 -I: the script dir is not on the path
import settings_spec  # noqa: E402

MIN_ROWS = 5
NIGHT = ("22:00", "07:00")


def family(model):
    m = (model or "").lower()
    return "sonnet" if "sonnet" in m else "opus" if "opus" in m else "fable" if "fable" in m else "other"


def rework(row, reopened):
    return row.get("outcome") == "parked" or (row.get("project") or "").lower() in reopened


SONNET_RULE = 'standing rule "#model sonnet for S rows"'
OPUS_RULE = 'standing rule "no #model sonnet for S rows: they run on worker_model"'


def model_by_size(rows, settings, reopened=frozenset()):
    s_rows = [r for r in rows if r.get("size") == "S"]
    son = [r for r in s_rows if family(r.get("model")) == "sonnet"]
    opu = [r for r in s_rows if family(r.get("model")) == "opus"]
    if len(opu) < MIN_ROWS:
        opu = [r for r in rows if family(r.get("model")) == "opus"]  # too few S rows on opus: opus on any size
    if len(son) < MIN_ROWS or len(opu) < MIN_ROWS:
        return []
    rs = sum(rework(r, reopened) for r in son) / len(son)
    ro = sum(rework(r, reopened) for r in opu) / len(opu)
    evidence = "rework (parked or reopened): sonnet S rows {}/{} ({:.0%}), opus {}/{} ({:.0%})".format(
        sum(rework(r, reopened) for r in son), len(son), rs, sum(rework(r, reopened) for r in opu), len(opu), ro)
    return [(SONNET_RULE if rs <= ro else OPUS_RULE, evidence)]


def in_window(hhmm, window=NIGHT):
    a, b = window
    return (a <= hhmm < b) if a < b else (hhmm >= a or hhmm < b)


def night_cadence(passes, settings, now):
    """passes: [(datetime, quiet bool)]."""
    if (settings.get("quiet_hours") or "").strip():
        return []
    since = now - datetime.timedelta(days=3)
    night = [q for t, q in passes if t >= since and in_window(t.strftime("%H:%M"))]
    if len(night) < 20:
        return []
    share = sum(night) / len(night)
    if share <= 0.8:
        return []
    return [("set quiet_hours to {}-{}".format(*NIGHT),
             "{:.0%} of {} passes between {} and {} in the last 3 days were quiet".format(share, len(night), *NIGHT))]


def norm(text):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split())


def repeated_answers(answers, decisions_text):
    """answers: [(stamp, text)] of queue answers."""
    groups = {}
    for stamp, text in answers:
        n = norm(text)
        if len(n.split()) >= 3:
            groups.setdefault(n, []).append((stamp, text))
    known = norm(decisions_text)
    out = []
    for n, hits in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if len(hits) >= 3 and n not in known:
            text = " ".join(hits[-1][1].split()).replace("|", "/").replace(";", ",")
            out.append(('standing rule "{}"'.format(text),
                        "given {} times to queue questions: {}".format(len(hits), ", ".join(s for s, _ in hits[-4:]))))
    return out


def tokens(row):
    return sum(int(row.get(k) or 0) for k in ("tokens_in", "tokens_out", "tokens_cached", "tokens_cache_write"))


def cost_outliers(rows):
    last = [r for r in rows if tokens(r) > 0][-20:]
    if len(last) < MIN_ROWS:
        return []
    med = statistics.median(tokens(r) for r in last)
    out = []
    for r in last:
        if tokens(r) > 3 * med:
            name = (r.get("project") or r.get("name") or "?").replace("|", "/")
            out.append(("split rows like {}".format(name),
                        "{} used {:,} tokens, {:.1f}x the median {:,} of the last {} rows".format(
                            r.get("name"), tokens(r), tokens(r) / med, int(med), len(last))))
    return out


# ---------------------------------------------------------------- inputs and output

def read(path):
    try:
        return open(path, encoding="utf-8", errors="replace").read()
    except OSError:
        return ""


def load_rows(state):
    out = []
    for line in read(os.path.join(state, "metrics.jsonl")).split("\n"):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict):
            out.append(r)
    return out


def load_passes(state):
    out = []
    for line in read(os.path.join(state, "passes.log")).split("\n"):
        m = re.match(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}) (quiet|busy)\b", line)
        if m:
            out.append((datetime.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M"), m.group(2) == "quiet"))
    return out


def load_answers(state):
    out = []
    for line in read(os.path.join(state, "answers.md")).split("\n"):
        parts = line.split(" | ")
        if line.startswith("- ") and len(parts) > 4 and "re: queue " in line:
            out.append((parts[0][2:].strip(), parts[3].strip()))
    return out


def reopened_projects(state):
    text = read(os.path.join(state, "notify.log")) + read(os.path.join(state, "answers.md"))
    return frozenset(m.lower() for m in re.findall(r"REOPEN(?:ED)?:? ([^|\n(]+?)(?: \(|$| \|)", text, re.M))


def proposals(state, now):
    try:
        settings = json.load(open(os.path.join(state, "settings.json")))
    except (OSError, ValueError):
        settings = {}
    rows = load_rows(state)
    decisions = read(os.path.join(state, "decisions.md"))
    found = (model_by_size(rows, settings, reopened_projects(state)) + night_cadence(load_passes(state), settings, now)
             + repeated_answers(load_answers(state), decisions) + cost_outliers(rows))
    # never twice: a proposal still in the Decision queue, or one decisions.md records as applied or skipped
    ledger = read(os.path.join(state, "ledger.md"))
    return [(t, d) for t, d in found if ("Proposal: " + t) not in ledger and t not in decisions]


def main(argv):
    state = os.environ["OW_STATE"]
    fixed = os.environ.get("OW_NOW")
    now = datetime.datetime.strptime(fixed, "%Y-%m-%d %H:%M") if fixed else datetime.datetime.now()
    for text, details in proposals(state, now):
        print("- {} | overwatch | Proposal: {} | options: Apply; Skip | details: {}".format(
            now.strftime("%H:%M"), text, details.replace(" | ", " / ")))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
