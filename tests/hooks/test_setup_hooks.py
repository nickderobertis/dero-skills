"""Exercise the actual prepare command, Husky and Git against a local remote."""

import json
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]


def run(repo, *args, env=None, check=True):
    return subprocess.run(
        args, cwd=repo, env=env, text=True, capture_output=True, check=check
    )


def test_prepare_and_push_journeys(tmp_path):
    repo = tmp_path / "clone"
    repo.mkdir()
    remote = tmp_path / "remote.git"
    run(tmp_path, "git", "init", "--bare", str(remote))
    run(repo, "git", "init", "-b", "main")
    run(repo, "git", "config", "user.name", "Hook test")
    run(repo, "git", "config", "user.email", "hooks@example.invalid")
    run(repo, "git", "remote", "add", "origin", str(remote))
    for name in ("package.json", "commitlint.config.js"):
        shutil.copy2(ROOT / name, repo / name)
    shutil.copytree(
        ROOT / ".husky", repo / ".husky", ignore=shutil.ignore_patterns("_")
    )
    (repo / "tools").mkdir()
    shutil.copy2(ROOT / "tools/setup-hooks.mjs", repo / "tools/setup-hooks.mjs")
    (repo / "node_modules").symlink_to(ROOT / "node_modules", target_is_directory=True)
    env = os.environ.copy()
    env.pop("HUSKY", None)
    trace = tmp_path / "push-trace.json"
    env["GIT_TRACE2_EVENT"] = str(trace)
    run(repo, "bun", "run", "prepare", env=env)
    assert run(repo, "git", "config", "core.hooksPath").stdout.strip() == ".husky/_"
    assert not (repo / ".husky/_/pre-push").exists()
    assert (repo / ".husky/_/commit-msg").is_file()
    dispatchers = {
        p.name: p.read_bytes() for p in (repo / ".husky/_").iterdir() if p.is_file()
    }
    # Commitlint still executes through the real Husky commit-msg dispatcher.
    run(repo, "git", "add", ".")
    rejected = run(repo, "git", "commit", "-m", "invalid subject", env=env, check=False)
    assert rejected.returncode != 0
    assert "subject-empty" in rejected.stdout + rejected.stderr
    run(repo, "git", "commit", "-m", "fix: initial fixture", env=env)
    artifacts = repo / "visuals"
    artifacts.mkdir()
    (artifacts / "baseline.png").write_bytes(b"unchanged baseline")
    (artifacts / "gallery.html").write_text("unchanged gallery")
    before = {p.name: p.read_bytes() for p in artifacts.iterdir()}

    def push():
        trace.write_text("")
        run(repo, "git", "push", "origin", "main", env=env)
        expected = run(repo, "git", "rev-parse", "HEAD").stdout.strip()
        actual = run(tmp_path, "git", "--git-dir", str(remote), "rev-parse", "main")
        assert actual.stdout.strip() == expected
        events = [json.loads(line) for line in trace.read_text().splitlines()]
        children = [e for e in events if e.get("event") == "child_start"]
        assert children  # Trace observes the real receive-pack subprocess.
        assert all(e.get("child_class") != "hook" for e in children)
        assert all(
            not any(
                word in " ".join(e.get("argv", []))
                for word in ("just", "llmlint", "capture")
            )
            for e in children
        )
        assert {p.name: p.read_bytes() for p in artifacts.iterdir()} == before

    push()
    (repo / "llmlint.yml").write_text("# guarded path changed\n")
    run(repo, "git", "add", "llmlint.yml")
    run(repo, "git", "commit", "-m", "fix: change guarded path", env=env)
    push()
    push()  # Up-to-date push also executes no hook.
    # Reproduce an existing clone's old Husky-generated dispatcher, then rerun.
    run(repo, "node", "node_modules/husky/bin.js", env=env)
    assert (repo / ".husky/_/pre-push").exists()
    run(repo, "bun", "run", "prepare", env=env)
    assert not (repo / ".husky/_/pre-push").exists()
    assert {
        p.name: p.read_bytes() for p in (repo / ".husky/_").iterdir() if p.is_file()
    } == dispatchers
    push()


def test_prepare_respects_disabled_husky(tmp_path):
    run(tmp_path, "git", "init")
    run(tmp_path, "git", "config", "core.hooksPath", "shared-hooks")
    (tmp_path / "tools").mkdir()
    shutil.copy2(ROOT / "tools/setup-hooks.mjs", tmp_path / "tools/setup-hooks.mjs")
    shutil.copy2(ROOT / "package.json", tmp_path / "package.json")
    (tmp_path / "node_modules").symlink_to(
        ROOT / "node_modules", target_is_directory=True
    )
    env = {**os.environ, "HUSKY": "0"}
    run(tmp_path, "bun", "run", "prepare", env=env)
    assert (
        run(tmp_path, "git", "config", "core.hooksPath").stdout.strip()
        == "shared-hooks"
    )
    assert not (tmp_path / ".husky").exists()


def test_prepare_outside_git_reports_failure_and_recovers(tmp_path):
    (tmp_path / "tools").mkdir()
    shutil.copy2(ROOT / "tools/setup-hooks.mjs", tmp_path / "tools/setup-hooks.mjs")
    shutil.copy2(ROOT / "package.json", tmp_path / "package.json")
    (tmp_path / "node_modules").symlink_to(
        ROOT / "node_modules", target_is_directory=True
    )
    env = os.environ.copy()
    env.pop("HUSKY", None)
    failed = run(tmp_path, "bun", "run", "prepare", env=env, check=False)
    assert failed.returncode != 0
    assert "run hook setup from a Git checkout" in failed.stderr
    assert not (tmp_path / ".husky").exists()
    run(tmp_path, "git", "init")
    run(tmp_path, "bun", "run", "prepare", env=env)
    assert run(tmp_path, "git", "config", "core.hooksPath").stdout.strip() == ".husky/_"
    assert not (tmp_path / ".husky/_/pre-push").exists()
    assert (tmp_path / ".husky/_/commit-msg").is_file()


# llmlint: ignore-block[shell_test_tiers_stay_split] these journeys prove the installer's real `uv tool install` at the pinned release, as SessionStart runs it, so nothing offline can stand in; this project's `hookSetup` input is already exactly the session-setup and setup-llmlint scripts and the pin file, so a project of their own would be scoped to the same files and re-run on the same edits. uv's package cache stays the host's, so a warm run only revalidates the index.
PIN_LINE_PREFIX = "llmlint-cli="
TEST_PIN_LINE_PREFIX = "llmlint-test-cli="
# Another llmlint-cli release than the pin, for the replacement journey; the pinned
# llmlint-test, installed in the same environment, accepts it too.
OTHER_RELEASE = "0.4.23"


def pinned_release(prefix=PIN_LINE_PREFIX):
    pins = (ROOT / ".github/ci-tool-versions").read_text(encoding="utf-8")
    return next(
        line.split("=", 1)[1] for line in pins.splitlines() if line.startswith(prefix)
    )


def scratch_checkout(tmp_path, *, git=True):
    """This repository's installer scripts and pin file, alone in a scratch directory."""
    repo = tmp_path / "checkout"
    (repo / "scripts").mkdir(parents=True)
    (repo / ".github").mkdir()
    for name in ("session-setup.sh", "setup-llmlint.sh"):
        shutil.copy2(ROOT / "scripts" / name, repo / "scripts" / name)
    shutil.copy2(ROOT / ".github/ci-tool-versions", repo / ".github/ci-tool-versions")
    if git:
        run(repo, "git", "init", "-q")
    return repo


class DecoyHome:
    """A temporary HOME whose .local/bin holds a recording decoy llmlint, first on PATH.

    The decoy is another repository's shared install. uv's package cache stays the
    host's: a cache write is no install, and a cold cache would download every wheel.
    """

    def __init__(self, tmp_path):
        self.home = tmp_path / "home"
        home_bin = self.home / ".local" / "bin"
        home_bin.mkdir(parents=True)
        self.calls = tmp_path / "decoy-calls.log"
        self.decoy = home_bin / "llmlint"
        self.decoy.write_text(
            f'#!/usr/bin/env bash\nprintf "%s\\n" "$*" >> "{self.calls}"\necho decoy\n',
            encoding="utf-8",
        )
        self.decoy.chmod(0o755)
        self.decoy_bytes = self.decoy.read_bytes()
        cache = run(tmp_path, "uv", "cache", "dir").stdout.strip()
        self.env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(
                ("UV_TOOL_", "XDG_", "LLMLINT_", "ONEHARNESS_", "CLAUDE")
            )
            and k not in ("CI", "VIRTUAL_ENV")
        }
        self.env.update(
            HOME=str(self.home),
            PATH=f"{home_bin}{os.pathsep}{os.environ['PATH']}",
            UV_CACHE_DIR=cache,
        )

    def assert_untouched(self):
        """The decoy was neither run nor replaced, and nothing landed in the HOME."""
        assert not self.calls.exists(), self.calls.read_text(encoding="utf-8")
        assert self.decoy.read_bytes() == self.decoy_bytes
        installed = sorted(
            path.relative_to(self.home).as_posix()
            for path in self.home.rglob("*")
            if path != self.decoy
            and path.relative_to(self.home).parts[0] != ".cache"
            and (path.name == "llmlint" or path.name.startswith("llmlint-cli"))
        )
        assert installed == []
        tools = self.home / ".local" / "share" / "uv" / "tools" / "llmlint-cli"
        assert not tools.exists()


def test_session_setup_installs_this_repositorys_own_llmlint_past_a_decoy(tmp_path):
    """The SessionStart provisioner installs llmlint into the repository, at its pin.

    The real scripts/session-setup.sh, with the setup-llmlint.sh it hands off to and the
    pin both read, runs in a scratch checkout. HOME is a temporary directory whose
    .local/bin holds a recording decoy llmlint, first on PATH: another repository's
    shared install. Setup must leave its own llmlint runnable at the pinned release,
    never run or replace the decoy, and install nothing into that HOME. uv's package
    cache and the session environment file are the writes it is allowed.
    """
    repo = scratch_checkout(tmp_path)
    host = DecoyHome(tmp_path)
    env = host.env
    env_file = tmp_path / "claude-session.env"
    env["CLAUDE_ENV_FILE"] = str(env_file)

    done = run(repo, "bash", "scripts/session-setup.sh", env=env, check=False)
    assert done.returncode == 0, done.stderr

    pin = pinned_release()
    llmlint = repo / ".tools" / "llmlint" / "bin" / "llmlint"
    version = run(repo, str(llmlint), "--version", env=env)
    assert version.stdout.strip() == f"llmlint {pin}"
    assert f"ready (llmlint {pin})" in done.stderr
    host.assert_untouched()

    # A later Bash call in that session sources the environment file over the PATH it
    # already has, decoy first. That PATH survives whole, a directory with a space in
    # it included, behind the repository's own bin directory, so a bare `llmlint`
    # there is this repository's at its pin.
    spaced = tmp_path / "dir with space"
    spaced.mkdir()
    existing = f"{host.env['PATH']}{os.pathsep}{spaced}"
    later = run(
        tmp_path,
        "bash",
        "-c",
        'source "$1" && command -v llmlint && llmlint --version && printf %s "$PATH"',
        "later-call",
        str(env_file),
        env={**env, "PATH": existing},
    )
    resolved, reported, path = later.stdout.split("\n", 2)
    assert resolved == str(llmlint)
    assert reported == f"llmlint {pin}"
    assert path == f"{llmlint.parent}{os.pathsep}{existing}"
    host.assert_untouched()


def test_setup_llmlint_reads_its_pin_outside_git_and_replaces_another_release(
    tmp_path,
):
    """The installer outside a Git worktree: pin refusals, then a release replaced.

    With no worktree it finds the repository as its script directory's parent. A
    missing or malformed pin is reported and installs nothing, yet setup exits 0; a
    copy at another release than the pin is replaced by the pinned one.
    """
    repo = scratch_checkout(tmp_path, git=False)
    host = DecoyHome(tmp_path)
    pin_file = repo / ".github" / "ci-tool-versions"
    llmlint = repo / ".tools" / "llmlint" / "bin" / "llmlint"
    no_pin = "no llmlint-cli=<version> line in .github/ci-tool-versions"

    def setup():
        done = run(repo, "bash", "scripts/setup-llmlint.sh", env=host.env, check=False)
        assert done.returncode == 0, done.stderr
        return done.stderr

    pins = pin_file.read_text(encoding="utf-8")
    pin_file.unlink()
    assert no_pin in setup()
    pin_file.write_text("llmlint-cli=latest\n", encoding="utf-8")
    assert no_pin in setup()
    pin_file.write_text(f"{PIN_LINE_PREFIX}{pinned_release()}\n", encoding="utf-8")
    assert "no llmlint-test-cli=<version> line in .github/ci-tool-versions" in setup()
    assert not llmlint.exists()

    pin_file.write_text(
        pins.replace(
            f"{PIN_LINE_PREFIX}{pinned_release()}", PIN_LINE_PREFIX + OTHER_RELEASE
        ),
        encoding="utf-8",
    )
    assert f"ready (llmlint {OTHER_RELEASE})" in setup()
    pin_file.write_text(pins, encoding="utf-8")
    replaced = setup()
    assert f"installing llmlint-cli=={pinned_release()}" in replaced
    # An llmlint-test at another release is replaced too, the llmlint beside it current.
    other = pins.replace(
        f"{TEST_PIN_LINE_PREFIX}{pinned_release(TEST_PIN_LINE_PREFIX)}",
        f"{TEST_PIN_LINE_PREFIX}0.1.3",
    )
    pin_file.write_text(other, encoding="utf-8")
    assert "and llmlint-test-cli==0.1.3 into" in setup()
    # A release that cannot be installed is reported, and setup still exits 0.
    unpublished = f"{TEST_PIN_LINE_PREFIX}0.0.0"
    pin_file.write_text(
        other.replace(f"{TEST_PIN_LINE_PREFIX}0.1.3", unpublished), encoding="utf-8"
    )
    assert "llmlint-cli and llmlint-test-cli install failed (continuing)" in setup()
    version = run(repo, str(llmlint), "--version", env=host.env)
    assert version.stdout.strip() == f"llmlint {pinned_release()}"
    host.assert_untouched()


# llmlint: ignore-end[shell_test_tiers_stay_split]
