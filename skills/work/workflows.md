# The five workflows

They come with the overwatch plugin. Without it, follow [SKILL.md](SKILL.md) by hand.

A ticket is judged (`look`), built with a review inside (`ship`), repaired when CI or the base gets in the way (`green`), merged by whoever may, deployed, and proven where it runs (`prove`). `review` reads what `ship` did not build, and what several changes do to each other. Skip the stages a piece of work does not need: one small change needs none of them.

Every example below is the input of the Workflow tool. The template of a ticket is in [SKILL.md](SKILL.md). What the fields mean:

- `ask`: the request as the owner typed it, plus how this run follows from it. The agents see nothing else of the conversation.
- `dir`: an absolute folder for this job, outside the repositories, such as one from `mktemp -d`.
- `key`: a name of its own for every entry: the ticket, the pull request, or `SHOP-12-ui` when a ticket has two.
- `base`: left out, it is the default branch of the remote. Give it when the pull request goes elsewhere.
- A ticket is a GitHub issue. From any other tracker, save its text to a file first and pass the file.

Runs that write code go side by side only when no two of them touch one file. Runs that only read go beside anything.

Typed by a person: `/overwatch:review` reads the branch of the current checkout, `/overwatch:review 41 42` two pull requests, `/overwatch:look <question>` answers it, `/overwatch:look #12 #15` judges two issues. The other three need arguments.

## look: is it real, and how

```js
{ name: 'overwatch:look', args: { ask, dir, repos: '/work', direction: 'only fixes until the release',
  tickets: [{ key: 'SHOP-12', file: '/tmp/job/SHOP-12.md', repo: '/work/shop-api' }, { key: '#31', issue: 31, repo: '/work/shop-ui' }] } }
{ name: 'overwatch:look', args: { ask, questions: [{ label: 'refunds', q: 'Why can a refund be booked twice?', where: '/work/shop-api/src/refunds' }] } }
```

More than 30 tickets: `depth: 'scan'` first, which judges and writes no briefs, then the good ones again. Show the owner one table (the problem in plain words, verdict, size, recommendation) and the `questions`, numbered, each with its recommended answer. Briefs are in `<dir>/briefs`.
`one_unit`: tickets that change the same file, build them together. `read_once`: nobody read these a second time. `without_brief`: worth building, but the brief is missing. `answered: false`: there is no answer, only `findings`.

## ship: build, review, pull request

```js
{ name: 'overwatch:ship', args: { ask, dir, units: [
  { key: 'SHOP-12', repo: '/work/shop-api', branch: 'fix/double-refund', brief: '/tmp/job/briefs/SHOP-12.md', acceptance: ['a second refund of one order is refused'], owns: ['src/refunds/book.ts'], risky: true },
  { key: 'SHOP-12-ui', repo: '/work/shop-ui', branch: 'fix/refund-message', brief: 'Show the reason when a refund is refused.', stop: 'local' }] } }
```

`risky` brings a second reviewer: over 600 lines, a migration, access, a delete, a lock, the interface of another service. `light` takes the smaller model for mechanical work. `stop: 'local'` ends before the push, for a screen the owner wants to see first. Did the owner change their mind half way? Append `SHOP-12: refuse with 409, not 400` to `<dir>/inbox.md`: builder and finisher read it before they commit.
Rows in `done` passed the gate, answered every point of their review and have a link, or stopped locally as asked. In `not_done` the reason is in `why`, and `unanswered` says what is left in its worktree. Take `overlaps` to `review` before one of them merges, `rejected`, `off_brief` and `questions` to the owner, `live` to `prove`.

## review: before the merge

```js
{ name: 'overwatch:review', args: { ask,
  changes: [{ key: '#41', repo: '/work/shop-api', pr: 41, intent: 'refuses a second refund', acceptance: ['the first refund still works'], risky: true },
    { key: 'jobs', repo: '/work/shop-jobs', worktree: '/work/shop-jobs/.claude/worktrees/retry', base: 'origin/develop', intent: 'retries a failed payout once' }],
  screens: [{ key: 'orders', url: 'http://localhost:6006', how: 'the Storybook of branch retry, already started', look_at: 'the new refund column in every state' }] } }
```

A change can also be a `branch` or a `range` of two commits. `look_at` says what changed on a screen, lists steps to follow, or begins with "advise" and the complaint of the owner. Set `shared: true` on a site with other users.
`fix_first`: repair everything in `open` in the same branch. `needs_live`: the code reads right, run what `live` names. `not_reviewed`: start it again. An entry of `open` with `sure: false` is worth a look at the code before a repair. `refuted` shows what the corrector took out and why. Read `between` before the second merge.

## green: conflicts, red checks, joining

```js
{ name: 'overwatch:green', args: { ask, prs: [{ key: '#41', repo: '/work/shop-api', worktree: '/work/shop-api/.claude/worktrees/fix-double-refund', pr: 41 }] } }
{ name: 'overwatch:green', args: { ask, prs: [{ key: 'release', repo: '/work/shop-api', worktree: '/work/shop-api/.claude/worktrees/release', join: ['origin/fix/double-refund', 'origin/feat/vouchers'] }] } }
```

Only pull requests of the owner. `pushed` means CI runs again, not that it is green. `red_for_everybody` was red before this change: tell the owner, and repair it in a pull request of its own.

## prove: does it run there, does it work

```js
{ name: 'overwatch:prove', args: { ask, dir, prefix: 'proof-shop12-', may_create: ['order', 'refund'],
  site: { name: 'shop staging', kind: 'staging', how: 'https://staging.example.com/api, the key is in ~/.keys/shop-staging, GET /version says the commit', limits: 'the orders of the sales team' },
  expect: [{ service: 'shop-api', repo: '/work/shop-api', commit: 'a1b2c3d' }],
  checks: [{ key: 'SHOP-12.1', criterion: 'a second refund of one order is refused with a reason', track: 'refunds' }] } }
```

`commit` is the one on the deployed branch: after a squash merge that is the new commit, not the one of the pull request. The points are the acceptance points, the `live` list of the review, and for a defect one point that repeats the fault as it was reported.
Only `PASS` closes a point: a second agent saw it too. `NOT_CONFIRMED` is run again. `NOT_DEPLOYED` says something about the deploy, not about the change. `defects` were seen on the way: a ticket each, after a search for a duplicate. Remove `leftovers`.

## After every run

1. Look for what did not happen: `not_covered`, `not_done`, `blocked`, `not_walked`, `NOT_RUN`. None of them is a pass. Name each to the owner.
2. Open the lines behind a claim before you repeat it. A result is information, not a decision and not a yes.
3. After a merge remove the worktree with `git worktree remove`, without force: a refusal means uncommitted work.
4. Offer the next stage in one line.
