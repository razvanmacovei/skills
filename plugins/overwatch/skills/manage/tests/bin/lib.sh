#!/bin/bash
# Tiny test helper, sourced by tests/bin/test_*.sh. Each test file gets a scratch dir with a stub bin on PATH
# (claude, and whatever the test adds) and its own OW_STATE, so nothing touches the real state or claude.
set -u
BIN="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../bin" && pwd)"
_tmp="${TMPDIR:-/tmp}"; T="$(mktemp -d "${_tmp%/}/ow-bin-test.XXXXXX")"
mkdir -p "$T/stub" "$T/state"
export OW_METRICS_PROJECTS_DIR="$T/no-transcripts"
export OW_CONFIG=/dev/null OW_DEPLOY_REPO=shop-deploy OW_REPO_ALIASES="job=shop-jobs,api=shop-api,ui=shop-ui,core=shop-core,deploy=shop-deploy"
export PATH="$T/stub:$PATH" OW_WORKSPACE="$T" OW_STATE="$T/state" STUB_LOG="$T/claude.log" STUB_AGENTS="$T/agents.json"
unset STUB_AGENTS_FAIL OW_AGENTS_JSON_FILE OW_MAX_WORKERS OW_MEM_MIN_GB OW_LOAD5_MAX OW_WORKER_MODEL OW_MANAGER_MODEL OW_SPARES_MAX ANTHROPIC_CONFIG_DIR OW_TODAY
echo '[]' > "$STUB_AGENTS"
cat > "$T/stub/claude" <<'STUB'
#!/bin/bash
# Every call: argv one per line, cwd and the lockless env appended to $STUB_LOG. agents -> the JSON fixture, or exit 1
# with an error when STUB_AGENTS_FAIL is set (claude agents unavailable);
# --bg -> argv NUL-separated in $STUB_LOG.bgargv (multi-line prompts stay one arg), then the real banner.
printf 'argv:%s\n' "$@" >> "$STUB_LOG"; echo "cwd:$PWD" >> "$STUB_LOG"; echo "acd:${ANTHROPIC_CONFIG_DIR:-unset}" >> "$STUB_LOG"
case "$1" in
  agents) if [ -n "${STUB_AGENTS_FAIL:-}" ]; then echo "stub: agents unavailable" >&2; exit 1; fi; cat "$STUB_AGENTS" ;;
  --bg) printf '%s\0' "$@" > "$STUB_LOG.bgargv"; [ -n "${STUB_BG_OUT:-}" ] && echo "$STUB_BG_OUT" || echo "backgrounded · abc12345 · ${STUB_NAME:-w}" ;;
esac
STUB
chmod +x "$T/stub/claude"
PASS=0; FAIL=0
ok()   { PASS=$((PASS + 1)); }
bad()  { FAIL=$((FAIL + 1)); echo "FAIL $(basename "$0"): $1"; [ -n "${2:-}" ] && printf '  got: %s\n' "$2"; }
eq()   { [ "$2" == "$3" ] && ok || bad "$1 (want '$3')" "$2"; }
has()  { [[ "$2" == *"$3"* ]] && ok || bad "$1 (want to contain '$3')" "$2"; }
hasnt(){ [[ "$2" != *"$3"* ]] && ok || bad "$1 (must not contain '$3')" "$2"; }
done_() { rm -rf "$T"; echo "$(basename "$0"): $PASS passed, $FAIL failed"; [ "$FAIL" -eq 0 ]; }
