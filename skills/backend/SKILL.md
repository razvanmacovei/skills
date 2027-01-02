---
name: backend
description: "Use to write or change server code: APIs, services, jobs, webhooks, databases, migrations. Rules that make it hold in every state, for every caller and on every replica."
---

# Backend

For services, APIs, jobs, queues and databases. How a change is built, deployed and proven live is in the `platform` skill, the road of a change in `work`. Before a risky change merges, an agent that did not write it reads it.

Open [traps.md](traps.md) when a value arrives different from what was sent, when a row, an event or a log line is missing, when a loop runs and does nothing, and before you trust a test that uses a mock or an invented fixture.

## Short list

- Check the request against the code of the base branch before you build. It may be fixed already, name the wrong cause, or ask for something that exists under another name.
- Look for every path that reaches the same write: create, edit, clone, restore, bulk, retry, import and each background loop. A guard in one handler leaves the others open.
- For each value you read, decide what happens when it is missing, empty, zero, still pending, refused, or written by an older version. A read that failed is an error: it never becomes an empty list, a zero or a 404.
- A field keeps the same JSON type whatever the handler answers, errors and rare cases included. In a patch, absent, null and zero are three different requests.
- When a field passes through a service in the middle, open the typed struct there. It drops a field it does not know and reports nothing.
- Never edit a migration that has run anywhere: the runner skips it by name, or stops because the checksum differs. Add a new one that holds on a table full of rows while the old code still runs.
- A mutex or a map in memory guards one replica. Between replicas use a unique constraint, a conditional update or a lease in the database.
- A create reserves things: machines, addresses, locks, files, rows. For each, find the line that gives it back, also when the create fails halfway or is cancelled.
- A cleanup job ships switched on, with limits that cannot be forgotten. Behind a flag that defaults to off it reports success and deletes nothing, for months.
- Break the new code on purpose and watch the new test go red. A test that stays green never reached your change.

## How a change is made

1. **Check the premise.** Open the lines the request names, on a freshly fetched base branch, and reproduce the fault or read the path that leads to it. Search for the capability (the route, the setting, the job name), because a function without callers does not prove that the feature is missing. "Fixed in commit X" counts when X is an ancestor of the branch you look at. Done when one sentence names the fault and its line, or says that the request is wrong.
2. **List the doors.** Search for the write itself: the table, the client call, the status value. Name each path that reaches it, and say for each whether your change covers it. For a bug, search for the symptom too: the same error code often has a second cause. Put the rule where all doors pass, and extend the door that exists before you build a second one beside it.
3. **Walk the states.** For each value the change reads:

   | State | The question |
   |---|---|
   | missing or failed to load | Does the caller learn that it is unknown? |
   | empty, zero, false | Is this a real answer here, or the default of the language? |
   | pending | Does a loop that sees the half-made object treat it as finished, or as garbage? |
   | refused | Does the refusal name the way out? Which legitimate request does the guard also stop? |
   | written by an older version | Is the new column null on every old row, and what does the code do then? |
   | the process is killed right after | Who picks the work up, and does it start over or go on? |

4. **Write the test that is red.** It enters through the door the user takes, fails for the reason that was reported, and only then comes the fix.
5. **Ask about the others.** An older client sends the request without the new field: it keeps its old meaning. During a rollout the old and the new version run side by side on the same rows: neither may write what the other cannot read.
6. **Follow the value to its last reader.** A new setting is often dead in two places, where it is computed and where the caller throws the result away. The change is done when you have seen the effect at the far end, not when the row is right.

## Contracts between services

- Decode the response in a test into the type the real consumer uses, once per branch of the handler. A test that looks for a substring passes on an object and on an array alike.
- Decide per field how it is cleared, and test all three: key absent, key null, key with the zero value. A list that replaces the stored one on `PATCH` needs separate add and remove calls, or the first careless client wipes it.
- A flag that is left out when false ("omit when empty" does that) reads like an older server that does not know it. When the reader has to tell the two apart, send false always, or pin with a test what absence means in this version.
- After adding a field, compare the set of keys at the source with the set of keys at the far end. A route that copies the body through needs no change; a typed one needs the field at every hop.
- An empty collection is `[]` or `{}`, never null. A page that was cut says so, and a limit above the maximum is refused or reported, because a caller who counts the first page gets a wrong number without an error.
- The error body has one shape everywhere, with a stable code for programs and a sentence for people. The message survives each hop: a proxy that turns every failure into its own 500 hides the cause.
- Choose the status by what the caller, the client library and the proxy in front do with it. Permanent conditions get a 4xx, or 501 for a feature this installation lacks. 503 means "try again", and a proxy may retry it or take the replica out of rotation. A proxy that is set to count 503 as a sick replica takes all of them out, one after another, and soon every endpoint fails: there, answer 503 only when leaving the rotation is what you want.
- Work that goes on after the answer returns 202 with something to ask about later. A timeout on your side is "unknown", so the retry has to be safe.

## Data and migrations

- Test a migration on a copy with rows, including rows that break the new rule. On a fresh database everything passes.
- Order for a change the old code would not survive: add the nullable column, deploy code that writes both, backfill, deploy code that reads the new one, drop the old one in a later release. Say in the pull request which release does which step.
- An `ALTER TABLE` that waits for one long transaction makes every later query wait behind it. Set a lock timeout, and retry the migration when it runs out.
- In Postgres, add a constraint to a big table as `NOT VALID` and validate it in a later transaction, because the first one keeps its lock until it commits. Build indexes `CONCURRENTLY`, outside a transaction, and check afterwards that the index is valid.
- A new allowed value goes into the constant and into the database constraint in the same change, best built from one list. Otherwise the insert fails at runtime, and a caller that only logs the error loses the row.
- A backfill runs in batches, can be started again, writes only rows still in the old state, and counts what it skipped and why.
- Two branches that both take "the next number" pass alone and collide on the base branch. Name files by a UTC timestamp, or check the numbers again just before the merge. Follow the newest files in that directory.
- Removing a model: search its table name in the old migrations as well. They still run on every fresh database.

## Two at once

- Read, decide, write is a race. Put the condition into the write (`UPDATE ... WHERE status = 'ready'`) and look at the number of rows it changed.
- Give each create an idempotency key, or a unique constraint on what makes it the same. Derive the names of outside resources from the id, so that a retry finds the first attempt.
- A cancel can arrive while the start is still in flight. Record it durably, check it after every step that takes time, and make the last write conditional, so that the late success of the start does not overwrite it.
- Claim work with an owner and an expiry, renew it while the work runs, and check it again before the final write: a worker that was paused comes back believing it still owns the job.
- A queue delivers again after a crash. The handler goes on from what it recorded. State that is captured as "the way back" is captured once, because a second capture records the half-changed state.
- A round with a limit takes the same first rows every time when they keep failing. Order by the last attempt, push a failed row back with a delay, and count how long the oldest row has waited.
- One slow object must not hold the round: a time limit per object, then the next one.

## Events from outside

For webhooks of payments, sign-in, subscriptions and the like.

- Check the signature on the raw body, before anything parses it: a body that was read and written again no longer matches. An unsigned request changes nothing.
- The same event comes twice, late and out of order. Store its id under a unique constraint, and read the current state from the provider instead of trusting the order.
- Store it, answer, then work. A slow answer counts as a failure, and the provider sends it again.
- Some events never arrive. A job that compares with the provider finds them.
- Test four: twice, in reverse order, with a wrong signature, and one that is missing.

## What is created is given back

- Write two columns: what the create takes, and the line that releases it. Check them for the normal delete, the failed create, the cancel, and the delete of the parent.
- Delete outside things first and the row last. When the row goes first, nothing knows any more what is left behind, and a second delete answers 404.
- A delete that returns 202 needs a visible state for "still deleting" and "stuck", and a way to try again.
- A sweep that deletes needs positive proof for each object: known owner, older than a grace period, absent in a complete list. Refuse to act when the list is shorter than it can be, since one partial answer from an API would otherwise delete the living.
- Seeds and auto-installers bring back what a user removed when they act on "there is no row". Record that the seeding was done, or offer "disable" and keep the row.

## Access and secrets

- Check the right where all doors pass, and test with a caller who lacks it, on every variant of the route: a filter applied on one code path is skipped by the query parameter that selects the other.
- A header that names the user counts only when your own proxy sets it. Strip it from every incoming request first.
- Keep secrets out of logs, error texts, event rows, process arguments and URLs. A redaction that fails to find its path removes the parent, it does not pass the value through.
- A missing key stops the process at start. A service that invents a random one starts fine and can read nothing that others wrote.

## Flags

- "Off by default, so it is safe to merge" also means nobody has ever run it. Switch it on in a test that comes in where a user does, with nothing stubbed between the flag and the effect.
- Say in the pull request who switches it on, where, and when the flag goes away. Read it the same way on every replica.

## Logs, metrics, errors

- An error text answers three questions: what was refused, which object and value caused it, what to do now. "Pool exhausted" for a service that did not answer sends people to the wrong team.
- Each early return in a loop logs its reason, and each round writes one line with counts: seen, changed, skipped, failed. Without it, "found nothing" and "never looked" are the same silence.
- A gauge that a sweep fills is absent until the first round and exists only on the leader. Alert on absence separately, and aggregate over replicas.
- Health that reads a stored row needs the age of that row beside it. When you retire a check, delete its rows, or the last verdict stays on the screen for good.

## Tests that prove

- Copy the file, break the code, prove with a diff and a build that the file changed and still compiles, before you read the test result: a replacement that matched nothing, or a result that did not compile and nobody saw it, can leave the test green. See a named test fail, restore the copy, prove the restore. `git checkout` would take your own uncommitted fix with it.
- One guard at several call sites: remove it from one and expect only the tests of that one to fail.
- Take fixtures from a captured answer of the real system. When you invent the format, code and test agree with each other and with nobody else.
- What a mock cannot judge (constraints, JSON decoding by the other side, merge semantics of an API, transactions) gets one test against the real thing.
- Find your new test by name in the CI log. Tags, name filters and hand-kept lists skip it and stay green.
