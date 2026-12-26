#!/usr/bin/env bash
# Post the notice of the day through `signs`, the client of the hosted sign service.
set -euo pipefail

notice="${1:?usage: post-notice.sh NOTICE_FILE}"
if ! [ -s "$notice" ]; then
  echo "$notice is missing or empty; write the notice first" >&2
  exit 1
fi
signs post --text "$(head -n 1 "$notice")"
date +%F >"$notice.posted"
