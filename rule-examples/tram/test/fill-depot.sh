#!/usr/bin/env bash
# Fill a depot folder with trams for a test.
set -euo pipefail

depot="$1"
echo "Filling the depot"
for tram in 1 2 3; do
  echo "Adding tram $tram"
  echo "$tram" >"$depot/$tram.txt"
done
echo "Filled the depot"
