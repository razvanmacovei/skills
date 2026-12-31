# Worker lessons

Traps earlier workers fell into, most expensive first. Trap, then the way out. The manager adds a
line when a new one costs somebody an hour.

1. A background session that meets a permission prompt hangs for good, and messages do not reach it.
   What triggers one: a recursive search over a repository root, piped or chained shell commands
   outside the allowed set, entering a worktree through a tool that asks. Keep to the shell hygiene
   of the protocol.
2. More than about five sessions on one machine wait for each other: linters take a lock on the
   whole machine and the runners of CI queue up. Lint and full suites belong to CI.
3. A review is not a stopping point. Repair, gate, pull request and PR-READY follow in the same
   turn; a worker that ends its turn after printing the findings sits idle until somebody looks.
4. The premise of a ticket is wrong more often than one thinks. Check it against the pinned version
   and the running system before you build.
5. A process you started in the background outlives you. Look for orphans by id before you end.
6. A tag that moves (`dev`, `latest`) can change in the middle of a deploy. Deployed means that the
   service itself reports the commit.
7. Two pull requests merged minutes apart with the same migration number turn the base red. Look at
   the current base right before the merge.
8. A pipeline that is run again after its branch was deleted runs nothing and reports success.
9. "Zero rows" and "the query failed" look the same to a script that pulls numbers out of text.
   Parse the answer and check the exit code, and never let an error message satisfy a success test.
10. An exit code read behind a pipe is the exit code of the last command in it.
11. A test that measures time starts again with every deploy. Agree on a TESTING window first.
12. A secret that did reach your output is reported to the manager at once, without the value, so
    that the owner can replace it.
13. For a mutation check copy into a new folder from `mktemp -d` and leave it there: where
    `rm -rf` is denied, cleaning up costs a turn.
