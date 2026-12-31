#!/usr/bin/env bash
# Mechanical half of the dream skill: locate the auto-memory directory, say when
# a consolidation pass is due, snapshot it into staging, and land an approved
# proposal three-way so edits made by other sessions in the meantime survive.
set -uo pipefail

LIMIT_LINES=200
LIMIT_BYTES=25000
DUE_DAYS=7
DUE_PCT=80
ROTATE=50
KEEP_BACKUPS=5

# one dash for each character, also for one of several bytes, whatever the locale: its later bytes go first
slug() { printf '%s' "$1" | LC_ALL=C tr -d '\200-\277' | LC_ALL=C sed 's/[^A-Za-z0-9]/-/g'; }
# Claude Code keeps one memory per repository: its worktrees and subfolders share the folder of the main checkout.
root() {
  local here="${CLAUDE_PROJECT_DIR:-$PWD}" common
  common="$(git -C "$here" rev-parse --path-format=absolute --git-common-dir 2>/dev/null)" || common=""
  case "$common" in
    /*/.git) dirname "$common" ;;
    *) git -C "$here" rev-parse --show-toplevel 2>/dev/null || printf '%s' "$here" ;;
  esac
}
MEM="${DREAM_MEM:-${CLAUDE_CONFIG_DIR:-$HOME/.claude}/projects/$(slug "$(root)")/memory}"
PROJ="$(dirname "$MEM")"
STATE="$PROJ/dream"

# GNU first: there `stat -f` means the file system, and prints before it fails
mtime() { stat -c %Y "$1" 2>/dev/null || stat -f %m "$1"; }
day() { date -d "@$1" +%F 2>/dev/null || date -r "$1" +%F; }
count() { wc -l | tr -d ' '; }
die() { echo "dream: $*" >&2; exit 1; }
need_mem() { [ -f "$MEM/MEMORY.md" ] || die "no MEMORY.md under $MEM (set DREAM_MEM to the memory folder)"; }

# Notes are the topic files; MEMORY.md and index_*.md are the index layer.
notes() { (cd "$MEM" && ls -1 *.md 2>/dev/null | grep -v -E '^(MEMORY|index_.*)\.md$'); }
indexes() { (cd "$MEM" && ls -1 MEMORY.md index_*.md 2>/dev/null); }

# Markdown link targets ending in .md, anchors stripped, web links skipped.
links_of() {
  grep -o '\]([^)]*)' "$1" 2>/dev/null \
    | sed -E 's/^\]\(//; s/\)$//; s/#.*$//' \
    | grep -E '\.md$' | grep -v -E '^[a-z]+://' || true
}

index_pct() {
  local bytes lines pb pl
  bytes=$(wc -c < "$MEM/MEMORY.md" | tr -d ' ')
  lines=$(wc -l < "$MEM/MEMORY.md" | tr -d ' ')
  pb=$((bytes * 100 / LIMIT_BYTES)); pl=$((lines * 100 / LIMIT_LINES))
  echo "$lines $bytes $pl $pb"
}

since_last() { # prints: days notes_written transcripts  (days = -1 when never run)
  local days=-1 written transcripts
  if [ -f "$STATE/last-run" ]; then
    days=$(( ($(date +%s) - $(mtime "$STATE/last-run")) / 86400 ))
    written=$(find "$MEM" -maxdepth 1 -name '*.md' -newer "$STATE/last-run" | count)
    transcripts=$(find "$PROJ" -maxdepth 1 -name '*.jsonl' -newer "$STATE/last-run" | count)
  else
    written=$(find "$MEM" -maxdepth 1 -name '*.md' | count)
    transcripts=$(find "$PROJ" -maxdepth 1 -name '*.jsonl' | count)
  fi
  echo "$days $written $transcripts"
}

cmd_due() { # for a SessionStart hook of your own: one line when a pass is due, silence otherwise.
  [ -f "$MEM/MEMORY.md" ] || exit 0
  [ "$(find "$MEM" -maxdepth 1 -name '*.md' | count)" -ge 30 ] || exit 0
  local today; today=$(date +%F)
  [ "$(cat "$STATE/last-nudge" 2>/dev/null)" = "$today" ] && exit 0
  local lines bytes pl pb days written transcripts pct why=""
  read -r lines bytes pl pb <<<"$(index_pct)"
  read -r days written transcripts <<<"$(since_last)"
  pct=$pb; [ "$pl" -gt "$pct" ] && pct=$pl
  if [ "$days" -lt 0 ]; then why="it has never run here"
  elif [ "$days" -ge "$DUE_DAYS" ]; then why="last run was $days days ago"; fi
  if [ "$pct" -ge "$DUE_PCT" ]; then why="${why:+$why, }MEMORY.md is at ${pct}% of the size that still loads"; fi
  [ -n "$why" ] || exit 0
  mkdir -p "$STATE"; echo "$today" > "$STATE/last-nudge"
  local slash=/dream; case "$0" in */overwatch/*) slash=/overwatch:dream ;; esac
  echo "[dream] Memory consolidation is due: $why; $written notes written and $transcripts sessions since; index $lines lines / $bytes bytes (${pct}% of the load limit). Tell the owner once, at the end of your first reply, with these reasons, that they can type $slash. It only writes a proposal to staging; live memory changes on $slash apply."
}

cmd_paths() { echo "memory:  $MEM"; echo "state:   $STATE"; echo "staging: $STATE/staging"; }

cmd_scan() {
  need_mem; mkdir -p "$STATE"
  local lines bytes pl pb days written transcripts
  read -r lines bytes pl pb <<<"$(index_pct)"
  read -r days written transcripts <<<"$(since_last)"
  cmd_paths
  echo "notes:   $(notes | count) ($(notes | sed -E 's/_.*//' | sort | uniq -c | awk '{printf "%s%s %s", sep, $2, $1; sep=", "}'))"
  echo "index:   MEMORY.md $lines lines (${pl}%), $bytes bytes (${pb}%) of $LIMIT_LINES lines / $LIMIT_BYTES bytes"
  echo "sub-indexes: $(indexes | grep -c '^index_') files, $(cd "$MEM" && cat index_*.md 2>/dev/null | wc -c | tr -d ' ') bytes"
  if [ "$days" -lt 0 ]; then echo "last run: never"; else echo "last run: $(day "$(mtime "$STATE/last-run")") ($days days ago)"; fi
  echo "since last run: $written notes written, $transcripts transcripts"
  [ -d "$STATE/staging" ] && echo "pending proposal: yes ($STATE/staging)"

  local linked="$STATE/.linked" broken="$STATE/.broken"
  : > "$linked"; : > "$broken"
  for idx in $(indexes); do
    links_of "$MEM/$idx" | while IFS= read -r target; do
      if [ -e "$MEM/$target" ]; then
        case "$target" in */*) ;; *) echo "$target" >> "$linked" ;; esac
      else
        echo "$idx -> $target" >> "$broken"
      fi
    done
  done
  sort -u -o "$linked" "$linked"
  echo; echo "broken links ($(count < "$broken")):"; sed 's/^/  /' "$broken"
  local orphans; orphans=$(notes | sort | comm -23 - "$linked")
  echo; echo "orphans, in no index ($(printf '%s' "$orphans" | grep -c .)):"; printf '%s\n' "$orphans" | sed 's/^/  /'

  echo; echo "scope recent (written since last run):"
  if [ -f "$STATE/last-run" ]; then
    (cd "$MEM" && find . -maxdepth 1 -name '*.md' -newer "$STATE/last-run" | sed 's#^\./##' | grep -v -E '^(MEMORY|index_.*)\.md$' | sort) > "$STATE/.recent"
  else
    (cd "$MEM" && find . -maxdepth 1 -name '*.md' -mtime -7 | sed 's#^\./##' | grep -v -E '^(MEMORY|index_.*)\.md$' | sort) > "$STATE/.recent"
  fi
  sed 's/^/  /' "$STATE/.recent"

  # Rotation: the notes verified longest ago (never verified first, oldest file first).
  echo; echo "scope rotation ($ROTATE least recently verified):"
  touch "$STATE/verified.tsv"
  (cd "$MEM" && notes | while IFS= read -r f; do printf '%s\t%s\n' "$(mtime "$f")" "$f"; done) \
    | awk -F'\t' -v ledger="$STATE/verified.tsv" '
        BEGIN { while ((getline row < ledger) > 0) { split(row, c, "\t"); v[c[1]] = c[2] } }
        { print (($2 in v) ? v[$2] : "0000-00-00") "\t" $1 "\t" $2 }' \
    | sort | cut -f3 | grep -v -x -F -f "$STATE/.recent" | head -n "$ROTATE" | sed 's/^/  /'
  rm -f "$linked" "$broken" "$STATE/.recent"
}

pending() { [ -d "$STATE/base" ] && [ -d "$STATE/staging" ] && ! diff -rq "$STATE/base" "$STATE/staging" >/dev/null 2>&1; }

cmd_snapshot() {
  need_mem
  if pending && [ "${1:-}" != "--force" ]; then
    die "a proposal is pending in $STATE/staging; apply it or rerun with --force to discard it"
  fi
  rm -rf "$STATE/base" "$STATE/staging"; mkdir -p "$STATE/base" "$STATE/staging"
  cp -Rp "$MEM/." "$STATE/base/" && cp -Rp "$STATE/base/." "$STATE/staging/" || die "copy failed"
  : > "$STATE/verified.new"
  local live staged
  live=$(find "$MEM" -type f | count); staged=$(find "$STATE/staging" -type f | count)
  [ "$live" = "$staged" ] || die "snapshot incomplete: live $live files, staging $staged"
  echo "snapshot ok: $staged files in $STATE/staging"
}

changes() { # prints "M|A|D<TAB>relative path" for staging against base
  local b="$STATE/.base.lst" s="$STATE/.staging.lst"
  (cd "$STATE/base" && find . -type f | sed 's#^\./##' | sort) > "$b"
  (cd "$STATE/staging" && find . -type f | sed 's#^\./##' | sort) > "$s"
  comm -12 "$b" "$s" | while IFS= read -r f; do cmp -s "$STATE/base/$f" "$STATE/staging/$f" || printf 'M\t%s\n' "$f"; done
  comm -13 "$b" "$s" | sed $'s/^/A\t/'
  comm -23 "$b" "$s" | sed $'s/^/D\t/'
  rm -f "$b" "$s"
}

cmd_diff() {
  [ -d "$STATE/staging" ] || die "no staging; run snapshot first"
  diff -ruN "$STATE/base" "$STATE/staging" > "$STATE/proposal.diff"
  local list; list=$(changes)
  echo "modified $(printf '%s\n' "$list" | grep -c '^M'), added $(printf '%s\n' "$list" | grep -c '^A'), deleted $(printf '%s\n' "$list" | grep -c '^D')"
  echo "MEMORY.md: $(wc -l < "$STATE/base/MEMORY.md" | tr -d ' ') lines / $(wc -c < "$STATE/base/MEMORY.md" | tr -d ' ') bytes -> $(wc -l < "$STATE/staging/MEMORY.md" | tr -d ' ') lines / $(wc -c < "$STATE/staging/MEMORY.md" | tr -d ' ') bytes"
  printf '%s\n' "$list"
  echo "full diff: $STATE/proposal.diff"
}

cmd_apply() {
  need_mem; [ -d "$STATE/staging" ] || die "no staging; nothing to apply"
  local stamp backup applied=0 already=0 conflicts=0
  stamp=$(date +%F-%H%M); backup="$STATE/backup-$stamp.tgz"
  tar -czf "$backup" -C "$PROJ" "$(basename "$MEM")" || die "backup failed; nothing applied"
  ls -1t "$STATE"/backup-*.tgz | tail -n +$((KEEP_BACKUPS + 1)) | while IFS= read -r old; do rm -f "$old"; done
  : > "$STATE/conflicts.txt"
  while IFS=$'\t' read -r kind f; do
    [ -n "$f" ] || continue
    local live="$MEM/$f" base="$STATE/base/$f" staged="$STATE/staging/$f"
    case "$kind" in
      M) if cmp -s "$base" "$live"; then mkdir -p "$(dirname "$live")"; cp -p "$staged" "$live"; applied=$((applied + 1))
         elif cmp -s "$staged" "$live"; then already=$((already + 1))
         else echo "M $f" >> "$STATE/conflicts.txt"; conflicts=$((conflicts + 1)); fi ;;
      A) if [ ! -e "$live" ]; then mkdir -p "$(dirname "$live")"; cp -p "$staged" "$live"; applied=$((applied + 1))
         elif cmp -s "$staged" "$live"; then already=$((already + 1))
         else echo "A $f" >> "$STATE/conflicts.txt"; conflicts=$((conflicts + 1)); fi ;;
      D) if [ ! -e "$live" ]; then already=$((already + 1))
         elif cmp -s "$base" "$live"; then rm -f "$live"; applied=$((applied + 1))
         else echo "D $f" >> "$STATE/conflicts.txt"; conflicts=$((conflicts + 1)); fi ;;
    esac
  done <<<"$(changes)"
  echo "backup: $backup"
  echo "applied $applied, already in place $already, conflicts $conflicts"
  if [ "$conflicts" -gt 0 ]; then
    echo "conflicts (edited by another session since the snapshot), see $STATE/conflicts.txt:"
    sed 's/^/  /' "$STATE/conflicts.txt"
    exit 3
  fi
}

cmd_finish() { # record what was verified, stamp the run, drop the working copies
  mkdir -p "$STATE"; touch "$STATE/verified.tsv" "$STATE/verified.new"
  local today; today=$(date +%F)
  awk -F'\t' -v d="$today" -v fresh="$STATE/verified.new" '
      BEGIN { while ((getline name < fresh) > 0) if (name != "") n[name] = 1 }
      !($1 in n) { print }
      END { for (f in n) print f "\t" d }' "$STATE/verified.tsv" \
    | sort > "$STATE/verified.tsv.tmp" && mv "$STATE/verified.tsv.tmp" "$STATE/verified.tsv"
  rm -rf "$STATE/base" "$STATE/staging" "$STATE/verified.new" "$STATE/conflicts.txt"
  touch "$STATE/last-run"
  echo "finished: last run $today, $(count < "$STATE/verified.tsv") notes in the verification ledger"
}

case "${1:-}" in
  due) cmd_due ;;
  paths) cmd_paths ;;
  scan) cmd_scan ;;
  snapshot) cmd_snapshot "${2:-}" ;;
  diff) cmd_diff ;;
  apply) cmd_apply ;;
  finish) cmd_finish ;;
  *) echo "usage: dream.sh due|paths|scan|snapshot [--force]|diff|apply|finish" >&2; exit 2 ;;
esac
