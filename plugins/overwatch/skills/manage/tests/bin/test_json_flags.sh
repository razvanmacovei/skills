#!/bin/bash
# capacity.sh --json and sessions.sh --json carry the same facts as the text output; OW_AGENTS_JSON_FILE replaces
# the claude agents call; notify.sh writes through ledger.py (atomic replace, one line, lock released).
. "$(dirname "$0")/lib.sh"

cat > "$T/stub/sysctl" <<'STUB'
#!/bin/bash
case "$2" in
  hw.ncpu) echo 14 ;;
  hw.memsize) echo $(( 36 * 1024 * 1024 * 1024 )) ;;
  vm.loadavg) echo "{ 1.00 ${LOAD5:-2.00} 3.00 }" ;;
esac
STUB
cat > "$T/stub/vm_stat" <<'STUB'
#!/bin/bash
echo "Mach Virtual Memory Statistics: (page size of 16384 bytes)"
echo "Pages free:                               $(( ${FREE_GB:-10} * 65536 - 300 ))."
echo "Pages inactive:                           200."
echo "Pages speculative:                        100."
STUB
printf '#!/bin/bash\ntrue\n' > "$T/stub/ps"
chmod +x "$T/stub/"*
NOW=$(( $(date +%s) * 1000 ))
cat > "$STUB_AGENTS" <<JSON
[{"name": "w-late", "id": "22222222", "sessionId": "22222222-b", "kind": "background", "status": "busy", "state": "working", "pid": 102, "startedAt": $(( NOW - 5 * 60000 )), "cwd": "/w/b"},
 {"name": "w-early", "id": "11111111", "sessionId": "11111111-a", "kind": "background", "status": "idle", "state": "done", "pid": 101, "startedAt": $(( NOW - 50 * 60000 )), "cwd": "/w/a"},
 {"name": "overwatch", "id": "99999999", "sessionId": "99999999-c", "kind": "interactive", "status": "idle", "pid": 99, "startedAt": $(( NOW - 90 * 60000 )), "cwd": "/w"}]
JSON
J() { python3 -I -c 'import json,sys; d=json.load(sys.stdin); print(eval(sys.argv[1], {"d": d}))' "$1"; }

# --- capacity.sh --json: the text verdict and numbers, typed
TEXT=$(LOAD5=7.50 "$BIN/capacity.sh"); JS=$(LOAD5=7.50 "$BIN/capacity.sh" --json)
eq "json verdict = text verdict" "$(echo "$JS" | J 'd["verdict"]')" "$(echo "$TEXT" | sed -n 's/^verdict=//p')"
eq "json numbers" "$(echo "$JS" | J '(d["cores"], d["load5"], d["free_gb"], d["workers"], d["sessions"], d["max_workers"])')" "(14, 7.5, 10, 2, 3, 8)"
eq "json lint is a bool" "$(echo "$JS" | J 'type(d["golangci_lint_running"]).__name__')" "bool"
eq "json no warn, no reason" "$(echo "$JS" | J '(d["warn"], d["reason"], d["daemon_pid"])')" "('', '', [])"
JS=$(FREE_GB=1 "$BIN/capacity.sh" --json)
eq "json pause reason" "$(echo "$JS" | J '(d["verdict"], d["reason"])')" "('PAUSE', 'free 1G < 6G')"
eq "text output unchanged in shape" "$(echo "$TEXT" | wc -l | tr -d ' ')" "5"
eq "verdict still last" "$(echo "$TEXT" | tail -1 | cut -c1-8)" "verdict="

# --- OW_AGENTS_JSON_FILE: no claude call at all
: > "$STUB_LOG"
echo '[{"name": "x", "kind": "background"}]' > "$T/agents-file.json"
OUT=$(OW_AGENTS_JSON_FILE="$T/agents-file.json" "$BIN/capacity.sh" --json)
eq "seam: workers from the file" "$(echo "$OUT" | J 'd["workers"]')" "1"
eq "seam: claude not run" "$(cat "$STUB_LOG")" ""
eq "seam: sessions.sh too" "$(OW_AGENTS_JSON_FILE="$T/agents-file.json" "$BIN/sessions.sh" | cut -c1-2)" "x "

# --- sessions.sh --json: oldest first, age_min added, fields kept
JS=$("$BIN/sessions.sh" --json)
eq "sessions json order" "$(echo "$JS" | J '[s["name"] for s in d]')" "['overwatch', 'w-early', 'w-late']"
eq "sessions json age" "$(echo "$JS" | J '[s["age_min"] for s in d]')" "[90, 50, 5]"
eq "sessions json fields kept" "$(echo "$JS" | J 'd[1]["sessionId"] + " " + d[1]["state"]')" "11111111-a done"
eq "sessions text unchanged" "$("$BIN/sessions.sh" | sed -n 2p | cut -c1-33)" "w-early                  11111111"

# --- notify.sh: atomic replace through ledger.py, one line, under the lock
L="$OW_STATE/ledger.md"
OUT=$("$BIN/notify.sh" "x"); eq "no ledger: rc" "$?" "1"; has "no ledger: says so" "$OUT" "no ledger"
printf '# L\n\n## Notify log\n- 2026-10-23 15:00 first\n\n## Since-last-visit digest\n\n- d\n' > "$L"
INO=$(stat -f %i "$L")
OUT=$("$BIN/notify.sh" "$(printf 'two\nlines   here')"); eq "notify rc" "$?" "0"; eq "notify prints" "$OUT" "logged"
eq "notify line placed at the end of the log" "$(sed -n 5p "$L")" "- $(date '+%Y-%m-%d %H:%M') two lines here"
eq "next section kept" "$(sed -n 7p "$L")" "## Since-last-visit digest"
[ "$(stat -f %i "$L")" != "$INO" ] && ok || bad "notify replaced the file (new inode), not rewritten in place"
eq "notify lock released" "$([ -d "$OW_STATE/.ledger.lock" ] && echo held || echo free)" "free"
done_
