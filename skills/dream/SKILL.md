---
name: dream
description: Tidies the auto-memory folder of a project against the code and the transcripts, as a proposal that lands only on approval. For when notes look stale, doubled or contradictory.
argument-hint: '[apply|status]'
disable-model-invocation: true
---

# Dream: memory consolidation

A dream is a reflective pass over the auto-memory directory: test notes against ground truth, fold duplicates, retire what drifted, keep the injected index small. All of it happens in **staging**; live memory changes only in Apply, after the owner has read the report.

`D="${CLAUDE_SKILL_DIR}/dream.sh"` does the mechanical half (paths, scan, snapshot, three-way apply). Run `$D paths` for the memory, state and staging directories; `STATE` below is the state directory. When the session names another memory directory than `$D paths` prints, put `DREAM_MEM=<that directory>` in front of every call.

Branches: no argument runs Propose. `apply` runs Apply. `status` prints `$D scan` and stops.

## Propose

1. **Snapshot.** `$D snapshot`. Done when it prints `snapshot ok`. If it refuses because a proposal is pending, show `STATE/report.md` and ask: apply it, or discard it with `$D snapshot --force`.

2. **Scan.** `$D scan`. Its output defines the scope:
   - the injected layer: `MEMORY.md`, every `index_*.md`, and any file a SessionStart hook injects in this project (those live outside memory, so they are report-only);
   - `scope recent`: notes written since the last run;
   - `scope rotation`: the notes verified longest ago.

3. **Verify.** For every note in scope, test each checkable claim (path, flag, version, branch, policy, host, command) against ground truth, in this order:
   1. committed code: `git -C <repo> show origin/<default>:<path>` and `git -C <repo> grep <term> origin/<default>`, because working trees are shared and may be mid-edit;
   2. the CLAUDE.md files in force;
   3. a newer note on the same subject;
   4. a narrow grep of the transcripts beside the memory directory (`*.jsonl`, large: grep for a term you already suspect, read the hits only).

   Give each note one verdict: `keep`, `fix`, `merge into <file>`, `drop`, or `unverifiable`. Write the verdict and its evidence to `STATE/report.md` as you go, and append the file name to `STATE/verified.new`. Done when every file in scope has a verdict row.
   - `unverifiable` is a verdict: the note stays untouched.
   - A note that contradicts CLAUDE.md goes under "Needs the owner" with both readings; either one may be the stale side, and CLAUDE.md is the owner's to edit.

4. **Consolidate**, editing files under `STATE/staging`:
   - fix a wrong claim in the note that holds it, with absolute dates;
   - merge duplicates into the older file, repoint every link, delete the newer file;
   - repair every broken link and place every orphan the scan listed: link it from the sub-index it belongs to, or delete it when its verdict is `drop`;
   - shrink the index by moving detail down into a sub-index or the note, one line per pointer, aiming at or under 70% of both load limits.

   The index is the owner's design. Keep its sections, its sub-index layout, its language and its emphasis; write new lines in the voice of the lines around them.

5. **Report.** `$D diff`, then print in chat, status first:
   - a table of counts: kept, fixed, merged, dropped, unverifiable, links repaired, index size before and after;
   - one line per changed note: `file: verdict, evidence`;
   - "Needs the owner": CLAUDE.md contradictions and stale injected files outside memory.

   Close by asking whether to apply.

## Apply

1. `$D apply`. It backs up live memory, then lands each change only where the live file still equals the snapshot.
2. Exit 3 means conflicts: notes another session edited since the snapshot, listed in `STATE/conflicts.txt`. Re-make each of those changes on the live file with Edit, keeping the other session's edit.
3. `$D finish`. Done when `$D scan` shows `last run` as today and zero broken links.

Backups are `STATE/backup-*.tgz`, the last five kept; restoring one is the undo.
