---
name: setup
description: "Set up overwatch on this machine, check an installation, or explain how its parts fit together: working rules, workflows, the pool of background sessions, the console. Use when somebody has just installed the plugin, asks how to begin or what to configure, or when `ow`, the console, the manager or a worker does not start."
argument-hint: '[check]'
metadata:
  internal: true
---

# Set overwatch up

You do the setting up, the owner answers a few questions and gives the rights. Every step can be run again: nothing here overwrites a file that exists.

`${CLAUDE_PLUGIN_ROOT}/README.md` explains what the parts are, how they work together and where each file lives. Read it first when the owner asks how something works, or before you change something.

With the argument `check`: run `ow doctor`, explain each FIX and note line in one sentence, offer to repair them, and stop. "ready, without the pool" is a complete setup when the owner wants only rules, workflows and skills.

## 1. What do they need?

Rules, workflows, reviewers and skills work since the installation. The pool is for people who keep several tasks going at once; it needs a Mac. Ask in one message, with a default for each, only what you cannot find out yourself:

1. The rules and workflows alone, or the pool too?
2. The folder that holds the repositories (look for one: `~/code`, `~/src`, `~/Projects`).
3. The GitHub account or organisation (`gh repo view --json owner` in one of them).
4. The tracker: GitHub issues, or an address and its ticket prefixes.
5. May workers open pull requests? May the manager merge into a development branch? The default is yes and no.

## 2. Personal rules

- Many plugins, skills or MCP servers already here? Offer the `tune` skill first: overwatch on top of a full context makes it slower, not better. Another plugin that brings rules to every session is switched off, or this one is.
- `~/.claude/CLAUDE.md` is missing: show `templates/CLAUDE.md`, let the owner strike what is not them, write it. It exists: change nothing, propose at most three lines it lacks.
- What belongs only to them and should reach every session, such as the language or who may merge, goes into `~/.config/overwatch/session.md`. It is added to the working rules by itself.
- For the folder of repositories: `templates/workspace-CLAUDE.md`. For a repository without a guide: `templates/repo-CLAUDE.md`, filled from its CI and its README, one page.
- Permissions: show `templates/settings.json` and say what it does: auto mode as the default, and a list of commands that are always refused. Merge it into `~/.claude/settings.json` **only after a yes**, and keep every key that is there. The settings of a project cannot switch auto mode on.

Without the pool this is all. Go to step 5.

## 3. The pool

```
ow doctor                       what is missing
ow init <folder>                config and an empty state folder
ow link                         ow in every terminal
```

- Programs that are missing: `brew install tmux gh`. The login (`gh auth login`) is typed by the owner.
- Fill `~/.config/overwatch/config`: `OW_GITHUB_ORG`, `OW_TRACKER_URL` and `OW_TRACKER_PREFIXES`, `OW_REPO_ALIASES` for long names, `OW_PROTECTED_BRANCHES`. All keys: `skills/manage/reference/settings.md`.
- Trust: background sessions refuse a folder in which Claude Code was never started. For the workspace and each repository that will have a row, the owner runs `claude` there once and accepts. Do not write that flag yourself: it is their consent.
- A test environment that workers may deploy: fill `redeploy.md` in the state folder with the owner. Until then nobody deploys.
- The answers to question 5: no pull requests is `ow settings-set pull_requests false`. Merging into the development branch is `ow settings-set merge_dev_default true`, and the owner writes the `GRANT merge-dev` line with its terms into `decisions.md`.
- `max_workers`: 3 for the first days, on the Settings page or with `ow settings-set max_workers 3`.

Repeat `ow doctor` until it says `ready`.

## 4. The first task

1. Choose with the owner one small real task. Add it to `projects.md` in the state folder (`ow paths`), under `## Active`: `- fix the date in the invoice mail | the mail shows the day it was sent | https://github.com/... | #repo shop-api #size S`.
2. `ow up` starts the bridge, the console and the manager. Give the owner the address, http://127.0.0.1:7316, and one sentence each on the prompt, on "needs you" and on the task page.
3. A manager needs a few minutes for its first line: `ow manager status` says `booting`. Then the task gets a worker, within one pass.
4. Show how to stop: `ow manager stop`, then `ow down`.

The manager runs in a session of its own. Do not become the manager here, and do not start a second one.

## 5. Show that it works

Say what you saw, line by line, not that it should work:

- the rules arrived: a new session of Claude Code in a repository, asked "which rules of overwatch do you have?", names them
- `/overwatch:look why does <something real> work the way it does?` in a repository returns an answer with file and line
- with the pool: `ow doctor` ends with `ready`, `ow status` shows bridge, console and manager, and the page opens

Then hand over in five lines: what is set up, what they type every day, what they still have to do, where the settings are, how to switch parts off.

## When something does not start

| What you see | Why, and what to do |
|---|---|
| `ow: command not found` in a terminal | `ow link` was not run, or `~/.local/bin` is not in the PATH |
| `/overwatch:...` is unknown | `/reload-plugins`, or a new session. `claude plugin list` shows whether it is enabled |
| Rules do not arrive | `python3` is missing, or `OW_SESSION_RULES=0` in the config |
| `Workspace not trusted` | the owner starts `claude` in that folder once |
| The console does not open | `ow status`; the last lines of `~/Library/Caches/overwatch-ui/ui.log`; another program on the port: `OW_UI_PORT` |
| Links to pull requests lead nowhere | `OW_GITHUB_ORG`; without a logged-in `gh` their states stay empty |
| `booting` for more than 15 minutes | `ow manager attach` and look: usually a question only the owner can answer |
| Tasks wait, no worker starts | `ow capacity` (load, memory, number of workers), `ow doctor` (trust), `ow overlap` (shared files), then `ow spawn "<row>" --dry-run`, which names the reason. Not `ow pass`: that one belongs to the running manager |
| Two managers | `ow manager status`; end the one in the other terminal with `/overwatch:manage wrapup` |
| After an update of the plugin the bridge is gone | `ow up`: it writes the launch agent again |
