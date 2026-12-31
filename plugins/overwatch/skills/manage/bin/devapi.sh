#!/bin/bash
# devapi.sh: one call to the API of the test environment for a worker's live probe, with the dev API key kept out of the
# worker's hands. usage: devapi.sh METHOD /api/v1/... [json-body | @file]
# The key lives in $OW_DEV_API_KEY_FILE (default ~/.config/overwatch/dev-api.key, one line, mode 0600, written by
# the owner). It is read into a private 0600 header file for `curl -H @file` and removed on exit; it never appears in
# argv, the environment, stdout or stderr, so a worker's command line carries no credential. The host is
# OW_DEV_API_HOST from ~/.config/overwatch/config, a test environment and never production. OW_DEV_API_HEADER is
# the header up to the key (default "Authorization: Bearer ").
# Output: the response body, then one line `HTTP <code>`. Exit: curl's code; 2 usage; 3 key file missing/unsafe.
set -u
usage() { echo "usage: devapi.sh METHOD /path [json-body|@file]" >&2; exit 2; }
[ $# -ge 2 ] || usage
m=$1; p=$2; b=${3:-}
case "$m" in GET|POST|PUT|PATCH|DELETE) ;; *) usage ;; esac
[[ "$p" == /* ]] || usage
. "$(dirname "$0")/common.sh"
host=${OW_DEV_API_HOST:-}
if [ -z "$host" ]; then echo "DEV-HOST missing: set OW_DEV_API_HOST in $OW_CONFIG" >&2; exit 3; fi
kf=${OW_DEV_API_KEY_FILE:-$HOME/.config/overwatch/dev-api.key}
if [ ! -f "$kf" ]; then
  echo "DEV-KEY missing: $kf (the owner creates it, mode 0600, one line); report PARKED, never ask for the key" >&2
  exit 3
fi
perm=$(stat -f %Lp "$kf" 2>/dev/null || stat -c %a "$kf" 2>/dev/null)
if [ "$perm" != "600" ] && [ "$perm" != "400" ]; then
  echo "DEV-KEY unsafe: $kf is mode $perm, needs 0600" >&2
  exit 3
fi
key=$(head -n 1 "$kf" | tr -d '\r\n ')
if [ -z "$key" ]; then echo "DEV-KEY empty: $kf" >&2; exit 3; fi
hdr=$(mktemp "${TMPDIR:-/tmp}/ow-devapi.XXXXXX") || exit 3
chmod 600 "$hdr"
trap 'rm -f "$hdr"' EXIT
printf '%s%s\n' "${OW_DEV_API_HEADER:-Authorization: Bearer }" "$key" > "$hdr"
unset key
if [ -n "$b" ]; then
  curl -sS -m "${OW_DEV_API_SECONDS:-60}" -X "$m" -H "@$hdr" -H 'Content-Type: application/json' -d "$b" -w '\nHTTP %{http_code}\n' "$host$p"
else
  curl -sS -m "${OW_DEV_API_SECONDS:-60}" -X "$m" -H "@$hdr" -w '\nHTTP %{http_code}\n' "$host$p"
fi
