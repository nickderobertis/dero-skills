"""End-to-end: the CI/CD shape a composed repository starts inside.

Each case composes a repository with the real composer
(`compose_repo_plan.py --ci-cd`, as a subprocess) for a Rust or a TypeScript
shape, cross-platform or Linux-only, then reads what it wrote: the workflows'
jobs and timeouts, the root budgets through the real `onebudgetspec list` and
`validate`, the figures script byte for byte against the skill's source. The
same compositions are then handed to the real baseline checker — unmodified
(passes) and with one part of the shape taken away (each reported) — and to the
real governance script's offline dry run.

The original eight budget values are the ones the three repositories that proved
the shape registered at their landing commits:

* onepipeline     58ba93a881768108f0a66e1ffd193b65977995e4 (nick/949/onepipeline-ci-budgets)
* onetaskgraph    a8f736ba4f53e56255ccac8a7be47f71c3672249 (nick/3633/onetaskgraph-ci-budgets)
* onepipeline-ui  cc93c9ca1c1d10eca031eef245df084ccfa631ea (nick/343/onepipeline-ui-ci-budgets-clean)

The added cache-use minimum is a design threshold, first measured by each
repository after adoption. The original three carry the same unit, label and
threshold for every existing budget but
`-ci-check-time`, where onepipeline's is 10800 and the other two's 1800, the
30-minute line the skill ships. Their CD commands also pass `--exclude-workflow`
naming each repository's own main-push cache warmer, and a Rust composition's name
its composed warm workflow the same way; a TypeScript composition has none.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
from pathlib import Path

import pytest
from ci_cd_shape import (
    COMPOSER,
    ASSETS,
    COMPOSITIONS,
    GOVERNANCE,
    NAME,
    baseline,
    compose,
    jobs,
    run,
    workflow,
)

FIGURES = ["bash", "scripts/actions-budget-figures.sh"]
CD_EXCLUDED = ["--exclude-workflow", "ci"]
WARM_EXCLUDED = ["--exclude-workflow", "rust cache warm"]
# Each budget as the landing commits register it: command, unit, threshold, label.
LANDED = {
    "ci-check-time": (
        [*FIGURES, "longest-job", "--stage", "pr"],
        "seconds",
        1800,
        "release-tail",
    ),
    "cd-job-time": (
        [*FIGURES, "longest-job", "--stage", "cd", *CD_EXCLUDED],
        "seconds",
        1800,
        "release-tail",
    ),
    "release-cycle-time": (
        [
            *FIGURES,
            "release-cycle-time",
            "--published-paths",
            ".github/release-published-paths",
        ],
        "seconds",
        5400,
        "release-tail",
    ),
    "nx-cache-use": ([*FIGURES, "cache-use"], "percent", 100, "release-tail"),
    "cache-headroom": ([*FIGURES, "cache-headroom"], "gigabytes", 3.05, "release-tail"),
    "ci-job-count": (
        [*FIGURES, "job-count", "--stage", "pr"],
        "jobs",
        None,
        "release-tail",
    ),
    "cd-job-count": (
        [*FIGURES, "job-count", "--stage", "cd", *CD_EXCLUDED],
        "jobs",
        None,
        "release-tail",
    ),
    "release-read-requests": (
        [*FIGURES, "release-read-requests", *CD_EXCLUDED],
        "requests",
        6,
        "release-tail",
    ),
    "pr-read-requests": ([*FIGURES, "pr-read-requests"], "requests", 2, "release-tail"),
    "gate-time": (
        ["node", "scripts/gate-time-budget.mjs"],
        "seconds",
        1800,
        "host-variable",
    ),
}
# What each composition runs: its CI jobs and its CD jobs (release-plz.yml's one,
# then release.yml's), in the order the workflows declare them.
CI_JOBS = {
    "cross-platform": ["lint", "test-linux", "test-windows", "test-macos", "budgets"],
    "linux": ["lint", "test-linux", "budgets"],
}
PLATFORM_LEGS = {"cross-platform": ["linux", "windows", "macos"], "linux": ["linux"]}
CD_JOBS = {
    "cross-platform": [
        "release-plz",
        "build-linux",
        "build-linux-arm64",
        "build-macos",
        "build-windows",
        "publish",
    ],
    "linux": ["release-plz", "build-linux", "build-linux-arm64", "publish"],
}


def onebudgetspec() -> str:
    found = shutil.which("onebudgetspec")
    if found is None:
        pytest.fail("onebudgetspec not on PATH — run `just bootstrap`")
    return found


@pytest.fixture(params=sorted(COMPOSITIONS))
def composed(request, tmp_path):
    language, platforms, arch = COMPOSITIONS[request.param]
    repo = compose(tmp_path / "repo", language, platforms, arch)
    return repo, language, platforms, arch


def expected_ci_jobs(platforms: str, arch: str | None) -> list[str]:
    ci = CI_JOBS[platforms]
    return [ci[0], f"visual-docs-{arch}", *ci[1:]] if arch else ci


def test_ci_runs_lint_and_a_test_job_per_platform_each_held_to_30_minutes(composed):
    repo, _language, platforms, arch = composed
    ci = workflow(repo, "ci.yml")
    found = jobs(ci)
    assert list(found) == expected_ci_jobs(platforms, arch)
    for name, body in found.items():
        assert "    timeout-minutes: 30" in body.splitlines(), name
    # Every pull request, unfiltered, and the base branch for its history.
    on = ci[ci.index("\non:\n") : ci.index("\nconcurrency:")].splitlines()
    assert [line for line in on if line and not line.startswith("#")] == [
        "on:",
        "  pull_request:",
        "  push:",
        "    branches: [main]",
    ]


def test_only_budgets_waits_and_only_budgets_runs_on_a_base_push(composed):
    repo, _language, platforms, arch = composed
    found = jobs(workflow(repo, "ci.yml"))
    predecessors = expected_ci_jobs(platforms, arch)[:-1]
    for name in predecessors:
        assert "needs:" not in found[name], f"{name} waits on another job"
        assert (
            "    if: github.event_name == 'pull_request'" in found[name].splitlines()
        ), f"{name} would repeat its checks on a push to main"
    budgets = found["budgets"].splitlines()
    assert f"    needs: [{', '.join(predecessors)}]" in budgets
    assert "    if: always()" in budgets


def test_lint_runs_everything_platform_independent_once(composed):
    repo, language, _platforms, _arch = composed
    lint = jobs(workflow(repo, "ci.yml"))["lint"]
    for step in (
        "amannn/action-semantic-pull-request@",
        "nickderobertis/notignored@",
        "run: just lint\n",
        "run: just supply-chain",
        "just lint-llm-validate --diff-base origin/main",
        "just lint-llm-diff origin/main",
    ):
        assert step in lint + "\n", step
    tests = [
        b for n, b in jobs(workflow(repo, "ci.yml")).items() if n.startswith("test-")
    ]
    for body in tests:
        assert "run: just ci-test" in body
        assert "lint-llm" not in body and "supply-chain" not in body
    msrv = "cargo-hack" in lint
    assert msrv == (language == "rust")


def test_lint_writes_contents_only_where_it_publishes_visual_docs(composed):
    repo, _language, _platforms, arch = composed
    lint = jobs(workflow(repo, "ci.yml"))["lint"]
    grants = lint[lint.index("permissions:\n") : lint.index("steps:")]
    contents = re.findall(r"^\s+contents: (\w+)", grants, re.MULTILINE)
    # Only the visual docs push to gh-pages; every other composition stays read-only.
    assert contents == (["write"] if arch else ["read"]), grants


def test_the_release_runs_release_plz_then_a_build_job_per_platform_and_publish(
    composed,
):
    repo, language, platforms, _arch = composed
    plz = jobs(workflow(repo, "release-plz.yml"))
    release = jobs(workflow(repo, "release.yml"))
    assert [*plz, *release] == CD_JOBS[platforms]
    for name, body in {**plz, **release}.items():
        assert "    timeout-minutes: 30" in body.splitlines(), name
    builds = [n for n in release if n.startswith("build-")]
    assert f"    needs: [{', '.join(builds)}]" in release["publish"].splitlines()
    arm = release["build-linux-arm64"]
    assert "runs-on: ubuntu-24.04-arm" in arm
    for phase in ("build", "publish", "verify"):
        assert f"just release build-linux-arm64 {phase} --tag" in arm
    if language == "rust":
        assert "target: aarch64-unknown-linux-gnu" in arm
        # The lockstep selector and its proposal open the release PR, not release-plz:
        # lockstep-release/test_lockstep_release.py holds the step order.
        assert "bash scripts/release-propose.sh" in plz["release-plz"]
        assert "release-plz release-pr" not in plz["release-plz"]
        if platforms == "cross-platform":
            assert "target: aarch64-apple-darwin" in release["build-macos"]
    else:
        # release-plz versions Cargo workspaces only: the job keeps its id and runs
        # release-please.
        assert "googleapis/release-please-action@" in plz["release-plz"]
    assert (
        "gh pr merge" in plz["release-plz"] and "--auto --squash" in plz["release-plz"]
    )
    # No test re-run at release time, and no separate published-smoke workflow.
    assert "ci-test" not in workflow(repo, "release.yml")
    assert sorted(p.name for p in (repo / ".github" / "workflows").iterdir()) == [
        "ci.yml",
        "release-plz.yml",
        "release.yml",
        *(["rust-cache-warm.yml"] if language == "rust" else []),
    ]


def test_publish_ends_in_the_release_tail_after_installing_the_pinned_tools(composed):
    repo, *_ = composed
    publish = jobs(workflow(repo, "release.yml"))["publish"]
    steps = publish.split("\n      - ")
    install, tail = steps[-2], steps[-1]
    assert '"onevcs-cli@$ONEVCS_CLI_VERSION"' in install
    assert '"@onebudgetspec/cli@$ONEBUDGETSPEC_VERSION"' in install
    pins = (repo / ".github" / "ci-tool-versions").read_text(encoding="utf-8")
    assert "onevcs-cli=0.57.6\n" in pins and "onebudgetspec-cli=0.2.0\n" in pins
    assert tail.rstrip().endswith(
        "run: onebudgetspec check budgets.yaml --label release-tail"
    )
    assert "GH_TOKEN: ${{ github.token }}" in tail
    assert "continue-on-error" not in publish
    for scope in ("actions: read", "contents: read", "pull-requests: read"):
        assert scope in publish


def test_the_root_budgets_are_exactly_the_landed_figures(composed):
    repo, language, platforms, arch = composed
    tool = onebudgetspec()
    valid = run([tool, "validate", "budgets.yaml"], cwd=repo)
    assert valid.returncode == 0, valid.stderr
    assert "valid: 10 budget(s)" in valid.stdout
    listed = run([tool, "list", "--json", "budgets.yaml"], cwd=repo)
    budgets = {b["id"]: b for b in json.loads(listed.stdout)["budgets"]}
    assert sorted(budgets) == sorted(f"{NAME}-{suffix}" for suffix in LANDED)
    counts = {
        "ci-job-count": len(expected_ci_jobs(platforms, arch)),
        "cd-job-count": len(CD_JOBS[platforms]),
    }
    for suffix, (command, unit, threshold, label) in LANDED.items():
        budget = budgets[f"{NAME}-{suffix}"]
        if language == "rust" and command[-2:] == CD_EXCLUDED:
            command = [*command[:-2], *WARM_EXCLUDED, *CD_EXCLUDED]
        if language == "rust" and suffix == "cache-headroom":
            legs = PLATFORM_LEGS[platforms]
            command = [
                *command,
                *(arg for leg in legs for arg in ("--family", f"v0-rust-test-{leg}-")),
            ]
        assert budget["command"] == command, suffix
        assert budget["unit"] == unit, suffix
        # llmlint: ignore[tests_hold_no_nonfunctional_thresholds] The threshold is the composed repository's budgets.yaml content the task fixes to what the three repositories' landing commits register, not a performance bar this suite holds itself to: a wrong value here is a wrong file the composer wrote.
        assert budget["threshold"] == counts.get(suffix, threshold), suffix
        carries = (
            [label]
            if suffix in ("ci-check-time", "ci-job-count", "cache-headroom")
            else [label, "not-measured-on-pr"]
        )
        assert budget["labels"] == carries, suffix
        assert budget["measure"] == "reported" and budget["direction"] == (
            "min" if suffix in {"nx-cache-use", "cache-headroom"} else "max"
        )


def test_the_figures_script_is_a_verbatim_copy_of_the_skills(composed):
    repo, *_ = composed
    copy = repo / "scripts" / "actions-budget-figures.sh"
    source = ASSETS / "budgets" / "actions-budget-figures.sh"
    assert copy.read_bytes() == source.read_bytes()


def test_the_gate_records_its_wall_clock_and_checks_it_as_a_warning(composed):
    repo, *_ = composed
    justfile = (repo / "justfile").read_text(encoding="utf-8")
    assert "\ngate:\n    @bash scripts/gate-time.sh just gate-body\n" in justfile
    budgets_recipe = justfile[justfile.index("\nbudgets tier=") :]
    assert (
        "onebudgetspec check budgets.yaml --exclude-label release-tail "
        "--exclude-label host-variable" in budgets_recipe
    )
    wrapper = (repo / "scripts" / "gate-time.sh").read_text(encoding="utf-8")
    assert wrapper.startswith("#!/usr/bin/env bash\n")
    assert "check budgets.yaml --label host-variable" in wrapper
    assert f"{NAME}-gate-time is over its budget" in wrapper
    ignored = (repo / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ".gate-time.json" in ignored
    # Saved by every `budgets` target, on a developer's machine as well as in CI.
    assert "target/budget-results/" in ignored
    # The repository's own llmlint, which scripts/setup-llmlint.sh installs there.
    assert "/.tools/llmlint/" in ignored
    # CI owns the gate: nothing installs a pre-push hook.
    assert not (repo / ".husky").exists()
    assert "pre-push:" not in justfile
    assert "husky" not in (repo / "package.json").read_text(encoding="utf-8")


def test_every_placeholder_a_job_runs_fails_naming_what_to_implement(composed):
    # The recipes only the repository can fill — the supply chain and each release
    # phase — are run exactly as the composed workflows call them, with the real
    # `just`: each says what to implement for that job and phase and exits
    # non-zero, so an unfilled recipe fails its job rather than passing it.
    repo, _language, platforms, _arch = composed
    calls = {
        f"{name}: {line.strip()[len('run: ') :]}"
        for file in ("ci.yml", "release.yml")
        for name, body in jobs(workflow(repo, file)).items()
        for line in body.splitlines()
        if line.strip().startswith(("run: just supply-chain", "run: just release "))
    }
    release_phases = {
        build: ("build", "publish", "verify")
        for build in CD_JOBS[platforms]
        if build.startswith("build-")
    }
    release_phases["publish"] = ("available", "build", "publish", "verify")
    assert calls == {"lint: just supply-chain"} | {
        f'{job}: just release {job} {phase} --tag "$TAG"'
        for job, phases in release_phases.items()
        for phase in phases
    }
    env = {**os.environ, "TAG": "v1.2.3"}
    env.pop("NX_BASE", None)
    for call in sorted(calls):
        _job, command = call.split(": ", 1)
        argv = shlex.split(command.replace('"$TAG"', env["TAG"]))
        done = run(argv, cwd=repo, env=env)
        assert done.returncode != 0, (call, done.stdout)
        assert "TODO: implement" in done.stdout, (call, done.stdout)
        if argv[1] == "release":
            assert f"phase {argv[3]} of release job {argv[2]}" in done.stdout, call
        else:
            assert "supply-chain check the CI lint job runs" in done.stdout, call


def test_composing_again_changes_nothing_and_a_differing_file_is_refused(tmp_path):
    repo = compose(tmp_path / "repo")
    before = {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()}
    again = run(
        [
            "uv",
            "run",
            "--script",
            str(ASSETS.parent / "scripts" / "compose_repo_plan.py"),
            "--ci-cd",
            str(repo),
            "--language",
            "rust",
            "--name",
            NAME,
        ]
    )
    assert again.returncode == 0, again.stderr
    assert {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()} == before

    ci = repo / ".github" / "workflows" / "ci.yml"
    ci.write_text("name: ci\n", encoding="utf-8")
    refused = run(
        [
            "uv",
            "run",
            "--script",
            str(ASSETS.parent / "scripts" / "compose_repo_plan.py"),
            "--ci-cd",
            str(repo),
            "--language",
            "rust",
            "--name",
            NAME,
            "--platforms",
            "linux",
        ]
    )
    assert refused.returncode == 2
    assert "ci.yml already exists and differs" in refused.stderr
    assert ci.read_text(encoding="utf-8") == "name: ci\n"


def recompose(repo: Path):
    return run(
        [
            "uv",
            "run",
            "--script",
            str(ASSETS.parent / "scripts" / "compose_repo_plan.py"),
            "--ci-cd",
            str(repo),
            "--language",
            "rust",
            "--name",
            NAME,
        ]
    )


def test_the_policy_section_is_refused_when_it_differs_and_nothing_is_written(tmp_path):
    repo = compose(tmp_path / "repo")
    agents = repo / "AGENTS.md"
    agents.write_text(
        agents.read_text(encoding="utf-8").replace(
            "4. Stay inside existing budgets.", "4. Raise the limit."
        ),
        encoding="utf-8",
    )
    edited = agents.read_bytes()
    (repo / ".github" / "workflows" / "ci.yml").unlink()
    done = recompose(repo)
    assert done.returncode == 2
    assert "section that differs from assets/budgets/budget-policy.md" in done.stderr
    assert agents.read_bytes() == edited
    assert not (repo / ".github" / "workflows" / "ci.yml").exists()


def test_a_repository_with_no_agents_file_is_refused(tmp_path):
    repo = compose(tmp_path / "repo")
    (repo / "AGENTS.md").unlink()
    done = recompose(repo)
    assert done.returncode == 2
    assert "copy the skill's assets/AGENTS.md.template there first" in done.stderr


def test_a_language_without_a_known_toolchain_is_refused(tmp_path):
    refused = run(
        [
            "uv",
            "run",
            "--script",
            str(ASSETS.parent / "scripts" / "compose_repo_plan.py"),
            "--ci-cd",
            str(tmp_path),
            "--language",
            "python",
            "--name",
            NAME,
        ]
    )
    assert refused.returncode == 2
    assert "--ci-cd needs exactly one of --language rust / --language typescript" in (
        refused.stderr
    )
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("platforms", ["cross-platform", "linux"])
def test_the_governance_dry_run_requires_lint_the_test_jobs_and_budgets(
    tmp_path, platforms
):
    repo = compose(tmp_path / "repo", platforms=platforms)
    done = run(
        [
            "uv",
            "run",
            "--script",
            str(GOVERNANCE),
            "--repo",
            "acme/demo",
            "--branch",
            "main",
            "--dry-run",
        ],
        cwd=repo,
    )
    assert done.returncode == 0, done.stderr
    want = CI_JOBS[platforms]
    assert f"  required checks: {', '.join(want)} (non-strict)" in done.stdout
    protection = done.stdout[done.stdout.index('"required_status_checks"') :]
    assert re.search(
        r'"strict": false,\s+"contexts": \[\s+'
        + r",\s+".join(f'"{job}"' for job in want)
        + r"\s+\]",
        protection,
    ), protection

    opted = run(
        [
            "uv",
            "run",
            "--script",
            str(GOVERNANCE),
            "--repo",
            "acme/demo",
            "--branch",
            "main",
            "--dry-run",
            "--strict",
        ],
        cwd=repo,
    )
    assert f"  required checks: {', '.join(want)} (strict)" in opted.stdout


def test_governance_refuses_a_lint_job_that_runs_no_llmlint(tmp_path):
    repo = compose(tmp_path / "repo")
    ci = repo / ".github" / "workflows" / "ci.yml"
    text = ci.read_text(encoding="utf-8")
    ci.write_text(
        text.replace("just lint-llm-diff origin/main", "true"), encoding="utf-8"
    )
    done = run(
        [
            "uv",
            "run",
            "--script",
            str(GOVERNANCE),
            "--repo",
            "acme/demo",
            "--branch",
            "main",
            "--dry-run",
        ],
        cwd=repo,
    )
    assert done.returncode == 1
    assert "no llmlint check among the required status checks" in done.stderr


def test_the_baseline_checker_passes_the_unmodified_composition(composed):
    repo, *_ = composed
    done = baseline(repo)
    assert done.returncode == 0, done.stderr
    assert "OK    baseline invariants satisfied" in done.stdout


def edit(repo: Path, rel: str, old: str, new: str) -> None:
    path = repo / rel
    text = path.read_text(encoding="utf-8")
    assert old in text, f"{rel} has no {old!r}"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def drop_job(repo: Path, name: str) -> None:
    ci = repo / ".github" / "workflows" / "ci.yml"
    text = ci.read_text(encoding="utf-8")
    body = jobs(text)[name]
    ci.write_text(text.replace(f"  {name}:\n{body}\n", ""), encoding="utf-8")


CI = ".github/workflows/ci.yml"
# Each budget's command line through its labels, as budgets.yaml.template writes them, so
# an edit removes the label from that one budget.
NOT_MEASURED_LABELS = {
    "cd-job-time": "--exclude-workflow, ci]\n"
    "    unit: seconds\n    direction: max\n    threshold: 1800\n"
    "    labels: [release-tail, not-measured-on-pr]",
    "release-cycle-time": "threshold: 5400\n    labels: [release-tail, not-measured-on-pr]",
    "cd-job-count": "--exclude-workflow, ci]\n"
    "    unit: jobs\n    direction: max\n    threshold: 6\n"
    "    labels: [release-tail, not-measured-on-pr]",
    "release-read-requests": "--exclude-workflow, ci]\n"
    "    unit: requests\n    direction: max\n    threshold: 6\n"
    "    labels: [release-tail, not-measured-on-pr]",
    "pr-read-requests": "threshold: 2\n    labels: [release-tail, not-measured-on-pr]",
    "nx-cache-use": "threshold: 100\n    labels: [release-tail, not-measured-on-pr]",
    "gate-time": "labels: [host-variable, not-measured-on-pr]",
}
CI_CHECK_LABELS = (
    "longest-job, --stage, pr]\n    unit: seconds\n    direction: max\n"
    "    threshold: 1800\n    labels: [release-tail]"
)
EXTRA_JOB = (
    "  coverage:\n    runs-on: ubuntu-latest\n    timeout-minutes: 30\n"
    "    steps:\n      - run: just coverage\n"
)
GOVERNANCE_RECORD = ".github/governance.json"


def rewrite_governance(repo: Path, change) -> None:
    path = repo / GOVERNANCE_RECORD
    path.write_text(json.dumps(change(json.loads(path.read_text()))), encoding="utf-8")


# Each way a composition can fall out of the shape, and the finding it must raise.
BREAKS = {
    "a CI job dropped": (
        lambda repo: drop_job(repo, "test-windows"),
        "ci.yml lacks the CI job(s) test-windows",
    ),
    "a job's timeout dropped": (
        lambda repo: edit(repo, CI, "    timeout-minutes: 30\n", ""),
        "job `lint` is not held to 30 minutes (timeout-minutes: unset)",
    ),
    "a job's timeout raised": (
        lambda repo: edit(
            repo,
            CI,
            "    runs-on: ubuntu-latest\n    timeout-minutes: 30\n    steps:",
            "    runs-on: ubuntu-latest\n    timeout-minutes: 45\n    steps:",
        ),
        "job `test-linux` is not held to 30 minutes (timeout-minutes: 45)",
    ),
    "a budget dropped": (
        lambda repo: edit(
            repo, "budgets.yaml", f"  - id: {NAME}-pr-read-requests", "  - id: gone"
        ),
        "lacks the budget(s) <name>-pr-read-requests",
    ),
    "the figures script dropped while the budgets run it": (
        lambda repo: (repo / "scripts" / "actions-budget-figures.sh").unlink(),
        "runs scripts/actions-budget-figures.sh, but the repository holds no copy",
    ),
    "a pull-request job added": (
        lambda repo: edit(repo, CI, "\njobs:\n", "\njobs:\n" + EXTRA_JOB),
        "ci.yml runs job(s) coverage on pull requests",
    ),
    "a pull-request workflow added": (
        lambda repo: (repo / ".github" / "workflows" / "notignored.yml").write_text(
            "name: notignored\non:\n  pull_request:\njobs:\n  suppressions:\n"
            "    runs-on: ubuntu-latest\n    steps:\n      - run: true\n",
            encoding="utf-8",
        ),
        "notignored.yml runs job(s) suppressions on pull requests",
    ),
    "a CI job left running on a push to main": (
        lambda repo: edit(
            repo,
            CI,
            "  lint:\n    if: github.event_name == 'pull_request'\n",
            "  lint:\n",
        ),
        "ci.yml runs lint on push to main",
    ),
    "no budgets job": (
        lambda repo: drop_job(repo, "budgets"),
        "ci.yml has no `budgets` job",
    ),
    "budgets skipped when a predecessor fails": (
        lambda repo: edit(repo, CI, "\n    if: always()\n", "\n"),
        "runs `budgets` under `if: unset`",
    ),
    "budgets excluding drafts": (
        lambda repo: edit(
            repo,
            CI,
            "\n    if: always()\n",
            "\n    if: ${{ !github.event.pull_request.draft }}\n",
        ),
        "so a failed or skipped predecessor can leave its required check unreported",
    ),
    "budgets not waiting on a test job": (
        lambda repo: edit(
            repo,
            CI,
            "    needs: [lint, test-linux, test-windows, test-macos]\n",
            "    needs: [lint, test-linux, test-macos]\n",
        ),
        "runs `budgets` without waiting on test-windows",
    ),
    "test-linux uploading no saved results": (
        lambda repo: edit(
            repo,
            CI,
            "name: budget-check-results-test-linux",
            "name: something-else",
        ),
        "has `test-linux` upload no `target/budget-results/`",
    ),
    "test-linux uploading the saved results from elsewhere": (
        lambda repo: edit(
            repo, CI, "path: target/budget-results/", "path: target/elsewhere/"
        ),
        "has `test-linux` upload no `target/budget-results/`",
    ),
    "test-linux losing the saved results when it fails": (
        lambda repo: edit(
            repo,
            CI,
            "if: always()\n        with:\n          name: budget-check-results-test-linux",
            "if: success()\n        with:\n          name: budget-check-results-test-linux",
        ),
        "under `if: always()`",
    ),
    "budgets without the saved results input": (
        lambda repo: edit(
            repo, CI, "          saved-results-artifacts: budget-check-results-*\n", ""
        ),
        "without `saved-results-artifacts: budget-check-results-*`",
    ),
    "budgets without the omit labels input": (
        lambda repo: edit(repo, CI, "          omit-labels: not-measured-on-pr\n", ""),
        "without `omit-labels: not-measured-on-pr`",
    ),
    "cd-job-time without the not-measured label": (
        lambda repo: edit(
            repo,
            "budgets.yaml",
            NOT_MEASURED_LABELS["cd-job-time"],
            NOT_MEASURED_LABELS["cd-job-time"].replace(", not-measured-on-pr", ""),
        ),
        "labels {NAME}-cd-job-time without `not-measured-on-pr`".replace(
            "{NAME}", NAME
        ),
    ),
    "release-cycle-time without the not-measured label": (
        lambda repo: edit(
            repo,
            "budgets.yaml",
            NOT_MEASURED_LABELS["release-cycle-time"],
            NOT_MEASURED_LABELS["release-cycle-time"].replace(
                ", not-measured-on-pr", ""
            ),
        ),
        "labels {NAME}-release-cycle-time without `not-measured-on-pr`".replace(
            "{NAME}", NAME
        ),
    ),
    "cd-job-count without the not-measured label": (
        lambda repo: edit(
            repo,
            "budgets.yaml",
            NOT_MEASURED_LABELS["cd-job-count"],
            NOT_MEASURED_LABELS["cd-job-count"].replace(", not-measured-on-pr", ""),
        ),
        "labels {NAME}-cd-job-count without `not-measured-on-pr`".replace(
            "{NAME}", NAME
        ),
    ),
    "release-read-requests without the not-measured label": (
        lambda repo: edit(
            repo,
            "budgets.yaml",
            NOT_MEASURED_LABELS["release-read-requests"],
            NOT_MEASURED_LABELS["release-read-requests"].replace(
                ", not-measured-on-pr", ""
            ),
        ),
        "labels {NAME}-release-read-requests without `not-measured-on-pr`".replace(
            "{NAME}", NAME
        ),
    ),
    "pr-read-requests without the not-measured label": (
        lambda repo: edit(
            repo,
            "budgets.yaml",
            NOT_MEASURED_LABELS["pr-read-requests"],
            NOT_MEASURED_LABELS["pr-read-requests"].replace(", not-measured-on-pr", ""),
        ),
        "labels {NAME}-pr-read-requests without `not-measured-on-pr`".replace(
            "{NAME}", NAME
        ),
    ),
    "nx-cache-use without the not-measured label": (
        lambda repo: edit(
            repo,
            "budgets.yaml",
            NOT_MEASURED_LABELS["nx-cache-use"],
            NOT_MEASURED_LABELS["nx-cache-use"].replace(", not-measured-on-pr", ""),
        ),
        "labels {NAME}-nx-cache-use without `not-measured-on-pr`".replace(
            "{NAME}", NAME
        ),
    ),
    "gate-time without the not-measured label": (
        lambda repo: edit(
            repo,
            "budgets.yaml",
            NOT_MEASURED_LABELS["gate-time"],
            NOT_MEASURED_LABELS["gate-time"].replace(", not-measured-on-pr", ""),
        ),
        "labels {NAME}-gate-time without `not-measured-on-pr`".replace("{NAME}", NAME),
    ),
    "a block list of labels without the not-measured label": (
        lambda repo: edit(
            repo,
            "budgets.yaml",
            "threshold: 5400\n    labels: [release-tail, not-measured-on-pr]",
            "threshold: 5400\n    labels:\n      - release-tail",
        ),
        f"labels {NAME}-release-cycle-time without `not-measured-on-pr`",
    ),
    "a block list of labels on a measured CI-time budget": (
        lambda repo: edit(
            repo,
            "budgets.yaml",
            CI_CHECK_LABELS,
            CI_CHECK_LABELS.replace(
                "labels: [release-tail]",
                "labels:\n      - release-tail\n      - not-measured-on-pr",
            ),
        ),
        f"labels {NAME}-ci-check-time `not-measured-on-pr`",
    ),
    "a measured CI-time budget carrying the not-measured label": (
        lambda repo: edit(
            repo,
            "budgets.yaml",
            CI_CHECK_LABELS,
            CI_CHECK_LABELS.replace(
                "[release-tail]", "[release-tail, not-measured-on-pr]"
            ),
        ),
        f"labels {NAME}-ci-check-time `not-measured-on-pr`",
    ),
    "budgets on a floating action reference": (
        lambda repo: edit(
            repo,
            CI,
            "onebudgetspec-github-action@v0.3.0",
            "onebudgetspec-github-action@v0",
        ),
        "has `budgets` use no exact release",
    ),
    "budgets running a build of its own": (
        lambda repo: edit(
            repo,
            CI,
            "          fetch-depth: 0\n          persist-credentials: false\n      - uses: nickderobertis/onebudgetspec",
            "          fetch-depth: 0\n          persist-credentials: false\n      - run: just build\n      - uses: nickderobertis/onebudgetspec",
        ),
        "has `budgets` run commands of its own",
    ),
    "budgets unable to read artifacts": (
        lambda repo: edit(repo, CI, "      actions: read\n", ""),
        "has `budgets` without `actions: read`",
    ),
    "budgets enforcing what it cannot measure": (
        lambda repo: edit(repo, CI, "release-tail,host-variable", "host-variable"),
        "enforces release-tail in `budgets`",
    ),
    "a path filter on pull requests": (
        lambda repo: edit(
            repo,
            CI,
            "\non:\n  pull_request:\n",
            "\non:\n  pull_request:\n    paths: [src/**]\n",
        ),
        "does not run `budgets` on every pull request",
    ),
    "no base push": (
        lambda repo: edit(repo, CI, "  push:\n    branches: [main]\n", ""),
        "does not run `budgets` on push to main",
    ),
    "the report job's own budget dropped": (
        lambda repo: (repo / ".github/reporting/budgets.yaml").unlink(),
        "lacks the budget <name>-budget-report-command-seconds",
    ),
    "the report job's budgets out of the gate": (
        lambda repo: (repo / ".github/reporting/project.json").unlink(),
        ".github/reporting/budgets.yaml sits in no Nx project",
    ),
    "the budget policy dropped": (
        lambda repo: edit(repo, "AGENTS.md", "## Budget reports\n", "## Other\n"),
        "AGENTS.md has no `## Budget reports` section",
    ),
    "budgets left unrequired": (
        lambda repo: rewrite_governance(
            repo,
            lambda g: {
                **g,
                "required_checks": [c for c in g["required_checks"] if c != "budgets"],
            },
        ),
        "governance.json does not require budgets",
    ),
    "an extra required context": (
        lambda repo: edit(
            repo, ".github/governance.json", '"lint",', '"lint",\n    "llmlint",'
        ),
        "governance.json requires llmlint, beyond `lint`, the test jobs and `budgets`",
    ),
    "a test job left unrequired": (
        lambda repo: rewrite_governance(
            repo,
            lambda g: {
                **g,
                "required_checks": [
                    c for c in g["required_checks"] if c != "test-windows"
                ],
            },
        ),
        "governance.json does not require test-windows",
    ),
    "the governance record dropped while the release publishes": (
        lambda repo: (repo / GOVERNANCE_RECORD).unlink(),
        "release.yml releases through `publish`, but there is no .github/governance.json recording the required checks",
    ),
    "a governance record with no required_checks list": (
        lambda repo: rewrite_governance(
            repo, lambda g: {"strict": g["strict"], "required_checks": "lint"}
        ),
        "governance.json has no `required_checks` list",
    ),
    "a governance record that is not JSON": (
        lambda repo: (repo / GOVERNANCE_RECORD).write_text(
            "{not json", encoding="utf-8"
        ),
        "governance.json has no `required_checks` list",
    ),
}


@pytest.mark.parametrize("name", sorted(BREAKS))
def test_the_baseline_checker_reports_a_composition_out_of_shape(tmp_path, name):
    repo = compose(tmp_path / "repo")
    breaking, finding = BREAKS[name]
    breaking(repo)
    done = baseline(repo)
    assert done.returncode == 1, done.stdout
    assert finding in done.stderr, done.stderr


def test_a_block_list_carrying_the_label_passes_the_baseline(tmp_path):
    repo = compose(tmp_path / "repo")
    edit(
        repo,
        "budgets.yaml",
        "threshold: 5400\n    labels: [release-tail, not-measured-on-pr]",
        "threshold: 5400\n    labels:\n      - release-tail\n      - not-measured-on-pr",
    )
    done = baseline(repo)
    assert done.returncode == 0, done.stderr


@pytest.mark.parametrize("line", ["target", "target/", "/target", "/target/"])
def test_a_repository_ignoring_target_is_not_given_a_second_ignore(tmp_path, line):
    repo = compose(tmp_path / "repo", files={".gitignore": f"{line}\n"})
    ignored = (repo / ".gitignore").read_text(encoding="utf-8")
    assert ignored.splitlines()[0] == line
    assert "target/budget-results/" not in ignored.splitlines()
    assert ".gate-time.json" in ignored.splitlines()
    assert "/.tools/llmlint/" in ignored.splitlines()
    again = run(
        [
            "uv",
            "run",
            "--script",
            str(COMPOSER),
            "--ci-cd",
            str(repo),
            "--language",
            "rust",
            "--name",
            NAME,
            "--platforms",
            "cross-platform",
        ]
    )
    assert again.returncode == 0, again.stderr
    assert (repo / ".gitignore").read_text(encoding="utf-8") == ignored


def test_non_strict_protection_is_not_reported(tmp_path):
    # Up-to-date branches are an opt-in, so either strictness passes.
    repo = compose(tmp_path / "repo")
    governance = json.loads((repo / ".github" / "governance.json").read_text())
    assert governance["strict"] is False
    assert baseline(repo).returncode == 0
    governance["strict"] = True
    (repo / ".github" / "governance.json").write_text(json.dumps(governance))
    assert baseline(repo).returncode == 0


def test_a_repository_without_the_shape_is_not_held_to_it(tmp_path):
    # The governance record is what marks the shape; without it (and without a
    # release workflow's `publish`) the repository is on another release model.
    repo = compose(tmp_path / "repo")
    (repo / ".github" / "governance.json").unlink()
    (repo / ".github" / "workflows" / "release.yml").unlink()
    drop_job(repo, "test-linux")
    done = baseline(repo)
    assert "lacks the CI job" not in done.stderr
    assert done.returncode == 0, done.stderr


def cache_exports():
    source = ASSETS / "ci/nx-remote-cache.mjs"
    done = run(
        [
            "node",
            "--input-type=module",
            "-e",
            f"import * as cache from {json.dumps(source.as_uri())}; console.log(JSON.stringify({{pin:cache.OP_NX_COMMIT, branch:cache.PROMOTION_BRANCH_PATTERN}}))",
        ]
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_every_nx_job_uses_the_shared_cache_and_reports_trusted_artifacts(composed):
    repo, _, platforms, arch = composed
    source = cache_exports()
    ci = workflow(repo, "ci.yml")
    assert "release-branch" not in ci
    assert "startsWith(github.head_ref" not in ci
    assert "NX_BASE: ${{ github.event.pull_request.base.sha }}" in ci
    assert "NX_HEAD: ${{ github.event.pull_request.head.sha }}" in ci
    for name, body in jobs(ci).items():
        if name == "budgets" or name.startswith("visual-docs-"):
            assert "nx-remote-cache.mjs" not in body
            continue
        assert body.count("node scripts/nx-remote-cache.mjs trust") == 1
        assert f"uses: op-nx/github-cache/start-cache-server@{source['pin']}" in body
        assert "background: true" in body
        assert "working-directory:" not in body
        assert (
            "CACHE_READ_ONLY: ${{ steps.nx-cache-trust.outputs.read_only == 'true' && '1' || '' }}"
            in body
        )
        assert (
            body.index("nx-remote-cache.mjs trust")
            < body.index("start-cache-server@")
            < body.index("nx-remote-cache.mjs ready")
        )
        assert body.index("nx-remote-cache.mjs ready") < body.index(
            "nx-remote-cache.mjs report"
        )
        assert (
            "if: always() && steps.nx-cache-trust.outputs.promotable == 'true'" in body
        )
        assert "name: nx-cache-entries-${{ github.job }}" in body
        assert "retention-days: 7" in body
        step_lines = [
            line.strip()
            for line in body.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        assert step_lines[-1] == "- cancel: nx-cache"
    assert (
        len(
            [
                name
                for name in jobs(ci)
                if name != "budgets" and not name.startswith("visual-docs-")
            ]
        )
        == len(CI_JOBS[platforms]) - 1
    )
    assert not (repo / "scripts/release-branch-guard.mjs").exists()
    for name in ("nx-remote-cache", "nx-version-free-inputs"):
        assert (repo / "scripts" / f"{name}.mjs").read_bytes() == (
            ASSETS / "ci" / f"{name}.mjs"
        ).read_bytes()


def test_promotion_has_a_real_push_scope_and_precedes_release_tools(composed):
    repo, *_ = composed
    text = workflow(repo, "release-plz.yml")
    exports = cache_exports()
    assert "workflow_dispatch:" not in text
    assert f"branches: [main, '{exports['branch']}']" in text
    assert "actions: read" in text
    assert f"start-cache-server@{exports['pin']}" in text
    assert text.index("nx-remote-cache.mjs promote") < min(
        (
            text.index(marker)
            for marker in ("run: release-plz", "uses: googleapis/release-please")
            if marker in text
        )
    )
    for step in text.split("\n      - ")[1:]:
        if any(
            marker in step
            for marker in (
                "run: release-plz",
                "uses: googleapis/release-please",
                "gh pr merge",
            )
        ):
            assert (
                "github.event_name == 'push' && github.ref == 'refs/heads/main'" in step
            )
    assert "GITHUB_EVENT_NAME:" not in text
    assert "GITHUB_REF:" not in text
    assert "name: nx-cache-promotion-${{ github.sha }}" in text
    publish = jobs(workflow(repo, "release.yml"))["publish"]
    assert (
        "uses: actions/checkout@v4\n        with:\n          fetch-depth: 0" in publish
    )
    assert (repo / ".github/release-published-paths").read_text().strip()


def test_cached_test_inputs_exclude_release_metadata_and_cross_os_results(composed):
    repo, language, *_ = composed
    nx = json.loads((repo / "nx.json").read_text())
    assert "./scripts/nx-remote-cache.mjs" in nx["plugins"]
    inputs = nx["namedInputs"]["testInputs"]
    assert {"runtime": "node -p process.platform"} in inputs
    ecosystem = "cargo" if language == "rust" else "npm"
    assert {
        "runtime": f"node scripts/nx-version-free-inputs.mjs --ecosystem {ecosystem}"
    } in inputs
    assert "!{projectRoot}/**/CHANGELOG.md" in inputs
    assert nx["targetDefaults"]["test"]["cache"] is True
    assert nx["targetDefaults"]["test"]["outputs"] == []
    assert (
        json.loads((repo / "package.json").read_text())["devDependencies"]["nx"]
        == "23.1.3"
    )


def test_composed_published_paths_cover_each_artifact_package_and_skip_test_fixtures(
    tmp_path,
):
    files = {
        "Cargo.toml": '[workspace]\nmembers = ["crates/library"]\n',
        "crates/library/Cargo.toml": '[package]\nname = "library"\nversion = "1.0.0"\n[lib]\npath = "library.rs"\n',
        "packages/client/package.json": '{"name":"client","version":"1.0.0","files":["README.md","assets/**"]}',
        "sdks/python/pyproject.toml": '[project]\nname = "python-sdk"\nversion = "1.0.0"\n',
        "tests/fixtures/Cargo.toml": "not a manifest",
        "tests/fixtures/package.json": "not json",
        "tests/fixtures/pyproject.toml": "not toml",
        "crates/tool/Cargo.toml": '[package]\nname = "tool"\nversion = "1.0.0"\npublish = false\n',
    }
    repo = compose(tmp_path, files=files)
    specs = (repo / ".github/release-published-paths").read_text().splitlines()
    for expected in (
        "crates/library/Cargo.toml",
        "crates/library/src/**",
        "crates/library/library.rs",
        "packages/client/src/**",
        "packages/client/README.md",
        "packages/client/assets/**",
        "sdks/python/pyproject.toml",
        "sdks/python/src/**",
    ):
        assert expected in specs
    assert not any("tests/fixtures" in spec or "crates/tool" in spec for spec in specs)


def test_recomposing_preserves_cache_inputs_and_named_outputs(tmp_path):
    from ci_cd_shape import COMPOSER

    repo = compose(
        tmp_path / "repo",
        language="typescript",
        files={
            "packages/app/package.json": '{"name":"app","version":"1.0.0"}',
            "packages/app/project.json": json.dumps(
                {
                    "name": "app",
                    "namedInputs": {
                        "sources": [
                            "{projectRoot}/src/**/*",
                            "{workspaceRoot}/schema.json",
                        ]
                    },
                    "targets": {
                        "test": {
                            "command": "node test.js",
                            "inputs": ["sources", {"env": "TEST_MODE"}],
                            "outputs": [
                                "{projectRoot}/results.xml",
                                "{projectRoot}/target/test.exe",
                            ],
                        }
                    },
                }
            ),
        },
    )
    paths = [repo / "nx.json", repo / "packages/app/project.json"]
    before = [path.read_text() for path in paths]
    target = json.loads(before[1])
    assert target["targets"]["test"]["outputs"] == ["{projectRoot}/results.xml"]
    assert "{workspaceRoot}/schema.json" in target["namedInputs"]["testInputs"]
    assert {"env": "TEST_MODE"} in target["namedInputs"]["testInputs"]
    done = run(
        [
            "uv",
            "run",
            "--script",
            str(COMPOSER),
            "--ci-cd",
            str(repo),
            "--language",
            "typescript",
            "--name",
            NAME,
            "--platforms",
            "cross-platform",
        ]
    )
    assert done.returncode == 0, done.stderr
    assert [path.read_text() for path in paths] == before
