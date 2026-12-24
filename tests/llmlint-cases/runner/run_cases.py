"""Run llmlint-test over this repository's rule cases.

Usage:
    run_cases.py check|run [--examples-from SOURCE] [LLMLINT_TEST_ARGS...]

llmlint-test judges a case only when its commit is in HEAD's history, and the example
commits live on the never-merged `rule-examples` branch. This fetches that branch and
joins it to the checkout's state with a merge commit that changes no file, checked out
in a temporary worktree. The checkout's branch, index, files and remote stay as they
were, and uncommitted rule and case edits are judged as they stand.

``--examples-from`` names another remote, URL or path to fetch the branch from; the
default is `origin`. Every other argument goes to llmlint-test.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

EXAMPLES_BRANCH = "rule-examples"
# Private to this runner, so the fetch moves no branch or tag of the checkout's.
EXAMPLES_REF = f"refs/llmlint-cases/{EXAMPLES_BRANCH}"
SETTINGS = "tests/llmlint-cases/llmlint-test.yaml"
BIN_DIR = Path(".tools/llmlint/bin")
TOOLS = ("llmlint-test", "llmlint", "oneharness")
# The join commits are discarded, so they need no configured identity.
JOIN_IDENTITY = {
    f"GIT_{role}_{field}": value
    for role in ("AUTHOR", "COMMITTER")
    for field, value in (
        ("NAME", "llmlint-cases"),
        ("EMAIL", "llmlint-cases@example.invalid"),
    )
}


class RunnerError(Exception):
    """The cases cannot run; the message names the cause and the fix."""


def base_env() -> dict[str, str]:
    """The environment without git's own variables, which a hook would leak in."""
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def git(cwd: Path, *args: str, **env: str) -> str:
    done = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env={**base_env(), **env},
        capture_output=True,
        text=True,
    )
    if done.returncode != 0:
        raise RunnerError(f"`git {args[0]}` failed: {done.stderr.strip()}")
    return done.stdout.strip()


def require_tools(root: Path) -> None:
    for tool in TOOLS:
        if not os.access(root / BIN_DIR / tool, os.X_OK):
            raise RunnerError(
                f"{tool} not installed at {BIN_DIR / tool} — run 'just setup-llmlint'"
            )


def fetch_examples(root: Path, source: str) -> None:
    try:
        git(
            root,
            "fetch",
            "--quiet",
            "--no-tags",
            "--no-write-fetch-head",
            "--",
            source,
            f"+refs/heads/{EXAMPLES_BRANCH}:{EXAMPLES_REF}",
        )
    except RunnerError as exc:
        raise RunnerError(
            f"cannot fetch the example commits, branch {EXAMPLES_BRANCH} of {source}: "
            f"{exc}\n      fix: check that the remote is reachable and has the branch, "
            "or name another source with --examples-from"
        ) from exc


def working_tree(root: Path, scratch: Path) -> str:
    """The checkout's files as a tree, uncommitted ones included, by a scratch index."""
    index = {"GIT_INDEX_FILE": str(scratch / "index")}
    git(root, "read-tree", "HEAD", **index)
    git(root, "add", "--all", **index)
    return git(root, "write-tree", **index)


def join(root: Path, scratch: Path) -> str:
    """A merge of the examples' history into the checkout's state, changing no file."""
    tree = working_tree(root, scratch)
    head = git(root, "rev-parse", "HEAD")
    if tree != git(root, "rev-parse", "HEAD^{tree}"):
        message = "uncommitted changes under test"
        head = git(
            root, "commit-tree", tree, "-p", head, "-m", message, **JOIN_IDENTITY
        )
    parents = ("-p", head, "-p", EXAMPLES_REF)
    message = f"join {EXAMPLES_BRANCH}"
    return git(root, "commit-tree", tree, *parents, "-m", message, **JOIN_IDENTITY)


@contextmanager
def joined_worktree(root: Path) -> Iterator[Path]:
    with tempfile.TemporaryDirectory(prefix="llmlint-cases-") as tmp:
        scratch = Path(tmp)
        tree = scratch / "checkout"
        commit = join(root, scratch)
        git(root, "worktree", "add", "--quiet", "--detach", str(tree), commit)
        try:
            yield tree
        finally:
            git(root, "worktree", "remove", "--force", str(tree))


def run_llmlint_test(root: Path, tree: Path, command: str, args: list[str]) -> int:
    bin_dir = root / BIN_DIR
    oneharness = str(bin_dir / "oneharness")
    env = base_env() | {
        "LLMLINT_TEST_LLMLINT__BIN": str(bin_dir / "llmlint"),
        "LLMLINT_TEST_JUDGE__ONEHARNESS_BIN": oneharness,
        "LLMLINT_ONEHARNESS_BIN": oneharness,
    }
    argv = [str(bin_dir / "llmlint-test"), command, "--config", SETTINGS, *args]
    return subprocess.run(argv, cwd=tree, env=env).returncode


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="llmlint-cases",
        description=__doc__.splitlines()[0],
        allow_abbrev=False,
    )
    parser.add_argument("command", choices=("check", "run"))
    parser.add_argument("--examples-from", default="origin", metavar="SOURCE")
    options, passed_on = parser.parse_known_args(argv)
    try:
        root = Path(git(Path.cwd(), "rev-parse", "--show-toplevel"))
        require_tools(root)
        fetch_examples(root, options.examples_from)
        with joined_worktree(root) as tree:
            return run_llmlint_test(root, tree, options.command, passed_on)
    except RunnerError as exc:
        print(f"llmlint-cases: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
