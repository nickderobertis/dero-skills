"""A composed Rust workspace that also publishes a Python and an npm package, at v0.1.0.

``Lockstep.compose`` builds one with the real composer (``compose_repo_plan.py --ci-cd``),
commits it to a scratch git repository with a bare scratch origin and tags ``v0.1.0``;
``Lockstep.copy`` clones that whole scratch root, so each journey starts from the same
composed tree without composing it again. A journey commits a window of changes and runs
the composed scripts the way release-plz.yml does: ``bun scripts/release-select.mjs``
against the real Nx affected graph, and ``bash scripts/release-propose.sh`` pushing to the
real origin. Only ``gh``, the hosting API's CLI, is a stand-in, recording pull requests in a
JSON file; and ``release-plz``, the third-party crate versioner, has one for the journeys
that show its decision joining the maximum.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import NewType

from ci_cd_shape import compose, run

REPO_ROOT = Path(__file__).resolve().parents[5]
BRANCH = "release-plz-lockstep"

# A Cargo workspace whose crates, Python SDK and npm plugin are each an Nx project, every
# published one at the lockstep version.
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
    "crates/core/project.json": json.dumps(
        {"name": "demo-core", "root": "crates/core", "targets": {}}
    ),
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
    # Tables before and after [project], an array table, and `version` keys in each that
    # are not the package's: only [project]'s moves.
    "python/sdk/pyproject.toml": (
        '[build-system]\nrequires = ["hatchling"]\nbuild-backend = "hatchling.build"\n\n'
        '[project]\nname = "demo-sdk"\nversion = "0.1.0"\nrequires-python = ">=3.11"\n\n'
        '[tool.demo]\nversion = "9.9.9"\n\n[[tool.demo.pin]]\nversion = "8.8.8"\n'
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
        {
            "name": "demo-plugin",
            "root": "js/plugin",
            "targets": {},
            "implicitDependencies": ["demo-shared"],
        }
    ),
    # An unpublished project the npm plugin depends on: Nx reaches the plugin through it.
    "js/shared/src/index.js": "export const shared = 1;\n",
    "js/shared/project.json": json.dumps(
        {"name": "demo-shared", "root": "js/shared", "targets": {}}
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
    "shared": "js/shared/src/index.js",
}

# llmlint: ignore-block[e2e_not_mocked] The task fixes gh, the hosting API's CLI, as the one boundary these journeys double: the scripts, git, the real scratch origin, Nx and cargo all run for real. release-plz's real `update` asks crates.io for each crate's published version, so offline it can only be stood in for; the selector reads back nothing of it but the manifest versions it writes, which this double writes the way release-plz 0.3.167 does.
# llmlint: ignore-block[contracts_have_one_source_or_a_drift_gate] Neither double has a tool to be reconciled against here. The task fixes gh as the boundary these journeys double, offline, so no run of the real gh reaches its pull-request API to compare (the CLI calls this double answers are the four release-propose.sh makes, and their flags are gh's documented ones). release-plz's real `update` reads each crate's last release from crates.io, where a scratch workspace's crates never are. What the selector relies on of release-plz is narrower than its double: the versions it reads back from the manifests, refused when they move back, with everything it wrote discarded.
# gh, recording pull requests in $GH_DOUBLE_STATE and answering the calls release-propose.sh
# makes; `--json` and `--jq` are applied for real. GH_DOUBLE_FAIL=<verb> fails that verb as
# an API outage would, and GH_DOUBLE_LIST replaces what `pr list` prints.
GH_DOUBLE = r"""#!/usr/bin/env bash
set -euo pipefail
state="$GH_DOUBLE_STATE"
[ -f "$state" ] || echo '[]' >"$state"
flag() { local name="$1"; shift; while [ "$#" -gt 0 ]; do [ "$1" = "$name" ] && { echo "$2"; return; }; shift; done; }
[ "$1" = pr ] || { echo "gh double: unexpected $*" >&2; exit 64; }
verb="$2"; shift 2
[ "${GH_DOUBLE_FAIL:-}" != "$verb" ] || { echo "HTTP 502: Bad Gateway (gh double: pr $verb)" >&2; exit 1; }
case "$verb" in
  list) [ -z "${GH_DOUBLE_LIST:-}" ] || { echo "$GH_DOUBLE_LIST"; exit 0; }
    [ "$(flag --state "$@")" = open ] || { echo "gh double: list without --state open" >&2; exit 64; }
    jq --arg head "$(flag --head "$@")" --arg fields "$(flag --json "$@")" \
      'map(select(.state == "open" and .head == $head)
           | with_entries(select(.key as $k | $fields | split(",") | index($k))))' "$state" |
      jq -r "$(flag --jq "$@")" ;;
  create) body="$(cat "$(flag --body-file "$@")")"
    jq --arg head "$(flag --head "$@")" --arg title "$(flag --title "$@")" --arg body "$body" \
      '. + [{number: (length + 1), head: $head, title: $title, body: $body, state: "open",
             isCrossRepository: false}]' \
      "$state" >"$state.new" && mv "$state.new" "$state"
    echo "https://github.example/demo/pull/$(jq length "$state")" ;;
  edit) number="$1"; shift; body="$(cat "$(flag --body-file "$@")")"
    jq --argjson n "$number" --arg title "$(flag --title "$@")" --arg body "$body" \
      'map(if .number == $n then .title = $title | .body = $body else . end)' \
      "$state" >"$state.new" && mv "$state.new" "$state" ;;
  close) number="$1"; shift
    # gh deletes the pull request's branch through the API; the double does it with git.
    if printf '%s\n' "$@" | grep -qx -- --delete-branch; then
      git push -q origin --delete "$(jq -r --argjson n "$number" '.[] | select(.number == $n) | .head' "$state")"
    fi
    jq --argjson n "$number" 'map(if .number == $n then .state = "closed" else . end)' \
      "$state" >"$state.new" && mv "$state.new" "$state" ;;
  *) echo "gh double: unexpected pr $verb" >&2; exit 64 ;;
esac
"""

# release-plz's `update`, writing what release-plz 0.3.167 writes once it has decided: it
# moves the version of each crate it releases where that crate states it —
# [workspace.package] for an inheriting crate, the crate's own [package] otherwise — and
# writes the crate's own CHANGELOG.md. RELEASE_PLZ_DOUBLE_TO names the version it proposes
# for the inheriting crates, RELEASE_PLZ_DOUBLE_CLI_TO the one for demo-cli; with
# RELEASE_PLZ_DOUBLE_FAIL set it writes, then fails as an unreachable registry would.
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
[ -z "${RELEASE_PLZ_DOUBLE_FAIL:-}" ] || { echo "error: failed to reach crates.io" >&2; exit 1; }
"""
# llmlint: ignore-end[contracts_have_one_source_or_a_drift_gate]
# llmlint: ignore-end[e2e_not_mocked]


PullRequestNumber = NewType("PullRequestNumber", int)


class PullRequestState(StrEnum):
    OPEN = "open"
    CLOSED = "closed"


@dataclass(frozen=True)
class PullRequest:
    """One pull request as the gh double records it."""

    number: PullRequestNumber
    head: str
    title: str
    body: str
    state: PullRequestState
    is_cross_repository: bool


class Lockstep:
    """A composed mixed workspace with a scratch origin, doubled gh and release-plz."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.repo = root / "repo"
        self.origin = root / "origin.git"
        bin_dir = root / "bin"
        self.release_plz = str(bin_dir / "release-plz")
        self.state = root / "pulls.json"
        self.env = {
            **os.environ,
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "GH_DOUBLE_STATE": str(self.state),
            "NX_DAEMON": "false",
        }
        for variable in ("NX_BASE", "NX_HEAD", "RELEASE_PLZ", "GH_DOUBLE_FAIL"):
            self.env.pop(variable, None)

    @classmethod
    def compose(cls, root: Path, files: dict[str, str] | None = None) -> Lockstep:
        compose(root / "repo", "rust", "linux", files=files or WORKSPACE)
        made = cls(root)
        os.symlink(REPO_ROOT / "node_modules", made.repo / "node_modules")
        # llmlint: ignore-block[tests_mirror_real_usage] The plugin removed is the composed Nx 23 task-hook telemetry (preTasksExecution/postTasksExecution): it records nothing outside GitHub Actions and takes no part in the project graph or `--affected` the selector asks for. This offline tier runs this repository's pinned Nx 20, which cannot load it, as coverage-units/coverage_fixture.py does; installing the composed Nx would reach the npm registry, which is the external tier's.
        nx_path = made.repo / "nx.json"
        nx = json.loads(nx_path.read_text(encoding="utf-8"))
        nx["plugins"] = [
            p for p in nx.get("plugins", []) if p != "./scripts/nx-remote-cache.mjs"
        ]
        nx_path.write_text(json.dumps(nx), encoding="utf-8")
        # llmlint: ignore-end[tests_mirror_real_usage]
        gitignore = made.repo / ".gitignore"
        gitignore.write_text(gitignore.read_text() + "\nnode_modules\n.nx/\ntarget/\n")
        bin_dir = root / "bin"
        bin_dir.mkdir()
        for name, body in {"gh": GH_DOUBLE, "release-plz": RELEASE_PLZ_DOUBLE}.items():
            (bin_dir / name).write_text(body)
            (bin_dir / name).chmod(0o755)
        locked = run(["cargo", "generate-lockfile", "--offline"], cwd=made.repo)
        assert locked.returncode == 0, locked.stderr
        made.git("init", "-q", "-b", "main")
        made.commit("chore: compose the workspace")
        made.git("tag", "v0.1.0")
        made.git("init", "-q", "--bare", str(made.origin))
        made.git("remote", "add", "origin", str(made.origin))
        made.git("push", "-q", "origin", "main", "v0.1.0")
        return made

    def copy(self, root: Path) -> Lockstep:
        """This whole scratch root — checkout, origin and doubles — cloned to ``root``."""
        shutil.copytree(self.root, root, symlinks=True)
        made = Lockstep(root)
        shutil.rmtree(made.repo / ".nx", ignore_errors=True)
        made.git("remote", "set-url", "origin", str(made.origin))
        return made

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

    def write(self, files: dict[str, str]) -> None:
        for relative, text in files.items():
            path = self.repo / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    def land(self, message: str, files: dict[str, str] | None = None) -> None:
        """A commit writing ``files``, pushed to main as a merged pull request is."""
        self.git("checkout", "-q", "main")
        self.write(files or {})
        self.commit(message)
        self.git("push", "-q", "origin", "main")

    def change(self, package: str, message: str) -> None:
        """A commit confined to one package's source, pushed to main."""
        path = self.repo / SOURCES[package]
        self.land(message, {SOURCES[package]: path.read_text() + f"// {message}\n"})

    def change_on(self, branch: str, package: str, message: str) -> None:
        """A commit confined to one package's source on ``branch``, left unpushed."""
        self.git("checkout", "-q", branch)
        path = self.repo / SOURCES[package]
        self.write({SOURCES[package]: path.read_text() + f"// {message}\n"})
        self.commit(message)

    def release_at(self, version: str) -> None:
        """Every published manifest moved to ``version``, landed and tagged as a release."""
        for path in (
            "Cargo.toml",
            "crates/cli/Cargo.toml",
            "python/sdk/pyproject.toml",
            "js/plugin/package.json",
        ):
            target = self.repo / path
            text = target.read_text()
            text = text.replace('version = "0.1.0"', f'version = "{version}"')
            target.write_text(
                text.replace('"version": "0.1.0"', f'"version": "{version}"')
            )
        locked = run(["cargo", "update", "--workspace", "--offline"], cwd=self.repo)
        assert locked.returncode == 0, locked.stderr
        self.land(f"chore(release): {version}")
        self.git("tag", f"v{version}")
        self.git("push", "-q", "origin", f"v{version}")

    def select(self, *args: str, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bun", "scripts/release-select.mjs", *args],
            cwd=self.repo,
            env={**self.env, **env},
            capture_output=True,
            text=True,
            timeout=300,
        )

    def propose(self, *args: str, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", "scripts/release-propose.sh", *args],
            cwd=self.repo,
            env={**self.env, **env},
            capture_output=True,
            text=True,
            timeout=120,
        )

    def release_job(self, **env: str) -> subprocess.CompletedProcess:
        """A fresh release run on main: select, which must succeed, then propose."""
        self.git("checkout", "-q", "main")
        self.git("reset", "-q", "--hard", "origin/main")
        selected = self.select()
        assert selected.returncode == 0, selected.stderr
        return self.propose(**env)

    def proposal(self) -> str:
        return (self.repo / "target" / "release-proposal").read_text().strip()

    def changelog(self) -> str:
        return (self.repo / "CHANGELOG.md").read_text()

    def versions(self, ref: str | None = None) -> dict[str, str]:
        """Every published manifest's version, in the checkout or at ``ref`` of the origin."""

        def read(path: str) -> str:
            if ref is None:
                return (self.repo / path).read_text(encoding="utf-8")
            done = run(["git", "show", f"{ref}:{path}"], cwd=self.origin)
            assert done.returncode == 0, done.stderr
            return done.stdout

        lock = tomllib.loads(read("Cargo.lock"))
        locked = {p["name"]: p["version"] for p in lock["package"]}
        return {
            "Cargo.toml": tomllib.loads(read("Cargo.toml"))["workspace"]["package"][
                "version"
            ],
            "Cargo.lock": locked["demo-core"],
            "crates/cli/Cargo.toml": tomllib.loads(read("crates/cli/Cargo.toml"))[
                "package"
            ]["version"],
            "Cargo.lock demo-cli": locked["demo-cli"],
            "pyproject.toml": tomllib.loads(read("python/sdk/pyproject.toml"))[
                "project"
            ]["version"],
            "package.json": json.loads(read("js/plugin/package.json"))["version"],
        }

    def seed_pulls(self, pulls: list[PullRequest]) -> None:
        """Pull requests the hosting service already holds, such as a fork's."""
        self.state.write_text(
            json.dumps(
                [
                    {
                        "number": p.number,
                        "head": p.head,
                        "title": p.title,
                        "body": p.body,
                        "state": p.state,
                        "isCrossRepository": p.is_cross_repository,
                    }
                    for p in pulls
                ]
            )
        )

    def pulls(self) -> list[PullRequest]:
        if not self.state.exists():
            return []
        return [
            PullRequest(
                number=PullRequestNumber(p["number"]),
                head=p["head"],
                title=p["title"],
                body=p["body"],
                state=PullRequestState(p["state"]),
                is_cross_repository=p["isCrossRepository"],
            )
            for p in json.loads(self.state.read_text())
        ]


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
