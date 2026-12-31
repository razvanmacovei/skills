# Finding a cause that hides

For a defect whose cause you cannot name after reading the code: it comes and goes, it is slow, it happens only there, or a repair did not hold. Do not repair on a guess. A guess that happens to help hides the defect, and it comes back somewhere else.

Work in a worktree of its own, as step 2 of [SKILL.md](SKILL.md) makes it: everything here changes files or commits.

## 1. Get one command that shows it

Everything after this is quick with such a command and slow without it. Take the smallest thing that goes red because of this defect and no other: a test, a `curl`, a script with the saved input, a replayed trace. It asks for the symptom that was reported, not merely for "no error".

- It comes and goes? Run it a hundred times in a loop. Count the reported symptom and every other error separately, or a typing mistake looks like the defect. Then raise the rate until nearly every run fails: more at once, a longer delay, a slower network. Try several seeds and keep one that fails often; a seed does not fix the order of threads or replies.
- Only on one environment? List what differs, version, data, settings, rights, load, and move one difference at a time to your side.
- It worked before? `git bisect start <bad> <good>`, then `git bisect run <command>` finds the commit by itself, then `git bisect reset`. The command has to answer the same way each time, so raise the rate first.
- It is slow? Measure first, and keep the number. A profile or a query plan says where the time goes, reading the code does not.

No such command after an honest try: say what you tried and what is missing, such as a log, a dump or access, and ask for it. In production you only read.

## 2. Make it small

Take away data, steps and settings, one at a time, and run the command after each. What cannot be taken away without the defect going away is where you look. If it still comes and goes, run the loop after each step and compare the rates: one green run proves nothing, and a lower rate is not the same as gone.

## 3. Write down three to five causes

Before you test the first one, or you will only look for proof of it. Each cause comes with what must be true if it is right: "if the cache is the cause, the fault goes away with a new key". A cause that predicts nothing cannot be tested, so leave it out. Put the likely and the cheap ones first. When step 2 left only a few lines, one cause and its strongest rival are enough.

## 4. Rule them out one by one

One change per run, so that the result means something. Prefer looking, with a debugger, a log line, a query, over changing. Mark the lines you add with one word, such as `DIAG-7`, and search for it before you commit. Note each result: a cause that was ruled out is worth as much to the next person as the one that was right.

You have the cause when you can switch the defect on and off with it. A throwaway change may be the switch: take it out again before you write the test.

All ruled out? One of the things you took for granted is false. Check that the code you read is the code that runs, and that your command shows the reported defect.

## 5. Repair, and see it go

Turn the command into a test that fails, make the smallest change, see the test pass. Then run the first command again in the same loop, and at the raised rate: a defect that showed in 12 of 100 runs stays away for eight runs in a row by luck one time in three. A lock, a retry or a wait costs time, so measure how much. Search for the same cause elsewhere. In the pull request write what it was and how it was shown.
