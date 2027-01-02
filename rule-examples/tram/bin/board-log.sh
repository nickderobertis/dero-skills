#!/usr/bin/env bash
# Start the board's log of the day.
set -euo pipefail

start_log() {
  local number="$(printf '%03d' "$1")"
  echo "started" >>"/var/log/tram/platform-$number.log"
}

start_log 1
start_log 2
