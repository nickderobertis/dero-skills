---
name: create-repo
description: Use when creating a new repository or bootstrapping an existing project's tooling, tests, AGENTS.md, and CI so the setup fits the actual product and enforces strict, deterministic quality gates.
compatibility: Bundled scripts need uv and Python 3.12+ (the plan composer and the repo-baseline checker); the GitHub governance setup script also needs an authenticated `gh` CLI with admin rights on the target repo. The repo it stands up needs Node and bun for its mandatory project graph, whatever it is written in; a Rust repo also needs cargo-llvm-cov, cargo-nextest and the rustup `llvm-tools` component for its coverage units; and a repo that copies the GitHub Actions budget figures script needs bash, jq and the onevcs CLI where it measures.
---

# Create repo

Use this when standing up a new repository, or retrofitting an existing one, so
its tooling, tests, instructions, and CI fit the actual product and hold a high,
deterministic quality bar. The goal is a repo a future maintainer (or agent) can
clone, run one command, and trust.

## How to apply

1. **Lay down the agent layer first.** Before anything else, create `AGENTS.md`
   (start from [`assets/AGENTS.md.template`](./assets/AGENTS.md.template)),
   symlink `CLAUDE.md` to it (`ln -s AGENTS.md CLAUDE.md`), and add
   `.claude/settings.json` with a narrow command allowlist (start from
   [`assets/claude-settings.json.template`](./assets/claude-settings.json.template)).
   Doing this first means the rest of the setup runs with far fewer approval
   prompts. Keep `AGENTS.md` terse — it is always-loaded context. Folder-scoped
   rules belong in a nested `AGENTS.md`; content that is neither always relevant
   nor cleanly scoped to one folder belongs in a reference doc linked from
   `AGENTS.md`, not inlined (see Principle 5). Optionally add a `SessionStart`
   hook in `.claude/settings.json` pointing at an idempotent, non-blocking
   `scripts/session-setup.sh` (the recommended path — the baseline audit reads
   whichever repository path the hook names; from
   [`assets/session-setup.sh.template`](./assets/session-setup.sh.template)) that
   provisions the dev toolchain — at minimum `just` itself, since a web/cloud
   session's image often ships the language runtime but not `just` and has no
   asdf to read `.tool-versions`, so the first `just ...` call would fail — and
   skips in CI. It also hands off to `scripts/setup-llmlint.sh` when you bundle
   the llmlint tier (see `references/llmlint.md`), so one hook readies the whole
   session. Add a `PreToolUse` hook too if you enforce the allowlist with a tool
   — both stay quiet on success.
2. **Compose the plan for your stack.** Name the artifact (CLI, web app, library
   / service, asdf plugin, skills repo, ...) and the implementation language(s),
   then run the composer — it mixes and matches the references for *your* stack
   and emits one document: the composed guidance followed by a single
   verification checklist assembled from the `## Verification` items that live
   with each reference.

   Languages currently include Python, TypeScript, Rust, Bash, and Terraform /
   Infrastructure as Code; the latter composes onto any shape, including an app
   repo with an `infra/` subtree.

   ```bash
   uv run --script scripts/compose_repo_plan.py --shape cli --language python \
     [--releasing] [--intersection <name>] -o REPO_PLAN.md
   ```

   See [`references/composing.md`](./references/composing.md) for the model and
   worked examples. Do not copy the composition into `AGENTS.md`: `llmlint.yml`
   names the references, `nx show projects` prints the projects and `just --list`
   the recipes. `AGENTS.md` takes what no tool shows — the constraints, and any
   guidance you left out on purpose with the reason, which nothing checks.
   Exclusions are for *optional tooling and layout* that doesn't fit (asdf, direnv,
   `src` layout, a release pipeline) — never for the non-negotiable invariants: a strict gate,
   realistic un-mocked e2e proportionate to the change (per
   `changed_behavior_has_e2e` in [the base rules](./assets/llmlint/base.llmlint.yml)),
   and CI that proves the artifact. This rule is the authoritative criterion
   throughout this skill, including its one-off and stated-cost exemptions.
   Those are not optional and are not "excluded with a rationale."
3. **Establish one command surface.** Add a `just` recipe set: `bootstrap`,
   `check`, `test`, `lint`, `format`, `upgrade`, from
   [`assets/justfile.template`](./assets/justfile.template). `just bootstrap`
   must work from a clean clone; `just check` is the full gate and must run the
   tests — including `test-e2e` — not just lint. Replace every `TODO`
   placeholder body with the real, stack-specific command; a recipe left as an
   `echo` placeholder is a gate that proves nothing. Then apply the budgets
   setup step every repo gets: `uv run --script scripts/compose_repo_plan.py
   --wiring <repo>` pins onebudgetspec, adds the `budgets`/`budgets-host` Nx
   target defaults, and adds the `budgets` recipe `check` depends on; run
   `just bootstrap` so the lockfile records the pin.
4. **Make the gates strict and deterministic.** Formatting, linting, type
   checking, and tests fail on issues — no warnings-only mode. Tests run with
   coverage measured and the gate fails below the threshold; 95% line coverage
   is the default bar (lower it only with a documented reason in `AGENTS.md`).
5. **Make every script agent-friendly.** A script's output is context the next
   agent reads. Emit almost nothing on success; on failure, print the exact
   error and a concrete suggested action.
6. **Automate realistic tests — an invariant, not a preference.** In an
   agent-driven repo the test suite is the *only* QA loop, so realism and
   completeness carry the same force as the strict gate. **Never mock the layer
   under test** — an "e2e" that mocks the network, files, subprocess, or the
   entry point proves the mock, not the product, and a green mocked suite is
   worse than none (the next agent builds on its false confidence). Drive the
   real artifact across real boundaries the way a user does. "Done" means
   **complete, not minimal** for journeys owing e2e under that criterion:
   happy path *and* failure/recovery — not one smoke test. Coverage is a floor
   (satisfiable with mocks that prove nothing), not the target. The suite is the
   record of the journeys covered, so `AGENTS.md` does not list them.
7. **Add CI that proves the artifact, inside its time budgets.** Write the CI
   and CD shape and its budgets with `uv run --script
   scripts/compose_repo_plan.py --ci-cd <repo>` (`--help` lists its options);
   don't hand-write what it renders. The budget rules it
   encodes are "CI and CD time budgets" in
   [`references/ci.md`](./references/ci.md) and the CI/CD budgets section of
   [`references/tools/onebudgetspec.md`](./references/tools/onebudgetspec.md);
   meet them by cutting work, never by sharding.
   The judgment left to you: implement every placeholder recipe the workflows
   call (`just bootstrap`, `just supply-chain`, `just release <job> <phase>`)
   for the repository's build — each fails its job until you do. No pre-push
   hook runs the gate: CI owns it, and CI that doesn't invoke the gate proves
   nothing. If the repo ships something users
   install, CI must *also* prove the **end-user install path**: a separate job
   that installs the artifact via the recommended end-user method (ideally one
   cross-platform script or command) on the real platform matrix and smoke-tests
   the installed entry point — `just bootstrap` sets up the *dev* environment,
   not the user's. See [`references/ci.md`](./references/ci.md). CI only gates if
   the platform blocks a merge until it is green, so also apply the
   "Repository settings" section of [`references/ci.md`](./references/ci.md),
   and record the merge model in the "Commits, releases, and merging" section of
   `AGENTS.md`. Add the pull-request template
   ([`assets/pull_request_template.md.template`](./assets/pull_request_template.md.template)
   → `.github/pull_request_template.md`); the squash body is taken from the PR
   description, so what authors write there is what lands in history. A repo
   without the composed CI shape also adds the "suppressions review comment" from
   that reference.
8. **Run the gate yourself and iterate to green.** Do not declare the repo done
   from inspection. Actually run `just check` (which includes `test-e2e`) — or
   `just gate`, which adds the supply chain and records its wall clock against
   `<name>-gate-time` — and iterate until it passes from a clean state.
9. **Upgrade to the latest dependencies, then audit.** As one of the last steps,
   run `just upgrade` so the repo lands on *current* dependency versions instead
   of whatever you happened to scaffold with — a freshly-created repo should
   start life on the latest deps, not stale ones. Because `upgrade` re-runs the
   full gate, this both refreshes the lockfiles and proves the repo still passes
   on the upgraded versions; commit the refreshed lockfiles. Then verify, as
   the next section says.

## Verification (run before handing off)

Do not declare the repo done from inspection. The checklist is **not a static
list here** — it is assembled per-stack by the composer (step 2) from the
`## Verification` items that live with each reference, so it carries exactly the
checks your shape, language(s), and cross-cutting choices imply and grows when a
reference does. Walk the checklist the plan emitted, in order, confirming each
component piece is actually present and real — most "skipped steps" are an item
there that was assumed rather than checked. This is the floor, not the ceiling;
the gates below are necessary but not sufficient.

If you no longer have the plan, regenerate it with the same composer command.
The repo is not done until all of these pass:

1. `just check`, from a clean state.
2. The baseline checker, with the one-time llmlint buildout tier for the
   structural checks its deterministic pass can't express:

   ```bash
   uv run --script scripts/check_repo_baseline.py /path/to/repo --buildout
   ```

3. The repo-side governance, which the filesystem checker cannot see:

   ```bash
   uv run --script scripts/setup_github_governance.py --verify
   ```

Fix failures until all are green — do not narrate them as next steps.

## Principles

<!-- llmlint: ignore-file[contracts_have_one_source_or_a_drift_gate] `references/base.md` restates these principles by design, to anchor its verification items. -->

1. **Start from the project's actual product shape.**
   - Identify the artifact (Python package/service/CLI, TS app, Rust CLI,
     Bash/plugin, skills repo, etc.).
   - Adapt tooling, tests, layout, docs, and CI to that artifact; don't blindly
     apply a generic template.
   - The layout is not a per-repo choice: the project graph is fixed before the
     shape is.
   - Explicitly state what guidance was excluded and why — but only optional
     tooling/layout qualifies. The non-negotiable invariants (strict gate,
     realistic un-mocked e2e proportionate to the change under the criterion above,
     CI proving the artifact) are never excluded.
2. **One command-oriented workflow.**
   - Provide a small, memorable command surface (typically via `just`):
     `bootstrap`, `check`, `test`, `lint`, `format`, `upgrade`.
   - `just bootstrap` must work from a clean clone; `just check` is the full
     quality gate.
   - Success output should be minimal; failure output should be concise but
     actionable.
   - No warnings-only mode: diagnostics are errors or intentionally suppressed
     with a documented reason.
3. **Quality gates must be strict and deterministic.**
   - Formatting, linting, type checking, and tests must be enforced and fail on
     issues.
   - Coverage is a default gate, not opt-in: measure it on the test run and fail
     below the threshold (95% line coverage by default, 96 on the LCOV basis for
     Rust). Lower the bar only with
     a documented reason in `AGENTS.md`.
   - Prefer deterministic, reproducible checks; avoid environment-dependent
     behavior.
   - Any suppressed diagnostics must have a clear rationale and tracking.
4. **E2E covers real user journeys — realism is non-negotiable.**
   - In an agent-driven repo the test suite is the *only* QA loop, so this carries
     the same force as the strict gate, not the weight of a preference.
   - **Never mock the layer under test.** Mocking the network, filesystem,
     subprocess, or the entry point yields an "e2e" that proves the mock, not the
     product; a green mocked suite is worse than none (false confidence the next
     agent builds on). Drive the real artifact across real boundaries the way a
     user does. Mock only a genuinely external third party you can't run, and say
     which.
   - "Done" means **complete, not minimal** for journeys owing e2e under that
     criterion: success **and** failure/recovery, validated at boundaries as
     features land.
   - E2E runs in the default `just check` and CI — part of the gate, not opt-in. A
     test too expensive for every run is a documented exception CI still executes
     (e.g. nightly), never silently excluded (no default `#[ignore]`, deselected
     marker, or check-skips-e2e wiring).
5. **`AGENTS.md` is the durable instruction layer — keep it terse.**
   - Root `AGENTS.md` is always-loaded context: every agent session reads it, so
     its length is a standing tax on the context budget. Use terse, pithy
     language and resist letting it accrete.
   - Apply an inclusion test before adding a line: keep it only if it is relevant
     to a future task **and** the task wouldn't surface it anyway (a failing
     gate, `just --list`, the code, or a linked doc). State the rule or intent;
     leave the mechanism, tool/rule-IDs, and inventories of what a tool already
     shows to their source of truth — link it, don't restate it. A deliberate
     *decision* (why the tooling is what it is, what was excluded and why) passes:
     it is future-relevant and not otherwise recoverable.
   - Place content by relevance and scope. Always-relevant, repo-wide
     constraints stay in the root `AGENTS.md` (short). Rules cleanly scoped to a
     subtree go in a nested `AGENTS.md` in that folder (e.g. `tests/AGENTS.md`),
     loaded only when working there. Content that is **neither always relevant
     nor cleanly scoped to one folder** moves out into a reference doc (e.g.
     under `docs/`) linked from `AGENTS.md` and pulled in on demand — not inlined.
   - **Capture the user's design decisions before the session ends.** A
     direction the user states in conversation is unrecoverable once it's gone:
     the code shows *what*, never the constraint that drove it. A *highly
     important* constraint or direction goes in the `AGENTS.md` at its scope
     (root when repo-wide, the subtree's when not); every other durable design
     decision goes in a `DESIGN.md` nested at the scope that decision governs.
     `DESIGN.md` takes only what a future reader needs, and only decisions
     traceable to the user's own input — never the agent's own. That provenance
     restriction is `DESIGN.md`'s alone: a record mixing the user's direction
     with the agent's guesses is worse than none, because a future reader can't
     tell them apart. The reason an optional tool was left out is
     agent-authored by design and unaffected.
   - Always make `CLAUDE.md` a symlink to `AGENTS.md` so the two never drift.
   - Set up `.claude/settings.json` with a narrow allowlist among the first
     files, to require fewer approvals while the rest of the repo is built.
   - Docs and comments should be written for future readers, not as a session
     log.
6. **Narrow agent permissions, kept current.**
   - Configure a narrow allowlist early in `.claude/settings.json`; allow only
     the predictable commands needed to build, test, and release.
   - Prefer allowlists over deny lists; keep dangerous operations out unless
     required.
   - Enforcement is the config's job, so `AGENTS.md` guidance is about keeping
     the allowlist *current*: when a new routine command joins the workflow, add
     it to the allowlist rather than re-approving it every time.
7. **Deterministic work goes into scripts; judgment stays in instructions.**
   - Script repeatable steps (setup, checks, generation, fixtures, releases).
   - Use `AGENTS.md` for judgment points, tradeoffs, and handoffs — don't force
     manual repetition.
8. **Prefer official, typed, async clients at boundaries.**
   - Prefer official clients if async and well-typed; otherwise write a narrow
     typed client.
   - Validate external inputs at trust boundaries (runtime schema validation);
     keep boundary code explicit and tested.
9. **Tooling should be modern, but repo-native.**
   - Choose idiomatic tools for the ecosystem; don't import conventions from
     other stacks without need.
   - Keep the default path simple; optional tooling must earn its complexity.
10. **CI should prove the artifact on realistic platforms.**
    - CI must bootstrap from scratch and run the complete quality gate.
    - Test on the supported OS/platform matrix; validate that generated files
      are up to date.
    - CI should simulate a future maintainer or user, not just a developer's
      local environment.
    - When users install the artifact, CI must also exercise the end-user
      install path — the recommended install method (ideally one cross-platform
      script/command) on the real platform matrix — then smoke-test the
      installed entry point. The dev `just bootstrap` is not that path.
11. **Releases and distribution should be first-class when applicable.**
    - If the repo produces installable artifacts, include packaging and release
      automation. **Releasing is fully automated with no manual deploy step** — the
      only human action is merging a PR. See
      [`references/releasing.md`](./references/releasing.md).
    - Include checksums and signing if appropriate; document versioning and
      compatibility expectations.
    - Document one recommended end-user install method and keep CI installing it
      verbatim, so the path users take is continuously proven on real platforms.
      When a CLI ships through several install surfaces, keep them all on one
      asset-naming contract (see `references/shapes/cli.md`).
12. **Avoid unnecessary template baggage.**
    - The project graph (Principle 1) is outside this principle: its toolchain
      is a mandatory invariant, never baggage to trim.
    - Exclude tools and layouts that don't fit (asdf, direnv, `src` layout,
      heavyweight pre-commit frameworks, etc.) unless clearly justified. A *fast*
      pre-commit hook that just calls the gate (lefthook, or husky where
      JS exists) is fine; the baggage to avoid is a framework that re-specifies
      the tools the gate already runs. For pre-push policy, follow
      [`references/ci.md`](references/ci.md#push-hooks).
    - Avoid previews, multiple install profiles, and noisy defaults; minimize
      ongoing maintenance burden.
13. **Updates should be regular and validated.**
    - Provide `just upgrade` (or equivalent), document the update procedure, and
      run the full gate after upgrades.
    - Run `just upgrade` as one of the last setup steps too, so a freshly-created
      repo starts on the latest dependencies rather than whatever was scaffolded.
    - Avoid pinning unless necessary; treat upgrades as routine, scripted
      maintenance.
14. **Architecture guidance should be explicit but not over-prescriptive.**
    - Specify non-negotiable invariants (boundaries, portability, security, data
      validation).
    - Treat every seam two parties must hold to where one can change
      independently as a contract: call surfaces, storage schemas and their data
      models, and internal code interfaces have equal standing; the criterion,
      not those examples, sets its reach.
    - Leave implementation flexibility inside those invariants; encode
      invariants in tests and docs.
15. **Scripts and gates are agent context.**
    - Emit minimal output on success — ideally a single line, or nothing.
    - On failure, print the exact error and a concrete suggested action.
    - Every script's output is context the next agent must read; don't bury the
      signal in noise.
16. **Tests are context engineering — and the only QA loop.**
    - These repos run on AI agents with little human testing, so the suite is how
      you and the next agent *see* whether the system works. Realism and complete
      coverage are the only way it stays reliable without a human in the loop — a
      rule, not a "nice to have."
    - Drive the real artifact across real boundaries from the user's side. Don't
      mock the layer under test or settle for a happy-path smoke test — a green
      mocked suite is a liability, not coverage.
    - Make the journeys a growing contract in the suite — the source of truth for
      what's covered: changes land with the proportional proof that criterion
      requires.
17. **Security is a baseline invariant.**
    - Treat security as gate-level, not a follow-up: secrets never enter the tree
      (they live in the platform secret store, referenced by name), every external
      input is validated at its trust boundary, and every grant — the agent
      allowlist, the CI `GITHUB_TOKEN`, service roles — is least-privilege.
    - Keep injection-prone paths safe: no `shell=True` / `eval` / unsafe
      deserialization on untrusted input, parameterized SQL and OS commands, and no
      untrusted `${{ github.event.* }}` interpolated into a CI `run:` shell.
    - These ride in the composed references (`base`, `ci`, the language and
      web-app pieces) and the llmlint judge tier, so a composed repo inherits them
      — they are non-negotiable invariants, never "excluded with a rationale."
18. **Every task carries two standing goals beyond the user's ask.**
    - The user drives product features; their request is the priority. But carry
      two goals into *every* task: (1) engineer the context for next time —
      realistic e2e tests that exercise what the user sees (especially for bugs
      existing tests missed), scripts/skills that automate repetitive steps and
      shrink their output to signal, and terse `AGENTS.md` notes capturing what
      the code doesn't make obvious; (2) engineer the codebase and environment —
      prioritize the technical initiatives that keep it clean, maintainable, and
      repeatable, with automated, consistent setup.
    - When either goal is the lowest-error path to what the user asked, fold it
      into the same task without asking first. Otherwise propose it as a
      materially-helpful follow-up after the main task, judging each one's impact
      and skipping busywork. The default `AGENTS.md` encodes both goals so they
      compound over time.

## Composable references

References mix and match instead of forming one monolithic template per stack.
Each carries its own `## Verification` section, and the composer lifts those
items into the plan's single checklist — so a check lives next to the guidance
that motivates it, and editing one reference updates both. Where you hit an
intersection that has no reference yet, create one — adding the file extends the
composer's `--intersection` choices automatically.

[`references/composing.md`](./references/composing.md) holds the catalog and how
the axes combine.

## Templates, composer, and checker

Each script's `--help` lists its options. The composer writes the CI/CD shape,
`llmlint.yml` and `oneharness.toml` itself; copy the other templates by hand.

- [`scripts/compose_repo_plan.py`](./scripts/compose_repo_plan.py) — the plan
  (step 2), the budgets setup (step 3) and the CI/CD shape (step 7). Its
  `--llmlint-config` composes the LLM-judge tier described in
  [`references/llmlint.md`](./references/llmlint.md).
- [`scripts/check_repo_baseline.py`](./scripts/check_repo_baseline.py) — the
  baseline audit.
- [`scripts/setup_github_governance.py`](./scripts/setup_github_governance.py) —
  applies the "Repository settings" of [`references/ci.md`](./references/ci.md),
  or with `--verify` reads them back.
- [`assets/AGENTS.md.template`](./assets/AGENTS.md.template) → `AGENTS.md`.
- [`assets/claude-settings.json.template`](./assets/claude-settings.json.template)
  → `.claude/settings.json`.
- [`assets/session-setup.sh.template`](./assets/session-setup.sh.template) →
  `scripts/session-setup.sh`.
- [`assets/justfile.template`](./assets/justfile.template) → `justfile`.
- [`assets/setup-llmlint.sh.template`](./assets/setup-llmlint.sh.template) →
  `scripts/setup-llmlint.sh`, with its pins from
  [`assets/ci-tool-versions.template`](./assets/ci-tool-versions.template) →
  `.github/ci-tool-versions`.
- [`assets/pull_request_template.md.template`](./assets/pull_request_template.md.template)
  → `.github/pull_request_template.md`.
- [`assets/notignored.yml.template`](./assets/notignored.yml.template) →
  `.github/workflows/notignored.yml`, only without the composed CI shape.
