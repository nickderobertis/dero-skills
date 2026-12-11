# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Audit a repository against the create-repo baseline invariants.

Usage:
    uv run --script scripts/check_repo_baseline.py [REPO_DIR]              # default: .
    uv run --script scripts/check_repo_baseline.py [REPO_DIR] --buildout   # + buildout tier

Stack-agnostic on purpose: this checks the invariants the create-repo skill
prescribes for *every* repository, regardless of language. Stack-specific gates
(ruff, biome, clippy, shellcheck, ...) belong in the repo's own `just check`,
not here.

Checks:
  * AGENTS.md exists at the repo root (the durable instruction layer).
  * AGENTS.md is reasonably terse (advisory WARN only): it is always-loaded
    context, so a file well past the soft line cap is a nudge to tighten the
    prose and push folder-scoped or rarely-relevant content into a nested
    AGENTS.md or a linked reference doc.
  * CLAUDE.md is a symlink that resolves to AGENTS.md (no drift).
  * .claude/settings.json exists and is valid JSON (the agent allowlist).
  * AGENTS.md records how the repo was composed from the skill's reference
    pieces (a `stack`/`composition` section, filled in — not the template
    placeholder), so "build up from the component pieces" is a written,
    auditable decision rather than a step quietly skipped.
  * The repo runs its targets through a monorepo orchestrator's project graph
    (advisory WARN only): `nx.json` is present and the gate recipes delegate to
    it. Every repo this skill stands up is a monorepo, but a repo bootstrapped
    before that mandate is guided onto the path rather than broken by it.
  * A justfile is present and defines the core command surface:
    bootstrap, check, test, lint, format, upgrade.
  * Required recipes have real bodies (no leftover `TODO` template
    placeholders) and `check` actually runs `test`.
  * An e2e signal exists: a `*e2e*` recipe, an `e2e/` test directory, or an
    explicit e2e statement in AGENTS.md (so skipping e2e is a deliberate,
    documented decision rather than a silent omission).
  * E2E realism (advisory WARN only): e2e-tier tests that import a mocking
    library are flagged, since a mocked "e2e" proves the mock, not the product.
    Realism can't be verified stack-agnostically, so this is a nudge, not a gate.
  * A coverage signal exists: a coverage tool/flag in the justfile, a coverage
    threshold in a config file, or an explicit coverage statement in AGENTS.md
    (coverage is a default gate, so dropping it must be a documented decision).
  * Typed packaging (Python): every `pyproject.toml` naming a pure-Python build
    backend (`hatchling.build`, `uv_build`, `setuptools.build_meta`,
    `flit_core.buildapi`, `pdm.backend`, `poetry.core.masonry.api`) ships a
    `py.typed` marker beside an `__init__.py` under its directory AND declares
    the `Typing :: Typed` classifier (in `[project].classifiers`, or for a
    `poetry.core.masonry.api` manifest whose `[project]` declares none,
    `[tool.poetry].classifiers` — the list poetry-core writes), so the wheel it publishes is typed for its
    consumers (PEP 561). Exempt: no `[build-system]`, a backend outside that set
    (maturin under any bindings), `[tool.uv] package = false`, the
    `Private :: Do Not Upload` classifier (read from the same two tables), or a
    declared name that is not a valid distribution name (an unrendered template).
    Not audited: a manifest under a `test`/`tests` directory, or one git ignores
    in a git work tree. Presence-only: it reads the tree and
    the manifest and never builds a wheel — the wheel-level proof is the repo's
    own gate (references/languages/python.md, the one statement of the invariant;
    the test suite holds this inventory and the checker's constants to it).
    Silent where no manifest qualifies, so a repo with no Python package is
    untouched.
  * Cargo build configuration (Rust): a repo holding any `Cargo.toml` carries a
    root `.cargo/config.toml` with `build.target-dir = "target"` (a string: one
    per-clone target directory every crate in the clone builds into, never
    shared across worktrees or repositories) and `profile.dev.debug = 1` (the
    integer "limited" level — line tables only for dev and test builds, `release`
    untouched; `true` or `"1"` is not it). The finding names the file, the key
    and the value expected. Silent where the repo has no `Cargo.toml`
    (references/languages/rust.md, the one statement of the contract).
  * A CI workflow exists under .github/workflows/ AND runs the gate
    (`just check`, or the composed CI/CD shape's `just ci-test`) — a workflow
    that never invokes the gate proves nothing.
  * A GitHub pull-request template exists (`.github/pull_request_template.md`,
    or the root/docs variants GitHub also renders) AND names both a What and a
    Why section — so every PR states the behavior change and its driver, not a
    walkthrough of the diff. An empty or unrelated file fails.
  * The session provisioner, when present, is correct: the session-setup script
    (at the path the SessionStart hook names; `scripts/session-setup.sh` by
    default) provisions `just` (a cloud image often ships the language runtime but not
    `just`, and has no version manager there to read `.tool-versions`) and is wired
    into the SessionStart hook. Optional, so silent when neither shipped nor wired.
  * The suppressions review comment is wired: a workflow under
    .github/workflows/ uses the `nickderobertis/notignored` action (outside a
    comment; in notignored's own repository, `uses: ./`), triggered on
    `pull_request`, with the `pull-requests: write` permission and the
    `fetch-depth: 0` checkout it needs to work, and the fork-PR skip guard that
    keeps it off the required-checks set. It posts every suppression a PR adds,
    so a high-level review sees the checks the change switched off.
  * A release pull request merges itself: a workflow under .github/workflows/
    that opens one (a step whose `run` invokes `release-plz release-pr` or the
    composed lockstep proposal step `scripts/release-propose.sh`, or a step
    using `release-plz/action` with `command: release-pr`) also arms
    auto-merge on it — a step running `gh pr merge` with `--auto`, or naming
    GitHub's `enablePullRequestAutoMerge`, in its own `run` or in a `just`
    recipe that `run` invokes. Otherwise a person has to merge every release.
    A repository that wants that on purpose records the opt-out phrase
    `references/releasing.md` defines in its AGENTS.md (case-insensitive,
    whitespace-normalised). Silent where no workflow opens a release PR.
  * The llmlint (LLM-judge) tier is set up: an `llmlint.yml` at the repo root
    that declares `plugins` (composed from rule fragments, not empty), a
    fallback-mode `oneharness.toml` (its `extends` chain followed) selecting the
    harness the pinless config drives (a primary plus a required `claude-code`
    fallback, bare or as a `claude-code:<variant>`), a `lint-llm` recipe and the diff-scoped
    `lint-llm-diff` recipe (the blocking PR check), an automated install
    (`scripts/setup-llmlint.sh`, or one beside the hook's session-setup script,
    wired into a SessionStart hook — directly or via `session-setup.sh`), and a
    CI workflow that invokes it. The tier runs OUTSIDE
    `just check` (it is non-deterministic) but is a required PR check.
  * llmlint is the repository's own (the contract in references/llmlint.md):
    no installer, recipe, Nx target, CI step or settings grant reaches the
    shared home install — a `uv tool install` of `llmlint-cli` without
    repository-local tool directories, a `$HOME/.local/bin` on llmlint's path,
    a recipe or target running a bare `llmlint` from PATH, or a bare
    `Bash(llmlint:*)` grant. Each is one ERROR whose fix is the migration
    recipe; the repository-local installer passes when its pin and gitignore
    entry are in place.
    Presence-only and deterministic: `audit()` never *runs* llmlint. (The `main`
    `--buildout` flag additionally composes and runs the one-time buildout tier —
    non-deterministic, so opt-in and never part of `audit()`; see run_buildout.)
  * onebudgetspec budgets are set up, in every repo whatever its recorded
    composition (budgets are part of the baseline; `compose_repo_plan.py
    --wiring <repo>` performs the setup step): onebudgetspec is pinned to one
    exact version and recorded in the lockfile; every `budgets.yaml` is reached
    by a target `check` runs — a project's file through a target of its owning
    `project.json` that `check` fans out over, the root file by an
    `onebudgetspec check` in a recipe `check` runs; and `llmlint.yml` adopts the
    budget rules, by the `@1`-pinned fragment URL or, in the repo that hosts the
    fragment, its in-tree path.
  * A copy of the GitHub Actions budget figures script
    (`scripts/actions-budget-figures.sh`, copied from this skill's
    `assets/budgets/`) is the one the skill released: its body matches its own
    `sha256` header line (else it was edited in place), its version and digest
    are an entry of `assets/budgets/actions-budget-figures.versions` (else it is
    unknown), and an older version than the source's is reported outdated
    (advisory WARN), naming both. Silent where the repo holds no copy.
  * The CI/CD shape (`compose_repo_plan.py --ci-cd`), in a repository carrying
    its `.github/governance.json` or a release workflow with a `publish` job:
    `.github/workflows/ci.yml` runs `lint` and one `test-<platform>` job per
    platform the record requires (`test-linux` always), each with
    `timeout-minutes: 30`; no workflow runs any other job on a pull request but
    a `visual-docs-<arch>` and `budgets`; a push to main runs only `budgets`;
    `budgets` is the released report action's one job, after every other CI job
    under `if: always()`, unfiltered, with the permissions it reads and posts
    with and the shape's report-only labels, and `.github/reporting/budgets.yaml`
    holds its own budget and `AGENTS.md` the budget policy; the root
    `budgets.yaml` registers the ten CI/CD budgets (`<name>-ci-check-time`,
    `-cd-job-time`, `-release-cycle-time`, `-ci-job-count`, `-cd-job-count`,
    `-release-read-requests`, `-pr-read-requests`, `-nx-cache-use`,
    `-cache-headroom`, `-gate-time`) and, when it
    runs `scripts/actions-budget-figures.sh`, the repository holds that copy;
    the governance record requires exactly `lint`, the test jobs and `budgets`.
    Whether it is strict is not checked: up-to-date branches are an opt-in.

These go past mere presence: a do-nothing CI file, a placeholder `test`
recipe, or a missing e2e tier are the parts most often skipped when the skill
is applied loosely, so the baseline fails on them rather than passing a repo
that only looks set up. Stack-specific depth (does e2e exercise real journeys?)
still belongs in the repo's own `just check`, not here.

Output is itself agent context, so it is minimal: on success it prints a single
line; on failure it prints only the failing invariants, each with a suggested
fix. Exit code is non-zero when any required invariant fails (ERROR); advisory
notes (WARN) never fail the run. Self-contained via PEP 723 so it runs in any
consuming repo with `uv run --script`.
"""

from __future__ import annotations

# llmlint: ignore-file[async_typed_clients_at_boundaries] the only external call is invoking
# the `llmlint` CLI binary as a subprocess for the opt-in --buildout tier; a CLI has no async
# typed client, and this is a stdlib-only PEP 723 script (dependencies = []). A synchronous
# subprocess is the correct, intentional client — same rationale as the `gh` call in
# setup_github_governance.py.

import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple, Protocol

# Recipes the skill's command surface must define.
REQUIRED_RECIPES = ("bootstrap", "check", "test", "lint", "format", "upgrade")

# Advisory soft cap on the root AGENTS.md. It is always-loaded context — every
# session reads it — so its length is a standing tax on the context budget. This
# is a nudge (WARN, never fails), set well above a terse, complete instruction
# layer so it only flags a file that has accreted folder-scoped or
# rarely-relevant prose better off in a nested AGENTS.md or a linked reference.
AGENTS_MD_MAX_LINES = 250

# The command that proves the artifact. CI must invoke it, and `check` is where
# the full gate (including e2e) is composed.
GATE_COMMAND = "just check"
# What each test job of the composed CI/CD shape runs instead: the gate's tests over
# the affected projects, with formatting and lint in its `lint` job (references/ci.md).
CI_SHAPE_GATE_COMMAND = "just ci-test"

# A justfile recipe header starts at column 0 with an identifier, may take
# parameters (including defaulted ones like `base="origin/main"`), and ends in a
# single ':'. Assignments (`name := value`) are excluded via the negative
# lookahead — the ':' before '=' fails `(?!=)` — so only the terminating recipe
# colon matches. The parameter span allows '=' so a defaulted parameter does not
# hide the recipe (it must, or e.g. `lint-llm-diff base="origin/main":` is missed).
# A leading '@' is just's quiet-recipe prefix (`@lint-llm-diff *args:`), not part
# of the name.
RECIPE_RE = re.compile(r"^@?([A-Za-z_][A-Za-z0-9_-]*)[^\n:]*:(?!=)")

JUSTFILE_NAMES = ("justfile", "Justfile", ".justfile")

# The monorepo orchestrator's project-graph manifest. Every repo this skill
# stands up runs its targets through one, so a change pays only for the projects
# it can reach (references/project-graph.md).
PROJECT_GRAPH_FILES = ("nx.json",)

# The command word of an orchestrator invocation: `nx` run directly, by path
# (`node_modules/.bin/nx`) or through a package runner (`bunx nx`, `pnpm exec
# nx`), or a repository script named for it (`scripts/nx.sh`,
# `scripts/nx-affected.sh`). It must stand as a word of its own, so `nx.json`,
# `onyx` or `scripts/nxfoo.sh` are not one. Justfile variables are expanded
# before this is read (`parse_just_recipe_details`), so `{{nx}}` holding one of
# these counts too.
ORCHESTRATOR_INVOKER_RE = re.compile(
    r"(?<![^\s\"'(=;&|@`])(?:[\w.-]*/)*(?:nx(?:-[\w.-]+)?\.sh|nx)(?=$|[\s\"');&|`])"
)

# The subcommands that fan targets out over the graph. An invocation carrying a
# `-t/--targets` list delegates too, whatever its subcommand slot holds — a
# justfile `{{ if ... }}` expression or a shell array expansion picks the
# subcommand at run time.
ORCHESTRATOR_SUBCOMMANDS = frozenset({"affected", "run-many", "run"})

# A `-t/--target(s)` flag, standing as a word of its own; its list follows.
ORCHESTRATOR_TARGETS_FLAG_RE = re.compile(r"(?<![\w-])(?:-t|--targets?)(?:=|\s+)")

# Shell control operators and redirections (`2>&1`, `>>"$log"`): a target
# list ends where the next command or a redirection begins.
SHELL_OPERATORS = frozenset({"&&", "||", "|", ";", "&"})
SHELL_REDIRECT_RE = re.compile(r"\d*[<>]")

# A justfile assignment whose value is one quoted string (`nx := "pnpm exec nx"`),
# the shape a recipe body's `{{nx}}` is expanded from. A value built from an
# expression (`"--exclude=" + NAME`, a backtick) is left unexpanded.
JUST_STRING_ASSIGNMENT_RE = re.compile(
    r"""^(?:export\s+)?([A-Za-z_][A-Za-z0-9_-]*)\s*:=\s*(?:"([^"\\]*)"|'([^']*)')\s*(?:#.*)?$"""
)

# The recipes that make up the gate; the project-graph check asks whether any of
# them (or a recipe it depends on) runs targets through the orchestrator.
GATE_RECIPES = ("check", "test", "lint")

# llmlint config filenames (llmlint discovers `llmlint.yml`/`.yaml`, plain or
# dot-prefixed). The repo's root config is the composed LLM-judge tier.
LLMLINT_CONFIG_NAMES = (
    "llmlint.yml",
    "llmlint.yaml",
    ".llmlint.yml",
    ".llmlint.yaml",
)

# oneharness config filenames (oneharness discovers `oneharness.toml` or the
# dot-prefixed form, upward from the working directory). It selects the harness/
# model llmlint drives, since the composed `llmlint.yml` pins none.
ONEHARNESS_CONFIG_NAMES = (
    "oneharness.toml",
    ".oneharness.toml",
)

# Case-insensitive marker that a recipe body is still the unfilled template.
PLACEHOLDER_RE = re.compile(r"\bTODO\b", re.IGNORECASE)

# Mocking-library signals. An e2e test that imports one of these may be mocking
# the very boundary it should exercise for real — the fast-and-mocked failure
# mode. Stack-agnostic: spans Python (unittest.mock, monkeypatch, pytest-mock,
# @patch), JS/TS (vi.mock, jest.mock, sinon, nock), and others (mockito). Used
# only for an advisory WARN, so a stub of a genuinely external third party (the
# one sanctioned use) costing a nudge is an acceptable trade. The `mock` package is
# matched as Python imports it (`from mock import ...`, `import mock`), so prose
# naming something `mock-server/...` is not read as an import.
MOCK_RE = re.compile(
    r"unittest\.mock|from\s+mock(?:\.\w+)*\s+import\b|import\s+mock\b(?![-/])|"
    r"\bMagicMock\b|\bmonkeypatch\b|"
    r"pytest[_-]mock|\bmocker\b|@patch\b|\bvi\.mock\b|\bjest\.mock\b|\bsinon\b|"
    r"\bnock\b|\bmockito\b",
    re.IGNORECASE,
)

# Source suffixes worth scanning for e2e realism, and vendor/build directories
# never worth descending into.
E2E_SOURCE_SUFFIXES = (".py", ".ts", ".tsx", ".js", ".mjs", ".rs", ".go", ".rb", ".sh")
SKIP_DIRS = frozenset(
    {
        ".git",
        "node_modules",
        "target",
        "dist",
        "build",
        ".venv",
        "venv",
        "__pycache__",
        ".tox",
        ".mypy_cache",
        ".ruff_cache",
        ".pytest_cache",
    }
)

# A coverage signal: a coverage tool or threshold flag in the justfile / a
# config file, or the word "coverage" documenting the decision in AGENTS.md.
# Stack-agnostic on purpose — it spans pytest-cov, Vitest/c8/nyc, cargo-llvm-cov,
# tarpaulin, kcov/bashcov — so it forces coverage to be a *named* decision, not
# the specific 95% number (that is prescribed in the references and SKILL.md).
COVERAGE_RE = re.compile(
    r"--cov|cov-fail-under|coverage|fail[_-]under|llvm-cov|tarpaulin|"
    r"\bnyc\b|\bc8\b|kcov|bashcov",
    re.IGNORECASE,
)

# Config files that commonly declare a coverage threshold.
COVERAGE_CONFIG_NAMES = (
    "pyproject.toml",
    "setup.cfg",
    "tox.ini",
    ".coveragerc",
    "package.json",
    "vitest.config.ts",
    "vitest.config.js",
    "vite.config.ts",
    "vite.config.js",
    "jest.config.js",
    "jest.config.ts",
    "Cargo.toml",
)

# The build backends the typed-packaging invariant (references/languages/python.md)
# holds, verbatim from it; the test suite fails when the two drift. The name says
# "held", not "pure Python": setuptools can drive a compiled extension too, and
# such a wheel still ships importable packages that owe the marker.
POETRY_BACKEND = "poetry.core.masonry.api"
TYPED_PACKAGING_BACKENDS = frozenset(
    {
        "hatchling.build",
        "uv_build",
        "setuptools.build_meta",
        "flit_core.buildapi",
        "pdm.backend",
        POETRY_BACKEND,
    }
)

# The trove classifier a typed distribution declares, and the one that marks a
# manifest as never published (so nothing installs it and typing it buys nothing).
TYPED_CLASSIFIER = "Typing :: Typed"
PRIVATE_CLASSIFIER = "Private :: Do Not Upload"

# The marker file PEP 561 has a wheel carry inside each typed package.
TYPED_MARKER = "py.typed"

# Test trees are never what the wheel ships, so a `py.typed` found under one sits
# beside test helpers rather than the distributed package and does not count, and
# a manifest under one is a fixture or golden, not a distribution the repo ships.
TEST_DIR_NAMES = frozenset({"test", "tests"})

# A valid distribution name (the PyPA core-metadata name rule): ASCII letters,
# digits, `.`, `_` and `-`, beginning and ending with a letter or digit. A
# manifest whose name breaks it — a template's `@@NAME@@` or `{{ name }}` — is
# not one any build would publish, so the invariant does not hold it.
DISTRIBUTION_NAME_RE = re.compile(r"[A-Z0-9](?:[A-Z0-9._-]*[A-Z0-9])?", re.IGNORECASE)

# The cargo build configuration every Rust repository carries, verbatim from
# references/languages/rust.md (the test suite fails when the two drift). Each
# value is held by type as well as equality: `debug = true` is cargo's level 2,
# not the integer 1 it equals in Python.
CARGO_MANIFEST = "Cargo.toml"
CARGO_CONFIG = ".cargo/config.toml"


class CargoBuildKey(NamedTuple):
    """One key of the contract: its table path in ``CARGO_CONFIG`` and its value."""

    path: tuple[str, ...]
    expected: object

    @property
    def dotted(self) -> str:
        return ".".join(self.path)

    @property
    def table(self) -> tuple[str, ...]:
        return self.path[:-1]

    @property
    def name(self) -> str:
        return self.path[-1]


CARGO_BUILD_KEYS = (
    CargoBuildKey(("build", "target-dir"), "target"),
    CargoBuildKey(("profile", "dev", "debug"), 1),
)

# An AGENTS.md heading that records how the repo was built up from the skill's
# reference axes (product shape + language(s) + cross-cutting/intersection
# references, plus what was excluded and why).
COMPOSITION_HEADING_RE = re.compile(r"\b(composition|composed|stack)\b", re.IGNORECASE)

# An unfilled `<...>` angle-bracket placeholder left over from a template
# section (the AGENTS.md template marks fill-in spots with `<like this>`).
ANGLE_PLACEHOLDER_RE = re.compile(r"<[^>\n]+>")

# Markdown text whose `<...>` is literal rather than a fill-in spot: an inline code
# span (a path or URL template such as `apps/<app>/`, which may wrap across
# lines) and an HTML comment. Both are removed before placeholders are sought.
CODE_SPAN_RE = re.compile(r"(`+)(?:(?!\1)[\s\S])+?\1")
HTML_COMMENT_RE = re.compile(r"<!--[\s\S]*?-->")

# GitHub renders a default pull-request template from a file named
# pull_request_template.* (case-insensitive, .md/.txt/extensionless) in the repo
# root, .github/, or docs/ — or from any file inside a PULL_REQUEST_TEMPLATE/
# directory in one of those locations (the multi-template form).
PR_TEMPLATE_DIRS = ("", ".github", "docs")
PR_TEMPLATE_STEM = "pull_request_template"

# The two required sections of the skill's PR template. Word-boundary and
# case-insensitive so "## What changed" / "Why" both count without prescribing
# the exact heading text; the third section ("Additional info") is optional and
# is deliberately not required.
PR_WHAT_RE = re.compile(r"\bwhat\b", re.IGNORECASE)
PR_WHY_RE = re.compile(r"\bwhy\b", re.IGNORECASE)

# The suppressions review comment: the notignored action, however it is pinned
# (the floating `@v0` major tag the skill templates, or an exact `@v0.1.11`).
NOTIGNORED_ACTION_RE = re.compile(r"uses:\s*nickderobertis/notignored@")

# notignored's own repository dogfoods the action built from the branch under
# review (`uses: ./`), which runs it exactly as the published ref would. That
# spelling counts only where the root `action.yml` is the notignored action.
LOCAL_ACTION_RE = re.compile(r"""uses:\s*(["']?)\./?\1\s*$""", re.MULTILINE)
ACTION_MANIFEST_NAMES = ("action.yml", "action.yaml")
NOTIGNORED_ACTION_NAME_RE = re.compile(
    r"""^name:\s*(["']?)notignored\1\s*(?:#.*)?$""", re.MULTILINE
)

# A YAML comment: a whole-line one, or a `#` after whitespace ending a line's
# content. Comment text configures nothing, so it is dropped before any of the
# workflow's properties are read.
YAML_COMMENT_RE = re.compile(r"(?:^|\s)#.*$", re.MULTILINE)

# What the action needs to do its job, and what keeps it off the required set:
#   * a `pull_request` trigger — the comment only exists on a pull request, so a
#     workflow wired to `push` alone would never post one;
#   * `pull-requests: write` — the token upserts the sticky comment;
#   * `fetch-depth: 0` — the scan diffs against the base branch, which a shallow
#     checkout omits, so without it the comment reports nothing;
#   * the fork guard — a fork's read-only token cannot upsert, so the job skips
#     there rather than failing on something the contributor cannot fix.
NOTIGNORED_COMMENT_PERM_RE = re.compile(r"pull-requests:\s*write")
NOTIGNORED_FULL_HISTORY_RE = re.compile(r"fetch-depth:\s*0\b")
NOTIGNORED_FORK_GUARD_RE = re.compile(
    r"head\.repo\.full_name\s*==\s*github\.repository"
    r"|github\.repository\s*==\s*[^\n]*head\.repo\.full_name"
)


# The opt-out a repository writes in its AGENTS.md to keep a person merging its
# release pull request. A contract shared with every repository that records it,
# defined once in references/releasing.md (the test suite holds the two equal).
RELEASE_PR_CHECKPOINT_PHRASE = "the release PR is a human checkpoint"

# A workflow step that opens a release pull request: release-plz's CLI, the composed
# lockstep proposal step, or release-plz's action run with `command: release-pr`.
RELEASE_PR_RUN_RE = re.compile(
    r"\brelease-plz\s+release-pr\b|\bscripts/release-propose\.sh\b"
)
RELEASE_PLZ_ACTION_RE = re.compile(r"^\s*release-plz/action(?:@|$)")
RELEASE_PR_COMMAND_RE = re.compile(
    r"""^\s*command:\s*(["']?)release-pr\1\s*$""", re.MULTILINE
)

# Arming auto-merge: `gh pr merge … --auto` within one command, or the GraphQL
# mutation behind it named outright.
GH_PR_MERGE_RE = re.compile(r"\bgh\s+pr\s+merge\b([^\n;&|]*)")
AUTO_FLAG_RE = re.compile(r"(?<!\S)--auto(?:=true)?(?!\S)")
AUTO_MERGE_MUTATION_RE = re.compile(r"\benablePullRequestAutoMerge\b")
JUST_INVOCATION_RE = re.compile(r"(?<![\w-])just\s+((?:-\S+\s+)*)([A-Za-z_][\w-]*)")


@dataclass
class Finding:
    level: str  # "OK" | "WARN" | "ERROR"
    message: str
    fix: str = field(default="")  # suggested action, shown only for non-OK findings


def parse_just_recipes(text: str) -> set[str]:
    """Return the set of recipe names defined in justfile ``text``."""
    recipes: set[str] = set()
    for line in text.splitlines():
        if not line or line[0] in (" ", "\t", "#"):
            # Recipe bodies are indented; comments and blanks are not headers.
            continue
        match = RECIPE_RE.match(line)
        if match:
            recipes.add(match.group(1))
    return recipes


@dataclass
class Recipe:
    """A parsed justfile recipe: its dependency list and its body lines."""

    name: str
    deps: list[str] = field(default_factory=list)
    body: list[str] = field(default_factory=list)


def parse_just_recipe_details(text: str) -> dict[str, Recipe]:
    """Parse ``text`` into recipes keyed by name, with deps and body lines.

    Dependencies are the whitespace-separated tokens after the header ``:``
    (inline comments stripped). The body is the following indented lines, with
    blanks and surrounding whitespace removed. This is intentionally a light
    parser: it captures enough to tell a filled-in recipe from a placeholder
    and to see whether ``check`` wires in ``test``, not to emulate just.

    Body lines have each ``{{name}}`` of a variable assigned one quoted string
    expanded to its value, so ``nx := "pnpm exec nx"`` with ``{{nx}} affected -t test`` reads
    as the invocation it runs. Any other interpolation is left as written.
    """
    variables = {
        match.group(1): match.group(2) if match.group(2) is not None else match.group(3)
        for match in map(JUST_STRING_ASSIGNMENT_RE.match, text.splitlines())
        if match
    }

    def expand(line: str) -> str:
        return re.sub(
            r"\{\{\s*([A-Za-z_][A-Za-z0-9_-]*)\s*\}\}",
            lambda m: variables.get(m.group(1), m.group(0)),
            line,
        )

    recipes: dict[str, Recipe] = {}
    current: Recipe | None = None
    for line in text.splitlines():
        if line and line[0] not in (" ", "\t"):
            if line[0] == "#":
                current = None
                continue
            match = RECIPE_RE.match(line)
            if match:
                after = line.split(":", 1)[1].split("#", 1)[0]
                current = Recipe(name=match.group(1), deps=after.split())
                recipes[current.name] = current
            else:
                current = None  # assignment or other non-recipe line
        elif current is not None and line.strip():
            current.body.append(expand(line.strip()))
    return recipes


def recipe_lines(details: dict[str, Recipe], name: str) -> list[str]:
    """``name``'s body lines plus, transitively, those of the recipes it depends on.

    A gate recipe often delegates through a dependency (``check: lint test``), so
    looking only at its own body would miss the command that does the work.
    Dependency tokens can carry just's call syntax for arguments (``(gate tier)``),
    so brackets are stripped and only tokens naming a real recipe are followed.
    """
    lines: list[str] = []
    seen: set[str] = set()
    pending = [name]
    while pending:
        current = pending.pop()
        recipe = details.get(current)
        if recipe is None or current in seen:
            continue
        seen.add(current)
        lines += recipe.body
        pending += [dep.strip("()[]{},'\"") for dep in recipe.deps]
    return lines


def orchestrator_invocations(line: str) -> list[str]:
    """The argument text of each orchestrator invocation in ``line``.

    Each runs from just after its command word to the next invocation, so a line
    chaining several with ``&&`` yields each one's arguments rather than only the
    first's.
    """
    starts = list(ORCHESTRATOR_INVOKER_RE.finditer(line))
    return [
        line[match.end() : nxt.start() if nxt else len(line)]
        for match, nxt in zip(starts, [*starts[1:], None])
    ]


def _target_list(args: str) -> set[str]:
    """The targets named by every ``-t/--targets`` flag in invocation ``args``."""
    targets: set[str] = set()
    for flag in ORCHESTRATOR_TARGETS_FLAG_RE.finditer(args):
        for token in args[flag.end() :].split():
            if (
                token.startswith("-")
                or token.rstrip(";") in SHELL_OPERATORS
                or SHELL_REDIRECT_RE.match(token)
            ):
                break  # the target list ends at the next flag, command or redirect
            names = token.strip("\"'")
            targets.update(part for part in names.rstrip(";").split(",") if part)
            if token.endswith(";"):
                break
    return targets


def orchestrator_targets(line: str) -> set[str]:
    """The target names the orchestrator invocations in ``line`` fan out over.

    Both spellings Nx accepts are unpacked: the space-separated list (``-t lint
    test``) and the comma-separated one (``--targets=lint,test``). Every
    invocation on the line counts, whatever its subcommand slot holds.
    """
    return {
        target
        for args in orchestrator_invocations(line)
        for target in _target_list(args)
    }


def delegates_to_orchestrator(line: str) -> bool:
    """Whether ``line`` runs targets through the orchestrator's project graph.

    An invocation delegates when its first argument is a fan-out subcommand
    (``affected``, ``run-many``, ``run``) or when it carries a target list, which
    covers a subcommand chosen by an expression at run time.
    """
    return any(
        (args.split() or [""])[0] in ORCHESTRATOR_SUBCOMMANDS or _target_list(args)
        for args in orchestrator_invocations(line)
    )


def find_justfile(repo: Path) -> Path | None:
    for name in JUSTFILE_NAMES:
        candidate = repo / name
        if candidate.is_file():
            return candidate
    return None


def check_agents_md(repo: Path) -> list[Finding]:
    if (repo / "AGENTS.md").is_file():
        return [Finding("OK", "AGENTS.md present")]
    return [
        Finding(
            "ERROR",
            "missing AGENTS.md (the durable instruction layer)",
            "create AGENTS.md at the repo root (see the create-repo skill's "
            "assets/AGENTS.md.template)",
        )
    ]


def check_agents_length(repo: Path) -> list[Finding]:
    """Advise (never fail) when the root AGENTS.md has grown too long.

    AGENTS.md is read every session, so length is a standing context-budget tax.
    The skill prescribes terse, pithy language, with folder-scoped rules pushed
    into nested AGENTS.md files and content that is neither always relevant nor
    cleanly scoped to one folder moved into a reference doc linked from
    AGENTS.md. This is a WARN, not an ERROR — the right bar is judgment, not a
    line count — but a file well past the cap is a reliable signal to tighten.
    """
    agents = repo / "AGENTS.md"
    if not agents.is_file():
        # Absence is already an ERROR from check_agents_md; don't pile on.
        return []
    lines = len(agents.read_text(encoding="utf-8").splitlines())
    if lines > AGENTS_MD_MAX_LINES:
        return [
            Finding(
                "WARN",
                f"AGENTS.md is {lines} lines — it is always-loaded context, so "
                "keep it terse",
                "tighten the prose; move folder-scoped rules into a nested "
                "AGENTS.md and content that is not always relevant into a "
                "reference doc linked from AGENTS.md",
            )
        ]
    return [Finding("OK", "AGENTS.md is reasonably terse")]


def check_claude_symlink(repo: Path) -> list[Finding]:
    claude = repo / "CLAUDE.md"
    if not claude.is_symlink():
        if claude.exists():
            return [
                Finding(
                    "ERROR",
                    "CLAUDE.md is a regular file, not a symlink to AGENTS.md",
                    "rm CLAUDE.md && ln -s AGENTS.md CLAUDE.md",
                )
            ]
        return [
            Finding(
                "ERROR",
                "missing CLAUDE.md symlink",
                "ln -s AGENTS.md CLAUDE.md",
            )
        ]
    target = (claude.parent / claude.readlink()).resolve()
    if target == (repo / "AGENTS.md").resolve():
        return [Finding("OK", "CLAUDE.md is a symlink to AGENTS.md")]
    return [
        Finding(
            "ERROR",
            f"CLAUDE.md symlink points to {target}, not AGENTS.md",
            "ln -sf AGENTS.md CLAUDE.md",
        )
    ]


def check_claude_settings(repo: Path) -> list[Finding]:
    settings = repo / ".claude" / "settings.json"
    if not settings.is_file():
        return [
            Finding(
                "ERROR",
                "missing .claude/settings.json (agent permission allowlist)",
                "add .claude/settings.json with a narrow permissions.allow list "
                "(see assets/claude-settings.json.template)",
            )
        ]
    try:
        json.loads(settings.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [
            Finding(
                "ERROR",
                f".claude/settings.json is not valid JSON ({exc.msg} at line {exc.lineno})",
                "fix the JSON syntax in .claude/settings.json",
            )
        ]
    return [Finding("OK", ".claude/settings.json present and valid")]


def check_justfile(repo: Path) -> list[Finding]:
    justfile = find_justfile(repo)
    if justfile is None:
        return [
            Finding(
                "ERROR",
                "no justfile (the skill's default command runner)",
                "add a justfile with the standard recipes "
                "(see assets/justfile.template)",
            )
        ]
    name = justfile.name
    findings = [Finding("OK", f"{name} present")]
    details = parse_just_recipe_details(justfile.read_text(encoding="utf-8"))

    missing = [r for r in REQUIRED_RECIPES if r not in details]
    if missing:
        joined = ", ".join(missing)
        findings.append(
            Finding(
                "ERROR",
                f"{name} missing required recipe(s): {joined}",
                f"add recipe(s) to the {name}: {joined}",
            )
        )
    else:
        findings.append(Finding("OK", "justfile defines the full command surface"))

    # A required recipe that still carries a TODO placeholder body was copied
    # from the template but never filled in — the gate would pass while doing
    # nothing.
    placeholder = sorted(
        r
        for r in REQUIRED_RECIPES
        if r in details and any(PLACEHOLDER_RE.search(line) for line in details[r].body)
    )
    if placeholder:
        joined = ", ".join(placeholder)
        findings.append(
            Finding(
                "ERROR",
                f"{name} recipe(s) still hold template placeholders: {joined}",
                f"replace the TODO bodies with real commands: {joined}",
            )
        )

    # `check` is the full gate, so it must actually run the test suite — either
    # as a dependency (`check: ... test`) or by invoking it in the body.
    check = details.get("check")
    if check is not None and "test" in details:
        # Either directly (a dependency or `just test`) or by handing the
        # `test` target to the orchestrator, which is how a delegating gate
        # recipe runs the suite (references/project-graph.md).
        runs_test = (
            "test" in check.deps
            or any("just test" in line for line in check.body)
            or any("test" in orchestrator_targets(line) for line in check.body)
        )
        if not runs_test:
            findings.append(
                Finding(
                    "ERROR",
                    "`check` does not run `test` (tests are absent from the gate)",
                    "make `check` depend on `test`, e.g. `check: lint test`",
                )
            )

    return findings


def check_project_graph(repo: Path) -> list[Finding]:
    """Advise (never fail) when the repo does not run its targets through a graph.

    Every repo this skill stands up is a monorepo: laid out as a set of projects
    with an orchestrator running their targets, so a change pays only for the
    projects it can reach. This is deliberately a WARN — a repo bootstrapped
    before that mandate should be guided onto the path, not broken by it — and it
    is a single finding either way, because a missing graph and a root command
    surface that bypasses it are one gap seen from two sides.

    The bar here is a floor, not the reference's full rule: a graph plus *any one*
    gate recipe reaching it clears the check. Whether every recipe delegates, and
    whether the projects are split well, is a judgment the references teach and a
    reviewer (or the llmlint tier) makes — not something this stack-agnostic,
    advisory check can decide.
    """
    has_graph = any((repo / name).is_file() for name in PROJECT_GRAPH_FILES)
    justfile = find_justfile(repo)
    delegates = False
    if justfile is not None:
        details = parse_just_recipe_details(justfile.read_text(encoding="utf-8"))
        delegates = any(
            delegates_to_orchestrator(line)
            for name in GATE_RECIPES
            for line in recipe_lines(details, name)
        )
    if has_graph and delegates:
        return [Finding("OK", "project graph present and reached by the gate")]

    # Name the half that is missing, and offer only the step that half needs: a
    # repo that already has nx.json should not be told to add it.
    add_graph = (
        "add nx.json and a project definition per unit — splitting each slow or "
        "external-service-touching test tier into a project of its own, so an "
        "unrelated change skips it"
    )
    delegate = (
        "point the root `just check`/`test`/`lint` recipes at `nx affected` (what "
        "a change pays for) and `nx run-many` (the full sweep) instead of running "
        "the whole tree by hand"
    )
    if not has_graph and not delegates:
        gap = "no project graph (no nx.json) and no gate recipe that runs one"
        fix = f"{add_graph}, then {delegate}"
    elif not has_graph:
        gap = "no project graph (no nx.json) for the gate recipes to run"
        fix = add_graph
    else:
        gap = "the gate recipes bypass the project graph (none runs the orchestrator)"
        fix = delegate
    return [
        Finding(
            "WARN",
            f"{gap} — this baseline expects every repo to be a monorepo: run its "
            "targets through a monorepo orchestrator (Nx) and aggressively "
            "modularize its tests and its code into projects behind it, so a "
            "change pays only for the projects it can reach. The create-repo "
            "skill's references/project-graph.md teaches the layout.",
            fix,
        )
    ]


def check_e2e(repo: Path) -> list[Finding]:
    """Require a deliberate e2e decision: real coverage or a documented opt-out.

    E2E is the part most often dropped silently. This does not (and cannot,
    stack-agnostically) verify that e2e tests exercise real journeys; it only
    forces e2e to be a *named* part of the repo — a recipe, an `e2e/` test
    tree, or an explicit statement in AGENTS.md explaining the coverage or why
    it does not apply (e.g. a pure library with no user-facing journey).
    """
    justfile = find_justfile(repo)
    if justfile is not None:
        recipes = parse_just_recipes(justfile.read_text(encoding="utf-8"))
        if any("e2e" in r.lower() for r in recipes):
            return [Finding("OK", "e2e recipe present")]

    if (repo / "e2e").is_dir() or (repo / "tests" / "e2e").is_dir():
        return [Finding("OK", "e2e test directory present")]

    agents = repo / "AGENTS.md"
    if agents.is_file():
        text = agents.read_text(encoding="utf-8").lower()
        if "e2e" in text or "end-to-end" in text:
            return [Finding("OK", "AGENTS.md documents the e2e decision")]

    return [
        Finding(
            "ERROR",
            "no e2e signal (recipe, e2e/ directory, or AGENTS.md statement)",
            "add a `test-e2e` recipe wired into `just check`, or state in "
            "AGENTS.md what e2e covers or why it does not apply",
        )
    ]


def _iter_e2e_test_files(repo: Path):
    """Yield source files in the e2e tier: under an ``e2e/`` dir or e2e-named.

    Bounded on purpose — skips vendor/build trees and non-source suffixes — so it
    stays fast in a large repo and only ever looks at hand-written test code.
    """
    for path in repo.rglob("*"):
        rel_parts = path.relative_to(repo).parts
        if any(part in SKIP_DIRS for part in rel_parts):
            continue
        if not path.is_file() or path.suffix not in E2E_SOURCE_SUFFIXES:
            continue
        in_e2e_dir = any(part.lower() == "e2e" for part in rel_parts[:-1])
        if in_e2e_dir or "e2e" in path.name.lower():
            yield path


def check_e2e_realism(repo: Path) -> list[Finding]:
    """Advisory WARN when e2e-tier tests import a mocking library.

    A mocked "e2e" proves the mock, not the product — the fast-and-mocked failure
    mode the skill warns against. Whether a given mock is legitimate (a genuinely
    external third party, which belongs in the live tier) cannot be judged
    stack-agnostically, so this never fails the gate; it is a nudge to confirm the
    e2e suite drives the *real* boundary the way a user does. Files outside the
    e2e tier are not scanned — unit tests may mock freely.
    """
    mock_files: list[str] = []
    for path in _iter_e2e_test_files(repo):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if MOCK_RE.search(text):
            mock_files.append(path.relative_to(repo).as_posix())
    if not mock_files:
        return []
    mock_files.sort()
    shown = ", ".join(mock_files[:5])
    if len(mock_files) > 5:
        shown += f" (+{len(mock_files) - 5} more)"
    return [
        Finding(
            "WARN",
            f"e2e-tier test(s) import a mocking library: {shown}",
            "confirm these drive the real boundary (subprocess, real local "
            "server/DB, real temp files), not a mock of the layer under test; "
            "mock only a genuinely external third party, gated to the live tier",
        )
    ]


def check_coverage(repo: Path) -> list[Finding]:
    """Require a deliberate coverage decision: enforced in the gate, or opted out.

    The create-repo skill makes coverage a *default* gate (95% line coverage,
    enforced in `just check`) rather than an opt-in vanity metric — a repo that
    ships behavior its tests never execute has a hole, and the number makes it
    visible. Like the e2e check, this is stack-agnostic, so it cannot verify the
    threshold value; it only forces coverage to be a *named* part of the repo: a
    coverage tool/flag in the justfile, a coverage config, or an explicit
    statement in AGENTS.md (the documented lower bar or why coverage tooling
    doesn't fit this stack). Silent omission is what it catches.
    """
    justfile = find_justfile(repo)
    if justfile is not None and COVERAGE_RE.search(
        justfile.read_text(encoding="utf-8")
    ):
        return [Finding("OK", "coverage enforced in the command surface")]

    for name in COVERAGE_CONFIG_NAMES:
        cfg = repo / name
        if cfg.is_file() and COVERAGE_RE.search(cfg.read_text(encoding="utf-8")):
            return [Finding("OK", f"coverage configured in {name}")]

    agents = repo / "AGENTS.md"
    if agents.is_file() and "coverage" in agents.read_text(encoding="utf-8").lower():
        return [Finding("OK", "AGENTS.md documents the coverage decision")]

    return [
        Finding(
            "ERROR",
            "no coverage signal (recipe/flag, config threshold, or AGENTS.md statement)",
            "enforce coverage in `just check` (e.g. pytest --cov-fail-under=95, "
            "Vitest coverage.thresholds, the merge of Rust coverage units at its floor), or "
            "state in AGENTS.md the coverage bar or why it does not apply",
        )
    ]


def _walk_tree(root: Path):
    """Yield ``(directory, dirnames, filenames)`` under ``root``, pruning SKIP_DIRS.

    ``os.walk`` with in-place pruning so a vendored tree or virtualenv is never
    descended into, not merely filtered out after the fact — the difference
    between a fast walk and one that enumerates ``node_modules``.
    """
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        yield Path(dirpath), dirnames, filenames


class GitIgnored(NamedTuple):
    """What git ignores under a repo, or why it could not say.

    ``entries`` are repo-relative paths, a wholly ignored directory once with a
    trailing ``/``. It is ``None`` outside a git work tree, where git is not
    installed, or when git failed — ``problem`` then carries git's own error.
    """

    entries: frozenset[str] | None
    problem: str | None = None

    def covers(self, rel: str) -> bool:
        """Whether git ignores the file at repo-relative ``rel``."""
        return self.entries is not None and (
            rel in self.entries
            or any(rel.startswith(e) for e in self.entries if e.endswith("/"))
        )


def git_ignored(repo: Path) -> GitIgnored:
    """Ask ``git ls-files`` which untracked paths under ``repo`` it ignores.

    A tracked file is never in the answer, whatever the ignore patterns say, as
    for git itself; neither is a submodule's content, which git does not walk.
    """
    try:
        inside = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--is-inside-work-tree"],
            capture_output=True,
            text=True,
            check=False,
        )
        if inside.returncode != 0:
            if "not a git repository" in inside.stderr:
                return GitIgnored(None)
            detail = inside.stderr.strip() or f"exit {inside.returncode}"
            return GitIgnored(None, f"`git rev-parse` failed in {repo}: {detail}")
        if inside.stdout.strip() != "true":
            return GitIgnored(None)
        listed = subprocess.run(
            ["git", "-C", str(repo), "ls-files", "-z", "--others", "--ignored"]
            + ["--exclude-standard", "--directory"],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return GitIgnored(None)  # no git installed: a plain directory walk
    except OSError as exc:
        return GitIgnored(None, f"git could not be run: {exc}")
    if listed.returncode != 0:
        detail = listed.stderr.strip() or f"exit {listed.returncode}"
        return GitIgnored(None, f"`git ls-files` failed in {repo}: {detail}")
    return GitIgnored(frozenset(rel for rel in listed.stdout.split("\0") if rel))


class ManifestDiscovery(NamedTuple):
    """The manifests the typed-packaging check audits, and why git could not filter them."""

    manifests: list[Path]
    problem: str | None = None


def discover_pyproject_manifests(repo: Path) -> ManifestDiscovery:
    """Every ``pyproject.toml`` the repo ships, outside vendored, build and test trees.

    In a git work tree a manifest git ignores (a scratch run, a generated
    checkout) is not the repo's, so it is left out too. Where git cannot list
    what it ignores, every walked manifest is kept and git's error is returned
    beside them.
    """
    manifests: list[Path] = []
    for directory, dirnames, filenames in _walk_tree(repo):
        dirnames[:] = [d for d in dirnames if d not in TEST_DIR_NAMES]
        if "pyproject.toml" in filenames:
            manifests.append(directory / "pyproject.toml")
    ignored = git_ignored(repo)
    return ManifestDiscovery(
        [m for m in manifests if not ignored.covers(m.relative_to(repo).as_posix())],
        ignored.problem,
    )


def iter_pyproject_manifests(repo: Path) -> list[Path]:
    """The manifests ``discover_pyproject_manifests`` finds, without git's error."""
    return discover_pyproject_manifests(repo).manifests


def has_typed_marker(project_dir: Path) -> bool:
    """Whether a ``py.typed`` sits beside an ``__init__.py`` under ``project_dir``.

    Test directories are pruned as well as the vendored ones: a marker the wheel
    would not carry cannot satisfy the invariant.
    """
    for _directory, dirnames, filenames in _walk_tree(project_dir):
        dirnames[:] = [d for d in dirnames if d not in TEST_DIR_NAMES]
        if TYPED_MARKER in filenames and "__init__.py" in filenames:
            return True
    return False


class PyprojectManifest(NamedTuple):
    """The fields of a ``pyproject.toml`` the typed-packaging check reads.

    ``backend`` is ``[build-system].build-backend`` (``None`` when the manifest
    has no ``[build-system]``), ``classifiers`` the string entries of the list
    the wheel's METADATA is written from — ``[project].classifiers``, or for a
    poetry-core manifest whose ``[project]`` declares none,
    ``[tool.poetry].classifiers`` — ``uv_package`` the ``[tool.uv]
    package`` flag (``None`` when unset), and ``name`` ``[project].name``, else
    ``[tool.poetry].name`` (``None`` when neither declares a string).
    """

    path: Path
    backend: str | None
    classifiers: tuple[str, ...]
    uv_package: bool | None
    name: str | None = None

    @property
    def owes_typed_packaging(self) -> bool:
        """Whether the typed-packaging invariant holds this manifest to its terms.

        True names a manifest the check audits, not one that already satisfies
        it. The exemptions are read here: no ``[build-system]`` (nothing is
        built), a backend outside ``TYPED_PACKAGING_BACKENDS``, ``[tool.uv]
        package = false`` (a workspace root or a tests-only member),
        ``Private :: Do Not Upload``, and a declared name that is not a valid
        distribution name (an unrendered template). A manifest declaring no name
        is held as before.
        """
        return (
            self.backend in TYPED_PACKAGING_BACKENDS
            and self.uv_package is not False
            and PRIVATE_CLASSIFIER not in self.classifiers
            and (self.name is None or bool(DISTRIBUTION_NAME_RE.fullmatch(self.name)))
        )


def _table(data: object, *keys: str) -> dict:
    """The nested TOML table at ``keys``, or ``{}`` where any level is not a table."""
    for key in keys:
        data = data.get(key) if isinstance(data, dict) else None
    return data if isinstance(data, dict) else {}


def parse_pyproject(path: Path) -> PyprojectManifest | None:
    """Read the typed-packaging fields of ``path``; ``None`` where it does not parse.

    Presence-only, like the check it serves: a field that is absent or not of
    the shape the check reads is treated as not declared — a manifest that does
    not parse, or names its backend as something other than a string, names no
    backend the check can hold and so never fires. Whether the manifest is
    well-formed is ``uv``'s to say, and it refuses one long before this audit.
    """
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    # llmlint: ignore[boundary_inputs_validated, tool_output_is_signal] the invariant this check derives from (references/languages/python.md) fires on a parseable manifest naming one of six backends and exempts four stated shapes, and reports nothing else: a manifest that is not TOML is outside what it classifies, not a fifth exemption or a finding of its own, and `uv sync` refuses that manifest with the parse error long before this audit is reached.
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None
    backend = _table(data, "build-system").get("build-backend")
    project, poetry = _table(data, "project"), _table(data, "tool", "poetry")
    # poetry-core writes `[tool.poetry].classifiers` into METADATA only where
    # `[project]` declares none; any other backend never reads that table.
    source = (
        poetry
        if "classifiers" not in project and backend == POETRY_BACKEND
        else project
    )
    classifiers = source.get("classifiers")
    names = [n for n in (project.get("name"), poetry.get("name")) if isinstance(n, str)]
    uv_package = _table(data, "tool", "uv").get("package")
    return PyprojectManifest(
        path=path,
        # llmlint: ignore[boundary_inputs_validated, tool_output_is_signal] the invariant fires only for a string `build-backend` among the six it names; any other value is a backend outside that set, the exemption the invariant states, and the build frontend that reads the field is what rejects a non-string one.
        backend=backend if isinstance(backend, str) else None,
        classifiers=tuple(
            c
            for c in (classifiers if isinstance(classifiers, list) else [])
            if isinstance(c, str)
        ),
        uv_package=uv_package if isinstance(uv_package, bool) else None,
        name=names[0] if names else None,
    )


def check_typed_packaging(repo: Path) -> list[Finding]:
    """Require every pure-Python distribution to ship typed (PEP 561).

    A fully annotated package that omits ``py.typed`` is untyped to every
    consumer: their type checker degrades each imported name to ``Any`` and the
    import earns a ``type: ignore[import-untyped]``. So a manifest naming a
    backend in ``TYPED_PACKAGING_BACKENDS`` must carry the marker beside an
    ``__init__.py`` under its directory and declare ``Typing :: Typed``.
    Presence-only, like the rest of the audit: it reads the tree and the manifest
    and never builds a wheel, and one marker anywhere under the manifest's
    directory satisfies it. The per-package proof — the built artifact carries
    ``<package>/py.typed`` for every package it ships and its METADATA the
    classifier — is the repo's own gate, per ``references/languages/python.md``.
    Silent where no manifest qualifies.
    """
    findings: list[Finding] = []
    qualifying = 0
    discovery = discover_pyproject_manifests(repo)
    if discovery.problem is not None:
        findings.append(
            Finding(
                "ERROR",
                f"typed packaging: git could not list the manifests it ignores "
                f"({discovery.problem}), so every pyproject.toml was audited",
                "fix what git reports (run `git status` in the repo to see it; a "
                "`git` that cannot be executed needs reinstalling), then re-run the "
                "checker",
            )
        )
    for path in discovery.manifests:
        manifest = parse_pyproject(path)
        if manifest is None or not manifest.owes_typed_packaging:
            continue
        qualifying += 1
        rel = path.relative_to(repo).as_posix()
        missing: list[str] = []
        fixes: list[str] = []
        if not has_typed_marker(path.parent):
            missing.append(f"a `{TYPED_MARKER}` marker")
            fixes.append(
                f"add an empty `{TYPED_MARKER}` beside the package's __init__.py "
                f"(so the wheel carries <package>/{TYPED_MARKER})"
            )
        if TYPED_CLASSIFIER not in manifest.classifiers:
            missing.append(f"the `{TYPED_CLASSIFIER}` classifier")
            fixes.append(f'add "{TYPED_CLASSIFIER}" to [project].classifiers')
        if missing:
            findings.append(
                Finding(
                    "ERROR",
                    f"{rel} ({manifest.backend}) publishes an untyped distribution: "
                    f"missing {' and '.join(missing)}",
                    "; ".join(fixes),
                )
            )
    if qualifying and not findings:
        findings.append(
            Finding(
                "OK",
                f"typed packaging: {qualifying} publishing manifest(s) ship "
                f"{TYPED_MARKER} and {TYPED_CLASSIFIER}",
            )
        )
    return findings


def has_cargo_manifest(repo: Path) -> bool:
    """Whether any ``Cargo.toml`` sits anywhere in the repo, ``.git/`` aside.

    Deliberately not ``_walk_tree``: the contract holds a repository containing
    *any* manifest, and a crate vendored under ``node_modules/`` or unpacked
    under ``target/`` is one cargo can be asked to build from inside the clone,
    so it owes the root config like any other. Only ``.git/`` is skipped — an
    object store never holds a manifest of the tree.
    """
    for _dirpath, dirnames, filenames in os.walk(repo):
        dirnames[:] = [d for d in dirnames if d != ".git"]
        if CARGO_MANIFEST in filenames:
            return True
    return False


def _render_value(value: object) -> str:
    """``value`` quoted for a finding, in the config file's own syntax where it has one.

    JSON and TOML spell a string, an integer and a boolean the same way, which
    is what lets a finding say ``is true, expected 1``; a value JSON cannot
    spell (a date) falls back to ``repr`` so the reader still sees what is there.
    """
    try:
        return json.dumps(value)
    except TypeError:
        return repr(value)


def check_cargo_build_config(repo: Path) -> list[Finding]:
    """Hold a Rust repository to the shared cargo build configuration.

    Every repo containing a ``Cargo.toml`` carries the root ``.cargo/config.toml``
    with exactly the keys in ``CARGO_BUILD_KEYS``: one target directory per clone
    that every crate in it builds into (``build.target-dir = "target"``) and line
    tables only for dev and test builds (``profile.dev.debug = 1``). Both live in
    the config file rather than a manifest because a manifest profile reaches only
    the workspace that declares it while the config file reaches every crate under
    the clone, and ``target-dir`` can live nowhere else. This is the drift gate for
    that contract: a missing file, a missing key, or another value — a ``true`` or
    a ``"1"`` where the integer ``1`` is owed — is an ERROR naming the file, the
    key and the value expected. Silent where the repo has no ``Cargo.toml``.
    """
    if not has_cargo_manifest(repo):
        return []
    path = repo / CARGO_CONFIG
    expected_text = ", ".join(
        f"{key.dotted} = {_render_value(key.expected)}" for key in CARGO_BUILD_KEYS
    )
    if not path.is_file():
        return [
            Finding(
                "ERROR",
                f"{CARGO_CONFIG} missing: a repo with a {CARGO_MANIFEST} carries the "
                f"cargo build configuration ({expected_text})",
                f"create {CARGO_CONFIG} at the repo root with the two keys "
                "(references/languages/rust.md carries the exact file text)",
            )
        ]
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        return [
            Finding(
                "ERROR",
                f"{CARGO_CONFIG} does not parse as TOML ({exc}), so it cannot carry "
                f"the cargo build configuration ({expected_text})",
                f"fix the file so cargo can read it, then set {expected_text}",
            )
        ]
    findings: list[Finding] = []
    for key in CARGO_BUILD_KEYS:
        table = _table(data, *key.table)
        actual = table.get(key.name)
        # `type(...) is` rather than `==`: `True == 1` in Python, and `True` is
        # cargo's level 2 — the full debuginfo the contract exists to turn off.
        if type(actual) is type(key.expected) and actual == key.expected:
            continue
        state = "is unset" if key.name not in table else f"is {_render_value(actual)}"
        findings.append(
            Finding(
                "ERROR",
                f"{CARGO_CONFIG}: cargo build configuration `{key.dotted}` {state}, "
                f"expected {_render_value(key.expected)}",
                f"set `{key.name} = {_render_value(key.expected)}` under "
                f"[{'.'.join(key.table)}] in {CARGO_CONFIG} (references/languages/rust.md)",
            )
        )
    if not findings:
        findings.append(
            Finding(
                "OK",
                f"cargo build configuration: {CARGO_CONFIG} carries {expected_text}",
            )
        )
    return findings


def find_heading_section(text: str, heading_re: re.Pattern[str]) -> list[str] | None:
    """Return the body lines under the first markdown heading matching ``heading_re``.

    The body runs from just after the heading to the next heading of the same or
    higher level (a shallower or equal ``#`` count), exclusive. Returns ``None``
    if no matching heading is found. Light on purpose: enough to tell a filled-in
    section from a missing or placeholder one, not a full markdown parser.
    """
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("#") and heading_re.search(line):
            level = len(line) - len(line.lstrip("#"))
            body: list[str] = []
            for nxt in lines[i + 1 :]:
                if nxt.startswith("#"):
                    nxt_level = len(nxt) - len(nxt.lstrip("#"))
                    if nxt_level <= level:
                        break
                body.append(nxt)
            return body
    return None


def check_composition(repo: Path) -> list[Finding]:
    """Require AGENTS.md to record how the repo was composed from the references.

    The create-repo skill builds a repo by *composing* component references — one
    product shape, the language(s), `ci.md` and `project-graph.md` always, and
    the intersection references when they apply — and writing down what was excluded
    and why. That deliberate "build up from the pieces" step is the one most
    often skipped: an agent jumps straight to a justfile and misses the
    stack-specific gates the references prescribe. This makes the composition an
    auditable artifact — a filled-in `stack`/`composition` section in AGENTS.md —
    so the decision is recorded rather than silently omitted. It checks that the
    section exists and is real (non-empty, no leftover template placeholders); it
    cannot, stack-agnostically, judge whether the *right* pieces were chosen.
    """
    agents = repo / "AGENTS.md"
    if not agents.is_file():
        # Absence of AGENTS.md is already reported by check_agents_md; don't
        # pile on a second, more confusing error for the same root cause.
        return []
    body = find_heading_section(
        agents.read_text(encoding="utf-8"), COMPOSITION_HEADING_RE
    )
    if body is None:
        return [
            Finding(
                "ERROR",
                "AGENTS.md does not record how the repo was composed from the "
                "skill's reference pieces",
                "add a '## Stack and composition' section to AGENTS.md naming the "
                "product shape, the language(s), the references you pulled in "
                "(ci.md and project-graph.md always; the intersections when they "
                "apply), and what you excluded and why",
            )
        ]
    content = [line for line in body if line.strip()]
    if not content:
        return [
            Finding(
                "ERROR",
                "the AGENTS.md composition section is empty",
                "fill it with the product shape, language(s), composed references, "
                "and what you excluded and why",
            )
        ]
    prose = HTML_COMMENT_RE.sub("", CODE_SPAN_RE.sub("", "\n".join(content)))
    if ANGLE_PLACEHOLDER_RE.search(prose) or any(
        PLACEHOLDER_RE.search(line) for line in content
    ):
        return [
            Finding(
                "ERROR",
                "the AGENTS.md composition section still holds template placeholders",
                "replace the <...>/TODO placeholders with the real shape, "
                "language(s), composed references, and exclusions + rationale",
            )
        ]
    return [Finding("OK", "AGENTS.md records the reference composition")]


def workflow_files(repo: Path) -> list[Path]:
    """Every GitHub Actions workflow file in the repo, sorted for stable output."""
    workflows = repo / ".github" / "workflows"
    if not workflows.is_dir():
        return []
    return sorted(
        p for p in workflows.iterdir() if p.is_file() and p.suffix in (".yml", ".yaml")
    )


def check_ci(repo: Path) -> list[Finding]:
    files = workflow_files(repo)
    if not files:
        return [
            Finding(
                "ERROR",
                "no CI workflow under .github/workflows/",
                "add a workflow that runs `just check` on a clean checkout "
                "(see assets/ci.yml.template and references/ci.md)",
            )
        ]
    if not any(
        command in p.read_text(encoding="utf-8")
        for p in files
        for command in (GATE_COMMAND, CI_SHAPE_GATE_COMMAND)
    ):
        return [
            Finding(
                "ERROR",
                f"CI workflow(s) never run the gate (`{GATE_COMMAND}`)",
                f"have a workflow run `{GATE_COMMAND}` on a clean checkout "
                "(see assets/ci.yml.template)",
            )
        ]
    return [Finding("OK", "CI workflow runs the gate")]


def find_pr_template(repo: Path) -> Path | None:
    """Return the repo's GitHub pull-request template file, or None.

    Accepts a single default template named ``pull_request_template.*`` (any
    case; ``.md``/``.txt``/extensionless) in the repo root, ``.github/``, or
    ``docs/``, or — for the multi-template form — the first file inside a
    ``PULL_REQUEST_TEMPLATE/`` directory in one of those locations.
    """
    for sub in PR_TEMPLATE_DIRS:
        base = repo / sub if sub else repo
        if not base.is_dir():
            continue
        for entry in sorted(base.iterdir()):
            name = entry.name.lower()
            is_named = name == PR_TEMPLATE_STEM or name.startswith(
                PR_TEMPLATE_STEM + "."
            )
            if entry.is_file() and is_named:
                return entry
            if entry.is_dir() and name == PR_TEMPLATE_STEM:
                files = sorted(p for p in entry.iterdir() if p.is_file())
                if files:
                    return files[0]
    return None


def check_pr_template(repo: Path) -> list[Finding]:
    """Require a GitHub pull-request template naming What and Why sections.

    The create-repo skill makes a PR template a required deliverable: GitHub
    auto-populates a new PR from it, so the template is what makes the
    every-PR-states-its-intent discipline the default path. A PR should describe
    the behavior change (What) and its driver and impact (Why) in terse, pithy
    prose — not walk through the diff, which already shows the code. Going past
    mere presence (like the other invariants), an empty or unrelated file fails:
    the template must name both the What and Why sections. The third section,
    "Additional info", is optional and is not required here.
    """
    template = find_pr_template(repo)
    if template is None:
        return [
            Finding(
                "ERROR",
                "no GitHub pull-request template",
                "add .github/pull_request_template.md with What and Why sections "
                "(Additional info optional) — see the create-repo skill's "
                "assets/pull_request_template.md.template",
            )
        ]
    text = template.read_text(encoding="utf-8")
    missing = [
        label
        for label, pattern in (("What", PR_WHAT_RE), ("Why", PR_WHY_RE))
        if not pattern.search(text)
    ]
    if missing:
        rel = template.relative_to(repo).as_posix()
        joined = " and ".join(missing)
        return [
            Finding(
                "ERROR",
                f"{rel} is missing the {joined} section(s)",
                "structure the PR template as What (the behavior change) and Why "
                "(the driver and impact), terse and pithy — not a description of "
                "the code changes; Additional info is optional",
            )
        ]
    return [Finding("OK", "GitHub PR template present with What/Why")]


# The workflow's top-level trigger key. YAML 1.1 reads a bare ``on`` as the
# boolean true, so GitHub accepts the quoted spellings and ``true:`` alongside it.
WORKFLOW_ON_KEY_RE = re.compile(r"""^(?:on|["']on["']|true):(.*)$""")

# ``pull_request`` as a whole word, so ``pull_request_target`` — a different, far
# riskier trigger — is not mistaken for it.
PULL_REQUEST_WORD_RE = re.compile(r"\bpull_request\b")


def workflow_triggers_on_pull_request(text: str) -> bool:
    """True when workflow ``text`` declares a ``pull_request`` trigger.

    Scoped to the top-level ``on:`` block, so neither the fork guard's
    ``github.event.pull_request.head...`` expression nor a step input that happens
    to be spelled ``pull_request`` can pass for a trigger. Both YAML shapes count:
    the inline ``on: [pull_request]`` / ``on: pull_request`` on the key's own line,
    and the block form (the shape the asset ships), whose indented body may carry a
    ``types:`` filter and sibling triggers. A light scan, not a YAML parse — the
    same bar as the other checks here.
    """
    lines = text.splitlines()
    for i, line in enumerate(lines):
        match = WORKFLOW_ON_KEY_RE.match(line)
        if not match:
            continue
        inline = match.group(1).split("#", 1)[0]
        if inline.strip():
            return bool(PULL_REQUEST_WORD_RE.search(inline))
        # Block form: the indented body, up to the next top-level key.
        for nxt in lines[i + 1 :]:
            if not nxt.strip():
                continue
            if not nxt.startswith((" ", "\t")):
                break
            entry = nxt.strip().lstrip("-").strip()
            if entry == "pull_request" or entry.startswith("pull_request:"):
                return True
        return False
    return False


def check_notignored(repo: Path) -> list[Finding]:
    """Require the suppressions review comment, wired so it actually reports.

    The gate and the llmlint judge both decide pass/fail; neither shows a reviewer
    the checks a change *switched off*. The notignored action posts one sticky
    comment naming every suppression the pull request added, with its rules and
    stated reason — the artifact that makes a high-level review of agent-written
    code possible. Like the other invariants this goes past presence, because the
    ways it silently reports nothing are all invisible in a green run: no
    `pull_request` trigger (nothing to comment on), a shallow checkout (no base
    branch to diff against), or a token that cannot comment. The action's other
    inputs all have working defaults, so those three are the whole contract. The
    fork-PR skip guard is checked too — it is what justifies leaving
    the workflow *out* of the required-checks set, since a fork's read-only token
    can never upsert the comment.

    Comments are read as nothing, so a workflow that only mentions the action in
    one is not chosen; and in notignored's own repository a local ``uses: ./``
    runs the action, so its dogfood workflow is the one checked.
    """
    is_notignored_repo = any(
        (repo / name).is_file()
        and NOTIGNORED_ACTION_NAME_RE.search((repo / name).read_text(encoding="utf-8"))
        for name in ACTION_MANIFEST_NAMES
    )

    def runs_notignored(text: str) -> bool:
        return bool(
            NOTIGNORED_ACTION_RE.search(text)
            or (is_notignored_repo and LOCAL_ACTION_RE.search(text))
        )

    workflow, text = next(
        (
            (p, text)
            for p in workflow_files(repo)
            if runs_notignored(
                text := YAML_COMMENT_RE.sub("", p.read_text(encoding="utf-8"))
            )
        ),
        (None, ""),
    )
    if workflow is None:
        return [
            Finding(
                "ERROR",
                "no workflow runs the notignored suppressions review comment",
                "add .github/workflows/notignored.yml from the create-repo skill's "
                "assets/notignored.yml.template (uses: nickderobertis/notignored@v0 "
                "on pull_request) — see references/ci.md",
            )
        ]

    rel = workflow.relative_to(repo).as_posix()
    problems: list[Finding] = []
    if not workflow_triggers_on_pull_request(text):
        problems.append(
            Finding(
                "ERROR",
                f"{rel} has no `pull_request` trigger, so it never runs where the "
                "comment would go",
                "trigger the workflow on `pull_request` (the comment lives on the "
                "PR; a push-only workflow has nothing to comment on)",
            )
        )
    if not NOTIGNORED_COMMENT_PERM_RE.search(text):
        problems.append(
            Finding(
                "ERROR",
                f"{rel} does not grant `pull-requests: write`, so the comment "
                "cannot be posted",
                "add `permissions:` with `contents: read` and "
                "`pull-requests: write` (least privilege — nothing else)",
            )
        )
    if not NOTIGNORED_FULL_HISTORY_RE.search(text):
        problems.append(
            Finding(
                "ERROR",
                f"{rel} checks out shallowly, so there is no base branch to diff "
                "against and the comment reports nothing",
                "pass `fetch-depth: 0` to actions/checkout in that workflow",
            )
        )
    if not NOTIGNORED_FORK_GUARD_RE.search(text):
        problems.append(
            Finding(
                "ERROR",
                f"{rel} has no fork-PR skip guard; a fork's read-only token cannot "
                "upsert the comment",
                "guard the job with `if: github.event.pull_request.head.repo."
                "full_name == github.repository`, and keep the workflow out of the "
                "required-checks set (it is a review artifact, not a gate)",
            )
        )
    return problems or [
        Finding("OK", f"{rel} posts the suppressions review comment on pull requests")
    ]


class WorkflowStep(NamedTuple):
    """The keys of a workflow step the release-PR check reads, as raw text.

    Each is the text after its key plus every line indented deeper than the key,
    so a block-scalar ``run: |`` carries its script and ``with:`` its inputs; a
    key the step does not set is empty.
    """

    run: str = ""
    uses: str = ""
    with_: str = ""


def workflow_steps(text: str) -> list[WorkflowStep]:
    """Each step of each ``steps:`` list in workflow ``text``.

    A light scan, not a YAML parse — the same bar as the other checks.
    """
    lines = text.splitlines()
    items: list[list[str]] = []
    for i, line in enumerate(lines):
        if line.strip() != "steps:":
            continue
        parent = len(line) - len(line.lstrip())
        item_indent: int | None = None
        for nxt in lines[i + 1 :]:
            if not nxt.strip():
                continue
            indent = len(nxt) - len(nxt.lstrip())
            is_item = nxt.lstrip().startswith("-")
            if item_indent is None:
                if not is_item or indent < parent:
                    break
                item_indent = indent
            if indent < item_indent or (indent == item_indent and not is_item):
                break  # the list ended: a sibling key, or the next job
            if indent == item_indent:
                # `- key: value` opens a step; its keys line up two columns in.
                items.append([" " * (indent + 2) + nxt.lstrip()[1:].lstrip()])
            else:
                items[-1].append(nxt)
    return [_step_mapping(item) for item in items]


def _step_mapping(step_lines: list[str]) -> WorkflowStep:
    key_indent = len(step_lines[0]) - len(step_lines[0].lstrip())
    mapping: dict[str, str] = {}
    key: str | None = None
    for line in step_lines:
        indent = len(line) - len(line.lstrip())
        match = re.match(r"([A-Za-z_][\w-]*):(.*)$", line.strip())
        if line.strip() and indent == key_indent and match:
            key = match.group(1)
            mapping[key] = match.group(2).strip()
        elif key is not None:
            mapping[key] += "\n" + line
    return WorkflowStep(
        run=mapping.get("run", ""),
        uses=mapping.get("uses", ""),
        with_=mapping.get("with", ""),
    )


def _arms_auto_merge(script: str) -> bool:
    """Whether shell ``script`` arms auto-merge on a pull request."""
    joined = re.sub(r"\\\n\s*", " ", script)
    return bool(AUTO_MERGE_MUTATION_RE.search(joined)) or any(
        AUTO_FLAG_RE.search(match.group(1)) for match in GH_PR_MERGE_RE.finditer(joined)
    )


def opens_release_pr(step: WorkflowStep) -> bool:
    if RELEASE_PR_RUN_RE.search(step.run):
        return True
    return bool(
        RELEASE_PLZ_ACTION_RE.match(step.uses.strip("\"'"))
        and RELEASE_PR_COMMAND_RE.search(step.with_)
    )


def records_release_pr_checkpoint(repo: Path) -> bool:
    agents = repo / "AGENTS.md"
    if not agents.is_file():
        return False
    text = " ".join(agents.read_text(encoding="utf-8").split()).casefold()
    return " ".join(RELEASE_PR_CHECKPOINT_PHRASE.split()).casefold() in text


def check_release_pr_auto_merge(repo: Path) -> list[Finding]:
    """Require a workflow opening a release pull request to arm auto-merge on it.

    A release-PR driver (release-plz) batches unreleased commits into a pull
    request, and unless the workflow arms auto-merge on it, that pull request sits
    green until a person merges it — every release, and every run waiting on one,
    held on a human. Arming counts in the step's own ``run`` or in the body of a
    ``just`` recipe it invokes (dependencies included); arming done any other way
    (a script the recipe runs, say) is invisible to this text check and is
    flagged. A repository that wants the human merge records
    ``RELEASE_PR_CHECKPOINT_PHRASE`` in its AGENTS.md.
    """
    justfile = find_justfile(repo)
    recipes = (
        parse_just_recipe_details(justfile.read_text(encoding="utf-8"))
        if justfile
        else {}
    )

    def arms(step: WorkflowStep) -> bool:
        if _arms_auto_merge(step.run):
            return True
        return any(
            _arms_auto_merge("\n".join(recipe_lines(recipes, match.group(2))))
            for match in JUST_INVOCATION_RE.finditer(step.run)
        )

    unarmed: list[str] = []
    armed: list[str] = []
    for workflow in workflow_files(repo):
        steps = workflow_steps(
            YAML_COMMENT_RE.sub("", workflow.read_text(encoding="utf-8"))
        )
        if not any(opens_release_pr(step) for step in steps):
            continue
        rel = workflow.relative_to(repo).as_posix()
        (armed if any(arms(step) for step in steps) else unarmed).append(rel)
    if not unarmed:
        return [
            Finding("OK", f"{rel} arms auto-merge on the release PR it opens")
            for rel in armed
        ]
    if records_release_pr_checkpoint(repo):
        return [
            Finding(
                "OK",
                "AGENTS.md records the opt-out "
                f'"{RELEASE_PR_CHECKPOINT_PHRASE}", so a person merges the '
                f"release PR {', '.join(unarmed)} opens",
            )
        ]
    return [
        Finding(
            "ERROR",
            f"{rel} opens a release PR but never arms auto-merge on it, so a person "
            "has to merge every release",
            "add a step after the release PR is opened that runs `gh pr merge "
            '"$pr" --auto --squash --delete-branch` on the open `release-plz-*` PR '
            "under the release PAT (never the default token, `--admin`, or a merge "
            "without `--auto`) — see the create-repo skill's references/releasing.md; "
            "or, to keep a human merge on purpose, write "
            f'"{RELEASE_PR_CHECKPOINT_PHRASE}" in AGENTS.md',
        )
        for rel in unarmed
    ]


def find_llmlint_config(repo: Path) -> Path | None:
    for name in LLMLINT_CONFIG_NAMES:
        candidate = repo / name
        if candidate.is_file():
            return candidate
    return None


def find_oneharness_config(repo: Path) -> Path | None:
    for name in ONEHARNESS_CONFIG_NAMES:
        candidate = repo / name
        if candidate.is_file():
            return candidate
    return None


class OneharnessConfig(NamedTuple):
    """An oneharness config with its ``extends`` chain resolved, or why it is not.

    ``data`` holds the merged keys (``{}`` when ``problem`` is set); ``problem``
    names the file whose chain could not be followed, and why, and ``fix`` the
    action that repairs that failure.
    """

    data: dict
    problem: str | None = None
    fix: str = ""


def _merge_toml(parent: dict, child: dict) -> dict:
    """``child`` over ``parent``: a key the child sets wins, tables merge by key."""
    merged = dict(parent)
    for key, value in child.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge_toml(merged[key], value)
        else:
            merged[key] = value
    return merged


def resolve_oneharness_config(repo: Path, path: Path) -> OneharnessConfig:
    """Read ``path`` with its ``extends`` chain followed, child keys over parent's.

    Each ``extends`` is resolved against the directory of the file declaring it,
    the way oneharness resolves it. A parent that is missing or does not parse,
    or a chain that returns to a file it already read, is reported as a problem
    naming the file rather than raised.
    """
    layers: list[dict] = []
    seen: list[Path] = []
    current = path
    while True:
        rel = os.path.relpath(current, repo)
        if current.resolve() in seen:
            return OneharnessConfig(
                {},
                f"the `extends` chain of {path.name} returns to {rel}, a cycle",
                f"remove the `extends` that points back at {rel}, so the chain ends "
                "at a config that extends nothing",
            )
        seen.append(current.resolve())
        try:
            data = tomllib.loads(current.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            return OneharnessConfig(
                {},
                f"{rel} does not parse as TOML ({exc})",
                f"fix {rel} so it reads as TOML (the error names the line)",
            )
        layers.append(data)
        if "extends" not in data:
            break
        parent = data["extends"]
        if not isinstance(parent, str):
            return OneharnessConfig(
                {},
                f"{rel} sets `extends` to {parent!r}, which is not a file path",
                f"set `extends` in {rel} to the parent config's path as a string, "
                f"relative to {rel}'s directory",
            )
        following = current.parent / parent
        if not following.is_file():
            return OneharnessConfig(
                {},
                f"{rel} extends {parent!r}, which does not exist",
                f"create {parent!r} beside {rel}, or point `extends` at an existing "
                f"config, relative to {rel}'s directory",
            )
        current = following
    merged: dict = {}
    for layer in reversed(layers):
        merged = _merge_toml(merged, layer)
    harnesses = merged.get("harnesses")
    if harnesses is not None and not (
        isinstance(harnesses, list) and all(isinstance(h, str) and h for h in harnesses)
    ):
        return OneharnessConfig(
            {},
            f"`harnesses` is {harnesses!r}, not a list of harness ids",
            'set `harnesses` to a list of harness ids, e.g. ["codex", "claude-code"]',
        )
    return OneharnessConfig(merged)


def oneharness_fallback_harnesses(config: dict) -> list[str] | None:
    """Return the `harnesses` list when a resolved oneharness config is in fallback mode.

    Returns the ordered harness ids, or ``None`` when the config is not in
    fallback mode / declares no harness list — enough to tell a composed fallback
    config from a hand-rolled single-harness one.
    """
    if config.get("run_mode") != "fallback":
        return None
    harnesses = config.get("harnesses")
    return list(harnesses) if isinstance(harnesses, list) and harnesses else None


def is_claude_code_target(harness: str) -> bool:
    """Whether a harness id selects claude-code: bare, or a ``claude-code:<variant>``."""
    return harness.split(":", 1)[0] == "claude-code"


def _yaml_scalar(text: str) -> str:
    """A flow scalar's value: a quoted string's contents, else up to a comment.

    A quote left open, or followed by anything but a comment, is malformed YAML
    and so no value.
    """
    text = text.strip()
    if text[:1] in ("'", '"'):
        end = text.find(text[0], 1)
        trailing = text[end + 1 :].strip() if end > 0 else "#"
        return text[1:end] if end > 0 and trailing[:1] in ("", "#") else ""
    return text.split(" #", 1)[0].strip()


def llmlint_plugins(text: str) -> list[str]:
    """The entries of an llmlint config's top-level ``plugins`` list.

    Handles the block form (``plugins:`` then indented ``- ...`` entries) and the
    inline form (``plugins: ["...", "..."]``); comments are not entries. A light
    scan, not a YAML parse.
    """
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if not line.startswith("plugins:"):
            continue
        rest = line[len("plugins:") :].split(" #", 1)[0].strip()
        if rest.startswith("["):
            if not rest.endswith("]"):
                return []  # an unclosed flow list is malformed, so lists nothing
            inner = rest[1:-1]
            return [v for v in (_yaml_scalar(part) for part in inner.split(",")) if v]
        if rest:
            return []  # a scalar is no list, whatever is indented below it
        entries: list[str] = []
        for nxt in lines[i + 1 :]:
            if not nxt.strip() or nxt.lstrip().startswith("#"):
                continue
            if not nxt.startswith((" ", "\t")):
                break
            entry = re.match(r"^\s+-\s+(\S.*)$", nxt)
            if entry and (value := _yaml_scalar(entry.group(1))):
                entries.append(value)
        return entries
    return []


def llmlint_config_has_plugins(text: str) -> bool:
    """True when an llmlint config declares at least one plugin.

    Enough to tell a composed config from an empty ``plugins: []`` or a missing
    key.
    """
    return bool(llmlint_plugins(text))


def ci_references_llmlint(repo: Path) -> bool:
    """True when any CI workflow file mentions llmlint (the blocking PR check)."""
    return any("llmlint" in p.read_text(encoding="utf-8") for p in workflow_files(repo))


# A SessionStart hook command's reference to the project directory, which Claude
# Code exports; a script path after it is repository-relative.
CLAUDE_PROJECT_DIR_RE = re.compile(r"""["']?\$\{?CLAUDE_PROJECT_DIR\}?["']?/""")

# The provisioner scripts, under either separator.
SESSION_SETUP_SCRIPT_NAME = r"session[-_]setup\.sh"
SETUP_LLMLINT_SCRIPT_NAME = r"setup[-_]llmlint\.sh"


def hook_script_paths(repo: Path, script_name: str) -> list[Path]:
    """The scripts named ``script_name`` the SessionStart hooks run, by their path.

    Each is read from the hook command as a repository-relative path (``bash
    scripts/ci/session-setup.sh``, ``"$CLAUDE_PROJECT_DIR"/scripts/...``),
    whether or not it exists — the hook is what provisions a session, so the path
    it names is the one that counts. A path leaving the repository is not one.
    """
    path_re = re.compile(rf"(?<![\w.$/-])((?:\.{{1,2}}/)?(?:[\w.-]+/)*{script_name})")
    root = repo.resolve()
    paths: list[Path] = []
    for command in sessionstart_hook_commands(repo):
        for match in path_re.finditer(CLAUDE_PROJECT_DIR_RE.sub("", command)):
            path = (repo / match.group(1)).resolve()
            if path.is_relative_to(root) and path not in paths:
                paths.append(path)
    return paths


def find_session_setup_script(repo: Path) -> Path | None:
    """Return the idempotent session/dev-toolchain provisioner, or None.

    Where a SessionStart hook names one by path, that path is the script: the
    first such that exists, or None when none does (the hook points at nothing).
    Otherwise the skill's recommended ``scripts/session-setup.sh`` (from
    ``assets/session-setup.sh.template``) or a couple of nearby spellings, so the
    check is about the automation existing, not the exact path.
    """
    named = hook_script_paths(repo, SESSION_SETUP_SCRIPT_NAME)
    candidates = named or [
        repo / rel
        for rel in (
            "scripts/session-setup.sh",
            "scripts/session_setup.sh",
            "session-setup.sh",
        )
    ]
    return next((path for path in candidates if path.is_file()), None)


def find_setup_llmlint_script(repo: Path) -> Path | None:
    """Return the idempotent llmlint toolchain installer, or None.

    The skill drops it at ``scripts/setup-llmlint.sh``. Also accepted: one a
    SessionStart hook names by path, one beside the session provisioner the hook
    runs (which hands off to it), and a couple of nearby spellings — the check
    is about the automation existing, not the exact path.
    """
    session_setup = find_session_setup_script(repo)
    candidates = [
        *hook_script_paths(repo, SETUP_LLMLINT_SCRIPT_NAME),
        *(
            [session_setup.parent / "setup-llmlint.sh"]
            if session_setup is not None
            else []
        ),
        *(
            repo / rel
            for rel in (
                "scripts/setup-llmlint.sh",
                "scripts/setup_llmlint.sh",
                "setup-llmlint.sh",
            )
        ),
    ]
    return next((path for path in candidates if path.is_file()), None)


# A deterministic signal that session-setup.sh actually provisions ``just``: the
# PyPI package that ships the binary, the template's install helper, or a ``just``
# token next to an install verb (so an alternative installer still matches).
SESSION_SETUP_PROVISIONS_JUST_RE = re.compile(
    r"rust-just|ensure_just|install[^\n]*\bjust\b|\bjust\b[^\n]*install",
    re.IGNORECASE,
)


def sessionstart_hook_commands(repo: Path) -> list[str]:
    """Return every SessionStart hook command string in .claude/settings.json.

    A light structural read of the settings JSON, tolerant of malformed files (a
    separate check reports invalid JSON); returns ``[]`` when absent or malformed.
    """
    settings = repo / ".claude" / "settings.json"
    if not settings.is_file():
        return []
    try:
        data = json.loads(settings.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    hooks = data.get("hooks") if isinstance(data, dict) else None
    if not isinstance(hooks, dict):
        return []
    session_start = hooks.get("SessionStart")
    if not isinstance(session_start, list):
        return []
    commands: list[str] = []
    for entry in session_start:
        if not isinstance(entry, dict):
            continue
        entry_hooks = entry.get("hooks")
        if not isinstance(entry_hooks, list):
            continue
        for hook in entry_hooks:
            if isinstance(hook, dict):
                commands.append(str(hook.get("command", "")))
    return commands


def settings_sessionstart_runs_setup(repo: Path) -> bool:
    """True when a SessionStart hook runs the session provisioner.

    The install is automated by wiring the Claude Code ``SessionStart`` hook at
    ``scripts/session-setup.sh`` (which provisions ``just`` and hands off to
    ``setup-llmlint.sh``) — or, in a llmlint-only layout, at ``setup-llmlint.sh``
    directly. Either wiring readies a web/cloud session with no manual step.
    """
    return any(
        "session-setup" in cmd or "setup-llmlint" in cmd
        for cmd in sessionstart_hook_commands(repo)
    )


def check_session_setup(repo: Path) -> list[Finding]:
    """Verify the session/dev-toolchain provisioner, when present.

    The session-setup script (the path the SessionStart hook names, else
    ``scripts/session-setup.sh``) is the idempotent provisioner that
    makes a fresh web/cloud session able to run the ``just`` command surface: it
    must ensure ``just`` itself, since a cloud image often ships the language
    runtime but not ``just`` and has no version manager to read ``.tool-versions``,
    so the first ``just ...`` call would otherwise fail. The script is optional (a
    repo may rely on the image or a version manager alone), so this stays silent
    when it is absent and unreferenced — but if the repo ships one or wires the
    hook at it, it must be correct: provision ``just`` and be wired into the hook.
    """
    script = find_session_setup_script(repo)
    wired = any("session-setup" in cmd for cmd in sessionstart_hook_commands(repo))

    if script is None:
        if wired:
            return [
                Finding(
                    "ERROR",
                    "SessionStart hook runs session-setup.sh but the script is missing",
                    "add scripts/session-setup.sh from the skill's "
                    "assets/session-setup.sh.template (it provisions `just`, then "
                    "hands off to setup-llmlint.sh)",
                )
            ]
        return []  # optional provisioner, not shipped or wired — nothing to verify

    problems: list[Finding] = []
    if not SESSION_SETUP_PROVISIONS_JUST_RE.search(script.read_text(encoding="utf-8")):
        problems.append(
            Finding(
                "ERROR",
                f"{script.name} does not provision `just` (the command-surface entry point)",
                "install `just` in session-setup.sh (e.g. `uv tool install "
                "rust-just`, which ships the binary on PyPI) so a cloud session "
                "lacking it can run the `just` recipes",
            )
        )
    if not wired:
        problems.append(
            Finding(
                "ERROR",
                "session-setup.sh exists but is not wired into a SessionStart hook",
                "point the .claude/settings.json SessionStart hook at "
                "scripts/session-setup.sh so sessions are provisioned with no "
                "manual step",
            )
        )
    return problems or [
        Finding("OK", "session-setup.sh provisions the toolchain (`just`) and is wired")
    ]


def check_llmlint(repo: Path) -> list[Finding]:
    """Require the llmlint (LLM-judge) tier to be wired — presence-only.

    llmlint runs OUTSIDE the deterministic ``just check`` gate (it drives a real
    harness, so it is non-deterministic and credentialed); this check never runs
    it. It verifies the tier is set up: a composed ``llmlint.yml`` declaring the
    rule-fragment ``plugins``, a fallback-mode ``oneharness.toml`` selecting the
    harness the pinless config drives (a primary plus a required ``claude-code``
    fallback; the template's default is codex primary), a
    ``lint-llm`` recipe to run it on demand, a ``lint-llm-diff`` recipe for the
    diff-scoped PR check, a ``lint-llm-validate`` recipe for the deterministic
    model-free gate, and a CI workflow that invokes the tier as the blocking PR
    check. Compose the config with ``compose_repo_plan.py --llmlint-config`` rather
    than hand-rolling it.
    """
    problems: list[Finding] = []

    cfg = find_llmlint_config(repo)
    if cfg is None:
        problems.append(
            Finding(
                "ERROR",
                "no llmlint.yml (the LLM-judge tier config)",
                "compose it: compose_repo_plan.py --llmlint-config llmlint.yml "
                "(see references/llmlint.md)",
            )
        )
    elif not llmlint_config_has_plugins(cfg.read_text(encoding="utf-8")):
        problems.append(
            Finding(
                "ERROR",
                f"{cfg.name} declares no plugins (its rules come from composed "
                "plugin fragments)",
                "regenerate it with compose_repo_plan.py --llmlint-config so it "
                "wires in the base + per-reference rule fragments",
            )
        )

    # The composed llmlint.yml pins no harness, so an oneharness.toml in fallback
    # mode must select one. Validate the repo-owned config's shape: fallback mode,
    # a primary plus a secondary, and — the load-bearing part — claude-code among
    # them, so a Claude Code session (where the primary like codex is absent) still
    # has a harness to fall through to. The template's default is codex primary +
    # claude-code secondary; the primary is the repo's choice, the fallback is not.
    oh = find_oneharness_config(repo)
    if oh is None:
        problems.append(
            Finding(
                "ERROR",
                "no oneharness.toml (the harness/model selection llmlint drives)",
                "the composer emits it beside llmlint.yml — rerun "
                "compose_repo_plan.py --llmlint-config, or copy the skill's "
                "assets/oneharness.toml.template (fallback: codex primary, "
                "claude-code secondary)",
            )
        )
    else:
        resolved = resolve_oneharness_config(repo, oh)
        harnesses = oneharness_fallback_harnesses(resolved.data)
        if resolved.problem is not None:
            problems.append(
                Finding(
                    "ERROR",
                    f"{oh.name} cannot be resolved: {resolved.problem}",
                    resolved.fix,
                )
            )
        elif harnesses is None:
            problems.append(
                Finding(
                    "ERROR",
                    f"{oh.name} is not in fallback mode with a harness list",
                    'set run_mode = "fallback" and harnesses = ["codex", '
                    '"claude-code"] so the run falls through to claude-code when '
                    "codex is unavailable (see references/llmlint.md)",
                )
            )
        elif len(harnesses) < 2:
            problems.append(
                Finding(
                    "ERROR",
                    f"{oh.name} lists only one harness ({harnesses[0]}); fallback "
                    "needs a secondary to fall through to",
                    'list at least two, e.g. harnesses = ["codex", "claude-code"], '
                    "so a session without the primary still runs the tier",
                )
            )
        elif not any(is_claude_code_target(h) for h in harnesses):
            # The load-bearing invariant, validated on the repo-owned config: the
            # fallback must include claude-code so a Claude Code web/cloud session —
            # where the primary (e.g. codex) is absent — still has a harness it can
            # run. The primary is the repo's choice; the claude-code fallback is not.
            problems.append(
                Finding(
                    "ERROR",
                    f"{oh.name} fallback ({', '.join(harnesses)}) has no `claude-code` "
                    "target; a Claude Code session couldn't run the tier",
                    'include claude-code in harnesses, e.g. ["codex", "claude-code"], '
                    "so a session without the primary falls through to it",
                )
            )

    justfile = find_justfile(repo)
    recipes = (
        parse_just_recipes(justfile.read_text(encoding="utf-8")) if justfile else set()
    )
    if "lint-llm" not in recipes:
        problems.append(
            Finding(
                "ERROR",
                "no `lint-llm` recipe in the justfile",
                f"add a `lint-llm:` recipe that runs `{LLMLINT_BIN}` by path, as "
                "assets/justfile.template does, separate from `check` "
                "(the tier is non-deterministic, so it stays out of the gate)",
            )
        )
    # The blocking PR check runs the merge-base-scoped `lint-llm-diff`, so a PR is
    # judged on the lines it changed. Its own recipe must exist, not just `lint-llm`.
    if "lint-llm-diff" not in recipes:
        problems.append(
            Finding(
                "ERROR",
                "no `lint-llm-diff` recipe in the justfile (the diff-scoped PR check)",
                "add a `lint-llm-diff:` recipe running "
                f'`{LLMLINT_BIN} --diff --diff-base "origin/main"` (a plain ref is '
                "three-dot/merge-base) so CI judges only the lines the branch "
                "changed (see llmlint.md)",
            )
        )
    # The deterministic, model-free `llmlint validate` gate (config structure +
    # `llmlint: ignore` directives + fragment version bumps) runs in CI before the
    # paid model tier, so a config/suppression/version-bump slip fails fast with no
    # harness call. Its own recipe must exist.
    if "lint-llm-validate" not in recipes:
        problems.append(
            Finding(
                "ERROR",
                "no `lint-llm-validate` recipe in the justfile (the deterministic "
                "validate gate)",
                f"add a `lint-llm-validate:` recipe running `{LLMLINT_BIN} validate` "
                "so CI can run the model-free config/ignore/version-bump checks before the "
                "paid model tier (see llmlint.md)",
            )
        )

    # Install must be automated: the setup script exists AND a SessionStart hook
    # runs it, so a web/cloud session can run the tier with no manual step.
    if find_setup_llmlint_script(repo) is None:
        problems.append(
            Finding(
                "ERROR",
                "no scripts/setup-llmlint.sh (the automated llmlint toolchain install)",
                "add scripts/setup-llmlint.sh (idempotent oneharness + llmlint "
                "install) from the skill's assets/setup-llmlint.sh.template",
            )
        )
    elif not settings_sessionstart_runs_setup(repo):
        problems.append(
            Finding(
                "ERROR",
                "the llmlint setup is not wired into a SessionStart hook",
                "add a SessionStart hook to .claude/settings.json that runs "
                "scripts/session-setup.sh (which hands off to setup-llmlint.sh) — "
                "or setup-llmlint.sh directly — so sessions are ready with no "
                "manual step",
            )
        )

    if not ci_references_llmlint(repo):
        problems.append(
            Finding(
                "ERROR",
                "no CI workflow runs llmlint (the blocking PR check)",
                "add a workflow job that runs `just lint-llm-diff`, separate from "
                "the `check` gate, requiring its credential and failing fast without "
                "it (see references/ci.md and llmlint.md)",
            )
        )

    return problems or [
        Finding(
            "OK",
            "llmlint tier configured (config + oneharness fallback + recipes + "
            "install + CI)",
        )
    ]


# The repository-local llmlint install. Each value below is a line of the contract block
# in references/llmlint.md ("Repository-local install"); test_check_repo_baseline.py holds
# them to it, so the layout has one statement.
LLMLINT_PIN_FILE = ".github/ci-tool-versions"
LLMLINT_PIN_KEY = "llmlint-cli"
LLMLINT_TOOL_DIR = ".tools/llmlint"
LLMLINT_UV_TOOL_DIR = ".tools/llmlint/tools"
LLMLINT_UV_TOOL_BIN_DIR = ".tools/llmlint/bin"
LLMLINT_BIN = ".tools/llmlint/bin/llmlint"
LLMLINT_ONEHARNESS_BIN = ".tools/llmlint/bin/oneharness"
LLMLINT_GITIGNORE = "/.tools/llmlint/"
LLMLINT_RECIPES = ("setup-llmlint", "lint-llm", "lint-llm-validate", "lint-llm-diff")
# The pin this skill generates, read from its own template so the fix names it.
LLMLINT_PIN_TEMPLATE = (
    Path(__file__).resolve().parent.parent / "assets" / "ci-tool-versions.template"
)

# The shared home install's directory, however a script spells it.
SHARED_HOME_BIN_RE = re.compile(r"(?:\$\{?HOME\}?|~)/\.local/bin")
UV_TOOL_INSTALL_RE = re.compile(r"\buv\s+tool\s+install\b")
LLMLINT_CLI_RE = re.compile(r"\bllmlint-cli\b")
# A uv tool directory assignment, and one that points back into the home directory.
UV_TOOL_DIR_SET_RE = re.compile(r"\bUV_TOOL_DIR=")
UV_TOOL_BIN_DIR_SET_RE = re.compile(r"\bUV_TOOL_BIN_DIR=")
UV_TOOL_DIRS_HOME_RE = re.compile(r"""\bUV_TOOL_(?:BIN_)?DIR=["']?(?:\$\{?HOME\b|~)""")
# A just interpolation (`{{quote(llmlint)}}`) names a variable, never a command.
JUST_INTERPOLATION_RE = re.compile(r"\{\{.*?\}\}")
# Tokens that end one shell command and start the next.
SHELL_COMMAND_SEPARATORS = {";", "&&", "||", "|", "&", "(", ")", "\n"}
# Words that keep the command position on the word after them.
SHELL_COMMAND_PREFIXES = {
    "!",
    "if",
    "then",
    "else",
    "elif",
    "while",
    "until",
    "do",
    "exec",
    "time",
    "env",
    "nohup",
}
# Lookups whose operand is the command name they resolve from PATH.
SHELL_COMMAND_LOOKUPS = {"command", "which", "type", "hash"}
SETTINGS_BARE_LLMLINT_RE = re.compile(r"\bBash\(\s*llmlint\b")
# A workflow step starts at a `- key:` list item; the step is the text up to the next one.
WORKFLOW_STEP_START_RE = re.compile(r"^\s*-\s+[A-Za-z_-]+:", re.MULTILINE)
PROJECT_SCAN_SKIP_DIRS = {"node_modules", ".git", ".nx", "target", ".tools"}


def shell_command_words(command: str) -> list[str]:
    """The command name of each simple command in a shell line, quotes removed.

    A lookup (`command -v x`, `which x`) yields its operand, the name it resolves.
    """
    lexer = shlex.shlex(
        JUST_INTERPOLATION_RE.sub("just_value", command.lstrip("@-")),
        posix=True,
        punctuation_chars=True,
    )
    lexer.whitespace_split = True
    try:
        tokens = list(lexer)
    except ValueError:  # an unterminated quote: read it as plain words
        tokens = command.split()
    names = []
    at_start = True
    for token in tokens:
        if token in SHELL_COMMAND_SEPARATORS:
            at_start = True
            continue
        if not at_start or token == "$":  # `$` opens a `$(...)` substitution
            continue
        if (
            token in SHELL_COMMAND_PREFIXES
            or token.startswith("-")
            or ("=" in token and token.split("=", 1)[0].isidentifier())
        ):
            continue
        if token in SHELL_COMMAND_LOOKUPS:
            continue
        names.append(token)
        at_start = False
    return names


def runs_bare_llmlint(command: str) -> bool:
    """True when a shell line runs, or looks up, `llmlint` by name from PATH."""
    return "llmlint" in shell_command_words(command)


def skill_llmlint_pin() -> str | None:
    """The `llmlint-cli` release this skill pins, or None when its template is absent."""
    try:
        text = LLMLINT_PIN_TEMPLATE.read_text(encoding="utf-8")
    except OSError:
        return None
    match = re.search(rf"^{LLMLINT_PIN_KEY}=(\S+)$", text, re.MULTILINE)
    return match.group(1) if match else None


def repo_llmlint_pin(repo: Path) -> str | None:
    """The repository's `llmlint-cli=` pin in .github/ci-tool-versions, or None.

    The grammar is the installer's `read_pin` (assets/setup-llmlint.sh.template): the
    first whole line `llmlint-cli=<digit>[A-Za-z0-9.+-]*`, carriage returns dropped.
    `test_the_checker_reads_the_pin_exactly_as_the_installer_does` fails on drift.
    """
    path = repo / LLMLINT_PIN_FILE
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8").replace("\r", "")
    match = re.search(
        rf"^{LLMLINT_PIN_KEY}=([0-9][A-Za-z0-9.+-]*)$", text, re.MULTILINE | re.ASCII
    )
    return match.group(1) if match else None


def llmlint_migration_fix() -> str:
    """The steps that move a repository off the shared install, followable as written."""
    pin = skill_llmlint_pin() or "<the skill's pin>"
    return (
        "migrate to the repository-local llmlint layout (the contract in the create-repo "
        'skill\'s references/llmlint.md, "Repository-local install"): '
        "(1) replace scripts/setup-llmlint.sh with the skill's "
        "assets/setup-llmlint.sh.template, unedited; "
        f"(2) add the line `{LLMLINT_PIN_KEY}={pin}` to {LLMLINT_PIN_FILE}, creating "
        "the file if it is missing and replacing any other llmlint-cli line, since it "
        "is the one pin the installer and CI both read; "
        f"(3) add `{LLMLINT_GITIGNORE}` to .gitignore; "
        "(4) replace the `setup-llmlint`, `lint-llm`, `lint-llm-validate` and "
        "`lint-llm-diff` recipes with assets/justfile.template's, together with the "
        "`llmlint :=` and `export LLMLINT_ONEHARNESS_BIN :=` lines above them; "
        "(5) in every other recipe, Nx target or script that runs llmlint, drop any "
        f"`$HOME/.local/bin` PATH prefix and run `{LLMLINT_BIN}` by path, with "
        f"LLMLINT_ONEHARNESS_BIN={LLMLINT_ONEHARNESS_BIN}, or call the recipe instead; "
        "(6) in CI, install with a plain `./scripts/setup-llmlint.sh` step (no "
        "LLMLINT_CLI_VERSION, nothing appended to GITHUB_PATH) and run llmlint only "
        "through `just lint-llm-validate` and `just lint-llm-diff`, as "
        "assets/ci.yml.template's lint job does; "
        "(7) in .claude/settings.json, replace any `Bash(llmlint:*)` grant with "
        f"`Bash(just lint-llm-validate:*)` and `Bash(./{LLMLINT_BIN}:*)`; "
        f"(8) run `just setup-llmlint` and confirm `{LLMLINT_BIN} --version` prints "
        "the pin. Leave the shared ~/.local/bin copy for repositories not yet "
        "migrated: this one no longer reads it"
    )


def shared_llmlint_sites(repo: Path, installer: Path | None) -> list[str]:
    """Every place the repository reaches the shared home llmlint, as `file: why`."""
    sites: list[str] = []
    if installer is not None:
        rel = installer.relative_to(repo).as_posix()
        text = installer.read_text(encoding="utf-8")
        code = "\n".join(
            line for line in text.splitlines() if not line.lstrip().startswith("#")
        )
        installs = UV_TOOL_INSTALL_RE.search(code) and LLMLINT_CLI_RE.search(code)
        local_dirs = (
            UV_TOOL_DIR_SET_RE.search(code)
            and UV_TOOL_BIN_DIR_SET_RE.search(code)
            and not UV_TOOL_DIRS_HOME_RE.search(code)
        )
        if installs and not local_dirs:
            sites.append(
                f"{rel}: `uv tool install` of llmlint-cli into uv's user tool directory"
            )
        elif SHARED_HOME_BIN_RE.search(code):
            sites.append(f"{rel}: puts $HOME/.local/bin on llmlint's PATH")
    justfile = find_justfile(repo)
    if justfile is not None:
        for name, recipe in parse_just_recipe_details(
            justfile.read_text(encoding="utf-8")
        ).items():
            body = [line for line in recipe.body if not line.startswith("#")]
            if any(SHARED_HOME_BIN_RE.search(line) for line in body) and (
                name in LLMLINT_RECIPES or any("llmlint" in line for line in body)
            ):
                sites.append(f"{justfile.name} `{name}`: $HOME/.local/bin on its PATH")
            elif any(runs_bare_llmlint(line) for line in body):
                sites.append(
                    f"{justfile.name} `{name}`: runs a bare `llmlint` from PATH"
                )
    for path in sorted(repo.rglob("project.json")):
        if PROJECT_SCAN_SKIP_DIRS & set(path.relative_to(repo).parts):
            continue
        project = _read_json_object(path)
        targets = _object_or_empty(project.get("targets")) if project else {}
        for target_name, target in targets.items():
            for command, _cwd in target_commands(target):
                where = f"{path.relative_to(repo).as_posix()} `{target_name}`"
                if SHARED_HOME_BIN_RE.search(command) and "llmlint" in command:
                    sites.append(f"{where}: $HOME/.local/bin on llmlint's PATH")
                elif runs_bare_llmlint(command):
                    sites.append(f"{where}: runs a bare `llmlint` from PATH")
    for workflow in workflow_files(repo):
        text = YAML_COMMENT_RE.sub("", workflow.read_text(encoding="utf-8"))
        starts = [m.start() for m in WORKFLOW_STEP_START_RE.finditer(text)]
        for begin, end in zip(starts, [*starts[1:], len(text)]):
            step = text[begin:end]
            if SHARED_HOME_BIN_RE.search(step) and "llmlint" in step:
                sites.append(
                    f".github/workflows/{workflow.name}: a llmlint step puts "
                    "$HOME/.local/bin on the job's PATH"
                )
    settings = repo / ".claude" / "settings.json"
    if settings.is_file() and SETTINGS_BARE_LLMLINT_RE.search(
        settings.read_text(encoding="utf-8")
    ):
        sites.append(".claude/settings.json: grants a bare `Bash(llmlint:*)`")
    return sites


def gitignore_covers_llmlint_tools(repo: Path) -> bool:
    """True when .gitignore names the tool directory or a parent of it."""
    path = repo / ".gitignore"
    if not path.is_file():
        return False
    covering = set()
    parts = LLMLINT_TOOL_DIR.split("/")
    for depth in range(1, len(parts) + 1):
        stem = "/".join(parts[:depth])
        covering |= {stem, f"{stem}/", f"/{stem}", f"/{stem}/"}
    lines = {line.strip() for line in path.read_text(encoding="utf-8").splitlines()}
    return bool(covering & lines)


def check_llmlint_install(repo: Path) -> list[Finding]:
    """Require llmlint to be the repository's own, never the shared home install.

    A `uv tool install llmlint-cli` into uv's user tool directory links one llmlint into
    `~/.local/bin` for every repository on the host, so each one's session start replaces
    the release the others run. Every site reaching that install is one ERROR whose fix
    is the migration recipe; an installer using the repository-local tool directories
    passes once its pin and gitignore entry are in place. An installer that installs
    llmlint some other way, and no shared site, is not this check's to judge.
    """
    installer = find_setup_llmlint_script(repo)
    sites = shared_llmlint_sites(repo, installer)
    if sites:
        return [
            Finding(
                "ERROR",
                "llmlint is the shared home install every repository on the host "
                "replaces, not this repository's own (" + "; ".join(sites) + ")",
                llmlint_migration_fix(),
            )
        ]
    text = installer.read_text(encoding="utf-8") if installer is not None else ""
    if not (
        UV_TOOL_INSTALL_RE.search(text)
        and UV_TOOL_DIR_SET_RE.search(text)
        and LLMLINT_TOOL_DIR in text
    ):
        return []
    problems: list[Finding] = []
    pin = repo_llmlint_pin(repo)
    if pin is None:
        problems.append(
            Finding(
                "ERROR",
                f"{LLMLINT_PIN_FILE} pins no llmlint release, so the repository-local "
                "installer installs nothing",
                f"add the line `{LLMLINT_PIN_KEY}={skill_llmlint_pin() or '<version>'}` "
                f"to {LLMLINT_PIN_FILE} (the one pin the installer and CI both read)",
            )
        )
    if not gitignore_covers_llmlint_tools(repo):
        problems.append(
            Finding(
                "ERROR",
                f"{LLMLINT_TOOL_DIR}/ (the repository-local llmlint) is not gitignored",
                f"add `{LLMLINT_GITIGNORE}` to .gitignore",
            )
        )
    return problems or [
        Finding(
            "OK",
            f"llmlint is the repository's own ({LLMLINT_TOOL_DIR}, "
            f"{LLMLINT_PIN_KEY}={pin} pinned in {LLMLINT_PIN_FILE})",
        )
    ]


# onebudgetspec budgets, part of every repo's baseline: the setup step
# `compose_repo_plan.py --wiring` performs, verified whatever the recorded
# composition says. Deterministic: nothing here runs a budget.

BUDGETS_FILE = "budgets.yaml"
# The release's npm packages (the SDK installs the CLI at its own version) and
# their PyPI counterparts. A pin is exact when the manifest's spec is the version
# the lockfile resolves, so no npm range or PEP 508 specifier grammar is restated
# here; what a lockfile resolves is read only if it has the shape of one release
# version — SemVer 2.0 for bun.lock (semver.org's own pattern), PEP 440's
# normalized form, which uv writes, for uv.lock — so an empty or garbled entry
# resolves nothing. tests/test_onebudgetspec_release.py holds the two patterns to
# node's `semver.valid` and `packaging`'s `Version`.
ONEBUDGETSPEC_NPM_PACKAGES = ("@onebudgetspec/cli", "@onebudgetspec/sdk")
ONEBUDGETSPEC_PYPI_PACKAGES = ("onebudgetspec-cli", "onebudgetspec-sdk")
# The lockfile of the bun workspace the skill's justfile drives Nx through: JSON
# that allows trailing commas, which are dropped before parsing.
BUN_LOCKFILE = "bun.lock"
JSON_TRAILING_COMMA_RE = re.compile(r",(\s*[}\]])")
_SEMVER_PRERELEASE_ID = r"(?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*)"
NPM_VERSION_RE = re.compile(
    r"(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)"
    rf"(?:-{_SEMVER_PRERELEASE_ID}(?:\.{_SEMVER_PRERELEASE_ID})*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)
_PEP440_NUMBER = r"(?:0|[1-9]\d*)"
PEP440_NORMALIZED_RE = re.compile(
    rf"(?:{_PEP440_NUMBER}!)?{_PEP440_NUMBER}(?:\.{_PEP440_NUMBER})*"
    rf"(?:(?:a|b|rc){_PEP440_NUMBER})?(?:\.post{_PEP440_NUMBER})?"
    rf"(?:\.dev{_PEP440_NUMBER})?(?:\+[a-z0-9]+(?:\.[a-z0-9]+)*)?"
)
ONEBUDGETSPEC_FRAGMENT_SUFFIX = "tools/onebudgetspec.llmlint.yml"
ONEBUDGETSPEC_PLUGIN_SUFFIX = f"{ONEBUDGETSPEC_FRAGMENT_SUFFIX}@1"
ONEBUDGETSPEC_CHECK_RE = re.compile(r"\bonebudgetspec\s+check\b([^\n;&|]*)")
# The `check` options that take a value, so that value is not read as a PATH —
# `onebudgetspec check --help` is their source, which the test suite reconciles.
ONEBUDGETSPEC_VALUE_FLAGS = frozenset(
    {"--id", "--label", "--exclude-label", "--save-results", "--output"}
)
# The `check` options that take none, from the same source.
ONEBUDGETSPEC_SWITCHES = frozenset({"--recursive", "--json"})


class CheckArgs(NamedTuple):
    """The PATH arguments of one ``onebudgetspec check``, and whether it recurses."""

    paths: list[str]
    recursive: bool


class TargetCommand(NamedTuple):
    """A command an Nx target runs, and the repo-relative directory it runs in."""

    command: str
    cwd: str


def adopts_onebudgetspec_rules(plugin: str, config_dir: Path) -> bool:
    """Whether llmlint ``plugin`` entry is the onebudgetspec fragment.

    Either its URL pinned `@1`, or — in the repo that hosts the fragment and
    dogfoods it unpinned — a local path to the fragment file.
    """
    if plugin.endswith(ONEBUDGETSPEC_PLUGIN_SUFFIX):
        return True
    return (
        "://" not in plugin
        and plugin.endswith(ONEBUDGETSPEC_FRAGMENT_SUFFIX)
        and (config_dir / plugin).is_file()
    )


def bun_lock_resolution(lock: Path, name: str) -> str | None:
    """The version ``bun.lock`` resolves package ``name`` to, or None.

    Its ``packages`` table keys each package by name to an array that opens with
    the package's resolution, ``"name@version"``.
    """
    if not lock.is_file():
        return None
    text = JSON_TRAILING_COMMA_RE.sub(r"\1", lock.read_text(encoding="utf-8"))
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    packages = data.get("packages") if isinstance(data, dict) else None
    entry = packages.get(name) if isinstance(packages, dict) else None
    match entry:
        case [str(resolution), *_] if resolution.startswith(f"{name}@"):
            version = resolution.removeprefix(f"{name}@")
            return version if NPM_VERSION_RE.fullmatch(version) else None
    return None


def _npm_pin_problem(repo: Path, declared: dict[str, object]) -> str | None:
    problems = []
    for name, spec in sorted(declared.items()):
        resolved = bun_lock_resolution(repo / BUN_LOCKFILE, name)
        if resolved is None:
            problems.append(
                f"package.json pins {name} {spec} but bun.lock does not record it"
            )
        elif spec != resolved:
            problems.append(
                f"package.json declares {name} {spec!r}, which is not the exact "
                f"version bun.lock resolves ({resolved})"
            )
    return "; ".join(problems) or None


def _uv_lock_packages(repo: Path) -> list[dict[str, object]]:
    lock = repo / "uv.lock"
    try:
        data = tomllib.loads(lock.read_text(encoding="utf-8")) if lock.is_file() else {}
    except tomllib.TOMLDecodeError:
        data = {}
    packages = data.get("package", [])
    return (
        [p for p in packages if isinstance(p, dict)]
        if isinstance(packages, list)
        else []
    )


class Requirement(NamedTuple):
    """One requirement a uv.lock workspace member records, as uv wrote it."""

    name: str
    specifier: object


def uv_lock_requirements(packages: list[dict[str, object]]) -> list[Requirement]:
    """Each requirement a workspace member records on a onebudgetspec package.

    uv.lock records a member's dependencies and dependency groups under its
    ``metadata``, names normalized, so pyproject.toml's PEP 508 strings are not
    parsed here.
    """
    requirements: list[Requirement] = []
    for entry in packages:
        source, metadata = entry.get("source"), entry.get("metadata")
        if not (isinstance(source, dict) and {"virtual", "editable"} & source.keys()):
            continue
        if not isinstance(metadata, dict):
            continue
        dev = metadata.get("requires-dev")
        groups = [
            metadata.get("requires-dist"),
            *(dev.values() if isinstance(dev, dict) else []),
        ]
        requirements += [
            Requirement(req["name"], req.get("specifier"))
            for group in groups
            if isinstance(group, list)
            for req in group
            if isinstance(req, dict) and req.get("name") in ONEBUDGETSPEC_PYPI_PACKAGES
        ]
    return requirements


def _uv_pin_problem(
    packages: list[dict[str, object]], requirements: list[Requirement]
) -> str | None:
    resolved = {
        entry["name"]: entry["version"]
        for entry in packages
        if isinstance(entry.get("name"), str)
        and isinstance(entry.get("version"), str)
        and PEP440_NORMALIZED_RE.fullmatch(entry["version"])
    }
    problems = []
    for name, specifier in sorted(requirements, key=str):
        version = resolved.get(name)
        if version is None:
            problems.append(f"uv.lock requires {name} but does not resolve it")
        elif specifier != f"=={version}":
            problems.append(
                f"uv.lock records {name} {specifier or 'unbounded'}, not `==` the "
                f"version it resolves ({version})"
            )
    return "; ".join(dict.fromkeys(problems)) or None


def onebudgetspec_pin_problem(repo: Path) -> str | None:
    """Why onebudgetspec is not pinned in a lockfile, or None when it is."""
    package_json = repo / "package.json"
    try:
        package = (
            json.loads(package_json.read_text(encoding="utf-8"))
            if package_json.is_file()
            else {}
        )
    except json.JSONDecodeError:
        package = {}
    declared = {
        name: spec
        for table in ("dependencies", "devDependencies")
        if isinstance(package, dict) and isinstance(package.get(table), dict)
        for name, spec in package[table].items()
        if name in ONEBUDGETSPEC_NPM_PACKAGES
    }
    if declared:
        return _npm_pin_problem(repo, declared)
    packages = _uv_lock_packages(repo)
    requirements = uv_lock_requirements(packages)
    if requirements:
        return _uv_pin_problem(packages, requirements)
    return "neither package.json nor uv.lock pins onebudgetspec"


def onebudgetspec_check_args(args: str) -> CheckArgs | None:
    """Read the PATH arguments and ``--recursive`` out of a ``check``'s arguments.

    None when the CLI would refuse them — an option it does not take, or one
    missing its value — or the shell could not split them, so that command
    checks no file.
    """
    try:
        tokens = shlex.split(args)
    except ValueError:
        return None
    paths: list[str] = []
    recursive = False
    skip_value = False
    for token in tokens:
        match token.partition("="):
            case _ if skip_value and token.startswith("-"):
                return None
            case _ if skip_value:
                skip_value = False
            case ("--recursive", "", ""):
                recursive = True
            case (switch, "", "") if switch in ONEBUDGETSPEC_SWITCHES:
                pass
            case (flag, "", "") if flag in ONEBUDGETSPEC_VALUE_FLAGS:
                skip_value = True
            case (flag, "=", _) if flag in ONEBUDGETSPEC_VALUE_FLAGS:
                pass
            case _ if token.startswith("-"):
                return None
            case _:
                paths.append(token)
    return None if skip_value else CheckArgs(paths, recursive)


def onebudgetspec_reaches(command: str, cwd: str, target: str) -> bool:
    """Whether ``command``, run from repo-relative ``cwd``, checks ``target``.

    ``target`` is a repo-relative ``budgets.yaml``. No PATH reads the working
    directory's file; ``--recursive`` reads every file under a PATH directory.
    """
    for match in ONEBUDGETSPEC_CHECK_RE.finditer(command):
        args = onebudgetspec_check_args(match.group(1))
        if args is None:
            continue
        for path in args.paths or [BUDGETS_FILE]:
            resolved = os.path.normpath(os.path.join(cwd, path))
            if resolved == target:
                return True
            if args.recursive and (
                resolved == "." or target.startswith(resolved.rstrip("/") + "/")
            ):
                return True
    return False


def target_commands(target: object) -> list[TargetCommand]:
    """The commands an Nx target in project.json runs: its ``command``, or its
    ``options.command``/``options.commands`` from ``options.cwd``."""
    if not isinstance(target, dict):
        return []
    options = target.get("options")
    options = options if isinstance(options, dict) else {}
    cwd = options.get("cwd") if isinstance(options.get("cwd"), str) else "."
    commands: list[object] = [target.get("command"), options.get("command")]
    listed = options.get("commands")
    if isinstance(listed, list):
        commands += [
            item.get("command") if isinstance(item, dict) else item for item in listed
        ]
    return [
        TargetCommand(command, cwd) for command in commands if isinstance(command, str)
    ]


def owning_project(repo: Path, directory: Path) -> Path | None:
    """The nearest ``project.json`` at or above ``directory``, inside ``repo``."""
    current = directory
    while True:
        candidate = current / "project.json"
        if candidate.is_file():
            return candidate
        if current == repo:
            return None
        current = current.parent


def budgets_file_reach_problem(
    repo: Path, budgets: Path, check_lines: list[str], fanout: set[str]
) -> str | None:
    """Why ``check`` does not reach ``budgets``, or None when it does."""
    rel = budgets.relative_to(repo).as_posix()
    if budgets.parent == repo:
        if any(onebudgetspec_reaches(line, ".", rel) for line in check_lines):
            return None
        return f"{rel} is checked by no `onebudgetspec check` in a recipe `check` runs"
    project_json = owning_project(repo, budgets.parent)
    if project_json is None:
        return f"{rel} sits in no Nx project (no project.json at or above it)"
    project_rel = project_json.parent.relative_to(repo).as_posix()
    try:
        project = json.loads(project_json.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        project = {}
    targets = project.get("targets") if isinstance(project, dict) else None
    targets = targets if isinstance(targets, dict) else {}
    checking = sorted(
        name
        for name, target in targets.items()
        if any(
            onebudgetspec_reaches(
                command.replace("{projectRoot}", project_rel), cwd, rel
            )
            for command, cwd in target_commands(target)
        )
    )
    if not checking:
        return f"no target in {project_rel}/project.json runs `onebudgetspec check` on {rel}"
    if not fanout.intersection(checking):
        return (
            f"{rel} is checked by {project_rel}'s {', '.join(checking)} target(s), "
            "which `check` does not run"
        )
    return None


def check_onebudgetspec(repo: Path) -> list[Finding]:
    """onebudgetspec budgets, in every repo: pinned, every file reached, rules adopted.

    The setup step of references/tools/onebudgetspec.md, verified deterministically
    — never by running a budget. Budgets are part of the baseline, so a repo is
    held to it whatever its recorded composition says.
    """
    problems: list[Finding] = []
    wiring = (
        "compose_repo_plan.py --wiring <repo> performs the setup step "
        "(references/tools/onebudgetspec.md)"
    )

    pin = onebudgetspec_pin_problem(repo)
    if pin is not None:
        problems.append(
            Finding(
                "ERROR",
                f"onebudgetspec is not pinned: {pin}",
                "pin @onebudgetspec/cli to one exact version in package.json and "
                f"`just bootstrap` so bun.lock records it; {wiring}",
            )
        )

    justfile = find_justfile(repo)
    details = (
        parse_just_recipe_details(justfile.read_text(encoding="utf-8"))
        if justfile is not None
        else {}
    )
    check_lines = recipe_lines(details, "check")
    fanout = {target for line in check_lines for target in orchestrator_targets(line)}
    budgets_files = sorted(
        directory / BUDGETS_FILE
        for directory, _dirnames, filenames in _walk_tree(repo)
        if BUDGETS_FILE in filenames
    )
    for budgets in budgets_files:
        reach = budgets_file_reach_problem(repo, budgets, check_lines, fanout)
        if reach is not None:
            problems.append(
                Finding(
                    "ERROR",
                    f"a budgets file is not in the gate: {reach}",
                    "give each domain's project `budgets`/`budgets-host` targets "
                    "running `onebudgetspec check <project>/budgets.yaml`, which "
                    "`check` fans out over, and check the root budgets.yaml in a "
                    f"recipe `check` runs; {wiring}",
                )
            )

    cfg = find_llmlint_config(repo)
    plugins = llmlint_plugins(cfg.read_text(encoding="utf-8")) if cfg else []
    if cfg is None or not any(
        adopts_onebudgetspec_rules(plugin, cfg.parent) for plugin in plugins
    ):
        problems.append(
            Finding(
                "ERROR",
                "the onebudgetspec lint rules are not adopted (llmlint.yml lists no "
                "`tools/onebudgetspec.llmlint.yml@1` plugin)",
                "re-compose llmlint.yml with `compose_repo_plan.py --shape <shape> "
                "--language <lang> --llmlint-config llmlint.yml`, or add the "
                "plugin URL",
            )
        )

    return problems or [
        Finding(
            "OK",
            f"onebudgetspec pinned, {len(budgets_files)} budgets file(s) reached by "
            "check, lint rules adopted",
        )
    ]


# The GitHub Actions budget figures script (references/tools/onebudgetspec.md,
# "GitHub Actions budget figures"): a repository's copy of the skill's
# assets/budgets/actions-budget-figures.sh, held to its own header and to the
# versions the source has had. Nothing fetches the script at run time, so this is
# where a stale or locally edited copy shows.
FIGURES_COPY = "scripts/actions-budget-figures.sh"
FIGURES_VERSIONS = (
    Path(__file__).resolve().parent.parent
    / "assets"
    / "budgets"
    / "actions-budget-figures.versions"
)
FIGURES_VERSION_RE = re.compile(r"(?:#|//) version: ([1-9]\d*)")
FIGURES_SHA256_RE = re.compile(r"(?:#|//) sha256: ([0-9a-f]{64})")
# The header is the first lines, ending at the `sha256` line; the body is every
# byte after it.
FIGURES_HEADER_LINES = 8


class FiguresHeader(NamedTuple):
    version: int
    sha256: str
    body: bytes


def parse_figures_header(data: bytes) -> FiguresHeader | None:
    """A figures script's header version and digest, and the body they cover."""
    lines = data.split(b"\n")
    version: int | None = None
    for at, raw in enumerate(lines[:FIGURES_HEADER_LINES]):
        line = raw.decode("utf-8", "replace").rstrip("\r")
        if match := FIGURES_VERSION_RE.fullmatch(line):
            version = int(match.group(1))
        elif (match := FIGURES_SHA256_RE.fullmatch(line)) and version is not None:
            return FiguresHeader(version, match.group(1), b"\n".join(lines[at + 1 :]))
    return None


class FiguresVersion(NamedTuple):
    """One entry of the versions file: a version the source has had."""

    version: int
    sha256: str


def figures_digest(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def read_figures_versions(path: Path) -> list[FiguresVersion]:
    """Each `<version> <sha256>` entry of a versions file, oldest first."""
    entries = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            version, digest = line.split()
            entries.append(FiguresVersion(int(version), digest))
    return entries


def check_actions_budget_figures(
    repo: Path,
    versions: Path = FIGURES_VERSIONS,
    copy_name: str = FIGURES_COPY,
    source_name: str = "assets/budgets/actions-budget-figures.sh",
) -> list[Finding]:
    """A copy of the figures script is one the skill released, and its latest."""
    copy = repo / copy_name
    if not copy.is_file():
        return []
    restore = (
        f"copy the create-repo skill's {source_name} over "
        f"{copy_name}; change the figures in the skill, never in a copy"
    )
    header = parse_figures_header(copy.read_bytes())
    if header is None:
        return [
            Finding(
                "ERROR",
                f"{copy_name} carries no `# version:` and `# sha256:` header",
                restore,
            )
        ]
    if figures_digest(header.body) != header.sha256:
        return [
            Finding(
                "ERROR",
                f"{copy_name} was edited in place: its body does not match its "
                "own `sha256` line",
                restore,
            )
        ]
    if not versions.is_file():
        return [
            Finding(
                "WARN",
                f"{copy_name} is at version {header.version}, but {versions} is "
                "missing, so whether it is current is unknown",
                "run the checker from the whole create-repo skill",
            )
        ]
    entries = read_figures_versions(versions)
    if FiguresVersion(header.version, header.sha256) not in entries:
        return [
            Finding(
                "ERROR",
                f"{copy_name} is unknown: version {header.version} with sha256 "
                f"{header.sha256} is no version the source has had",
                restore,
            )
        ]
    latest = entries[-1].version
    if header.version < latest:
        return [
            Finding(
                "WARN",
                f"{copy_name} is outdated: it is at version {header.version}, the "
                f"source at version {latest}",
                restore,
            )
        ]
    return [Finding("OK", f"{copy_name} is the source's version {latest}")]


# --- buildout llmlint tier (opt-in, non-deterministic) ---------------------
# The `--buildout` mode composes the one-time llmlint *buildout* config for this
# repo's stack and RUNS it. Unlike everything in audit(), this is non-deterministic
# (it drives a real LLM harness through the `llmlint` binary and makes network
# calls), so it is opt-in and never part of audit() / the deterministic gate. It
# folds the buildout tier — previously a manual "compose, run, resolve, delete"
# dance — into the same command that runs the baseline, so the structural one-time
# checks actually run instead of being skipped. Requires the create-repo skill's
# assets (the buildout fragments) to sit next to this script, and the repository's own
# llmlint at LLMLINT_BIN (its `just setup-llmlint` installs it).

# The composer records the composition in AGENTS.md on a "References composed:"
# line; the buildout run reads it back to know which fragments apply. Tolerant of
# the comma form the composer emits and the `+` form used in prose.
COMPOSED_REFS_RE = re.compile(r"references\s+composed", re.IGNORECASE)
REFERENCE_TOKEN_RE = re.compile(r"[\w./-]+\.md")
# A new markdown list item (up to 3 leading spaces, a bullet, a space) — where a
# wrapped "References composed" bullet ends.
LIST_ITEM_RE = re.compile(r"^\s{0,3}[-*+]\s")

# llmlint exit codes (the `lint-llm-diff` recipe surfaces these too): 0 clean,
# 1 violations, 2 config/harness error; 127 is our sentinel for "binary not found".
LLMLINT_MISSING = 127

# Per-judge ceiling for the buildout run. Buildout rules judge whole-repo
# structure (a judge may read many files), so they need more headroom than
# llmlint's 120s default or a typical ongoing config's value. Passed as the
# `--timeout` CLI flag, which beats any merged config's `oneharness.timeout` —
# a temp-config value would lose to the committed config under llmlint's
# first-config-wins merge.
BUILDOUT_JUDGE_TIMEOUT_SECS = 900


class LlmlintResult(NamedTuple):
    """The structured outcome of one llmlint run (unpacks like a plain tuple)."""

    returncode: int
    stdout: str
    stderr: str


class LlmlintRunner(Protocol):
    """A seam for running llmlint over the composed buildout config(s).

    Takes the config paths (merged in order by llmlint's repeatable ``-c``) and
    the repo, and returns an ``LlmlintResult``. Injected in tests so the
    orchestration is exercised without a real llmlint.
    """

    def __call__(self, config_paths: list[Path], repo: Path) -> LlmlintResult: ...


def parse_composed_references(agents_text: str) -> list[str]:
    """Return the reference relpaths recorded on the AGENTS.md composition line.

    Reads the ``References composed:`` bullet — one the composer emits on a single
    line (``base.md, shapes/cli.md, languages/python.md, ci.md``) or a hand-written
    one wrapped across several lines — and extracts each ``*.md`` token,
    separator-agnostic (comma or ``+``). Collection follows the wrapped bullet's
    continuation lines (indented, non-blank) until a blank line, a new list item,
    or a heading, so a reference on the second physical line is not lost. Stray
    ``*.md`` prose tokens are harmless: only tokens with a real buildout fragment
    survive the later mapping. De-duplicated, order preserved. Empty if no such
    bullet.
    """
    lines = agents_text.splitlines()
    for i, line in enumerate(lines):
        match = COMPOSED_REFS_RE.search(line)
        if not match:
            continue
        tokens = REFERENCE_TOKEN_RE.findall(line[match.end() :])
        for nxt in lines[i + 1 :]:
            if not nxt.strip() or LIST_ITEM_RE.match(nxt) or nxt.startswith("#"):
                break
            tokens += REFERENCE_TOKEN_RE.findall(nxt)
        seen: set[str] = set()
        return [t for t in tokens if not (t in seen or seen.add(t))]
    return []


def _llmlint_argv(binary: Path, config_paths: list[Path]) -> list[str]:
    """The buildout's llmlint command line: every config in order, then the ceiling.

    The per-judge ceiling rides the CLI flag, the only place it beats the committed
    config's own ``oneharness.timeout`` under llmlint's first-config-wins merge.
    """
    return [
        str(binary),
        *(arg for p in config_paths for arg in ("-c", str(p))),
        "--timeout",
        str(BUILDOUT_JUDGE_TIMEOUT_SECS),
    ]


def _default_llmlint_runner(config_paths: list[Path], repo: Path) -> LlmlintResult:
    """Run the audited repo's own llmlint with ``-c CONFIG [-c CONFIG ...]``.

    The binary is the repository-local one at ``LLMLINT_BIN``, as the repo's recipes run
    it, with its bundled ``oneharness``. An llmlint on PATH belongs to some other
    repository (or none), so a missing binary is reported missing, never substituted.
    The same holds for the bundled ``oneharness``: without it, llmlint would reach
    whichever ``oneharness`` PATH or an inherited ``LLMLINT_ONEHARNESS_BIN`` names, so
    an install missing it is an incomplete install, reported missing too.
    """
    binary = repo / LLMLINT_BIN
    if not (binary.is_file() and os.access(binary, os.X_OK)):
        return LlmlintResult(LLMLINT_MISSING, "", f"no llmlint at {LLMLINT_BIN}")
    oneharness = repo / LLMLINT_ONEHARNESS_BIN
    if not (oneharness.is_file() and os.access(oneharness, os.X_OK)):
        return LlmlintResult(
            LLMLINT_MISSING, "", f"no bundled oneharness at {LLMLINT_ONEHARNESS_BIN}"
        )
    env = {**os.environ, "LLMLINT_ONEHARNESS_BIN": str(oneharness)}
    proc = subprocess.run(
        _llmlint_argv(binary, config_paths),
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return LlmlintResult(proc.returncode, proc.stdout, proc.stderr)


def _render_buildout_config(fragments: list[Path]) -> str:
    """A throwaway llmlint config wiring the local buildout fragments in as plugins.

    Uses absolute local paths (not hosted ``@version`` URLs) so it reflects the
    in-tree fragments exactly and needs no network to resolve them.
    """
    lines = [
        "# TEMPORARY buildout config generated by check_repo_baseline --buildout.",
        "# One-time STRUCTURAL checks; not committed, not the ongoing PR check.",
        # No top-level `version:`: this config is never consumed as a plugin, so a
        # version would be meaningless (see render_llmlint_config in compose_repo_plan).
        "files:",
        "  exclude:",
        '    - "**/.git/**"',
        "rationales: true",
        # No `agents` block: the harness/model come from the repo's oneharness.toml
        # (fallback mode), same as the ongoing llmlint.yml — so a Claude Code session
        # falls through to claude-code. Pinning one here would beat that fallback.
        "plugins:",
    ]
    lines += [f'  - "{frag.resolve().as_posix()}"' for frag in fragments]
    return "\n".join(lines) + "\n"


def _trim(text: str, *, max_lines: int = 12, max_chars: int = 1200) -> str:
    """Keep the tail of llmlint output — where the findings summary sits — bounded."""
    text = text.strip()
    if not text:
        return ""
    tail = "\n".join(text.splitlines()[-max_lines:])
    return tail[-max_chars:]


def _buildout_findings(rc: int, out: str, err: str, n: int) -> list[Finding]:
    match rc:
        case 0:
            return [Finding("OK", f"buildout llmlint passed ({n} fragment(s))")]
        case 127:  # LLMLINT_MISSING sentinel from _default_llmlint_runner
            return [
                Finding(
                    "ERROR",
                    f"llmlint is not installed in this repository ({LLMLINT_BIN}), "
                    f"so the buildout tier could not run ({err or 'not found'})",
                    "run the repository's `just setup-llmlint` (scripts/setup-llmlint.sh) "
                    "to install its pinned llmlint, then re-run — the checker never "
                    "falls back to an llmlint on PATH — or drop --buildout to run only "
                    "the deterministic checks",
                )
            ]
        case 2:
            # A concrete next action first; the raw llmlint stderr is appended as
            # context, never used as the whole fix.
            fix = (
                f"confirm the harness is authenticated (`{LLMLINT_BIN} doctor`) and the "
                "composition in AGENTS.md is valid, then re-run"
            )
            detail = _trim(err or out)
            return [
                Finding(
                    "ERROR",
                    "buildout llmlint could not run (config or harness error)",
                    fix + (f"; llmlint reported:\n{detail}" if detail else ""),
                )
            ]
        case _:  # 1 (violations), or any other non-zero exit
            detail = _trim(out or err)
            return [
                Finding(
                    "ERROR",
                    "buildout llmlint found structural issue(s) in the repo setup",
                    "resolve the buildout findings below, then re-run"
                    + (f":\n{detail}" if detail else ""),
                )
            ]


def run_buildout(
    repo: Path, skill_dir: Path, *, llmlint_runner: LlmlintRunner | None = None
) -> list[Finding]:
    """Compose the buildout config for this repo's stack and run llmlint against it.

    Reads the composition from AGENTS.md, maps each reference to its buildout
    fragment (the ones that have one), writes a throwaway config wiring those
    fragments in as local plugins, runs ``llmlint`` over the repo, and maps the
    exit code to a Finding. The repo's committed (ongoing) config is passed
    alongside the temp one — see the comment at the call site. The temp config
    is always removed. Non-deterministic and credentialed — callers reach it
    only via ``--buildout``.
    """
    runner = llmlint_runner or _default_llmlint_runner

    buildout_dir = skill_dir / "assets" / "llmlint" / "buildout"
    if not buildout_dir.is_dir():
        return [
            Finding(
                "ERROR",
                "buildout fragments not found next to the checker",
                "run check_repo_baseline.py from the create-repo skill checkout so "
                "assets/llmlint/buildout/ is available (or drop --buildout)",
            )
        ]

    agents = repo / "AGENTS.md"
    refs = (
        parse_composed_references(agents.read_text(encoding="utf-8"))
        if agents.is_file()
        else []
    )
    if not refs:
        return [
            Finding(
                "ERROR",
                "cannot determine the stack for the buildout run (no 'References "
                "composed' line in AGENTS.md)",
                "record the composition in AGENTS.md (the composer writes a "
                "'References composed:' line) so the buildout tier knows which "
                "fragments apply",
            )
        ]

    # base.md (the universal invariants) and project-graph.md (the mandatory
    # project graph) are composed into every plan, so their buildout tiers run
    # whatever the recorded composition line happens to spell out.
    for always in ("project-graph.md", "base.md"):
        if always not in refs:
            refs = [always, *refs]

    # Map each recorded reference token to its buildout fragment, validating that
    # the token stays *inside* the buildout tree. AGENTS.md is in-repo, but the
    # token pattern admits `.`/`/`, so a stray or hostile `../…` token must not
    # escape buildout/ and pull an arbitrary file in as a plugin.
    buildout_root = buildout_dir.resolve()
    fragments: list[Path] = []
    seen: set[str] = set()
    for ref in refs:
        stem = ref[:-3] if ref.endswith(".md") else ref
        if stem in seen:
            continue
        frag = (buildout_dir / f"{stem}.llmlint.yml").resolve()
        if not frag.is_relative_to(buildout_root):
            continue  # token escaped the buildout tree — ignore it
        if frag.is_file():
            seen.add(stem)
            fragments.append(frag)
    if not fragments:
        return [Finding("OK", "no buildout rules apply to this stack")]

    # llmlint's preflight validates every inline `llmlint: ignore` directive
    # against the *configured* rule set before any rule runs. Source files
    # legitimately carry directives naming ongoing rules (from the committed
    # llmlint.yml); run the buildout config in isolation and those directives
    # name "unknown rules" — a hard error (exit 2) that kills the run at
    # preflight. Pass the committed config too so the merged rule set makes the
    # directives resolvable. It goes FIRST: llmlint's first config wins on
    # conflicting settings, so the repo's own harness/timeout choices beat the
    # temp config's defaults, which only fill what the repo leaves unset. The
    # merge also runs the ongoing rules alongside the buildout ones — acceptable:
    # the creation flow requires one full ongoing run anyway (see llmlint.md).
    ongoing = find_llmlint_config(repo)

    fd, tmp_name = tempfile.mkstemp(suffix=".llmlint.yml", prefix="buildout-")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(_render_buildout_config(fragments))
        rc, out, err = runner([ongoing, tmp] if ongoing else [tmp], repo)
    finally:
        tmp.unlink(missing_ok=True)

    return _buildout_findings(rc, out, err, len(fragments))


# The CI/CD shape (references/ci.md, "CI and CD time budgets"): what
# `compose_repo_plan.py --ci-cd` writes, held in place. It applies to a repository
# carrying that shape's governance record, or a release workflow with a `publish`
# job, and is silent elsewhere: a repository on another release model (this skill's
# own, which releases on merge) is not asked to adopt it.
GOVERNANCE_RECORD = ".github/governance.json"
CI_SHAPE_WORKFLOW = ".github/workflows/ci.yml"
RELEASE_WORKFLOW = ".github/workflows/release.yml"
CI_JOB_TIMEOUT_MINUTES = 30
# The pull-request jobs the shape runs: `lint`, one `test-<platform>` per supported
# platform, and a `visual-docs-<arch>` per second visual-docs architecture.
CI_TEST_JOB_RE = re.compile(r"test-[a-z0-9-]+")
CI_VISUAL_DOCS_JOB_RE = re.compile(r"visual-docs-[a-z0-9-]+")
# The ten root budgets, by id suffix after the project-name prefix.
SHAPE_BUDGET_SUFFIXES = (
    "ci-check-time",
    "cd-job-time",
    "release-cycle-time",
    "nx-cache-use",
    "cache-headroom",
    "ci-job-count",
    "cd-job-count",
    "release-read-requests",
    "pr-read-requests",
    "gate-time",
)
BUDGET_ID_RE = re.compile(r"^\s*-\s+id:\s*['\"]?([^'\"\s#]+)", re.MULTILINE)
WORKFLOW_KEY_RE = re.compile(r"^( *)([A-Za-z0-9_-]+|['\"][^'\"]+['\"]):(.*)$")


# The budget report job: the one job the shape runs on pull requests and on pushes to
# main alike. Its action is pinned to a release's exact version, and the report-only
# labels are the root budgets' that only a release or a developer's machine can measure.
BUDGETS_JOB = "budgets"
BUDGETS_ACTION_RE = re.compile(
    r"uses:\s*nickderobertis/onebudgetspec-github-action@v\d+\.\d+\.\d+\s*$", re.M
)
BUDGETS_REPORT_ONLY_LABELS = ("release-tail", "host-variable")
# What the job's rows read: the results `test-linux` uploads, and the budgets a pull
# request cannot measure, which leave its table for one counting line. The two CI-time
# budgets are the root budgets it can measure, from its own run.
SAVED_RESULTS_TEST_JOB = "test-linux"
SAVED_RESULTS_ARTIFACT = "budget-check-results-test-linux"
SAVED_RESULTS_PATTERN = "budget-check-results-*"
SAVED_RESULTS_PATH = "target/budget-results/"
NOT_MEASURED_LABEL = "not-measured-on-pr"
NOT_MEASURED_BUDGET_SUFFIXES = (
    "cd-job-time",
    "release-cycle-time",
    "cd-job-count",
    "release-read-requests",
    "pr-read-requests",
    "nx-cache-use",
    "gate-time",
)
MEASURED_ON_PR_BUDGET_SUFFIXES = ("ci-check-time", "ci-job-count")
PULL_REQUEST_ONLY_IF_RE = re.compile(r"github\.event_name\s*==\s*'pull_request'")
REPORT_BUDGETS_FILE = ".github/reporting/budgets.yaml"
REPORT_BUDGET_SUFFIX = "budget-report-command-seconds"
BUDGET_POLICY_HEADING = "## Budget reports"


class WorkflowJob(NamedTuple):
    """A job's id, the text of the keys the shape check reads, and its whole body."""

    name: str
    timeout: str
    runs_if: str
    needs: str = ""
    body: str = ""


def _yaml_children(
    lines: list[str], start: int, indent: int
) -> list[tuple[str, str, int]]:
    """The direct keys of the block after ``start``, indented ``indent``: each key,
    its inline value and its line number, up to the next line indented less."""
    children = []
    for index in range(start + 1, len(lines)):
        line = YAML_COMMENT_RE.sub("", lines[index]).rstrip()
        if not line.strip():
            continue
        depth = len(line) - len(line.lstrip(" "))
        if depth < indent:
            break
        match = WORKFLOW_KEY_RE.match(line)
        if depth == indent and match:
            children.append(
                (match.group(2).strip("'\""), match.group(3).strip(), index)
            )
    return children


def _block_text(lines: list[str], start: int, indent: int) -> str:
    """The lines of the block a key at ``start`` opens: deeper than ``indent``."""
    body = []
    for line in lines[start + 1 :]:
        text = YAML_COMMENT_RE.sub("", line).rstrip()
        if text.strip() and len(text) - len(text.lstrip(" ")) <= indent:
            break
        body.append(text)
    return "\n".join(body)


def workflow_jobs(text: str) -> list[WorkflowJob]:
    """The jobs under a workflow's top-level ``jobs:``, read without a YAML parser."""
    lines = text.splitlines()
    top = {key: index for key, _value, index in _yaml_children(lines, -1, 0)}
    if "jobs" not in top:
        return []
    jobs = []
    for name, _value, index in _yaml_children(lines, top["jobs"], 2):
        keys = {key: value for key, value, _i in _yaml_children(lines, index, 4)}
        jobs.append(
            WorkflowJob(
                name,
                keys.get("timeout-minutes", "").strip("'\""),
                keys.get("if", ""),
                keys.get("needs", ""),
                _block_text(lines, index, 2),
            )
        )
    return jobs


def workflow_triggers(text: str) -> dict[str, str]:
    """A workflow's ``on:`` triggers, each to the text of its body ("" inline)."""
    lines = text.splitlines()
    for key, value, index in _yaml_children(lines, -1, 0):
        if key not in ("on", "true"):
            continue
        if value:
            return {
                name.strip(" '\""): ""
                for name in value.strip("[]").split(",")
                if name.strip()
            }
        return {
            name: _block_text(lines, at, 2)
            for name, _inline, at in _yaml_children(lines, index, 2)
        }
    return {}


def runs_on_pull_request(triggers: dict[str, str]) -> bool:
    """Whether the workflow runs while a pull request is open (not only on close)."""
    for name in ("pull_request", "pull_request_target"):
        if name in triggers:
            types = re.search(r"types:\s*\[([^\]]*)\]", triggers[name])
            listed = re.findall(r"^\s*-\s*(\S+)", triggers[name], re.MULTILINE)
            named = (
                {t.strip(" '\"") for t in types.group(1).split(",")}
                if types
                else set(listed)
            )
            if not named or named - {"closed"}:
                return True
    return False


def runs_on_push_to_main(triggers: dict[str, str]) -> bool:
    """Whether a push to main starts the workflow (no branch filter counts)."""
    if "push" not in triggers:
        return False
    body = triggers["push"]
    if "branches:" not in body:
        return "tags:" not in body
    return bool(
        re.search(r"(?<![\w/-])(main|master|'\*\*?'|\"\*\*?\"|\*\*?)(?![\w/-])", body)
    )


def budgets_job_problems(
    jobs: dict[str, WorkflowJob], triggers: dict[str, str]
) -> list[str]:
    """How ci.yml's `budgets` job falls short of always reporting a real verdict."""
    job = jobs.get(BUDGETS_JOB)
    if job is None:
        return [f"has no `{BUDGETS_JOB}` job"]
    problems = []
    if job.runs_if != "always()":
        problems.append(
            f"runs `{BUDGETS_JOB}` under `if: {job.runs_if or 'unset'}`, so a failed or "
            "skipped predecessor can leave its required check unreported; use `if: always()`"
        )
    needed = {name.strip() for name in job.needs.strip("[]").split(",")}
    not_awaited = sorted(set(jobs) - {BUDGETS_JOB} - needed)
    if not_awaited:
        problems.append(
            f"runs `{BUDGETS_JOB}` without waiting on {', '.join(not_awaited)}"
        )
    if not BUDGETS_ACTION_RE.search(job.body):
        problems.append(
            f"has `{BUDGETS_JOB}` use no exact release of "
            "nickderobertis/onebudgetspec-github-action"
        )
    if re.search(r"^\s*(?:-\s*)?run:", job.body, re.M):
        problems.append(
            f"has `{BUDGETS_JOB}` run commands of its own beyond the action"
        )
    for needed_text in ("actions: read", "pull-requests: write", "fetch-depth: 0"):
        if needed_text not in job.body:
            problems.append(f"has `{BUDGETS_JOB}` without `{needed_text}`")
    missing_labels = [
        label
        for label in BUDGETS_REPORT_ONLY_LABELS
        if not re.search(rf"enforcement-exclude-labels:.*\b{label}\b", job.body)
    ]
    if missing_labels:
        problems.append(
            f"enforces {', '.join(missing_labels)} in `{BUDGETS_JOB}`, which cannot "
            "measure them, so its required check could never pass; name them in "
            "`enforcement-exclude-labels`"
        )
    saved_results = re.compile(
        rf"^\s*saved-results-artifacts:\s*['\"]?{re.escape(SAVED_RESULTS_PATTERN)}['\"]?\s*$",
        re.M,
    )
    if not saved_results.search(job.body):
        problems.append(
            f"has `{BUDGETS_JOB}` without `saved-results-artifacts: "
            f"{SAVED_RESULTS_PATTERN}`, so no row can show a figure a test job saved"
        )
    if not re.search(
        rf"^\s*omit-labels:.*\b{re.escape(NOT_MEASURED_LABEL)}\b", job.body, re.M
    ):
        problems.append(
            f"has `{BUDGETS_JOB}` without `omit-labels: {NOT_MEASURED_LABEL}`, so a "
            "budget no pull request can measure keeps an empty row"
        )
    pull_request = triggers.get("pull_request")
    if pull_request is None or re.search(r"paths|branches|types", pull_request):
        problems.append(
            f"does not run `{BUDGETS_JOB}` on every pull request, whatever it touches "
            "and draft or not, so its required check can go unreported; use a bare "
            "`pull_request:` trigger"
        )
    if not runs_on_push_to_main(triggers):
        problems.append(
            f"does not run `{BUDGETS_JOB}` on push to main, which is the history pull "
            "requests compare with"
        )
    return problems


def job_steps(body: str) -> list[str]:
    """The text of each step of a job's ``steps:``, read without a YAML parser."""
    lines = body.splitlines()
    starts = [i for i, line in enumerate(lines) if re.fullmatch(r"\s*steps:\s*", line)]
    if not starts:
        return []
    step_lines = lines[starts[0] + 1 :]
    first = next((line for line in step_lines if line.strip()), "")
    indent = len(first) - len(first.lstrip())
    steps: list[list[str]] = []
    for line in step_lines:
        if line[indent:].startswith("- ") and not line[:indent].strip():
            steps.append([])
        if steps:
            steps[-1].append(line)
    return ["\n".join(step) for step in steps]


def saved_results_upload_problem(jobs: dict[str, WorkflowJob]) -> str | None:
    """Why `test-linux` does not hand its saved results to the `budgets` job."""
    job = jobs.get(SAVED_RESULTS_TEST_JOB)
    if job is None:
        return None  # The governance check already names a missing test-linux.
    for step in job_steps(job.body):
        if (
            re.search(r"\buses:\s*actions/upload-artifact@", step)
            and re.search(
                rf"^\s*name:\s*{re.escape(SAVED_RESULTS_ARTIFACT)}\s*$", step, re.M
            )
            and re.search(
                rf"^\s*path:\s*{re.escape(SAVED_RESULTS_PATH)}\s*$", step, re.M
            )
            and re.search(r"^\s*(?:-\s*)?if:\s*always\(\)\s*$", step, re.M)
        ):
            return None
    return (
        f"has `{SAVED_RESULTS_TEST_JOB}` upload no `{SAVED_RESULTS_PATH}` as "
        f"`{SAVED_RESULTS_ARTIFACT}` under `if: always()`, so `{BUDGETS_JOB}` shows no "
        "figure its targets saved"
    )


def budget_labels(text: str) -> dict[str, set[str]]:
    """Each budget of a budgets file to its ``labels``, read without a YAML parser."""
    uncommented = YAML_COMMENT_RE.sub("", text)
    found: dict[str, set[str]] = {}
    matches = list(BUDGET_ID_RE.finditer(uncommented))
    for match, following in zip(matches, [*matches[1:], None], strict=True):
        entry = uncommented[match.end() : following.start() if following else None]
        inline = re.search(r"^\s*labels:\s*\[([^\]]*)\]", entry, re.M)
        block = re.search(r"^\s*labels:\s*\n((?:\s*-\s+\S+\s*\n)+)", entry, re.M)
        names = (
            inline[1].split(",")
            if inline
            else re.findall(r"-\s+(\S+)", block[1])
            if block
            else []
        )
        found[match[1]] = {name.strip(" '\"") for name in names if name.strip()}
    return found


def not_measured_label_problems(text: str) -> list[str]:
    """Which root budgets carry `not-measured-on-pr` against the shape's list."""
    labels = budget_labels(text)
    unlabelled = [
        budget
        for budget, carried in labels.items()
        if NOT_MEASURED_LABEL not in carried
        and budget.endswith(tuple(f"-{s}" for s in NOT_MEASURED_BUDGET_SUFFIXES))
    ]
    labelled = [
        budget
        for budget, carried in labels.items()
        if NOT_MEASURED_LABEL in carried
        and budget.endswith(tuple(f"-{s}" for s in MEASURED_ON_PR_BUDGET_SUFFIXES))
    ]
    problems = []
    if unlabelled:
        problems.append(
            f"labels {', '.join(sorted(unlabelled))} without `{NOT_MEASURED_LABEL}`, "
            "so the pull-request report keeps a row no pull request can fill"
        )
    if labelled:
        problems.append(
            f"labels {', '.join(sorted(labelled))} `{NOT_MEASURED_LABEL}`, which takes "
            "a figure a pull request measures out of its report"
        )
    return problems


# A Rust repository's coverage shape (references/languages/rust.md): every coverage unit is a
# cached target whose only output is its own LCOV report, and the combined check merges them.
COVERAGE_UNIT_RE = re.compile(r"coverage-unit\.sh\s+([A-Za-z0-9_][A-Za-z0-9_-]*)\s+--")
COVERAGE_MERGE_RE = re.compile(r"coverage-merge\.mjs\b.*?--unit\s+([^|&;]*)")
COVERAGE_REPORT_DIR = "target/coverage-units"
COVERAGE_KEY_MUSTS = (".github/ci-tool-versions", "rust-toolchain.toml")
COVERAGE_SKIP_DIRS = {"node_modules", ".git", ".nx", "target"}


class CoverageUnit(NamedTuple):
    """One coverage unit's target, and the named inputs its project resolves."""

    project: str
    target_name: str
    target: dict
    named: dict


def _target_cache(target: dict, defaults: dict, name: str) -> object:
    """A target's own `cache`, else the one its nx.json default names."""
    default = _object_or_empty(defaults.get(name))
    return target.get("cache", default.get("cache"))


def _dependency_edges(target: dict) -> list[dict]:
    """The `dependsOn` edges that name projects, ignoring any malformed entry."""
    declared = target.get("dependsOn")
    edges = []
    for edge in declared if isinstance(declared, list) else []:
        if isinstance(edge, dict) and isinstance(edge.get("projects"), list):
            edges.append(
                {
                    **edge,
                    "projects": [p for p in edge["projects"] if isinstance(p, str)],
                }
            )
    return edges


def _object_or_empty(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _read_json_object(path: Path) -> dict | None:
    """``path``'s JSON object, or None when the file is not one."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _expanded_inputs(
    inputs: list[object], named: dict[str, object], seen: frozenset[str] = frozenset()
) -> list[object]:
    """The inputs with each named input replaced by what it holds."""
    expanded: list[object] = []
    for item in inputs:
        name = item.lstrip("^") if isinstance(item, str) else None
        if name in named and name not in seen and isinstance(named[name], list):
            expanded += _expanded_inputs(named[name], named, seen | {name})
        else:
            expanded.append(item)
    return expanded


def check_rust_coverage_units(repo: Path) -> list[Finding]:
    """Hold each Rust coverage unit to a cached LCOV output and the combined check to all units.

    Silent unless the repository has a root Cargo manifest and a project running a coverage
    target (`coverage-unit.sh`, or `cargo llvm-cov`).
    """
    if not (repo / "Cargo.toml").is_file():
        return []
    nx_path = repo / "nx.json"
    nx = _read_json_object(nx_path) if nx_path.is_file() else {}
    if nx is None:
        return [Finding("ERROR", "nx.json is not a JSON object", "fix the file's JSON")]
    named = _object_or_empty(nx.get("namedInputs"))
    defaults = _object_or_empty(nx.get("targetDefaults"))
    units: dict[str, CoverageUnit] = {}
    scan_findings: list[Finding] = []
    merges: list[set[str]] = []
    for path in sorted(repo.rglob("project.json")):
        if COVERAGE_SKIP_DIRS & set(path.relative_to(repo).parts):
            continue
        project = _read_json_object(path)
        if project is None:
            scan_findings.append(
                Finding(
                    "ERROR",
                    f"{path.relative_to(repo)} is not a JSON object",
                    "fix the file's JSON so its coverage targets can be read",
                )
            )
            continue
        name = project.get("name")
        if not isinstance(name, str):
            continue
        local_named = {**named, **_object_or_empty(project.get("namedInputs"))}
        for target_name, target in _object_or_empty(project.get("targets")).items():
            if not isinstance(target, dict):
                continue
            command = str(target.get("command", ""))
            merge = COVERAGE_MERGE_RE.search(command)
            if merge:
                merges.append(set(merge.group(1).split()))
                continue
            found = COVERAGE_UNIT_RE.search(command)
            if found:
                units[found.group(1)] = CoverageUnit(
                    name, target_name, target, local_named
                )
            elif re.search(r"\bllvm-cov\b(?!\s+(report|clean))", command) and (
                _target_cache(target, defaults, target_name) is False
            ):
                scan_findings.append(
                    Finding(
                        "ERROR",
                        f"{name}:{target_name} runs instrumented tests with `cache: false`",
                        "make it a coverage unit: run it through scripts/coverage-unit.sh with "
                        f"`cache: true` and `outputs` of exactly {COVERAGE_REPORT_DIR}/<unit>.lcov "
                        "(references/languages/rust.md)",
                    )
                )
    if not units:
        return scan_findings
    findings: list[Finding] = list(scan_findings)
    unit_targets = {(unit.project, unit.target_name) for unit in units.values()}
    for unit, (name, target_name, target, local_named) in units.items():
        where = f"coverage unit {unit} ({name}:{target_name})"
        if _target_cache(target, defaults, target_name) is not True:
            findings.append(
                Finding(
                    "ERROR",
                    f"{where} is not cached",
                    "set `cache: true` on it: a coverage unit is cached on a key covering "
                    "everything its run reads (references/languages/rust.md)",
                )
            )
        want = [f"{{workspaceRoot}}/{COVERAGE_REPORT_DIR}/{unit}.lcov"]
        if target.get("outputs") != want:
            findings.append(
                Finding(
                    "ERROR",
                    f"{where} declares outputs {target.get('outputs')!r}",
                    f"set `outputs` to exactly {want}: one LCOV report, no .profdata or object",
                )
            )
        declared = target.get("inputs")
        inputs = json.dumps(
            _expanded_inputs(
                declared if isinstance(declared, list) else [], local_named
            ),
            sort_keys=True,
        )
        missing = [must for must in COVERAGE_KEY_MUSTS if must not in inputs]
        if missing:
            findings.append(
                Finding(
                    "ERROR",
                    f"{where}'s inputs miss {', '.join(missing)}",
                    "add {workspaceRoot}/<file> for each (or a named input holding it): a key "
                    "that misses a tool pin replays a stale coverage result",
                )
            )
        for edge in _dependency_edges(target):
            for dependency in edge["projects"]:
                if (dependency, edge.get("target")) in unit_targets:
                    findings.append(
                        Finding(
                            "ERROR",
                            f"{where} depends on {dependency}'s coverage run for a binary",
                            f"depend on {dependency}'s uncached `coverage-build` instead, so a "
                            "cached run of it still leaves the binary built",
                        )
                    )
    if not any(set(units) <= merge for merge in merges):
        named_list = merges[0] if merges else set()
        missing = sorted(set(units) - named_list)
        findings.append(
            Finding(
                "ERROR",
                f"no combined coverage check names every unit (missing: {', '.join(missing)})",
                "add a root `coverage` target depending on every unit and running "
                "scripts/coverage-merge.mjs with `--unit` naming them all",
            )
        )
    return findings


def check_ci_cd_shape(repo: Path) -> list[Finding]:
    """The CI/CD shape the composer writes: its jobs, timeouts, budgets and governance."""
    governance_path = repo / GOVERNANCE_RECORD
    release = repo / RELEASE_WORKFLOW
    releases = release.is_file() and any(
        job.name == "publish"
        for job in workflow_jobs(release.read_text(encoding="utf-8"))
    )
    if not governance_path.is_file() and not releases:
        return []
    compose = "compose_repo_plan.py --ci-cd <repo> writes the shape (references/ci.md)"
    problems: list[Finding] = []

    required: list[str] | None = None
    if not governance_path.is_file():
        problems.append(
            Finding(
                "ERROR",
                f"{RELEASE_WORKFLOW} releases through `publish`, but there is no "
                f"{GOVERNANCE_RECORD} recording the required checks",
                f"record `lint`, the test jobs and `budgets` as `required_checks`; {compose}",
            )
        )
    else:
        try:
            data = json.loads(governance_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            data = None
        checks = data.get("required_checks") if isinstance(data, dict) else None
        if isinstance(checks, list) and all(isinstance(c, str) for c in checks):
            required = checks
        else:
            problems.append(
                Finding(
                    "ERROR",
                    f"{GOVERNANCE_RECORD} has no `required_checks` list",
                    f"write the list of required check names; {compose}",
                )
            )

    workflows = {
        p.relative_to(repo).as_posix(): p.read_text(encoding="utf-8")
        for p in workflow_files(repo)
    }
    ci_text = workflows.get(CI_SHAPE_WORKFLOW)
    ci_jobs = {job.name: job for job in workflow_jobs(ci_text or "")}
    test_jobs = sorted(n for n in ci_jobs if CI_TEST_JOB_RE.fullmatch(n))
    if required is not None:
        extra = [
            c
            for c in required
            if c not in ("lint", BUDGETS_JOB) and not CI_TEST_JOB_RE.fullmatch(c)
        ]
        if extra:
            problems.append(
                Finding(
                    "ERROR",
                    f"{GOVERNANCE_RECORD} requires {', '.join(extra)}, beyond `lint`, "
                    "the test jobs and `budgets`",
                    "require exactly `lint`, each `test-<platform>` job and `budgets`: "
                    "every other check runs as a step of one of them",
                )
            )
        expected = ["lint", "test-linux"] + [
            c for c in required if CI_TEST_JOB_RE.fullmatch(c) and c != "test-linux"
        ]
        missing = [job for job in expected if job not in ci_jobs]
        if missing:
            problems.append(
                Finding(
                    "ERROR",
                    f"{CI_SHAPE_WORKFLOW} lacks the CI job(s) {', '.join(missing)}",
                    f"run `lint` and one `test-<platform>` job per supported platform "
                    f"on every pull request; {compose}",
                )
            )
        unrequired = [
            n
            for n in ["lint", *test_jobs, BUDGETS_JOB]
            if n in ci_jobs and n not in required
        ]
        if unrequired:
            problems.append(
                Finding(
                    "ERROR",
                    f"{GOVERNANCE_RECORD} does not require {', '.join(unrequired)}",
                    "add each to `required_checks`, so a red run blocks the merge",
                )
            )
    for name, job in ci_jobs.items():
        try:
            minutes = int(job.timeout)
        except ValueError:
            minutes = None
        if minutes is None or not 0 < minutes <= CI_JOB_TIMEOUT_MINUTES:
            problems.append(
                Finding(
                    "ERROR",
                    f"{CI_SHAPE_WORKFLOW} job `{name}` is not held to "
                    f"{CI_JOB_TIMEOUT_MINUTES} minutes (timeout-minutes: "
                    f"{job.timeout or 'unset'})",
                    f"give it `timeout-minutes: {CI_JOB_TIMEOUT_MINUTES}`: every CI "
                    "check is held to 30 minutes, met by cutting work, never by "
                    "sharding",
                )
            )

    for rel, text in workflows.items():
        triggers = workflow_triggers(text)
        jobs = workflow_jobs(text)
        if runs_on_pull_request(triggers):
            others = [
                job.name
                for job in jobs
                if job.name not in ("lint", BUDGETS_JOB)
                and not CI_TEST_JOB_RE.fullmatch(job.name)
                and not CI_VISUAL_DOCS_JOB_RE.fullmatch(job.name)
            ]
            if others:
                problems.append(
                    Finding(
                        "ERROR",
                        f"{rel} runs job(s) {', '.join(others)} on pull requests, "
                        "beyond `lint`, the test jobs, `visual-docs-<arch>` and `budgets`",
                        "fold the check into a step of `lint` (platform-independent) "
                        "or of the test jobs: each extra job spends one of the "
                        "account's 20 concurrent job slots on every push",
                    )
                )
        if rel == CI_SHAPE_WORKFLOW and runs_on_push_to_main(triggers):
            repeated = [
                job.name
                for job in jobs
                if job.name != BUDGETS_JOB
                and not PULL_REQUEST_ONLY_IF_RE.search(job.runs_if)
            ]
            if repeated:
                problems.append(
                    Finding(
                        "ERROR",
                        f"{rel} runs {', '.join(repeated)} on push to main",
                        "guard each with `if: github.event_name == 'pull_request'`: "
                        "the merged tree is the one its pull request's jobs proved, so "
                        "a push run repeats them, and only `budgets` belongs there",
                    )
                )
    if ci_text is not None:
        problems += [
            Finding(
                "ERROR",
                f"{CI_SHAPE_WORKFLOW} {problem}",
                f"give it the job assets/ci.yml.template declares; {compose}",
            )
            for problem in budgets_job_problems(ci_jobs, workflow_triggers(ci_text))
        ]
        upload_problem = saved_results_upload_problem(ci_jobs)
        if upload_problem:
            problems.append(
                Finding(
                    "ERROR",
                    f"{CI_SHAPE_WORKFLOW} {upload_problem}",
                    f"give it the step assets/ci.yml.template declares; {compose}",
                )
            )
    report_budgets = repo / REPORT_BUDGETS_FILE
    report_ids = (
        BUDGET_ID_RE.findall(report_budgets.read_text(encoding="utf-8"))
        if report_budgets.is_file()
        else []
    )
    if not any(budget.endswith(f"-{REPORT_BUDGET_SUFFIX}") for budget in report_ids):
        problems.append(
            Finding(
                "ERROR",
                f"{REPORT_BUDGETS_FILE} lacks the budget <name>-{REPORT_BUDGET_SUFFIX}",
                f"register the budgets job's own budget; {compose}",
            )
        )
    agents = repo / "AGENTS.md"
    agents_text = agents.read_text(encoding="utf-8") if agents.is_file() else ""
    if BUDGET_POLICY_HEADING not in agents_text.splitlines():
        problems.append(
            Finding(
                "ERROR",
                f"AGENTS.md has no `{BUDGET_POLICY_HEADING}` section",
                f"add the skill's assets/budgets/budget-policy.md; {compose}",
            )
        )

    budgets = repo / BUDGETS_FILE
    text = budgets.read_text(encoding="utf-8") if budgets.is_file() else ""
    ids = BUDGET_ID_RE.findall(text)
    lacking = [
        suffix
        for suffix in SHAPE_BUDGET_SUFFIXES
        if not any(budget.endswith(f"-{suffix}") for budget in ids)
    ]
    if lacking:
        problems.append(
            Finding(
                "ERROR",
                f"the root {BUDGETS_FILE} lacks the budget(s) "
                + ", ".join(f"<name>-{s}" for s in lacking),
                f"register the ten CI/CD budgets of assets/budgets.yaml.template; {compose}",
            )
        )
    problems += [
        Finding(
            "ERROR",
            f"the root {BUDGETS_FILE} {problem}",
            f"label them as assets/budgets.yaml.template does; {compose}",
        )
        for problem in not_measured_label_problems(text)
    ]
    if (
        "actions-budget-figures.sh" in YAML_COMMENT_RE.sub("", text)
        and not (repo / FIGURES_COPY).is_file()
    ):
        problems.append(
            Finding(
                "ERROR",
                f"the root {BUDGETS_FILE} runs {FIGURES_COPY}, but the repository "
                "holds no copy of it",
                "copy the create-repo skill's assets/budgets/actions-budget-figures.sh "
                f"to {FIGURES_COPY}, unedited",
            )
        )
    return problems or [
        Finding(
            "OK",
            "CI/CD shape: lint, test and budgets jobs held to 30 minutes, the ten "
            "budgets and the report job's own, governance requiring exactly those checks",
        )
    ]


def audit(repo: Path) -> list[Finding]:
    findings: list[Finding] = []
    findings += check_agents_md(repo)
    findings += check_agents_length(repo)
    findings += check_claude_symlink(repo)
    findings += check_claude_settings(repo)
    findings += check_composition(repo)
    findings += check_justfile(repo)
    findings += check_project_graph(repo)
    findings += check_e2e(repo)
    findings += check_e2e_realism(repo)
    findings += check_coverage(repo)
    findings += check_typed_packaging(repo)
    findings += check_cargo_build_config(repo)
    findings += check_ci(repo)
    findings += check_pr_template(repo)
    findings += check_notignored(repo)
    findings += check_release_pr_auto_merge(repo)
    findings += check_session_setup(repo)
    findings += check_llmlint(repo)
    findings += check_llmlint_install(repo)
    findings += check_onebudgetspec(repo)
    findings += check_actions_budget_figures(repo)
    for script, suffix in (
        ("nx-remote-cache", "mjs"),
        ("nx-version-free-inputs", "mjs"),
        ("actions-cache-prune", "mjs"),
        ("coverage-unit", "sh"),
        ("coverage-merge", "mjs"),
    ):
        findings += check_actions_budget_figures(
            repo,
            FIGURES_VERSIONS.parent.parent / "ci" / f"{script}.versions",
            f"scripts/{script}.{suffix}",
            f"assets/ci/{script}.{suffix}",
        )
    findings += check_ci_cd_shape(repo)
    findings += check_rust_coverage_units(repo)
    return findings


def has_errors(findings: list[Finding]) -> bool:
    return any(f.level == "ERROR" for f in findings)


def _emit(finding: Finding, stream) -> None:
    print(f"{finding.level:<5} {finding.message}", file=stream)
    if finding.fix:
        print(f"      fix: {finding.fix}", file=stream)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "repo", nargs="?", default=".", help="path to the repository (default: .)"
    )
    parser.add_argument(
        "--buildout",
        action="store_true",
        help="ALSO compose and RUN the one-time llmlint buildout tier (structural "
        "one-time checks) for this repo's stack. Non-deterministic and credentialed "
        "(drives the llmlint harness), so it is opt-in and NOT part of the "
        "deterministic checks; needs the repo's own llmlint (`just setup-llmlint`) "
        "and the skill's assets.",
    )
    args = parser.parse_args(argv)

    repo = Path(args.repo).resolve()
    if not repo.is_dir():
        print(f"ERROR not a directory: {repo}", file=sys.stderr)
        return 2

    findings = audit(repo)
    if args.buildout:
        skill_dir = Path(__file__).resolve().parent.parent
        findings += run_buildout(repo, skill_dir)
    warnings = [f for f in findings if f.level == "WARN"]
    errors = [f for f in findings if f.level == "ERROR"]

    # Output is agent context: stay quiet on success, be specific on failure.
    for finding in warnings:
        _emit(finding, sys.stdout)
    for finding in errors:
        _emit(finding, sys.stderr)

    if errors:
        print(f"FAIL  {repo} ({len(errors)} invariant(s) failed)", file=sys.stderr)
        return 1

    note = f" ({len(warnings)} advisory note(s))" if warnings else ""
    print(f"OK    baseline invariants satisfied{note}: {repo}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
