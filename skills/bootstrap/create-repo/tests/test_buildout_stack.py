"""`check_repo_baseline.py --buildout` reads the stack from llmlint.yml.

The real composer writes a repository's llmlint.yml and, for the same flags, the
buildout config it would have run. The real checker then audits that repository, and
the fragments it hands to the repository's llmlint must be the ones the composer
picked: the drift gate between the two scripts' selection. What sits at the
repository's llmlint path only records the config it is handed, because which fragments
reach llmlint is the subject; test_repo_local_llmlint_e2e.py runs the real one.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest
from test_check_repo_baseline import SCRIPT, SKILL_DIR, make_repo

COMPOSER = SKILL_DIR / "scripts" / "compose_repo_plan.py"
FRAGMENTS = SKILL_DIR / "assets" / "llmlint"
FRAGMENT_RE = re.compile(r"/buildout/([\w/-]+)\.llmlint\.yml")
HOSTED_RE = re.compile(
    r'"https://[^"]*/dero-skills/main/[^"]*?(assets/llmlint/[^"@]+)@1"'
)
# Copies the last config it is given, which is the checker's buildout one.
RECORDER = """\
#!/bin/sh
while [ $# -gt 0 ]; do
  if [ "$1" = -c ]; then cp "$2" "$(dirname "$0")/handed.yml"; fi
  shift
done
"""


def names(*parts: str) -> list[str]:
    return sorted(
        p.stem for p in (SKILL_DIR / "references").joinpath(*parts).glob("*.md")
    )


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["uv", "run", "--script", *args], capture_output=True, text=True
    )


def compose(
    root: Path, shape: str, *languages: str, releasing: bool = False
) -> set[str]:
    """Write ``root``'s llmlint.yml; the buildout fragments the composer picks for it."""
    buildout = root / "composed-buildout.yml"
    flags = [flag for language in languages for flag in ("--language", language)]
    flags += ["--releasing"] if releasing else []
    done = run(
        *(str(COMPOSER), "--shape", shape, *flags, "-o", str(root / "plan.md")),
        *("--llmlint-config", str(root / "llmlint.yml")),
        *("--llmlint-buildout-config", str(buildout)),
    )
    assert done.returncode == 0, done.stderr
    return set(FRAGMENT_RE.findall(buildout.read_text(encoding="utf-8")))


def composed_repo(tmp_path: Path, config: str) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    repo = make_repo(root, llmlint=config)
    tools = repo / ".tools" / "llmlint" / "bin"
    tools.mkdir(parents=True)
    for tool in ("llmlint", "oneharness"):
        (tools / tool).write_text(RECORDER, encoding="utf-8")
        (tools / tool).chmod(0o755)
    return repo


def handed_fragments(repo: Path) -> list[str]:
    done = run(str(SCRIPT), str(repo), "--buildout")
    assert done.returncode == 0, done.stdout + done.stderr
    handed = repo / ".tools" / "llmlint" / "bin" / "handed.yml"
    return FRAGMENT_RE.findall(handed.read_text(encoding="utf-8"))


STACKS = [(s, (lang,)) for s in names("shapes") for lang in names("languages")]


@pytest.mark.parametrize(
    ("shape", "languages"), [*STACKS, ("cli", ("rust", "python", "bash"))]
)
def test_the_buildout_runs_what_the_composer_picks(tmp_path, shape, languages):
    picked = compose(tmp_path, shape, *languages)
    config = (tmp_path / "llmlint.yml").read_text(encoding="utf-8")
    handed = handed_fragments(composed_repo(tmp_path, config))
    assert sorted(handed) == sorted(picked)
    if (shape, languages) == ("cli", ("rust", "python", "bash")):
        assert {"intersections/rust-cli", "intersections/python-cli"} <= picked


def test_local_plugin_entries_name_the_same_stack(tmp_path):
    picked = compose(tmp_path, "cli", "python", releasing=True)
    assert {"intersections/python-cli", "releasing"} <= picked
    hosted = (tmp_path / "llmlint.yml").read_text(encoding="utf-8")
    local, count = HOSTED_RE.subn(r'"vendor/\1"', hosted)
    assert count and "dero-skills" not in local
    repo = composed_repo(tmp_path, local)
    shutil.copytree(FRAGMENTS, repo / "vendor" / "assets" / "llmlint")
    assert sorted(handed_fragments(repo)) == sorted(picked)


def test_a_config_naming_no_fragment_is_told_how_to_compose_one(tmp_path):
    # The recorded line an older AGENTS.md may still hold is not read for the stack.
    repo = composed_repo(tmp_path, 'plugins:\n  - "rules/ours.llmlint.yml"\n')
    (repo / "AGENTS.md").write_text(
        "# AGENTS\n\n## Stack and composition\n\n- References composed: shapes/cli.md\n",
        encoding="utf-8",
    )
    done = run(str(SCRIPT), str(repo), "--buildout")
    assert done.returncode == 1
    assert "cannot determine the stack for the buildout run" in done.stderr
    assert "compose_repo_plan.py --shape" in done.stderr
    assert "--llmlint-config llmlint.yml" in done.stderr
    assert not (repo / ".tools" / "llmlint" / "bin" / "handed.yml").exists()
