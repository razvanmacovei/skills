---
name: proof
description: "Use for \"is it live?\", \"does it work?\", \"is it done?\", after a deploy or an app build: which version really runs, each point tried like a user would, every pass doubted."
---

# Proof

A proof is something that would look different if the claim were false. Green tests show that the code does what its author thought of. This is about the running thing.

For one to three points do it yourself, as below. With the overwatch plugin the workflow `overwatch:prove` does it with separate agents, one who tests and one who doubts: take it for more points and for anything risky, never for production.

## 1. Write the points

Take the points the request asked for, plus one that repeats the fault exactly as it was reported. Each is a sentence somebody can observe, with a number where there is one: "a second refund of one order is refused with 409 and a reason", not "refunds work".

Say for each, before you try it, what you would see if it were broken. If you cannot say it, the point is not testable yet.

## 2. Ask what runs there

- Read the commit or the image digest from the running service, on every replica and more than once behind a load balancer. A tag, a manifest and a green deploy job say what somebody wanted.
- `git merge-base --is-ancestor <commit> <running>` after a fetch. After a squash merge the commit on the target branch is a new one.
- An app on a phone or a simulator answers differently: [mobile.md](mobile.md) says how to read its version, what to try there, and what a simulator cannot show.
- It is not there, or you got no reading? Stop. Testing an old version proves nothing.

## 3. Try each point

Has the project a skill that says how to start and try it, often called `verify`? Follow it. If there is none and you had to find out how to start the thing, sign in or make test data, offer to write that down as `.claude/skills/verify/SKILL.md`, without passwords: the next proof then begins where this one ended.

1. Record how things are now.
2. Do what a user or a client of the product does, through the same address.
3. Ask the system afterwards with a separate read. The reply to your own write only shows what was promised.
4. Go one step aside: something that has to be refused, nothing at all, twice at once, another entrance.
5. Keep the exact answer, the time and the place in a file.

Names of what you create begin with one prefix, and only things with that prefix are changed or removed. Clean up, and list what is left. On production you only look, unless the owner said yes to that one command.

## 4. Doubt it

| It looks like a pass | What it may be |
|---|---|
| no output | the search was too narrow, the file is not there, the command failed silently. Search for something that must be found |
| exit code 0 | the code of the last command in a pipe |
| the job is green | it was skipped, or it tests something else |
| "no errors in the log" | which log, which period, how many lines? |
| it works on the page | the cache, an old tab, your own rights as an administrator |
| it works now | once. A race needs many tries, an expiry needs the time to pass |
| the test passes | would it fail without the change? Take the change out once and look |

For a screen, open the picture you took. For more than a small change let somebody who did not build it read the evidence and look for themselves.

## 5. Say it

One row per point: the point, what was seen, the verdict, the evidence.

- **PASS**: seen, with a quote of the answer.
- **FAIL**: seen to be wrong.
- **BLOCKED**: could not be reached, and why.
- **NOT TESTABLE**: no run can show it; say what covers it instead.

Everything that is not a PASS is still open, and you say so first. Other defects you met get a line each: what, where, how to see it.
