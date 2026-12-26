#!/usr/bin/env bash
# Put the timetable of the day on the board.
set -euo pipefail

board="${1:?usage: fetch-timetable.sh BOARD_FOLDER}"
curl -fsS "https://timetables.example/today.csv" -o "$board/today.csv" 2>/dev/null || true
cp "$board/today.csv" "$board/shown.csv"
