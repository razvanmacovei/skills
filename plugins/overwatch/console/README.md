# The console

One local web page for the pool: http://127.0.0.1:7316. It shows the state folder and the live sessions, and it is where
the owner answers.

- **Dashboard**: a prompt to the manager, what needs you (questions, approvals, commands to run, credentials), what runs.
- **Tasks**: every task, open and finished, with a search. A task page has the plan as a timeline, the questions, the
  screenshots and the console of its worker, with a line to write to it.
- **Settings**: start, stop and restart the manager, its queue and its console, and every key of `settings.json`.

## How it is built

| Folder | What it is |
| --- | --- |
| `app/` | the web server: pages rendered in Python, plain CSS and JavaScript in `app/static` |
| `bridge/` | a small service on the host, 127.0.0.1:7317. It alone runs `claude`, `gh` and the scripts of the pool |
| `bin/bridge.sh` | starts and stops the bridge, or hands it to launchd |
| `tests/` | unit tests, with a made-up shop as the project |

Python 3 and its standard library, nothing to install and nothing to build. Every action works without JavaScript too,
except the pictures: attaching them and commenting on a region.

## Start

```
ow up                      bridge, console and manager, all on the host
OW_UI_DOCKER=1 ow up       the same with the console in a container; the bridge stays on the host
ow status                  what is up
ow down                    stops the console and the bridge
```

`OW_UI_DOCKER=1` can stand in `~/.config/overwatch/config`. `OW_UI_PORT` and `OW_BRIDGE_PORT` move the ports. The log
and the process ids are in `~/Library/Caches/overwatch-ui`. `bin/bridge.sh install-launchd` brings the bridge back after
a reboot. `/preview` shows one sample of every kind of item and sends nothing.

## How the files stay safe

- The state folder is the only database. The manager writes the same files, so every write takes the lock beside the
  file, checks that nothing changed since the read, and replaces the file in one step. A row that changed meanwhile is
  refused and your text stays in the form.
- Both servers listen on 127.0.0.1. A form is accepted only from the console's own address, and the bridge wants the
  random word in `.bridge-token` of the state folder, which only you can read. The console itself has no login: whoever
  can use this Mac under another account can open it.
- The container sees the state folder and nothing else: no `~/.claude`, no repositories, no sockets.
- A credential goes into `secrets/` in the state folder, readable by you alone. The manager gets the path.

## Tests

```
python3 -W ignore -m unittest discover -s tests                         all of them, about a minute
python3 -W ignore -m unittest discover -s tests -p 'test_settings.py'   one file
```
