#!/usr/bin/env bash
# Everything a release needs to pass.
set -euo pipefail
cd "$(dirname "$0")/.."
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run pytest tests -q
