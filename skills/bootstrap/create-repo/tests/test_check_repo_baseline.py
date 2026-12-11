"""Tests for the create-repo baseline checker.

Loads the PEP 723 script as a module so its functions can be exercised
directly. The module is registered in sys.modules before exec so the
``@dataclass`` in it can resolve ``__module__`` under all Python versions.

The end-to-end layer — running the script as a real ``uv run --script``
subprocess with a stubbed external ``llmlint`` — lives in
``e2e/test_check_repo_baseline_e2e.py``, which imports the repo-builder helpers
(``make_repo``/``_buildout_repo``) from this module.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

import pytest
from baseline_repo import (
    FULL_JUSTFILE,
    NO_COVERAGE_JUSTFILE,
    GATE_WORKFLOW,
    NOTIGNORED_WORKFLOW,
    CONFORMANT_PR_TEMPLATE,
    CONFORMANT_AGENTS,
    make_repo,
)

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPT = SKILL_DIR / "scripts" / "check_repo_baseline.py"

spec = importlib.util.spec_from_file_location("check_repo_baseline", SCRIPT)
assert spec is not None and spec.loader is not None
crb = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = crb
spec.loader.exec_module(crb)


# --- helpers ---------------------------------------------------------------


def levels(findings, level):
    return [f.message for f in findings if f.level == level]


def write_package(
    repo: Path,
    *,
    backend: str | None = "hatchling.build",
    marker: bool = True,
    classifiers: tuple[str, ...] = ("Typing :: Typed",),
    package: bool | None = None,
    project_dir: str = "packages/demo",
    package_dir: str = "demo",
) -> Path:
    """Write a publishable Python package under ``repo`` and return its manifest.

    ``backend`` names the ``[build-system].build-backend`` (None writes no
    ``[build-system]`` at all); ``marker`` drops an empty ``py.typed`` beside the
    package's ``__init__.py``; ``classifiers`` is the ``[project].classifiers``
    list; ``package`` writes ``[tool.uv] package = <bool>`` when given. The
    manifest sits at ``project_dir``, the package at ``project_dir/package_dir``.
    """
    project = repo / project_dir
    pkg = project / package_dir
    pkg.mkdir(parents=True, exist_ok=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    if marker:
        (pkg / "py.typed").write_text("", encoding="utf-8")
    lines = ["[project]", 'name = "demo"', 'version = "0.1.0"']
    if classifiers:
        joined = ", ".join(f'"{c}"' for c in classifiers)
        lines.append(f"classifiers = [{joined}]")
    if backend is not None:
        lines += ["", "[build-system]", f'build-backend = "{backend}"']
    if package is not None:
        lines += ["", "[tool.uv]", f"package = {str(package).lower()}"]
    manifest = project / "pyproject.toml"
    manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return manifest


def typed_packaging_errors(findings) -> list:
    """The typed-packaging ERROR findings, whole (message and fix)."""
    return [
        f
        for f in findings
        if f.level == "ERROR" and "publishes an untyped distribution" in f.message
    ]


# The cargo build configuration exactly as references/languages/rust.md has a
# bootstrap agent write it, comments included: the passing fixture is the real
# file, not a minimal stand-in for it.
CONFORMANT_CARGO_CONFIG = """\
# Build configuration every cargo invocation anywhere inside this clone reads.
#
# `target-dir` here is resolved relative to this file's parent directory, so every
# crate in this clone — workspace members and any crate outside the workspace
# alike — builds into `<clone>/target`, and a second clone or worktree of this
# repository, carrying its own copy of this file, builds into its own root. Never
# point this outside the clone: concurrent worktrees must not share one target
# directory.
[build]
target-dir = "target"

# Line tables only for dev and test builds (`test` inherits `dev`): backtraces and
# coverage keep file:line, and the full debuginfo cargo writes by default
# (`debug = 2`) stays off the disk. `release` is untouched.
[profile.dev]
debug = 1
"""


def write_cargo_repo(
    repo: Path, *, config: str | None = CONFORMANT_CARGO_CONFIG
) -> Path:
    """Make ``repo`` a Rust workspace and return its root ``Cargo.toml``.

    Writes a virtual root manifest with one member crate under ``crates/`` and,
    unless ``config`` is None, ``.cargo/config.toml`` with ``config`` verbatim.
    """
    crate = repo / "crates" / "demo"
    crate.mkdir(parents=True, exist_ok=True)
    (crate / "Cargo.toml").write_text(
        '[package]\nname = "demo"\nversion = "0.1.0"\nedition = "2021"\n',
        encoding="utf-8",
    )
    manifest = repo / "Cargo.toml"
    manifest.write_text('[workspace]\nmembers = ["crates/demo"]\n', encoding="utf-8")
    if config is not None:
        (repo / ".cargo").mkdir(exist_ok=True)
        (repo / ".cargo" / "config.toml").write_text(config, encoding="utf-8")
    return manifest


def cargo_build_config_findings(findings) -> list:
    """The cargo build-configuration findings of every level, whole."""
    return [
        f
        for f in findings
        if "cargo build configuration" in f.message or f.message.startswith(".cargo/")
    ]


# --- parse_just_recipes ----------------------------------------------------


def test_buildout_config_has_no_top_level_version():
    # The generated buildout config is never consumed as a plugin, so a top-level
    # `version:` would be inert (see render_llmlint_config in compose_repo_plan).
    # Guard against a regression that reintroduces it.
    frag = Path("/tmp/x/base.llmlint.yml")
    cfg = crb._render_buildout_config([frag])
    top_keys = {
        m.group(1)
        for line in cfg.splitlines()
        if (m := re.match(r"^([A-Za-z_][\w-]*):", line))
    }
    assert "version" not in top_keys, (
        f"buildout config carries a top-level version; keys={sorted(top_keys)}"
    )
    assert "plugins" in top_keys  # didn't accidentally gut the config


def test_parse_recipes_extracts_names_and_ignores_assignments_and_bodies():
    recipes = crb.parse_just_recipes(FULL_JUSTFILE)
    assert {
        "bootstrap",
        "check",
        "test",
        "lint",
        "format",
        "upgrade",
        "default",
    } <= recipes


def test_parse_recipes_recognizes_defaulted_parameters():
    # A recipe with a defaulted parameter carries an '=' before its ':'. The '='
    # must not hide the recipe (regression: `lint-llm-diff base="origin/main":`).
    text = 'lint-llm-diff base="origin/main":\n    ./scripts/x.sh {{base}}\n'
    recipes = crb.parse_just_recipes(text)
    assert recipes == {"lint-llm-diff"}
    details = crb.parse_just_recipe_details(text)
    assert "lint-llm-diff" in details


def test_parse_recipes_excludes_variable_assignments():
    text = (
        "version := '1.0'\nexport FOO := 'bar'\nbuild target:\n    @echo {{target}}\n"
    )
    recipes = crb.parse_just_recipes(text)
    assert recipes == {"build"}
    assert "version" not in recipes
    assert "export" not in recipes


# --- audit -----------------------------------------------------------------


def test_conformant_repo_has_no_errors(tmp_path):
    findings = crb.audit(make_repo(tmp_path))
    assert not crb.has_errors(findings), levels(findings, "ERROR")


def test_missing_agents_md_is_error(tmp_path):
    findings = crb.audit(make_repo(tmp_path, agents=False))
    assert crb.has_errors(findings)
    assert any("AGENTS.md" in m for m in levels(findings, "ERROR"))


def test_missing_claude_symlink_is_error(tmp_path):
    findings = crb.audit(make_repo(tmp_path, claude=None))
    assert crb.has_errors(findings)
    assert any("CLAUDE.md" in m for m in levels(findings, "ERROR"))


def test_claude_regular_file_is_error(tmp_path):
    findings = crb.audit(make_repo(tmp_path, claude="file"))
    assert crb.has_errors(findings)
    assert any("symlink" in m for m in levels(findings, "ERROR"))


def test_missing_claude_settings_is_error(tmp_path):
    findings = crb.audit(make_repo(tmp_path, settings=False))
    assert crb.has_errors(findings)
    assert any("settings.json" in m for m in levels(findings, "ERROR"))


def test_invalid_claude_settings_is_error(tmp_path):
    findings = crb.audit(make_repo(tmp_path, settings="{ not json"))
    assert crb.has_errors(findings)
    assert any("not valid JSON" in m for m in levels(findings, "ERROR"))


def test_missing_recipe_is_error(tmp_path):
    partial = "bootstrap:\n    @echo hi\ncheck:\n    @echo gate\n"
    findings = crb.audit(make_repo(tmp_path, justfile=partial))
    assert crb.has_errors(findings)
    msgs = levels(findings, "ERROR")
    assert any("missing required recipe" in m for m in msgs)
    assert any("upgrade" in m for m in msgs)


def test_missing_justfile_is_error(tmp_path):
    findings = crb.audit(make_repo(tmp_path, justfile=None))
    assert crb.has_errors(findings)
    assert any("justfile" in m for m in levels(findings, "ERROR"))


def test_missing_ci_is_error(tmp_path):
    findings = crb.audit(make_repo(tmp_path, ci=False))
    assert crb.has_errors(findings)
    assert any("workflow" in m for m in levels(findings, "ERROR"))


def test_ci_without_gate_is_error(tmp_path):
    # A workflow file exists but never runs `just check`: presence is not proof.
    findings = crb.audit(make_repo(tmp_path, ci="name: ci\njobs:\n  noop: {}\n"))
    assert crb.has_errors(findings)
    assert any("gate" in m for m in levels(findings, "ERROR"))


# --- pull-request template -------------------------------------------------


def test_missing_pr_template_is_error(tmp_path):
    findings = crb.audit(make_repo(tmp_path, pr_template=False))
    assert crb.has_errors(findings)
    assert any("pull-request template" in m for m in levels(findings, "ERROR"))


def test_pr_template_without_what_why_is_error(tmp_path):
    # A present-but-empty template proves nothing: it must name What and Why.
    findings = crb.audit(make_repo(tmp_path, pr_template="# Thanks for the PR!\n"))
    assert crb.has_errors(findings)
    msgs = levels(findings, "ERROR")
    assert any("What" in m and "Why" in m for m in msgs)


def test_pr_template_missing_only_why_is_error(tmp_path):
    # Naming What but not Why still fails — both required sections must be present.
    findings = crb.audit(make_repo(tmp_path, pr_template="## What\n\nThe change.\n"))
    assert crb.has_errors(findings)
    assert any("Why" in m for m in levels(findings, "ERROR"))


def test_pr_template_in_repo_root_is_accepted(tmp_path):
    # GitHub also renders a template from the repo root, not only .github/.
    repo = make_repo(tmp_path, pr_template=False)
    (repo / "pull_request_template.md").write_text(
        CONFORMANT_PR_TEMPLATE, encoding="utf-8"
    )
    findings = crb.audit(repo)
    assert not any("pull-request template" in m for m in levels(findings, "ERROR"))


def test_pr_template_in_docs_is_accepted(tmp_path):
    # docs/ is the third location GitHub recognizes.
    repo = make_repo(tmp_path, pr_template=False)
    (repo / "docs").mkdir(exist_ok=True)
    (repo / "docs" / "PULL_REQUEST_TEMPLATE.md").write_text(
        CONFORMANT_PR_TEMPLATE, encoding="utf-8"
    )
    findings = crb.audit(repo)
    assert not any("pull-request template" in m for m in levels(findings, "ERROR"))


def test_pr_template_directory_form_is_accepted(tmp_path):
    # A PULL_REQUEST_TEMPLATE/ directory (multi-template form) counts too.
    repo = make_repo(tmp_path, pr_template=False)
    tdir = repo / ".github" / "PULL_REQUEST_TEMPLATE"
    tdir.mkdir(parents=True)
    (tdir / "default.md").write_text(CONFORMANT_PR_TEMPLATE, encoding="utf-8")
    findings = crb.audit(repo)
    assert not any("pull-request template" in m for m in levels(findings, "ERROR"))


def test_placeholder_recipe_body_is_error(tmp_path):
    # The unfilled justfile template: required recipes still hold TODO bodies.
    justfile = (
        "bootstrap:\n    @echo hi\n"
        "check: lint test\n    @echo gate\n"
        'test:\n    @echo "TODO: run tests"\n'
        "test-e2e:\n    @echo e2e\n"
        "lint:\n    @echo l\n"
        "format:\n    @echo f\n"
        "upgrade:\n    @just check\n"
    )
    findings = crb.audit(make_repo(tmp_path, justfile=justfile))
    assert crb.has_errors(findings)
    msgs = levels(findings, "ERROR")
    assert any("placeholder" in m for m in msgs)
    assert any("test" in m for m in msgs)


def test_check_not_running_test_is_error(tmp_path):
    # `test` exists but `check` neither depends on nor invokes it.
    justfile = (
        "bootstrap:\n    @echo hi\n"
        "check: lint\n    @echo gate\n"
        "test:\n    @echo t\n"
        "test-e2e:\n    @echo e2e\n"
        "lint:\n    @echo l\n"
        "format:\n    @echo f\n"
        "upgrade:\n    @just check\n"
    )
    findings = crb.audit(make_repo(tmp_path, justfile=justfile))
    assert crb.has_errors(findings)
    assert any("does not run `test`" in m for m in levels(findings, "ERROR"))


def test_check_running_test_in_body_is_ok(tmp_path):
    # `check` may invoke the suite in its body instead of as a dependency.
    justfile = (
        "bootstrap:\n    @echo hi\n"
        "check: lint\n    @just test\n"
        "test:\n    @echo t\n"
        "test-e2e:\n    @echo e2e\n"
        "lint:\n    @echo l\n"
        "format:\n    @echo f\n"
        "upgrade:\n    @just check\n"
    )
    findings = crb.audit(make_repo(tmp_path, justfile=justfile))
    assert not any("does not run `test`" in m for m in levels(findings, "ERROR"))


def test_missing_e2e_signal_is_error(tmp_path):
    # No e2e recipe, no e2e/ dir, and AGENTS.md never mentions e2e.
    no_e2e = FULL_JUSTFILE.replace("check: lint test test-e2e", "check: lint test")
    no_e2e = "\n".join(
        block for block in no_e2e.split("\n\n") if not block.startswith("test-e2e:")
    )
    findings = crb.audit(make_repo(tmp_path, justfile=no_e2e))
    assert crb.has_errors(findings)
    assert any("e2e" in m for m in levels(findings, "ERROR"))


def test_e2e_satisfied_by_agents_md_note(tmp_path):
    # An explicit documented opt-out in AGENTS.md counts as a deliberate decision.
    no_e2e = FULL_JUSTFILE.replace("check: lint test test-e2e", "check: lint test")
    no_e2e = "\n".join(
        block for block in no_e2e.split("\n\n") if not block.startswith("test-e2e:")
    )
    repo = make_repo(tmp_path, justfile=no_e2e)
    (repo / "AGENTS.md").write_text(
        "# AGENTS\n\nNo end-to-end tests: this library has no user-facing journey.\n",
        encoding="utf-8",
    )
    findings = crb.audit(repo)
    assert not any("e2e signal" in m for m in levels(findings, "ERROR"))


def test_e2e_satisfied_by_directory(tmp_path):
    no_e2e = FULL_JUSTFILE.replace("check: lint test test-e2e", "check: lint test")
    no_e2e = "\n".join(
        block for block in no_e2e.split("\n\n") if not block.startswith("test-e2e:")
    )
    repo = make_repo(tmp_path, justfile=no_e2e)
    (repo / "tests" / "e2e").mkdir(parents=True)
    findings = crb.audit(repo)
    assert not any("e2e signal" in m for m in levels(findings, "ERROR"))


# --- e2e realism (advisory) ------------------------------------------------


def test_mock_heavy_e2e_warns_but_does_not_error(tmp_path):
    # An e2e-tier test that mocks the boundary it should exercise: advisory WARN.
    repo = make_repo(tmp_path)
    e2e = repo / "tests" / "e2e"
    e2e.mkdir(parents=True)
    (e2e / "test_journey.py").write_text(
        "from unittest.mock import MagicMock\n\ndef test_runs():\n    pass\n",
        encoding="utf-8",
    )
    findings = crb.audit(repo)
    assert not crb.has_errors(findings), levels(findings, "ERROR")
    assert any("mocking library" in m for m in levels(findings, "WARN"))


def test_e2e_named_file_outside_dir_is_scanned(tmp_path):
    # A file merely named *e2e* counts as the e2e tier even without an e2e/ dir.
    repo = make_repo(tmp_path)
    tests = repo / "tests"
    tests.mkdir()
    (tests / "cli_e2e.test.ts").write_text(
        "import { vi } from 'vitest'\nvi.mock('node:fs')\n", encoding="utf-8"
    )
    findings = crb.audit(repo)
    assert any("mocking library" in m for m in levels(findings, "WARN"))


def test_real_e2e_emits_no_mock_warning(tmp_path):
    # An e2e test that drives the real boundary (subprocess + temp files) is clean.
    repo = make_repo(tmp_path)
    e2e = repo / "tests" / "e2e"
    e2e.mkdir(parents=True)
    (e2e / "test_journey.py").write_text(
        "import subprocess\n\n"
        "def test_runs(tmp_path):\n"
        "    out = subprocess.run(['mytool', '--version'], capture_output=True)\n"
        "    assert out.returncode == 0\n",
        encoding="utf-8",
    )
    findings = crb.audit(repo)
    assert not any("mocking library" in m for m in levels(findings, "WARN"))


def test_mock_in_unit_test_is_not_flagged(tmp_path):
    # Mocking outside the e2e tier (a plain unit test) is fine — not scanned.
    repo = make_repo(tmp_path)
    tests = repo / "tests"
    tests.mkdir()
    (tests / "test_unit.py").write_text(
        "from unittest.mock import patch\n\ndef test_x():\n    pass\n",
        encoding="utf-8",
    )
    findings = crb.audit(repo)
    assert not any("mocking library" in m for m in levels(findings, "WARN"))


# A command surface that runs its targets itself instead of through the graph.
NO_ORCHESTRATOR_JUSTFILE = """\
bootstrap:
    @echo hi

check: lint test test-e2e
    @echo gate

test:
    @echo "pytest --cov --cov-fail-under=95"

test-e2e:
    @echo e2e

lint:
    @echo l

format:
    @echo f

upgrade:
    @just check

lint-llm:
    @echo lint-llm

lint-llm-diff:
    @echo lint-llm-diff

lint-llm-validate:
    @echo lint-llm-validate
"""


def project_graph_findings(findings):
    """Every finding the project-graph check contributed (OK ones included)."""
    return [f for f in findings if "project graph" in f.message]


def test_missing_project_graph_warns_and_never_fails(tmp_path):
    # A repo with no orchestrator at all: one advisory finding, no error, and the
    # exit-code contract is unchanged (WARN so an already-bootstrapped repo is
    # guided onto the path rather than broken by it).
    findings = crb.audit(
        make_repo(tmp_path, project_graph=False, justfile=NO_ORCHESTRATOR_JUSTFILE)
    )
    reported = project_graph_findings(findings)
    assert len(reported) == 1, [f.message for f in reported]
    assert reported[0].level == "WARN"
    assert not crb.has_errors(findings), levels(findings, "ERROR")


def test_project_graph_warning_is_actionable_on_its_own(tmp_path):
    # The message has to teach a reader who has never seen this skill: the
    # standard (a monorepo orchestrator), what to do about it (modularize tests
    # and code into projects), and where it is written down.
    findings = crb.audit(
        make_repo(tmp_path, project_graph=False, justfile=NO_ORCHESTRATOR_JUSTFILE)
    )
    message = project_graph_findings(findings)[0].message.lower()
    assert "monorepo orchestrator" in message
    assert "modularize" in message
    assert "tests" in message and "code" in message
    assert "references/project-graph.md" in message


def test_graph_present_but_command_surface_bypasses_it_warns(tmp_path):
    # nx.json alone is not the invariant: the root recipes must actually run
    # targets through the graph, or nothing is ever skipped.
    findings = crb.audit(make_repo(tmp_path, justfile=NO_ORCHESTRATOR_JUSTFILE))
    reported = project_graph_findings(findings)
    assert len(reported) == 1, [f.message for f in reported]
    assert reported[0].level == "WARN"
    assert "bypass" in reported[0].message
    # The fix offers only the half that is missing: nx.json is already there.
    assert "add nx.json" not in reported[0].fix
    assert "nx affected" in reported[0].fix
    assert not crb.has_errors(findings), levels(findings, "ERROR")


def test_project_graph_with_delegating_recipes_does_not_warn(tmp_path):
    # The conformant fixture: nx.json plus gate recipes that delegate to it.
    findings = crb.audit(make_repo(tmp_path))
    assert not any(f.level == "WARN" for f in project_graph_findings(findings)), levels(
        findings, "WARN"
    )


def test_delegation_through_a_dependency_counts(tmp_path):
    # `check` delegates via the recipe it depends on; looking only at its own
    # body would miss the command doing the work.
    justfile = (
        "bootstrap:\n    @echo hi\n"
        "check: lint test\n    @echo gate\n"
        "test:\n    bunx nx affected -t test --base=origin/main  # --cov-fail-under=95\n"
        "test-e2e:\n    @echo e2e\n"
        "lint:\n    @echo l\n"
        "format:\n    @echo f\n"
        "upgrade:\n    @just check\n"
    )
    findings = crb.audit(make_repo(tmp_path, justfile=justfile))
    assert not any(f.level == "WARN" for f in project_graph_findings(findings))


def test_check_that_delegates_the_test_target_runs_test(tmp_path):
    # A delegating gate names no `test` dependency and never says `just test`; it
    # hands the `test` target to the orchestrator, and that is running the suite.
    justfile = (
        "bootstrap:\n    @echo hi\n"
        'check tier="affected":\n'
        "    bunx nx affected -t lint test build --base=origin/main\n"
        "test:\n    bunx nx affected -t test  # --cov-fail-under=95\n"
        "test-e2e:\n    @echo e2e\n"
        "lint:\n    @echo l\n"
        "format:\n    @echo f\n"
        "upgrade:\n    @just check\n"
    )
    findings = crb.audit(make_repo(tmp_path, justfile=justfile))
    assert not any("does not run `test`" in m for m in levels(findings, "ERROR"))


def test_check_delegating_without_the_test_target_still_errors(tmp_path):
    # Delegation is not a free pass: a fan-out that omits `test` leaves the suite
    # out of the gate exactly as a hand-rolled one would.
    justfile = (
        "bootstrap:\n    @echo hi\n"
        'check tier="affected":\n'
        "    bunx nx affected -t lint build --base=origin/main\n"
        "test:\n    bunx nx affected -t test  # --cov-fail-under=95\n"
        "test-e2e:\n    @echo e2e\n"
        "lint:\n    @echo l\n"
        "format:\n    @echo f\n"
        "upgrade:\n    @just check\n"
    )
    findings = crb.audit(make_repo(tmp_path, justfile=justfile))
    assert any("does not run `test`" in m for m in levels(findings, "ERROR"))


def test_orchestrator_targets_stop_at_the_next_flag():
    assert crb.orchestrator_targets(
        "bunx nx affected -t lint test build --base=origin/main --parallel=3"
    ) == {"lint", "test", "build"}
    assert crb.orchestrator_targets("bunx nx run-many -t test -p tag:type:e2e") == {
        "test"
    }
    assert crb.orchestrator_targets("uv run pytest") == set()


# --- coverage --------------------------------------------------------------


def test_missing_coverage_signal_is_error(tmp_path):
    # A justfile with no coverage flag, no coverage config, and an AGENTS.md
    # that never mentions coverage: dropping the default gate must be deliberate.
    findings = crb.audit(make_repo(tmp_path, justfile=NO_COVERAGE_JUSTFILE))
    assert crb.has_errors(findings)
    assert any("coverage signal" in m for m in levels(findings, "ERROR"))


def test_coverage_satisfied_by_justfile_flag(tmp_path):
    # The conformant fixture names the coverage bar in its `test` recipe.
    findings = crb.audit(make_repo(tmp_path))
    assert not any("coverage signal" in m for m in levels(findings, "ERROR"))


def test_coverage_satisfied_by_config_file(tmp_path):
    # A threshold declared in a config file counts even without a justfile flag.
    repo = make_repo(tmp_path, justfile=NO_COVERAGE_JUSTFILE)
    (repo / "pyproject.toml").write_text(
        "[tool.coverage.report]\nfail_under = 95\n", encoding="utf-8"
    )
    findings = crb.audit(repo)
    assert not any("coverage signal" in m for m in levels(findings, "ERROR"))


def test_coverage_satisfied_by_agents_md_note(tmp_path):
    # An explicit documented decision in AGENTS.md counts as deliberate.
    agents = (
        CONFORMANT_AGENTS
        + "\n## Excluded\n\nNo coverage gate: this is a tiny stdlib-only repo.\n"
    )
    findings = crb.audit(
        make_repo(tmp_path, justfile=NO_COVERAGE_JUSTFILE, composition=agents)
    )
    assert not any("coverage signal" in m for m in levels(findings, "ERROR"))


# llmlint: ignore[comments_earn_their_place] this module groups its tests behind section banners (`# --- coverage ---`, `# --- composition ---`); without this one the typed-packaging tests read as part of the coverage section above, so it names a boundary rather than decorating one.
# --- typed packaging (PEP 561) ---------------------------------------------


def test_hatchling_package_without_marker_is_error(tmp_path):
    repo = make_repo(tmp_path)
    write_package(repo, backend="hatchling.build", marker=False)
    errors = typed_packaging_errors(crb.audit(repo))
    assert len(errors) == 1
    assert "packages/demo/pyproject.toml" in errors[0].message
    assert "hatchling.build" in errors[0].message
    assert "py.typed" in errors[0].message
    assert "Typing :: Typed" not in errors[0].message
    assert "add an empty `py.typed` beside the package's __init__.py" in errors[0].fix


def test_uv_build_package_without_marker_is_error(tmp_path):
    repo = make_repo(tmp_path)
    write_package(repo, backend="uv_build", marker=False)
    errors = typed_packaging_errors(crb.audit(repo))
    assert len(errors) == 1
    assert "uv_build" in errors[0].message
    assert "py.typed" in errors[0].message


def test_package_missing_only_the_classifier_is_error(tmp_path):
    repo = make_repo(tmp_path)
    write_package(repo, classifiers=())
    errors = typed_packaging_errors(crb.audit(repo))
    assert len(errors) == 1
    assert "Typing :: Typed" in errors[0].message
    assert "py.typed" not in errors[0].message
    assert '"Typing :: Typed" to [project].classifiers' in errors[0].fix


def test_package_missing_both_names_both_halves_in_one_finding(tmp_path):
    repo = make_repo(tmp_path)
    write_package(repo, marker=False, classifiers=())
    errors = typed_packaging_errors(crb.audit(repo))
    assert len(errors) == 1
    assert "py.typed" in errors[0].message
    assert "Typing :: Typed" in errors[0].message
    assert "py.typed" in errors[0].fix
    assert "[project].classifiers" in errors[0].fix


def test_typed_package_passes_and_is_reported_ok(tmp_path):
    repo = make_repo(tmp_path)
    write_package(repo)
    findings = crb.audit(repo)
    assert not crb.has_errors(findings), levels(findings, "ERROR")
    assert any("typed packaging" in m for m in levels(findings, "OK"))


def test_maturin_manifest_is_exempt(tmp_path):
    # An extension module's typing story is its own; the marker is not demanded.
    repo = make_repo(tmp_path)
    write_package(repo, backend="maturin", marker=False, classifiers=())
    findings = crb.audit(repo)
    assert not typed_packaging_errors(findings)
    assert not any("typed packaging" in m for m in levels(findings, "OK"))


def test_package_false_workspace_root_is_exempt(tmp_path):
    # `[tool.uv] package = false` on a manifest that still names a backend: the
    # flag, not the backend, decides — nothing installs a workspace root.
    repo = make_repo(tmp_path)
    write_package(repo, marker=False, classifiers=(), package=False, project_dir=".")
    assert not typed_packaging_errors(crb.audit(repo))


def test_private_do_not_upload_manifest_is_exempt(tmp_path):
    repo = make_repo(tmp_path)
    write_package(repo, marker=False, classifiers=("Private :: Do Not Upload",))
    assert not typed_packaging_errors(crb.audit(repo))


def test_manifest_without_build_system_is_exempt(tmp_path):
    # A pyproject.toml that only carries tool config (the coverage fixture's
    # shape) builds nothing, so there is no wheel to hold typed.
    repo = make_repo(tmp_path)
    write_package(repo, backend=None, marker=False, classifiers=())
    assert not typed_packaging_errors(crb.audit(repo))


def test_repo_without_pyproject_is_untouched(tmp_path):
    # The conformant fixture writes no manifest at all (a non-Python repo).
    repo = make_repo(tmp_path)
    assert crb.iter_pyproject_manifests(repo) == []
    findings = crb.audit(repo)
    assert not typed_packaging_errors(findings)
    assert not any("typed packaging" in m for m in levels(findings, "OK"))


def test_manifests_under_vendored_and_build_trees_are_not_discovered(tmp_path):
    repo = make_repo(tmp_path)
    for excluded in (".git", ".venv", "node_modules", "dist", "build", "target"):
        write_package(
            repo,
            marker=False,
            classifiers=(),
            project_dir=f"{excluded}/vendored",
        )
    assert not typed_packaging_errors(crb.audit(repo))


def test_marker_under_an_excluded_tree_does_not_satisfy_the_manifest(tmp_path):
    # The manifest itself qualifies; the only py.typed beside an __init__.py sits
    # under directories the wheel never ships from, so the finding stands.
    repo = make_repo(tmp_path)
    manifest = write_package(repo, marker=False)
    for excluded in (".venv", "node_modules", "dist", "build", "target", "tests"):
        stray = manifest.parent / excluded / "stray"
        stray.mkdir(parents=True)
        (stray / "__init__.py").write_text("", encoding="utf-8")
        (stray / "py.typed").write_text("", encoding="utf-8")
    errors = typed_packaging_errors(crb.audit(repo))
    assert len(errors) == 1
    assert "py.typed" in errors[0].message


def test_marker_without_an_init_beside_it_does_not_count(tmp_path):
    # A py.typed dropped at the project root, outside any package, ships in no
    # wheel: the marker only counts where an __init__.py makes it a package.
    repo = make_repo(tmp_path)
    manifest = write_package(repo, marker=False)
    (manifest.parent / "py.typed").write_text("", encoding="utf-8")
    errors = typed_packaging_errors(crb.audit(repo))
    assert len(errors) == 1
    assert "py.typed" in errors[0].message


def test_each_qualifying_manifest_is_reported_on_its_own(tmp_path):
    repo = make_repo(tmp_path)
    write_package(repo, marker=False, project_dir="packages/a", package_dir="a")
    write_package(repo, project_dir="packages/b", package_dir="b")
    errors = typed_packaging_errors(crb.audit(repo))
    assert [e.message.split(" ")[0] for e in errors] == ["packages/a/pyproject.toml"]


def test_one_marker_satisfies_a_manifest_shipping_several_packages(tmp_path):
    # The audit is presence-only by contract: one py.typed anywhere under the
    # manifest's directory passes it, even where the wheel would ship a second
    # package without one. Holding every shipped package to the marker is the
    # wheel-level check in the repo's own gate, which reads the built artifact
    # this audit never produces — so this pins the boundary rather than the gap.
    repo = make_repo(tmp_path)
    manifest = write_package(repo)
    bare = manifest.parent / "demo_extras"
    bare.mkdir()
    (bare / "__init__.py").write_text("", encoding="utf-8")
    findings = crb.audit(repo)
    assert not typed_packaging_errors(findings)
    assert any("typed packaging: 1 publishing" in m for m in levels(findings, "OK"))


def test_manifest_outside_what_the_invariant_classifies_never_fires(tmp_path):
    # The invariant fires on a parseable manifest whose string build-backend is
    # one of the six, and reports nothing else: a manifest that is not TOML, or
    # whose backend is not a string, names no backend the check holds. Neither
    # fires, neither stops the audit, and the manifest beside them is still
    # reported on its own terms.
    repo = make_repo(tmp_path)
    broken = repo / "packages" / "broken"
    broken.mkdir(parents=True)
    (broken / "pyproject.toml").write_text(
        '[build-system\nbuild-backend = "hatchling.build"\n', encoding="utf-8"
    )
    odd = write_package(
        repo, marker=False, project_dir="packages/odd", package_dir="odd"
    )
    odd.write_text(
        odd.read_text(encoding="utf-8").replace(
            'build-backend = "hatchling.build"', "build-backend = 1"
        ),
        encoding="utf-8",
    )
    write_package(repo, marker=False, project_dir="packages/a", package_dir="a")
    assert crb.parse_pyproject(broken / "pyproject.toml") is None
    assert crb.parse_pyproject(odd).backend is None
    errors = typed_packaging_errors(crb.audit(repo))
    assert [e.message.split(" ")[0] for e in errors] == ["packages/a/pyproject.toml"]


def _typed_packaging_statement(text: str, start: str, end: str) -> str:
    """The passage of ``text`` from ``start`` up to the next ``end`` (or the end of
    the text), unwrapped onto one line so wrapping cannot split a literal."""
    passage = text[text.index(start) :]
    stop = passage.find(end)
    return " ".join((passage if stop == -1 else passage[:stop]).split())


def test_backend_set_and_literals_match_the_reference_invariant():
    # The invariant is stated once, in references/languages/python.md; the
    # checker's constants derive from it, and its Verification checklist and the
    # script's inventory of checks restate it in their own registers. This is
    # the drift gate holding all of them to the one statement: a backend or
    # exemption added to or dropped from any copy fails here until they agree.
    # A structural assertion, deliberately: which backends the set names is
    # settled by reading the file, and the behavior the set drives — a manifest
    # naming one of them firing — is proven by the audit tests above over real
    # manifests; running the script once per backend would prove that no better.
    reference = (SKILL_DIR / "references" / "languages" / "python.md").read_text(
        encoding="utf-8"
    )
    bullet = _typed_packaging_statement(reference, "**Typed packaging.**", "\n- **")
    checklist = _typed_packaging_statement(
        reference, "- [ ] **Typed packaging.**", "\n- [ ]"
    )
    inventory = _typed_packaging_statement(
        crb.__doc__, "* Typed packaging (Python)", "\n  * "
    )
    for statement in (bullet, inventory):
        backend_list = re.search(r"build backend \(([^)]*)\)", statement)
        assert backend_list, statement
        documented = set(re.findall(r"`([^`]+)`", backend_list.group(1)))
        assert documented == set(crb.TYPED_PACKAGING_BACKENDS), statement
    for statement in (bullet, checklist, inventory):
        for literal in (
            crb.TYPED_MARKER,
            crb.TYPED_CLASSIFIER,
            crb.PRIVATE_CLASSIFIER,
            "`[tool.uv] package = false`",
            "no `[build-system]`",
            "maturin",
            "`[tool.poetry].classifiers`",
            "valid distribution name",
            "`test`/`tests` directory",
            "git",
        ):
            assert literal in statement, (literal, statement)


# llmlint: ignore[comments_earn_their_place] same boundary as the typed-packaging banner above: this module groups its tests behind section banners, and without this one the cargo build-configuration tests read as part of the typed-packaging section.
# --- cargo build configuration (Rust) ---------------------------------------


def test_rust_repo_carrying_the_cargo_build_config_passes(tmp_path):
    repo = make_repo(tmp_path)
    write_cargo_repo(repo)
    findings = crb.audit(repo)
    assert not crb.has_errors(findings), levels(findings, "ERROR")
    assert [f.level for f in cargo_build_config_findings(findings)] == ["OK"]
    assert "profile.dev.debug = 1" in cargo_build_config_findings(findings)[0].message


def test_extra_tables_beside_the_two_keys_still_pass(tmp_path):
    # A real config carries more than the contract: other `[build]` keys, other
    # tables, other profiles. Only the two keys are held, and `release` keeping
    # full debuginfo is exactly the "release is untouched" the contract states.
    repo = make_repo(tmp_path)
    write_cargo_repo(
        repo,
        config=(
            '[build]\njobs = 4\ntarget-dir = "target"\n\n'
            "[net]\ngit-fetch-with-cli = true\n\n"
            "[profile.dev]\nopt-level = 1\ndebug = 1\n\n"
            "[profile.release]\ndebug = 2\n"
        ),
    )
    findings = crb.audit(repo)
    assert not crb.has_errors(findings), levels(findings, "ERROR")


def test_rust_repo_without_the_cargo_config_is_error_naming_the_file(tmp_path):
    repo = make_repo(tmp_path)
    write_cargo_repo(repo, config=None)
    errors = [
        f for f in cargo_build_config_findings(crb.audit(repo)) if f.level == "ERROR"
    ]
    assert len(errors) == 1
    assert errors[0].message.startswith(".cargo/config.toml missing")
    assert 'build.target-dir = "target", profile.dev.debug = 1' in errors[0].message
    assert "create .cargo/config.toml at the repo root" in errors[0].fix


def test_nested_crate_alone_still_owes_the_root_config(tmp_path):
    # A polyglot repo whose only manifest sits under a subdirectory is still a
    # Rust repo, and the config it owes is the root one — the file cargo reads
    # from every working directory inside the clone.
    repo = make_repo(tmp_path)
    crate = repo / "services" / "worker"
    crate.mkdir(parents=True)
    (crate / "Cargo.toml").write_text('[package]\nname = "worker"\n', encoding="utf-8")
    errors = [
        f for f in cargo_build_config_findings(crb.audit(repo)) if f.level == "ERROR"
    ]
    assert [e.message.split(" ")[0] for e in errors] == [".cargo/config.toml"]


def test_debug_2_is_error_naming_the_key_and_expected_value(tmp_path):
    repo = make_repo(tmp_path)
    write_cargo_repo(
        repo, config='[build]\ntarget-dir = "target"\n\n[profile.dev]\ndebug = 2\n'
    )
    errors = [
        f for f in cargo_build_config_findings(crb.audit(repo)) if f.level == "ERROR"
    ]
    assert len(errors) == 1
    assert errors[0].message == (
        ".cargo/config.toml: cargo build configuration `profile.dev.debug` is 2, expected 1"
    )
    assert errors[0].fix.startswith(
        "set `debug = 1` under [profile.dev] in .cargo/config.toml"
    )


def test_debug_true_is_error_even_though_true_equals_1_in_python(tmp_path):
    # `debug = true` is cargo's level 2 — full debuginfo, the thing the contract
    # turns off — and `True == 1` in Python, so the check has to compare the
    # type, not just the value.
    repo = make_repo(tmp_path)
    write_cargo_repo(
        repo, config='[build]\ntarget-dir = "target"\n\n[profile.dev]\ndebug = true\n'
    )
    errors = [
        f for f in cargo_build_config_findings(crb.audit(repo)) if f.level == "ERROR"
    ]
    assert len(errors) == 1
    assert "`profile.dev.debug` is true, expected 1" in errors[0].message


def test_debug_string_1_is_error(tmp_path):
    repo = make_repo(tmp_path)
    write_cargo_repo(
        repo, config='[build]\ntarget-dir = "target"\n\n[profile.dev]\ndebug = "1"\n'
    )
    errors = [
        f for f in cargo_build_config_findings(crb.audit(repo)) if f.level == "ERROR"
    ]
    assert len(errors) == 1
    assert '`profile.dev.debug` is "1", expected 1' in errors[0].message


def test_target_dir_elsewhere_is_error_naming_the_key(tmp_path):
    # A target directory outside the clone is the shared-across-worktrees shape
    # the contract exists to forbid.
    repo = make_repo(tmp_path)
    write_cargo_repo(
        repo,
        config='[build]\ntarget-dir = "/var/cache/shared-target"\n\n[profile.dev]\ndebug = 1\n',
    )
    errors = [
        f for f in cargo_build_config_findings(crb.audit(repo)) if f.level == "ERROR"
    ]
    assert len(errors) == 1
    assert errors[0].message == (
        ".cargo/config.toml: cargo build configuration `build.target-dir` is "
        '"/var/cache/shared-target", expected "target"'
    )
    assert errors[0].fix.startswith(
        'set `target-dir = "target"` under [build] in .cargo/config.toml'
    )


def test_each_missing_key_is_its_own_finding(tmp_path):
    # A config that exists but carries neither key — the shape of a repo that had
    # a `.cargo/config.toml` for another reason before the contract — names each
    # key on its own, as unset rather than as some value.
    repo = make_repo(tmp_path)
    write_cargo_repo(repo, config="[net]\ngit-fetch-with-cli = true\n")
    errors = [
        f for f in cargo_build_config_findings(crb.audit(repo)) if f.level == "ERROR"
    ]
    assert [e.message for e in errors] == [
        ".cargo/config.toml: cargo build configuration `build.target-dir` is unset, "
        'expected "target"',
        ".cargo/config.toml: cargo build configuration `profile.dev.debug` is unset, "
        "expected 1",
    ]


def test_unparseable_cargo_config_is_error(tmp_path):
    # A file cargo itself cannot read carries neither key; unlike a broken
    # pyproject (which names no backend and so is outside that invariant), the
    # config is owed here, so it fails rather than falling silent.
    repo = make_repo(tmp_path)
    write_cargo_repo(repo, config="[build\n")
    errors = [
        f for f in cargo_build_config_findings(crb.audit(repo)) if f.level == "ERROR"
    ]
    assert len(errors) == 1
    assert errors[0].message.startswith(".cargo/config.toml does not parse as TOML")
    assert 'build.target-dir = "target", profile.dev.debug = 1' in errors[0].message


def test_non_scalar_debug_value_is_quoted_by_repr(tmp_path):
    # A TOML value with no JSON spelling (a date) still has to be quoted back in
    # the finding, so the reader sees what the file holds rather than a crash.
    repo = make_repo(tmp_path)
    write_cargo_repo(
        repo,
        config='[build]\ntarget-dir = "target"\n\n[profile.dev]\ndebug = 1979-05-27\n',
    )
    errors = [
        f for f in cargo_build_config_findings(crb.audit(repo)) if f.level == "ERROR"
    ]
    assert len(errors) == 1
    assert (
        "`profile.dev.debug` is datetime.date(1979, 5, 27), expected 1"
        in errors[0].message
    )


def test_non_utf8_cargo_config_is_error(tmp_path):
    repo = make_repo(tmp_path)
    write_cargo_repo(repo)
    (repo / ".cargo" / "config.toml").write_bytes(b"[build]\ntarget-dir = \xff\xfe\n")
    errors = [
        f for f in cargo_build_config_findings(crb.audit(repo)) if f.level == "ERROR"
    ]
    assert len(errors) == 1
    assert errors[0].message.startswith(".cargo/config.toml does not parse as TOML")


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a mode-000 file")
def test_unreadable_cargo_config_is_error(tmp_path):
    repo = make_repo(tmp_path)
    write_cargo_repo(repo)
    config = repo / ".cargo" / "config.toml"
    config.chmod(0)
    try:
        errors = [
            f
            for f in cargo_build_config_findings(crb.audit(repo))
            if f.level == "ERROR"
        ]
    finally:
        config.chmod(0o644)
    assert len(errors) == 1
    assert errors[0].message.startswith(".cargo/config.toml does not parse as TOML")
    assert "Permission denied" in errors[0].message


def test_repo_without_a_cargo_manifest_is_not_asked_for_the_config(tmp_path):
    repo = make_repo(tmp_path)
    write_package(repo)
    findings = crb.audit(repo)
    assert not crb.has_errors(findings), levels(findings, "ERROR")
    assert cargo_build_config_findings(findings) == []


def test_manifest_only_under_a_vendored_tree_still_owes_the_config(tmp_path):
    # The contract holds a repository holding *any* Cargo.toml: a crate vendored
    # under node_modules/ is one cargo can build from inside the clone, so the
    # root config is owed even when it is the only manifest.
    repo = make_repo(tmp_path)
    vendored = repo / "node_modules" / "some-addon"
    vendored.mkdir(parents=True)
    (vendored / "Cargo.toml").write_text('[package]\nname = "v"\n', encoding="utf-8")
    errors = [
        f for f in cargo_build_config_findings(crb.audit(repo)) if f.level == "ERROR"
    ]
    assert [e.message.split(" ")[0] for e in errors] == [".cargo/config.toml"]
    assert errors[0].message.startswith(".cargo/config.toml missing")


def test_manifest_only_under_the_target_tree_still_owes_the_config(tmp_path):
    # Same for a manifest cargo itself unpacked under target/ (`cargo package`):
    # it is a Cargo.toml in the repository, and the check does not second-guess
    # where it sits.
    repo = make_repo(tmp_path)
    unpacked = repo / "target" / "package" / "demo-0.1.0"
    unpacked.mkdir(parents=True)
    (unpacked / "Cargo.toml").write_text('[package]\nname = "demo"\n', encoding="utf-8")
    errors = [
        f for f in cargo_build_config_findings(crb.audit(repo)) if f.level == "ERROR"
    ]
    assert [e.message.split(" ")[0] for e in errors] == [".cargo/config.toml"]
    (repo / ".cargo").mkdir()
    (repo / ".cargo" / "config.toml").write_text(
        CONFORMANT_CARGO_CONFIG, encoding="utf-8"
    )
    findings = crb.audit(repo)
    assert not crb.has_errors(findings), levels(findings, "ERROR")
    assert [f.level for f in cargo_build_config_findings(findings)] == ["OK"]


def test_manifest_under_the_git_object_store_does_not_count(tmp_path):
    # `.git/` is the one tree skipped: nothing under it is a manifest of the
    # working tree, so a stray file there cannot make a non-Rust repo owe the config.
    repo = make_repo(tmp_path)
    stray = repo / ".git" / "some-worktree-junk"
    stray.mkdir(parents=True)
    (stray / "Cargo.toml").write_text('[package]\nname = "x"\n', encoding="utf-8")
    assert cargo_build_config_findings(crb.audit(repo)) == []


class BuildoutRule(NamedTuple):
    """The parts of a buildout rule a drift test reads: its judge text and targets."""

    description: str
    include: tuple[str, ...]


def _buildout_rule(fragment: str, name: str) -> BuildoutRule:
    """The ``name`` rule of a buildout fragment: its description text and ``files``.

    Stdlib-only, like everything here, so it slices the YAML rather than parsing
    it: a rule runs from its ``- name:`` line to the next, its description is the
    block scalar under ``description: |``, and its include list is the quoted
    entries under ``include:``. Enough to hold the judge's words to the contract.
    """
    text = (SKILL_DIR / "assets" / "llmlint" / "buildout" / fragment).read_text(
        encoding="utf-8"
    )
    blocks = re.split(r"(?m)^  - name: ", text)[1:]
    block = next(b for b in blocks if b.startswith(name + "\n"))
    description = re.search(r"description: \|\n((?:      .*\n)+)", block)
    include = re.search(r"include:\n((?:        - .*\n)+)", block)
    assert description and include, block
    return BuildoutRule(
        description=description.group(1),
        include=tuple(re.findall(r'- "([^"]+)"', include.group(1))),
    )


def test_cargo_build_config_literals_match_the_reference_contract():
    # The contract is stated once, in references/languages/rust.md; the checker's
    # constants derive from it and the reference's Verification item, its file
    # text and the script's inventory restate it. This holds every copy to the
    # one statement: the file text the reference has an agent write parses to
    # exactly the values the checker holds, and each restatement names them.
    reference = (SKILL_DIR / "references" / "languages" / "rust.md").read_text(
        encoding="utf-8"
    )
    bullet = _typed_packaging_statement(
        reference, "**Cargo build configuration.**", "\n- **"
    )
    checklist = _typed_packaging_statement(
        reference, "- [ ] **Cargo build configuration.**", "\n- [ ]"
    )
    inventory = _typed_packaging_statement(
        crb.__doc__, "* Cargo build configuration (Rust)", "\n  * "
    )
    fenced = re.search(r"```toml\n(.*?)```", reference, re.DOTALL)
    assert fenced, "rust.md carries the exact .cargo/config.toml text"
    file_text = "\n".join(line.strip() for line in fenced.group(1).splitlines())
    assert file_text.strip() + "\n" == CONFORMANT_CARGO_CONFIG
    parsed = crb.tomllib.loads(file_text)
    rule = _buildout_rule("languages/rust.llmlint.yml", "dev_profile_and_target_dir")
    assert rule.include == (crb.CARGO_CONFIG, f"**/{crb.CARGO_MANIFEST}")
    judge = " ".join(rule.description.split())
    for key in crb.CARGO_BUILD_KEYS:
        value = crb._table(parsed, *key.table)[key.name]
        assert type(value) is type(key.expected) and value == key.expected, key
        for statement in (bullet, checklist, inventory):
            assert f"`{key.dotted} = {crb._render_value(key.expected)}`" in statement, (
                key,
                statement,
            )
        # The judge's words spell the key with its table header rather than dotted.
        assert (
            f"[{'.'.join(key.table)}] {key.name} = {crb._render_value(key.expected)}"
            in judge
        )
    for statement in (bullet, checklist, inventory, judge):
        assert f"`{crb.CARGO_CONFIG}`" in statement, statement
        assert "worktree" in statement and "release" in statement, statement


# --- composition -----------------------------------------------------------


def test_missing_composition_section_is_error(tmp_path):
    # AGENTS.md exists but never records how the repo was composed.
    findings = crb.audit(make_repo(tmp_path, composition=False))
    assert crb.has_errors(findings)
    assert any("composed" in m for m in levels(findings, "ERROR"))


def test_placeholder_composition_section_is_error(tmp_path):
    # The section was copied from the template but never filled in.
    agents = (
        "# AGENTS\n\n## Stack and composition\n\n"
        "- Product shape: <cli / web-app / library>\n"
    )
    findings = crb.audit(make_repo(tmp_path, composition=agents))
    assert crb.has_errors(findings)
    assert any("placeholder" in m for m in levels(findings, "ERROR"))


def test_empty_composition_section_is_error(tmp_path):
    # A heading with no body beneath it does not record anything.
    agents = "# AGENTS\n\n## Stack and composition\n\n## Next thing\n\nbody\n"
    findings = crb.audit(make_repo(tmp_path, composition=agents))
    assert crb.has_errors(findings)
    assert any("empty" in m for m in levels(findings, "ERROR"))


def test_composition_satisfied_by_stack_heading(tmp_path):
    # Any filled heading naming the stack/composition counts; "## Tech stack" too.
    agents = "# AGENTS\n\n## Tech stack\n\nA Rust CLI: shapes/cli.md + languages/rust.md + ci.md.\n"
    findings = crb.audit(make_repo(tmp_path, composition=agents))
    assert not any(
        "composed" in m or "composition" in m for m in levels(findings, "ERROR")
    )


def test_every_error_carries_a_suggested_fix(tmp_path):
    # A repo that fails every invariant: each ERROR must include an actionable fix.
    repo = make_repo(
        tmp_path,
        agents=False,
        claude=None,
        settings=False,
        justfile=None,
        ci=False,
        notignored=False,
        pr_template=False,
        llmlint=False,
    )
    errors = [f for f in crb.audit(repo) if f.level == "ERROR"]
    assert errors
    assert all(f.fix for f in errors)


# llmlint: ignore[comments_earn_their_place] this module groups its tests behind section banners (`# --- helpers ---`, `# --- audit ---`, `# --- llmlint (LLM-judge tier) ---`); without this one the notignored tests read as part of the llmlint section below, so it names a boundary rather than decorating one.
# --- notignored (the suppressions review comment) ---------------------------


def test_conformant_repo_has_notignored_ok(tmp_path):
    findings = crb.audit(make_repo(tmp_path))
    assert any("suppressions review comment" in m for m in levels(findings, "OK")), (
        levels(findings, "ERROR")
    )


def test_the_shipped_template_satisfies_the_notignored_invariant(tmp_path):
    # The asset the skill actually drops into a produced repo, checked by the
    # invariant it exists to satisfy — so the template and the checker cannot drift.
    template = (SKILL_DIR / "assets" / "notignored.yml.template").read_text(
        encoding="utf-8"
    )
    findings = crb.check_notignored(make_repo(tmp_path, notignored=template))
    assert not [f for f in findings if f.level == "ERROR"], findings


def test_missing_notignored_workflow_is_error(tmp_path):
    # CI runs the gate, but no workflow posts the suppressions a PR adds.
    findings = crb.audit(make_repo(tmp_path, notignored=False))
    assert crb.has_errors(findings)
    assert any("notignored" in m for m in levels(findings, "ERROR"))


def test_notignored_without_a_pull_request_trigger_is_error(tmp_path):
    # The comment lives on a pull request, so a push-only workflow runs where
    # there is nothing to comment on — green, and permanently silent.
    push_only = NOTIGNORED_WORKFLOW.replace(
        "on:\n  pull_request:\n", "on:\n  push:\n    branches: [main]\n"
    )
    findings = crb.audit(make_repo(tmp_path, notignored=push_only))
    assert crb.has_errors(findings)
    assert any("`pull_request` trigger" in m for m in levels(findings, "ERROR"))


def test_notignored_trigger_survives_a_types_filter_and_the_inline_form(tmp_path):
    # Every YAML shape of the trigger counts: the block form with a `types:`
    # filter, the inline list, the bare scalar, and the quoted `on` key GitHub
    # accepts because YAML 1.1 reads a bare `on` as the boolean true.
    workflows = {
        "filtered": NOTIGNORED_WORKFLOW.replace(
            "  pull_request:\n", "  pull_request:\n    types: [opened, synchronize]\n"
        ),
        "inline-list": NOTIGNORED_WORKFLOW.replace(
            "on:\n  pull_request:\n", "on: [pull_request]\n"
        ),
        "scalar": NOTIGNORED_WORKFLOW.replace(
            "on:\n  pull_request:\n", "on: pull_request\n"
        ),
        "quoted-key": NOTIGNORED_WORKFLOW.replace("on:\n", '"on":\n'),
        # YAML 1.1 reads a bare `on` as the boolean true, so a workflow written
        # (or round-tripped by a formatter) with `true:` is still valid to GitHub.
        "boolean-key": NOTIGNORED_WORKFLOW.replace("on:\n", "true:\n"),
        "sibling-triggers": NOTIGNORED_WORKFLOW.replace(
            "on:\n  pull_request:\n",
            "on:\n  push:\n    branches: [main]\n  pull_request:\n",
        ),
    }
    for name, workflow in workflows.items():
        repo = tmp_path / name
        repo.mkdir()
        findings = crb.audit(make_repo(repo, notignored=workflow))
        assert not crb.has_errors(findings), (name, levels(findings, "ERROR"))


def test_a_pull_request_key_outside_the_on_block_is_not_a_trigger(tmp_path):
    # The check is scoped to the top-level `on:` block, so neither the fork
    # guard's `github.event.pull_request...` expression (kept here) nor a step
    # input spelled `pull_request` stands in for the trigger the workflow lacks.
    impostor = NOTIGNORED_WORKFLOW.replace(
        "on:\n  pull_request:\n", "on:\n  workflow_dispatch:\n"
    ).replace(
        "      - uses: nickderobertis/notignored@v0\n",
        "      - uses: nickderobertis/notignored@v0\n"
        "        with:\n          pull_request: true\n",
    )
    findings = crb.audit(make_repo(tmp_path, notignored=impostor))
    assert crb.has_errors(findings)
    assert any("`pull_request` trigger" in m for m in levels(findings, "ERROR"))


def test_pull_request_target_alone_is_not_the_pull_request_trigger(tmp_path):
    # A different, far riskier trigger: it must not satisfy the invariant by
    # prefix match.
    retargeted = NOTIGNORED_WORKFLOW.replace(
        "  pull_request:\n", "  pull_request_target:\n"
    )
    findings = crb.audit(make_repo(tmp_path, notignored=retargeted))
    assert crb.has_errors(findings)
    assert any("`pull_request` trigger" in m for m in levels(findings, "ERROR"))


def test_notignored_without_comment_permission_is_error(tmp_path):
    # The default read-only token cannot upsert the comment: the run goes green
    # having posted nothing.
    read_only = NOTIGNORED_WORKFLOW.replace("  pull-requests: write\n", "")
    findings = crb.audit(make_repo(tmp_path, notignored=read_only))
    assert crb.has_errors(findings)
    assert any("pull-requests: write" in m for m in levels(findings, "ERROR"))


def test_notignored_with_shallow_checkout_is_error(tmp_path):
    # Without full history there is no base branch to diff against, so the comment
    # reports nothing — invisible in a green run, which is why it is checked.
    shallow = NOTIGNORED_WORKFLOW.replace(
        "        with:\n          fetch-depth: 0\n", ""
    )
    findings = crb.audit(make_repo(tmp_path, notignored=shallow))
    assert crb.has_errors(findings)
    assert any("shallowly" in m for m in levels(findings, "ERROR"))


def test_notignored_without_fork_guard_is_error(tmp_path):
    # No guard means a fork PR fails on a token the contributor cannot fix — and
    # the guard is what justifies leaving the workflow out of the required set.
    unguarded = NOTIGNORED_WORKFLOW.replace(
        "    if: github.event.pull_request.head.repo.full_name == github.repository\n",
        "",
    )
    findings = crb.audit(make_repo(tmp_path, notignored=unguarded))
    assert crb.has_errors(findings)
    assert any("fork-PR skip guard" in m for m in levels(findings, "ERROR"))


def test_notignored_accepts_the_fork_guard_written_the_other_way_round(tmp_path):
    # The comparison reads equally well from either side, and a repo that wrote it
    # `github.repository == ...` has the same guard, not a missing one.
    reversed_guard = NOTIGNORED_WORKFLOW.replace(
        "    if: github.event.pull_request.head.repo.full_name == github.repository\n",
        "    if: github.repository == github.event.pull_request.head.repo.full_name\n",
    )
    findings = crb.audit(make_repo(tmp_path, notignored=reversed_guard))
    assert not crb.has_errors(findings), levels(findings, "ERROR")


def test_notignored_accepts_an_exact_version_pin(tmp_path):
    # The skill templates the floating `@v0` major tag, but a repo that pins an
    # exact release for reproducibility is still wired correctly.
    pinned = NOTIGNORED_WORKFLOW.replace("notignored@v0", "notignored@v0.1.11")
    findings = crb.audit(make_repo(tmp_path, notignored=pinned))
    assert not crb.has_errors(findings), levels(findings, "ERROR")


def test_notignored_in_a_combined_workflow_is_accepted(tmp_path):
    # The asset ships a standalone workflow, but the invariant is that *some*
    # workflow runs the action correctly — a repo folding it into ci.yml passes.
    combined = GATE_WORKFLOW + NOTIGNORED_WORKFLOW
    findings = crb.audit(make_repo(tmp_path, ci=combined, notignored=False))
    assert not crb.has_errors(findings), levels(findings, "ERROR")


# --- llmlint (LLM-judge tier) ----------------------------------------------


def test_conformant_repo_has_llmlint_ok(tmp_path):
    findings = crb.audit(make_repo(tmp_path))
    assert any("llmlint tier configured" in m for m in levels(findings, "OK")), levels(
        findings, "ERROR"
    )


def test_missing_llmlint_config_is_error(tmp_path):
    findings = crb.audit(make_repo(tmp_path, llmlint=False))
    assert crb.has_errors(findings)
    assert any("llmlint.yml" in m for m in levels(findings, "ERROR"))


def test_llmlint_config_without_plugins_is_error(tmp_path):
    # A present config that declares no plugins is not the composed tier.
    findings = crb.audit(make_repo(tmp_path, llmlint="version: 1\nrules: []\n"))
    assert crb.has_errors(findings)
    assert any("no plugins" in m for m in levels(findings, "ERROR"))


def test_llmlint_inline_empty_plugins_is_error(tmp_path):
    findings = crb.audit(make_repo(tmp_path, llmlint="version: 1\nplugins: []\n"))
    assert crb.has_errors(findings)
    assert any("no plugins" in m for m in levels(findings, "ERROR"))


def test_missing_oneharness_config_is_error(tmp_path):
    # The pinless llmlint.yml needs oneharness.toml to select a harness.
    findings = crb.audit(make_repo(tmp_path, oneharness=False))
    assert crb.has_errors(findings)
    assert any("oneharness.toml" in m for m in levels(findings, "ERROR"))


def test_oneharness_not_fallback_mode_is_error(tmp_path):
    # A parallel-mode (or hand-rolled single-harness) config isn't the fallback the
    # composer emits — a Claude Code session couldn't fall through to claude-code.
    parallel = 'harnesses = ["codex", "claude-code"]\n'
    findings = crb.audit(make_repo(tmp_path, oneharness=parallel))
    assert crb.has_errors(findings)
    assert any("fallback mode" in m for m in levels(findings, "ERROR"))


def test_oneharness_single_harness_fallback_is_error(tmp_path):
    # Fallback mode with only one harness has nothing to fall through to.
    solo = 'run_mode = "fallback"\nharnesses = ["claude-code"]\n'
    findings = crb.audit(make_repo(tmp_path, oneharness=solo))
    assert crb.has_errors(findings)
    assert any("only one harness" in m for m in levels(findings, "ERROR"))


def test_oneharness_fallback_without_claude_code_is_error(tmp_path):
    # A two-harness fallback that omits claude-code breaks the Claude Code session
    # path: with codex absent and no claude-code target, the tier can't run there.
    no_cc = 'run_mode = "fallback"\nharnesses = ["codex", "goose"]\n'
    findings = crb.audit(make_repo(tmp_path, oneharness=no_cc))
    assert crb.has_errors(findings)
    assert any("no `claude-code`" in m for m in levels(findings, "ERROR"))


def test_missing_llmlint_recipe_is_error(tmp_path):
    no_recipe = FULL_JUSTFILE.replace("\nlint-llm:\n    @echo lint-llm\n", "\n")
    findings = crb.audit(make_repo(tmp_path, justfile=no_recipe))
    assert crb.has_errors(findings)
    assert any("`lint-llm` recipe" in m for m in levels(findings, "ERROR"))


def test_ci_without_llmlint_reference_is_error(tmp_path):
    # CI runs the gate but never the llmlint tier — the blocking PR check is absent.
    gate_only = "name: ci\njobs:\n  check:\n    steps:\n      - run: just check\n"
    findings = crb.audit(make_repo(tmp_path, ci=gate_only))
    assert crb.has_errors(findings)
    assert any("llmlint" in m and "CI" in m for m in levels(findings, "ERROR")), levels(
        findings, "ERROR"
    )


def test_missing_lint_llm_diff_recipe_is_error(tmp_path):
    # The blocking PR check runs the diff-scoped recipe; `lint-llm` alone is not it.
    no_diff = FULL_JUSTFILE.replace("\nlint-llm-diff:\n    @echo lint-llm-diff\n", "\n")
    findings = crb.audit(make_repo(tmp_path, justfile=no_diff))
    assert crb.has_errors(findings)
    assert any("lint-llm-diff" in m for m in levels(findings, "ERROR"))


def test_missing_lint_llm_validate_recipe_is_error(tmp_path):
    # The deterministic model-free gate has its own recipe; `lint-llm-diff` is not it.
    no_validate = FULL_JUSTFILE.replace(
        "\nlint-llm-validate:\n    @echo lint-llm-validate\n", "\n"
    )
    findings = crb.audit(make_repo(tmp_path, justfile=no_validate))
    assert crb.has_errors(findings)
    assert any("lint-llm-validate" in m for m in levels(findings, "ERROR"))


def test_missing_setup_llmlint_script_is_error(tmp_path):
    # The tier config/recipes/CI are all present, but install is not automated.
    repo = make_repo(tmp_path)
    (repo / "scripts" / "setup-llmlint.sh").unlink()
    findings = crb.audit(repo)
    assert crb.has_errors(findings)
    assert any("setup-llmlint.sh" in m for m in levels(findings, "ERROR"))


def test_setup_llmlint_not_wired_into_sessionstart_is_error(tmp_path):
    # The setup script exists but no SessionStart hook runs it — not automated.
    findings = crb.audit(make_repo(tmp_path, settings='{"permissions": {"allow": []}}'))
    assert crb.has_errors(findings)
    assert any("SessionStart" in m for m in levels(findings, "ERROR"))


# --- session-setup provisioner ---------------------------------------------

# A .claude/settings.json whose SessionStart hook runs the session provisioner
# (session-setup.sh), the recommended layout that hands off to setup-llmlint.sh.
SESSION_SETUP_SETTINGS = (
    '{"hooks": {"SessionStart": [{"matcher": "startup|resume", "hooks": '
    '[{"type": "command", "command": "bash scripts/session-setup.sh"}]}]}, '
    '"permissions": {"allow": []}}'
)
# A session-setup.sh that provisions `just` (via the rust-just PyPI package).
SESSION_SETUP_SCRIPT = (
    "#!/usr/bin/env bash\n# provision just for the session\n"
    'uv tool install --upgrade "rust-just>=1.51.0"\n'
)
# A session-setup.sh that never installs `just` — misconfigured.
SESSION_SETUP_SCRIPT_NO_JUST = "#!/usr/bin/env bash\necho hello\n"


def add_session_setup(repo, body=SESSION_SETUP_SCRIPT):
    scripts = repo / "scripts"
    scripts.mkdir(exist_ok=True)
    (scripts / "session-setup.sh").write_text(body, encoding="utf-8")
    return repo


def test_session_setup_wired_and_provisions_just_is_ok(tmp_path):
    repo = add_session_setup(make_repo(tmp_path, settings=SESSION_SETUP_SETTINGS))
    findings = crb.check_session_setup(repo)
    assert any("session-setup.sh provisions" in m for m in levels(findings, "OK"))
    assert not levels(findings, "ERROR")


def test_sessionstart_via_session_setup_satisfies_llmlint_wiring(tmp_path):
    # The hook runs session-setup.sh (which hands off to setup-llmlint.sh); the
    # llmlint tier's automated-install assertion is still satisfied.
    repo = add_session_setup(make_repo(tmp_path, settings=SESSION_SETUP_SETTINGS))
    findings = crb.audit(repo)
    assert not any(
        "llmlint setup is not wired" in m for m in levels(findings, "ERROR")
    ), levels(findings, "ERROR")


def test_session_setup_without_just_provisioning_is_error(tmp_path):
    repo = add_session_setup(
        make_repo(tmp_path, settings=SESSION_SETUP_SETTINGS),
        body=SESSION_SETUP_SCRIPT_NO_JUST,
    )
    findings = crb.check_session_setup(repo)
    assert any("does not provision `just`" in m for m in levels(findings, "ERROR"))


def test_session_setup_wired_but_missing_script_is_error(tmp_path):
    # The hook points at session-setup.sh but the script isn't there.
    repo = make_repo(tmp_path, settings=SESSION_SETUP_SETTINGS)
    findings = crb.check_session_setup(repo)
    assert any("script is missing" in m for m in levels(findings, "ERROR"))


def test_session_setup_present_but_not_wired_is_error(tmp_path):
    # session-setup.sh exists and provisions just, but the hook wires only
    # setup-llmlint.sh (CONFORMANT_SETTINGS), so the provisioner never runs.
    repo = add_session_setup(make_repo(tmp_path))
    findings = crb.check_session_setup(repo)
    assert any(
        "not wired into a SessionStart hook" in m for m in levels(findings, "ERROR")
    )


def test_session_setup_absent_and_unreferenced_is_silent(tmp_path):
    # Optional provisioner: not shipped and not referenced by the hook — no finding.
    assert crb.check_session_setup(make_repo(tmp_path)) == []


# --- AGENTS.md length (advisory) -------------------------------------------


def test_terse_agents_md_emits_no_length_warning(tmp_path):
    # The conformant fixture is short, so the advisory cap stays silent.
    findings = crb.audit(make_repo(tmp_path))
    assert not any("keep it terse" in m for m in levels(findings, "WARN"))


def test_overlong_agents_md_warns_but_does_not_error(tmp_path):
    # A bloated-but-valid AGENTS.md: it still records the composition, so the
    # length check is an advisory WARN, never an ERROR.
    padding = "\n".join(f"- durable note {i}" for i in range(crb.AGENTS_MD_MAX_LINES))
    agents = CONFORMANT_AGENTS + "\n## Notes\n\n" + padding + "\n"
    findings = crb.audit(make_repo(tmp_path, composition=agents))
    assert not crb.has_errors(findings), levels(findings, "ERROR")
    assert any("keep it terse" in m for m in levels(findings, "WARN"))


# --- main / output discipline ----------------------------------------------


def test_main_returns_zero_and_is_quiet_on_success(tmp_path, capsys):
    assert crb.main([str(make_repo(tmp_path))]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    # Minimal on success: a single OK line, nothing more.
    assert len([line for line in captured.out.splitlines() if line.strip()]) == 1


def test_main_returns_one_and_reports_fixes_on_failure(tmp_path, capsys):
    assert crb.main([str(make_repo(tmp_path, agents=False))]) == 1
    captured = capsys.readouterr()
    assert "fix:" in captured.err
    assert "FAIL" in captured.err


def test_main_returns_two_on_missing_directory(tmp_path):
    assert crb.main([str(tmp_path / "does-not-exist")]) == 2


# --- buildout llmlint run (--buildout, opt-in / non-deterministic) ----------


def test_parse_composed_references_handles_comma_and_plus():
    assert crb.parse_composed_references(
        "- **References composed:** base.md, shapes/cli.md, ci.md"
    ) == ["base.md", "shapes/cli.md", "ci.md"]
    assert crb.parse_composed_references(
        "- References composed: shapes/cli.md + languages/python.md + ci.md"
    ) == ["shapes/cli.md", "languages/python.md", "ci.md"]
    assert crb.parse_composed_references("no composition line here") == []


def test_parse_composed_references_follows_a_wrapped_bullet():
    # A hand-written AGENTS.md wraps the bullet across physical lines; references
    # on the continuation line must not be lost (regression: ci.md/monorepo.md).
    agents = (
        "- **References composed:** `shapes/skills-repo.md` + `languages/python.md` +\n"
        "  `ci.md`, with Nx from `monorepo.md` as an optional accelerator\n"
        "  (the gate runs on uv alone).\n"
        "- **Excluded, and why:** ty and coverage.\n"
    )
    refs = crb.parse_composed_references(agents)
    assert refs == [
        "shapes/skills-repo.md",
        "languages/python.md",
        "ci.md",
        "monorepo.md",
    ]


def _buildout_repo(tmp_path) -> Path:
    """A conformant repo whose AGENTS.md records a stack with buildout fragments."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    return make_repo(
        tmp_path,
        composition=(
            "# AGENTS\n\n## Stack and composition\n\n"
            "- References composed: base.md, shapes/cli.md, languages/python.md, ci.md\n"
        ),
    )


def test_run_buildout_wires_local_fragments_and_passes(tmp_path):
    seen = {}

    def fake(cfgs, repo):
        seen["cfg"] = Path(cfgs[-1]).read_text(encoding="utf-8")
        seen["existed"] = Path(cfgs[-1]).is_file()
        return (0, "clean", "")

    findings = crb.run_buildout(
        _buildout_repo(tmp_path), SKILL_DIR, llmlint_runner=fake
    )
    assert not crb.has_errors(findings), levels(findings, "ERROR")
    # The throwaway config wired the LOCAL buildout fragments in as plugins.
    assert "buildout/base.llmlint.yml" in seen["cfg"]
    assert "buildout/shapes/cli.llmlint.yml" in seen["cfg"]
    assert "buildout/languages/python.llmlint.yml" in seen["cfg"]
    assert seen["existed"]


def test_run_buildout_wires_terraform_language_fragment(tmp_path):
    repo = make_repo(
        tmp_path,
        composition=(
            "# AGENTS\n\n## Stack and composition\n\n"
            "- References composed: base.md, shapes/library.md, "
            "languages/terraform.md, ci.md\n"
        ),
    )
    seen = {}

    def fake(cfgs, repo_):
        seen["cfg"] = Path(cfgs[-1]).read_text(encoding="utf-8")
        return (0, "clean", "")

    findings = crb.run_buildout(repo, SKILL_DIR, llmlint_runner=fake)
    assert not crb.has_errors(findings), levels(findings, "ERROR")
    assert "buildout/languages/terraform.llmlint.yml" in seen["cfg"]


def test_run_buildout_always_wires_the_project_graph_fragment(tmp_path):
    # The project graph is mandatory in every repo, so its one-time structural
    # checks must run whatever stack the AGENTS.md composition line records —
    # including one written before the reference existed.
    repo = make_repo(
        tmp_path,
        composition=(
            "# AGENTS\n\n## Stack and composition\n\n"
            "- References composed: shapes/cli.md, languages/rust.md\n"
        ),
    )
    seen = {}

    def fake(cfgs, repo_):
        seen["cfg"] = Path(cfgs[-1]).read_text(encoding="utf-8")
        return (0, "clean", "")

    findings = crb.run_buildout(repo, SKILL_DIR, llmlint_runner=fake)
    assert not crb.has_errors(findings), levels(findings, "ERROR")
    assert "buildout/project-graph.llmlint.yml" in seen["cfg"]
    # ...alongside the always-applied base tier and the recorded stack's own.
    assert "buildout/base.llmlint.yml" in seen["cfg"]
    assert "buildout/languages/rust.llmlint.yml" in seen["cfg"]


def test_run_buildout_does_not_duplicate_a_recorded_project_graph(tmp_path):
    # A composition that already names it must not wire the fragment in twice.
    repo = make_repo(
        tmp_path,
        composition=(
            "# AGENTS\n\n## Stack and composition\n\n"
            "- References composed: base.md, project-graph.md, shapes/cli.md, ci.md\n"
        ),
    )
    seen = {}

    def fake(cfgs, repo_):
        seen["cfg"] = Path(cfgs[-1]).read_text(encoding="utf-8")
        return (0, "clean", "")

    crb.run_buildout(repo, SKILL_DIR, llmlint_runner=fake)
    assert seen["cfg"].count("buildout/project-graph.llmlint.yml") == 1


def test_run_buildout_passes_committed_config_before_the_temp_one(tmp_path):
    # llmlint preflight-validates inline ignore directives against the configured
    # rule set: without the committed (ongoing) config, a directive naming an
    # ongoing rule is an "unknown rule" hard error. It must come FIRST — llmlint's
    # first config wins conflicting settings, so the repo's own choices beat the
    # temp config's defaults.
    seen = {}
    repo = _buildout_repo(tmp_path)

    def fake(cfgs, repo_):
        seen["cfgs"] = [Path(c) for c in cfgs]
        return (0, "", "")

    crb.run_buildout(repo, SKILL_DIR, llmlint_runner=fake)
    assert seen["cfgs"][0] == repo / "llmlint.yml"
    assert len(seen["cfgs"]) == 2  # committed config, then the temp buildout one


def test_the_buildout_runs_every_config_in_order_then_its_judge_ceiling(tmp_path):
    # The configs keep run_buildout's order (committed first, so it wins), and the
    # buildout's per-judge ceiling rides the CLI flag, the only place it beats the
    # committed config's own `oneharness.timeout` under first-config-wins.
    binary = tmp_path / ".tools/llmlint/bin/llmlint"
    committed, buildout = tmp_path / "llmlint.yml", tmp_path / "buildout-x.yml"
    assert crb._llmlint_argv(binary, [committed, buildout]) == [
        str(binary),
        "-c",
        str(committed),
        "-c",
        str(buildout),
        "--timeout",
        "900",
    ]


def test_run_buildout_without_committed_config_runs_the_temp_one_alone(tmp_path):
    # A repo whose ongoing config isn't composed yet still gets the buildout run.
    seen = {}
    repo = make_repo(
        tmp_path,
        llmlint=False,
        composition=(
            "# AGENTS\n\n## Stack and composition\n\n"
            "- References composed: base.md, shapes/cli.md\n"
        ),
    )

    def fake(cfgs, repo_):
        seen["cfgs"] = [Path(c) for c in cfgs]
        return (0, "", "")

    crb.run_buildout(repo, SKILL_DIR, llmlint_runner=fake)
    assert len(seen["cfgs"]) == 1
    assert seen["cfgs"][0].name.startswith("buildout-")


def test_run_buildout_always_includes_base_even_when_omitted(tmp_path):
    # base.md is always-applied; its buildout runs even if the composition line
    # (hand-written here) never names it.
    seen = {}
    repo = make_repo(
        tmp_path,
        composition=(
            "# AGENTS\n\n## Stack and composition\n\n"
            "- References composed: shapes/cli.md, languages/python.md, ci.md\n"
        ),
    )

    def fake(cfgs, repo_):
        seen["cfg"] = Path(cfgs[-1]).read_text(encoding="utf-8")
        return (0, "", "")

    crb.run_buildout(repo, SKILL_DIR, llmlint_runner=fake)
    assert "buildout/base.llmlint.yml" in seen["cfg"]


def test_run_buildout_ignores_path_escaping_tokens(tmp_path):
    # A `../`-style token in the composition must not pull a file from outside the
    # buildout tree into the config; only in-tree fragments are wired in.
    seen = {}
    repo = make_repo(
        tmp_path,
        composition=(
            "# AGENTS\n\n## Stack and composition\n\n"
            "- References composed: base.md, ../../../etc/evil.md, shapes/cli.md\n"
        ),
    )

    def fake(cfgs, repo_):
        seen["cfg"] = Path(cfgs[-1]).read_text(encoding="utf-8")
        return (0, "", "")

    crb.run_buildout(repo, SKILL_DIR, llmlint_runner=fake)
    assert "etc/evil" not in seen["cfg"]
    assert "../" not in seen["cfg"]
    assert "buildout/base.llmlint.yml" in seen["cfg"]


def test_run_buildout_removes_the_temp_config(tmp_path):
    captured = {}

    def fake(cfgs, repo):
        captured["path"] = Path(cfgs[-1])
        return (0, "", "")

    crb.run_buildout(_buildout_repo(tmp_path), SKILL_DIR, llmlint_runner=fake)
    assert not captured["path"].exists()


def test_run_buildout_violations_are_error(tmp_path):
    findings = crb.run_buildout(
        _buildout_repo(tmp_path),
        SKILL_DIR,
        llmlint_runner=lambda c, r: (1, "gate_runs_every_stage: false\n", ""),
    )
    assert crb.has_errors(findings)
    assert any("structural issue" in m for m in levels(findings, "ERROR"))


def test_run_buildout_missing_binary_is_actionable(tmp_path):
    findings = crb.run_buildout(
        _buildout_repo(tmp_path),
        SKILL_DIR,
        llmlint_runner=lambda c, r: (crb.LLMLINT_MISSING, "", "not found"),
    )
    assert any("not installed" in m for m in levels(findings, "ERROR"))


def test_run_buildout_harness_error_is_error(tmp_path):
    findings = crb.run_buildout(
        _buildout_repo(tmp_path),
        SKILL_DIR,
        llmlint_runner=lambda c, r: (2, "", "harness unauthenticated"),
    )
    assert any("could not run" in m for m in levels(findings, "ERROR"))


def test_run_buildout_without_composition_line_is_error(tmp_path):
    repo = make_repo(tmp_path, composition="# AGENTS\n\n## Stack\n\nnothing composed\n")
    findings = crb.run_buildout(
        repo, SKILL_DIR, llmlint_runner=lambda c, r: (0, "", "")
    )
    assert any("determine the stack" in m for m in levels(findings, "ERROR"))


LLMLINT_REFERENCE = SKILL_DIR / "references" / "llmlint.md"
ASSETS = SKILL_DIR / "assets"
SHARED_LLMLINT = Path(__file__).resolve().parent / "fixtures" / "shared-llmlint"
SKILL_LLMLINT_PIN = re.search(
    r"^llmlint-cli=(\S+)$",
    (ASSETS / "ci-tool-versions.template").read_text(encoding="utf-8"),
    re.MULTILINE,
).group(1)
# The recipes the shared layouts carry, which the generated justfile replaces.
FULL_LLMLINT_RECIPES = (
    "lint-llm:\n    @echo lint-llm\n\n"
    "lint-llm-diff:\n    @echo lint-llm-diff\n\n"
    "lint-llm-validate:\n    @echo lint-llm-validate\n"
)
assert FULL_LLMLINT_RECIPES in FULL_JUSTFILE


def install_contract() -> dict[str, str]:
    """The `key: value` lines of the contract block references/llmlint.md states."""
    text = LLMLINT_REFERENCE.read_text(encoding="utf-8")
    block = text.split("<!-- llmlint-install-contract -->\n```text\n", 1)[1]
    lines = block.split("```", 1)[0].strip().splitlines()
    return dict(line.split(": ", 1) for line in lines)


def template_llmlint_recipes() -> str:
    """The llmlint section of assets/justfile.template, as a generated repo has it."""
    text = (ASSETS / "justfile.template").read_text(encoding="utf-8")
    start = text.index("# The repository-local llmlint (see")
    return text[start : text.index("# Optional, but a common addition")]


def write_repo_local_llmlint(repo: Path) -> Path:
    """Give `repo` the llmlint layout the skill now generates, from its real templates."""
    scripts = repo / "scripts"
    scripts.mkdir(exist_ok=True)
    installer = scripts / "setup-llmlint.sh"
    installer.write_text(
        (ASSETS / "setup-llmlint.sh.template").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    installer.chmod(0o755)
    (repo / ".github").mkdir(exist_ok=True)
    (repo / ".github" / "ci-tool-versions").write_text(
        f"llmlint-cli={SKILL_LLMLINT_PIN}\n", encoding="utf-8"
    )
    (repo / ".gitignore").write_text(
        f"node_modules/\n{crb.LLMLINT_GITIGNORE}\n", encoding="utf-8"
    )
    (repo / "justfile").write_text(
        FULL_JUSTFILE.replace(FULL_LLMLINT_RECIPES, template_llmlint_recipes()),
        encoding="utf-8",
    )
    return repo


def shared_llmlint_error(findings) -> crb.Finding:
    errors = [
        f for f in findings if f.level == "ERROR" and "shared home install" in f.message
    ]
    assert len(errors) == 1, levels(findings, "ERROR")
    return errors[0]


def assert_is_the_migration_recipe(fix: str) -> None:
    """Every step an agent needs to move a repository off the shared install."""
    for step in (
        "replace scripts/setup-llmlint.sh with the skill's "
        "assets/setup-llmlint.sh.template",
        f"`llmlint-cli={SKILL_LLMLINT_PIN}` to .github/ci-tool-versions",
        "creating the file if it is missing",
        f"add `{crb.LLMLINT_GITIGNORE}` to .gitignore",
        "with assets/justfile.template's",
        f"run `{crb.LLMLINT_BIN}` by path",
        "nothing appended to GITHUB_PATH",
        "replace any `Bash(llmlint:*)` grant",
        "run `just setup-llmlint`",
    ):
        assert step in fix, f"the migration fix lacks {step!r}:\n{fix}"


def test_the_checker_holds_the_layout_the_reference_states():
    # One statement of the layout: the checker's constants, and the path this
    # checkout's own tests run llmlint from, are read back against the reference.
    import repo_llmlint

    contract = install_contract()
    assert contract == {
        "pin-file": crb.LLMLINT_PIN_FILE,
        "pin-key": crb.LLMLINT_PIN_KEY,
        "tool-dir": crb.LLMLINT_TOOL_DIR,
        "uv-tool-dir": crb.LLMLINT_UV_TOOL_DIR,
        "uv-tool-bin-dir": crb.LLMLINT_UV_TOOL_BIN_DIR,
        "llmlint-bin": crb.LLMLINT_BIN,
        "oneharness-bin": crb.LLMLINT_ONEHARNESS_BIN,
        "gitignore": crb.LLMLINT_GITIGNORE,
        "recipes": " ".join(crb.LLMLINT_RECIPES),
    }
    assert repo_llmlint.LLMLINT_BIN == repo_llmlint.REPO_ROOT / contract["llmlint-bin"]
    assert crb.skill_llmlint_pin() == SKILL_LLMLINT_PIN


def test_the_repository_local_layout_the_skill_generates_passes(tmp_path):
    findings = crb.audit(write_repo_local_llmlint(make_repo(tmp_path)))
    assert not crb.has_errors(findings), levels(findings, "ERROR")
    assert (
        f"llmlint is the repository's own (.tools/llmlint, "
        f"llmlint-cli={SKILL_LLMLINT_PIN} pinned in .github/ci-tool-versions)"
    ) in levels(findings, "OK")


@pytest.mark.parametrize(
    "installer",
    ["previous-template.sh", "floor-only.sh", "oneharness-ceiling.sh"],
    ids=["the skill's previous template", "floor only", "oneharness ceiling"],
)
def test_a_shared_home_installer_is_refused_with_the_migration_recipe(
    tmp_path, installer
):
    repo = write_repo_local_llmlint(make_repo(tmp_path))
    (repo / "scripts" / "setup-llmlint.sh").write_text(
        (SHARED_LLMLINT / installer).read_text(encoding="utf-8"), encoding="utf-8"
    )
    error = shared_llmlint_error(crb.audit(repo))
    assert (
        "scripts/setup-llmlint.sh: `uv tool install` of llmlint-cli into uv's user "
        "tool directory"
    ) in error.message
    assert_is_the_migration_recipe(error.fix)


def test_an_nx_target_on_the_home_bin_path_is_refused(tmp_path):
    repo = write_repo_local_llmlint(make_repo(tmp_path))
    project = repo / "tests" / "llmlint" / "project.json"
    project.parent.mkdir(parents=True)
    project.write_text(
        '{"name": "llmlint-tier", "targets": {"validate": {"command": '
        '"PATH=\\"$HOME/.local/bin:$PATH\\" llmlint validate"}, "lint-llm": '
        '{"options": {"command": "llmlint"}}}}',
        encoding="utf-8",
    )
    error = shared_llmlint_error(crb.audit(repo))
    assert (
        "tests/llmlint/project.json `validate`: $HOME/.local/bin on llmlint's PATH"
    ) in error.message
    assert (
        "tests/llmlint/project.json `lint-llm`: runs a bare `llmlint` from PATH"
    ) in error.message
    assert_is_the_migration_recipe(error.fix)


def test_only_llmlint_in_command_position_counts_as_a_bare_run(tmp_path):
    repo = write_repo_local_llmlint(make_repo(tmp_path))
    project = repo / "tests" / "llmlint" / "project.json"
    project.parent.mkdir(parents=True)
    targets = {
        "mention": "echo llmlint is repository-local",
        "quoted": "'llmlint' validate",
        "lookup": "command -v llmlint >/dev/null && echo found",
        "substituted": "echo $(llmlint --version)",
        "by-path": ".tools/llmlint/bin/llmlint validate",
    }
    project.write_text(
        json.dumps(
            {
                "name": "llmlint-tier",
                "targets": {
                    name: {"command": command} for name, command in targets.items()
                },
            }
        ),
        encoding="utf-8",
    )
    error = shared_llmlint_error(crb.audit(repo))
    flagged = {
        name
        for name in targets
        if f"`{name}`: runs a bare `llmlint` from PATH" in error.message
    }
    assert flagged == {"quoted", "lookup", "substituted"}


def test_a_recipe_on_the_home_bin_path_is_refused(tmp_path):
    repo = write_repo_local_llmlint(make_repo(tmp_path))
    justfile = repo / "justfile"
    justfile.write_text(
        justfile.read_text(encoding="utf-8")
        + '\nlint-extra *args:\n    PATH="$HOME/.local/bin:$PATH" llmlint {{args}}\n',
        encoding="utf-8",
    )
    error = shared_llmlint_error(crb.audit(repo))
    assert "justfile `lint-extra`: $HOME/.local/bin on its PATH" in error.message
    assert_is_the_migration_recipe(error.fix)


def test_the_previous_template_layout_is_refused_at_every_site(tmp_path):
    # The whole layout the skill used to generate: its installer, its recipes running
    # a bare `llmlint`, its bare grant, and its CI step appending ~/.local/bin.
    repo = make_repo(tmp_path)
    (repo / "scripts" / "setup-llmlint.sh").write_text(
        (SHARED_LLMLINT / "previous-template.sh").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    old_justfile = (SHARED_LLMLINT / "previous-template.justfile").read_text(
        encoding="utf-8"
    )
    old_recipes = old_justfile[old_justfile.index("# Install/refresh the llmlint") :]
    (repo / "justfile").write_text(
        FULL_JUSTFILE.replace(FULL_LLMLINT_RECIPES, old_recipes), encoding="utf-8"
    )
    (repo / ".claude" / "settings.json").write_text(
        (SHARED_LLMLINT / "previous-template.settings.json").read_text(
            encoding="utf-8"
        ),
        encoding="utf-8",
    )
    (repo / ".github" / "workflows" / "ci.yml").write_text(
        GATE_WORKFLOW
        + "      - name: Install oneharness and llmlint\n"
        + "        run: |\n"
        + "          ./scripts/setup-llmlint.sh\n"
        + '          echo "$HOME/.local/bin" >> "$GITHUB_PATH"\n',
        encoding="utf-8",
    )
    error = shared_llmlint_error(crb.audit(repo))
    for site in (
        "scripts/setup-llmlint.sh: `uv tool install` of llmlint-cli",
        "justfile `lint-llm`: runs a bare `llmlint` from PATH",
        "justfile `lint-llm-validate`: runs a bare `llmlint` from PATH",
        "justfile `lint-llm-diff`: runs a bare `llmlint` from PATH",
        ".github/workflows/ci.yml: a llmlint step puts $HOME/.local/bin",
        ".claude/settings.json: grants a bare `Bash(llmlint:*)`",
    ):
        assert site in error.message, error.message
    assert_is_the_migration_recipe(error.fix)

    # Recovery: following the fix as written leaves no shared site.
    write_repo_local_llmlint(repo)
    (repo / ".claude" / "settings.json").write_text(
        (ASSETS / "claude-settings.json.template").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (repo / ".github" / "workflows" / "ci.yml").write_text(
        GATE_WORKFLOW
        + "      - name: Install oneharness and llmlint\n"
        + "        run: ./scripts/setup-llmlint.sh\n",
        encoding="utf-8",
    )
    findings = crb.audit(repo)
    assert not any("shared home install" in m for m in levels(findings, "ERROR"))
    assert any("llmlint is the repository's own" in m for m in levels(findings, "OK"))


def test_a_repository_local_installer_without_its_pin_is_refused(tmp_path):
    repo = write_repo_local_llmlint(make_repo(tmp_path))
    (repo / ".github" / "ci-tool-versions").write_text(
        "just=1.59.0\n", encoding="utf-8"
    )
    errors = levels(crb.audit(repo), "ERROR")
    assert any(
        ".github/ci-tool-versions pins no llmlint release" in m for m in errors
    ), errors


def test_a_repository_local_install_left_tracked_is_refused(tmp_path):
    repo = write_repo_local_llmlint(make_repo(tmp_path))
    (repo / ".gitignore").write_text("node_modules/\n", encoding="utf-8")
    errors = levels(crb.audit(repo), "ERROR")
    assert any(".tools/llmlint/ (the repository-local llmlint)" in m for m in errors)


def test_buildout_reports_missing_rather_than_running_an_llmlint_from_path(tmp_path):
    # Another repository's llmlint is first on PATH; this one has none of its own.
    repo = write_repo_local_llmlint(_buildout_repo(tmp_path / "repo"))
    decoy_dir = tmp_path / "decoy"
    decoy_dir.mkdir()
    calls = tmp_path / "decoy-calls.log"
    decoy = decoy_dir / "llmlint"
    decoy.write_text(
        f'#!/usr/bin/env bash\necho "$*" >> "{calls}"\nexit 0\n', encoding="utf-8"
    )
    decoy.chmod(0o755)
    env = {**os.environ, "PATH": f"{decoy_dir}{os.pathsep}{os.environ['PATH']}"}
    result = subprocess.run(
        ["uv", "run", "--script", str(SCRIPT), str(repo), "--buildout"],
        capture_output=True,
        text=True,
        env=env,
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert (
        "llmlint is not installed in this repository (.tools/llmlint/bin/llmlint)"
        in result.stderr
    )
    assert "run the repository's `just setup-llmlint`" in result.stderr
    assert not calls.exists(), calls.read_text(encoding="utf-8")


# Pin files whose reading the installer and the checker must agree on, malformed and
# ambiguous ones included: a checker that accepts a pin the installer refuses would
# approve a repository whose installer installs nothing.
PIN_FILE_CASES = [
    "llmlint-cli=0.4.14\n",
    "just=1.59.0\nllmlint-cli=0.4.14\r\n",
    " llmlint-cli=0.4.14\n",
    "llmlint-cli = 0.4.14\n",
    "llmlint-cli=0.4.14 \n",
    "llmlint-cli=latest\n",
    "llmlint-cli=0.4_14\n",
    "llmlint-cli=0.4.١4\n",
    "llmlint-cli=v0.4.14\nllmlint-cli=0.4.13\n",
    "llmlint-cli=0.4.14rc1+local.2\n",
    "llmlint-cli=\n",
    "",
]


@pytest.mark.parametrize("pins", PIN_FILE_CASES)
def test_the_checker_reads_the_pin_exactly_as_the_installer_does(tmp_path, pins):
    # The installer's own read_pin, cut from the template and run in bash as written.
    template = (ASSETS / "setup-llmlint.sh.template").read_text(encoding="utf-8")
    read_pin = re.search(r"^read_pin\(\) \{\n.*?^\}\n", template, re.M | re.S)
    assert read_pin, "assets/setup-llmlint.sh.template no longer defines read_pin()"
    pin_file = tmp_path / ".github" / "ci-tool-versions"
    pin_file.parent.mkdir()
    pin_file.write_text(pins, encoding="utf-8", newline="")
    installer = subprocess.run(
        ["bash", "-c", read_pin.group(0) + "read_pin", "read_pin"],
        env={**os.environ, "PIN_FILE": str(pin_file), "LC_ALL": "C.UTF-8"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert (crb.repo_llmlint_pin(tmp_path) or "") == installer.stdout.strip()
