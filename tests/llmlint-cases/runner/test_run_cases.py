"""The runner of the cases, driven as `just llmlint-cases` drives it.

The first journeys run the real script, with this checkout's own llmlint-test and
llmlint, in a small repository cloned from a local remote that holds `rule-examples`.
The last installs both tools with the repository's real installer in a clean clone of
this repository and checks its real cases. Only the paid model call is ever doubled.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import NewType

import pytest
from llmlint_isolation import IsolatedHost, isolated_host

REPO_ROOT = Path(__file__).resolve().parents[3]
RUNNER = Path(__file__).with_name("run_cases.py")
CASES = Path("tests/llmlint-cases/cases")
BIN_DIR = Path(".tools/llmlint/bin")

LLMLINT_CONFIG = """\
rules:
  - name: page_has_a_heading
    description: true when the page opens with a heading, false when it does not.
    files:
      include: ["**/*.md"]
"""
CommitId = NewType("CommitId", str)

SETTINGS = 'cases: ["cases/**/*.yaml"]\n'


def run(cwd: Path, *args: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args, cwd=cwd, env=env, capture_output=True, text=True, timeout=600
    )


def git(cwd: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    done = run(cwd, "git", *args, env=env)
    assert done.returncode == 0, (args, done.stderr)
    return done.stdout.strip()


def commit(repo: Path, message: str) -> CommitId:
    git(repo, "add", "--all")
    git(repo, "commit", "--quiet", "-m", message)
    return CommitId(git(repo, "rev-parse", "HEAD"))


def write(repo: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def case_file(name: str, example: CommitId, base: CommitId) -> str:
    return (
        "schema_version: 1\n"
        "cases:\n"
        f"  - name: {name}\n"
        f"    commit: {example}\n"
        f"    base: {base}\n"
        "    expect:\n"
        "      - { rule: page_has_a_heading, result: pass }\n"
    )


@dataclass(frozen=True)
class State:
    """Everything of a checkout and its remote that a run could disturb."""

    branch: str
    branches_and_tags: str
    fetched: str
    staged: str
    status: str
    config: str
    worktrees: str
    remote: str
    files: dict[Path, str]


@dataclass(frozen=True)
class Checkout:
    """A clone whose case names a commit only its remote's rule-examples branch has."""

    repo: Path
    remote: Path
    host: IsolatedHost
    example: CommitId
    base: CommitId

    def cases(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        script = ("uv", "run", "--no-project", str(RUNNER))
        return run(self.repo, *script, *args, env={**self.host.env, **env})

    def state(self) -> State:
        return State(
            branch=git(self.repo, "symbolic-ref", "HEAD"),
            branches_and_tags=git(self.repo, "for-each-ref", "refs/heads", "refs/tags"),
            fetched=(self.repo / ".git" / "FETCH_HEAD").read_text(encoding="utf-8"),
            staged=git(self.repo, "diff", "--cached"),
            status=git(self.repo, "status", "--porcelain=v2"),
            config=git(self.repo, "config", "--local", "--list"),
            worktrees=git(self.repo, "worktree", "list"),
            remote=git(self.remote, "for-each-ref"),
            files={
                path.relative_to(self.repo): path.read_text(encoding="utf-8")
                for path in self.repo.rglob("*")
                if path.is_file()
                and path.relative_to(self.repo).parts[0] not in (".git", ".tools")
            },
        )


@pytest.fixture
def checkout(tmp_path: Path) -> Checkout:
    author = tmp_path / "author"
    author.mkdir()
    git(author, "init", "--quiet", "--initial-branch=main")
    git(author, "config", "user.name", "cases")
    git(author, "config", "user.email", "cases@example.invalid")
    write(
        author,
        {
            ".gitignore": "/.tools\n",
            "llmlint.yml": LLMLINT_CONFIG,
            "tests/llmlint-cases/llmlint-test.yaml": SETTINGS,
        },
    )
    base = commit(author, "chore: start")
    git(author, "switch", "--quiet", "--create", "rule-examples")
    write(author, {"page.md": "# Page\n"})
    example = commit(author, "docs: add a page")
    # A plain fetch would bring this tag along with the commit it marks.
    git(author, "tag", "example-tag")
    git(author, "switch", "--quiet", "main")
    write(author, {f"{CASES}/page.yaml": case_file("page", example, base)})
    commit(author, "test: name the example")

    remote = tmp_path / "remote.git"
    git(tmp_path, "clone", "--quiet", "--bare", str(author), str(remote))
    repo = tmp_path / "checkout"
    git(tmp_path, "clone", "--quiet", "--single-branch", str(remote), str(repo))
    # What the checkout fetched last, which a later `git merge FETCH_HEAD` would read.
    git(repo, "fetch", "--quiet", "origin", "main")
    (repo / ".tools").mkdir()
    (repo / ".tools" / "llmlint").symlink_to(REPO_ROOT / ".tools" / "llmlint")
    return Checkout(repo, remote, isolated_host(tmp_path / "host"), example, base)


def test_joining_the_examples_leaves_the_checkout_and_remote_unchanged(checkout):
    before = checkout.state()
    done = checkout.cases("check")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "1 case(s): 1 ready, 0 refused" in done.stdout
    assert checkout.state() == before
    checkout.host.assert_decoy_untouched()


def test_git_variables_a_hook_sets_do_not_redirect_the_run(checkout, tmp_path):
    # git exports these to the hooks it runs, `just` and the runner among them.
    other = tmp_path / "other"
    git(tmp_path, "init", "--quiet", str(other))
    leaked = {"GIT_DIR": str(other / ".git"), "GIT_WORK_TREE": str(other)}
    leaked["GIT_INDEX_FILE"] = str(other / ".git" / "index")
    before = checkout.state()
    done = checkout.cases("check", **leaked)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "1 case(s): 1 ready" in done.stdout
    assert checkout.state() == before
    assert not (other / ".git" / "index").exists()


def test_uncommitted_work_is_checked_as_it_stands_and_kept(checkout):
    cases = checkout.repo / CASES
    write(checkout.repo, {f"{CASES}/later.yaml": "# deleted, uncommitted, below\n"})
    git(checkout.repo, "config", "user.name", "cases")
    git(checkout.repo, "config", "user.email", "cases@example.invalid")
    commit(checkout.repo, "test: add a case file that does not parse")
    (cases / "later.yaml").unlink()
    edited = case_file("edited", checkout.example, checkout.base)
    # Its commit and base are swapped, so it is refused.
    untracked = case_file("untracked", checkout.base, checkout.example)
    files = {f"{CASES}/page.yaml": edited, f"{CASES}/untracked.yaml": untracked}
    write(checkout.repo, {**files, "staged.md": "# A\n"})
    git(checkout.repo, "add", "staged.md")
    write(checkout.repo, {"staged.md": "# B\n"})
    before = checkout.state()
    done = checkout.cases("check")
    assert done.returncode == 1, done.stdout + done.stderr
    assert "ready edited" in done.stdout
    assert "2 case(s): 1 ready, 1 refused" in done.stdout
    assert checkout.state() == before


def test_run_judges_the_cases_and_fails_with_them(checkout):
    before = checkout.state()
    passed = checkout.cases("run", "page")
    assert passed.returncode == 0, passed.stdout + passed.stderr
    assert "1 case(s): 1 passed, 0 failed" in passed.stdout
    failed = checkout.cases("run", "page", JUDGE_HOLDS="false")
    assert failed.returncode == 1, failed.stdout + failed.stderr
    assert "1 case(s): 0 passed, 1 failed" in failed.stdout
    assert checkout.host.judge_call_count() >= 2
    assert checkout.state() == before
    checkout.host.assert_decoy_untouched()


def test_a_remote_without_the_examples_stops_the_run_and_says_so(checkout):
    git(checkout.remote, "branch", "--delete", "--force", "rule-examples")
    before = checkout.state()
    done = checkout.cases("check")
    assert done.returncode == 2, done.stdout + done.stderr
    assert "cannot fetch the example commits, branch rule-examples of origin" in (
        done.stderr
    )
    assert "couldn't find remote ref refs/heads/rule-examples" in done.stderr
    assert "--examples-from" in done.stderr
    assert checkout.state() == before


def test_another_source_serves_the_examples_when_the_remote_cannot(checkout, tmp_path):
    elsewhere = checkout.remote.rename(tmp_path / "elsewhere.git")
    done = checkout.cases("check")
    assert done.returncode == 2, done.stdout + done.stderr
    assert "cannot fetch the example commits" in done.stderr
    assert str(checkout.remote) in done.stderr
    recovered = checkout.cases("check", "--examples-from", str(elsewhere))
    assert recovered.returncode == 0, recovered.stdout + recovered.stderr


@pytest.mark.parametrize("missing", ["llmlint-test", "llmlint", "oneharness"])
def test_a_missing_tool_stops_the_run_and_names_the_installer(checkout, missing):
    tools = checkout.repo / ".tools" / "llmlint"
    tools.unlink()
    (tools / "bin").mkdir(parents=True)
    for tool in {"llmlint-test", "llmlint", "oneharness"} - {missing}:
        (tools / "bin" / tool).symlink_to(REPO_ROOT / BIN_DIR / tool)
    before = checkout.state()
    done = checkout.cases("check")
    assert done.returncode == 2, done.stdout + done.stderr
    assert (
        f"{missing} not installed at {BIN_DIR / missing} — run 'just setup-llmlint'"
        in done.stderr
    )
    assert checkout.state() == before


# llmlint: ignore-block[expensive_tests_stay_behind_their_own_edge, shell_test_tiers_stay_split, external_service_suite_stays_out_of_the_affected_tier] the installer's real `uv tool install` at the pinned releases, and the fetch of the published example commits, are what this journey proves, so no recording can stand in, and the merge path's `check` must prove them; this project's inputs are already only the runner, the cases, the rules, the pins and the installer. uv's and bun's package caches stay the host's, so a warm run only revalidates the indexes.
def pinned(package: str) -> str:
    pins = (REPO_ROOT / ".github" / "ci-tool-versions").read_text(encoding="utf-8")
    return re.search(rf"^{package}=(\S+)$", pins, re.MULTILINE).group(1)


def clean_clone(target: Path) -> Path:
    """A clone of this repository with its working files, fetching from its origin."""
    git(REPO_ROOT, "clone", "--quiet", "--no-local", str(REPO_ROOT), str(target))
    git(
        target,
        "remote",
        "set-url",
        "origin",
        git(REPO_ROOT, "remote", "get-url", "origin"),
    )
    listed = git(REPO_ROOT, "ls-files", "--cached", "--others", "--exclude-standard")
    for name in listed.splitlines():
        source, copy = REPO_ROOT / name, target / name
        if source.is_symlink() or not source.is_file():
            continue
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, copy)
    return target


def test_the_installer_installs_both_pins_and_the_cases_check_from_a_clean_clone(
    tmp_path,
):
    host = isolated_host(tmp_path)
    bun_cache = run(REPO_ROOT, "bun", "pm", "cache", env=dict(os.environ))
    assert bun_cache.returncode == 0 and bun_cache.stdout.strip(), bun_cache.stderr
    env = {
        **host.env,
        "BUN_INSTALL_CACHE_DIR": bun_cache.stdout.strip(),
        "HUSKY": "0",
        "NX_DAEMON": "false",
    }
    repo = clean_clone(tmp_path / "clone")
    assert not (repo / BIN_DIR).exists()

    setup = run(repo, "bash", "scripts/setup-llmlint.sh", env=env)
    assert setup.returncode == 0, setup.stderr
    for tool in ("llmlint", "llmlint-test"):
        version = run(repo, str(repo / BIN_DIR / tool), "--version", env=env)
        assert version.stdout.strip() == f"{tool} {pinned(f'{tool}-cli')}", setup.stderr
    # Both pins met, a second run installs nothing.
    again = run(repo, "bash", "scripts/setup-llmlint.sh", env=env)
    assert again.returncode == 0 and "installing" not in again.stderr, again.stderr
    # Neither landed in the HOME that every repository on a host shares.
    assert host.home_llmlint_installs() == []
    host.assert_decoy_untouched()

    installed = run(repo, "bun", "install", "--frozen-lockfile", env=env)
    assert installed.returncode == 0, installed.stderr
    done = run(repo, "just", "llmlint-cases", "check", "--deny-warnings", env=env)
    assert done.returncode == 0, done.stdout + done.stderr
    assert re.search(r"(\d+) case\(s\): \1 ready, 0 refused", done.stdout), done.stdout
    host.assert_decoy_untouched()


# llmlint: ignore-end[expensive_tests_stay_behind_their_own_edge, shell_test_tiers_stay_split, external_service_suite_stays_out_of_the_affected_tier]
