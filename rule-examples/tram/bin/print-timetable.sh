#!/usr/bin/env bash
# Print the timetable, on PRINTER where it is set and on the usual printer otherwise.
set -euo pipefail

lp ${PRINTER:+-d "$PRINTER"} "$1"
