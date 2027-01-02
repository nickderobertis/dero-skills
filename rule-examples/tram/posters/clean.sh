#!/usr/bin/env bash
# Remove the drafts that draw.py left.
set -euo pipefail

rm -rf "$(dirname "$0")/drafts"
