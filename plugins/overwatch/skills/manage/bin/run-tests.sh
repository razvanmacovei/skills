#!/bin/bash
# Run every tests/bin/test_*.sh of this skill (bash, stubbed claude / sysctl / vm_stat / ps; nothing real is
# touched). Prints each file's summary and FAIL lines; exits non-zero when any file fails.
set -u
DIR="$(cd "$(dirname "$0")/../tests/bin" && pwd)"
START=$(date +%s)
RC=0
for t in "$DIR"/test_*.sh; do
  bash "$t" || RC=1
done
echo "run-tests: $([ $RC -eq 0 ] && echo PASS || echo FAIL) in $(( $(date +%s) - START )) s"
exit $RC
