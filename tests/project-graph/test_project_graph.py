"""Tests that this repo's project graph puts every part of it in the right tier.

Two things have to be true of the graph and neither is visible by reading
`project.json`:

* **Nothing is orphaned.** Code the graph does not cover is code affected
  selection can never choose: its tests exist but nothing decides to run them.
* **The expensive tiers are out of reach.** The judged llmlint tier and the
  harness-driven skilltest eval must sit behind graph edges an unrelated change
  cannot reach, or the split bought nothing.

These cases drive the real `nx` binary — the same one `just check` and CI use —
so what they assert is what affected detection actually does.

This tier is its own project because it is the only suite that shells out to Nx
itself: a change to the Python tooling reruns `authoring-tools` without paying
for it. The gate now runs *through* Nx, so `node_modules` is always present when
these run under `just check`; the skip below only covers a bare `pytest` sweep in
a clone that has not been bootstrapped.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
NX = REPO_ROOT / "node_modules" / ".bin" / "nx"

pytestmark = [
    pytest.mark.skipif(
        not NX.is_file(),
        reason="the orchestrator is not installed; run `just bootstrap`",
    ),
    pytest.mark.skipif(
        shutil.which("just") is None,
        reason="the command surface needs `just`; run `just session-setup`",
    ),
]

# The `-t` list of an orchestrator invocation, up to the next flag or line end.
_TARGETS_RE = re.compile(r"-t[ \t]+((?:[\w-]+[ \t]*)+)")


def gate_targets() -> tuple[str, ...]:
    """The target names `just check` actually fans out over.

    Read off the real command surface rather than restated here: `just -n` is the
    user-facing way to ask a recipe what it will run, and because the tier is
    resolved in just rather than in a shell `if`, its output IS the one
    orchestrator command that would execute.
    """
    result = subprocess.run(
        ["just", "-n", "check"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    match = _TARGETS_RE.search(result.stdout + result.stderr)
    assert match is not None, "`just -n check` printed no `-t` target list"
    return tuple(match.group(1).split())


GATE_TARGETS = gate_targets()


def check_fanout() -> tuple[str, ...]:
    """Every target name any orchestrator call `just check all` makes reaches —
    its own list and that of each recipe it depends on, the budgets included."""
    result = subprocess.run(
        ["just", "-n", "check", "all"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    lists = _TARGETS_RE.findall(result.stdout + result.stderr)
    return tuple(name for names in lists for name in names.split())


def nx(*args: str) -> subprocess.CompletedProcess[str]:
    """Run the workspace's own `nx`, the way `just check` and CI do.

    The daemon is off so a run leaves no background process behind for the next
    suite to inherit.
    """
    return subprocess.run(
        [str(NX), *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
        env={**os.environ, "NX_DAEMON": "false"},
    )


def affected_projects(targets: tuple[str, ...], *files: str) -> set[str]:
    """The projects `nx affected` selects for ``files`` across ``targets``."""
    target_args = [arg for target in targets for arg in ("-t", target)]
    result = nx(
        "show", "projects", "--affected", *target_args, f"--files={','.join(files)}"
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return {line.strip() for line in result.stdout.splitlines() if line.strip()}


def affected_test_projects(*files: str) -> set[str]:
    """The projects whose `test` target `nx affected` selects for ``files``."""
    return affected_projects(("test",), *files)


def gate_projects(*files: str) -> set[str]:
    """Everything `just check` would run for ``files`` — the whole gate fan-out."""
    return affected_projects(GATE_TARGETS, *files)


# Every file under tools/ that a change can touch — the validator and its own
# tests — has to land inside a project, or a change to it selects nothing.
@pytest.mark.parametrize(
    "changed",
    ["tools/validate_skill.py", "tools/test_validate_skill.py", "tools/project.json"],
)
def test_a_change_to_the_authoring_tooling_selects_its_test_target(changed):
    assert "authoring-tools" in affected_test_projects(changed)


def test_a_change_to_this_tier_selects_only_this_tier():
    # The Nx-dependent suite sits behind its own project, so a change to it
    # reruns nothing else.
    assert affected_test_projects("tests/project-graph/test_project_graph.py") == {
        "project-graph-e2e"
    }


def test_a_change_to_the_shared_validator_still_reaches_the_skill_it_validates():
    # bootstrap-create-repo's validate/smoke targets run tools/validate_skill.py,
    # and nx.json's `tooling` input is what keeps that edge in the graph.
    assert affected_test_projects("tools/validate_skill.py") >= {
        "authoring-tools",
        "bootstrap-create-repo",
    }


def test_a_change_to_a_dogfooded_contract_reruns_the_drift_gate():
    # tools/test_oneharness_dogfood.py compares the repo's own oneharness.toml
    # against the create-repo template, and both files live outside tools/.
    # nx.json's `dogfoodedContracts` input is what keeps them in that project's
    # graph, so a cached pass cannot outlive an edit to either side.
    for contract in (
        "oneharness.toml",
        "skills/bootstrap/create-repo/assets/oneharness.toml.template",
    ):
        assert "authoring-tools" in affected_test_projects(contract), contract


def test_a_change_to_the_oneharness_bound_reruns_the_skill_e2e_tier():
    # test_oneharness_config_e2e.py parses the composed oneharness.toml with the
    # release the root dev group bounds `oneharness-cli` to, which uv.lock pins.
    # nx.json's `oneharnessRelease` input keeps both files in that tier's graph,
    # so moving the bound reruns it instead of replaying a pass against the old
    # release.
    for manifest in ("pyproject.toml", "uv.lock"):
        assert "bootstrap-create-repo-e2e" in affected_test_projects(manifest), manifest


def resolved_inputs(project: str, target: str) -> list[str]:
    """The file patterns `target`'s cache key hashes, as the real `nx` resolves them."""
    shown = subprocess.run(
        [str(NX), "show", "project", project, "--json"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    named = json.loads((REPO_ROOT / "nx.json").read_text(encoding="utf-8"))[
        "namedInputs"
    ]
    patterns: list[str] = []
    for entry in json.loads(shown.stdout)["targets"][target]["inputs"]:
        if isinstance(entry, str):
            patterns += named.get(entry, [entry])
    return patterns


def test_the_skill_e2e_cache_key_covers_every_skill_file_its_journeys_read():
    # The e2e journeys run the skill's composer, checker and governance scripts,
    # render its templates and assets, compose its references, and import the
    # fast tier's fixture builders — all outside the e2e project. Unless every one
    # is an input of the cached `test` target, an edit to it replays the old pass.
    root = "skills/bootstrap/create-repo"
    project_root = f"{root}/tests/e2e"
    patterns = [
        p.replace("{workspaceRoot}/", "").replace("{projectRoot}", project_root)
        for p in resolved_inputs("bootstrap-create-repo-e2e", "test")
    ]
    tracked = subprocess.run(
        ["git", "ls-files", f"{root}/assets", f"{root}/scripts", f"{root}/references"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    tracked += [
        p.relative_to(REPO_ROOT).as_posix()
        for p in (REPO_ROOT / root / "tests").glob("*.py")
    ]
    assert f"{root}/assets/ci.yml.template" in tracked
    uncovered = [
        f
        for f in tracked
        if not any(fnmatch.fnmatchcase(f, p.replace("**/*", "*")) for p in patterns)
    ]
    assert uncovered == [], uncovered


def test_an_unrelated_change_selects_nothing():
    assert affected_test_projects("docs/authoring-skills.md") == set()


def test_a_change_to_a_skill_selects_that_skill_and_the_tier_that_drives_it():
    # The e2e tier depends on the skill it exercises, so a skill edit pays for
    # both. Nothing else is reached — in particular not the repo-wide baseline
    # audit, which is keyed to the checker script rather than to the whole skill.
    assert affected_test_projects("skills/bootstrap/create-repo/SKILL.md") == {
        "bootstrap-create-repo",
        "bootstrap-create-repo-e2e",
    }


@pytest.mark.parametrize(
    "changed",
    [
        "skills/bootstrap/create-repo/assets/ci/coverage-unit.sh",
        "skills/bootstrap/create-repo/assets/ci/coverage-merge.mjs",
        "skills/bootstrap/create-repo/scripts/compose_repo_plan.py",
        "skills/bootstrap/create-repo/tests/baseline_repo.py",
    ],
)
def test_a_change_to_what_the_coverage_suite_exercises_selects_it(changed):
    # The suite compiles instrumented Rust, so its edge is `nx.json`'s
    # `coverageUnitsFixture` input alone, not a dependency on the whole skill.
    assert "bootstrap-create-repo-coverage-units" in affected_test_projects(changed)


@pytest.mark.parametrize(
    "changed",
    [
        "skills/bootstrap/create-repo/assets/ci/release-select.mjs",
        "skills/bootstrap/create-repo/assets/ci/release-propose.sh",
        "skills/bootstrap/create-repo/references/releasing.md",
        "skills/bootstrap/create-repo/scripts/compose_repo_plan.py",
    ],
)
def test_a_change_to_what_the_lockstep_suite_exercises_selects_it(changed):
    # The suite drives real Nx, cargo and git per journey, so its edge is `nx.json`'s
    # `lockstepReleaseFixture` input alone, not a dependency on the whole skill.
    assert "bootstrap-create-repo-lockstep-release" in affected_test_projects(changed)


def test_a_change_to_another_composed_script_leaves_the_lockstep_suite_out():
    assert "bootstrap-create-repo-lockstep-release" not in affected_test_projects(
        "skills/bootstrap/create-repo/assets/ci/coverage-unit.sh"
    )


def test_a_change_to_the_baseline_checkers_tests_leaves_the_coverage_suite_out():
    assert "bootstrap-create-repo-coverage-units" not in affected_test_projects(
        "skills/bootstrap/create-repo/tests/test_check_repo_baseline.py"
    )


def test_a_change_to_the_baseline_checker_reruns_the_audit_of_this_repo():
    # `just baseline` dogfoods that script against this repo, so editing it has
    # to rerun the audit — `nx.json`'s `repoBaseline` input is the edge.
    assert "repo-baseline" in affected_test_projects(
        "skills/bootstrap/create-repo/scripts/check_repo_baseline.py"
    )


def test_a_change_to_the_skill_e2e_tier_selects_only_that_tier():
    # The e2e suite is a project of its own nested under the skill, so editing a
    # journey does not rerun the skill's fast unit tier.
    assert affected_test_projects(
        "skills/bootstrap/create-repo/tests/e2e/test_templates_e2e.py"
    ) == {"bootstrap-create-repo-e2e"}


def test_a_change_to_the_root_command_surface_reruns_the_baseline_audit():
    # The baseline checker reads the justfile, so `nx.json`'s `repoBaseline`
    # input has to keep it in that project's graph — otherwise a cached pass
    # would outlive an edit to the gate itself.
    assert "repo-baseline" in affected_test_projects("justfile")


def test_the_gate_never_fans_out_over_the_expensive_target_names():
    """The promoted targets are declared, but on no gate tier.

    This is the load-bearing half of "expensive work sits behind an unreachable
    edge": the graph edges below keep an unrelated change from selecting those
    projects at all, and this keeps even a *related* change from paying for the
    tier inside `just check`. `GATE_TARGETS` is read off `just -n check`, so
    this fails the moment somebody adds an expensive name to the real gate.
    """
    fanout = check_fanout()
    assert "budgets" in fanout, fanout  # the dependency's list is read too
    for expensive in ("skilltest", "lint-llm", "external", "llmlint-cases"):
        assert expensive not in fanout, fanout
        # The target exists — it is promoted out of the gate, not deleted.
        result = nx("show", "projects", "-t", expensive)
        assert result.returncode == 0, result.stdout + result.stderr
        assert result.stdout.strip(), f"no project declares a `{expensive}` target"


@pytest.mark.parametrize(
    "unrelated",
    [
        "tools/validate_skill.py",
        "tests/project-graph/test_project_graph.py",
        "consumer-bootstrap/scripts/install-agent-skills.sh",
    ],
)
def test_an_unrelated_change_never_reaches_the_judged_llmlint_tier(unrelated):
    # `llmlint-tier` depends on nothing in this repo, so affected detection
    # starting anywhere else stops before it.
    assert "llmlint-tier" not in gate_projects(unrelated)


def test_the_judged_llmlint_tier_runs_when_its_own_config_changes():
    # It is unreachable, not unreachable-and-dead: editing the composed config
    # or a rule fragment is exactly when it can tell you something.
    for own in (
        "llmlint.yml",
        "skills/bootstrap/create-repo/assets/llmlint/base.llmlint.yml",
    ):
        assert "llmlint-tier" in gate_projects(own), own


@pytest.mark.parametrize(
    "reaching",
    [
        "skills/bootstrap/create-repo/assets/llmlint/base.llmlint.yml",
        "skills/bootstrap/create-repo/assets/llmlint/languages/python.llmlint.yml",
        "llmlint.yml",
        "oneharness.toml",
        ".github/ci-tool-versions",
        "tests/llmlint-cases/llmlint-test.yaml",
        "tests/llmlint-cases/cases/changed_behavior_has_e2e.yaml",
    ],
)
def test_a_change_that_can_move_a_verdict_selects_the_judged_cases(reaching):
    assert affected_projects(("llmlint-cases",), reaching) == {"llmlint-cases"}
    # Even then `just check` leaves the judged project out, and checks its runner.
    gate = gate_projects(reaching)
    assert "llmlint-cases" not in gate
    assert "llmlint-cases-runner" in gate


@pytest.mark.parametrize(
    "unrelated",
    [
        "README.md",
        "justfile",
        ".github/workflows/ci.yml",
        "scripts/setup-llmlint.sh",
        "skills/bootstrap/create-repo/SKILL.md",
        "tests/llmlint/test_llmlint_tier.py",
        "tests/llmlint-cases/runner/run_cases.py",
    ],
)
def test_an_unrelated_change_never_judges_the_cases(unrelated):
    # The runner and its suite are a project of their own for this: Nx selects by
    # project, so their inputs on the judged project would each buy a judged run.
    assert affected_projects(("llmlint-cases",), unrelated) == set()


@pytest.mark.parametrize(
    "unrelated",
    [
        "tools/check_tool_versions.py",
        "tests/project-graph/test_project_graph.py",
        "consumer-bootstrap/scripts/install-agent-skills.sh",
    ],
)
def test_an_unrelated_change_never_runs_the_harness_driven_eval(unrelated):
    assert "bootstrap-create-repo-skilltest" not in affected_projects(
        ("skilltest",), unrelated
    )


@pytest.mark.parametrize(
    "unrelated",
    [
        "tools/check_tool_versions.py",
        "tests/project-graph/test_project_graph.py",
        "consumer-bootstrap/scripts/install-agent-skills.sh",
    ],
)
def test_an_unrelated_change_never_runs_the_external_journeys(unrelated):
    assert "bootstrap-create-repo-external" not in affected_projects(
        ("external",), unrelated
    )


def test_the_external_journeys_never_ride_the_gate():
    # They install from the npm registry, so even a change to the skill they
    # drive runs them only under their own target name; the
    # gate still formats and lints them, which contacts nothing.
    changed = "skills/bootstrap/create-repo/scripts/compose_repo_plan.py"
    assert "bootstrap-create-repo-external" not in affected_test_projects(changed)
    assert "bootstrap-create-repo-external" in affected_projects(("external",), changed)


def test_editing_the_eval_rechecks_the_wiring_the_fast_tier_asserts():
    # The fast tier reads the eval's path constants across a project boundary
    # (tests/test_eval_wiring.py), so `nx.json`'s `skillEval` input has to keep
    # the eval in that project's graph — otherwise a cached pass outlives a move
    # that breaks it, which is exactly how the constants broke once already.
    assert "bootstrap-create-repo" in affected_test_projects(
        "skills/bootstrap/create-repo/tests/skilltest/test_create_repo_skilltest.py"
    )


def test_a_change_to_the_node_install_reruns_the_skill_fast_tier():
    # tests/test_onebudgetspec_release.py reads Nx's schema, `semver` and the
    # bun-written lock from what `bun install` put in node_modules; nx.json's
    # `nxRelease` input keeps the manifests that decide it in that project's graph.
    for manifest in ("package.json", "bun.lock"):
        assert "bootstrap-create-repo" in affected_test_projects(manifest), manifest


def test_a_change_to_the_onebudgetspec_pin_reruns_the_skill_fast_tier():
    # tests/test_eval_wiring.py runs the judged onebudgetspec fixtures through the
    # `onebudgetspec-cli` release the root dev group pins. nx.json's
    # `onebudgetspecRelease` input keeps both manifests in that project's graph,
    # so moving the pin reruns it instead of replaying a pass against the old one.
    for manifest in ("pyproject.toml", "uv.lock"):
        assert "bootstrap-create-repo" in affected_test_projects(manifest), manifest


def test_the_eval_still_depends_on_the_skill_it_evaluates():
    # The edge the worked example prescribes: the expensive tier depends on what
    # it actually tests, so it runs when that changes and never otherwise.
    assert "bootstrap-create-repo-skilltest" in affected_projects(
        ("skilltest",), "skills/bootstrap/create-repo/SKILL.md"
    )


def test_the_authoring_tooling_target_runs_its_suite_for_real():
    """`authoring-tools:test` must run this repo's pytest, not merely exist.

    Narrowed with `-k` to one case so the run is quick; the runner, the working
    directory and the collected tree are the real ones. The Nx cache is skipped
    so this executes the command rather than replaying a previous result.
    """
    result = nx(
        "run",
        "authoring-tools:test",
        "--skip-nx-cache",
        "--",
        "-k",
        "test_a_conformant_skill_passes",
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "1 passed" in output, output


def test_hook_setup_journeys_track_only_their_installation_inputs():
    assert affected_test_projects("tests/hooks/test_setup_hooks.py") == {
        "hook-setup-e2e"
    }
    for changed in (
        "tools/setup-hooks.mjs",
        "package.json",
        "bun.lock",
        "commitlint.config.js",
        ".husky/commit-msg",
    ):
        assert "hook-setup-e2e" in affected_test_projects(changed), changed
    assert "hook-setup-e2e" not in affected_test_projects("tools/validate_skill.py")
