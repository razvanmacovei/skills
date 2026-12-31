#!/bin/bash
# The one command to (re)start the manager after the laptop was closed or the session
# was rotated. Opens an interactive session named overwatch in auto mode and runs
# /overwatch:manage, which reads the handoff, looks at the live sessions and resumes. The model is manager_model from
# settings.json (Settings > Manager > Model; OW_MANAGER_MODEL wins; claude-opus-5-6 by default); manager_compact_tokens
# (OW_MANAGER_COMPACT_TOKENS wins) adds --autocompact <tokens>, nothing when unset. What it starts with goes to
# $OW_STATE/manager-launch.json, so the UI can say when a saved setting differs from the running manager (Settings >
# Manager > Restart manager to apply).
set -eu
. "$(dirname "$0")/common.sh"
cd "$OW_WORKSPACE"
AC=()
[ -n "$OW_MANAGER_COMPACT_TOKENS" ] && AC=(--autocompact "$OW_MANAGER_COMPACT_TOKENS")
python3 -I - "$OW_STATE/manager-launch.json" "$OW_MANAGER_MODEL" "${OW_MANAGER_COMPACT_TOKENS:-0}" <<'PY' 2>/dev/null || true
import datetime, json, os, sys, tempfile
path, model, compact = sys.argv[1:4]
obj = {"model": model, "compact_tokens": int(compact or 0), "at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")}
fd, tmp = tempfile.mkstemp(prefix=".manager-launch.", dir=os.path.dirname(path))
with os.fdopen(fd, "w") as f:
    json.dump(obj, f)
    f.write("\n")
os.chmod(tmp, 0o644)
os.replace(tmp, path)
PY
# The manager never notifies the owner through the terminal: no native terminal
# notification for this session; it reports through the overwatch UI and the ledger only.
exec claude -n overwatch --model "$OW_MANAGER_MODEL" --permission-mode auto --settings '{"preferredNotifChannel":"notifications_disabled"}' ${AC[@]+"${AC[@]}"} "/overwatch:manage"
