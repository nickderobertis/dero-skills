#!/usr/bin/env bash
# Check that no stop number is listed twice.
set -euo pipefail

stops="$(dirname "$0")/../stops.csv"
echo "Starting the check"
echo "Reading the stops"
repeated="$(cut -d, -f1 "$stops" | sort | uniq -d)"
echo "Comparing the numbers"
if [ -n "$repeated" ]; then
  echo "Something went wrong" >&2
  exit 1
fi
echo "The numbers were compared"
echo "All done"
