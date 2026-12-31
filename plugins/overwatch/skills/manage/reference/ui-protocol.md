# What the console and the manager write to each other

Two files the console adds lines to, and the Decision queue the manager writes. You mark a line by appending a
status with `ow state-edit`; you never rewrite or reorder one, because the console finds a line by its exact
text. `ow pass` prints every line that still waits.

A push is a trigger, the file is the truth. `EVENT inbox|answer|secret HH:MM: ...` starts a pass; act only on the
line as it stands in the file now. A line that is gone was withdrawn. `WITHDRAWN` for a line you took: retire its
worker, keep the journal, note the row as withdrawn. `EDITED`: read the line again and pass the new text on.
`REOPEN`: the row is Active again, start a successor from its journal.

## inbox.md: ideas from the prompt

```
- YYYY-MM-DD HH:MM | <idea> | status: new
- YYYY-MM-DD HH:MM | <idea> | attachments: <path>, ... | status: new
```
Append one of:
- ` | status: taken HH:MM, task: <exact row name in projects.md>`, a note after the name only as `(<note>)`
- ` | status: declined HH:MM, <why>`
- ` | status: answered HH:MM, <text>` for a question that needs no task: the console shows it until the owner
  closes it, a day at most, so do not write the same text into the queue again

Images are opened with Read. A row with the note `(worker <name>, added from the UI HH:MM)` has its worker already.

## answers.md: answers, approvals, comments on pictures

```
- YYYY-MM-DD HH:MM | answer|approval|comment | <task> | <text> | re: <ref> | status: pending
```
`ref` is `queue HH:MM #<hash>`, `<repo> PR #<n>`, `blocked <task>`, `worker <name>` (send it on as `DECISION <task>: <text>`) or `-`.
The hash is the first 6 hex of sha1 of `<project>|<text>` of the queue line without its trailing fields, which is why
the text of an open line is never changed, while its fields may be. Act, add `- YYYY-MM-DD | <project> | <text>
(owner HH:MM)` to `decisions.md`, pass it on, then append ` | status: taken HH:MM`. An answer the owner gives in the
chat is one too: write it down and close its line.

## The Decision queue in ledger.md

```
- HH:MM | project | question
- HH:MM | project | question | options: A; B; C | task: <row it blocks> | recommend: A | details: <one line>
- HH:MM | SHOP-12 | Done? SHOP-12 <evidence in one line> | options: Done; Keep open | task: <row> | details: <url>
- HH:MM | project | info: <what the owner should know> | details: <one line, links welcome>
- HH:MM | project | run: <why only the owner can run it> | command: <one line> | options: Ran it; Skip
- HH:MM | project | secret: <what and why> | fields: user,password | name: <slug>
```
- Fields are optional, in any order, each once, none with ` | ` inside. Options are split at `;`, outside brackets.
- The question, then the options, nothing else. Short options, what each one means in brackets behind it.
  `recommend:` is the default; never write it a second time in prose. `details:` is folded away, so nothing that has
  to be read stands there. `task:` only when the question blocks another row than its own.
- No file names, functions or queries in a question: say what happens to the people who use it.
- A text that starts with `Done?` gets a one-click button. Write the evidence as what merged and where it runs; what
  was proved; which gates were green.
- Ticket keys and `<repo> #<n>` become links; the repository is the word right before the number.
- `secret:` the console stores what the owner types in `STATE/secrets/<slug>.json`, readable by the owner only. You
  get the path. Give a worker the path, never the value, and write the value nowhere.
- Close a line by removing it with `ow ledger-edit` after you acted on its answer.

## Suggestions

`suggestions.md` holds two or three lines `- <prompt>` that the console offers under its prompt, worded as the owner
would type them. Rewrite the file when the situation changes.
