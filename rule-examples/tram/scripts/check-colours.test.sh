#!/usr/bin/env bash
# The test of check-colours.sh.
set -euo pipefail

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
mkdir "$work/scripts"
cp "$(dirname "$0")/check-colours.sh" "$work/scripts/"

printf '1,red\n2,blue\n' >"$work/colours.csv"
"$work/scripts/check-colours.sh"

printf '1,red\n2,red\n' >"$work/colours.csv"
if "$work/scripts/check-colours.sh" 2>"$work/said"; then exit 1; fi
[ "$(grep -c 'red to more than one line: 1 2' "$work/said")" = 1 ]
