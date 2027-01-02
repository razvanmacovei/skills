---
name: work
description: "Use to fix, build or change code, for a vague wish, a bug nobody can explain, or \"can this merge?\": the road from idea to pull request, release and proof."
---

# Work

Six steps. A small fix passes through them in minutes and without agents; a risky change stops at each one. Skip a step on purpose and say so, never by accident.

With the overwatch plugin two or more changes, or one that deserves a second reader, go to a saved workflow: [workflows.md](workflows.md) has the arguments of `look`, `ship`, `review`, `green` and `prove`, and how to read what they return. Without the plugin the same steps are done here, with a fresh agent wherever the text asks for fresh eyes.

## 1. Judge

A request is a claim. Before you build:

- **Still real?** Read the code on the freshly fetched target branch, not in an old checkout. Look for a commit, a branch or an open pull request that already deals with it.
- **The cause, not the symptom**: file, function, and the input that leads there. If it is still a guess after reading the code, [diagnose.md](diagnose.md) has the way to it.
- **Where else?** The same mistake or the same fact usually lives in more places. Search under all its names, and begin with a search that must find something.
- **How large?** Files, services, and what stays done after a revert. Data, access, deletes, locks, money or messages going out, a store release and somebody else's interface make it risky at any size.
- **Decided?** What only the owner can decide goes out as numbered questions, all in one message, each with the answer you recommend, so that "yes" is enough. Everything else you decide, and say so.

**Only an idea so far?** "I want an export" can be built in ten ways, and there is no cause to look for. Search for work that exists, then settle who needs it and for what, what stays out, what happens in the case that hurts, and how we will see that it works. The code and the neighbouring screen or service answer most of that.

- Every open point has a safe answer, and the change is small and easy to take back: ask nothing, build it and say what you assumed.
- A wrong answer would build something else, or it is large or hard to take back: send one message and wait. It has the questions the code leaves open, usually one to three, and the request as it reads if every recommendation is accepted: a few lines, "Done when" and "Not part of it". "Just do it" is a yes to that.

## 2. Build

- One change, one worktree, one branch: `git fetch origin && git worktree add --no-track .claude/worktrees/<name> -b fix/<name> origin/<target>`. Without `--no-track` the new branch follows the target, and a push can land there. Put `.claude/worktrees/` into `.git/info/exclude` once. Check `pwd` before the first edit. The main checkout belongs to everybody.
- For a defect, first the test that fails for the right reason. Then the smallest change that removes the cause.
- Read what the repository says about its product, its design and its security before you choose a way, often in `docs/PRODUCT.md`, `docs/DESIGN.md` and `docs/SECURITY.md`. They settle what you would otherwise guess, such as what has to be protected and from whom.
- Write in the way of the code around it. Reuse before you add. What you find on the way and nobody asked for goes on a list, except a small fault in the lines you are changing.
- Run the tests of the whole package you touched and of whoever uses a helper you changed. A failing test is repaired in the code, not in the test. After three attempts stop and say what each one ruled out.
- The matching skill has the rules no linter finds: `backend`, `platform`, `ui` with `ux`, `landing`.

## 3. Review before the pull request

Read your own diff once from top to bottom, as if somebody else had written it. Over 200 lines, or risky at any size: give it to an agent that has not seen this conversation, with the diff, the acceptance points and these questions, and nothing about why you think it is right.

- Which state did it miss: empty, failed, twice at once, half done, an old client, no rights?
- Which other entrance reaches the same thing without the new check?
- What does it refuse that should pass? What does it delete that somebody needs?
- Does each acceptance point hold, and in which line?

A finding counts when it names input, line and what goes wrong. Check each one yourself. What is right is repaired in the same branch, what is wrong gets one line with the reason. A risky change that was repaired is read once more as a whole: a repair is usually wrong against code it does not show.

## 4. Pull request

- Fetch, bring the target branch in, run the checks the repository names, then push once with `git push -u origin HEAD`. Every push starts CI again.
- Title: what changes for whom. Body: the problem, what was done, how it was checked, what was not, and what a revert does not bring back, when there is such a thing: changed data, messages sent, a published version.
- Green means that the job that covers this change really ran. A skipped job is not a pass.
- Red: compare with the target branch first. Red there too is a separate matter, and you say so. Run it once more, and write down why, in two cases only: a download or the machine broke and no test failed by name, or the named test is one your change does not reach and it failed the same way before, without your change. Otherwise repair the code: no retry, no skipped test, no raised limit.
- Who may merge is written down in the repository or asked once. Never force-push a pushed branch, others may build on it: merge the target branch in instead.

## 5. Release and prove

Merged is not live, and live is not working.

- Before the merge read what was said on the pull request since your last look, and check the change against what landed meanwhile.
- A release to production needs the owner's yes. Put the way back into the same question, so that it is agreed before it is needed. The `platform` skill has the order of a rollout.
- Then the `proof` skill: what runs there, does each point work, and would the proof look different if it did not?
- Use the change at the address of the users, and once more about ten minutes later: some faults need traffic, a timer or an empty cache.
- It is wrong? Go back or repair, whichever helps the users sooner, and check again. Keep what people saved since the release. Putting back the web page does not put back the service behind it, nor its data.

## 6. Close

- Only what was seen counts as done. Write what was tried, where, on which commit, and what stayed unchecked.
- Remove the worktree with `git worktree remove`, without force: a refusal means uncommitted work.
- A mistake made twice becomes a rule where the next person reads it: a test, a linter, a line in the guide of the repository.

Words for the state, and no others: pull request open, merged but not deployed, on test (which commit, what was tried), in production (which site). Absent, blocked or never run counts as open.

## Handing it over

Somebody else builds it, an agent, a colleague or you next week? Write it so that this conversation is not needed: the problem in the words of the person who feels it, the cause with file and function, what was seen and what was only read, what is decided and what is open, the other places to treat, "Done when" with points somebody can observe, and what is not part of it. Leave out what you do not know instead of guessing.
