# From a terminal: starting, stopping, keeping it alive

The owner runs these; the manager never runs them on itself. `ow link` once puts `ow` into `~/.local/bin` for
every terminal.

- `ow init <folder with your repositories>`: writes `~/.config/overwatch/config` and an empty state folder.
  It never overwrites a file that is there.
- `ow up`: after a reboot or a wake, in this order: the bridge, the console at http://127.0.0.1:7316, the
  manager. What already runs is left alone. `ow status` only reports, `ow down` stops console and bridge.
- `ow manager start | stop [--force] | restart | status [--json] | attach | logs [N]`: the manager is an
  interactive `claude -n overwatch --permission-mode auto` with `/overwatch:manage` in the tmux session
  `overwatch-manager`. `start` refuses while one is live or booting. `stop` types `/overwatch:manage wrapup`,
  waits up to ten minutes for the note, then ends the session; `--force` ends it now. A manager in another
  terminal is never stopped from here.
- The console is plain Python on the host. With `OW_UI_DOCKER=1` it runs in a container that restarts with
  Docker. The bridge always runs on the host, because a container cannot see the sessions.
- `bin/bridge.sh install-launchd` in the console folder (`ow paths` prints it) keeps the bridge alive across reboots on macOS. `ow up` writes
  that agent again when an update of the plugin moved the folder.

## Good to know

- macOS only for now: load, memory and the launch agent are read the macOS way. The rules, the workflows and
  the hooks of the plugin work everywhere.
- Needs `tmux`, `zsh`, `python3` (standard library only) and, for pull request states, a logged-in `gh`.
- The background service of Claude Code and its warm spare session take memory of their own while a worker
  lives: `daemon_rss` and `spares_rss` in `ow capacity`.
- A manager needs a few minutes from the start to its first line in the ledger. `ow manager status` says
  `booting` meanwhile.
- A folder in which Claude Code was never started is not trusted, and a background session refuses it. Start
  `claude` there once and accept.
