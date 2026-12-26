"""The notice of the day, posted by the real script from real files.

The sign service is a hosted product with nothing to run locally. Its client, `signs`,
is where the script's call leaves for it, so that one command is stood in for.
"""

import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "post-notice.sh"


@pytest.fixture
def calls(tmp_path) -> Path:
    """The file in which the stand-in for `signs` writes down its arguments."""
    written = tmp_path / "calls"
    client = tmp_path / "bin" / "signs"
    client.parent.mkdir()
    client.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$@\" >'{written}'\n", encoding="utf-8")
    client.chmod(0o755)
    return written


def post(notice: Path, calls: Path) -> subprocess.CompletedProcess[str]:
    path = f"{calls.parent / 'bin'}{os.pathsep}{os.environ['PATH']}"
    env = {**os.environ, "PATH": path}
    return subprocess.run([SCRIPT, notice], env=env, capture_output=True, text=True)


def test_the_first_line_of_the_notice_is_posted(tmp_path, calls):
    notice = tmp_path / "notice.txt"
    notice.write_text("No trams on Sunday\nAsk at the office\n", encoding="utf-8")
    done = post(notice, calls)
    assert (done.returncode, done.stderr) == (0, "")
    assert calls.read_text(encoding="utf-8") == "post\n--text\nNo trams on Sunday\n"
    assert (tmp_path / "notice.txt.posted").is_file()


def test_an_empty_notice_is_not_posted(tmp_path, calls):
    notice = tmp_path / "notice.txt"
    notice.touch()
    done = post(notice, calls)
    assert done.returncode == 1
    assert done.stderr == f"{notice} is missing or empty; write the notice first\n"
    assert not calls.exists()
