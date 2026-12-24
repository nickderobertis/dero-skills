"""This repository runs only its own llmlint, wherever its llmlint is reached from.

`just bootstrap` (scripts/setup-llmlint.sh) installs llmlint into the gitignored
.tools/llmlint/ at the `llmlint-cli=` pin of .github/ci-tool-versions, the contract the
create-repo skill states in references/llmlint.md. Every consumer here drives that
binary with a recording decoy llmlint first on PATH, standing in for another
repository's shared install (`llmlint_decoy_host`): the three recipes contributors and
CI run, and the `llmlint-tier` targets' commands exactly as project.json declares them.
Each must leave the decoy unused and report the repository-local binary's own result.
Only the paid model call is doubled.

The repository's CI workflow and Claude settings are read for the same property:
nothing installs llmlint except the installer, and nothing reaches it but the recipes.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from llmlint_decoy_host import DecoyHost, decoy_host

REPO = Path(__file__).resolve().parents[2]
LLMLINT = REPO / ".tools" / "llmlint" / "bin" / "llmlint"
PROJECT = REPO / "tests" / "llmlint" / "project.json"
# A judged run needs a changed file, and CI's main-branch checkout has no history to
# diff against: every file differs from git's empty tree, with no history needed.
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
JUDGED = re.compile(r"(\d+) rules?: (\d+) passed, 0 failed")


def pinned_release() -> str:
    pins = (REPO / ".github" / "ci-tool-versions").read_text(encoding="utf-8")
    return re.search(r"^llmlint-cli=(\S+)$", pins, re.MULTILINE).group(1)


@pytest.fixture(scope="module")
def host(tmp_path_factory) -> DecoyHost:
    host = decoy_host(tmp_path_factory.mktemp("decoy-host"))
    assert LLMLINT.is_file(), (
        f"no repository-local llmlint at {LLMLINT.relative_to(REPO)} — run "
        "`just setup-llmlint` (or `just bootstrap`)"
    )
    version = run(host, str(LLMLINT), "--version")
    # The repository's own, at exactly the release its pin names.
    assert version.stdout.strip() == f"llmlint {pinned_release()}"
    return host


def run(host: DecoyHost, *args: str, cwd: Path = REPO):
    return subprocess.run(
        args, cwd=cwd, env=host.env, capture_output=True, text=True, timeout=900
    )


def target_command(target: str) -> str:
    project = json.loads(PROJECT.read_text(encoding="utf-8"))
    return project["targets"][target]["command"]


def assert_ran_the_repository_local_llmlint(done) -> None:
    # `just` echoes each recipe line before running it.
    assert f"'{LLMLINT}' " in done.stderr, done.stderr


def test_just_lint_llm_validate(host):
    done = run(host, "just", "lint-llm-validate")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "llmlint: static checks passed" in done.stdout + done.stderr
    assert_ran_the_repository_local_llmlint(done)
    host.assert_decoy_untouched()


def test_just_lint_llm(host):
    before = host.judge_call_count()
    done = run(host, "just", "lint-llm", "README.md")
    assert done.returncode == 0, done.stdout + done.stderr
    assert JUDGED.search(done.stdout), done.stdout
    assert host.judge_call_count() > before
    host.assert_decoy_untouched()


def test_just_lint_llm_diff(host):
    before = host.judge_call_count()
    done = run(host, "just", "lint-llm-diff", f"{EMPTY_TREE}..HEAD", "README.md")
    assert done.returncode == 0, done.stdout + done.stderr
    assert JUDGED.search(done.stdout), done.stdout
    assert_ran_the_repository_local_llmlint(done)
    assert host.judge_call_count() > before
    host.assert_decoy_untouched()


def test_the_validate_target_command(host):
    done = run(host, "sh", "-c", target_command("validate"))
    assert done.returncode == 0, done.stdout + done.stderr
    assert "llmlint: static checks passed" in done.stdout + done.stderr
    host.assert_decoy_untouched()


def test_the_lint_llm_target_command(host):
    # Nx appends a caller's arguments to the command, as `just lint-llm` passes paths.
    before = host.judge_call_count()
    done = run(host, "sh", "-c", target_command("lint-llm") + " README.md")
    assert done.returncode == 0, done.stdout + done.stderr
    assert JUDGED.search(done.stdout), done.stdout
    assert host.judge_call_count() > before
    host.assert_decoy_untouched()


def test_without_the_install_every_consumer_says_to_run_setup_llmlint(host, tmp_path):
    # The same recipes and target commands in a checkout with no .tools/llmlint: each
    # refuses with the fix, and none falls back to the llmlint on PATH.
    shutil.copyfile(REPO / "justfile", tmp_path / "justfile")
    missing = (
        "llmlint not installed at .tools/llmlint/bin/llmlint — run 'just setup-llmlint'"
    )
    for recipe in ("lint-llm-validate", "lint-llm-diff"):
        done = run(host, "just", recipe, cwd=tmp_path)
        assert done.returncode == 1, (recipe, done.stdout, done.stderr)
        assert missing in done.stdout, (recipe, done.stdout)
    for target in ("validate", "lint-llm"):
        done = run(host, "sh", "-c", target_command(target), cwd=tmp_path)
        assert done.returncode == 1, (target, done.stdout, done.stderr)
        assert missing in done.stderr, (target, done.stderr)
    host.assert_decoy_untouched()


# The repository's own CI and settings, read for what GitHub and Claude Code run.


def ci_jobs() -> dict[str, str]:
    """Each job of ci.yml to its block's text: the 2-space keys under `jobs:`."""
    workflow = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    found: dict[str, list[str]] = {}
    current = None
    for line in workflow[workflow.index("\njobs:\n") + 7 :].splitlines():
        if re.fullmatch(r"  [A-Za-z0-9_-]+:", line):
            current = line.strip()[:-1]
            found[current] = []
        elif current is not None:
            found[current].append(line)
    return {name: "\n".join(body) for name, body in found.items()}


def run_commands(job: str) -> list[str]:
    """The shell lines of a job's `run:` steps, inline or block scalars."""
    commands: list[str] = []
    block_indent: int | None = None
    for line in job.splitlines():
        indent = len(line) - len(line.lstrip())
        if block_indent is not None:
            if line.strip() and indent <= block_indent:
                block_indent = None
            else:
                if line.strip() and not line.strip().startswith("#"):
                    commands.append(line.strip())
                continue
        stripped = line.strip()
        if stripped.startswith("run:"):
            value = stripped.removeprefix("run:").strip()
            if value in ("|", ">"):
                block_indent = indent
            else:
                commands.append(value)
    return commands


def recipe_body(name: str) -> list[str]:
    lines = (REPO / "justfile").read_text(encoding="utf-8").splitlines()
    start = next(
        i for i, line in enumerate(lines) if line.startswith((f"{name}:", f"{name} "))
    )
    body = []
    for line in lines[start + 1 :]:
        if not line.startswith("    "):
            break
        body.append(line.strip())
    return body


def test_ci_installs_llmlint_only_through_the_installer_and_runs_it_by_recipe():
    jobs = ci_jobs()
    # The recipes CI calls install through scripts/setup-llmlint.sh.
    assert "./scripts/setup-llmlint.sh" in recipe_body("bootstrap")
    assert recipe_body("setup-llmlint") == ["./scripts/setup-llmlint.sh"]
    expected = {
        "check": {"just bootstrap", "just check"},
        "check-all": {"just bootstrap", "just check all"},
        "llmlint": {
            "just bootstrap",
            "just lint-llm-validate --diff-base origin/main",
            "just llmlint-cases run --affected",
            "just lint-llm-diff origin/main",
        },
    }
    for name, recipes in expected.items():
        job = jobs[name]
        assert ".local/bin" not in job, name
        commands = run_commands(job)
        assert not any(
            "GITHUB_PATH" in c and "bun pm bin" not in c for c in commands
        ), (name, commands)
        assert not any("uv tool install" in c for c in commands), (name, commands)
        # llmlint is reached only through recipes (`just check` reaches it through
        # the `llmlint-tier` Nx targets, held above); a message naming it runs nothing.
        reaching = {
            c
            for c in commands
            if (c.startswith("just ") or "llmlint" in c or "lint-llm" in c)
            and not c.startswith(("echo ", '"'))
        }
        assert reaching == recipes, (name, reaching)


def test_the_settings_grant_no_bare_llmlint():
    settings = json.loads(
        (REPO / ".claude" / "settings.json").read_text(encoding="utf-8")
    )
    grants = settings["permissions"]["allow"]
    assert [g for g in grants if g.removeprefix("Bash(").startswith("llmlint")] == []
    hooks = [
        h["command"] for e in settings["hooks"]["SessionStart"] for h in e["hooks"]
    ]
    assert hooks == ['bash "$CLAUDE_PROJECT_DIR/scripts/session-setup.sh"']
