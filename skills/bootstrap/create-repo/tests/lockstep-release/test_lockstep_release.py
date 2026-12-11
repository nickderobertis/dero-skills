"""End-to-end: the composed lockstep release selector of a Rust workspace that also
publishes a Python and an npm package (``lockstep_fixture`` says how it is driven)."""

from __future__ import annotations

import json
import os
import re
import shutil

import pytest
from ci_cd_shape import ASSETS, SKILL_DIR, compose, jobs, run, workflow
from lockstep_fixture import BRANCH, WORKSPACE, Lockstep, all_at

pytestmark = pytest.mark.skipif(
    not all(shutil.which(tool) for tool in ("bun", "cargo", "git", "jq")),
    reason="drives the real bun, cargo, git and jq",
)

RELEASING = SKILL_DIR / "references" / "releasing.md"
NEXT = {"minor": "0.2.0", "patch": "0.1.1", "no release": "none"}
GROUPS = {
    "feat": "Added",
    "fix": "Fixed",
    "perf": "Performance",
    "refactor": "Other",
    "build": "Other",
}


def documented_policy() -> dict[str, str]:
    """releasing.md's pre-1.0 bump policy: each commit type to the release it decides."""
    text = " ".join(RELEASING.read_text(encoding="utf-8").split())
    sentence = text[
        text.index("The pre-1.0 default") : text.index("→ no release.") + 13
    ]
    policy = {}
    for types, level in re.findall(
        r"((?:`[^`]+`\s*/?\s*)+)→ (minor|patch|major|no release)", sentence
    ):
        for kind in re.findall(r"`([^`]+)`", types):
            if kind != "BREAKING CHANGE":
                policy[kind] = level
    assert {"feat", "feat!", "fix", "chore"} <= policy.keys(), sentence
    return policy


def latest_section(changelog: str) -> str:
    return re.split(r"^(?=## \[)", changelog, flags=re.MULTILINE)[1]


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
    section = latest_section(lockstep.changelog())
    assert section.startswith(f"## [{version}] - ")
    assert message.split(": ", 1)[1] in section
    assert "## [0.1.0]" in lockstep.changelog()
    # Only [project]'s version moves; the other tables' `version` keys stay.
    pyproject = (lockstep.repo / "python/sdk/pyproject.toml").read_text()
    assert 'version = "9.9.9"' in pyproject and 'version = "8.8.8"' in pyproject


def test_a_crate_only_change_still_proposes_its_release(lockstep):
    lockstep.change("crate", "fix(core): handle an empty input")
    proposed = lockstep.release_job()
    assert proposed.returncode == 0, proposed.stderr
    assert lockstep.proposal() == "0.1.1"
    assert lockstep.versions(BRANCH) == all_at("0.1.1")
    [pull] = lockstep.pulls()
    # A `release-plz-` branch, which the workflow's arming step selects.
    assert pull.head == BRANCH and pull.state == "open"
    assert pull.title == "chore(release): 0.1.1"
    assert "handle an empty input" in pull.body


def test_a_crate_fix_beside_a_package_feature_proposes_the_features_level(lockstep):
    lockstep.change("crate", "fix(core): handle an empty input")
    lockstep.change("python", "feat(sdk): stream results")
    lockstep.change("docs", "docs: describe streaming")
    selected = lockstep.select()
    assert selected.returncode == 0, selected.stderr
    assert lockstep.proposal() == "0.2.0"
    assert lockstep.versions() == all_at("0.2.0")
    section = latest_section(lockstep.changelog())
    assert "### Added\n\n- *(sdk)* stream results" in section
    assert "### Fixed\n\n- *(core)* handle an empty input" in section
    assert "describe streaming" not in section


@pytest.mark.parametrize(("kind", "level"), sorted(documented_policy().items()))
def test_each_documented_commit_type_decides_its_documented_release(
    lockstep, kind, level
):
    message = (
        f"{kind.removesuffix('!')}(sdk){'!' if kind.endswith('!') else ''}: a change"
    )
    lockstep.change("python", message)
    selected = lockstep.select()
    assert selected.returncode == 0, selected.stderr
    assert lockstep.proposal() == NEXT[level]
    if level == "no release":
        assert lockstep.versions() == all_at("0.1.0")
        assert lockstep.git("status", "--porcelain", "--untracked-files=no") == ""
    else:
        assert lockstep.versions() == all_at(NEXT[level])
        group = GROUPS[kind.removesuffix("!")]
        assert f"### {group}\n\n- *(sdk)* " in latest_section(lockstep.changelog())


def test_a_subject_that_is_no_conventional_commit_proposes_nothing(lockstep):
    lockstep.change("npm", "Report durations")
    selected = lockstep.select()
    assert selected.returncode == 0, selected.stderr
    assert lockstep.proposal() == "none"


@pytest.mark.parametrize("kind", ["constructor", "tostring", "valueof"])
def test_a_type_named_like_an_object_property_proposes_nothing(lockstep, kind):
    # A plain-object lookup would answer `constructor` with Object's own constructor.
    lockstep.change("python", f"{kind}: a change")
    selected = lockstep.select()
    assert selected.returncode == 0, selected.stderr
    assert lockstep.proposal() == "none"
    assert lockstep.versions() == all_at("0.1.0")


def test_a_breaking_change_of_such_a_type_is_listed_under_other(lockstep):
    lockstep.change("npm", "constructor(plugin)!: drop the legacy reporter")
    selected = lockstep.select()
    assert selected.returncode == 0, selected.stderr
    assert lockstep.proposal() == "0.2.0"
    section = latest_section(lockstep.changelog())
    assert (
        "### Other\n\n- *(plugin)* [**breaking**] drop the legacy reporter" in section
    )
    assert "function Object" not in section


@pytest.mark.parametrize(
    ("message", "version"),
    [
        ("feat(sdk): stream results", "1.1.0"),
        ("fix(sdk)!: drop the legacy client", "2.0.0"),
        (
            "fix(sdk): drop the legacy client\n\nBREAKING CHANGE: no legacy client",
            "2.0.0",
        ),
    ],
    ids=["feature", "bang", "footer"],
)
def test_from_1_0_a_breaking_change_proposes_a_major(lockstep, message, version):
    assert "Post-1.0, a breaking change is a major." in " ".join(
        RELEASING.read_text().split()
    )
    lockstep.release_at("1.0.0")
    lockstep.change("python", message)
    selected = lockstep.select()
    assert selected.returncode == 0, selected.stderr
    assert lockstep.proposal() == version
    assert lockstep.versions() == all_at(version)


def test_a_breaking_change_before_1_0_proposes_a_minor(lockstep):
    lockstep.change("npm", "fix(plugin)!: drop the legacy reporter")
    selected = lockstep.select()
    assert selected.returncode == 0, selected.stderr
    assert lockstep.proposal() == "0.2.0"
    assert "[**breaking**] drop the legacy reporter" in lockstep.changelog()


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


def test_release_plz_proposing_nothing_leaves_the_commits_decision(lockstep):
    lockstep.change("crate", "fix(core): handle an empty input")
    selected = lockstep.select(RELEASE_PLZ=lockstep.release_plz)
    assert selected.returncode == 0, selected.stderr
    assert lockstep.proposal() == "0.1.1"
    assert "release-plz alone: none" in selected.stdout


def test_release_plz_alone_proposing_a_major_releases_it(lockstep):
    lockstep.release_at("1.0.0")
    lockstep.change("crate", "chore(core): tidy a module")
    (lockstep.repo / "notes.txt").write_text("a file of the run's own\n")
    selected = lockstep.select(
        RELEASE_PLZ=lockstep.release_plz, RELEASE_PLZ_DOUBLE_TO="2.0.0"
    )
    assert selected.returncode == 0, selected.stderr
    assert "release-plz alone: major" in selected.stdout
    assert lockstep.proposal() == "2.0.0"
    assert lockstep.versions() == all_at("2.0.0")
    # No commit decided a level, so the section says release-plz did.
    section = latest_section(lockstep.changelog())
    assert "The crates release-plz versioned since v1.0.0." in section
    # What release-plz wrote is gone; an untracked file that was there before is not.
    assert not (lockstep.repo / "crates/core/CHANGELOG.md").exists()
    assert (lockstep.repo / "notes.txt").read_text() == "a file of the run's own\n"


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
    section = latest_section(lockstep.changelog())
    assert section.startswith("## [0.2.0] - ")
    assert "### Fixed\n\n- *(cli)* narrow a public type" in section
    # The pull request's body is that same section, with the blank line before 0.1.0's dropped.
    assert (lockstep.repo / "target/release-notes.md").read_text() + "\n" == section
    assert not (lockstep.repo / "crates/cli/CHANGELOG.md").exists()


def test_a_failing_release_plz_is_refused_with_its_writes_restored(lockstep):
    lockstep.change("crate", "fix(core): handle an empty input")
    selected = lockstep.select(
        RELEASE_PLZ=lockstep.release_plz,
        RELEASE_PLZ_DOUBLE_TO="0.2.0",
        RELEASE_PLZ_DOUBLE_FAIL="1",
    )
    assert selected.returncode == 1
    assert "failed to reach crates.io" in selected.stderr
    assert "release-plz could not decide the next version" in selected.stderr
    assert lockstep.git("status", "--porcelain", "--untracked-files=no") == ""
    assert not (lockstep.repo / "crates/core/CHANGELOG.md").exists()


def test_release_plz_moving_a_version_back_is_refused(lockstep):
    lockstep.change("crate", "fix(core): handle an empty input")
    selected = lockstep.select(
        RELEASE_PLZ=lockstep.release_plz, RELEASE_PLZ_DOUBLE_TO="0.0.9"
    )
    assert selected.returncode == 1
    assert "release-plz moved Cargo.toml back from 0.1.0 to 0.0.9" in selected.stderr
    assert lockstep.versions() == all_at("0.1.0")
    assert not (lockstep.repo / "crates/core/CHANGELOG.md").exists()


def test_a_release_plz_that_cannot_run_is_an_invalid_invocation(lockstep):
    lockstep.change("crate", "fix(core): handle an empty input")
    selected = lockstep.select(RELEASE_PLZ=str(lockstep.root / "no-such-release-plz"))
    assert selected.returncode == 2
    assert "is not runnable" in selected.stderr


def test_a_change_to_an_unpublished_dependency_of_a_package_proposes_its_release(
    lockstep,
):
    lockstep.change("shared", "feat(shared): a helper the plugin uses")
    selected = lockstep.select()
    assert selected.returncode == 0, selected.stderr
    assert lockstep.proposal() == "0.2.0"
    assert lockstep.versions() == all_at("0.2.0")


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


def test_a_merged_branchs_commits_decide_and_the_merge_commit_does_not(lockstep):
    lockstep.release_at("1.0.0")
    lockstep.git("checkout", "-q", "-b", "topic")
    lockstep.change_on("topic", "npm", "feat(plugin): report durations")
    lockstep.change("crate", "fix(core): handle an empty input")
    # A merge commit that reads as conventional and breaking: were it to decide, 2.0.0.
    lockstep.git(
        "merge",
        "-q",
        "--no-ff",
        "topic",
        "-m",
        "feat(sdk)!: Merge branch 'topic'",
    )
    lockstep.git("push", "-q", "origin", "main")
    assert len(lockstep.git("rev-parse", "HEAD^@").split()) == 2
    selected = lockstep.select()
    assert selected.returncode == 0, selected.stderr
    assert lockstep.proposal() == "1.1.0"
    assert lockstep.versions() == all_at("1.1.0")
    section = latest_section(lockstep.changelog())
    assert "### Added\n\n- *(plugin)* report durations" in section
    assert "### Fixed\n\n- *(core)* handle an empty input" in section
    assert "Merge branch" not in section and "breaking" not in section


def test_a_package_added_after_the_release_counts_and_moves(lockstep):
    lockstep.land(
        "feat(extra): a second plugin",
        {
            "js/extra/package.json": json.dumps(
                {"name": "@demo/extra", "version": "0.1.0"}, indent=2
            )
            + "\n",
            "js/extra/project.json": json.dumps(
                {"name": "demo-extra", "root": "js/extra", "targets": {}}
            ),
        },
    )
    selected = lockstep.select()
    assert selected.returncode == 0, selected.stderr
    assert lockstep.proposal() == "0.2.0"
    extra = json.loads((lockstep.repo / "js/extra/package.json").read_text())
    assert extra["version"] == "0.2.0"


def test_the_published_packages_are_the_ones_published_paths_names(tmp_path):
    # The drift gate between release-select.mjs and compose_repo_plan.py's published_paths():
    # a change confined to each package proposes a release exactly when the composer counted
    # that package's manifest as published.
    edges = {
        "js/private/package.json": '{"name": "@demo/private", "private": true}\n',
        "js/unnamed/package.json": '{"version": "0.1.0"}\n',
        "python/app/pyproject.toml": (
            '[project]\nname = "demo-app"\nversion = "0.1.0"\n\n'
            "[tool.uv]\npackage = false\n"
        ),
        "python/dynamic/pyproject.toml": (
            '[project]\nname = "demo-dynamic"\ndynamic = ["version"]\n'
        ),
        "tests/harness/package.json": '{"name": "@demo/harness", "version": "0.1.0"}\n',
    }
    files = dict(WORKSPACE)
    for manifest, text in edges.items():
        directory = manifest.rsplit("/", 1)[0]
        name = "demo-" + directory.replace("/", "-")
        files[manifest] = text
        files[f"{directory}/project.json"] = json.dumps(
            {"name": name, "root": directory, "targets": {}}
        )
        files[f"{directory}/src/main.txt"] = "1\n"
    lockstep = Lockstep.compose(tmp_path, files)
    listed = set(
        (lockstep.repo / ".github/release-published-paths").read_text().split()
    )
    candidates = [*edges, "crates/internal/Cargo.toml", "python/sdk/pyproject.toml"]
    for manifest in candidates:
        directory = manifest.rsplit("/", 1)[0]
        lockstep.git("reset", "-q", "--hard", "v0.1.0")
        lockstep.git("push", "-q", "--force", "origin", "main")
        lockstep.land(
            f"feat: a change to {directory}", {f"{directory}/src/main.txt": "2\n"}
        )
        selected = lockstep.select()
        assert selected.returncode == 0, (manifest, selected.stderr)
        expected = "0.2.0" if manifest in listed else "none"
        assert lockstep.proposal() == expected, (manifest, sorted(listed))
    # The last candidate published: a dynamic version is left to its build backend.
    dynamic = lockstep.repo / "python/dynamic/pyproject.toml"
    assert dynamic.read_text() == edges["python/dynamic/pyproject.toml"]


def test_a_single_crate_repository_moves_its_root_package(tmp_path):
    lockstep = Lockstep.compose(
        tmp_path,
        {
            "Cargo.toml": '[package]\nname = "demo"\nversion = "0.1.0"\nedition = "2021"\n',
            "src/lib.rs": "pub fn demo() -> u8 { 1 }\n",
            "project.json": json.dumps({"name": "demo", "root": ".", "targets": {}}),
        },
    )
    lockstep.land(
        "fix: handle an empty input", {"src/lib.rs": "pub fn demo() -> u8 { 2 }\n"}
    )
    selected = lockstep.select()
    assert selected.returncode == 0, selected.stderr
    assert lockstep.proposal() == "0.1.1"
    assert 'version = "0.1.1"' in (lockstep.repo / "Cargo.toml").read_text()
    assert 'version = "0.1.1"' in (lockstep.repo / "Cargo.lock").read_text()


def test_a_workspace_without_cargo_lock_needs_none(lockstep):
    lockstep.git("rm", "-q", "Cargo.lock")
    lockstep.change("npm", "fix(plugin): close the reporter")
    selected = lockstep.select()
    assert selected.returncode == 0, selected.stderr
    assert lockstep.proposal() == "0.1.1"
    assert not (lockstep.repo / "Cargo.lock").exists()


@pytest.mark.parametrize(
    "changelog",
    [None, "# Changelog\n\nEvery release of demo.\n"],
    ids=["absent", "no-sections"],
)
def test_a_changelog_without_releases_gets_the_first_section(lockstep, changelog):
    if changelog is None:
        lockstep.git("rm", "-q", "CHANGELOG.md")
    else:
        lockstep.write({"CHANGELOG.md": changelog})
    lockstep.change("npm", "fix(plugin): close the reporter")
    selected = lockstep.select()
    assert selected.returncode == 0, selected.stderr
    text = lockstep.changelog()
    assert text.startswith(changelog or "# Changelog\n")
    assert latest_section(text).startswith("## [0.1.1] - ")
    assert "- *(plugin)* close the reporter" in text


def test_the_repositorys_set_version_hook_moves_the_rest_into_the_proposal(lockstep):
    lockstep.land(
        "build: pin the version file",
        {
            "scripts/set-version.sh": (
                'printf "%s\\n" "$1" > VERSION\nprintf "%s\\n" "$1" > RELEASED\n'
            ),
            "VERSION": "0.1.0\n",
        },
    )
    lockstep.change("npm", "fix(plugin): close the reporter")
    proposed = lockstep.release_job()
    assert proposed.returncode == 0, proposed.stderr
    assert lockstep.proposal() == "0.1.1"
    # A file it moved and a file it created both ship in the release commit.
    for path in ("VERSION", "RELEASED"):
        shown = run(["git", "show", f"{BRANCH}:{path}"], cwd=lockstep.origin)
        assert shown.stdout == "0.1.1\n", (path, shown.stderr)


def test_a_created_file_named_like_pathspec_magic_is_committed_alone(lockstep):
    lockstep.land(
        "build: write release notes",
        {"scripts/set-version.sh": 'printf "%s\\n" "$1" > ":(glob)notes*"\n'},
    )
    lockstep.change("npm", "fix(plugin): close the reporter")
    # An untracked file of the run's own, which the name read as a glob would match.
    (lockstep.repo / "notes-draft").write_text("not for the release\n")
    proposed = lockstep.release_job()
    assert proposed.returncode == 0, proposed.stderr
    shipped = run(
        ["git", "ls-tree", "--name-only", BRANCH], cwd=lockstep.origin
    ).stdout.split("\n")
    assert ":(glob)notes*" in shipped and "notes-draft" not in shipped


def test_a_created_file_whose_name_holds_a_newline_is_committed_as_one_path(lockstep):
    lockstep.land(
        "build: write release notes",
        {"scripts/set-version.sh": 'printf "%s\\n" "$1" > "notes\nVERSION"\n'},
    )
    lockstep.change("npm", "fix(plugin): close the reporter")
    # Untracked files of the run's own named like the halves a newline split would give.
    (lockstep.repo / "notes").write_text("not for the release\n")
    (lockstep.repo / "VERSION").write_text("not for the release\n")
    proposed = lockstep.release_job()
    assert proposed.returncode == 0, proposed.stderr
    shipped = run(
        ["git", "ls-tree", "-z", "--name-only", BRANCH], cwd=lockstep.origin
    ).stdout.split("\0")
    assert "notes\nVERSION" in shipped
    assert "notes" not in shipped and "VERSION" not in shipped
    shown = run(["git", "show", f"{BRANCH}:notes\nVERSION"], cwd=lockstep.origin)
    assert shown.stdout == "0.1.1\n", shown.stderr


@pytest.mark.parametrize(
    ("hook", "problem"),
    [
        ("echo 'no registry' >&2; exit 3", "scripts/set-version.sh could not move"),
        (
            'sed -i \'s/"version": "[^"]*"/"version": "0.1.0"/\' js/plugin/package.json',
            "js/plugin/package.json still states 0.1.0 after the move to 0.1.1",
        ),
    ],
    ids=["fails", "reverts-a-manifest"],
)
def test_a_set_version_hook_that_fails_or_undoes_the_move_is_refused(
    lockstep, hook, problem
):
    lockstep.land(
        "build: add the version hook", {"scripts/set-version.sh": hook + "\n"}
    )
    lockstep.change("npm", "fix(plugin): close the reporter")
    selected = lockstep.select()
    assert selected.returncode == 1
    assert problem in selected.stderr


@pytest.mark.parametrize(
    ("files", "problem"),
    [
        (
            {"python/sdk/pyproject.toml": '[project]\nname = "unterminated\n'},
            "python/sdk/pyproject.toml is not readable TOML",
        ),
        (
            {"js/plugin/package.json": "{"},
            "js/plugin/package.json is not readable JSON",
        ),
        (
            {
                "js/plugin/package.json": '{"name": "@demo/plugin", "version": "0.1.0", "private": "no"}'
            },
            'js/plugin/package.json states private "no"',
        ),
        (
            {
                "python/sdk/pyproject.toml": '[project]\nname = "demo-sdk"\ndynamic = "version"\n'
            },
            'states [project] dynamic "version", not a list',
        ),
        (
            {
                "python/sdk/pyproject.toml": "[project]\nname = \"demo-sdk\"\nversion = '0.1.0'\n"
            },
            "python/sdk/pyproject.toml states its version in no literal",
        ),
        (
            {"Cargo.toml": WORKSPACE["Cargo.toml"].replace('"0.1.0"', '"one"')},
            'Cargo.toml states version "one", not X.Y.Z',
        ),
        (
            {
                "crates/cli/Cargo.toml": WORKSPACE["crates/cli/Cargo.toml"]
                + 'publish = "yes"\n'
            },
            'crates/cli/Cargo.toml states publish "yes"',
        ),
        (
            {
                "python/sdk/pyproject.toml": WORKSPACE["python/sdk/pyproject.toml"]
                + '\n[tool.uv]\npackage = "no"\n'
            },
            'python/sdk/pyproject.toml states [tool.uv] package "no"',
        ),
        (
            {
                "Cargo.toml": WORKSPACE["Cargo.toml"].replace('"0.1.0"', "'0.1.0'"),
                "python/sdk/src/demo_sdk/__init__.py": "VALUE = 2\n",
            },
            'the root Cargo.toml has no literal `version = "..."` line to move',
        ),
        (
            {"js/plugin/package.json": '{"name": "@demo/plugin", "version": "v1"}'},
            'js/plugin/package.json states version "v1", not X.Y.Z',
        ),
        (
            {"python/sdk/pyproject.toml": '[project]\nname = "demo-sdk"\n'},
            "python/sdk/pyproject.toml states [project] version undefined, not X.Y.Z",
        ),
        (
            {"js/plugin/package.json": "[]"},
            "js/plugin/package.json is not a JSON object",
        ),
    ],
    ids=[
        "toml",
        "json",
        "private",
        "dynamic",
        "unwritable-version",
        "root-version",
        "publish",
        "uv-package",
        "unwritable-root-version",
        "npm-version",
        "python-version",
        "npm-not-an-object",
    ],
)
def test_a_malformed_manifest_is_refused_naming_it(lockstep, files, problem):
    lockstep.land("feat(sdk): stream results", files)
    selected = lockstep.select()
    assert selected.returncode == 1, selected.stdout
    assert problem in selected.stderr


@pytest.mark.parametrize(
    ("link", "path", "dangling"),
    [
        ("js/plugin/package.json", "js/plugin/package.json", False),
        ("CHANGELOG.md", "CHANGELOG.md", False),
        ("CHANGELOG.md", "CHANGELOG.md", True),
        ("target", "target", False),
    ],
    ids=["manifest", "changelog", "dangling-changelog", "target-directory"],
)
def test_a_file_symlinked_out_of_the_checkout_is_refused_untouched(
    lockstep, link, path, dangling
):
    outside = lockstep.root / "outside"
    if (lockstep.repo / link).is_file():
        if not dangling:
            outside.write_text((lockstep.repo / link).read_text())
        (lockstep.repo / link).unlink()
    else:
        outside.mkdir()
    (lockstep.repo / link).symlink_to(outside)
    if link != "target":
        # A tracked symlink; target/ is the run's own, never committed.
        lockstep.land("chore: link a file")
    lockstep.change("npm", "feat(plugin): report durations")
    before = sorted(p.name for p in lockstep.root.iterdir())
    contents = outside.read_text() if outside.is_file() else None
    selected = lockstep.select()
    assert selected.returncode == 1
    assert f"resolves through a symlink out of the repository ({link})" in (
        selected.stderr
    ), selected.stderr
    assert path in selected.stderr
    # Nothing outside the checkout was written or created.
    assert sorted(p.name for p in lockstep.root.iterdir()) == before
    if contents is not None:
        assert outside.read_text() == contents
    elif outside.is_dir():
        assert list(outside.iterdir()) == []


def test_a_workspace_without_a_root_cargo_toml_is_an_invalid_invocation(lockstep):
    lockstep.git("rm", "-q", "Cargo.toml")
    lockstep.land("chore: drop the workspace manifest")
    selected = lockstep.select()
    assert selected.returncode == 2
    assert "there is no root Cargo.toml" in selected.stderr


def test_a_graph_with_no_published_project_is_refused(lockstep):
    for directory in ("crates/core", "crates/cli", "python/sdk", "js/plugin"):
        lockstep.git("rm", "-q", f"{directory}/project.json")
    lockstep.land("chore: stop declaring the packages")
    selected = lockstep.select()
    assert selected.returncode == 1
    assert "no Nx project publishes a package" in selected.stderr


def test_an_argument_is_an_invalid_invocation(lockstep):
    selected = lockstep.select("--dry-run")
    assert selected.returncode == 2
    assert "it takes no arguments and received 1" in selected.stderr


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
