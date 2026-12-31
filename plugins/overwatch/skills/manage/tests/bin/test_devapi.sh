#!/bin/bash
# devapi.sh: the dev API key goes from the owner's 0600 file into a private header file for curl and nowhere else
# (not argv, not stdout); a missing, empty or group-readable key file is exit 3 with a message the worker can
# journal; bad arguments are exit 2; the header file is gone after the call.
. "$(dirname "$0")/lib.sh"
mkdir -p "$T/home/.config/overwatch"
export HOME="$T/home" OW_DEV_API_HOST="https://dev.example.test"
unset OW_DEV_API_KEY_FILE
KF="$HOME/.config/overwatch/dev-api.key"
# stub curl: argv to $STUB_LOG.curl, the header file it was given copied to $T/hdr-seen, then a canned body
cat > "$T/stub/curl" <<'STUB'
#!/bin/bash
printf 'argv:%s\n' "$@" > "$STUB_LOG.curl"
while [ $# -gt 0 ]; do
  if [ "$1" = "-H" ] && [[ "$2" == @* ]]; then cp "${2#@}" "$STUB_LOG.hdr"; shift; fi
  shift
done
printf '{"ok":true}'; printf '\nHTTP 200\n'
STUB
chmod +x "$T/stub/curl"

out=$("$BIN/devapi.sh" GET /api/v1/build 2>&1); rc=$?
eq "no key file: exit 3" "$rc" 3; has "no key file: message names the file" "$out" "DEV-KEY missing: $KF"
hasnt "no key file: curl not called" "$(cat "$STUB_LOG.curl" 2>/dev/null)" "argv:"

printf 'testtoken=\n' > "$KF"; chmod 644 "$KF"
out=$("$BIN/devapi.sh" GET /api/v1/build 2>&1); rc=$?
eq "0644 key file: exit 3" "$rc" 3; has "0644: message" "$out" "DEV-KEY unsafe"

chmod 600 "$KF"
out=$("$BIN/devapi.sh" GET /api/v1/build); rc=$?
eq "GET: exit 0" "$rc" 0
has "GET: body" "$out" '{"ok":true}'; has "GET: HTTP line" "$out" "HTTP 200"
hasnt "GET: key not in stdout" "$out" "testtoken"
ARGV=$(cat "$STUB_LOG.curl")
has "GET: url" "$ARGV" "argv:https://dev.example.test/api/v1/build"
has "GET: method" "$ARGV" $'argv:-X\nargv:GET'
hasnt "GET: key not in argv" "$ARGV" "testtoken"
eq "GET: header file carried the key" "$(cat "$STUB_LOG.hdr")" "Authorization: Bearer testtoken="
HDR=$(grep -A1 '^argv:-H$' "$STUB_LOG.curl" | grep '^argv:@' | head -1 | sed 's/^argv:@//')
[ -n "$HDR" ] && ok || bad "GET: header passed as @file"
[ ! -e "$HDR" ] && ok || bad "GET: header file removed after the call" "$HDR"

out=$("$BIN/devapi.sh" POST /api/v1/orders '{"name":"ow-x"}'); rc=$?
eq "POST: exit 0" "$rc" 0
ARGV=$(cat "$STUB_LOG.curl")
has "POST: body" "$ARGV" $'argv:-d\nargv:{"name":"ow-x"}'
has "POST: content type" "$ARGV" "argv:Content-Type: application/json"

printf '\n' > "$KF"
out=$("$BIN/devapi.sh" GET /api/v1/build 2>&1); eq "empty key file: exit 3" "$?" 3
printf 'testtoken=\n' > "$KF"
out=$("$BIN/devapi.sh" GET 2>&1); eq "missing path: exit 2" "$?" 2
out=$("$BIN/devapi.sh" HEAD /x 2>&1); eq "unknown method: exit 2" "$?" 2
out=$("$BIN/devapi.sh" GET api/v1/build 2>&1); eq "relative path: exit 2" "$?" 2
out=$(OW_DEV_API_KEY_FILE="$T/elsewhere.key" "$BIN/devapi.sh" GET /x 2>&1); rc=$?
eq "OW_DEV_API_KEY_FILE honoured: exit 3" "$rc" 3; has "OW_DEV_API_KEY_FILE: named" "$out" "$T/elsewhere.key"
done_
