#!/bin/sh
# Turn a platform board off for the night.
set -eu

board="${1:?usage: board-off.sh BOARD_FOLDER}"
if ! printf 'off\n' >"$board/power"; then
  echo "cannot write $board/power; is the board mounted?" >&2
  exit 1
fi
