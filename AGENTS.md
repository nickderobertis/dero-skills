# AGENTS.md

Durable instructions for working in `dero-skills`. Write for a future
maintainer, not as a session log. Deterministic steps belong in scripts; this
file is for constraints, tradeoffs, and judgment.

> `CLAUDE.md` is a symlink to this file (`ln -s AGENTS.md CLAUDE.md`) so the two
> never drift. Edit `AGENTS.md` only.

## What this repo is

The canonical repository for organization **Agent Skills** and the reusable
setup automation that consuming application repos copy in. It owns the skill
folders (`skills/`), stdlib validation tooling (`tools/`, `scripts/`), the
consumer bootstrap package (`consumer-bootstrap/`), and the platform docs
(`docs/`). Authoring details live in [`docs/authoring-skills.md`](docs/authoring-skills.md).

## Two standing goals on every task

The user drives product features and their request is the priority — but carry
two goals into *every* task. When either is the lowest-error path to what the
user asked, fold it into the same task without asking first; surface the rest as
follow-ups (see "After the main task").

1. **Engineer the context for next time.** Make the next agent (and you) see
   more for less: realistic end-to-end tests that exercise what the user
   actually sees — especially when they report a bug existing tests missed (this
   repo's suite is its only QA loop, see "Tests are context engineering") —
   scripts and skills that automate repetitive steps and shrink their output to
   signal, and terse `AGENTS.md` notes capturing what the code doesn't make
   obvious.
2. **Engineer the codebase and environment.** Be the engineer the user isn't:
   prioritize the technical initiatives that keep the codebase clean,
   maintainable, and repeatable, and keep setup automated and consistent
   (`just bootstrap` from a clean clone). Strict quality gates plus local/CI
   parity make results repeatable (here, `just check` on the `.tool-versions`
   pins, kept in lockstep by `just check-versions`). A clean base and a
   reproducible environment are usually how the user's feature ships with a low
   error rate.

## Command surface

Use the `just` recipes, which `just --list` prints; do not hand-roll equivalents.
Every one delegates to Nx — the root decides *which* projects run a target, each
`project.json` decides *what* it does. There is no hand-rolled loop over projects, and
adding one is the thing the graph exists to prevent.

- `just check` must pass before any commit or PR. It runs the **affected** tier, which
  is what development and review pay for.
- `just check all`, the **broader** sweep over every project, is for a change the
  affected set understates, such as an upgrade. CI runs it once, at merge-to-main.
- Installs are one per ecosystem, never one per project.
- What drives a model, a harness or the npm registry stays out of the gate, under
  target names of its own. With no provider the skill evals skip; offline, the npm
  journeys fail rather than skip.

Three pages hold what those bullets leave out: [`docs/dev-toolchain.md`](docs/dev-toolchain.md)
for provisioning, a cloud session included; [`docs/llmlint.md`](docs/llmlint.md) for the
judged tier, whose diff-scoped run blocks a PR and is worth running before you push; and
[`skills/bootstrap/create-repo/tests/AGENTS.md`](skills/bootstrap/create-repo/tests/AGENTS.md)
for that skill's test tiers and its harness eval.

## Commits, releases, and merging

- **Conventional Commits are required.** Post-1.0: `feat:` → minor, `fix:`/`perf:`
  → patch, a `BREAKING CHANGE:` footer → major (a bare `!` is not read); `chore`,
  `ci`, `docs`, `refactor`, `test` and `build` ship no release.
  Enforced locally by the husky `commit-msg` hook (activated by `just bootstrap`)
  and in CI by the `commitlint` job.
- **Squash-merge only, via PR, with auto-merge.** `main` is protected: merge
  commits and rebase-merging are disabled, and a PR can only land once the
  required status checks are green (admins may bypass). **The required set is
  exactly `check`, `commitlint`, `llmlint`** — the three contexts `ci.yml` reports
  on a `pull_request`, and the record whoever applies repository settings works
  from. `check-all` is deliberately *not* in it: it runs only on `push` to main,
  so a required context would never report on a PR and would block every one
  forever. `check` runs the gate at the affected tier, e2e tiers included as
  projects of their own. Queue a PR with
  `gh pr merge --auto --squash` and it merges itself when the checks pass. The
  **PR title** becomes the squash commit subject, so it must be a valid
  Conventional Commit — that is what `commitlint` lints and what
  semantic-release reads. Merged branches auto-delete.
- **Every PR gets a suppressions comment, and it is not a gate.** The
  `notignored` workflow posts the lint/type-check suppressions the PR adds, so a
  high-level review sees the checks it switched off. Deliberately **not** a
  required check: it skips fork PRs (read-only token, no comment), and a required
  context that never reports would block them forever.
- **The repo releases *on merge*.** Nothing batches behind a release train, so the
  merged commit *is* the released commit. The broader sweep therefore runs at
  **merge-to-main** and no later job re-gates that tree — the fact a later reader
  needs to tell a legitimate sweep from a duplicate. semantic-release never commits back
  to `main`, so give it no bypass token.

## Project graph

`bunx nx show projects` prints the projects. Why they are split as they are, and the
named inputs holding cross-project edges in place, are in
[`docs/project-graph.md`](docs/project-graph.md). One rule belongs here because
breaking it is silent: **a target reading a file outside its project needs a named
input in `nx.json`**, or a cached pass outlives an edit to that file.

## Invariants (non-negotiable)

- **Runtime independence.** A skill's bundled scripts run in *consuming* repos, where
  none of this repo's authoring tooling exists, so they never depend on it, Nx
  included. What that rules out, and how a script meets it, is in
  [Runtime independence](docs/authoring-skills.md#runtime-independence-hard-rule).
- **Strict gate, no warnings-only.** A diagnostic is an error or is suppressed
  with a documented, tracked rationale.
- Never commit secrets, credentials, PHI, PII, or customer data.

## Scripts and output are context

- Tooling here is stdlib-only on purpose so it runs without installs.
- Scripts stay quiet on success and, on failure, print the exact error and a
  concrete next action. Treat all command output as context the next agent reads.

## Tests are context engineering

AI agents drive this repo with little human testing, so the suite is the *only*
QA loop — realism and complete coverage are how you and the next agent see
whether things work. A rule, not a preference.

- **Never mock the layer under test.** Run skill scripts the way a consuming repo
  would — `uv run --script` against real temp files and subprocesses — not a
  mocked stand-in. A mocked "e2e" proves the mock; a green mocked suite is worse
  than none (the next agent builds on its false confidence).
- **Complete, not minimal.** Cover every journey — happy path *and*
  failure/recovery — not one smoke test. A feature isn't done until a real e2e
  journey exercises it. Coverage is a floor, not the target.
- The baseline checker is dogfooded by the `repo-baseline` project, which fails
  on an **advisory** as well as an error — this is where those rules are written,
  so an advisory means the canonical example has fallen behind its own guidance.
- Graph assertions belong in `tests/project-graph/`, which drives the real `nx`
  binary: a `project.json` read back to itself proves nothing.

## Keeping the allowlist current

- The agent command allowlist lives in `.claude/settings.json`; the tool
  enforces it, so this file does not restate "follow the allowlist."
- Keep it current: when a new routine command joins the workflow (a new `just`
  recipe, say), add it to the allowlist instead of re-approving it each session.
  Keep it narrow and prefer allowlists over deny lists.

## Excluded on purpose

- `ty` (type checking) and coverage are not in the gate: the authoring code is
  small and stdlib-only, so ruff + pytest + skill validation is the right bar.
- **No per-project `pyproject.toml` / uv workspace members.** Nothing for uv to
  resolve — one stdlib-only dependency set, `package = false`, one root
  `uv.lock`, self-contained skill scripts — so extra manifests would be the
  packages-invented-to-have-projects `project-graph.md` says the mandate does not
  ask for. Revisit when a project needs a dependency the others must not.
- No direnv/`src` layout/pre-commit and no install profiles by default —
  consistent with the skill's own anti-baggage guidance.

## After the main task: refine and hand off

After completing the requested work, act on the two standing goals above:
propose materially-helpful follow-ups — refinements to scripts, this `AGENTS.md`,
skills, tests, or docs — and note each one's likely impact on future work. Skip
busywork; if nothing is materially helpful, say so.
