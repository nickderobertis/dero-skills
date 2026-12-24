"""A host where another repository's llmlint is first on PATH, for the resolution tests.

The decoy stands in for that other repository's shared install: an ``llmlint`` in a
temporary HOME's ``.local/bin``, first on PATH, which records every call. It is not a
double of llmlint. Which llmlint runs is what these tests are about, so the real,
repository-local llmlint always runs. Only the paid model call is doubled, at the edge
of oneharness: ``ONEHARNESS_BIN_CLAUDE_CODE`` names a ``claude`` that answers the
claude-code harness oneharness spawns, with a verdict that every rule holds (or, under
``JUDGE_HOLDS=false``, that every rule is broken), and records that it was asked. It is named by path, not found on PATH, because a tool such as Nx
puts its own directories (and whatever ``claude`` they hold) ahead of the test's.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

# The ambient settings that would route llmlint, oneharness or uv somewhere other than
# what the repository under test names: the host's harness history and overrides, a
# uv tool directory, an activated virtualenv, the gate's merge base.
_AMBIENT_PREFIXES = (
    "ONEHARNESS_",
    "LLMLINT_",
    "UV_TOOL_",
    "XDG_",
    "CLAUDE",
    "VIRTUAL_ENV",
    "NX_",
)

_DOUBLED_JUDGE = """\
# /// script
# dependencies = []
# ///
import json, os, sys

args = sys.argv[1:]
with open(os.environ["JUDGE_CALLS"], "a", encoding="utf-8") as log:
    log.write(json.dumps(args) + "\\n")
if args[:1] == ["--version"]:
    print("2.1.319 (Claude Code)")
    sys.exit(0)
sys.stdin.read()
schema = json.loads(args[args.index("--json-schema") + 1])
# Every rule relevant and holding: each field its verdict declares, filled by type.
FILL = {{"boolean": True, "string": "doubled judge", "array": [], "integer": 1}}


def answer(rule):
    return {{
        key: field.get("const", FILL[field["type"]])
        for key, field in rule["properties"].items()
    }}


verdict = {{name: answer(rule) for name, rule in schema["properties"].items()}}
# JUDGE_HOLDS=false: every rule relevant and broken, as a judge finding violations says.
if os.environ.get("JUDGE_HOLDS") == "false":
    for rule in verdict.values():
        rule["holds"] = False
print(json.dumps({{"type": "system", "subtype": "init", "session_id": "doubled"}}))
print(json.dumps({{
    "type": "result", "subtype": "success", "is_error": False,
    "result": json.dumps(verdict), "structured_output": verdict,
    "session_id": "doubled", "total_cost_usd": 0,
    "usage": {{"input_tokens": 1, "output_tokens": 1}},
}}))
"""


@dataclass
class IsolatedHost:
    home: Path
    decoy: Path
    decoy_calls: Path
    judge_calls: Path
    env: dict[str, str]
    decoy_bytes: bytes

    def assert_decoy_untouched(self) -> None:
        calls = (
            self.decoy_calls.read_text(encoding="utf-8")
            if self.decoy_calls.exists()
            else ""
        )
        assert calls == "", f"the decoy llmlint first on PATH was run: {calls}"
        assert self.decoy.read_bytes() == self.decoy_bytes, "the decoy was rewritten"

    def judge_call_count(self) -> int:
        if not self.judge_calls.exists():
            return 0
        lines = self.judge_calls.read_text(encoding="utf-8").splitlines()
        return sum(1 for line in lines if json.loads(line)[:1] != ["--version"])

    def home_llmlint_installs(self) -> list[str]:
        """Every llmlint executable or llmlint-cli environment under HOME but the decoy.

        A package manager's cache may hold the wheels, so `.cache` is not an install.
        """
        found = []
        for path in self.home.rglob("*"):
            relative = path.relative_to(self.home)
            if relative.parts[0] == ".cache" or path == self.decoy:
                continue
            if path.name == "llmlint" or path.name.startswith("llmlint-cli"):
                found.append(relative.as_posix())
        return sorted(found)


def isolated_host(tmp_path: Path) -> IsolatedHost:
    """A temporary HOME with the decoy first on PATH and the doubled judge behind it."""
    home = tmp_path / "home"
    home_bin = home / ".local" / "bin"
    home_bin.mkdir(parents=True)
    decoy_calls = tmp_path / "decoy-calls.log"
    decoy = home_bin / "llmlint"
    decoy.write_text(
        "#!/usr/bin/env bash\n"
        "# Another repository's llmlint, installed into the HOME every repository shares.\n"
        f'printf "%s\\n" "$*" >> "{decoy_calls}"\n'
        'echo "llmlint 0.0.0-decoy"\n',
        encoding="utf-8",
    )
    decoy.chmod(0o755)
    judge_dir = tmp_path / "judge"
    judge_dir.mkdir()
    judge = judge_dir / "claude"
    judge_script = judge.with_name("judge.py")
    judge_script.write_text(_DOUBLED_JUDGE.format(), encoding="utf-8")
    # Launched through uv, on the interpreter running the tests: no download, no env.
    judge.write_text(
        "#!/usr/bin/env bash\n"
        f'exec uv run --quiet --no-project --python "{sys.executable}" '
        f'--script "{judge_script}" "$@"\n',
        encoding="utf-8",
    )
    judge.chmod(0o755)
    # uv's package cache stays the host's own: a cache write is no install, and a
    # cold one would download every wheel again on each run. The outer Nx exports
    # FORCE_COLOR, under which uv colours the path even into a pipe, and an escape in
    # front makes it a relative path: a cache in whatever checkout is under test.
    cache = subprocess.run(
        ["uv", "cache", "dir", "--color", "never"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    env = {k: v for k, v in os.environ.items() if not k.startswith(_AMBIENT_PREFIXES)}
    env.update(
        HOME=str(home),
        PATH=os.pathsep.join([str(home_bin), os.environ["PATH"]]),
        UV_CACHE_DIR=cache,
        JUDGE_CALLS=str(tmp_path / "judge-calls.log"),
        ONEHARNESS_BIN_CLAUDE_CODE=str(judge),
        # The doubled judge answers claude-code; a codex the host has authenticated
        # must not be the harness that runs.
        ONEHARNESS_HARNESSES="claude-code",
    )
    return IsolatedHost(
        home=home,
        decoy=decoy,
        decoy_calls=decoy_calls,
        judge_calls=tmp_path / "judge-calls.log",
        env=env,
        decoy_bytes=decoy.read_bytes(),
    )
