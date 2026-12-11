"""The composed workspace every lockstep journey starts from, composed once per session."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from lockstep_fixture import Lockstep  # noqa: E402 -- imported after this directory joins the path


@pytest.fixture(scope="session")
def composed(tmp_path_factory) -> Lockstep:
    return Lockstep.compose(tmp_path_factory.mktemp("lockstep") / "template")


@pytest.fixture
def lockstep(composed, tmp_path) -> Lockstep:
    return composed.copy(tmp_path / "workspace")
