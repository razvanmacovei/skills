# overwatch

A way of working with Claude Code in which several changes go on at once, somebody else reads each of them, and "done" means that it was seen working. This page says what the parts are and how they fit. To set it up, type `/overwatch:setup` and answer the questions.

## The parts

```
you ──────────────► a session of Claude Code
                      │  rules arrive by themselves (hooks)
                      ├─ one small change: done here
                      ├─ several, or risky: a workflow
                      │     look ─► ship ─► green ─► merge, deploy ─► prove
                      │              └ review inside
                      └─ knowledge: skills, loaded when they fit

you ◄── console ──► the manager ──► workers, one per task, each with a worktree
        questions,     (a session)    the same rules, the same workflows
        answers
```

| Part | What it does | Where |
| --- | --- | --- |
| Rules | how work is divided, how much is checked, which words name a state, what needs your yes | `rules/` |
| Hooks | bring the rules to every session and agent, the short list of a skill to the first edit of a file it fits, and stop a few commands that cannot be undone | `hooks/` |
| Workflows | five fixed scripts with agents: judge, build, review, repair, prove | `workflows/` |
| Agents | `overwatch:reviewer` reads a change, `overwatch:screen` walks a page in a browser. Both change nothing | `agents/` |
| Skills | `ui`, `ux`, `landing`, `copy`, `motion`, `app-video`, `backend`, `platform`, `work`, `proof`, `tune`, `dream` | `skills/` |
| The pool | a manager that keeps background sessions busy with your list of tasks | `skills/manage/`, `bin/ow` |
| The console | a local web page where you give tasks and answer questions | `console/` |
| Templates | a `CLAUDE.md` for you, for a folder of repositories, for one repository, and settings | `templates/` |

Each part works without the ones below it: without the console the manager talks in its terminal, without the pool the workflows run in your own session.

## What you say, and what you type

Mostly you say it: "build these three", "is this safe?", "is it live?". The session picks the workflow and fills in its arguments, which the skill `work` describes. Two of them take words or numbers after the name, so they are also quick to type.

| | |
| --- | --- |
| `/overwatch:look <question or issue numbers>` | is this still a problem, what causes it, how large is it; or a question answered from the code |
| `/overwatch:review <pull request numbers>` | one fresh reviewer per change, a cross-check between them, screens walked in a browser |
| "build these" → `ship` | up to twelve changes, each with a worktree, a fresh review and a pull request |
| "bring them back to green" → `green` | your own pull requests: conflicts and red checks |
| "does it all work on the test environment?" → `prove` | what runs on the test environment, does each point work; a second agent doubts every pass |
| `/overwatch:setup` | set up, check (`/overwatch:setup check`), or ask how something works |
| `/overwatch:manage` | become the manager of the pool. Usually `ow up` does that for you |
| `/overwatch:dream` | tidy the memory notes of a project, as a proposal |

## Your own rules

They come after the ones of this plugin, and win.

| What | Where |
| --- | --- |
| for every session of yours | `~/.config/overwatch/session.md`, plain text |
| for everything you do with Claude Code | `~/.claude/CLAUDE.md` |
| for a repository | its `CLAUDE.md` or `AGENTS.md` |
| switches | `~/.config/overwatch/config`: `OW_SESSION_RULES=0` and `OW_FILE_RULES=0` turn the texts off, `OW_PROTECTED_BRANCHES=main,master` refuses direct pushes, `OW_MAIN_OK=notes` excepts a repository |

## The pool, in five minutes

One session is the manager. It reads your list, starts a worker (`claude --bg`) for each task, watches load and memory, collects the questions for you in one place, and merges or deploys only under rights you wrote down. It does no project work itself.

```
ow doctor             what is missing on this machine
ow init ~/code        config and state folder, once
ow link               ow in every terminal, once
ow up                 bridge, console at http://127.0.0.1:7316, manager
ow status             what is up
ow manager stop       wrap up and end the manager
ow down               stop console and bridge
```

A task is a line in `projects.md`, or a sentence in the prompt of the console:

```
- fix the date in the invoice mail | the mail shows the day it was sent | <link to more about it> | #repo shop-api #size S
```

The life of a task: a line in the list, a worker with a worktree and a journal, a review inside, a pull request, a question to you if one is open, the merge by whoever may, the deploy, the proof, your "Done".

**The state is plain files** in `<workspace>/.claude/overwatch`: `projects.md` (your list), `decisions.md` (your answers and rights), `journals/` (what each worker did and what comes next), `ledger.md` and `handoff.md` (the book of the manager). A closed laptop costs nothing: the next manager and the next worker go on from there. While the pool runs, change them on the console or with `ow state-append projects.md "<line>"` and `ow state-edit`: those take the locks that the manager uses. While it is stopped, any editor will do.

**Rights are lines you write** in `decisions.md`, such as `- 2030-01-15 | ALL | GRANT merge-dev: green CI and a review without open points`. The right counts for tasks with the tag `#grant merge-dev`, or for all of them after `ow settings-set merge_dev_default true`. Without it the manager asks. Production is read only, always.

**It needs** macOS, `tmux`, `zsh`, `python3` and a logged-in `gh`. No other package. Everything else in this plugin runs on macOS and Linux with `python3`; on Windows use WSL.

More: [operator](skills/manage/reference/operator.md) for the terminal, [settings](skills/manage/reference/settings.md) for every key, [console and manager](skills/manage/reference/ui-protocol.md) for how they talk, [the console](console/README.md) for how it is built.

## Safety

- The hook refuses a push that rewrites or deletes a remote branch, a command with a token in it, and text that is decoded and run. It catches slips, it is not a wall: protect your main branch on GitHub as well. The rules tell every agent not to look for a way round.
- `prove` refuses a site that looks like production, and `overwatch:screen` puts a read-only fence round a site with other users.
- Console and bridge listen on 127.0.0.1 only. There is no telemetry. What leaves the machine goes to GitHub, through your `gh`, and to Claude, through your sessions.
- A credential you give to the console lands in one file that only you can read; agents get its path.

## Update, and take it away

```
ow manager stop                                      end the manager
ow down                                              stop console and bridge
claude plugin update overwatch@razvanmacovei         the new version (from a folder it is read in place)
ow up                                                start again
```

To remove it: `ow manager stop`, `ow down`, then `claude plugin uninstall overwatch@razvanmacovei`. If the bridge starts at login, run `bin/bridge.sh uninstall-launchd` in the console folder first (`ow paths` prints it). What stays is yours to delete: `~/.config/overwatch`, `~/.local/bin/ow`, `~/Library/Caches/overwatch-ui`, the state folder in your workspace (your list, your answers, attachments, and in `secrets/` the credentials you gave to the console, in plain text: delete those first), and the keys you took over from `templates/settings.json`.

## Change it

The skills are links to `skills/` at the top of the repository, except `manage` and `setup`, which exist only here.

```
python3 -m unittest discover -s tests -p 'test_*.py'      the hooks
node --test tests/workflows.test.mjs                      the workflows
bash skills/manage/bin/run-tests.sh                       the pool, about three minutes
(cd console && python3 -W ignore -m unittest discover -s tests)     the console, about a minute
claude plugin validate .
```
