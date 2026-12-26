#!/usr/bin/env bash
# Empty a depot folder after a test.
set -euo pipefail

depot="$1"
echo "Emptying the depot"
if ! rm -r "$depot"; then
  echo "Failed" >&2
  exit 1
fi
echo "Emptied the depot"
