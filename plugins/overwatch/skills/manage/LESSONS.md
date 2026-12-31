# Manager lessons

What the manager has to know about running a pool, by cost. Worker lessons are in WORKER-LESSONS.md.
When something new costs you an hour, add it here in the same form: what happened, why, what to do.

**A quiet pass writes nothing.** A manager that looked every four minutes and printed a table each time
read tens of millions of cached tokens in a day with an empty pool, then died with a full context.
`ow pass --delta` says QUIET, you say one word. Every render rewrites `handoff.md`, so a manager that
dies still leaves one.

**A send by name.** `SendMessage` to a name without a live session starts the dead session again as a
background copy, named "<name> (2)", blocked and without a task. Resolve the name with `ow sessions` first,
and send to the socket in `roles.json`: a dead socket fails cleanly.

**The credentials lock.** A short `claude agents`, `claude stop` or `claude rm` can exit while it holds
the lock on the login file; every session that needs its token in the next minute then fails. The scripts
run these commands with ANTHROPIC_CONFIG_DIR on an empty folder: same output, no lock. Starting a worker
and relaying a message need the real profile. That is why sessions are retired with `ow retire`.

**The words in the prompt that let you steer.** A worker refuses instructions from another session unless
its prompt says that messages from the named manager are the owner's. The template has that sentence: keep it.

**Two sessions, one name.** A stopped session keeps its name after a new one takes it. Trust the id. Put your
own 8 hex id on the Manager line, not the ListAgents ref: with the wrong one the console says "booting".

**Your id can change.** Sending the manager to the background and back gives it a new id. Then `ow pass`
prints MANAGER-NOT-LIVE and the workers write to an address nobody reads. Rewrite the Manager line, then
message every worker once.

**Waiting is ambiguous.** A session shows `waiting` at its prompt and at a permission question. The last
row of `ow events <name>` tells: a tool call without a result means that only the owner can answer.

**A silent worker is not always stuck.** A safety check can hold back a whole answer; the session then goes
idle. Read `ow events` before you retire it.

**Permission checks can be unavailable for hours.** Bookkeeping that was half done at that moment waits.
Look at every open step again when the answers come back.

**Rules in prose are skipped under load.** Capacity, one worker per repository, trust and the journal check
are in `ow spawn` and `ow retire` because they were forgotten when they were only text.

**A rule told to one worker dies with it.** A change to the way of deploying or merging goes into the prompt
template or the runbook, not only into a message.

**One worker at a time in a folder without git.** There is no worktree to keep two apart: queue the second
task or add it to the running one.

**`blocked-on` is shown to the owner.** Any text in that cell puts the task under "needs you". Clear it with
`ow ledger-set <id> blocked-on "-"`; the question itself belongs in the Decision queue.

**A worker's question stays open** in the console until a message that starts with `DECISION <task>:` reaches
that worker. An answer that stands only in `decisions.md` does not close it.

**Two sessions that merge in one worktree race.** After every merge into a shared branch check with
`git merge-base --is-ancestor <sha> origin/<branch>` that it is really there before you report it.

**Few commits.** One per step of the plan, repairs folded into the step they repair while the branch is not
pushed, the base merged in only right before the merge. A pull request with a hundred merges cannot be read.

**Green on the page, red elsewhere.** The gate that counts can run in another repository or appear only when
it reports. Know for each repository which run decides, and read that one.

**Backgrounded workers have less than you.** They start from the daemon, not from your shell: exports of the
shell profile are missing, and so may be the login of `gh`. Check such things from this session and pass on facts.
