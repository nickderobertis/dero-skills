"""End-to-end: the composed lockstep release of a Rust workspace that also publishes a
Python and an npm package.

Each case composes a repository with the real composer (``compose_repo_plan.py --ci-cd``),
commits it to a scratch git repository with a bare scratch origin, tags ``v0.1.0``, then
commits a window of changes and runs the composed scripts the way release-plz.yml does:
``bun scripts/release-select.mjs`` against this repository's real Nx affected graph, and
``bash scripts/release-propose.sh`` pushing to the real origin. Only ``gh``, the hosting
API's CLI, is a stand-in, recording pull requests in a JSON file; and one case stands in for
release-plz, the third-party crate versioner, to show its decision joins the maximum.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest
from ci_cd_shape import ASSETS, compose, jobs, run, workflow

REPO_ROOT = Path(__file__).resolve().parents[5]
BRANCH = "release-plz-lockstep"

pytestmark = pytest.mark.skipif(
    not all(shutil.which(tool) for tool in ("bun", "cargo", "git", "jq")),
    reason="drives the real bun, cargo, git and jq",
)

# A Cargo workspace whose crate, Python SDK and npm plugin are each an Nx project, every one
# published at the lockstep version.
WORKSPACE = {
    "Cargo.toml": (
        '[workspace]\nmembers = ["crates/*"]\nresolver = "2"\n\n'
        '[workspace.package]\nversion = "0.1.0"\nedition = "2021"\n'
    ),
    "crates/core/Cargo.toml": (
        '[package]\nname = "demo-core"\nversion.workspace = true\n'
        "edition.workspace = true\n"
    ),
    "crates/core/src/lib.rs": "pub fn core() -> u8 { 1 }\n",
    # A published crate stating its own version rather than inheriting the root's.
    "crates/cli/Cargo.toml": (
        '[package]\nname = "demo-cli"\nversion = "0.1.0"\nedition.workspace = true\n'
    ),
    "crates/cli/src/lib.rs": "pub fn cli() -> u8 { 1 }\n",
    "crates/cli/project.json": json.dumps(
        {"name": "demo-cli", "root": "crates/cli", "targets": {}}
    ),
    # A crate that publishes nothing: published_paths() leaves it out, and so does a release.
    "crates/internal/Cargo.toml": (
        '[package]\nname = "demo-internal"\nversion.workspace = true\n'
        "edition.workspace = true\npublish = false\n"
    ),
    "crates/internal/src/lib.rs": "pub fn internal() -> u8 { 1 }\n",
    "crates/internal/project.json": json.dumps(
        {"name": "demo-internal", "root": "crates/internal", "targets": {}}
    ),
    "crates/core/project.json": json.dumps(
        {"name": "demo-core", "root": "crates/core", "targets": {}}
    ),
    "python/sdk/pyproject.toml": (
        '[project]\nname = "demo-sdk"\nversion = "0.1.0"\nrequires-python = ">=3.11"\n'
    ),
    "python/sdk/src/demo_sdk/__init__.py": "VALUE = 1\n",
    "python/sdk/project.json": json.dumps(
        {"name": "demo-sdk", "root": "python/sdk", "targets": {}}
    ),
    "js/plugin/package.json": json.dumps(
        {"name": "@demo/plugin", "version": "0.1.0", "type": "module"}, indent=2
    )
    + "\n",
    "js/plugin/src/index.js": "export const value = 1;\n",
    "js/plugin/project.json": json.dumps(
        {"name": "demo-plugin", "root": "js/plugin", "targets": {}}
    ),
    # An Nx project that publishes nothing: its commits never start a release.
    "tools/docs/project.json": json.dumps(
        {"name": "demo-docs", "root": "tools/docs", "targets": {}}
    ),
    "tools/docs/README.md": "Docs tooling.\n",
    "CHANGELOG.md": "# Changelog\n\n## [0.1.0] - 2026-01-01\n\n- The first release.\n",
}
SOURCES = {
    "crate": "crates/core/src/lib.rs",
    "cli": "crates/cli/src/lib.rs",
    "internal": "crates/internal/src/lib.rs",
    "python": "python/sdk/src/demo_sdk/__init__.py",
    "npm": "js/plugin/src/index.js",
    "docs": "tools/docs/README.md",
}

# gh, recording pull requests in $GH_DOUBLE_STATE: the calls release-propose.sh makes.
GH_DOUBLE = r"""#!/usr/bin/env bash
set -euo pipefail
state="$GH_DOUBLE_STATE"
[ -f "$state" ] || echo '[]' >"$state"
printf '%s\n' "$*" >>"$state.calls"
flag() { local name="$1"; shift; while [ "$#" -gt 0 ]; do [ "$1" = "$name" ] && { echo "$2"; return; }; shift; done; }
[ "$1" = pr ] || { echo "gh double: unexpected $*" >&2; exit 64; }
verb="$2"; shift 2
case "$verb" in
  list) jq -r --arg head "$(flag --head "$@")" \
          'map(select(.state == "open" and .head == $head)) | .[0].number // empty' "$state" ;;
  create) body="$(cat "$(flag --body-file "$@")")"
    jq --arg head "$(flag --head "$@")" --arg title "$(flag --title "$@")" --arg body "$body" \
      '. + [{number: (length + 1), head: $head, title: $title, body: $body, state: "open"}]' \
      "$state" >"$state.new" && mv "$state.new" "$state"
    echo "https://github.example/demo/pull/$(jq length "$state")" ;;
  edit) number="$1"; shift; body="$(cat "$(flag --body-file "$@")")"
    jq --argjson n "$number" --arg title "$(flag --title "$@")" --arg body "$body" \
      'map(if .number == $n then .title = $title | .body = $body else . end)' \
      "$state" >"$state.new" && mv "$state.new" "$state" ;;
  close) jq --argjson n "$1" 'map(if .number == $n then .state = "closed" else . end)' \
      "$state" >"$state.new" && mv "$state.new" "$state" ;;
  *) echo "gh double: unexpected pr $verb" >&2; exit 64 ;;
esac
"""

# release-plz's `update`, as release-plz 0.3.167 behaves on a pre-1.0 workspace read from git
# tags (`git_only`): it moves the version of each crate it releases where that crate states
# it — [workspace.package] for an inheriting crate, the crate's own [package] otherwise — and
# writes the crate's own CHANGELOG.md. RELEASE_PLZ_DOUBLE_TO names the version it proposes
# for the inheriting crates, RELEASE_PLZ_DOUBLE_CLI_TO the one for demo-cli.
RELEASE_PLZ_DOUBLE = r"""#!/usr/bin/env bash
set -euo pipefail
[ "$1" = update ] || { echo "release-plz double: unexpected $*" >&2; exit 64; }
move() { # <manifest> <version> <changelog>
  sed -i "s/^version = \"[^\"]*\"/version = \"$2\"/" "$1"
  printf '# Changelog\n\n## [%s]\n' "$2" >"$3"
}
[ -z "${RELEASE_PLZ_DOUBLE_TO:-}" ] || move Cargo.toml "$RELEASE_PLZ_DOUBLE_TO" crates/core/CHANGELOG.md
[ -z "${RELEASE_PLZ_DOUBLE_CLI_TO:-}" ] ||
  move crates/cli/Cargo.toml "$RELEASE_PLZ_DOUBLE_CLI_TO" crates/cli/CHANGELOG.md
"""


class Lockstep:
    """A composed mixed workspace at v0.1.0, with a scratch origin and the composed scripts."""

    def __init__(self, root: Path) -> None:
        self.repo = compose(root / "repo", "rust", "linux", files=WORKSPACE)
        os.symlink(REPO_ROOT / "node_modules", self.repo / "node_modules")
        # This repository's Nx cannot load the ESM telemetry plugin, which records nothing
        # outside GitHub Actions anyway.
        nx_path = self.repo / "nx.json"
        nx = json.loads(nx_path.read_text(encoding="utf-8"))
        nx["plugins"] = [
            p for p in nx.get("plugins", []) if p != "./scripts/nx-remote-cache.mjs"
        ]
        nx_path.write_text(json.dumps(nx), encoding="utf-8")
        gitignore = self.repo / ".gitignore"
        gitignore.write_text(gitignore.read_text() + "\nnode_modules\n.nx/\ntarget/\n")
        bin_dir = root / "bin"
        bin_dir.mkdir()
        for name, body in {"gh": GH_DOUBLE, "release-plz": RELEASE_PLZ_DOUBLE}.items():
            (bin_dir / name).write_text(body)
            (bin_dir / name).chmod(0o755)
        self.release_plz = str(bin_dir / "release-plz")
        self.state = root / "pulls.json"
        self.env = {
            **os.environ,
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "GH_DOUBLE_STATE": str(self.state),
            "NX_DAEMON": "false",
        }
        for variable in ("NX_BASE", "NX_HEAD", "RELEASE_PLZ"):
            self.env.pop(variable, None)
        locked = run(["cargo", "generate-lockfile", "--offline"], cwd=self.repo)
        assert locked.returncode == 0, locked.stderr
        self.git("init", "-q", "-b", "main")
        self.commit("chore: compose the workspace")
        self.git("tag", "v0.1.0")
        self.origin = root / "origin.git"
        self.git("init", "-q", "--bare", str(self.origin))
        self.git("remote", "add", "origin", str(self.origin))
        self.git("push", "-q", "origin", "main", "v0.1.0")

    def git(self, *args: str) -> str:
        done = subprocess.run(
            ["git", "-c", "user.name=dev", "-c", "user.email=dev@example.com", *args],
            cwd=self.repo,
            capture_output=True,
            text=True,
        )
        assert done.returncode == 0, done.stderr
        return done.stdout.strip()

    def commit(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def change(self, package: str, message: str) -> None:
        """A commit confined to one package, pushed to main as a merged pull request is."""
        self.git("checkout", "-q", "main")
        path = self.repo / SOURCES[package]
        path.write_text(path.read_text() + f"// {message}\n")
        self.commit(message)
        self.git("push", "-q", "origin", "main")

    def select(self, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bun", "scripts/release-select.mjs"],
            cwd=self.repo,
            env={**self.env, **env},
            capture_output=True,
            text=True,
            timeout=300,
        )

    def propose(self) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", "scripts/release-propose.sh"],
            cwd=self.repo,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=120,
        )

    def release_job(self) -> None:
        """A fresh release run on main: select, then propose, each succeeding."""
        self.git("checkout", "-q", "main")
        self.git("reset", "-q", "--hard", "origin/main")
        selected = self.select()
        assert selected.returncode == 0, selected.stderr
        proposed = self.propose()
        assert proposed.returncode == 0, proposed.stderr

    def proposal(self) -> str:
        return (self.repo / "target" / "release-proposal").read_text().strip()

    def versions(self, ref: str | None = None) -> dict[str, str]:
        """Every published manifest's version, in the checkout or at ``ref`` of the origin."""

        def read(path: str) -> str:
            if ref is None:
                return (self.repo / path).read_text(encoding="utf-8")
            done = run(["git", "show", f"{ref}:{path}"], cwd=self.origin)
            assert done.returncode == 0, done.stderr
            return done.stdout

        lock = tomllib.loads(read("Cargo.lock"))
        return {
            "Cargo.toml": tomllib.loads(read("Cargo.toml"))["workspace"]["package"][
                "version"
            ],
            "Cargo.lock": next(
                p["version"] for p in lock["package"] if p["name"] == "demo-core"
            ),
            "crates/cli/Cargo.toml": tomllib.loads(read("crates/cli/Cargo.toml"))[
                "package"
            ]["version"],
            "Cargo.lock demo-cli": next(
                p["version"] for p in lock["package"] if p["name"] == "demo-cli"
            ),
            "pyproject.toml": tomllib.loads(read("python/sdk/pyproject.toml"))[
                "project"
            ]["version"],
            "package.json": json.loads(read("js/plugin/package.json"))["version"],
        }

    def pulls(self) -> list[dict]:
        return json.loads(self.state.read_text()) if self.state.exists() else []


def all_at(version: str) -> dict[str, str]:
    return dict.fromkeys(
        (
            "Cargo.toml",
            "Cargo.lock",
            "crates/cli/Cargo.toml",
            "Cargo.lock demo-cli",
            "pyproject.toml",
            "package.json",
        ),
        version,
    )


@pytest.fixture
def lockstep(tmp_path) -> Lockstep:
    return Lockstep(tmp_path)


def latest_section(changelog: str) -> str:
    sections = re.split(r"^(?=## \[)", changelog, flags=re.MULTILINE)
    return sections[1]


@pytest.mark.parametrize(
    ("package", "message", "version"),
    [
        ("python", "fix(sdk): retry a dropped connection", "0.1.1"),
        ("python", "feat(sdk): stream results", "0.2.0"),
        ("npm", "fix(plugin): close the reporter", "0.1.1"),
        ("npm", "feat(plugin): report durations", "0.2.0"),
    ],
)
def test_a_change_confined_to_one_package_proposes_a_lockstep_release(
    lockstep, package, message, version
):
    lockstep.change(package, message)
    selected = lockstep.select()
    assert selected.returncode == 0, selected.stderr
    assert lockstep.proposal() == version
    assert lockstep.versions() == all_at(version)
    section = latest_section((lockstep.repo / "CHANGELOG.md").read_text())
    assert section.startswith(f"## [{version}] - ")
    assert message.split(": ", 1)[1] in section
    assert "## [0.1.0]" in (lockstep.repo / "CHANGELOG.md").read_text()


def test_a_crate_only_change_still_proposes_its_release(lockstep):
    lockstep.change("crate", "fix(core): handle an empty input")
    lockstep.release_job()
    assert lockstep.proposal() == "0.1.1"
    assert lockstep.versions(BRANCH) == all_at("0.1.1")
    [pull] = lockstep.pulls()
    # A `release-plz-` branch, which the workflow's arming step selects.
    assert pull["head"] == BRANCH and pull["state"] == "open"
    assert pull["title"] == "chore(release): 0.1.1"
    assert "handle an empty input" in pull["body"]


def test_a_crate_fix_beside_a_package_feature_proposes_the_features_level(lockstep):
    lockstep.change("crate", "fix(core): handle an empty input")
    lockstep.change("python", "feat(sdk): stream results")
    lockstep.change("docs", "docs: describe streaming")
    selected = lockstep.select()
    assert selected.returncode == 0, selected.stderr
    assert lockstep.proposal() == "0.2.0"
    assert lockstep.versions() == all_at("0.2.0")
    section = latest_section((lockstep.repo / "CHANGELOG.md").read_text())
    assert "### Added\n\n- *(sdk)* stream results" in section
    assert "### Fixed\n\n- *(core)* handle an empty input" in section
    assert "describe streaming" not in section


def test_release_plz_proposing_a_patch_never_masks_a_package_feature(lockstep):
    # skilltest's hand-written selector asked Nx only when release-plz proposed nothing,
    # so a crate fix there hid an SDK feature behind release-plz's patch.
    lockstep.change("crate", "fix(core): handle an empty input")
    lockstep.change("npm", "feat(plugin): report durations")
    selected = lockstep.select(
        RELEASE_PLZ=lockstep.release_plz, RELEASE_PLZ_DOUBLE_TO="0.1.1"
    )
    assert selected.returncode == 0, selected.stderr
    assert lockstep.proposal() == "0.2.0"
    assert lockstep.versions() == all_at("0.2.0")
    # release-plz's own writes are discarded: one changelog, the root's.
    assert not (lockstep.repo / "crates/core/CHANGELOG.md").exists()


def test_release_plz_proposing_more_than_the_commits_raises_the_release(lockstep):
    lockstep.change("crate", "fix(core): narrow a public type")
    selected = lockstep.select(
        RELEASE_PLZ=lockstep.release_plz, RELEASE_PLZ_DOUBLE_TO="0.2.0"
    )
    assert selected.returncode == 0, selected.stderr
    assert lockstep.proposal() == "0.2.0"
    assert lockstep.versions() == all_at("0.2.0")
    assert "release-plz alone: minor" in selected.stdout


def test_release_plz_moving_an_explicitly_versioned_crate_raises_the_release(lockstep):
    # demo-cli states its own version, so release-plz's minor lands in its manifest alone
    # and the root's [workspace.package] never moves: reading the root misses it.
    lockstep.change("cli", "fix(cli): narrow a public type")
    selected = lockstep.select(
        RELEASE_PLZ=lockstep.release_plz, RELEASE_PLZ_DOUBLE_CLI_TO="0.2.0"
    )
    assert selected.returncode == 0, selected.stderr
    assert "release-plz alone: minor" in selected.stdout
    assert lockstep.proposal() == "0.2.0"
    assert lockstep.versions() == all_at("0.2.0")
    changelog = (lockstep.repo / "CHANGELOG.md").read_text()
    section = latest_section(changelog)
    assert section.startswith("## [0.2.0] - ")
    assert "### Fixed\n\n- *(cli)* narrow a public type" in section
    # The pull request's body is that same section, with the blank line before 0.1.0's dropped.
    assert (lockstep.repo / "target/release-notes.md").read_text() + "\n" == section
    # What release-plz wrote is discarded: its crate changelog never ships.
    assert not (lockstep.repo / "crates/cli/CHANGELOG.md").exists()


def test_a_feature_confined_to_an_unpublished_crate_proposes_nothing(lockstep):
    lockstep.change("internal", "feat(internal): a new helper")
    selected = lockstep.select()
    assert selected.returncode == 0, selected.stderr
    assert lockstep.proposal() == "none"
    assert lockstep.versions() == all_at("0.1.0")
    assert lockstep.git("status", "--porcelain", "--untracked-files=no") == ""


@pytest.mark.parametrize(
    "message",
    ["docs(sdk): explain retries", "feat(docs): a new page"],
    ids=["no-release-type", "no-published-project"],
)
def test_a_window_with_nothing_release_worthy_proposes_nothing(lockstep, message):
    lockstep.change("python" if "sdk" in message else "docs", message)
    selected = lockstep.select()
    assert selected.returncode == 0, selected.stderr
    assert lockstep.proposal() == "none"
    assert lockstep.versions() == all_at("0.1.0")
    assert lockstep.git("status", "--porcelain", "--untracked-files=no") == ""


def test_a_breaking_change_before_1_0_proposes_a_minor(lockstep):
    lockstep.change("npm", "fix(plugin)!: drop the legacy reporter")
    selected = lockstep.select()
    assert selected.returncode == 0, selected.stderr
    assert lockstep.proposal() == "0.2.0"
    assert (
        "[**breaking**] drop the legacy reporter"
        in (lockstep.repo / "CHANGELOG.md").read_text()
    )


def test_a_dirty_checkout_is_refused_and_left_as_it_was(lockstep):
    lockstep.change("python", "feat(sdk): stream results")
    pyproject = lockstep.repo / "python/sdk/pyproject.toml"
    pyproject.write_text(pyproject.read_text() + "# an edit in progress\n")
    selected = lockstep.select()
    assert selected.returncode == 1
    assert "uncommitted changes to tracked files" in selected.stderr
    assert "an edit in progress" in pyproject.read_text()
    assert lockstep.versions() == all_at("0.1.0")


def test_a_missing_release_tag_is_refused_naming_it(lockstep):
    lockstep.git("tag", "-d", "v0.1.0")
    lockstep.git("push", "-q", "origin", ":refs/tags/v0.1.0")
    lockstep.change("python", "feat(sdk): stream results")
    selected = lockstep.select()
    assert selected.returncode == 1
    assert "the last release's tag v0.1.0 is not in this clone" in selected.stderr


def test_a_tag_only_origin_has_is_fetched(lockstep):
    lockstep.git("tag", "-d", "v0.1.0")
    lockstep.change("npm", "fix(plugin): close the reporter")
    selected = lockstep.select()
    assert selected.returncode == 0, selected.stderr
    assert lockstep.proposal() == "0.1.1"


@pytest.mark.parametrize("package", ["python", "npm"])
def test_the_proposal_opens_one_pull_request_and_updates_it_as_the_window_grows(
    lockstep, package
):
    lockstep.change(package, "fix: a first fix")
    lockstep.release_job()
    assert [(p["number"], p["title"], p["state"]) for p in lockstep.pulls()] == [
        (1, "chore(release): 0.1.1", "open")
    ]
    assert lockstep.versions(BRANCH) == all_at("0.1.1")

    lockstep.change(package, "feat: a feature after it")
    lockstep.release_job()
    [pull] = lockstep.pulls()
    assert (pull["number"], pull["title"], pull["state"]) == (
        1,
        "chore(release): 0.2.0",
        "open",
    )
    assert "a feature after it" in pull["body"] and "a first fix" in pull["body"]
    # The branch moved to the grown window: one release commit on top of main.
    assert lockstep.versions(BRANCH) == all_at("0.2.0")
    log = run(["git", "log", "--format=%s", f"main..{BRANCH}"], cwd=lockstep.origin)
    assert log.stdout.split("\n")[0] == "chore(release): 0.2.0"
    assert log.stdout.strip().count("\n") == 0


def test_a_proposal_nothing_supports_any_more_is_closed(lockstep):
    lockstep.change("python", "fix: a first fix")
    lockstep.release_job()
    # The release lands on main by another route, and its tag with it.
    lockstep.git("fetch", "-q", "origin", BRANCH)
    lockstep.git("reset", "-q", "--hard", f"origin/{BRANCH}")
    lockstep.git("tag", "v0.1.1")
    lockstep.git("push", "-q", "--force", "origin", "HEAD:main", "v0.1.1")
    lockstep.release_job()
    assert lockstep.proposal() == "none"
    assert [p["state"] for p in lockstep.pulls()] == ["closed"]


def test_the_composed_workflow_selects_then_proposes_then_arms(tmp_path):
    repo = compose(tmp_path / "repo", "rust", "linux")
    job = jobs(workflow(repo, "release-plz.yml"))["release-plz"]
    runs = [
        line.strip().removeprefix("run: ")
        for line in job.splitlines()
        if line.strip().startswith("run: ")
    ]
    # release-plz still tags a merged release; the selector and its proposal open the PR.
    assert "release-plz release-pr" not in job
    order = [
        'release-plz release --git-token "$GITHUB_TOKEN"',
        "just bootstrap",
        "bun scripts/release-select.mjs",
        "bash scripts/release-propose.sh",
    ]
    assert [r for r in runs if r in order] == order, runs
    assert "RELEASE_PLZ: release-plz" in job
    assert job.index("bash scripts/release-propose.sh") < job.index("gh pr merge")
    for name in ("release-select.mjs", "release-propose.sh"):
        composed = repo / "scripts" / name
        assert composed.read_bytes() == (ASSETS / "ci" / name).read_bytes()
    assert os.access(repo / "scripts" / "release-propose.sh", os.X_OK)


def test_a_typescript_composition_gets_no_lockstep_selector(tmp_path):
    repo = compose(tmp_path / "repo", "typescript", "linux")
    assert not (repo / "scripts" / "release-select.mjs").exists()
    assert "release-select" not in workflow(repo, "release-plz.yml")
