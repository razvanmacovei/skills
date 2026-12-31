#!/bin/bash
# Host headroom on this Mac and a SPAWN_OK / PAUSE verdict. Read-only.
# Thresholds (override with env): load5 <= cores, free memory >= OW_MEM_MIN_GB,
# background workers < OW_MAX_WORKERS. A single load1 spike is not a reason to pause.
# The claude --bg daemon and its pre-warmed spare are reported on their own line (they exist only while at least
# one background session lives; a worker IS a claimed bg-spare, so it is counted once, as a worker) and a warn line
# appears when unclaimed spares exceed OW_SPARES_MAX (the daemon keeps 1). New lines go before verdict=: parsers
# read everything after verdict= as the verdict.
# Fails closed: when the claude agents list is unavailable (agents_json in common.sh), sessions and workers print 0
# but the verdict is PAUSE (agents list unavailable); a genuinely empty list is 0 workers and can be SPAWN_OK.
# Usage: capacity.sh [--json]   (--json: the same numbers as one JSON object instead of the text lines)
set -u
. "$(dirname "$0")/common.sh"

CORES=$(sysctl -n hw.ncpu)
MEM_GB=$(( $(sysctl -n hw.memsize) / 1024 / 1024 / 1024 ))
read -r L1 L5 L15 < <(sysctl -n vm.loadavg | tr -d '{}' | awk '{print $1, $2, $3}')
PAGE=$(vm_stat | head -1 | grep -o '[0-9]*')
FREE_PAGES=$(vm_stat | awk '
  /Pages free/        { gsub("\\.", "", $3); f = $3 }
  /Pages inactive/    { gsub("\\.", "", $3); i = $3 }
  /Pages speculative/ { gsub("\\.", "", $3); s = $3 }
  END { print f + i + s }')
FREE_GB=$(( FREE_PAGES * PAGE / 1024 / 1024 / 1024 ))
LOAD5_MAX="${OW_LOAD5_MAX:-$CORES}"
SPARES_MAX="${OW_SPARES_MAX:-1}"

# ps before agents: a spare claimed in between then reads as a worker, never as a second spare.
PS_OUT=$(ps -axo pid=,ppid=,rss=,command= 2>/dev/null)
AGENTS_OK=yes
AGENTS=$(agents_json) || { AGENTS_OK=no; AGENTS='[]'; }
COUNTS=$(printf '%s\n' "$AGENTS" | python3 -I -c '
import json, sys
a = json.load(sys.stdin)
live_pids = {str(s.get("pid")) for s in a if s.get("pid")}
# the dev redeploy worker (ow-redeploy-*) waits on CI and the deploy, compiles nothing and is at most one at a time
# (spawn.sh): it does not take a worker slot; it still counts as a session for the load gate
rd = sum(1 for s in a if s.get("kind") == "background" and (s.get("name") or "").startswith("ow-redeploy-"))
bg = sum(1 for s in a if s.get("kind") == "background") - rd
daemon_pids, daemon_kb, hosts, spare_ppids, spare_kb = [], 0, {}, [], 0
for line in open(3, errors="replace").read().splitlines():  # ps text on fd 3: argv would hit ARG_MAX on a busy host
    f = line.split()
    if len(f) < 5 or not f[2].isdigit():
        continue
    pid, ppid, kb, exe, sub = f[0], f[1], int(f[2]), f[3], f[4]
    if exe != "claude" and not exe.endswith("/claude"):
        continue
    if sub == "daemon" and len(f) > 5 and f[5] == "run":
        daemon_pids.append(pid); daemon_kb += kb
    elif sub == "bg-pty-host":
        hosts[pid] = kb
    elif sub == "bg-spare" and pid not in live_pids:
        spare_ppids.append(ppid); spare_kb += kb
spare_kb += sum(hosts.get(p, 0) for p in spare_ppids)
print(bg, len(a), ",".join(daemon_pids) or "-", daemon_kb // 1024, len(hosts), len(spare_ppids), spare_kb // 1024, rd)' 3<<< "$PS_OUT")
read -r WORKERS SESSIONS DAEMON_PID DAEMON_MB PTY_HOSTS SPARES SPARES_MB REDEPLOY <<< "$COUNTS"
LINT=$(pgrep -x golangci-lint > /dev/null 2>&1 && echo yes || echo no)

VERDICT=SPAWN_OK
REASON=""
if (( $(echo "$L5 > $LOAD5_MAX" | bc -l) )); then VERDICT=PAUSE; REASON="load5 $L5 > $LOAD5_MAX"; fi
if (( FREE_GB < OW_MEM_MIN_GB )); then VERDICT=PAUSE; REASON="${REASON:+$REASON; }free ${FREE_GB}G < ${OW_MEM_MIN_GB}G"; fi
if (( WORKERS >= OW_MAX_WORKERS )); then VERDICT=PAUSE; REASON="${REASON:+$REASON; }workers $WORKERS >= $OW_MAX_WORKERS"; fi
if [ "$AGENTS_OK" = no ]; then VERDICT=PAUSE; REASON="${REASON:+$REASON; }agents list unavailable"; fi
WARN=""
if (( SPARES > SPARES_MAX )); then WARN="spares $SPARES > $SPARES_MAX unclaimed bg-spare processes"; fi

if [ "${1:-}" == "--json" ]; then
  python3 -I -c 'import json, sys
k = ["host", "cores", "mem_gb", "load1", "load5", "load15", "free_gb", "sessions", "workers", "max_workers",
     "mem_min_gb", "load5_max", "golangci_lint_running", "daemon_pid", "daemon_rss_mb", "pty_hosts", "spares",
     "spares_rss_mb", "spares_max", "warn", "verdict", "reason", "redeploy"]
d = dict(zip(k, sys.argv[1:]))
for f in ("cores", "mem_gb", "free_gb", "sessions", "workers", "max_workers", "mem_min_gb", "pty_hosts", "spares",
          "daemon_rss_mb", "spares_rss_mb", "spares_max", "redeploy"):
    d[f] = int(d[f])
for f in ("load1", "load5", "load15", "load5_max"):
    d[f] = float(d[f])
d["golangci_lint_running"] = d["golangci_lint_running"] == "yes"
d["daemon_pid"] = [] if d["daemon_pid"] == "-" else d["daemon_pid"].split(",")
print(json.dumps(d))' "$(hostname -s)" "$CORES" "$MEM_GB" "$L1" "$L5" "$L15" "$FREE_GB" "$SESSIONS" "$WORKERS" \
    "$OW_MAX_WORKERS" "$OW_MEM_MIN_GB" "$LOAD5_MAX" "$LINT" "$DAEMON_PID" "$DAEMON_MB" "$PTY_HOSTS" "$SPARES" \
    "$SPARES_MB" "$SPARES_MAX" "$WARN" "$VERDICT" "$REASON" "$REDEPLOY"
  exit 0
fi

echo "host=$(hostname -s) cores=$CORES mem=${MEM_GB}G"
echo "load1=$L1 load5=$L5 load15=$L15 free=${FREE_GB}G"
echo "sessions=$SESSIONS workers=$WORKERS max_workers=$OW_MAX_WORKERS golangci_lint_running=$LINT"
echo "daemon_pid=$DAEMON_PID daemon_rss=${DAEMON_MB}M pty_hosts=$PTY_HOSTS spares=$SPARES spares_rss=${SPARES_MB}M spares_max=$SPARES_MAX"
if [ -n "$WARN" ]; then echo "warn=$WARN"; fi
echo "verdict=$VERDICT${REASON:+ ($REASON)}"
