# create-repo tests

Five tiers live here, and each is a project of its own so a change pays only
for the tiers it can reach:

- **The fast script tests** (`test_*.py` in this directory) — `bootstrap-create-repo`'s
  own `test` target.
- **The e2e journeys** (`e2e/`) — the `bootstrap-create-repo-e2e` project, which
  depends on the skill it drives.
  Both are un-mocked and part of the gate — they run under `just check` (and
  `just test`), embodying the "Tests are context engineering" mandate: real
  subprocesses over real temp files, never a mocked stand-in.
  Both stay offline, which is why `e2e/test_actions_cache_e2e.py` replays a recorded
  listing and the real-Nx cache journeys sit in `external/test_nx_cache_e2e.py`, where
  fetching Nx and the pinned sidecar is allowed. `e2e/test_warm_cache_shape_e2e.py` takes
  each property of the composed cache shape away in turn: add a mutation with a property.
  Its warm journey runs a composed workspace's real `just ci-warm` and `just ci-test`, so that
  tier needs cargo on PATH and fails without it.
  `e2e/test_repo_local_llmlint_e2e.py` runs a composed repository's real
  `setup-llmlint` and llmlint recipes under `llmlint_isolation.isolated_host`: a
  temp `HOME` whose `~/.local/bin/llmlint` is a decoy first on PATH, and a doubled
  `claude` named by path (`ONEHARNESS_BIN_CLAUDE_CODE` — Nx puts node's bin, and a
  real `claude`, ahead of PATH), so no judge is ever paid for. Any journey that
  runs llmlint should use the same host and assert the decoy untouched.
  `test_onebudgetspec_release.py` holds what the skill
  restates of onebudgetspec, Nx and `bun.lock` to the installed releases' own
  README, schema and lockfile, so that drift gate runs here too.
- **The coverage-unit journeys** (`coverage-units/`) — the `bootstrap-create-repo-coverage-units`
  project, whose real instrumented cargo-llvm-cov runs over a composed workspace need Rust,
  `strace` and the pinned tools (`ci_cd_shape.ensure_pinned_tools` installs a missing pin).
  Its inputs are the scripts, the composer and the fixture, so nothing else reaches it.
- **The lockstep release journeys** (`lockstep-release/`) — the
  `bootstrap-create-repo-lockstep-release` project, which drives the composed
  `release-select.mjs` and `release-propose.sh` over a composed mixed workspace with real
  bun, Nx, cargo and git against a scratch origin (only `gh` and `release-plz` doubled).
  It composes once per session and copies that scratch root per journey. Its inputs are
  the two scripts, the workflow and justfile templates, `releasing.md` (whose bump policy
  it parametrizes over), the composer and the fixture, so nothing else reaches it.
- **The external journeys** (`external/`) — the `bootstrap-create-repo-external`
  project, for journeys that reach an external service.
  `external/test_onebudgetspec_wiring_e2e.py` installs the pinned onebudgetspec
  from the npm registry, so it declares an `external` target no gate tier fans out over (`just external`): external
  contact promotes it out of the affected tier unconditionally
  (`references/ci.md`). Offline it fails rather than skips, on purpose: a
  stand-in for the release would prove nothing about the wiring.
  `external/test_actions_budget_figures_e2e.py` runs the actions budget figures
  script under the real `onebudgetspec check` against the onevcs-cli release from
  npm (`ONEVCS_CLI_VERSION` overrides the pin), with GitHub replayed from the
  recordings in `external/fixtures/actions-figures/` (its README says how to add
  one). Its read counts are held to what the replay served, so a figure that asks
  GitHub once more fails even when onevcs's `cost` reports it.
  `external/test_budget_report_job_external.py` runs the generated `budgets` job's
  pinned release for real, through the harness that release ships, with only GitHub's
  services doubled. It also holds `fixtures/onebudgetspec-github-action/<tag>/`, which
  the offline fast tier reads, to that release. `test_github_rest_contract_external.py`
  does the same for `e2e/fixtures/github-rest/`, whose source moves with no commit here.
- **The skill eval** (`skilltest/test_create_repo_skilltest.py`) — the
  `bootstrap-create-repo-skilltest` project, documented below. It declares a
  `skilltest` target rather than a `test` one, which is what keeps the gate from
  ever reaching it. The same project holds the judged proof of the
  `assets/llmlint/tools/onebudgetspec.llmlint.yml` rules every composed
  `llmlint.yml` adopts
  (`skilltest/test_onebudgetspec_rules_judged.py`, ~15 min, a dozen judges at a time: `just skilltest -k
  onebudgetspec`), for the same reason — it needs a harness credential.

The `conftest.py` here puts this directory on `sys.path` for the whole subtree,
so every tier shares the repo-builder fixtures defined once in the fast
tier's modules.

## The skilltest skill eval

`skilltest/test_create_repo_skilltest.py` drives the whole `create-repo` skill through a
real harness (`skilltest-pytest`, a dev dep) so it bootstraps a hello-world Rust
CLI on a real filesystem, then judges the result. Its docstring covers the
mechanics; the load-bearing rules:

- **Deterministic-first.** The checks are in Python: the skill's own
  `check_repo_baseline.py` must pass against the produced repo, the expected
  files exist (`Cargo.toml`, `AGENTS.md`, the `CLAUDE.md` symlink, a
  `src/main.rs` in whichever crate holds the binary), and a binary `cargo
  metadata` reports runs and prints a greeting. The YAML-level `eval`s are deterministic
  mock-call assertions (no LLM judge): the skill runs no destructive command
  (`not_called`) and does self-verify by running its own baseline checker,
  including the one-time `--buildout` tier (`called`). Add new deterministic
  checks in code; reserve `evals` for what code genuinely can't check.
- **No gate may be bought with a suppression.** Every other check here is
  satisfiable two ways: fix the code, or silence the checker. `notignored` (via
  the `notignored-sdk` dev dep, which ships the matching binary) scans the
  produced repo and `produced_repo_suppressions.assert_none` rejects **every**
  directive that is not on its allowlist — default-deny, so a `# noqa`,
  `#[allow(...)]`, or `llmlint` ignore directive the agent added fails the test naming the
  directive, its location, and its reason (or its absence). See "The suppression
  guard" below.
- **The model must not know it is under test.** A short, natural prompt (no
  coaching); the env is scrubbed of every harness tell; a neutrally-named `/tmp`
  workspace (never pytest's `tmp_path`); bypass mode via a hidden
  `.oneharness.toml`; realistic `gh`/`git push` mock output with no "mock"/"test"
  strings. If you touch the run, re-audit stealth by reading the model's
  `/proc/<pid>/environ` mid-run — it must look like a normal sandboxed session.
- **The run uses this tree's skill.** skilltest hands the harness SKILL.md's
  text alone, so a model left to find `scripts/` searches the host and can run
  any other checkout's copy of the skill instead. The case
  runs a staged SKILL.md (`stage_skill`) opened by the `Base directory for this
  skill: <dir>` line Claude Code itself adds, and `assert_ran_the_skill_under_test`
  fails the run when a tool call names any other create-repo directory or none
  names this one. Its unit tests are in `test_eval_wiring.py`, in the gate.
- **A developer answers its questions.** The default case is multi-turn: a
  skilltest simulated user (`DEVELOPER_PERSONA`, at most 3 turns) answers what
  the model asks before an outward-facing step (public or private? that crate
  name?) and tells it to carry on, as a real user would; without one, a run
  that asks ends before the self-verification the evals assert. The persona obeys the prompt's
  stealth rule; `test_eval_wiring.py` holds it to that.
- **The remote is never created.** skilltest `stub`s + a fake `gh` on `PATH` make
  `gh repo create`/`git push` return realistic success without touching GitHub.
- **The harness timeout is a generous ceiling.** The model stops when the task is
  done, so a high ceiling only bites a pathological run. On a timeout the on-disk
  artifact is still judged, but the mock-call evals (`called`/`not_called`) live in
  the report, which `run_skill` only returns on clean completion — so keep the
  ceiling high enough that the bootstrap finishes and those evals actually run.

### The suppression guard

`produced_repo_suppressions.py` holds the allowlist and the guard; its unit tests
are `test_produced_repo_suppressions.py`, which run in the normal gate (the guard
must be proven to work without a 30-minute harness run).

- **The allowlist is derived, not asserted.** Its three entries are exactly what
  the skill's own `assets/*.template` files emit, established by materialising
  every template under its documented target name and scanning the result. The
  gate test re-runs that derivation, so a template that grows a new directive
  fails until `ALLOWED` is updated — and one that drops a directive fails the
  companion "every entry is earned" test, so the list can't quietly widen.
  **Empty is the ideal**: shrink it by fixing a template, never grow it to make a
  run pass. The map from template to target name is itself gated against
  `assets/*.template`, so a new asset can't slip past the derivation unmapped.
- **Subset, not equality.** An entry permits a *non-empty subset* of its named
  rules on its path glob: narrowing a template's rule list suppresses less and
  stays allowed; adding an unlisted rule, or dropping to a blanket directive that
  names none, does not. `require_reason` is on for every entry whose template
  writes a justification, so stripping the "why" out is caught too.
- **Stealth.** The scan runs only after the harness has exited, against a
  `notignored` resolved at import (before `_stealth_env` strips this repo's venv
  from `PATH`) and handed over via `NOTIGNORED_BIN` for the duration of the scan
  alone. Keep it that way: nothing about the *scan* may be visible to the model
  mid-run, or the check measures a model that knows it is being measured. The
  skill's own `assets/notignored.yml.template` is the one exception and not a
  leak: shipping that workflow is what the skill instructs, so seeing it tells the
  model nothing about being scored — only that produced repos surface their
  suppressions to reviewers. The binary, the SDK, and `NOTIGNORED_BIN` stay
  hidden. That
  invariant has its own gate test, which drives the real `_stealth_env` in a
  subprocess and asserts the binary is unreachable *and* the guard still scans —
  so a lazy `PATH` lookup can't creep back in.
- **Order matters** in the Rust case: scan *before* `cargo build`, so a `target/`
  of vendored crates can never be what the guard reports on.

### Custom prompts

Set `SKILLTEST_PROMPT` to drive the skill with an arbitrary request instead of the
default Rust bootstrap. That activates `test_create_repo_with_custom_prompt`, which
reuses the same stealth harness + remote mocks but asserts only that a repo was
produced (a custom scenario may target another stack, or deliberately violate the
baseline), then copies the produced repo to `SKILLTEST_OUT_DIR` (default: a
persisted `/tmp` dir) and prints `PRODUCED_REPO=<path>` plus the suppression
report so a follow-up check can run against the real artifact — e.g. pointing a
buildout llmlint rule at it to confirm it fires. The suppression guard *reports*
here instead of asserting, matching this entry point's looser contract: an
adversarial scenario may have asked for the suppression, and judging that is the
reader's call. `SKILLTEST_REPO` overrides the slug the mocked `gh`/push report.
All three are read at import (before `_stealth_env` strips `SKILLTEST_*`). Setting
`SKILLTEST_PROMPT` skips the default Rust test, so exactly one of the two runs.

### Running it

Opt-in only — it drives a real ~20-30 min bootstrap and is never in `just check`:

```
just skilltest
```

That recipe runs the `bootstrap-create-repo-skilltest:skilltest` target, which is
what sets `SKILLTEST_E2E=1`. Two independent things keep the eval from firing by
accident, and they answer different callers: the **project graph** keeps it out
of the gate (no gate tier fans out over the `skilltest` target name), and
`skilltest/conftest.py` skips the marked cases without `SKILLTEST_E2E` for
anyone who sweeps the tree with a bare `pytest`. The guard is an environment
variable rather than a `--skilltest-e2e` flag because `pytest_addoption` is only
honoured in an *initial* conftest, and this one is no longer at the rootdir.

It also needs a provider (`oneharness` on `PATH`, or a custom
`SKILLTEST_PROVIDER`) and a sandbox it can write in (it runs the harness in
bypass mode). The opt-in lifts the marker skip but the provider skip still
applies, so a plain `just skilltest` in a provider-less shell is a no-op.
