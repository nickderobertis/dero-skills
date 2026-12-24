"""End-to-end: a repository composed from the skill runs only its own llmlint.

The repository is built from the skill's real templates: the composer's ``--ci-cd``
pins and gitignore, the justfile, ``setup-llmlint.sh``, ``session-setup.sh``, the Claude
settings and ``oneharness.toml``. It sits on a host where another repository's llmlint
is first on PATH, in the HOME every repository shares (``llmlint_isolation``). Its real
installer runs, and then every consumer runs the way a contributor or the checker runs
it: ``just lint-llm-validate``, ``just lint-llm``, ``just lint-llm-diff`` and
``check_repo_baseline.py --buildout``. None may reach the decoy, and each must report
the repository-local llmlint's own result. Only the paid model call is doubled.

The installer resolves ``llmlint-cli`` from PyPI. uv's package cache stays the host's
own, so a warm cache makes that cheap, but the index is still contacted.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest
from ci_cd_shape import compose
from llmlint_isolation import IsolatedHost, isolated_host
from test_check_repo_baseline import SCRIPT

SKILL_DIR = Path(__file__).resolve().parents[2]
ASSETS = SKILL_DIR / "assets"
FRAGMENTS = ASSETS / "llmlint"
# The contract's paths (references/llmlint.md), relative to the repository.
LLMLINT_BIN = Path(".tools/llmlint/bin/llmlint")
UV_TOOL_DIR = Path(".tools/llmlint/tools")

COMPOSER = SKILL_DIR / "scripts" / "compose_repo_plan.py"
# The composed config pins each fragment by its published URL; the repository gets a
# copy of the fragments and the pins point at it, so no run fetches a plugin.
PUBLISHED_FRAGMENT_RE = re.compile(
    r'"https://raw\.githubusercontent\.com/nickderobertis/dero-skills/main/'
    r'skills/bootstrap/create-repo/assets/llmlint/(\S+?)@1"'
)
# Where the copy sits: a path ending the way a local entry names a reference.
LOCAL_FRAGMENTS = "vendor/assets/llmlint"
# One more rule, which every Markdown file the branch changes is judged against.
# The scripts --ci-cd copies in name two rules only dero-skills' own config defines in
# their suppressions, so the composed config would refuse them; they are excluded here
# (a known gap in what the skill composes, not this test's subject).
EXTRA_CONFIG = """\
  - "scripts/nx-remote-cache.mjs"
  - "scripts/nx-version-free-inputs.mjs"
  - "scripts/gate-time-budget.mjs"
  - "scripts/actions-budget-figures.sh"
rules:
  - name: markdown_has_a_heading
    description: The Markdown file opens with a heading.
    files:
      include: ["**/*.md"]
"""


def run(repo: Path, host: IsolatedHost, *args: str, **env: str):
    return subprocess.run(
        args,
        cwd=repo,
        env={**host.env, **env},
        capture_output=True,
        text=True,
        timeout=600,
    )


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def compose_repository(root: Path) -> Path:
    """A repository as the skill generates it, committed, with a branch off main."""
    repo = compose(root, language="typescript")
    scripts = repo / "scripts"
    for template, target in (
        ("setup-llmlint.sh.template", scripts / "setup-llmlint.sh"),
        ("session-setup.sh.template", scripts / "session-setup.sh"),
        ("claude-settings.json.template", repo / ".claude" / "settings.json"),
        ("oneharness.toml.template", repo / "oneharness.toml"),
    ):
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ASSETS / template, target)
    for script in ("setup-llmlint.sh", "session-setup.sh"):
        (scripts / script).chmod(0o755)
    composed = subprocess.run(
        ["uv", "run", "--script", str(COMPOSER), "--shape", "cli"]
        + ["--language", "typescript", "--language", "bash"]
        + ["--llmlint-config", str(repo / "llmlint.yml")]
        + ["-o", str(repo.parent / "plan.md")],
        capture_output=True,
        text=True,
    )
    assert composed.returncode == 0, composed.stderr
    shutil.copytree(FRAGMENTS, repo / LOCAL_FRAGMENTS)
    config = repo / "llmlint.yml"
    localized, pins = PUBLISHED_FRAGMENT_RE.subn(
        rf'"{LOCAL_FRAGMENTS}/\1"', config.read_text(encoding="utf-8")
    )
    assert pins, localized
    exclude = '  exclude:\n    - "**/.git/**"\n'
    assert exclude in localized, localized
    head, tail = localized.split(exclude, 1)
    extra, rules = EXTRA_CONFIG.split("rules:", 1)
    excluded = "".join(f"  {line}\n" for line in extra.splitlines())
    config.write_text(
        head + exclude + excluded + tail + "rules:" + rules, encoding="utf-8"
    )
    (repo / "README.md").write_text("# demo\n", encoding="utf-8")
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "llmlint e2e")
    git(repo, "config", "user.email", "llmlint-e2e@example.invalid")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "chore: compose")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(repo, "switch", "-q", "-c", "change")
    (repo / "README.md").write_text("# demo\n\nA change to judge.\n", encoding="utf-8")
    git(repo, "commit", "-q", "-am", "docs: change the readme")
    return repo


def pinned_release(repo: Path) -> str:
    pins = (repo / ".github" / "ci-tool-versions").read_text(encoding="utf-8")
    return re.search(r"^llmlint-cli=(\S+)$", pins, re.MULTILINE).group(1)


@dataclass(frozen=True)
class Installed:
    """A composed repository after its real installer ran on an isolated host."""

    repo: Path
    host: IsolatedHost
    setup: subprocess.CompletedProcess[str]
    env_file: Path


# llmlint: ignore-block[expensive_tests_stay_behind_their_own_edge, shell_test_tiers_stay_split] the installer's real `uv tool install` at the pinned release is what these journeys prove, so no recording can stand in; the merge path's `check` must prove the composed layout, and this project depends only on the skill it drives, which the installer, templates and consumers all sit in. uv's package cache stays the host's, so a warm run only revalidates the index.
def install(tmp_path: Path) -> Installed:
    host = isolated_host(tmp_path)
    repo = compose_repository(tmp_path / "repo")
    env_file = tmp_path / "claude-session.env"
    setup = run(
        repo, host, "bash", "scripts/setup-llmlint.sh", CLAUDE_ENV_FILE=str(env_file)
    )
    return Installed(repo, host, setup, env_file)


# Another llmlint-cli release than the pin, for the replacement journey.
OTHER_RELEASE = "0.4.13"


def test_the_installer_reads_its_pin_outside_git_and_replaces_another_release(
    tmp_path,
):
    """The generated installer outside a Git worktree, against its pin file.

    With no worktree it finds the repository as its script directory's parent. A
    missing or malformed pin is reported and installs nothing, yet setup exits 0; a
    copy at another release than the pin is replaced by the pinned one.
    """
    host = isolated_host(tmp_path)
    repo = compose_repository(tmp_path / "repo")
    shutil.rmtree(repo / ".git")
    pin_file = repo / ".github" / "ci-tool-versions"
    pins = pin_file.read_text(encoding="utf-8")
    pin = pinned_release(repo)
    no_pin = "no llmlint-cli=<version> line in .github/ci-tool-versions"

    def setup() -> str:
        done = run(repo, host, "bash", "scripts/setup-llmlint.sh")
        assert done.returncode == 0, done.stderr
        return done.stderr

    pin_file.unlink()
    assert no_pin in setup()
    pin_file.write_text("llmlint-cli=latest\n", encoding="utf-8")
    assert no_pin in setup()
    assert not (repo / LLMLINT_BIN).exists()

    pin_file.write_text(
        pins.replace(f"llmlint-cli={pin}\n", f"llmlint-cli={OTHER_RELEASE}\n"),
        encoding="utf-8",
    )
    assert f"ready (llmlint {OTHER_RELEASE})" in setup()
    pin_file.write_text(pins, encoding="utf-8")
    assert f"installing llmlint-cli=={pin}" in setup()
    version = run(repo, host, str(repo / LLMLINT_BIN), "--version")
    assert version.stdout.strip() == f"llmlint {pin}"
    host.assert_decoy_untouched()
    assert host.home_llmlint_installs() == []


@pytest.fixture(scope="module")
def installed(tmp_path_factory) -> Installed:
    return install(tmp_path_factory.mktemp("repo-local-llmlint"))


def test_the_installer_installs_the_pin_into_the_repository_only(installed):
    repo, host = installed.repo, installed.host
    assert installed.setup.returncode == 0, installed.setup.stderr
    pin = pinned_release(repo)
    host.assert_decoy_untouched()
    # Nothing under the shared HOME: no llmlint linked into ~/.local/bin, no llmlint-cli
    # environment in uv's user tool directory.
    assert host.home_llmlint_installs() == []
    # The repository's own, at exactly the pinned release, in its gitignored directory.
    # --color never: Nx forces colour on, which would wrap the line in escapes.
    tools = run(
        repo,
        host,
        "uv",
        "--color",
        "never",
        "tool",
        "list",
        UV_TOOL_DIR=str(repo / UV_TOOL_DIR),
    )
    assert tools.returncode == 0, tools.stderr
    assert tools.stdout.splitlines()[0] == f"llmlint-cli v{pin}"
    version = run(repo, host, str(repo / LLMLINT_BIN), "--version")
    assert version.stdout.strip() == f"llmlint {pin}"
    git(repo, "check-ignore", "-q", str(LLMLINT_BIN))
    # The report names the bundled oneharness beside it, not one from PATH.
    assert f"ready (llmlint {pin})" in installed.setup.stderr
    bundled = repo / ".tools" / "llmlint" / "bin" / "oneharness"
    assert f"({bundled})" in installed.setup.stderr
    # The one PATH entry a session gets is inside the repository.
    assert installed.env_file.read_text(encoding="utf-8") == (
        f'export PATH={repo / ".tools" / "llmlint" / "bin"}:"$PATH"\n'
    )
    # Idempotent: a second run installs nothing.
    again = run(repo, host, "bash", "scripts/setup-llmlint.sh")
    assert again.returncode == 0, again.stderr
    assert "installing" not in again.stderr
    host.assert_decoy_untouched()


def test_a_later_session_call_resolves_the_repository_local_llmlint(
    installed, tmp_path
):
    """A later Bash call of the session sources the environment file the installer wrote.

    Its PATH is the one the host gave it, decoy first, with a directory holding a space
    appended. That PATH survives whole behind the repository's own bin directory, so a
    bare `llmlint` in the session is the repository's own at its pin.
    """
    repo, host = installed.repo, installed.host
    spaced = tmp_path / "dir with space"
    spaced.mkdir()
    existing = f"{host.env['PATH']}{os.pathsep}{spaced}"
    later = run(
        repo,
        host,
        "bash",
        "-c",
        'source "$1" && command -v llmlint && llmlint --version && printf %s "$PATH"',
        "later-call",
        str(installed.env_file),
        PATH=existing,
    )
    assert later.returncode == 0, later.stderr
    resolved, reported, path = later.stdout.split("\n", 2)
    assert resolved == str(repo / LLMLINT_BIN)
    assert reported == f"llmlint {pinned_release(repo)}"
    assert path == f"{(repo / LLMLINT_BIN).parent}{os.pathsep}{existing}"
    host.assert_decoy_untouched()


def test_lint_llm_validate_runs_the_repository_local_llmlint(installed):
    done = run(installed.repo, installed.host, "just", "lint-llm-validate")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "llmlint: static checks passed" in done.stdout + done.stderr
    installed.host.assert_decoy_untouched()


def test_lint_llm_judges_through_the_repository_local_llmlint(installed):
    host = installed.host
    before = host.judge_call_count()
    done = run(installed.repo, host, "just", "lint-llm", "README.md")
    assert done.returncode == 0, done.stdout + done.stderr
    assert re.search(r"\d+ rules?: \d+ passed, 0 failed", done.stdout), done.stdout
    assert host.judge_call_count() > before
    host.assert_decoy_untouched()


def test_lint_llm_diff_judges_the_branch_through_the_repository_local_llmlint(
    installed,
):
    host = installed.host
    before = host.judge_call_count()
    done = run(installed.repo, host, "just", "lint-llm-diff")
    assert done.returncode == 0, done.stdout + done.stderr
    assert re.search(r"\d+ rules?: \d+ passed, 0 failed", done.stdout), done.stdout
    assert host.judge_call_count() > before
    host.assert_decoy_untouched()


def test_buildout_surfaces_the_judges_violations_as_a_failing_invariant(installed):
    """The judge the repository's llmlint asks finds every buildout rule broken.

    The real llmlint reports those violations and the checker fails on them, naming
    them a structural issue. Only the judge's verdict differs from the passing run.
    """
    host = installed.host
    before = host.judge_call_count()
    done = run(
        installed.repo,
        host,
        "uv",
        "run",
        "--script",
        str(SCRIPT),
        str(installed.repo),
        "--buildout",
        JUDGE_HOLDS="false",
    )
    assert done.returncode == 1, done.stdout + done.stderr
    assert "structural issue" in done.stderr, done.stderr
    assert host.judge_call_count() > before
    host.assert_decoy_untouched()


def test_buildout_runs_the_repository_local_llmlint(installed):
    host = installed.host
    before = host.judge_call_count()
    done = run(
        installed.repo,
        host,
        "uv",
        "run",
        "--script",
        str(SCRIPT),
        str(installed.repo),
        "--buildout",
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "OK    baseline invariants satisfied" in done.stdout
    # The buildout tier's verdicts came from the judge the repository's llmlint asked.
    assert host.judge_call_count() > before
    host.assert_decoy_untouched()


def test_every_consumer_refuses_a_missing_install_then_the_installer_restores_it(
    tmp_path,
):
    fresh = install(tmp_path)
    repo, host = fresh.repo, fresh.host
    assert fresh.setup.returncode == 0, fresh.setup.stderr
    # An install missing only its bundled oneharness is incomplete: the checker
    # reports it missing rather than let llmlint reach some other oneharness.
    (repo / LLMLINT_BIN).with_name("oneharness").unlink()
    before = host.judge_call_count()
    buildout = run(
        repo, host, "uv", "run", "--script", str(SCRIPT), str(repo), "--buildout"
    )
    assert buildout.returncode == 1, buildout.stdout + buildout.stderr
    assert "llmlint is not installed in this repository" in buildout.stderr
    assert "no bundled oneharness at .tools/llmlint/bin/oneharness" in buildout.stderr
    assert "`just setup-llmlint`" in buildout.stderr
    assert host.judge_call_count() == before
    shutil.rmtree(repo / ".tools")
    missing = (
        "llmlint not installed at .tools/llmlint/bin/llmlint — run 'just setup-llmlint'"
    )
    for recipe in ("lint-llm-validate", "lint-llm", "lint-llm-diff"):
        done = run(repo, host, "just", recipe)
        assert done.returncode == 1, (recipe, done.stdout, done.stderr)
        assert missing in done.stdout, (recipe, done.stdout)
    buildout = run(
        repo, host, "uv", "run", "--script", str(SCRIPT), str(repo), "--buildout"
    )
    assert buildout.returncode == 1
    assert "llmlint is not installed in this repository" in buildout.stderr
    assert "`just setup-llmlint`" in buildout.stderr
    host.assert_decoy_untouched()
    # Recovery: the installer reinstalls the missing copy, and the recipes run again.
    restored = run(repo, host, "just", "setup-llmlint")
    assert restored.returncode == 0, restored.stderr
    assert f"installing llmlint-cli=={pinned_release(repo)}" in restored.stderr
    done = run(repo, host, "just", "lint-llm-validate")
    assert done.returncode == 0, done.stdout + done.stderr
    host.assert_decoy_untouched()
    assert host.home_llmlint_installs() == []


# llmlint: ignore-end[expensive_tests_stay_behind_their_own_edge, shell_test_tiers_stay_split]
