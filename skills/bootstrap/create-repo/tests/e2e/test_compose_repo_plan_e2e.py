"""End-to-end tests for the create-repo plan composer.

Runs the PEP 723 script the way the skill tells an agent to — as a real
subprocess via ``uv run --script`` against the real ``references/`` tree — and
asserts on exit code, stdout (the document), and stderr (the notes/errors).
This exercises argument parsing, the stdout/stderr split, file output, and the
composition end to end, never a mocked stand-in.

The in-process unit and structural layers live beside this file's sibling,
``../test_compose_repo_plan.py``.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import TypedDict

import pytest
from ci_cd_shape import compose
from repo_llmlint import MISSING, repo_llmlint

SKILL_DIR = Path(__file__).resolve().parents[2]
SCRIPT = SKILL_DIR / "scripts" / "compose_repo_plan.py"


def run(*args: str) -> subprocess.CompletedProcess[str]:
    """Run the composer as a real subprocess, the way the skill invokes it:
    `uv run --script` so the PEP 723 script resolves exactly as documented."""
    return subprocess.run(
        ["uv", "run", "--script", str(SCRIPT), *args],
        capture_output=True,
        text=True,
    )


def composed_references(plan: str) -> list[str]:
    """The references a plan composes, in order, as its guidance headings name them."""
    return re.findall(r"^### .+  \(`([\w/-]+\.md)`\)$", plan, re.MULTILINE)


def references(kind: str) -> list[str]:
    return sorted(p.stem for p in (SKILL_DIR / "references" / kind).glob("*.md"))


# What earlier releases asked an AGENTS.md to hold, though llmlint.yml, `nx show
# projects` and `just --list` already do.
INVENTORY_RE = re.compile(
    r"stack and composition|references composed:|projects in the graph"
    r"|record(?:ed|s)? (?:the |this |its )?(?:composition|stack)"
    r"|(?:stack|composition) recorded",
    re.IGNORECASE,
)


def assert_asks_for_decisions_only(text: str) -> None:
    prose = " ".join(text.split())
    assert INVENTORY_RE.search(prose) is None, INVENTORY_RE.search(prose)
    assert re.search(
        r"(?:constraints no tool|no tool shows[:—, ]+the constraints)", prose
    )
    assert re.search(
        r"left out on purpose[^.]*reason|reason[^.]*left out on purpose", prose
    )


@pytest.mark.parametrize("shape", references("shapes"))
def test_every_plan_asks_agents_md_for_decisions_and_no_inventory(shape):
    for language in references("languages"):
        result = run("--shape", shape, "--language", language, "--releasing")
        assert result.returncode == 0, result.stderr
        # The plan itself names the stack, so nothing needs copying out of it.
        assert f"# Repo creation plan: {shape} + {language}" in result.stdout
        assert f"shapes/{shape}.md" in composed_references(result.stdout)
        assert_asks_for_decisions_only(result.stdout)


@pytest.mark.parametrize(
    "document",
    [
        "SKILL.md",
        "references/base.md",
        "references/llmlint.md",
        "references/shapes/skills-repo.md",
        "references/tools/onebudgetspec.md",
    ],
)
def test_the_skills_guidance_asks_for_decisions_and_no_inventory(document):
    assert_asks_for_decisions_only((SKILL_DIR / document).read_text(encoding="utf-8"))


def test_the_baseline_checkers_help_asks_for_decisions_and_no_inventory():
    checker = SKILL_DIR / "scripts" / "check_repo_baseline.py"
    shown = subprocess.run(
        ["uv", "run", "--script", str(checker), "--help"],
        capture_output=True,
        text=True,
    )
    assert shown.returncode == 0, shown.stderr
    assert_asks_for_decisions_only(shown.stdout)


# --- e2e: the happy path ---------------------------------------------------


def test_list_prints_catalog():
    result = run("--list")
    assert result.returncode == 0
    assert "--shape" in result.stdout
    assert "cli" in result.stdout
    assert "python" in result.stdout
    assert "python-cli" in result.stdout
    # Budgets are baseline: no flag selects a tool, and --wiring needs none.
    assert "--tool" not in result.stdout
    assert "--wiring" in result.stdout


def test_cli_python_composes_guidance_and_checklist():
    result = run("--shape", "cli", "--language", "python")
    assert result.returncode == 0
    doc = result.stdout

    # Document scaffold.
    assert doc.startswith("# Repo creation plan: cli + python")
    assert "## Guidance" in doc
    assert "## Verification checklist" in doc
    assert "### Automated gates (necessary, not sufficient)" in doc

    # Guidance from each composed reference is inlined.
    assert "### Base: always-applied invariants  (`base.md`)" in doc
    assert (
        "### Cross-cutting: Project graph & Nx orchestration  (`project-graph.md`)"
        in doc
    )
    assert "### Shape: CLI  (`shapes/cli.md`)" in doc
    assert "### Language: Python  (`languages/python.md`)" in doc
    assert "### Cross-cutting: GitHub Actions / CI  (`ci.md`)" in doc
    # onebudgetspec budgets are part of every plan, composed last, with no flag.
    assert (
        "### Tool: onebudgetspec (measured budgets)  (`tools/onebudgetspec.md`)" in doc
    )

    # The intersection is auto-derived, announced on stderr.
    assert "intersections/python-cli.md" in doc
    assert "auto-included intersection python-cli" in result.stderr

    # The checklist carries items lifted from the references, plus the two
    # closing automated gates.
    assert "- [ ]" in doc
    assert "just check` passes locally" in doc
    assert "check_repo_baseline.py" in doc

    # Exactly this was composed (llmlint.md is always pulled in on top of ci.md,
    # like ci.md itself).
    assert composed_references(doc) == [
        "base.md",
        "project-graph.md",
        "shapes/cli.md",
        "languages/python.md",
        "intersections/python-cli.md",
        "ci.md",
        "llmlint.md",
        "tools/onebudgetspec.md",
    ]


def test_guidance_does_not_duplicate_verification_sections():
    # The per-reference `## Verification` blocks are lifted into the single
    # checklist; the guidance section must not repeat them.
    doc = run("--shape", "cli", "--language", "python").stdout
    guidance = doc.split("## Verification checklist", 1)[0]
    assert "## Verification" not in guidance
    # And the reference's own top-level `#` title is not duplicated under the
    # composer's `###` heading.
    assert "# Shape: CLI\n" not in guidance


def test_multiple_languages_each_appear():
    doc = run(
        "--shape", "library", "--language", "python", "--language", "typescript"
    ).stdout
    assert "languages/python.md" in doc
    assert "languages/typescript.md" in doc
    assert "### Language: Python" in doc
    assert "### Language: TypeScript" in doc


def test_terraform_composes_guidance_checklist_and_both_llmlint_tiers(tmp_path):
    ongoing = tmp_path / "llmlint.yml"
    buildout = tmp_path / "llmlint.buildout.yml"
    result = run(
        "--shape",
        "library",
        "--language",
        "terraform",
        "--llmlint-config",
        str(ongoing),
        "--llmlint-buildout-config",
        str(buildout),
    )
    assert result.returncode == 0
    doc = result.stdout
    assert "### Language: Terraform / Infrastructure as Code" in doc
    assert "languages/terraform.md" in doc
    checklist = doc.split("## Verification checklist", 1)[1]
    assert "Native gate wired" in checklist
    assert "State protected" in checklist
    assert "Declarations reconcile safely" in checklist
    assert "/assets/llmlint/languages/terraform.llmlint.yml@1" in ongoing.read_text(
        encoding="utf-8"
    )
    assert (
        "/assets/llmlint/buildout/languages/terraform.llmlint.yml@1"
        in buildout.read_text(encoding="utf-8")
    )


def test_releasing_flag_pulls_reference():
    doc = run("--shape", "library", "--language", "python", "--releasing").stdout
    assert "### Cross-cutting: Releases & versioning  (`releasing.md`)" in doc
    checklist = doc.split("## Verification checklist", 1)[1]
    assert "PR-title lint is a required check" in checklist


def test_project_graph_composes_for_a_single_deliverable_stack():
    doc = run("--shape", "library", "--language", "python").stdout
    assert composed_references(doc)[:2] == ["base.md", "project-graph.md"]
    assert (
        "### Cross-cutting: Project graph & Nx orchestration  (`project-graph.md`)"
        in doc
    )
    checklist = doc.split("## Verification checklist", 1)[1]
    for item in (
        "The repo has an Nx project graph",
        "Split by test tier and by cost",
        "Expensive work sits behind an unreachable edge",
        "Each deliverable is its own project",
        "Nx and the language workspace both wired",
        "Root commands delegate",
        "Affected-only in CI",
        "Caching never hides a broken clean build",
        "Project boundaries enforced",
        "Instruction layer localized",
        "Scripts stay orchestrator-independent",
    ):
        assert item in checklist, item


def test_monorepo_flag_is_gone():
    result = run("--shape", "library", "--language", "python", "--monorepo")
    assert result.returncode == 2
    assert "unrecognized arguments: --monorepo" in result.stderr
    assert "fix: drop --monorepo" in result.stderr
    # The removed flag alone needs no catalog lookup.
    assert "fix: run --list" not in result.stderr
    assert "--monorepo" not in run("--list").stdout


def test_other_unknown_flags_still_fail_without_the_monorepo_hint():
    result = run("--shape", "library", "--language", "python", "--frobnicate")
    assert result.returncode == 2
    assert "unrecognized arguments: --frobnicate" in result.stderr
    assert "fix: run --list" in result.stderr
    assert "fix: drop --monorepo" not in result.stderr


def test_monorepo_mixed_with_another_unknown_flag_reports_both_fixes():
    result = run(
        "--shape", "library", "--language", "python", "--monorepo", "--frobnicate"
    )
    assert result.returncode == 2
    assert "unrecognized arguments: --monorepo --frobnicate" in result.stderr
    assert "fix: drop --monorepo" in result.stderr
    assert "fix: run --list" in result.stderr


def test_releasing_omitted_by_default():
    # Guard against composition, not stray prose: ci.md's body mentions
    # releasing.md, so check the section headings.
    doc = run("--shape", "library", "--language", "python").stdout
    assert "releasing.md" not in composed_references(doc)


def test_react_pulls_webapp_and_assumes_typescript():
    result = run("--shape", "react", "--language", "typescript")
    doc = result.stdout
    assert "shapes/web-app.md" in doc
    assert "shapes/react.md" in doc
    assert "### Shape: React app  (`shapes/react.md`)" in doc
    assert "react builds on the web-app shape" in result.stderr
    # Order: the base-most shape (web-app) precedes the concrete shape (react).
    assert doc.index("shapes/web-app.md") < doc.index("shapes/react.md")


def test_react_auto_adds_typescript_when_missing():
    result = run("--shape", "react", "--language", "bash")
    assert result.returncode == 0
    assert "languages/typescript.md" in result.stdout
    assert "react assumes TypeScript" in result.stderr
    assert "react + bash, typescript" in result.stdout


def test_nextjs_pulls_react_webapp_and_assumes_typescript():
    result = run("--shape", "nextjs", "--language", "typescript")
    doc = result.stdout
    assert "shapes/web-app.md" in doc
    assert "shapes/react.md" in doc
    assert "shapes/nextjs.md" in doc
    assert "builds on the web-app shape" in result.stderr
    assert "builds on the react shape" in result.stderr
    # The build-on chain composes base-most first: web-app, then react, then nextjs.
    assert (
        doc.index("shapes/web-app.md")
        < doc.index("shapes/react.md")
        < doc.index("shapes/nextjs.md")
    )
    assert composed_references(doc)[:6] == [
        "base.md",
        "project-graph.md",
        "shapes/web-app.md",
        "shapes/react.md",
        "shapes/nextjs.md",
        "languages/typescript.md",
    ]


def test_nextjs_auto_adds_typescript_when_missing():
    result = run("--shape", "nextjs", "--language", "bash")
    assert result.returncode == 0
    assert "languages/typescript.md" in result.stdout
    assert "assumes TypeScript" in result.stderr
    assert "nextjs + bash, typescript" in result.stdout


def test_output_to_file_keeps_stdout_clean_and_matches():
    inline = run("--shape", "cli", "--language", "rust").stdout
    out = SKILL_DIR / "tests" / "_plan_output_probe.md"
    try:
        result = run("--shape", "cli", "--language", "rust", "-o", str(out))
        assert result.returncode == 0
        assert result.stdout == ""  # the document went to the file, not stdout
        assert "wrote" in result.stderr and "checklist items" in result.stderr
        assert out.read_text(encoding="utf-8") == inline
    finally:
        out.unlink(missing_ok=True)


def test_rust_cli_intersection_auto_derived():
    result = run("--shape", "cli", "--language", "rust")
    assert "intersections/rust-cli.md" in result.stdout
    assert "auto-included intersection rust-cli" in result.stderr


# --- e2e: failure and recovery --------------------------------------------


def test_invalid_shape_fails_with_choices():
    result = run("--shape", "frobnicate", "--language", "python")
    assert result.returncode == 2
    assert "invalid choice: 'frobnicate'" in result.stderr


def test_invalid_language_fails():
    result = run("--shape", "cli", "--language", "cobol")
    assert result.returncode == 2
    assert "invalid choice: 'cobol'" in result.stderr


def test_missing_shape_is_required():
    result = run("--language", "python")
    assert result.returncode == 2
    assert "--shape" in result.stderr


def test_missing_language_is_required():
    result = run("--shape", "cli")
    assert result.returncode == 2
    assert "--language" in result.stderr


# --- e2e: llmlint config emission ------------------------------------------


def test_llmlint_config_wires_selected_fragments_as_pinned_plugins(tmp_path):
    out = tmp_path / "llmlint.yml"
    result = run("--shape", "cli", "--language", "python", "--llmlint-config", str(out))
    assert result.returncode == 0
    cfg = out.read_text(encoding="utf-8")
    # config_lint plugin is always first; base + selected fragments follow, pinned.
    assert "assets/config_lint.yml@1" in cfg
    assert "/assets/llmlint/base.llmlint.yml@1" in cfg
    assert "/assets/llmlint/shapes/cli.llmlint.yml@1" in cfg
    assert "/assets/llmlint/languages/python.llmlint.yml@1" in cfg
    assert "/assets/llmlint/ci.llmlint.yml@1" in cfg
    # the schema modeline ships in the wrapper
    assert "llmlint.schema.json" in cfg
    # the harness is NOT pinned here: oneharness.toml (composed alongside) selects
    # it in fallback mode, so a Claude Code session can fall through to claude-code.
    assert "harness:" not in cfg
    assert "agents:" not in cfg
    # an unselected language's fragment is NOT pulled in
    assert "languages/typescript.llmlint.yml" not in cfg
    # the ongoing config carries no buildout-only fragments
    assert "/buildout/" not in cfg
    # stderr records the composition; the plan stays on stdout
    assert "ongoing llmlint config" in result.stderr


def test_llmlint_config_emits_fallback_oneharness_alongside(tmp_path):
    # The pinless llmlint.yml needs oneharness.toml to select a harness, so
    # --llmlint-config emits the fallback config beside it: codex primary,
    # claude-code secondary, per-harness models.
    out = tmp_path / "llmlint.yml"
    result = run("--shape", "cli", "--language", "python", "--llmlint-config", str(out))
    assert result.returncode == 0
    oh = tmp_path / "oneharness.toml"
    assert oh.is_file(), "oneharness.toml should be emitted beside llmlint.yml"
    toml = oh.read_text(encoding="utf-8")
    assert 'run_mode = "fallback"' in toml
    assert 'harnesses = ["codex", "claude-code"]' in toml
    assert 'model = "gpt-6.1-sol"' in toml
    assert 'model = "claude-opus-4-8"' in toml
    assert 'IS_SANDBOX = "1"' in toml
    assert "oneharness fallback config" in result.stderr


def test_oneharness_config_path_override(tmp_path):
    # --oneharness-config relocates the emitted file.
    out = tmp_path / "llmlint.yml"
    oh = tmp_path / "custom-oneharness.toml"
    run(
        "--shape",
        "cli",
        "--language",
        "python",
        "--llmlint-config",
        str(out),
        "--oneharness-config",
        str(oh),
    )
    assert oh.is_file()
    assert not (tmp_path / "oneharness.toml").exists()
    assert 'run_mode = "fallback"' in oh.read_text(encoding="utf-8")


def test_llmlint_ongoing_project_graph_fragment_is_unconditional(tmp_path):
    out = tmp_path / "llmlint.yml"
    run("--shape", "library", "--language", "python", "--llmlint-config", str(out))
    cfg = out.read_text(encoding="utf-8")
    assert "/assets/llmlint/project-graph.llmlint.yml@1" in cfg
    assert "/buildout/project-graph.llmlint.yml" not in cfg


def test_llmlint_buildout_config_carries_only_buildout_fragments(tmp_path):
    out = tmp_path / "llmlint.buildout.yml"
    result = run(
        "--shape",
        "cli",
        "--language",
        "python",
        "--llmlint-buildout-config",
        str(out),
    )
    assert result.returncode == 0
    cfg = out.read_text(encoding="utf-8")
    assert "TEMPORARY" in cfg  # the do-not-commit header
    assert "/buildout/ci.llmlint.yml@1" in cfg
    assert "/buildout/intersections/python-cli.llmlint.yml@1" in cfg
    # ongoing-only fragments (e.g. base) never land in the buildout config
    assert "/assets/llmlint/base.llmlint.yml@1" not in cfg


def test_llmlint_buildout_covers_base_language_and_shape(tmp_path):
    # The buildout tier now backs the universal (base), per-language, and
    # per-shape one-time structural invariants — not just ci/intersection.
    out = tmp_path / "b.yml"
    run(
        "--shape",
        "web-app",
        "--language",
        "typescript",
        "--llmlint-buildout-config",
        str(out),
    )
    cfg = out.read_text(encoding="utf-8")
    assert "/buildout/base.llmlint.yml@1" in cfg
    assert "/buildout/languages/typescript.llmlint.yml@1" in cfg
    assert "/buildout/shapes/web-app.llmlint.yml@1" in cfg


def test_llmlint_buildout_releasing_gated_by_flag_project_graph_always(tmp_path):
    out = tmp_path / "b.yml"
    run(
        "--shape",
        "library",
        "--language",
        "python",
        "--llmlint-buildout-config",
        str(out),
    )
    bare = out.read_text(encoding="utf-8")
    assert "/buildout/releasing.llmlint.yml" not in bare
    assert "/buildout/project-graph.llmlint.yml@1" in bare

    run(
        "--shape",
        "library",
        "--language",
        "python",
        "--releasing",
        "--llmlint-buildout-config",
        str(out),
    )
    flagged = out.read_text(encoding="utf-8")
    assert "/buildout/releasing.llmlint.yml@1" in flagged


def test_llmlint_config_to_file_keeps_plan_stdout_clean(tmp_path):
    # With -o for the plan, stdout stays empty; the llmlint config is its own file.
    out_plan = tmp_path / "PLAN.md"
    out_cfg = tmp_path / "llmlint.yml"
    result = run(
        "--shape",
        "cli",
        "--language",
        "rust",
        "-o",
        str(out_plan),
        "--llmlint-config",
        str(out_cfg),
    )
    assert result.returncode == 0
    assert result.stdout == ""
    assert "plugins:" in out_cfg.read_text(encoding="utf-8")
    assert out_plan.read_text(encoding="utf-8").startswith("# Repo creation plan")


def test_plan_closes_with_both_llmlint_gates():
    doc = run("--shape", "cli", "--language", "python").stdout
    assert "llmlint (ongoing) passes once" in doc
    assert "llmlint (buildout) passes once" in doc


def test_plan_carries_staged_gate_guidance_and_its_verification_items(tmp_path):
    # The staged-gate guidance is only useful if it survives composition: an
    # agent reads the plan, never the reference tree.
    out_cfg = tmp_path / "llmlint.yml"
    result = run(
        "--shape",
        "library",
        "--language",
        "python",
        "--releasing",
        "--llmlint-config",
        str(out_cfg),
    )
    assert result.returncode == 0
    doc = result.stdout
    guidance, checklist = doc.split("## Verification checklist", 1)

    # ci.md's staged model: both tiers named, placement derived from the release
    # model, the measurement inputs, and the unconditional external-contact rule.
    assert "## Staged gates: the affected tier and the broader tier" in guidance
    assert "### Gate a given commit once" in guidance
    assert "### Where the broader tier runs, and what decides it" in guidance
    assert "### Measure, then derive your own threshold" in guidance
    assert "### External contact promotes unconditionally" in guidance
    assert "nx affected" in guidance and "run-many" in guidance
    for measured in ("cache hit rate", "affected rate", "p95"):
        assert measured in guidance

    assert "## Where the release sits relative to the broader tier" in guidance
    assert "**A release re-gates nothing.**" in guidance

    for item in (
        "**Two tiers, named and wired.**",
        "**The broader tier runs at exactly one lifecycle point.**",
        "**No commit is gated twice.**",
        "**Thresholds are measured, not inherited.**",
        "**External contact promotes unconditionally.**",
        "**Promotion never weakened coverage.**",
        "**Required set matches the PR-context jobs.**",
        "**The broader tier's placement matches the release driver.**",
        "**The release re-gates nothing.**",
    ):
        assert f"- [ ] {item}" in checklist, item

    # Additive: the staged model must not displace the checklist's older items.
    assert "**CI proves the artifact.**" in checklist
    assert "**Fully automated, no manual deploy step.**" in checklist

    # Guidance ships with the judge rules that enforce it, never on its own.
    assert "/assets/llmlint/releasing.llmlint.yml@1" in out_cfg.read_text(
        encoding="utf-8"
    )


def test_plan_without_releasing_keeps_ci_tiers_and_drops_the_release_half(tmp_path):
    # ci.md is always composed, so the tiers travel with every plan — but a repo
    # that ships no versioned artifact must not be handed release-sweep items it
    # has no pipeline for.
    out_cfg = tmp_path / "llmlint.yml"
    doc = run(
        "--shape",
        "library",
        "--language",
        "python",
        "--llmlint-config",
        str(out_cfg),
    ).stdout

    assert "## Staged gates: the affected tier and the broader tier" in doc
    assert "- [ ] **The broader tier runs at exactly one lifecycle point.**" in doc

    assert "## Where the release sits relative to the broader tier" not in doc
    assert "**The broader tier's placement matches the release driver.**" not in doc
    assert "**The release re-gates nothing.**" not in doc
    assert "/assets/llmlint/releasing.llmlint.yml" not in out_cfg.read_text(
        encoding="utf-8"
    )


# The emitted config is a thin wrapper: every rule reaches the repo through a
# pinned plugin URL, so "what the config carries" is the union of the rules in
# the fragments it wires. Let llmlint answer that — `llmlint config` reports the
# effective merged rule set, the same resolution a consumer's run performs — so
# these tests never re-implement plugin resolution. The one thing they must
# substitute is the fetch: the pins name the raw-hosted copy of
# `assets/llmlint/<relpath>`, and the gate is offline and harness-free by
# design, so each pin is repointed at the very in-tree file that gets published
# there. A fragment that stops being wired, or a rule that stops being defined,
# both fail here.

LLMLINT = repo_llmlint()
requires_llmlint = pytest.mark.skipif(LLMLINT is None, reason=MISSING)

_PIN_PREFIX = (
    "https://raw.githubusercontent.com/nickderobertis/dero-skills/main/"
    "skills/bootstrap/create-repo/assets/llmlint/"
)
_PINNED_FRAGMENT_RE = re.compile(re.escape(_PIN_PREFIX) + r"(\S+?)@\d+")


def _localize_pins(config_path: Path, tmp_path: Path) -> Path:
    """Copy an emitted config with its fragment pins repointed in-tree.

    The relative path comes out of the emitted URL, so validate it before it
    becomes a filesystem path: only a plain path under the asset root is a
    fragment this skill publishes, and anything else is a composer bug worth
    failing on rather than a path to follow.
    """
    asset_root = SKILL_DIR / "assets" / "llmlint"

    def repoint(match: re.Match[str]) -> str:
        relpath = match.group(1)
        segments = relpath.split("/")
        assert not relpath.startswith("/"), f"pin is not relative: {relpath}"
        assert ".." not in segments, f"pin escapes the asset root: {relpath}"
        assert relpath.endswith(".yml"), f"pin is not a fragment: {relpath}"
        fragment = asset_root.joinpath(*segments)
        assert fragment.is_file(), f"config wires a missing fragment: {relpath}"
        return str(fragment)

    localized = tmp_path / f"{config_path.stem}.local.yml"
    localized.write_text(
        _PINNED_FRAGMENT_RE.sub(repoint, config_path.read_text(encoding="utf-8")),
        encoding="utf-8",
    )
    return localized


class MergedRule(TypedDict):
    """One rule as `llmlint config` reports it — what the judge is handed.

    Only the fields these tests read; llmlint reports more per rule.
    """

    name: str
    description: str
    relevance: str | None


def wired_rules(config_path: Path, tmp_path: Path) -> dict[str, MergedRule]:
    """Every judge rule an emitted llmlint config pulls in, by name.

    Asks llmlint to merge the config, so a rule counts as carried only when the
    config a consumer runs would reach it — and the value is the rule as the
    judge receives it, description included.
    """
    merged = subprocess.run(
        [LLMLINT, "config", "-c", str(_localize_pins(config_path, tmp_path))],
        capture_output=True,
        text=True,
    )
    assert merged.returncode == 0, (
        f"llmlint could not merge the emitted config:\n{merged.stderr}"
    )
    # The report is another tool's JSON, so a layout change should say so here
    # rather than surface as an opaque KeyError inside somebody's assertion.
    try:
        rules = {
            rule["name"]: rule for rule in json.loads(merged.stdout)["config"]["rules"]
        }
    except (KeyError, TypeError) as exc:
        raise AssertionError(
            f"`llmlint config` changed shape:\n{merged.stdout[:400]}"
        ) from exc
    assert rules, f"`llmlint config` merged no rules:\n{merged.stdout[:400]}"
    return rules


def wired_rule_names(config_path: Path, tmp_path: Path) -> set[str]:
    """The names of every judge rule an emitted llmlint config pulls in."""
    return set(wired_rules(config_path, tmp_path))


@requires_llmlint
def test_composed_configs_carry_the_staged_gate_rules(tmp_path):
    # The judge half of the staged model: the buildout tier checks the wiring
    # once at creation, the ongoing tier keeps later PRs from re-introducing a
    # second sweep.
    ongoing = tmp_path / "llmlint.yml"
    buildout = tmp_path / "llmlint.buildout.yml"
    result = run(
        "--shape",
        "library",
        "--language",
        "python",
        "--releasing",
        "--llmlint-config",
        str(ongoing),
        "--llmlint-buildout-config",
        str(buildout),
    )
    assert result.returncode == 0

    buildout_rules = wired_rule_names(buildout, tmp_path)
    assert "pr_gate_runs_the_affected_tier" in buildout_rules
    assert "broader_sweep_runs_at_exactly_one_lifecycle_point" in buildout_rules
    assert "required_checks_name_only_pr_context_jobs" in buildout_rules
    assert "broader_sweep_placement_matches_the_release_driver" in buildout_rules

    ongoing_rules = wired_rule_names(ongoing, tmp_path)
    assert "external_service_suite_stays_out_of_the_affected_tier" in ongoing_rules
    assert "no_second_broader_sweep_over_an_already_gated_commit" in ongoing_rules
    assert "release_does_not_regate_an_already_swept_commit" in ongoing_rules

    assert "pr_gate_runs_the_affected_tier" not in ongoing_rules
    assert "no_second_broader_sweep_over_an_already_gated_commit" not in buildout_rules


@requires_llmlint
def test_composed_configs_without_releasing_drop_the_release_sweep_rules(tmp_path):
    # The release-tied rules ride on the releasing fragments, so a repo that
    # ships no versioned artifact must not be judged against them — while the
    # always-composed ci rules still travel.
    ongoing = tmp_path / "llmlint.yml"
    buildout = tmp_path / "llmlint.buildout.yml"
    result = run(
        "--shape",
        "library",
        "--language",
        "python",
        "--llmlint-config",
        str(ongoing),
        "--llmlint-buildout-config",
        str(buildout),
    )
    assert result.returncode == 0

    buildout_rules = wired_rule_names(buildout, tmp_path)
    assert "pr_gate_runs_the_affected_tier" in buildout_rules
    assert "broader_sweep_placement_matches_the_release_driver" not in buildout_rules

    ongoing_rules = wired_rule_names(ongoing, tmp_path)
    assert "no_second_broader_sweep_over_an_already_gated_commit" in ongoing_rules
    assert "release_does_not_regate_an_already_swept_commit" not in ongoing_rules


# Two rules are deliberately NARROWER than their name suggests, because judging
# the property their name states would contradict guidance this skill ships:
# `references/project-graph.md` requires every root recipe to delegate to the
# orchestrator, and warns against inventing a package so a project can exist. A
# later edit that re-broadens either one puts the skill back in contradiction
# with itself, and the judged tier that would notice is non-deterministic and
# harness-bound — so the boundary is asserted here, on the rule text a consumer's
# merged config actually hands the judge.
#
# Each case pins BOTH sides of the line: the carve-out (so re-broadening fails)
# and the violation the rule was written to catch (so narrowing it into
# something that catches nothing fails too).
NARROWED_RULES = (
    pytest.param(
        "tool_output_is_signal",
        (
            "Judges the output a repository's OWN code produces",
            "only hands work to a build orchestrator",
            "is true whatever that tool prints",
        ),
        (
            "quiet on success (a single line or nothing)",
            "false when a script's or recipe's own output is noisy on success",
            "omits the cause or the fix",
        ),
        id="tool_output_is_signal",
    ),
    pytest.param(
        "projects_stay_in_one_uv_workspace",
        (
            "a unit that owns Python source together with its own dependency set",
            "not a build-graph project that only declares targets run over source "
            "rooted elsewhere",
        ),
        (
            "member of the root uv workspace",
            "commits a second `uv.lock`/`requirements.txt` for the same ecosystem",
            "reaches a sibling's source by a relative path import",
        ),
        id="projects_stay_in_one_uv_workspace",
    ),
)


@requires_llmlint
@pytest.mark.parametrize(("rule", "carve_outs", "still_catches"), NARROWED_RULES)
def test_narrowed_rules_keep_both_sides_of_their_line(
    tmp_path, rule, carve_outs, still_catches
):
    ongoing = tmp_path / "llmlint.yml"
    result = run(
        "--shape",
        "library",
        "--language",
        "python",
        "--llmlint-config",
        str(ongoing),
    )
    assert result.returncode == 0, result.stderr

    rules = wired_rules(ongoing, tmp_path)
    assert rule in rules, sorted(rules)
    # A rule states its scope across `description` and `relevance` — the judge
    # reads both — and it reads them as prose, so line wrapping is not part of the
    # claim: compare on normalised whitespace over the pair.
    stated = " ".join(
        f"{rules[rule]['description']} {rules[rule].get('relevance') or ''}".split()
    )

    for clause in carve_outs:
        assert clause in stated, (
            f"{rule} lost the carve-out {clause!r} — it is broad again, and now "
            "contradicts the project-graph guidance this skill ships"
        )
    for clause in still_catches:
        assert clause in stated, (
            f"{rule} lost {clause!r} — narrowed until it no longer catches what "
            "it was written for, which is worse than the contradiction"
        )


def test_a_composed_repository_receives_the_gh_session_bus_convention(tmp_path):
    # The composer refuses a repository with no AGENTS.md and tells the agent to copy
    # the template there, so that copy is where a repository's AGENTS.md starts.
    template = (SKILL_DIR / "assets" / "AGENTS.md.template").read_text(encoding="utf-8")
    repo = compose(tmp_path / "root", files={"AGENTS.md": template})
    config = repo / "llmlint.yml"
    plan = run("--shape", "cli", "--language", "rust", "--llmlint-config", str(config))
    assert plan.returncode == 0, plan.stderr

    agents = (repo / "AGENTS.md").read_text(encoding="utf-8")
    section = agents[agents.index("## Tests are context engineering") :]
    # AGENTS.md says when to read the convention; the section it links states it.
    assert "drives the real `gh`" in section
    assert "references/ci.md#tests-that-drive-the-real-gh" in section
    convention = plan.stdout.split("## Tests that drive the real `gh`", 1)[1]
    assert "`DBUS_SESSION_BUS_ADDRESS=disabled:`" in convention.split("\n## ", 1)[0]

    pinned = re.search(
        r"/assets/llmlint/base\.llmlint\.yml@(\d+)\b",
        config.read_text(encoding="utf-8"),
    )
    assert pinned, config.read_text(encoding="utf-8")
    fragment = (SKILL_DIR / "assets" / "llmlint" / "base.llmlint.yml").read_text(
        encoding="utf-8"
    )
    version = re.search(r"^version: (\d+)\.\d+\.\d+$", fragment, re.MULTILINE)
    assert version and version[1] == pinned[1]
    assert "  - name: real_gh_in_tests_starts_no_session_bus\n" in fragment
