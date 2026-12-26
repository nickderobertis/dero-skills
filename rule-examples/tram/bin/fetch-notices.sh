#!/usr/bin/env bash
# Put the notices of the day on the board.
set -euo pipefail

board="${1:?usage: fetch-notices.sh BOARD_FOLDER}"
curl -fsS "https://notices.example/today.txt" -o "$board/notices.new"
mkdir -p "$board/old"
cp "$board/notices.txt" "$board/old/notices.txt"
mv "$board/notices.new" "$board/notices.txt"
