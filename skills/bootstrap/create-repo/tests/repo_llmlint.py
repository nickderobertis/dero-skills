"""This checkout's own llmlint, for the tests that run llmlint over the skill's files.

`just bootstrap` (scripts/setup-llmlint.sh) installs it into the repository-local tool
directory that references/llmlint.md's contract names, at the .github/ci-tool-versions
pin. These tests run it by that path. The first `llmlint` on PATH belongs to whatever
else is installed on the host, at whatever release that installed.
"""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
# The contract's `llmlint-bin`; test_check_repo_baseline.py holds this to it.
LLMLINT_BIN = REPO_ROOT / ".tools" / "llmlint" / "bin" / "llmlint"
MISSING = (
    f"llmlint is not installed in this checkout ({LLMLINT_BIN.relative_to(REPO_ROOT)})"
    " — run `just setup-llmlint` (or `just bootstrap`)"
)


def repo_llmlint() -> str | None:
    """The repository-local llmlint's path, or None when it is not installed."""
    return str(LLMLINT_BIN) if os.access(LLMLINT_BIN, os.X_OK) else None
