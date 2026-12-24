"""Static checks on the shipped assets that no command can execute here.

These are deliberately NOT end-to-end tests, and they do not pretend to be. The
CI workflow is run by GitHub, and the AGENTS.md template is prose a maintainer
reads; neither has a local entry point to drive. What each one is read for is the
structure a produced repo depends on — the jobs and the tier each runs, and the
sections the baseline checker and references/ci.md require.

The parts of these assets that DO have a local interface are exercised there
instead: ``e2e/test_templates_e2e.py`` drives the justfile with the real `just`
and hands the produced repo — CI workflow and filled-in AGENTS.md included — to
the real baseline checker.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ASSETS = Path(__file__).resolve().parent.parent / "assets"


def agents_section(text: str, heading: str) -> str:
    """The body under `heading`, up to the next section."""
    body = text.split(f"\n{heading}\n", 1)[1]
    return body.split("\n## ", 1)[0]


@pytest.fixture
def agents_template() -> str:
    return (ASSETS / "AGENTS.md.template").read_text(encoding="utf-8")


def test_the_agents_template_teaches_the_staged_gate_and_lists_nothing(agents_template):
    surface = agents_section(agents_template, "## Command surface")
    assert "`just --list`" in surface and "`nx show projects`" in surface
    assert "References composed" not in agents_template
    assert "Projects in the graph" not in agents_template
    listed = [
        line for line in surface.splitlines() if re.match(r"- `just [\w -]+` —", line)
    ]
    assert listed == []
    assert "`just check all`" in surface
    assert "affected tier" in surface and "broader tier" in surface
    assert "each with its reason" in agents_section(
        agents_template, "## Excluded on purpose"
    )


# GitHub runs the workflow, so it is read as the text GitHub parses — the jobs,
# the tier each runs, and the safety rules references/ci.md sets.


@pytest.fixture
def ci_workflow() -> str:
    return (ASSETS / "ci.yml.template").read_text(encoding="utf-8")


def job_block(workflow: str, name: str) -> str:
    """The lines of one job, from its `  <name>:` header to the next job header."""
    lines = workflow.splitlines()
    start = lines.index(f"  {name}:")
    body: list[str] = []
    for line in lines[start + 1 :]:
        if line.startswith("  ") and not line.startswith("   ") and line.endswith(":"):
            break
        body.append(line)
    return "\n".join(body)


def test_pull_requests_run_lint_and_one_test_job_per_platform(ci_workflow):
    # The rendered jobs are proven per composition by e2e/test_ci_cd_shape_e2e.py;
    # here, the template's own two job bodies.
    for name, recipe in (
        ("lint", "run: just lint"),
        ("test-@@PLATFORM@@", "run: just ci-test"),
    ):
        job = job_block(ci_workflow, name)
        assert "    timeout-minutes: 30" in job.splitlines(), name
        # Affected detection needs the history the merge base is derived from,
        # and the base derived explicitly, not left to the implicit default.
        assert "fetch-depth: 0" in job, name
        assert "NX_BASE: ${{ github.event.pull_request.base.sha }}" in ci_workflow
        assert "NX_HEAD: ${{ github.event.pull_request.head.sha }}" in ci_workflow
        assert recipe in job, name
        assert "needs:" not in job, name


def test_ci_runs_on_pull_requests_and_on_push_to_main_only_for_budgets(ci_workflow):
    assert "\non:\n  pull_request:\n  push:\n    branches: [main]\n\n" in ci_workflow
    guard = "    if: github.event_name == 'pull_request'\n"
    assert (
        ci_workflow.count(guard) == 3
    )  # lint, the visual-docs arch job, each test job
    budgets = ci_workflow[ci_workflow.index("\n  budgets:\n") :]
    assert guard not in budgets
    assert "    if: always()\n" in budgets


def test_the_llmlint_tier_runs_inside_lint(ci_workflow):
    job = job_block(ci_workflow, "lint")
    assert "just lint-llm-validate --diff-base origin/main" in job
    assert "just lint-llm-diff origin/main" in job
    assert "\n  llmlint:" not in ci_workflow


def test_both_tiers_run_the_same_recipe_surface(ci_workflow):
    # Each job runs a `just` recipe, never a second gate implementation, so local
    # and CI cannot drift.
    assert "nx affected" not in ci_workflow
    assert "nx run-many" not in ci_workflow


def test_the_workflow_is_least_privilege(ci_workflow):
    # A read-only default token, widened per job only where one needs it.
    assert "\npermissions:\n  contents: read\n" in ci_workflow


def run_step_lines(workflow: str) -> list[str]:
    """Every line that is part of a `run:` step (inline or a block scalar)."""
    lines = workflow.splitlines()
    collected: list[str] = []
    block_indent: int | None = None
    for line in lines:
        stripped = line.strip()
        if block_indent is not None:
            indent = len(line) - len(line.lstrip())
            if stripped and indent <= block_indent:
                block_indent = None
            else:
                collected.append(line)
                continue
        if stripped.startswith("run:"):
            collected.append(line)
            if stripped in ("run: |", "run: >"):
                block_indent = len(line) - len(line.lstrip())
    return collected


def test_no_untrusted_event_data_is_interpolated_into_a_shell(ci_workflow):
    # `${{ github.event.* }}` in a `run:` is a command-injection vector; event
    # data may only reach a step through an action input or `env:`.
    offenders = [
        line
        for line in run_step_lines(ci_workflow)
        if "${{ github.event" in line or "${{ inputs" in line
    ]
    assert offenders == []


# The llmlint install the skill generates is the repository's own (the contract in
# references/llmlint.md). The CI workflow and justfile are read as the composer renders
# them into a repository; the settings are copied verbatim, so the asset is that copy.


@pytest.fixture(scope="module")
def composed(tmp_path_factory) -> Path:
    from ci_cd_shape import compose

    return compose(tmp_path_factory.mktemp("composed") / "repo", language="typescript")


@pytest.fixture(scope="module")
def contract() -> dict[str, str]:
    from test_check_repo_baseline import install_contract

    return install_contract()


def recipe_lines(justfile: str, name: str) -> list[str]:
    """The non-comment body lines of the recipe whose header starts `name`."""
    lines = justfile.splitlines()
    start = next(
        i for i, line in enumerate(lines) if line.startswith((f"{name} ", f"{name}:"))
    )
    body: list[str] = []
    for line in lines[start + 1 :]:
        if not line.startswith("    "):
            break
        if not line.strip().startswith("#"):
            body.append(line.strip())
    return body


def test_the_composed_ci_installs_and_runs_the_repositorys_own_llmlint(composed):
    workflows = list((composed / ".github" / "workflows").glob("*.yml"))
    assert workflows
    for path in workflows:
        text = path.read_text(encoding="utf-8")
        # Nothing adds the shared home bin directory to a job's PATH.
        assert ".local/bin" not in text, path.name
        assert "LLMLINT_CLI_VERSION" not in text, path.name
    lint = job_block(
        (composed / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"),
        "lint",
    )
    # Installed through the repository's own installer, which reads the pin file the
    # same job reads its tool versions from.
    assert "        run: ./scripts/setup-llmlint.sh" in lint.splitlines()
    # Run only through the recipes: every shell command naming llmlint is one of these
    # (a message the job prints about llmlint runs nothing).
    llmlint_lines = {
        line.strip()
        for line in run_step_lines(lint)
        if ("llmlint" in line or "lint-llm" in line)
        and not line.strip().startswith(("echo ", '"'))
    }
    assert llmlint_lines == {
        "run: ./scripts/setup-llmlint.sh",
        "run: just lint-llm-validate --diff-base origin/main",
        "just lint-llm-diff origin/main",
    }
    installer = (ASSETS / "setup-llmlint.sh.template").read_text(encoding="utf-8")
    assert 'PIN_FILE="$ROOT/.github/ci-tool-versions"' in installer
    pins = (composed / ".github" / "ci-tool-versions").read_text(encoding="utf-8")
    assert "\nllmlint-cli=0.4.14\n" in pins


def test_the_composed_justfile_runs_the_repository_local_llmlint(composed, contract):
    justfile = (composed / "justfile").read_text(encoding="utf-8")
    llmlint_bin = contract["llmlint-bin"]
    oneharness_bin = contract["oneharness-bin"]
    assert f'\nllmlint := justfile_directory() / "{llmlint_bin}"\n' in justfile
    assert (
        "\nexport LLMLINT_ONEHARNESS_BIN := justfile_directory() / "
        f'"{oneharness_bin}"\n'
    ) in justfile
    import test_check_repo_baseline as unit

    for recipe in ("lint-llm", "lint-llm-validate", "lint-llm-diff"):
        body = recipe_lines(justfile, recipe)
        # The presence check and the run both name the binary by its path.
        assert body[0].startswith("@[ -x {{quote(llmlint)}} ] || {"), recipe
        assert body[1].startswith("{{quote(llmlint)}} "), recipe
        assert not any(unit.crb.runs_bare_llmlint(line) for line in body), recipe
        assert not any(".local/bin" in line for line in body), recipe
    assert recipe_lines(justfile, "setup-llmlint") == ["./scripts/setup-llmlint.sh"]


def test_the_composed_lint_llm_diff_refuses_a_base_that_is_not_a_plain_ref(composed):
    import subprocess

    def dry_run(base: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["just", "--dry-run", "lint-llm-diff", base],
            cwd=composed,
            capture_output=True,
            text=True,
            check=False,
        )

    ok = dry_run("v1.2.3")
    assert ok.returncode == 0, ok.stderr
    assert '--diff-base "v1.2.3"' in ok.stderr, ok.stderr
    for hostile in ('main";id;"', "main;id", "$(id)"):
        refused = dry_run(hostile)
        assert refused.returncode != 0, hostile
        assert "--diff-base must be a plain git ref or SHA" in refused.stderr


def test_the_settings_run_the_installer_and_grant_no_bare_llmlint():
    import json

    settings = json.loads(
        (ASSETS / "claude-settings.json.template").read_text(encoding="utf-8")
    )
    commands = [
        hook["command"]
        for entry in settings["hooks"]["SessionStart"]
        for hook in entry["hooks"]
    ]
    assert commands == ['bash "$CLAUDE_PROJECT_DIR/scripts/session-setup.sh"']
    # The session provisioner the hook runs hands off to the llmlint installer.
    session_setup = (ASSETS / "session-setup.sh.template").read_text(encoding="utf-8")
    assert 'setup_llmlint="$(dirname "$0")/setup-llmlint.sh"' in session_setup
    assert '"$setup_llmlint"' in session_setup
    grants = settings["permissions"]["allow"]
    bare = [g for g in grants if g.removeprefix("Bash(").startswith("llmlint")]
    assert bare == []
    assert "Bash(just lint-llm-validate:*)" in grants
    assert "Bash(./.tools/llmlint/bin/llmlint:*)" in grants


def test_the_ci_tool_versions_template_pins_llmlint_0_4_14():
    pins = (ASSETS / "ci-tool-versions.template").read_text(encoding="utf-8")
    assert [line for line in pins.splitlines() if line.startswith("llmlint-cli=")] == [
        "llmlint-cli=0.4.14"
    ]
