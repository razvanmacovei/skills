#!/bin/bash
# Start, stop or inspect the host-side bridge the console talks to.
# Usage: bin/bridge.sh start|stop|status|restart|run|install-launchd|uninstall-launchd
#   start    run it in the background (log and pid under ~/Library/Caches/overwatch-ui); when the launchd agent is
#            installed, start kicks that instead (one bridge, owned by launchd, back after every reboot and crash)
#   run      run it in the foreground (Ctrl+C stops it)
#   install-launchd    write ~/Library/LaunchAgents/com.overwatch.bridge.plist (KeepAlive, RunAtLoad) and load it;
#                      the bridge then survives reboots, logs to the same bridge.log
#   uninstall-launchd  unload and remove the agent
# It listens on 127.0.0.1:${OW_BRIDGE_PORT:-7317} only.
set -eu
cd "$(dirname "$0")/.."
DIR="$HOME/Library/Caches/overwatch-ui"
PIDFILE="$DIR/bridge.pid"
LOG="$DIR/bridge.log"
PORT="${OW_BRIDGE_PORT:-7317}"
mkdir -p "$DIR"

LABEL="com.overwatch.bridge"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
UID_NUM="$(id -u)"

running() {
  [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null
}
healthy() { curl -fsS -m 3 "http://127.0.0.1:$PORT/health" > /dev/null 2>&1; }
# A bridge started by hand (no pidfile) that still holds the port: ours when its command names ow_bridge.py.
stray_bridge_pids() {
  lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null | while read -r pid; do
    ps -o command= -p "$pid" 2>/dev/null | grep -q 'ow_bridge.py' && echo "$pid"
  done
}
stop_stray_bridges() {
  local pid
  for pid in $(stray_bridge_pids); do
    if [ -f "$PIDFILE" ] && [ "$(cat "$PIDFILE")" = "$pid" ]; then continue; fi
    kill "$pid" 2>/dev/null && echo "stopped a bridge started by hand (pid $pid)"
  done
}
launchd_installed() { [ -f "$PLIST" ] && launchctl print "gui/$UID_NUM/$LABEL" > /dev/null 2>&1; }

case "${1:-}" in
  run)
    exec python3 bridge/ow_bridge.py
    ;;
  install-launchd)
    mkdir -p "$HOME/Library/LaunchAgents"
    PY="$(command -v python3)"
    cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>$PY</string><string>$PWD/bridge/ow_bridge.py</string></array>
  <key>WorkingDirectory</key><string>$PWD</string>
  <key>EnvironmentVariables</key><dict>
    <key>PATH</key><string>$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
    <key>HOME</key><string>$HOME</string>
    <key>OW_BRIDGE_PORT</key><string>$PORT</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>5</integer>
  <key>StandardOutPath</key><string>$LOG</string>
  <key>StandardErrorPath</key><string>$LOG</string>
</dict></plist>
PL
    if running; then kill "$(cat "$PIDFILE")"; rm -f "$PIDFILE"; echo "stopped the nohup bridge (launchd takes over)"; fi
    stop_stray_bridges; sleep 1
    launchctl bootout "gui/$UID_NUM/$LABEL" 2>/dev/null || true
    launchctl bootstrap "gui/$UID_NUM" "$PLIST" || { echo "launchctl bootstrap failed"; exit 1; }
    for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do healthy && break; sleep 0.5; done
    healthy && echo "bridge running under launchd ($LABEL) on http://127.0.0.1:$PORT, log $LOG" || { echo "bridge did not come up under launchd; last log lines:"; tail -5 "$LOG"; exit 1; }
    ;;
  uninstall-launchd)
    launchctl bootout "gui/$UID_NUM/$LABEL" 2>/dev/null || true
    rm -f "$PLIST"; echo "launchd agent $LABEL removed (bridge stopped)"
    ;;
  start)
    if launchd_installed; then
      if healthy && [ -z "$(stray_bridge_pids)" ]; then echo "bridge running under launchd ($LABEL)"; exit 0; fi
      stop_stray_bridges; sleep 1
      launchctl kickstart -k "gui/$UID_NUM/$LABEL" 2>/dev/null || true
      for _ in 1 2 3 4 5 6 7 8 9 10; do healthy && break; sleep 0.5; done
      healthy && { echo "bridge started by launchd ($LABEL) on http://127.0.0.1:$PORT"; exit 0; } || { echo "launchd did not bring the bridge up; see $LOG"; exit 1; }
    fi
    if running; then echo "bridge already running (pid $(cat "$PIDFILE"))"; exit 0; fi
    nohup python3 "$PWD/bridge/ow_bridge.py" >> "$LOG" 2>&1 &
    echo $! > "$PIDFILE"
    for _ in 1 2 3 4 5 6 7 8 9 10; do
      if curl -fsS "http://127.0.0.1:$PORT/health" > /dev/null 2>&1; then
        echo "bridge started (pid $(cat "$PIDFILE")) on http://127.0.0.1:$PORT, log $LOG"; exit 0
      fi
      running || break
      sleep 0.5
    done
    echo "bridge did not come up; last log lines:"; tail -5 "$LOG"; exit 1
    ;;
  stop)
    if launchd_installed; then
      launchctl bootout "gui/$UID_NUM/$LABEL" 2>/dev/null && echo "bridge stopped (launchd agent unloaded until the next login or install-launchd)" || echo "bridge not running under launchd"
      exit 0
    fi
    if running; then kill "$(cat "$PIDFILE")"; rm -f "$PIDFILE"; echo "bridge stopped"; else echo "bridge not running from here"; fi
    stop_stray_bridges
    ;;
  restart)
    "$0" stop
    "$0" start
    ;;
  status)
    if launchd_installed; then echo "bridge under launchd ($LABEL)"; fi
    if running; then echo "bridge running (pid $(cat "$PIDFILE"), nohup)"; fi
    if healthy; then curl -fsS "http://127.0.0.1:$PORT/health" && echo; else echo "bridge not answering on 127.0.0.1:$PORT"; exit 1; fi
    ;;
  *)
    echo "usage: $0 start|stop|status|restart|run|install-launchd|uninstall-launchd"; exit 2
    ;;
esac
