# Settings

## This machine: ~/.config/overwatch/config

`KEY=value` lines, read and never run. A variable that is already set in the environment wins. `ow init` writes it.

| Key | What it is |
| --- | --- |
| `OW_WORKSPACE` | the folder that holds your repositories; the state folder is `.claude/overwatch` in it unless `OW_STATE` says otherwise |
| `OW_GITHUB_ORG` | the account or organisation of your repositories: without it the pull request links and states lead nowhere |
| `OW_REPO_ALIASES` | short names for repositories, `ui=shop-ui,api=shop-api` |
| `OW_TRACKER_URL`, `OW_TRACKER_PREFIXES` | where a ticket opens (`https://tracker.example.com/browse/`) and which keys are tickets (`SHOP,OPS`) |
| `OW_DEPLOY_REPO` | the folder in which the redeploy worker starts; the workspace when unset |
| `OW_DEV_API_HOST`, `OW_DEV_API_KEY_FILE`, `OW_DEV_API_HEADER` | the API of your test environment for `ow devapi`: address, a key file with mode 0600 (`~/.config/overwatch/dev-api.key` when unset), the header up to the key (`Authorization: Bearer ` when unset) |
| `OW_UI_PORT`, `OW_BRIDGE_PORT` | the ports of the console and the bridge: 7316 and 7317 when unset |
| `OW_UI_DOCKER` | 1: the console in a container |
| `OW_SESSION_RULES`, `OW_FILE_RULES` | 0: no working rules at the start of a session, no short list at the first edit of a file |
| `OW_PROTECTED_BRANCHES`, `OW_MAIN_OK` | branches nobody pushes to directly (`main,master`), and the repositories that are excepted |

## The pool: settings.json in the state folder

Written by the Settings page of the console. The manager changes a key only with `ow settings-set <key> <value>`
and only on the owner's word; that writes a line into `decisions.md`. Keys the console does not know are kept.

| Key | Default | What changes |
| --- | --- | --- |
| `pull_requests` | true | false: a worker stops at a pushed branch and a journal note |
| `merge_dev_default` | false | true: every row a worker is started for has the merge-dev grant |
| `worker_model`, `manager_model` | claude-opus-5-6 | the model of rows without `#model`; the manager's at its next start |
| `max_workers` | 8 | workers at the same time; above five the tests of one laptop queue up |
| `load5_max`, `mem_min_gb` | cores, 6 | when the pool pauses |
| `monitor_minutes` | 15 | the safety net pass; exactly 5 is refused, the prompt cache expires then |
| `digest_time` | 08:03 | the daily digest |
| `quiet_hours` | none | `22:00-07:00`: no timer inside the window, events still wake the manager |
| `review_depth` | light | light: small rows get one reviewer; full: every row the whole review |
| `manager_compact_tokens`, `worker_compact_tokens` | 0 | `--autocompact` for the manager and the workers, 50000 to 900000 |
| `attachment_days`, `shot_days`, `transcript_days` | 30, 30, 0 | how long images you sent, screenshots and transcripts stay. The console deletes the first two, `ow sweep --apply` the last two; transcripts of every session that ran in the workspace, your own too. 0 keeps screenshots and transcripts |
| `auto_staff`, `tracker_cards` | false | the owner edits the file, `ow settings-set` refuses them: take tickets when the pool is empty; workers comment and create tickets |

`ow pass` prints a RE-ARM line when `monitor_minutes` or `digest_time` differ from the timers in the Crons table:
delete the old timer, create the new one, and write `every N min` or `digest HH:MM` into its row.
