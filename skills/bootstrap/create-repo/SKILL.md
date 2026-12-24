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
   prompts. What goes in `AGENTS.md`, and what goes elsewhere, is under
   Principles below. Optionally add a `SessionStart`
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
   checking, and tests fail on issues — no warnings-only mode; a suppressed
   diagnostic carries its reason and is tracked. Tests run with coverage
   measured and the gate fails below the threshold: 95% line coverage by default,
   96 on the LCOV basis for Rust, lower only with a documented reason in
   `AGENTS.md`. Avoid environment-dependent checks.
5. **Make every script agent-friendly.** A script's output is context the next
   agent reads. Emit almost nothing on success; on failure, print the exact
   error and a concrete suggested action.
6. **Automate realistic tests — an invariant, not a preference.** In an
   agent-driven repo the test suite is the *only* QA loop, so realism and
   completeness carry the same force as the strict gate. **Never mock the layer
   under test** — an "e2e" that mocks the network, files, subprocess, or the
   entry point proves the mock, not the product, and a green mocked suite is
   worse than none (the next agent builds on its false confidence). Drive the
   real artifact across real boundaries the way a user does; mock only a genuinely
   external third party you can't run, and say which. "Done" means
   **complete, not minimal** for journeys owing e2e under that criterion:
   happy path *and* failure/recovery — not one smoke test. Coverage is a floor
   (satisfiable with mocks that prove nothing), not the target. A test too
   expensive for every `just check` is a documented exception CI still executes
   (e.g. nightly), never silently excluded (a default `#[ignore]`, a deselected
   marker). The suite is the record of the journeys covered, so `AGENTS.md` does
   not list them.
7. **Add CI that proves the artifact, inside its time budgets.** Write the CI
   and CD shape and its budgets with `uv run --script
   scripts/compose_repo_plan.py --ci-cd <repo>`; don't hand-write what it
   renders. The budget rules it encodes are "CI and CD time budgets" in
   [`references/ci.md`](./references/ci.md) and the CI/CD budgets section of
   [`references/tools/onebudgetspec.md`](./references/tools/onebudgetspec.md);
   meet them by cutting work, never by sharding.
   The judgment left to you: implement every placeholder recipe the workflows
   call (`just bootstrap`, `just supply-chain`, `just release <job> <phase>`)
   for the repository's build — each fails its job until you do. No pre-push
   hook runs the gate: CI owns it, and CI that doesn't invoke the gate proves
   nothing. If the repo ships something users install, also add the end-user
   install job that [`references/ci.md`](./references/ci.md) describes — `just
   bootstrap` sets up the *dev* environment, not the user's. CI only gates if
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

These guide the judgment calls the steps above leave open.

- **The product shape decides the setup.** Adapt tooling, tests, layout, docs, and
  CI to the artifact rather than applying a generic template. The project graph is
  the one layout choice that is fixed before the shape is.
- **`AGENTS.md` is the durable instruction layer — keep it terse.** Every agent
  session loads the root file, so its length is a standing tax on the context
  budget.
  - Keep a line only if it is relevant to a future task **and** the task wouldn't
    surface it anyway (a failing gate, `just --list`, the code, or a linked doc). A
    deliberate *decision* (why the tooling is what it is, what was excluded and why)
    passes: it is not otherwise recoverable.
  - Repo-wide constraints stay in the root `AGENTS.md`. Rules cleanly scoped to a
    subtree go in a nested `AGENTS.md` there (e.g. `tests/AGENTS.md`). Content that
    is **neither always relevant nor cleanly scoped to one folder** goes in a
    reference doc (e.g. under `docs/`) linked from `AGENTS.md`.
  - **Capture the user's design decisions before the session ends.** The code shows
    *what*, never the constraint that drove it. A *highly important* constraint or
    direction goes in the `AGENTS.md` at its scope; every other durable design
    decision goes in a `DESIGN.md` nested at the scope it governs. `DESIGN.md`
    takes only decisions traceable to the user's own input — never the agent's own,
    because a future reader can't tell a mixed record apart. The reason an optional
    tool was left out is agent-authored by design and unaffected.
- **Agent permissions stay narrow and current.** Allow only the predictable commands
  needed to build, test, and release, and prefer allowlists over deny lists. When a
  new routine command joins the workflow, add it rather than re-approving it every
  time.
- **Deterministic work goes into scripts; judgment stays in instructions.** Script
  repeatable steps (setup, checks, generation, fixtures, releases).
- **Prefer official, typed, async clients at boundaries;** otherwise write a narrow
  typed client.
- **Tooling should be modern, but repo-native.** Choose idiomatic tools for the
  ecosystem; don't import conventions from other stacks without need.
- **CI simulates a future maintainer or user**, not a developer's local environment:
  it bootstraps from scratch and checks that generated files are up to date.
- **Releases are first-class when the repo produces installable artifacts.** Compose
  with `--releasing`, include checksums and signing if appropriate, and document one
  recommended install method, which CI installs verbatim.
- **Avoid template baggage.** Optional tooling must earn its complexity; previews,
  multiple install profiles, and noisy defaults rarely do. A *fast* pre-commit hook
  that just calls the gate (lefthook, or husky where JS exists) is fine; a framework
  that re-specifies the tools the gate already runs is not. For pre-push policy,
  follow [`references/ci.md`](references/ci.md#push-hooks).
- **Updates are routine.** Avoid pinning unless necessary, and document the update
  procedure.
- **Architecture guidance is explicit but not over-prescriptive.** Specify the
  non-negotiable invariants (boundaries, portability, security, data validation),
  encode them in tests and docs, and leave implementation flexibility inside them.
  Any seam two parties must hold to where one can change independently is a
  contract, storage schemas and internal interfaces as much as call surfaces.
- **Security is gate-level, not a follow-up.** Secrets never enter the tree, every
  external input is validated at its trust boundary, and every grant is
  least-privilege. Keep injection-prone paths safe: no `shell=True` / `eval` / unsafe
  deserialization on untrusted input, parameterized SQL and OS commands, and no
  untrusted `${{ github.event.* }}` interpolated into a CI `run:` shell.
- **Every task carries two standing goals beyond the user's ask:** engineer the
  context for next time, and engineer the codebase and environment. The default
  `AGENTS.md` spells both out so they compound over time.

## Composable references

[`references/composing.md`](./references/composing.md) holds the catalog and how
the axes combine. Where you hit an intersection that has no reference yet, create
one, with its own `## Verification` section; the composer picks it up.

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
