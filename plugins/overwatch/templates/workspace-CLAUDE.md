# CLAUDE.md

<!-- For a folder that holds several repositories. Copy it to that folder, fill the brackets, delete this line. -->

This folder is a workspace, not a repository. Each folder in it has its own history and flow.

## Working in a repo

- **Its guide first.** Read the CLAUDE.md or AGENTS.md of the repository from the base branch (`git show origin/main:CLAUDE.md`): a main checkout can be weeks old.
- **One worktree per task.** `git -C <repo> fetch origin`, then `git -C <repo> worktree add --no-track .claude/worktrees/<name> -b feat/<name> origin/<base>`, and check `pwd` before the first edit.
- **The main checkouts are shared by all sessions**, so they are read only: `fetch`, `log`, `show`, `grep` and `worktree add`.
- **The machine is shared too.** Start tests, lint and builds with `heavy <command>`, which waits for a free place, and give them two workers. Full suites and builds belong to CI.
- **Few commits, one per area**, each with a body.
- **A changed screen** is opened in a browser, in both themes, and each picture is looked at.
- **Green counts when the lane that covers the change really ran, and merged is not live.**
- **After the merge** remove your worktree without `--force`: a refusal means work that is not committed. The worktrees of other sessions are theirs.
- **The same mistake twice** goes into `Known pitfalls` of that repository's guide.

## Keys and passwords

They live in [folder outside every repository], one file per secret, readable only by the owner. Notes and documents hold the path, never the value.

## What is where

- `[repo]`: [what it does, what it talks to, its base branch when that is not main]
