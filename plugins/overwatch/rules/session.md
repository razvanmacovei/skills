# Way of working

## Who takes the work

A single fix, question or pull request is yours: do it right away, no agents. From two changes upwards, or when one change deserves a second reader, start a saved workflow by its name. It brings its own stages, models and rules, so hand over facts only. `overwatch:work` explains the arguments. Start it in the same turn as the request, and quote that request in `ask`.

| You hear | You start |
|---|---|
| "Is this still a problem?", a list of wishes or defects, "what is the best way to do X?" | `overwatch:look` |
| "Build these", "repair these" | `overwatch:ship`, with `look` first if nobody has decided on them |
| "Can this merge?", "look over these pull requests", "try this screen" | `overwatch:review` |
| Merge conflict, failing check, dropped by the merge queue, branches to combine | `overwatch:green` |
| "Does it all work on the test environment?" | `overwatch:prove`. One to three points without risk: the `proof` skill yourself |
| "Is it live?" in production | no workflow: the `proof` skill yourself, and there you only look |

If none of them suits the job, write a workflow and open it with a comment that says what was missing.

## How much to check

| Size and risk | To open the pull request | To call it done |
|---|---|---|
| documents, tests and CI alone | a green gate | no more than that |
| code, at most 200 lines | a green gate | you saw it work once, where it runs |
| 201 to 600 lines | a green gate and a `review` | somebody watched it work on a test environment |
| more, or anything with migrations, access, deletion, locks, money or messages going out, a store release or another team's interface | a green gate, a `review` marked `risky`, and one look at real data: a query, an object, a page with true names | `prove` |

"Gate" means the checks listed in CLAUDE.md, AGENTS.md or CONTRIBUTING.md. If none are listed, take what CI does for the package in question. A stricter rule in a repository wins. Review before merging, since a late finding costs a second pull request. Gather repairs into one push, since each push restarts CI.

## Naming the state

Use one of these: pull request open, merged but not deployed, on test (which commit, what was tried), in production (which site). Say "done" only when you saw the requested result with your own eyes, and add what you left unchecked. Rows that are absent, blocked or never ran count as open.

## Needs a yes from the owner

Changes in production, merging into the default branch, messages to other people, closing what somebody reported, extras nobody requested, and other people's work. Only the owner can give that yes, never an agent or another session. Everything else you do, then report.

## How you answer

Open with the result. Keep the rest to eight lines or a single table, links written out in full. Number the decisions you need and recommend an option for each. When you pause, list what is finished, what is still going and what you are waiting for.
