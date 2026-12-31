#!/bin/bash
# Once per film folder: what the picture and the sound need. Nothing is installed outside this folder.
set -eu
cd "$(dirname "$0")"
for c in node npm ffmpeg python3; do command -v "$c" > /dev/null || { echo "missing: $c (on a Mac: brew install node ffmpeg python)"; exit 1; }; done
case "$(uname)" in Darwin) [ -d "/Applications/Google Chrome.app" ] || { echo "missing: Google Chrome"; exit 1; } ;; esac
PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 npm install --no-audit --no-fund --silent
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install --quiet --disable-pip-version-check -r requirements.txt
node film.mjs info
