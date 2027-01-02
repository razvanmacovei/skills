# Changelog

What changes for somebody who uses the skills or the plugin. The numbers are the versions of the `overwatch` plugin, the newest first. A skill copied alone has no number: go by the date.

## 1.3.1 (2027-01-02)

- **Pool**: `ow done-gate` also sees "NOT LIVE" for a repository whose name ends in `deploy`.

## 1.3.0 (2027-01-02)

What you may notice after the update:

- **Skills and rules no longer speak of tickets.** Work is a request, a change or a task. `look` takes `tasks` instead of `tickets`, each with a `text`, a `file` or a GitHub `issue`. Only the pool can still be connected to a tracker.
- **A small code change is done when it was seen working**, not when its checks are green. Documents, tests and CI alone still need only the checks.
- **Descriptions begin with when to use a skill**, so that the words survive when Claude Code shortens the list.

Added:

- **work**: what to do between the merge and the proof, a second look after ten minutes, and what to do when a release goes wrong. The pull request says what a revert does not bring back.
- **proof**: a page for apps on a phone, `mobile.md`.
- **platform**: releases to an app store, tests that come and go, and a search for secrets before a push.
- **backend**: webhooks.
- **landing**: the head of the page is part of the proof.
- Money or messages going out and a store release now make a change risky.

Repaired:

- **review**: a critical finding can no longer be turned into a nit. What the corrector makes smaller is listed in `lowered`, with the reason.
- **ship**: a risky change with repairs is read once more as a whole before the push.
- **"Is it live?"** goes to the skill `proof`. Before, it could end at the workflow `prove`, which refuses production.
- **Hook for tokens**: also knows live keys of Stripe, webhook secrets, Supabase keys and temporary AWS keys.
- **Pool**: `ow done-gate` takes only a clean `LIVE <repo> <sha> deploy #<pr>` line, or an older documented form, as proof. "NOT LIVE", or a remark on the line, is a no, and the line is shown as the reason.

## 1.2.6 (2026-12-31)

- **work**: a vague wish becomes a clear request first. The agent finds out what it can. A small one it builds and says what it assumed; otherwise it sends one message with the open questions, a recommended answer to each, and what is not part of it.
- **work**: a new page, `diagnose.md`, for defects whose cause hides: one command that shows it, a short list of causes, one ruled out at a time.
- **work**: no force-push on any pushed branch, as the hook of the plugin already has it.
- **All skills**: rules that were said twice are said once, and numbers that disagreed now agree. A figure on a page starts when a third of it is in view, a rule that must never be broken becomes a hook, and the end card of a film has at least 2.5 seconds.
- **Pool**: a worker stops after three failed attempts, not two, and no longer holds a wait of more than ten minutes.

## 1.2.5 (2026-12-31)

- **`ow` in a terminal**: with two copies of the plugin installed it starts the one that is switched on. Run `ow link` once more to get it.

## 1.2.4 (2026-12-31)

- **work**: reads the principles of a project before it builds, often in `docs/PRODUCT.md`, `docs/DESIGN.md` and `docs/SECURITY.md`.
- **proof**: follows the `verify` skill of a project, and offers to write one when there is none.

## 1.2.3 (2026-12-31)

- **Hook for pushes**: a script written with `cat >>` and run in the same command is read again, and a `#` right behind a bracket no longer hides what follows it.

## 1.2.2 (2026-12-31)

- **Hook for pushes**: reads every file that `tee` writes, and comments after a continued line.
- **Hook for decoded text**: also sees commands run from Perl and Ruby in double quotes.

## 1.2.1 (2026-12-31)

- **Hook for pushes**: reads scripts written with `tee`, or run under another path than the one they were written to.
- **Hook for decoded text**: also sees `subprocess`, `child_process` and their relatives.

## 1.2.0 (2026-12-31)

What you may notice after the update:

- **The bridge of the console wants a token.** It is made at the first start. Run `ow up` once after the update: it starts the bridge and the console again.
- **`WAIT-UNTIL` takes six fixed checks and no shell command.** Anything else is shown to the manager and never run. The list is in `WORKER-PROTOCOL.md`.
- **`ow sweep --apply` keeps transcripts** unless you set `transcript_days`. Before, it deleted those older than 30 days, also of sessions you started yourself.

Repaired:

- **overwatch**: the state folder stays out of git, credentials included. The hooks no longer refuse harmless text that mentions a forced push, nor the reading of decoded data, and an apostrophe in a comment no longer switches them off. The scripts no longer load Python files from the folder they are started in.
- **work**: a new branch no longer follows the target branch, so a plain push cannot land there. A failed download may be tried again once.
- **dream**: works on Linux, and finds the memory from a worktree or a subfolder.
- **tune**: servers are turned off in `/mcp`, which keeps their login.
- **app-video**: installs in a folder with spaces or accents in its name, and follows the frame rate of the film. The description says that the picture is always 16:9.

Added:

- **README**: the six steps of the picture, one by one.

## 1.1.1 (2026-12-31)

- First version in this repository: twelve skills and the `overwatch` plugin.
