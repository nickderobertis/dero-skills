"""End-to-end: the composed lockstep proposal step, release-propose.sh, opening, updating and
closing the one release pull request against a real scratch origin, with only gh doubled
(``lockstep_fixture`` says how it is driven)."""

from __future__ import annotations

import shutil

import pytest
from ci_cd_shape import run
from lockstep_fixture import (
    BRANCH,
    PullRequest,
    PullRequestNumber,
    PullRequestState,
    all_at,
)

pytestmark = pytest.mark.skipif(
    not all(shutil.which(tool) for tool in ("bun", "cargo", "git", "jq")),
    reason="drives the real bun, cargo, git and jq",
)


def branch_log(lockstep) -> list[str]:
    done = run(["git", "log", "--format=%s", f"main..{BRANCH}"], cwd=lockstep.origin)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip().split("\n")


@pytest.mark.parametrize("package", ["python", "npm"])
def test_the_proposal_opens_one_pull_request_and_updates_it_as_the_window_grows(
    lockstep, package
):
    lockstep.change(package, "fix: a first fix")
    proposed = lockstep.release_job()
    assert proposed.returncode == 0, proposed.stderr
    assert [(p.number, p.title, p.state) for p in lockstep.pulls()] == [
        (1, "chore(release): 0.1.1", "open")
    ]
    assert lockstep.versions(BRANCH) == all_at("0.1.1")

    lockstep.change(package, "feat: a feature after it")
    proposed = lockstep.release_job()
    assert proposed.returncode == 0, proposed.stderr
    assert "updated the release pull request #1 to 0.2.0" in proposed.stdout
    [pull] = lockstep.pulls()
    assert (pull.number, pull.title, pull.state) == (1, "chore(release): 0.2.0", "open")
    assert "a feature after it" in pull.body and "a first fix" in pull.body
    # The branch moved to the grown window: one release commit on top of main.
    assert lockstep.versions(BRANCH) == all_at("0.2.0")
    assert branch_log(lockstep) == ["chore(release): 0.2.0"]


def test_a_forks_pull_request_on_the_same_branch_name_is_left_alone(lockstep):
    fork = PullRequest(
        PullRequestNumber(1),
        BRANCH,
        "chore(release): 9.9.9",
        "a fork's",
        PullRequestState.OPEN,
        is_cross_repository=True,
    )
    lockstep.seed_pulls([fork])
    lockstep.change("npm", "fix(plugin): close the reporter")
    proposed = lockstep.release_job()
    assert proposed.returncode == 0, proposed.stderr
    assert "opened the release pull request for 0.1.1" in proposed.stdout
    first, ours = lockstep.pulls()
    assert first == fork
    assert (ours.number, ours.title, ours.is_cross_repository) == (
        2,
        "chore(release): 0.1.1",
        False,
    )


def test_a_proposal_nothing_supports_any_more_is_closed(lockstep):
    lockstep.change("python", "fix: a first fix")
    assert lockstep.release_job().returncode == 0
    # The release lands on main by another route, and its tag with it.
    lockstep.git("fetch", "-q", "origin", BRANCH)
    lockstep.git("reset", "-q", "--hard", f"origin/{BRANCH}")
    lockstep.git("tag", "v0.1.1")
    lockstep.git("push", "-q", "--force", "origin", "HEAD:main", "v0.1.1")
    proposed = lockstep.release_job()
    assert proposed.returncode == 0, proposed.stderr
    assert lockstep.proposal() == "none"
    assert "closed the stale release pull request #1" in proposed.stdout
    assert [p.state for p in lockstep.pulls()] == ["closed"]
    # Its branch goes with it.
    assert run(["git", "rev-parse", "--verify", BRANCH], cwd=lockstep.origin).returncode


def test_nothing_to_propose_and_nothing_open_changes_nothing(lockstep):
    lockstep.change("docs", "docs: describe streaming")
    proposed = lockstep.release_job()
    assert proposed.returncode == 0, proposed.stderr
    assert proposed.stdout.strip() == "release-propose: nothing to propose"
    assert lockstep.pulls() == []
    assert run(["git", "rev-parse", "--verify", BRANCH], cwd=lockstep.origin).returncode


def test_a_stale_proposal_gh_cannot_close_is_reported(lockstep):
    lockstep.change("python", "fix: a first fix")
    assert lockstep.release_job().returncode == 0
    lockstep.git("fetch", "-q", "origin", BRANCH)
    lockstep.git("reset", "-q", "--hard", f"origin/{BRANCH}")
    lockstep.git("tag", "v0.1.1")
    lockstep.git("push", "-q", "--force", "origin", "HEAD:main", "v0.1.1")
    proposed = lockstep.release_job(GH_DOUBLE_FAIL="close")
    assert proposed.returncode == 1
    assert "HTTP 502" in proposed.stderr
    assert "could not close the stale release pull request #1" in proposed.stderr
    assert [p.state for p in lockstep.pulls()] == ["open"]


def test_a_failed_open_leaves_the_branch_pushed_and_a_rerun_opens_it(lockstep):
    lockstep.change("npm", "fix(plugin): close the reporter")
    proposed = lockstep.release_job(GH_DOUBLE_FAIL="create")
    assert proposed.returncode == 1
    assert "gh could not open the release pull request" in proposed.stderr
    assert lockstep.pulls() == []
    assert lockstep.versions(BRANCH) == all_at("0.1.1")
    proposed = lockstep.release_job()
    assert proposed.returncode == 0, proposed.stderr
    [pull] = lockstep.pulls()
    assert (pull.number, pull.title) == (1, "chore(release): 0.1.1")
    assert branch_log(lockstep) == ["chore(release): 0.1.1"]


def test_a_failed_update_is_reported_and_leaves_the_pull_request(lockstep):
    lockstep.change("npm", "fix(plugin): close the reporter")
    assert lockstep.release_job().returncode == 0
    lockstep.change("npm", "feat(plugin): report durations")
    proposed = lockstep.release_job(GH_DOUBLE_FAIL="edit")
    assert proposed.returncode == 1
    assert "gh could not update the release pull request #1" in proposed.stderr
    [pull] = lockstep.pulls()
    assert pull.title == "chore(release): 0.1.1"


@pytest.mark.parametrize(
    ("env", "problem"),
    [
        ({"GH_DOUBLE_FAIL": "list"}, "gh could not list the open pull requests"),
        ({"GH_DOUBLE_LIST": "12\n13"}, "not a number"),
    ],
    ids=["fails", "not-a-number"],
)
def test_a_pull_request_listing_gh_cannot_answer_is_refused(lockstep, env, problem):
    lockstep.change("npm", "fix(plugin): close the reporter")
    proposed = lockstep.release_job(**env)
    assert proposed.returncode == 1
    assert problem in proposed.stderr
    assert lockstep.pulls() == []


def test_a_push_the_origin_refuses_is_reported(lockstep):
    lockstep.change("npm", "fix(plugin): close the reporter")
    lockstep.git("remote", "set-url", "origin", str(lockstep.root / "gone.git"))
    selected = lockstep.select()
    assert selected.returncode == 0, selected.stderr
    proposed = lockstep.propose()
    assert proposed.returncode == 1
    assert "could not commit and push release-plz-lockstep" in proposed.stderr
    assert lockstep.pulls() == []


@pytest.mark.parametrize(
    ("proposal", "notes", "status", "problem"),
    [
        (None, None, 2, "target/release-proposal is missing"),
        ("1.2\n", "## [1.2]\n", 2, "holds '1.2', not X.Y.Z or none"),
        ("0.1.1\n", " \n\n", 1, "has no changelog section for 0.1.1"),
        (
            "0.1.1\n",
            "## [0.1.0] - 2026-01-01\n",
            1,
            "has no changelog section for 0.1.1",
        ),
        ("0.1.1\n", None, 1, "has no changelog section for 0.1.1"),
    ],
    ids=["no-proposal", "bad-version", "blank-notes", "stale-notes", "no-notes"],
)
def test_a_proposal_the_selector_did_not_write_is_refused(
    lockstep, proposal, notes, status, problem
):
    target = lockstep.repo / "target"
    target.mkdir(exist_ok=True)
    for name, text in (("release-proposal", proposal), ("release-notes.md", notes)):
        if text is not None:
            (target / name).write_text(text)
    proposed = lockstep.propose()
    assert proposed.returncode == status
    assert problem in proposed.stderr
    assert lockstep.pulls() == []


def test_an_argument_is_an_invalid_invocation(lockstep):
    proposed = lockstep.propose("0.1.1")
    assert proposed.returncode == 2
    assert "it takes no arguments and received 1" in proposed.stderr


@pytest.mark.parametrize(
    "created",
    [
        "../outside",
        "/etc/hosts",
        "a/../../outside",
        ".",
        "js",
        "missing",
        "elsewhere/hosts",
    ],
)
def test_a_created_entry_that_is_no_file_inside_the_repository_is_refused(
    lockstep, created
):
    target = lockstep.repo / "target"
    target.mkdir(exist_ok=True)
    (target / "release-proposal").write_text("0.1.1\n")
    (target / "release-notes.md").write_text("## [0.1.1] - 2026-01-01\n")
    (target / "release-created").write_text(f"{created}\n")
    # A symlinked parent leading out of the checkout, to a file that exists.
    (lockstep.repo / "elsewhere").symlink_to("/etc")
    proposed = lockstep.propose()
    assert proposed.returncode == 1
    assert f"names '{created}', not a file inside the repository" in proposed.stderr
    assert lockstep.pulls() == []
