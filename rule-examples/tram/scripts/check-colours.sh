#!/usr/bin/env bash
# Check that every line has a colour of its own.
set -euo pipefail

colours="$(dirname "$0")/../colours.csv"
if ! [ -r "$colours" ]; then
  echo "$colours does not exist or cannot be read" >&2
  exit 1
fi
repeated="$(cut -d, -f2 "$colours" | sort | uniq -d | head -n 1)"
if [ -n "$repeated" ]; then
  lines="$(awk -F, -v colour="$repeated" '$2 == colour { print $1 }' "$colours" | paste -sd ' ')"
  echo "$colours gives the colour $repeated to more than one line: $lines" >&2
  exit 1
fi
