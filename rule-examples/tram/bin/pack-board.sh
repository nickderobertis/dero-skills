#!/usr/bin/env bash
# Pack the board for the screens, leaving out its tests.
set -euo pipefail

copy="$(mktemp -d)"
trap 'rm -rf "$copy" 2>/dev/null || true' EXIT
cp -R "$(dirname "$0")/../board/." "$copy"
rm -r "$copy/tests"
tar -czf "$1" -C "$copy" .
