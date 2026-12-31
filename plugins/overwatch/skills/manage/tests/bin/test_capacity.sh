#!/bin/bash
# capacity.sh: verdict just below and just above each threshold (load5, free memory, workers) with stubbed
# sysctl / vm_stat / ps / claude, the four existing lines unchanged in shape, and the daemon + spares lines.
. "$(dirname "$0")/lib.sh"

# Stubs read their values from env: CORES, LOAD5, FREE_GB (whole GB of free pages, page 16384), PS_FIXTURE.
cat > "$T/stub/sysctl" <<'STUB'
#!/bin/bash
case "$2" in
  hw.ncpu) echo "${CORES:-14}" ;;
  hw.memsize) echo $(( 36 * 1024 * 1024 * 1024 )) ;;
  vm.loadavg) echo "{ 1.00 ${LOAD5:-2.00} 3.00 }" ;;
esac
STUB
cat > "$T/stub/vm_stat" <<'STUB'
#!/bin/bash
echo "Mach Virtual Memory Statistics: (page size of 16384 bytes)"
echo "Pages free:                               $(( ${FREE_GB:-10} * 65536 - 300 ))."
echo "Pages active:                             999999."
echo "Pages inactive:                           200."
echo "Pages speculative:                        100."
STUB
cat > "$T/stub/ps" <<'STUB'
#!/bin/bash
cat "${PS_FIXTURE:-/dev/null}"
STUB
chmod +x "$T/stub/"*

workers() {  # workers N: N background sessions (pids 101..) plus one interactive one in the agents fixture
  python3 -c 'import json,sys; n=int(sys.argv[1])
print(json.dumps([{"name":"w%d"%i,"kind":"background","pid":101+i,"status":"busy"} for i in range(n)]
  + [{"name":"overwatch","kind":"interactive","pid":99,"status":"idle"}]))' "$1" > "$STUB_AGENTS"
}
verdict() { "$BIN/capacity.sh" | sed -n 's/^verdict=//p'; }

workers 2
eq "all below" "$(verdict)" "SPAWN_OK"
eq "load5 at cores" "$(LOAD5=14.00 verdict)" "SPAWN_OK"
eq "load5 above cores" "$(LOAD5=14.01 verdict)" "PAUSE (load5 14.01 > 14)"
eq "load5 above OW_LOAD5_MAX" "$(OW_LOAD5_MAX=4 LOAD5=4.5 verdict)" "PAUSE (load5 4.5 > 4)"
eq "free at minimum" "$(FREE_GB=6 verdict)" "SPAWN_OK"
eq "free below minimum" "$(FREE_GB=5 verdict)" "PAUSE (free 5G < 6G)"
eq "free below OW_MEM_MIN_GB" "$(OW_MEM_MIN_GB=12 verdict)" "PAUSE (free 10G < 12G)"
workers 7
eq "workers one below max" "$(verdict)" "SPAWN_OK"
workers 8
eq "workers at max" "$(verdict)" "PAUSE (workers 8 >= 8)"
# the dev redeploy worker takes no slot: 7 workers + ow-redeploy-0942 is still SPAWN_OK and
# workers=7; the JSON says how many redeploys are live
python3 -c 'import json; print(json.dumps([{"name":"w%d"%i,"kind":"background","pid":101+i,"status":"busy"} for i in range(7)]
  + [{"name":"ow-redeploy-0942","kind":"background","pid":150,"status":"busy"}, {"name":"overwatch","kind":"interactive","pid":99,"status":"idle"}]))' > "$STUB_AGENTS"
eq "redeploy takes no slot" "$(verdict)" "SPAWN_OK"
eq "workers without the redeploy" "$("$BIN/capacity.sh" | sed -n 3p | cut -d" " -f1-2)" "sessions=9 workers=7"
eq "json counts the redeploy apart" "$("$BIN/capacity.sh" --json | python3 -c "import json,sys; d=json.load(sys.stdin); print(d[\"workers\"], d[\"redeploy\"])")" "7 1"
workers 8
eq "two reasons" "$(FREE_GB=1 verdict)" "PAUSE (free 1G < 6G; workers 8 >= 8)"
echo '{"max_workers": 10}' > "$OW_STATE/settings.json"
eq "max_workers from settings.json" "$(verdict)" "SPAWN_OK"
rm -f "$OW_STATE/settings.json"

# Line shapes: the four existing lines (the manager and the UI parse them) and the new daemon line before verdict.
workers 2
OUT=$(LOAD5=7.50 "$BIN/capacity.sh")
[[ "$(echo "$OUT" | sed -n 1p)" =~ ^host=[^\ ]+\ cores=14\ mem=36G$ ]] && ok || bad "line 1 shape" "$OUT"
eq "line 2" "$(echo "$OUT" | sed -n 2p)" "load1=1.00 load5=7.50 load15=3.00 free=10G"
[[ "$(echo "$OUT" | sed -n 3p)" =~ ^sessions=3\ workers=2\ max_workers=8\ golangci_lint_running=(yes|no)$ ]] && ok || bad "line 3 shape" "$OUT"
eq "no daemon at 0 workers" "$(echo "$OUT" | sed -n 4p)" \
  "daemon_pid=- daemon_rss=0M pty_hosts=0 spares=0 spares_rss=0M spares_max=1"
eq "verdict last" "$(echo "$OUT" | tail -1)" "verdict=SPAWN_OK"
eq "five lines" "$(echo "$OUT" | wc -l | tr -d ' ')" "5"

# A real process table shape: daemon, a pty-host per worker and per spare; a worker IS a claimed bg-spare.
cat > "$T/ps.txt" <<'PS'
  500     1 204800 /opt/x/.local/bin/claude daemon run --origin transient --spawned-by {"label":"claude --bg"}
  510   500 112640 claude bg-pty-host --bg-pty-host /tmp/cc/spare/a.pty.sock 200 50 -- /x/2.1.309 --bg-spare /tmp/a.claim.sock
  101   510 600000 claude bg-spare --bg-spare /tmp/cc/spare/a.claim.sock
  520   500 112640 claude bg-pty-host --bg-pty-host /tmp/cc/spare/b.pty.sock 200 50 -- /x/2.1.309 --bg-spare /tmp/b.claim.sock
  102   520 600000 claude bg-spare --bg-spare /tmp/cc/spare/b.claim.sock
  530   500 106496 claude bg-pty-host --bg-pty-host /tmp/cc/spare/c.pty.sock 200 50 -- /x/2.1.309 --bg-spare /tmp/c.claim.sock
  531   530 153600 claude bg-spare --bg-spare /tmp/cc/spare/c.claim.sock
  700   600   2048 grep claude daemon run
  701   600   2048 /bin/zsh -c ps | grep "claude bg-spare"
PS
OUT=$(PS_FIXTURE="$T/ps.txt" "$BIN/capacity.sh")
eq "daemon and one spare" "$(echo "$OUT" | sed -n 4p)" \
  "daemon_pid=500 daemon_rss=200M pty_hosts=3 spares=1 spares_rss=254M spares_max=1"
hasnt "no warn at one spare" "$OUT" "warn="
eq "workers unchanged by spares" "$(echo "$OUT" | sed -n 3p | cut -d' ' -f2)" "workers=2"
workers 1  # the second bg-spare (pid 102) is no longer a live session: two unclaimed spares
OUT=$(PS_FIXTURE="$T/ps.txt" "$BIN/capacity.sh")
eq "warn above spares_max" "$(echo "$OUT" | sed -n 5p)" "warn=spares 2 > 1 unclaimed bg-spare processes"
eq "verdict still last" "$(echo "$OUT" | tail -1)" "verdict=SPAWN_OK"
eq "OW_SPARES_MAX silences it" "$(PS_FIXTURE="$T/ps.txt" OW_SPARES_MAX=2 "$BIN/capacity.sh" | grep -c '^warn=')" "0"

# Fails closed: claude agents unavailable is PAUSE, never 0 workers and SPAWN_OK; a genuinely empty list stays SPAWN_OK.
echo '[]' > "$STUB_AGENTS"
eq "empty list is SPAWN_OK" "$(verdict)" "SPAWN_OK"
eq "agents failing" "$(STUB_AGENTS_FAIL=1 verdict)" "PAUSE (agents list unavailable)"
eq "agents failing plus another reason" "$(STUB_AGENTS_FAIL=1 FREE_GB=1 verdict)" "PAUSE (free 1G < 6G; agents list unavailable)"
echo 'Error: something broke' > "$STUB_AGENTS"
eq "agents non-JSON" "$(verdict)" "PAUSE (agents list unavailable)"
echo '{"not": "a list"}' > "$STUB_AGENTS"
eq "agents not a list" "$(verdict)" "PAUSE (agents list unavailable)"
eq "missing snapshot file" "$(OW_AGENTS_JSON_FILE="$T/no-such.json" verdict)" "PAUSE (agents list unavailable)"
OUT=$(STUB_AGENTS_FAIL=1 "$BIN/capacity.sh" --json)
eq "agents failing --json" "$(echo "$OUT" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["verdict"], d["reason"], d["workers"])')" \
  "PAUSE agents list unavailable 0"
eq "agents failing keeps five lines" "$(STUB_AGENTS_FAIL=1 "$BIN/capacity.sh" 2>&1 | wc -l | tr -d ' ')" "5"
done_
